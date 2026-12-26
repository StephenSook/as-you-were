//! The time of a machine whose server's Linux crashed under it. A save stops
//! a machine's time and a restore starts it again; a crash stops only the
//! machine. The server's time counter runs through the start of the next
//! Linux, so the machine's counter is put where it would be now, and the
//! machine sees the pause as one step forward.

use std::os::fd::AsRawFd;

use anyhow::Context;
use kvm_bindings::{KVM_VCPU_TSC_CTRL, KVM_VCPU_TSC_OFFSET, Msrs, kvm_device_attr, kvm_msr_entry};
use kvm_ioctls::VcpuFd;

use crate::proto::saved;

const TSC: u32 = 0x10;
/// `_IOW(KVMIO, 0xe1, struct kvm_device_attr)`, which kvm-ioctls has for the
/// processors of arm64 only.
const KVM_SET_DEVICE_ATTR: libc::Ioctl = 0x4018_aee1;
const _: () = assert!(size_of::<kvm_device_attr>() == 0x18);

/// The server's time counter.
pub fn counter() -> u64 {
    // SAFETY: every x86-64 processor has the instruction, and Linux leaves it
    // to programs.
    unsafe { core::arch::x86_64::_rdtsc() }
}

/// A crash of the server, for a machine that ran there.
#[derive(Debug, Clone, Copy)]
pub struct Crash {
    /// The server's time counter at the moment the machine's state is of.
    at: u64,
    /// The counter's rate, in kHz.
    khz: u32,
    /// Whether the machine takes its date from the time counter. KVM's clock
    /// then only tells its scheduler the time.
    counts: bool,
}

impl Crash {
    /// The crash that `state` was written down in; none when a vmm saved it.
    /// `line` is the kernel line of a machine that runs virtax's own kernel.
    pub fn of(
        state: &saved::State,
        vcpus: &[VcpuFd],
        line: Option<&str>,
    ) -> anyhow::Result<Option<Self>> {
        let at = state.chips.as_ref().map_or(0, |chips| chips.crashed_at);
        let (true, Some(vcpu)) = (at != 0, vcpus.first()) else {
            return Ok(None);
        };
        anyhow::ensure!(
            counter() > at,
            "the server was reset since the crash: its time counter began again, and how long the machine stood is not known"
        );
        Ok(Some(Self {
            at,
            khz: vcpu
                .get_tsc_khz()
                .context("KVM does not say how fast the server's time counter runs")?,
            counts: line.is_some_and(left_to_choose) && steady(&state.processors)?,
        }))
    }

    /// What KVM's clock of the machine, `clock` ns at the crash, is set to.
    /// It stands still where the machine only schedules by it, so that no
    /// program is charged for the pause, and goes on where it is the date.
    pub fn clock(&self, clock: u64) -> u64 {
        if self.counts {
            return clock;
        }
        let passed = u128::from(counter() - self.at) * 1_000_000 / u128::from(self.khz);
        clock.saturating_add(u64::try_from(passed).unwrap_or(u64::MAX))
    }

    /// Sets the time counter of `vcpu`, which counts at its machine's rate,
    /// to go on from what `saved` says of the crash.
    pub fn count_on(&self, vcpu: &VcpuFd, saved: &saved::Processor) -> anyhow::Result<()> {
        let was = saved
            .msrs
            .iter()
            .find(|msr| msr.index == TSC)
            .context("the state has no time counter")?
            .data;
        // KVM keeps to itself what it multiplies the server's counter with.
        // Without an offset the machine's counter shows it.
        set_offset(vcpu, 0)?;
        let (before, shown, after) = (counter(), shown(vcpu)?, counter());
        let scale = [0, 32, 48]
            .into_iter()
            .map(|bits| Scale {
                bits,
                to: saved.tsc_khz,
                from: self.khz,
            })
            .find(|scale| (scale.of(before)..=scale.of(after)).contains(&shown))
            .context(
                "KVM runs the machine's time counter at a rate that the state does not explain",
            )?;
        set_offset(vcpu, was.wrapping_sub(scale.of(self.at)))
    }
}

/// How KVM makes a machine's count of the server's: a fraction of `bits`
/// bits, AMD's 32 or Intel's 48, or with 0 bits the count as it is.
struct Scale {
    bits: u32,
    to: u32,
    from: u32,
}

impl Scale {
    fn of(&self, count: u64) -> u64 {
        if self.bits == 0 {
            return count;
        }
        let ratio = (u128::from(self.to) << self.bits) / u128::from(self.from.max(1));
        #[expect(clippy::cast_possible_truncation, reason = "the counter wraps")]
        let count = ((u128::from(count) * ratio) >> self.bits) as u64;
        count
    }
}

