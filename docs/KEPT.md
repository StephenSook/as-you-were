# What a machine's monitor leaves behind

A monitor (`virtax-vmm`) that is told to keep its machine writes everything a new monitor needs into one directory while the machine runs. The bodies are the messages of `virtax/worker/vmm/proto/virtax/vmm/kept.proto`; this page says how the bytes lie in the files. All numbers are little-endian. The code is the authority: `virtax/worker/vmm/src/keep/record.rs` and `access.rs`.

## A record

Files `order`, `devices`, `serial`, `hotplug`, `processors`, `plugged`: one record each, in two slots.

| at | bytes | what |
|---|---|---|
| 0 | 8 | `virtax-k` |
| 8 | 4 | version, 1 |
| 12 | 4 | bytes of a slot, S |
| 64 | 24 | how many writes, the nanoseconds they took, the longest |
| 4096 | S | slot 0 |
| 4096 + S | S | slot 1 |

A slot: u64 number, u64 length of the body, 32 bytes SHA-256 over number, length and body, and at 64 the body. The number is 0 while the slot is written. The whole slot with the higher number is the record.

## The accesses

File `access`: the numbers of each processor's accesses to devices.

| at | bytes | what |
|---|---|---|
| 0 | 8 | `virtax-a` |
| 8 | 4 | version, 1 |
| 12 | 4 | processors |
| 64 | 4 each | words: the PCI address, the clock's index, vsock's next port, how the machine ended (0: it runs) |
| 4096 + 64 n | 24 | processor n: u64 begun, u64 finished, u64 the one carried out again (0: none) |

An access that changed a device stands with its answer (message `Access`) in the record of that device's new state, so that both are there or neither.

In the processor's `kvm_run`, the monitor sets `exit_reason |= 0x4b500000` when it has begun the access. KVM writes the field afresh at its next exit.

## What the new monitor is told of each processor

Message `Exit` of `kept.proto`, one for every processor of the machine, as the last kernel left it:

| field | from |
|---|---|
| `processor` | the processor's number in its machine, `vcpu->vcpu_id` |
| `reason` | `vcpu->run->exit_reason`, with the monitor's mark |
| `port`, `write`, `place`, `size`, `count`, `data` | `run->io` with its data at `run->io.data_offset` when the reason without the mark is 2, `run->mmio` when it is 6; `count` is 1 for memory |
| `part`, `parts` | `vcpu->mmio_cur_fragment` and `vcpu->mmio_nr_fragments`; 0 and 0 for a port |
| `open` | `vcpu->arch.pio.count != 0` for a port, `vcpu->mmio_needed` for memory |
| `instruction` | the processor's `rip` |
| `inside` | whether the processor was stopped inside the KVM_RUN call |

For any other reason the fields of the access stay empty. What is done then:

| the processor's last exit | done |
|---|---|
| a read that changed the device | the recorded answer is given, once |
| a read that changed nothing, or was not begun | the processor makes it again |
| a write to memory not carried out | the monitor makes it, once: the processor is past it |
| a write that was carried out | nothing |
| anything that does not fit together | the comeback is refused, with the reason |
