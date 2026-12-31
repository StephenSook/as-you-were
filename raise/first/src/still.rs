//! Whether every processor of the dead kernel has stopped. The kernel module writes it down in the crash path:
//! virtax/worker/kernel/c/still.h has the layout.

/// The bytes at the start of the crash path's room that are read here.
pub const ROOM: usize = 128 << 10;
const TABLE: usize = 4096;
const MAGIC: u64 = 0x314c_4c49_5453_5856;
const ASKED: u32 = 2;

/// All have stopped.
#[derive(Debug, PartialEq, Eq)]
pub struct Stopped {
    pub processors: usize,
    /// The number, in the dead kernel, of the processor that ran the crash path.
    pub crashed: u32,
    /// What the time counter said when the stop began, and how many times it counts in a millisecond.
    pub asked: u64,
    pub khz: u32,
    /// It did not crash: somebody had ordered the change to this Linux (`raise patch`).
    pub planned: bool,
}

/// Judges the answers. Whatever is not plainly good is a reason not to go on.
pub fn judge(raw: &[u8], number: u64) -> Result<Stopped, String> {
    if raw.len() != ROOM {
        return Err(format!("the place of the answers has {} bytes, not {ROOM}", raw.len()));
    }
    if long(raw, 0) != MAGIC {
        return Err("nothing in kept memory says which processors stopped".into());
    }
    if long(raw, 8) != number {
        return Err("the answers of the processors belong to another load of the kernel module".into());
    }
    let size = word(raw, 16) as usize;
    if size == 0 || size > (ROOM - TABLE) / 8 {
        return Err(format!("the answers name {size} processors, which cannot be"));
    }
    if word(raw, 20) != ASKED {
        return Err("the dead kernel never told its processors to stop".into());
    }
    let crashed = word(raw, 24);
    let yes = number as u32;
    let mut processors = 0;
    let mut silent = Vec::new();
    for at in 0..size {
        let apic = word(raw, TABLE + 8 * at);
        match word(raw, TABLE + 8 * at + 4) {
            0 => {}
            answer if answer == yes => processors += 1,
            answer if answer == !yes => silent.push(format!("processor {at} (APIC {apic})")),
            other => return Err(format!("the answer of processor {at} is {other:#x}, which is no answer")),
        }
    }
    if !silent.is_empty() {
        return Err(format!("{} did not answer the stop", silent.join(", ")));
    }
    if crashed as usize >= size || word(raw, TABLE + 8 * crashed as usize + 4) != yes {
        return Err(format!("the processor that crashed is given as {crashed}, and that one was not running"));
    }
    Ok(Stopped { processors, crashed, asked: long(raw, 32), khz: word(raw, 28), planned: word(raw, 40) == 1 })
}

/// The processor that this server starts with, by its APIC id, when this Linux runs on another one. Starting it from
/// here would reset the server, so Linux leaves it asleep, and only the kernel's log says so.
pub fn asleep(log: &str) -> Option<u32> {
    let (before, _) = log.split_once("Crash kernel detected. Disabling real BSP")?;
    let (_, two) = before.rsplit_once("Boot CPU APIC ID not the first enumerated APIC ID: ")?;
    let (_, first) = two.lines().next()?.split_once(" != ")?;
    u32::from_str_radix(first.trim(), 16).ok()
}

fn word(raw: &[u8], at: usize) -> u32 {
    let mut bytes = [0; 4];
    bytes.copy_from_slice(&raw[at..at + 4]);
    u32::from_le_bytes(bytes)
}

fn long(raw: &[u8], at: usize) -> u64 {
    u64::from(word(raw, at)) | u64::from(word(raw, at + 4)) << 32
}

#[cfg(test)]
mod tests {
    use super::*;

    const NUMBER: u64 = 0x1122_3344_5566_7788;

    fn put(raw: &mut [u8], at: usize, value: u32) {
        raw[at..at + 4].copy_from_slice(&value.to_le_bytes());
    }

    /// Eight places, processors 0 to 3 started and stopped, 1 crashed.
    fn good() -> Vec<u8> {
        let mut raw = vec![0; ROOM];
        raw[..8].copy_from_slice(b"VXSTILL1");
        raw[8..16].copy_from_slice(&NUMBER.to_le_bytes());
        put(&mut raw, 16, 8);
        put(&mut raw, 20, 2);
        put(&mut raw, 24, 1);
        put(&mut raw, 28, 2_994_374);
        raw[32..40].copy_from_slice(&77u64.to_le_bytes());
        for at in 0..4 {
            put(&mut raw, TABLE + 8 * at, 2 * at as u32);
            put(&mut raw, TABLE + 8 * at + 4, NUMBER as u32);
        }
        raw
    }