/// Whether a kernel line leaves it to Linux where the date comes from. Linux
/// then takes the time counter once it is told that its rate never changes.
fn left_to_choose(line: &str) -> bool {
    line.split_ascii_whitespace()
        .take_while(|word| *word != "--")
        .all(|word| match word.split_once('=') {
            Some(("clocksource", from)) => from == "tsc",
            Some(("tsc", how)) => how != "unstable",
            _ => word != "notsc",
        })
}

/// Whether each processor of a machine is told of a counter that never
/// changes its rate (CPUID leaf 0x80000007, bit 8 of EDX).
fn steady(processors: &[saved::Processor]) -> anyhow::Result<bool> {
    for processor in processors {
        let told = super::state::entries(processor)?
            .iter()
            .any(|entry| entry.function == 0x8000_0007 && entry.edx & (1 << 8) != 0);
        if !told {
            return Ok(false);
        }
    }
    Ok(true)
}

fn shown(vcpu: &VcpuFd) -> anyhow::Result<u64> {
    let mut msrs = Msrs::from_entries(&[kvm_msr_entry {
        index: TSC,
        ..Default::default()
    }])
    .map_err(|error| anyhow::anyhow!("{error:?}"))?;
    anyhow::ensure!(
        vcpu.get_msrs(&mut msrs)? == 1,
        "KVM does not show the machine's time counter"
    );
    Ok(msrs.as_slice()[0].data)
}

