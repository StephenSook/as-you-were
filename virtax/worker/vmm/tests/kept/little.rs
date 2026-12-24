//! Machines that are one short program each, and say what they saw in their
//! memory, which is a file here: a wrong value is found without their help.

use std::fs::File;
use std::os::unix::fs::FileExt;
use std::path::{Path, PathBuf};

/// Where the image lies: a page of code, the two pages of its page tables,
/// and a page of the bytes 0 to 255 over and over.
const IMAGE: u64 = 0x10_0000;
const TABLES: u64 = IMAGE + 0x1000;
const BYTES: u64 = IMAGE + 0x3000;
/// Where a program counts, and where it writes what it was given.
const COUNT: u64 = 0x1f_f000;
const WRONG: u64 = COUNT + 8;
const LOG: u64 = 0x20_0000;
/// The interrupt line in the configuration of the machine's first device.
pub const REGISTER: u64 = 0xe000_0000 + (1 << 15) + 0x3c;

macro_rules! program {
    ($name:ident, $code:literal) => {
        mod $name {
            std::arch::global_asm!(
                concat!(".pushsection .rodata.", stringify!($name), ", \"a\""),
                concat!(".globl kept_", stringify!($name)),
                concat!(".globl kept_", stringify!($name), "_end"),
                concat!("kept_", stringify!($name), ":"),
                "mov eax, {tables}",
                "mov cr3, rax",
                "mov ebp, {count}",
                "xor ebx, ebx",
                $code,
                concat!("kept_", stringify!($name), "_end:"),
                ".popsection",
                tables = const super::TABLES,
                count = const super::COUNT,
            );
        }
    };
}

// Reads the serial port's input as fast as it can.
program!(
    reads,
    "
    mov edi, 0x200000
2:  mov edx, 0x3fd
3:  in al, dx
    test al, 1
    jz 3b
    mov edx, 0x3f8
    in al, dx
    mov [rdi + rbx], al
    inc rbx
    mov [rbp], rbx
    jmp 2b
"
);

// The same, eight at a time by one instruction.
program!(
    reads_strings,
    "
    mov edi, 0x200000
    cld
2:  mov edx, 0x3fd
3:  in al, dx
    test al, 1
    jz 3b
    mov edx, 0x3f8
    mov ecx, 8
    rep insb
    mov rbx, rdi
    sub rbx, 0x200000
    mov [rbp], rbx
    jmp 2b
"
);

// Writes a register of a device, and reads it back.
program!(
    writes,
    "
    mov esi, 0xe000803c
2:  inc rbx
    mov [rsi], bl
    mov al, [rsi]
    cmp al, bl
    je 3f
    inc qword ptr [rbp + 8]
3:  mov [rbp], rbx
    jmp 2b
"
);

// Writes a register of the serial port, and reads it back.
program!(
    writes_port,
    "
    mov edx, 0x3ff
2:  inc rbx
    mov al, bl
    out dx, al
    in al, dx
    cmp al, bl
    je 3f
    inc qword ptr [rbp + 8]
3:  mov [rbp], rbx
    jmp 2b
"
);

// Writes to the serial port, a byte that says its place at a time, no faster
// than the console hands them on.
program!(
    says,
    "
    mov edx, 0x3f8
2:  mov al, bl
    out dx, al
    inc rbx
    mov [rbp], rbx
    mov ecx, 20000
3:  pause
    loop 3b
    jmp 2b
"
);

// The same, seven bytes by one instruction.
program!(
    writes_strings,
    "
    cld
2:  mov esi, 0x103000
    movzx eax, bl
    add rsi, rax
    mov edx, 0x3f8
    mov ecx, 7
    rep outsb
    add rbx, 7
    mov [rbp], rbx
    mov ecx, 20000
3:  pause
    loop 3b
    jmp 2b
"
);

// Takes the time of one access after the other: a read of a port, a write to
// one, a read of a register in memory and a write to it, and writes each
// down in ticks.
program!(
    timed,
    "
    mov edi, 0x200000
    mov esi, 0xe000803c
2:  rdtscp
    lfence
    mov r8d, eax
    mov edx, 0x3fd
    in al, dx
    rdtscp
    lfence
    mov r9d, eax
    sub eax, r8d
    mov [rdi + rbx * 4], eax
    mov edx, 0x3ff
    mov eax, ebx
    rdtscp
    lfence
    mov r8d, eax
    mov edx, 0x3ff
    out dx, al
    rdtscp
    lfence
    sub eax, r8d
    mov [rdi + rbx * 4 + 0x100000], eax
    rdtscp
    lfence
    mov r8d, eax
    mov al, [rsi]
    rdtscp
    lfence
    sub eax, r8d
    mov [rdi + rbx * 4 + 0x200000], eax
    rdtscp
    lfence
    mov r8d, eax
    mov [rsi], bl
    rdtscp
    lfence
    sub eax, r8d
    mov [rdi + rbx * 4 + 0x300000], eax
    inc rbx
    mov [rbp], rbx
    cmp ebx, 0x40000
    jb 2b
3:  hlt
    jmp 3b
"
);

// Counts until a byte is typed, and starts itself again then.
program!(
    restarts,
    "
2:  inc rbx
    mov [rbp], rbx
    mov edx, 0x3fd
    in al, dx
    test al, 1
    jz 2b
    mov al, 0xfe
    out 0x64, al
3:  hlt
    jmp 3b
"
);

