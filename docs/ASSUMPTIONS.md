# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

Network after a crash:

- Whoever puts virtax' maps back runs the same build of virtax as the server did: values are copied as bytes. A map with
  another size of key or value is refused, another meaning of the same size is not seen. `tests/rounds/network.sh`.
- What `virtax-worker` finds in a second Linux is what it finds after a mere restart, when the list of
  `tests/rounds/objects.py` is the same. Shown for the list; that the worker then changes nothing is not tested yet.
- A connection that a machine opened goes on when the new kernel is given its entry with the same address and port in the
  translation, and is told not to judge packets by their numbers. Seen on kernel 7.0 after a real crash, by hand; a round
  of this repository that repeats it is still missing.
