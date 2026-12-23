# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- KVM names an access in `kvm_run` before it moves the processor past a write to memory or a string of OUTs, stands on every other access until the next KVM_RUN took the answer, and clears the exit's reason only then (arch/x86/kvm/x86.c). Shown false by: `virtax/worker/vmm/tests/kept.rs`, a byte read twice or a write lost.
- What a processor has written is seen by the next kernel although it was never flushed: a warm start of the second Linux does not throw the caches away. Shown false by: the rounds with a real crash.
- Two disks are the same disk when the name is the same, the size has not shrunk, and the rest of the configuration and every feature the machine knew are there. Shown false by: a disk that was made anew under the same name with the same size.
- What a machine's disk still has open is what its storage server's table marks, and what lies behind that in the ring. The used index alone does not say it, because requests are answered in another order than they came. Shown false by: `tests/rounds/monitor.sh`, and its control `IndexAlone`, which goes wrong with the index alone.