unsafe extern "C" {
    static kept_restarts: u8;
    static kept_restarts_end: u8;
    static kept_timed: u8;
    static kept_timed_end: u8;
    static kept_reads: u8;
    static kept_reads_end: u8;
    static kept_reads_strings: u8;
    static kept_reads_strings_end: u8;
    static kept_writes: u8;
    static kept_writes_end: u8;
    static kept_writes_port: u8;
    static kept_writes_port_end: u8;
    static kept_says: u8;
    static kept_says_end: u8;
    static kept_writes_strings: u8;
    static kept_writes_strings_end: u8;
}

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Program {
    Reads,
    ReadsStrings,
    Writes,
    WritesPort,
    Says,
    WritesStrings,
    Restarts,
    Timed,
}

/// What `Program::Timed` takes the time of, in its order, and how often.
pub const TIMED: [&str; 4] = [
    "a port's read",
    "a port's write",
    "a register's read",
    "a register's write",
];
pub const TIMES: u64 = 0x40000;

impl Program {
    fn code(self) -> &'static [u8] {
        // SAFETY: each pair of symbols encloses one program above.
        unsafe {
            let (from, to) = match self {
                Self::Reads => (&raw const kept_reads, &raw const kept_reads_end),
                Self::ReadsStrings => (
                    &raw const kept_reads_strings,
                    &raw const kept_reads_strings_end,
                ),
                Self::Writes => (&raw const kept_writes, &raw const kept_writes_end),
                Self::WritesPort => (&raw const kept_writes_port, &raw const kept_writes_port_end),
                Self::Says => (&raw const kept_says, &raw const kept_says_end),
                Self::WritesStrings => (
                    &raw const kept_writes_strings,
                    &raw const kept_writes_strings_end,
                ),
                Self::Restarts => (&raw const kept_restarts, &raw const kept_restarts_end),
                Self::Timed => (&raw const kept_timed, &raw const kept_timed_end),
            };
            std::slice::from_raw_parts(from, usize::try_from(to.offset_from(from)).unwrap())
        }
    }

    /// Writes the program as a kernel that is an ELF file.
    pub fn kernel(self, directory: &Path) -> PathBuf {
        assert_eq!(REGISTER, 0xe000_803c);
        assert_eq!((LOG, BYTES), (0x20_0000, 0x10_3000));
        let mut image = self.code().to_vec();
        assert!(image.len() < 0x1000);
        image.resize(0x1000, 0);
        let mut table = |entry: &dyn Fn(u64) -> u64| {
            image.extend((0..512).flat_map(|index| entry(index).to_le_bytes()));
        };
        table(&|index| if index == 0 { (TABLES + 0x1000) | 3 } else { 0 });
        table(&|index| (index << 30) | 0x83);
        image.extend((0..0x1000).map(|byte| byte as u8));

        let mut file = b"\x7fELF\x02\x01\x01\0\0\0\0\0\0\0\0\0".to_vec();
        file.extend([2u16, 62].iter().flat_map(|word| word.to_le_bytes()));
        file.extend(1u32.to_le_bytes());
        for word in [IMAGE, 64, 0] {
            file.extend(word.to_le_bytes());
        }
        file.extend(0u32.to_le_bytes());
        for half in [64u16, 56, 1, 0, 0, 0] {
            file.extend(half.to_le_bytes());
        }
        file.extend([1u32, 7].iter().flat_map(|word| word.to_le_bytes()));
        let length = image.len() as u64;
        for word in [0x1000, IMAGE, IMAGE, length, length, 0x1000] {
            file.extend(word.to_le_bytes());
        }
        file.resize(0x1000, 0);
        file.extend(image);
        let path = directory.join("little");
        std::fs::write(&path, file).unwrap();
        path
    }
}

/// What the machine wrote into its memory: the file, and where it begins.
pub struct Said(File, u64);

impl Said {
    pub fn of(memory: &Path) -> Self {
        Self(File::open(memory).unwrap(), 0)
    }

    /// The memory of `size` bytes that a vmm holds in its own.
    pub fn in_process(process: u32, size: u64) -> Self {
        let maps = std::fs::read_to_string(format!("/proc/{process}/maps")).unwrap();
        let memory = maps.lines().find_map(|line| {
            let (from, to) = line.split(' ').next()?.split_once('-')?;
            let [from, to] = [from, to].map(|at| u64::from_str_radix(at, 16).unwrap());
            (to - from == size).then_some(from)
        });
        let file = File::open(format!("/proc/{process}/mem")).unwrap();
        Self(file, memory.expect("the vmm holds the machine's memory"))
    }

    fn word(&self, at: u64) -> u64 {
        let mut bytes = [0; 8];
        self.0.read_exact_at(&mut bytes, self.1 + at).unwrap();
        u64::from_le_bytes(bytes)
    }

    pub fn count(&self) -> u64 {
        self.word(COUNT)
    }

    pub fn wrong(&self) -> u64 {
        self.word(WRONG)
    }

    /// The first `count` bytes it was given.
    pub fn given(&self, count: u64) -> Vec<u8> {
        let mut bytes = vec![0; usize::try_from(count).unwrap()];
        self.0.read_exact_at(&mut bytes, self.1 + LOG).unwrap();
        bytes
    }
    /// The ticks `TIMED[which]` took, each time.
    pub fn ticks(&self, which: usize) -> Vec<u32> {
        let mut bytes = vec![0; usize::try_from(TIMES * 4).unwrap()];
        let at = LOG + 0x10_0000 * which as u64;
        self.0.read_exact_at(&mut bytes, self.1 + at).unwrap();
        let (ticks, _) = bytes.as_chunks::<4>();
        ticks
            .iter()
            .map(|ticks| u32::from_le_bytes(*ticks))
            .collect()
    }
}