    fn refused(change: impl FnOnce(&mut Vec<u8>)) -> String {
        let mut raw = good();
        change(&mut raw);
        judge(&raw, NUMBER).expect_err("it must be refused")
    }

    #[test]
    fn all_stopped() {
        let stopped = Stopped { processors: 4, crashed: 1, asked: 77, khz: 2_994_374, planned: false };
        assert_eq!(judge(&good(), NUMBER), Ok(stopped));
    }

    #[test]
    fn a_change_that_was_ordered_is_no_crash() {
        let mut raw = good();
        put(&mut raw, 40, 1);
        assert!(judge(&raw, NUMBER).expect("all stopped").planned);
        // Whether all stopped counts as much then.
        put(&mut raw, TABLE + 4, !(NUMBER as u32));
        judge(&raw, NUMBER).expect_err("one is silent");
    }

    #[test]
    fn the_processor_that_stays_asleep_is_named() {
        let log = "<6>[    0.000000] CPU topo: Max. logical packages:   1\n\
                   <4>[    0.000000] CPU topo: Boot CPU APIC ID not the first enumerated APIC ID: 2 != 1a\n\
                   <4>[    0.000000] CPU topo: Crash kernel detected. Disabling real BSP to prevent machine INIT\n";
        assert_eq!(asleep(log), Some(0x1a));
        // This Linux runs on that one, or the firmware names them in another order.
        assert_eq!(asleep(""), None);
        assert_eq!(asleep(&log.replace("Crash kernel detected", "FW")), None);
    }

    #[test]
    fn the_silent_ones_are_named() {
        let silent = |raw: &mut Vec<u8>, at: usize| put(raw, TABLE + 8 * at + 4, !(NUMBER as u32));
        assert_eq!(refused(|raw| silent(raw, 3)), "processor 3 (APIC 6) did not answer the stop");
        assert_eq!(
            refused(|raw| {
                silent(raw, 0);
                silent(raw, 2);
            }),
            "processor 0 (APIC 0), processor 2 (APIC 4) did not answer the stop"
        );
        // One in the last place of the table counts as much as the others.
        assert_eq!(refused(|raw| silent(raw, 7)), "processor 7 (APIC 0) did not answer the stop");
    }

    #[test]
    fn answers_of_another_life_do_not_count() {
        let error = judge(&good(), NUMBER + 1).expect_err("another number");
        assert!(error.contains("another load"), "{error}");
        // The head is of this life, but one answer is an old one.
        assert!(refused(|raw| put(raw, TABLE + 12, 0x1234_5678)).contains("0x12345678, which is no answer"));
    }

    #[test]
    fn a_record_that_is_not_whole_is_refused() {
        assert!(refused(|raw| raw[0] = 0).contains("nothing in kept memory"));
        assert!(refused(|raw| raw.truncate(4096)).contains("4096 bytes"));
        assert!(refused(|raw| put(raw, 16, 0)).contains("0 processors"));
        assert!(refused(|raw| put(raw, 16, u32::MAX)).contains("4294967295 processors"));
        assert!(refused(|raw| put(raw, 20, 1)).contains("never told"));
        assert!(refused(|raw| put(raw, 24, u32::MAX)).contains("4294967295"));
        assert!(refused(|raw| put(raw, 24, 5)).contains("given as 5"));
    }

    #[test]
    fn the_layout_is_the_modules() {
        let header = include_str!("../../../virtax/worker/kernel/c/still.h");
        let source = include_str!("../../../virtax/worker/kernel/c/still.c");
        for line in ["VIRTAX_STILL_ROOM (128UL << 10)", "VIRTAX_STILL_TABLE 4096", "0x314c4c4954535856ULL"] {
            assert!(header.contains(line), "{line}");
        }
        assert_eq!(MAGIC.to_le_bytes(), *b"VXSTILL1");
        assert!(source.contains("~(u32)head->number"));
        let mut at = 0;
        let mut fields = Vec::new();
        let body = header.split("struct virtax_still_head {").nth(1).expect("the head");
        for line in body.split('}').next().expect("its end").lines().map(str::trim) {
            let size = if line.starts_with("u64 ") { 8 } else { 4 };
            if let Some(name) = line.strip_prefix("u64 ").or(line.strip_prefix("u32 ")) {
                fields.push((name.trim_end_matches(';'), at));
                at += size;
            }
        }
        let read = [
            ("magic", 0),
            ("number", 8),
            ("size", 16),
            ("state", 20),
            ("crashed", 24),
            ("khz", 28),
            ("asked", 32),
            ("planned", 40),
            ("unused", 44),
        ];
        assert_eq!(fields, read);
    }
}
