# How to decide

I wrote this part before opening any of the four runs. Use the same tests on
every folder. File names, run length and server letters carry no verdict.
Keep observations separate from causes. A panic means a recorded order.
The files alone cannot prove that a host died or that a new host took over.

## What counts

* HELD through N requires positive evidence on both streams across all N
  orders. Require at least one order, data before each order and resumed
  data after it, with at least a second of observation after the last order
  on both streams. Require readable, complete records, a common identity,
  intact ordered histories, no bad pages and continuous TCP evidence.
  Check the ends against each other. Do not infer success from EOF.
* LOST requires a witnessed break. Examples are a new boot or process, a
  broken number series, disagreement in the shared history, bad memory,
  a reset, reconnect, early close or uncovered TCP byte inside the exchange.
  Give the first break, the preceding or overlapping order and the evidence.
  Say before the first if appropriate. Timing does not establish cause.
* NOT KNOWN covers short or missing evidence, damaged records, uncertain
  clock matching and an order too close to the end. A missing suffix alone
  cannot tell a stopped recorder from a dead machine. A clear break still
  counts if a different file ends early. Never turn a parse error into a pass.
  A quiet clock or an order with no distinct pause needs its own finding.
  A pause in guest time alone does not prove a restart. An order without a
  measurable pause on either stream is unconfirmed for the HELD count.

## Evidence

1. Check the stated formats against the actual records. Document differences.
   Count starts, distinct boot and program ids, and locate changes including
   changes back. Check both page counters on every observation that has them.
2. Treat asks and listens separately. Check successive numbers for unit
   steps, duplicates, reversals and missing values. Check request echoes
   and the machine count where present. Compare each ordered series with
   its disk counterpart in both directions on the fields they share.
   Distinguish boundary records from internal holes. Report unmatched ends.
3. Read packets in capture order. Identify the caller and each direction.
   Check endpoints, handshake, resets and FIN placement. Count retransmitted
   bytes once. Use the union of sequence spans in each direction, including
   SYN and FIN, allowing reordering and wrap. Report missing ranges and
   capture damage. Check that the data covers the recorded conversation.
   A final close after the exchange is allowed. A missing capture tail is
   uncertainty, not a demonstrated connection failure.
4. Use consecutive times at which answers came and, separately, consecutive incoming
   TCP data packet times. Exclude pure ACKs. Silence is the entire interval
   between observations, including the usual spacing. Do not subtract the
   duration of the order. Align clocks by matching observations, never by
   fitting gaps to panics. Report the alignment and its uncertainty.
5. Use the median spacing on that stream for normal spacing. Look for a
   gap overlapping the order or beginning within one second after it, before
   the next order. Use the longest qualifying gap. A distinct pause must be
   at least five normal spacings and at least 100 ms. Count a gap only once.
   Show the offset of the last observation from the order. An onset is
   consistent with the order if the gap starts within one ordinary spacing
   of the order interval, allowing for clock uncertainty. Flag late and
   early starts. Report missing matches and any censored ends explicitly.
   Give minimum, median (average the central pair), maximum, and the largest
   gap outside matched pauses, separately for each stream and source.
6. Compare elapsed guest uptime with elapsed caller time across each pause
   and first to last. Show both and the signed difference. Allow one unit
   of the reported uptime precision, endpoint timing uncertainty and 100 ppm
   of elapsed time. Flag reversals and steps even if later steps cancel.
   Report clock disagreement separately from identity and data continuity.
7. Count orders by server and in order. Count one as covered by both
   connections only if each has data on both sides of the order in the
   same open connection. Keep this count separate from the verdict.

## Changes after inspection

* The penultimate field starts at zero and advances by one about every
  five guest seconds on both streams, even before any order. The last
  field stays zero in the samples. Treat field 6 as an apparent progress
  counter and field 7 as the candidate error count. Report both. A nonzero
  last field fails. A reversal or unexplained jump in progress needs
  investigation. There is no schema here that proves what either measures.
  Under the literal two-error-count reading all four report errors.
* The listener sends control bytes. Its successful end has a "stopped"
  record with an eight-byte reply. Require this completion evidence and
  matching response byte totals for HELD. Errors are outcomes, never
  numbered answers. Treat an explicit failure to get another line as
  lost service. A FIN at the end of a failed wait does not explain it.
* These captures deliberately omit payload. Use IP lengths after checking
  the recorded headers and record boundaries. Compare unique incoming bytes
  with newline-terminated line lengths. Match cumulative byte positions to
  align clocks. Include retransmitted data in the gaps between packets because
  it reached the caller. Also show the time to fresh data when it differs.
  A terminal wait gives a lower bound to the error or capture end.
* Use one ordinary spacing in total as the allowance for uncertain endpoint
  delay. It is a convention, not a network delay bound. Also compare to
  a sample a second after recovery. A reply may have sat in a queue.
  A backwards uptime breaks monotonicity. A large unexplained forward step
  (over one second beyond elapsed time and the previous wait) blocks HELD.
* Show both the count open on entry and the count with replies on both
  sides. Otherwise a connection lost during the first panic looks as if
  it was never exposed. A final start on disk has no caller timestamp.
  Bound it by the preceding matched line instead of inventing a time.
* A test removed the last 200 asks from all three copies. The remaining
  histories still agreed. Require both last numbered replies and the
  listener stop to fall within one second of one another. The observed
  clean runs end within 111 ms. A wider spread leaves the end uncertain.
  Require an acknowledgement covering the final answer on asks. A clean
  cut can otherwise remove its final packet without changing byte totals.
  On listens the recorder ends at the eight-byte stop reply itself.
* A trustworthy offset needs at least two pairs and at least half the
  replies matched by byte position. Allow a 99th percentile residual of
  5 ms. The four measured residuals on each stream were below 0.1 ms.
  The extra margin allows caller scheduling delays. A poor alignment
  cannot support a positive verdict about the time of a pause.
