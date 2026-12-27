//! What a new monitor goes on with: what the last one kept of a machine, with what the crash wrote down of it.

use virtax_vmm::proto::saved;

/// Puts the crash's part of a machine into what its monitor kept. KVM has every processor that the machine may ever have,
/// and a machine's state those alone that are on: its new monitor makes the others anew.
pub fn complete(kept: &mut saved::State, crash: saved::State) -> Result<(), String> {
    if !crash.present.iter().copied().eq(0..kept.possible) {
        let (there, all) = (crash.present, kept.possible);
        return Err(format!("the crash has its processors {there:?}, and its monitor made {all}"));
    }
    let processors = crash.present.iter().zip(crash.processors);
    let on = processors.filter(|(id, _)| kept.present.contains(id));
    kept.processors = on.map(|(_, processor)| processor).collect();
    kept.chips = crash.chips;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    /// As a crash has a machine, each processor with its own number in it.
    fn crash(present: &[u32]) -> saved::State {
        let processors = present.iter().map(|id| saved::Processor { tsc_khz: *id, ..Default::default() }).collect();
        saved::State { present: present.into(), processors, chips: Some(Default::default()), ..Default::default() }
    }

    /// What it goes on with when the crash has `there` and its monitor knows of `possible`, with those `on` running.
    fn whole(there: &[u32], on: &[u32], possible: u32) -> Result<Vec<u32>, String> {
        let mut kept = saved::State { present: on.into(), possible, ..Default::default() };
        complete(&mut kept, crash(there))?;
        assert_eq!((&kept.present[..], kept.chips.is_some()), (on, true));
        Ok(kept.processors.iter().map(|processor| processor.tsc_khz).collect())
    }

    #[test]
    fn processors_that_are_off_are_left_out() {
        assert_eq!(whole(&[0, 1], &[0, 1], 2), Ok(vec![0, 1]));
        assert_eq!(whole(&[0, 1, 2, 3], &[0, 1], 4), Ok(vec![0, 1]));
        assert_eq!(whole(&[0, 1, 2, 3], &[0, 2], 4), Ok(vec![0, 2]));
    }

    #[test]
    fn a_crash_with_other_processors_is_not_the_machine_s() {
        for there in [&[0, 1][..], &[0, 1, 2], &[0, 1, 3, 4], &[0, 1, 2, 3, 4], &[]] {
            assert!(whole(there, &[0, 1], 4).is_err(), "{there:?}");
        }
    }
}