fn set_offset(vcpu: &VcpuFd, offset: u64) -> anyhow::Result<()> {
    let wanted = kvm_device_attr {
        group: KVM_VCPU_TSC_CTRL,
        attr: u64::from(KVM_VCPU_TSC_OFFSET),
        addr: &raw const offset as u64,
        ..Default::default()
    };
    // SAFETY: KVM reads the attribute, and the eight bytes of the offset that
    // it points to, before the call returns.
    if unsafe { libc::ioctl(vcpu.as_raw_fd(), KVM_SET_DEVICE_ATTR, &raw const wanted) } != 0 {
        return Err(std::io::Error::last_os_error())
            .context("this host's KVM does not set a machine's time counter exactly");
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use std::time::Duration;

    use kvm_ioctls::{Cap, Kvm, VmFd};
    use zerocopy::IntoBytes;

    use super::super::{cpu, state};
    use super::*;

    const PAUSE: Duration = Duration::from_millis(30);

    fn made(kvm: &Kvm) -> VmFd {
        let vm = kvm.create_vm().expect("a VM");
        super::super::create(&vm, crate::fitting::InterruptController::GicV3, 1)
            .expect("its interrupt controllers");
        vm
    }

    /// A machine's counter with the server's before and after it was read:
    /// the closest of many.
    fn pair(vcpu: &VcpuFd) -> (u64, u64, u64) {
        (0..200)
            .map(|_| (counter(), shown(vcpu).expect("its counter"), counter()))
            .min_by_key(|(before, _, after)| after - before)
            .expect("200 of them")
    }

    /// Its counter goes on from what it was at the crash, on each processor,
    /// and stands still when a vmm saved it. Both at the server's own rate
    /// and, where the server can, at another one.
    #[test]
    #[ignore = "needs /dev/kvm"]
    fn on_kvm_a_machine_s_counter_goes_on_over_the_pause_only_after_a_crash() {
        let kvm = Kvm::new().expect("KVM");
        let host = state::Host::new(&kvm).expect("the host");
        let mut rates = 0;
        for tenths in [10, 9] {
            let running = made(&kvm);
            let vcpu = running.create_vcpu(0).expect("a processor");
            let here = vcpu.get_tsc_khz().expect("the server's rate");
            let khz = here / 10 * tenths;
            if tenths != 10
                && !(kvm.check_extension(Cap::TscControl) && vcpu.set_tsc_khz(khz).is_ok())
            {
                eprintln!("this server has only its own rate: no other one is checked here");
                continue;
            }
            rates += 1;
            vcpu.set_cpuid2(&cpu::cpuid(&kvm, 0, 2).expect("a CPUID"))
                .expect("KVM takes it");
            cpu::msrs(&vcpu).expect("its MSRs");
            set_offset(&vcpu, 0x1234_5678_9abc).expect("an offset");
            let mut processor = state::save_processor(&vcpu, &host).expect("its state");
            let (at, was, end) = pair(&vcpu);
            for msr in processor.msrs.iter_mut().filter(|msr| msr.index == TSC) {
                msr.data = was;
            }
            let of = |crashed_at| saved::State {
                processors: vec![processor.clone()],
                chips: Some(saved::Chips {
                    crashed_at,
                    ..Default::default()
                }),
                ..Default::default()
            };
            std::thread::sleep(PAUSE);
            for crashed in [true, false] {
                let vm = made(&kvm);
                let vcpus = [0, 1].map(|id| vm.create_vcpu(id).expect("a processor"));
                let crash =
                    Crash::of(&of(if crashed { at } else { 0 }), &vcpus, None).expect("a counter");
                assert_eq!(crash.is_some(), crashed);
                state::restore_processor(&vcpus[0], &processor, &host, crash.as_ref())
                    .expect("processor 0 is restored");
                state::processor_as(&vcpus[1], &processor, 1, 2, crash.as_ref())
                    .expect("processor 1 is as processor 0");
                for (id, vcpu) in vcpus.iter().enumerate() {
                    let (before, shown, after) = pair(vcpu);
                    let passed = u128::from(before - at) * u128::from(khz) / u128::from(here);
                    let off = i128::from(shown) - i128::from(was) - passed as i128;
                    let unsure = i128::from((end - at) + (after - before) + 1000);
                    let pause = PAUSE.as_millis() as i128 * i128::from(khz);
                    match crashed {
                        true => assert!(
                            off.abs() <= unsure,
                            "processor {id} at {khz} kHz is {off} counts off, and {unsure} may be the test's own"
                        ),
                        false => assert!(
                            off < -pause || id == 1,
                            "a saved machine's counter stood still: {off}"
                        ),
                    }
                }
            }
        }
        assert!(rates > 0);
    }

    #[test]
    #[ignore = "needs /dev/kvm"]
    fn on_kvm_a_crash_before_a_reset_of_the_server_is_refused() {
        let kvm = Kvm::new().expect("KVM");
        let vm = made(&kvm);
        let vcpus = [vm.create_vcpu(0).expect("a processor")];
        let state = saved::State {
            chips: Some(saved::Chips {
                crashed_at: u64::MAX,
                ..Default::default()
            }),
            ..Default::default()
        };
        let why = Crash::of(&state, &vcpus, None).expect_err("no counter goes back");
        assert!(why.to_string().contains("was reset"), "{why}");
    }

    /// The numbers are worked out by hand from what KVM does: the ratio is
    /// cut to its bits, and so is the product. No server is needed that runs
    /// a machine at another rate than its own.
    #[test]
    fn a_count_is_scaled_as_kvm_does_it_with_32_and_with_48_bits() {
        let of = |bits, to, from, count| Scale { bits, to, from }.of(count);
        let count = 1_000_000_000_000_000;
        assert_eq!(of(0, 3_915_000, 4_350_000, count), count);
        assert_eq!(of(32, 3_915_000, 4_350_000, count), 899_999_999_906_867);
        assert_eq!(of(48, 3_915_000, 4_350_000, count), 899_999_999_999_998);
        assert_eq!(of(32, 2_900_000, 4_350_000, count), 666_666_666_511_446);
        assert_eq!(of(48, 2_900_000, 4_350_000, count), 666_666_666_666_664);
        // A counter that runs over its 64 bits goes on from 0.
        for bits in [32, 48] {
            assert_eq!(of(bits, 4_350_000, 2_900_000, 3 << 62), 1 << 61);
        }
    }

    #[test]
    fn kvm_s_clock_goes_on_only_where_it_is_the_date() {
        let told = |edx| {
            let leaf = kvm_bindings::kvm_cpuid_entry2 {
                function: 0x8000_0007,
                edx,
                ..Default::default()
            };
            saved::Processor {
                cpuid: vec![leaf.as_bytes().to_vec()],
                ..Default::default()
            }
        };
        assert!(steady(&[told(1 << 8), told(1 << 8)]).expect("its CPUID"));
        assert!(!steady(&[told(1 << 8), told(1 << 7)]).expect("its CPUID"));
        for line in [
            "console=ttyS0 ro",
            "clocksource=tsc",
            "tsc=reliable -- clocksource=x",
        ] {
            assert!(left_to_choose(line), "{line}");
        }
        for line in ["ro clocksource=kvm-clock", "tsc=unstable", "notsc ro"] {
            assert!(!left_to_choose(line), "{line}");
        }
        let second = 1_000_000_000;
        let mut crash = Crash {
            at: counter(),
            khz: 1000,
            counts: true,
        };
        // A count of 1 GHz or more is a second or more at 1 MHz soon.
        std::thread::sleep(PAUSE);
        assert_eq!(crash.clock(7 * second), 7 * second);
        crash.counts = false;
        assert!(crash.clock(7 * second) > 8 * second);
    }
}
