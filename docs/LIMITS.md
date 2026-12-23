# Limits

In work. What this does not do, and what it costs.

- A continuous guest without a crash is a control only. The witness checks an honest guest from outside. A party that controls the guest or can rewrite all caller files is outside this test.
- The Linux test harness needs private storage with user extended attributes, process file descriptors and permission to create a network namespace. Setup allows 600 seconds, a whole crash round 300 and shutdown 30. A request that is on its way when the server dies gets 120 seconds. It is given up earlier only for a reset of the connection or for a second look, over a new connection, that shows a new start of the guest. An unverified resource stays in the journal. <!-- not a result: configured deadlines -->
- When the server is proven back and a request got no answer for the whole 120 seconds, the round is a FAIL: guest_silent if a new connection finds nothing either, connection_silent if it finds the same guest. A server that does not come back leaves the round INCOMPLETE.
- A crash counts only if a request of the caller was sent after the order to crash and before the crash was seen. Else it met a silent connection and the round is INCOMPLETE.
- Results of earlier versions of the witness are in results/superseded and count for nothing. The caller's relative times come from the raw clock. A failed recovery has no pause duration. New rounds scan the fresh console even after an error and count platform faults as INVALID.
- The seeded rounds cover one isolated QEMU server. A planted panic on plain virtax is a negative control. Cluster and physical recovery need separate evidence.
- Stock tests use a private, disposable bridge. The database guests accept connections without passwords there. Never attach the bridge to a shared network. The long curl session sends Redis PING commands over one TCP connection.
- The stock runs record the parent commit and per-file source hashes. The earlier attempt stopped during a PostgreSQL read. The next attempt checks table existence separately. A fresh read cannot restore an earlier connection.
- The caller uses `vx port` and a second TCP connection opened by the guest. `vx host` connections on ports 80, 443 and 53 end in the ingress process and cannot survive its loss.
- A synchronized write and readback test guest disk progress. They do not test a power failure. A fresh boot can read that disk and still fail the memory check.
- Session, base image and allowlist folders must belong to the caller with mode 0700. Each overlay needs the expected SHA-256 of its base, checked again at creation.
- The comparison uses two sets of measurements on the same plain QEMU server. It measures variation on a shared computer. The warm measurements exclude setup. The guest file test times the write and fsync together. Pipeline replies share a send time. The many-client test sends once per socket before reading.
