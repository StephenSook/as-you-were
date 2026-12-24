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
- worker-round-1, worker-control-1: what virtax's worker does with its machines under another boot id (tests/rounds/worker.sh), with our build and with virtax as published. The worker's log is missing in both, because it was asked for by the boot id that the round itself had laid over the server's, nothing in them shows that the two later restarts took place, and no answer says which Linux gave it. The judge of that day let the first pass and refused the second, the present one calls both INCOMPLETE. The settings of the image (`env`) were taken out of the looks afterwards and the sums made again.
