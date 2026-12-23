# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- RDMA is unencrypted. Use a private storage network. The node key admits a node to the keeper. A node with that key is trusted.
- The software card tests live Linux guests and fixed file mappings. They do not show that a card can still read kept memory after a kernel crash.
