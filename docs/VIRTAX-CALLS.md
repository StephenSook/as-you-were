# What this uses and changes in virtax

In work. One line per virtax function that is called or changed on the path of a crash: file, line, and what breaks without it.

- `worker/bin/src/work.rs`, `pass`: calls `take_back` before it hands out work and before the worker answers whether it runs a machine, and hands out none for a machine that is left alone. Without it a machine that did not come back is started from its disks at once.
- `worker/bin/src/work.rs`, `start_now`: reads the machine's file once more. Without it any other way to a start would pass it by.
- `worker/bin/src/work.rs`, `take_in`: a monitor that waits for its machine's state is not ended, and one that was started for a machine is not taken as a spare one, while the machine has its file. Without it a worker that starts too early ends the machine that is about to come back.
- `worker/bin/src/work.rs`, `in_use`: the disks of a machine that is left alone stay held here. Without it they are let go as idle.
