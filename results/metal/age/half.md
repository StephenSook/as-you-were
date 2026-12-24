# Two rows "WENT BACK" before any crash, and why they are the meter's

Seen 2026-12-24T10:59:27Z: on two connections to the machine "memory", at 10:34:13Z, "done" fell from 570,784,768 to 284,536,576 in one answer, because its second half read 0. All clocks went on, "first" rose, and the next answers are higher again. No server had crashed.
Cause: guest.py lets two processes write their counters with struct.pack_into into shared memory, and that writes zeros over the place before it writes the numbers. half.py shows it with nothing else around it: 549,191 of 7,321,718 readings saw a 0, none saw another smaller number (half.txt).
The machine runs and is not changed. The rule from now on, before the crash as after it: such a row is set aside and counted only when it is the machine "memory", exactly one of the two halves is 0, all three clocks and the age went on, and a later answer of the same connection is above the one before. Everything else that goes back is bad.
