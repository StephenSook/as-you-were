# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

Network after a crash:

- Whoever puts virtax' maps back runs the same build of virtax as the server did: values are copied as bytes. A map with
  another size of key or value is refused, another meaning of the same size is not seen. `tests/rounds/network.sh`.
- What `virtax-worker` finds in a second Linux is what it finds after a mere restart, when the list of
  `tests/rounds/objects.py` is the same. Shown for the list; that the worker then changes nothing is not tested yet.
- A connection that a machine opened goes on when the new kernel is given its entry with the same address and port in the
  translation, and is told not to judge packets by their numbers. Seen on kernel 7.0 after a real crash, by hand
  (`results/net`); a round of this repository that repeats it is still missing.
- The dead kernel's table of connections is read out of its memory by the second Linux (`raise/net/src/dead.rs`), so no code
  for it runs in the kernel that dies. Addresses and the places of structure members are asked from the healthy kernel and
  hold for its build id and its present start alone; with another one nothing is read. A module `nf_conntrack` that is
  taken out and loaded again after `raise-net take` lies elsewhere, and then its table is not found or is refused.
- The packet programs' own maps are read the same way (`raise/net/src/hash.rs`): the kernel's list of maps by number
  (`map_idr`), the rows of a hash map, and the hash that kernel 7.0 works out from a key (`jhash2`). An entry whose hash is
  not that of its key is taken for damaged, so a kernel with another hash gives no connections back and never wrong ones.
- The clock of the dead kernel is taken from its last tick (`timekeeper_data`). The packet programs read it in between, so
  a time up to a minute after that is believed.
