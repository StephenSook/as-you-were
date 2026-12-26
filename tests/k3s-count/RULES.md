# How I will count

I wrote these rules before opening the recordings. Apply them to the contents
of a folder, never its name or a list of known machines. Record later changes
below. A conclusion covers only what the recorder could see.

## Decision order

1. Require a readable order. An explicit null means CALM (no crash ordered).
   A missing or invalid order means NOT KNOWN. An order is not proof of a crash.
2. Look for working Kubernetes before the order and a fresh, usable reply to a
   request sent afterwards. With a baseline and positive evidence of failed
   attempts through the end, but no recovery in the recording, say LOST.
   Missing observations alone do not establish loss.
3. If Kubernetes answers again and both Linux starts have changed, say
   STARTED AGAIN. Report what survived separately. A changed client or one
   replaced pod alone does not establish that both machines restarted.
4. Say WENT ON only with positive evidence of continuity across the order for
   both nodes, their workloads, the recorded leases, the original clients and
   the watches. Require successful work on the far side. Reject contradictory
   evidence, missing required inputs, broken lines and unresolved gaps in
   this proof. Report a directly observed failure even if other data is absent.
5. Otherwise say NOT KNOWN and give the reason. Mixed outcomes matter.

## Evidence

* Use all samples, including intermediate changes. Match nodes by name and
  compare status.nodeInfo.bootID. Report Ready conditions including Unknown
  and any explicit not-ready events. Ready is a delayed observation. Compare
  the observed gap with the configured grace time where available. Neither
  a Ready sample nor the length of a client pause proves a boot or a crash.
* Match pods by namespace and name, then check metadata.uid. Include pods that
  come and go. Match all container kinds by name within the pod. Check
  containerID and restartCount independently. A reset is not zero restarts.
* When leases are recorded, require coverage for each node. Compare holder
  identity and renewal times in sample order. Allow repeated reads, require
  forward progress after the order and reject any regression or holder change.
  Do not subtract a guest timestamp from the observer clock.
* Require positive evidence from the original psql connection. Compare socket
  identity, endpoints and state. Check session evidence, work inside the open
  transaction, a successful commit and the rows read back. A new login cannot
  prove the old one lived. Distinguish earlier commits from the interrupted
  transaction. Check the minute-old table and row separately when recorded.
* Check that the original Redis counter keeps its value and advances as
  requested. Check the original curl transfer for progress and completion.
  Compare the byte count and sum with independent expectations where given.
  Check socket evidence for each client where recorded.
* Check both original watches for recorded breaks. Separate a deliberate
  recorder stop from a broken stream. Silence alone does not prove survival.
  Report what each fresh connection actually got.
* For each stream with timed replies, measure the gap between the last actual
  reply before and first actual reply after the order, in observer milliseconds.
  Keep errors, sends and fresh probes separate. If an endpoint is missing,
  report the missing side or a justified bound. This is not exact downtime.
* Check inputs against the description, including text and logs. Report
  discrepancies and conflicting evidence. Do not infer durability from a
  failed query. The older format may omit settings and leases. The first
  recordings omit the minute-old test. Report these limits explicitly.

## Changes after inspection

* **Change to the curl test.** The client called curl sends Redis CLIENT ID
  and numbered PINGs. It gives no download evidence. Test its actual work
  for continuity (same connection and ID, complete replies with the right
  byte lengths in sequence). Say download unknown. If transfer evidence is
  supplied, also require completion and check each supplied length or sum.
  A short PING reply and a short synthetic transfer are separate tests.
* **Timing clarification.** The order precedes some successful replies.
  psql.txt has rounded seconds since BEGIN and separate console annotations.
  Cross-check against the timed session. Also measure across the panic mark
  where unambiguous, plus the largest interval between successful repeated
  probes. Show the silence up to an error separately. A missing reply after
  the panic does not give a finite recovery time for that client.
* **Watch and API clarification.** A final -15 with empty reason at or after
  the last query is consistent with stopping the recorder. Require initial
  objects and no break through that point. Do not claim an idle stream was
  live at every instant. "answered" can contain errors. Count items replies,
  not phase names. Require attempts in the later batch to conclude LOST.
* **Missing data clarification.** The first recordings have no old.json.
  For a positive continuity verdict, allow this only in the legacy format
  with neither settings nor lease questions. The supplied newer format
  without that test can still establish a restart or a control. Future
  rounds are promised all three. Without a file manifest a perfectly
  stripped copy looks like an older recording. Require all
  three query batches. Treat partial lines and conflicting copies as defects.
* **Scope.** A reboot event and a changed bootID can coexist with Ready=True.
  Record the separate verdicts. A same-named holder need not be the same
  Linux start. A later renewal shows progress between samples, not continuous
  service. Recovery describes the recorded return. The files cannot exclude
  human intervention or prove the physical layout.
