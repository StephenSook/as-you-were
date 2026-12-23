# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

Test servers and virtax itself:

- virtax alone loses a machine when its server's Linux crashes: the connection is reset and the machine starts from zero. Shown false by: `tests/rounds/plain.sh`, which then ends with 1.
- One panic is like another for what comes after it: a planted one (sysrq) stands for a real fault, and one by an interrupt from outside (NMI) shows that no program of the server is needed. Shown false by: `tests/qemu/servertest.sh`.
- virtax refuses addresses of its own networks, 10.64.0.0/10 and 10.255.0.0/16, for a server. The test servers are in 192.168.88.0/24. Shown false by: an `up` in such a network that comes up.
- virtax's installer goes by the version number alone: a changed program in a release with a known number is left out, and the installer says "already up to date". Each own build therefore gets a version made from its bytes. Shown false by: `tests/qemu/servertest.sh <n> <dir>`.
- A test server that is told of shadow stacks, but not of their saved state (qemu 8.2 with `migratable=off`), dies by itself: programs, or init, end with a fault at a shadow stack. When one program asked for such a stack while another one ran on the same processor, that was so in 5 of 5 servers, and in 0 of 5 each with `nousershstk` or without `migratable=off`. The test servers have both. Which program asks for one in a server with nothing to do is not known. Shown false by: `tests/qemu/servertest.sh`, whose control then stays alive.
- The package kdump-tools takes the second Linux for itself: on each start it loads its own crash kernel into the one place that there is, and after a crash it saves a dump and restarts the server. Next to it, nothing that lived through the crash stays alive. It has to be off (`systemctl mask kdump-tools kdump-tools-dump`). Shown false by: a server made with `--add kdump-tools` that crashes and is not restarted 20 s later.
- Of two `crashkernel=` arguments the last one counts, but one with `,high` loses to any without, wherever it stands. Shown false by: `/sys/kernel/kexec_crash_size` on a server made with `--add kdump-tools --append crashkernel=3G,high` that says more than 512 MiB.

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
