# Set aside

These rounds ran with earlier versions of the witness. Their files lack things that the present judge asks for, so it calls them INCOMPLETE or can only read a failure from them. No fact, count or page uses them. They stay because they happened.

- witness-identity: one connection only, nothing measured of processors, timer, disk and console.
- witness-traffic, witness-seeded, witness-rounds: the same, with a seeded order and planted crashes.
- witness-duplex: both connections and the devices, but one timer for all processors and no server record.
- witness-checks: the same with a server record, but its date is the time of the commit (source.json) and its server console was not scanned for faults of the test computer.
- stock-one, stock-two: stock database clients beside the earlier witness, with one timer for all processors.
- witness-schema-3: twelve rounds with a timer for each processor. The console check read the guest's own log, a new guest could learn the chosen word, and the time of a crash was the time of the order. An `offset_ms` in them is that of the order.
- vx-a-2: a machine of virtax's. Everything of it went on, but the second Linux had not named itself on the server's console, so the judges do not know that it was one (missing_crash_record).
- vx-b-1: another server of that kind. The caller had stopped asking just before the server was dead, so no request was on its way in the crash (no_request_met_the_crash). The judge of that day let it pass, the present one does not. Its 402 ms are not the pause: the machine went on after 4124 ms.
- vx-b-2, vx-b-3, vx-c-1, vx-d-1, vx-e-1 to vx-e-3, vx-f-1, vx-f-2, vx-g-1, vx-g-2: crashes of a server with machines of virtax's on it. The judges of that day said PASS for all eleven, those of today say INCOMPLETE recorded_before_form_5. A caller that itself slept during the crash could not be told apart from a server that was silent, because the caller's Linux was not asked when the bytes had come in. Their other files speak against such a sleep and do not rule it out. In b-3, c-1, d-1, e-1, e-3 and g-2 the caller read the answer that ended the silence within 7 ms after the guest had made it. In b-2, e-2, f-1, f-2 and g-1 the guest had made it 522 to 2463 ms before: it was on its way in the crash, or it was read late. In all of these but b-2 another program heard nothing from a second machine for the same time, within 38 ms. They also lack the random name on the console, and the uptime of the second Linux. What was seen in each stands in results/vx/README.txt.
