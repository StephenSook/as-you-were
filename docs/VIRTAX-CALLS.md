# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `virtax/worker/vmm/src/vm/virtio/net.rs`, `Net::start_pair`, `quiesce` and `reset` (changed): for a strict machine the transmit ring is not given to vhost, and a thread of the monitor serves it (`vm/virtio/held.rs`, new). Without it a frame leaves the moment the machine sends it. A machine that is not strict takes the same calls in the same order as before.
- `virtax/worker/vmm/src/vm/mod.rs`, `Vm::start_gated` and `Vm::prepare_gated` (new), `Maker::net` (changed): hand the gate to each net of a strict machine. `Vm::start`, `Vm::start_paused` and `Vm::prepare` are as before.
- `virtax/worker/vmm/src/orders.rs` and `orders/gate.rs` (new), `main.rs`: the monitor serves `virtax.vmm.gate.Gate` beside `virtax.vmm.Vmm` on the same socket. Without it nothing can close or open a gate. See `docs/HOLD.md`.
- `virtax/worker/vmm/proto/virtax/vmm/saved.proto`, `Device.held` (new field 10) with `Net::save_more` and `Net::restore_more` in `vm/virtio/net.rs` (new): a strict machine's state says for each transmit queue how it stood at the gate and under which owner numbers. Without it a monitor that takes the machine over cannot tell which waiting frames it may send, and a monitor without a gate would let them leave unheld; both now refuse such a state by name.
- `virtax/worker/vmm/src/orders.rs`, `console`, `call`, `gain` and `resume` (changed): for a strict machine the console, every call but `Init/Begin` and `Init/Stop`, and a file shared later are refused by name, and a machine whose gate is refused is not set running again. Without it bytes of the machine's programs would leave beside the gate.
