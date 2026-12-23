# Assumptions

In work. One line per belief about virtax, the Linux kernel or the hardware, with the test that could show it to be false.

- virtax alone loses a machine when its server's Linux crashes: the connection is reset and the machine starts from zero. Shown false by: `tests/rounds/plain.sh`, which then ends with 1.
- One panic is like another for what comes after it: a planted one (sysrq) stands for a real fault, and one by an interrupt from outside (NMI) shows that no program of the server is needed. Shown false by: `tests/qemu/servertest.sh`.
- virtax refuses addresses of its own networks, 10.64.0.0/10 and 10.255.0.0/16, for a server. The test servers are in 192.168.88.0/24. Shown false by: an `up` in such a network that comes up.
