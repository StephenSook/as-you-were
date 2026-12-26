# How I will count

I wrote these rules after checking the field names, the opening records and
the packet format. I have not compared results. I will use the same tests in
every folder. I will ignore case names, free text and other verdicts.

## Where to cut

Use the caller's panic observation (seen_ms), with the request time
(asked_ms) as the start of the uncertain interval. Use evidence strictly
before the request and strictly after observation for claims across the
crash. Show times in caller milliseconds. Do not infer a crash from a pause.
Keep the panic of the host separate from the boot ID of the guest.

## Six checks

1. Compare the opening guest boot ID and pre-crash answers with later
   answers, including a successful fresh connection and the inspection.
   A consistent different later ID means a new boot. A mixture, a missing
   anchor or a lack of later evidence is inconclusive. Report where the
   later ID came from. A host event alone does not identify the guest.

2. Follow the two original TCP flows by address and port in both directions.
   Use the opening packets to identify the caller. Check the handshakes,
   new SYNs, RSTs and FINs. Require data before and after the crash on each
   original flow. Count a close after the last completed exchange separately
   from a break during service. Report any other connections separately.
   Reassemble sequence ranges in each direction, counting SYN and FIN as one
   each. Allow wrap, repeated bytes and reordering. Report uncovered bytes.
   Use the IP length when capture stops after the headers. Check capture
   loss and compare the caller's two socket IDs, endpoints, TCP states and
   byte counters across the crash. Silence alone cannot prove a close.

3. Take the largest difference between consecutive content packets from
   the guest, pooling the two original flows. Exclude empty ACKs. Also
   measure each flow and show the effect of any fresh connection separately.
   Use caller times of consecutive answer records for the answer gap. Show
   the endpoints. Include all numbered exchanges and give work alone too.
   Do not include time outside the first and last observation. Flag a
   missing right endpoint over the crash. No silence limit decides a verdict.

4. Compare the ordered lists, including multiplicity. Each numbered caller
   entry must have one matching guest row with the same count, operation and
   expected proof. Check the success flags, the session, consecutive counts
   starting at one, and the order of times. Include guest-initiated exchanges
   in the full check. Count plain work separately. Use numbered TCP samples
   as another check on completed exchanges. Missing evidence is a failure
   of this check, not proof that the machine never ran a request.

5. Match each recorded completion to its guest file row. Check the disk ID
   and the sequence of file sizes and digests. The opening rows suggest an
   empty file, a 4096-byte append per write, a before reading (found) and
   occasional after readings (devices.kept). Check each available after
   reading against the next before reading and the last one against the
   inspection. Check the chain and reverse readings for agreement. Report
   missing rows, rollback, and any part that has no independent readback.
   A matching size alone cannot certify the contents of a write.

6. Treat guest clock as nanoseconds. Compare elapsed guest and caller time
   between the last answer before the request and the first after observation.
   Also check for backward steps and compare the whole span as a control.
   Call the clocks in step at the boundary if the guest clock advances and
   the absolute difference is at most 50 ms plus 1% of elapsed caller time.
   This is a chosen allowance for timing and delivery noise. Show the signed
   difference even when it passes. A boot change or missing pair prevents a
   same-clock comparison. These samples cannot establish continuous motion.

## One verdict

- WENT ON requires the same guest boot answering across the crash, both
  original connections intact through service, complete ordered exchanges,
  consistent recorded writes and an in-step clock by the test above.
- BEGAN ANEW requires clear evidence that a different guest boot answered
  after the panic. Reconnecting by itself is insufficient.
- NOT KNOWN covers everything else. Name the missing or conflicting
  evidence. Keep each check visible even when another decides the verdict.

## Changes after the first commit

1. Separate early replies from recovery. In r1 the panic was seen at
   4286 ms. The old guest answered until 4406 ms. A fresh connection
   answered at 71878 ms and its different boot ID matched the inspection.
   A sequence of old replies followed by a new ID is evidence of restart,
   not an unresolved mixture. Require both later witnesses to agree for
   that call. Reject a reversal, an isolated changed ID or a disagreement.
   A failed word check on a new boot means the old session word failed.
   The timestamp and ID still record a reply. For continuation require
   the original streams to carry on past the fresh reply too.

2. Count advancing TCP samples once. Final snapshots can repeat the same
   count without new reads. The finish row has no further numbered TCP
   sample. Compare the final count with the inspection and check all
   preceding samples. Use this completion count for the expected file
   length, even if a row goes missing. The last guest devices.kept can be
   one write earlier than inspection. Compare digests at the same size
   only. Treat a matching final length and consistent intermediate readings
   as evidence for the recorded writes, never byte-for-byte proof.

3. A panic timestamp can precede the largest interruption. Keep the
   original clock test. Also measure the largest gap between answers
   ending after the observation. For example in r4, count 161 is a guest
   pulse. Its clock advanced 24 ms in 2019 ms of caller time. At count
   162 the two elapsed times agree again. A queued pulse can carry an
   earlier timestamp. Report the raw discrepancy and test through the
   first caller request made after that gap, starting from the answer
   before the gap. Apply the original tolerance to this longer pair and
   the whole span too. Require increasing readings throughout. Without a
   later pair on the same boot the recovery comparison is unknown.

4. Both FINs in r2 follow the last payload but precede or overlap the
   rounded time of finish. Use packet order for this check. Only accept
   an observed close as normal if it follows all content and a recorded
   finish exists. No reset is normal. The separate new_connection event
   need not appear in the capture. Report its time apart from packet gaps.

5. My first implementation rejected any decrease in packet time. This
   went beyond the reordering rule. In r4, r5, r7 and r8 some adjacent
   records from different sockets are out of timestamp order by less than
   a microsecond. Count and report these. Sort packets by timestamp for
   gaps and keep packet order for handshakes and closes. A reversal
   within a single connection would make its timing uncertain.
