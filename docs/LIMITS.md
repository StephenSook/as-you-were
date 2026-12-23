# Limits

In work. What this does not do, and what it costs.

- The test servers are virtual computers. KVM shows them no AVIC, so what a machine does with AVIC on is not tried by any round on them, only on a real server.
- The test servers have no shadow stacks, neither for programs nor in the kernel line. A real server may have them.
- A continuous guest without a crash is a control only. The witness checks an honest guest from outside. A party that controls the guest or can rewrite all caller files is outside this test.
- The Linux test harness needs private storage with user extended attributes, process file descriptors and permission to create a network namespace. Setup allows 600 seconds, recovery 120 and shutdown 30. An unverified resource stays in the journal. <!-- not a result: configured deadlines -->
- Archived control dates are the commit times. The caller's relative times come from the raw clock. A failed recovery has no pause duration. Only excerpts remain for older controls. New rounds scan the fresh console even after an error and count platform faults as INVALID. The archive lacks a server CPU reading and image hashes.
- The seeded rounds cover one isolated QEMU server. A planted panic on plain virtax is a negative control. Cluster and physical recovery need separate evidence.
- Stock tests use a private, disposable bridge. The database guests accept connections without passwords there. Never attach the bridge to a shared network. The long curl session sends Redis PING commands over one TCP connection.
- The stock runs record the parent commit and per-file source hashes. The earlier attempt stopped during a PostgreSQL read. The next attempt checks table existence separately. A fresh read cannot restore an earlier connection.
- The caller uses `vx port` and a second TCP connection opened by the guest. `vx host` connections on ports 80, 443 and 53 end in the ingress process and cannot survive its loss.
- A synchronized write and readback test guest disk progress. They do not test a power failure. A fresh boot can read that disk and still fail the memory check.
- Session, base image and allowlist folders must belong to the caller with mode 0700. Each overlay needs the expected SHA-256 of its base, checked again at creation.
- The comparison uses two sets of measurements on the same plain QEMU server. It measures variation on a shared computer. The warm measurements exclude setup. The guest file test times the write and fsync together. Pipeline replies share a send time. The many-client test sends once per socket before reading.
- The storage box stays up. The plain cluster waits two seconds after the latest panic confirmation before it accepts a new reply. An old kernel can still answer while the other processors stop.
