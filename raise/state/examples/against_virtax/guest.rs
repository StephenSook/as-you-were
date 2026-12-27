//! What the machine runs: it fills its registers, has its timer, its other processors and its devices interrupt it,
//! and counts what came.

use std::arch::global_asm;

/// What a processor of the machine is told, and where it counts. Its address is in RDI all the time.
#[repr(C)]
#[derive(Default)]
pub struct Orders {
    pub rounds: u64,
    pub interrupts: u64,
    /// The timer's mode and vector, and its count; with a deadline, how far off that is.
    pub timer: u32,
    pub count: u32,
    /// Whether it may use PKRU, and what it writes there.
    pub has_pkru: u32,
    pub pkru: u32,
    /// The processor it interrupts.
    pub other: u32,
    pub reserved: u32,
    pub debug: [u64; 4],
}

global_asm!(
    r#"
    .globl trial_guest, trial_guest_interrupt, trial_guest_end
trial_guest:
    mov ecx, 0x1b
    rdmsr
    or eax, 0xc00
    wrmsr
    xor edx, edx
    mov ecx, 0x80f
    mov eax, 0x1ff
    wrmsr
    mov ecx, 0x83e
    mov eax, 0xb
    wrmsr
    mov ecx, 0x832
    mov eax, [rdi + 16]
    wrmsr
    mov ecx, 0x838
    mov eax, [rdi + 20]
    wrmsr
    call 5f
    mov eax, -1
    mov edx, -1
    xrstor64 [rsi]
    cmp dword ptr [rdi + 24], 0
    je 1f
    xor ecx, ecx
    xor edx, edx
    mov eax, [rdi + 28]
    wrpkru
1:  mov rax, [rdi + 40]
    mov dr0, rax
    mov rax, [rdi + 48]
    mov dr1, rax
    mov rax, [rdi + 56]
    mov dr2, rax
    mov rax, [rdi + 64]
    mov dr3, rax
    sti
2:  inc qword ptr [rdi]
    test qword ptr [rdi], 0x3ff
    jnz 2b
    mov ecx, 0x830
    mov edx, [rdi + 32]
    mov eax, 0x4041
    wrmsr
    out 0x80, al
    hlt
    jmp 2b
    /* With a deadline the timer has to be set anew each time. */
5:  mov ecx, [rdi + 16]
    and ecx, 0x60000
    cmp ecx, 0x40000
    jne 6f
    rdtsc
    add eax, [rdi + 20]
    adc edx, 0
    mov ecx, 0x6e0
    wrmsr
6:  ret
trial_guest_interrupt:
    push rax
    push rcx
    push rdx
    inc qword ptr [rdi + 8]
    call 5b
    mov ecx, 0x80b
    xor eax, eax
    xor edx, edx
    wrmsr
    pop rdx
    pop rcx
    pop rax
    iretq
trial_guest_end:
"#
);

unsafe extern "C" {
    static trial_guest: u8;
    static trial_guest_interrupt: u8;
    static trial_guest_end: u8;
}

/// The program, and where in it its interrupts go.
pub fn program() -> (&'static [u8], u64) {
    let (start, interrupt, end) =
        (&raw const trial_guest, &raw const trial_guest_interrupt, &raw const trial_guest_end);
    // SAFETY: the three names are in one piece of code above, in this order.
    let code = unsafe { std::slice::from_raw_parts(start, end.addr() - start.addr()) };
    (code, (interrupt.addr() - start.addr()) as u64)
}
