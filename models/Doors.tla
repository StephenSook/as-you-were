------------------------------- MODULE Doors -------------------------------
(* One virtual machine in strict mode, its owner, and the two ways to take it.

   Door 1: the server's own second Linux ("l2"). It exists only after the first
   Linux ("old") has panicked. Door 2: a neighbour ("nb").
   Three memories hold one lane per writer. A writer writes into its own lane
   and then reads every lane of that memory, its own too. Two of three
   memories are enough. No program answers for a memory.

   A take-over has two votes and a fence between them:
     Claim, WritePrep, LookPrep   preparation: a number, higher than all seen
     Hush                         the node of the callers drops resets from now on
     Fence                        the receivers refuse every lower number
     Restore                      read the winning state and keep the choice
     WriteAcc, LookAcc            acceptance: the state under the new number
     PutDisk                      add to the pool what it lacks of that state
     Start                        the receiver compares the number once more
   The owner then runs the machine. Publish writes a save, an answer leaves
   (Release) only after its save was read back in two memories.

   Who may claim is the constant Who. A writer in Back that was refused may
   claim as well, and go on from its own stopped copy.

   A program that crashes or hangs is a program that takes no more steps, so
   every search holds a crash and a hang at every point of every program.
   A hang that ends is a program that goes on later. A server that loses its
   power is its programs taking no more steps, and its memory lost. What needs
   steps of its own: the panic that starts the second Linux, a lost memory, a
   write that lands late.

   Mode "keep" is the other kind of machine: no vote, no held answers, only
   its own server takes it.

   V names one broken rule. V = "ours" is the design. *)
EXTENDS Naturals, Sequences, FiniteSets, TLC

CONSTANTS Mem, MaxEpoch, MaxAns, Raw, MaxFail, MaxLate, Mode, Who, Back, V

VARIABLES pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, my, hush, att, rst,
          lane, valid, fly, floor, disk, seen, img,
          times, passed, chain, effects, restored, bad, fails, lates

mems  == <<lane, valid, fly>>
recv  == <<floor, disk, seen>>
count == <<fails, lates>>
(* what a writer knows by itself *)
own   == <<st, rr, my, xs, kn, be, src, pb, sv, ph, hi, bs>>
(* the node where the callers come in: see Hush *)
inn   == <<hush, att, rst>>
vars  == <<pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, my, inn,
           mems, recv, img, times, passed, chain, effects, restored, bad, count>>

W   == {"old", "l2", "nb"}
Con == Who
Q   == IF V = "one-vote" THEN 1 ELSE 2

(* A machine state is the list of its answers so far. Each entry is the owner
   number under which that answer was made, so two branches never look alike. *)
NoHead == [e |-> 0, s |-> <<>>, r |-> 0]
NoLane == [b |-> 0, h |-> NoHead]
NoDq   == [on |-> FALSE, s |-> <<>>, e |-> 0]
NoImg  == [k |-> "none", e |-> 0, s |-> <<>>, r |-> 0]
NoBase == [e |-> 0, s |-> <<>>, r |-> 0, ram |-> <<>>, cpu |-> <<>>]
Blank  == [m \in Mem |-> "-"]

Pre(a, b) == Len(a) <= Len(b) /\ SubSeq(b, 1, Len(a)) = a
(* owner number first, then how far the machine came, then how much was sent *)
Newer(a, b) == \/ a.e > b.e
               \/ a.e = b.e /\ Len(a.s) > Len(b.s)
               \/ a.e = b.e /\ Len(a.s) = Len(b.s) /\ a.r > b.r
Top(S) == CHOOSE h \in S : \A g \in S : ~Newer(g, h)
OkCount(c) == Cardinality({m \in Mem : ph[c][m] = "ok"})
MyHead(c) == [e |-> ep[c], s |-> sv[c].s, r |-> sv[c].r]
NoNewer(c, m) == \A w \in W \ {c} : lane[m][w].b <= ep[c] /\ lane[m][w].h.e <= ep[c]

(* Ghost: the agreed line of the machine and the owner number that last
   moved it. A newer owner must go on from the whole agreed state. An older
   owner may still finish a vote that was true before the newer one came, but
   only for a state that the agreed line already holds. *)
Agree(e, s) ==
  IF e >= chain.e
  THEN /\ chain' = [e |-> e, s |-> s]
       /\ bad' = IF Pre(chain.s, s) THEN bad ELSE "an agreed save was dropped"
  ELSE /\ chain' = chain
       /\ bad' = IF Pre(s, chain.s) THEN bad ELSE "an old owner agreed a state off the agreed line"

(* Ghost sets hold only what breaks their rule. To store every good effect
   and every good start as well would make the same search many times larger
   and say no more. *)
Effect(e) == IF e = floor THEN effects ELSE effects \cup {[epoch |-> e, acceptedEpoch |-> floor]}
Started(b, d) == IF b.ram = b.cpu /\ b.cpu = d THEN restored
                 ELSE restored \cup {[ram |-> b.ram, cpu |-> b.cpu, disk |-> d]}
(* a writer that gives up a claim forgets what it read *)
Forget(c) == /\ hi' = [hi EXCEPT ![c] = NoHead] /\ bs' = [bs EXCEPT ![c] = NoBase]
             /\ src' = [src EXCEPT ![c] = ""]

(* A writer that was refused, or that is dead, keeps only what can still
   happen to it: a write on its way, its number, and its stopped copy if it is
   the owner of the start (a later panic catches that copy) or may come back.
   All else is set back, so that two such writers that differ only in what
   does not count any more are one state. *)
Tidy(c, keep) ==
  /\ st' = [st EXCEPT ![c] = IF keep THEN @ ELSE <<>>]
  /\ rr' = [rr EXCEPT ![c] = IF keep THEN @ ELSE 0]
  /\ my' = [my EXCEPT ![c] = IF keep THEN @ ELSE 0]
  /\ xs' = [xs EXCEPT ![c] = 0] /\ kn' = [kn EXCEPT ![c] = 0] /\ be' = [be EXCEPT ![c] = 1]
  /\ src' = [src EXCEPT ![c] = ""] /\ pb' = [pb EXCEPT ![c] = FALSE]
  /\ sv' = [sv EXCEPT ![c] = [s |-> <<>>, r |-> 0]] /\ ph' = [ph EXCEPT ![c] = Blank]
  /\ hi' = [hi EXCEPT ![c] = NoHead] /\ bs' = [bs EXCEPT ![c] = NoBase]
Refused(c) == pc' = [pc EXCEPT ![c] = "closed"] /\ Tidy(c, c = "old" \/ c \in Back)

Init ==
  /\ pc = [c \in W |-> IF c = "old" THEN "run" ELSE IF c = "l2" THEN "off" ELSE "idle"]
  /\ ep = [c \in W |-> 1] /\ st = [c \in W |-> <<>>] /\ rr = [c \in W |-> 0]
  /\ xs = [c \in W |-> 0] /\ kn = [c \in W |-> 0] /\ be = [c \in W |-> 1]
  /\ src = [c \in W |-> ""] /\ pb = [c \in W |-> FALSE]
  /\ sv = [c \in W |-> [s |-> <<>>, r |-> 0]] /\ ph = [c \in W |-> Blank]
  /\ hi = [c \in W |-> NoHead] /\ bs = [c \in W |-> NoBase] /\ dq = [c \in W |-> NoDq] /\ my = [c \in W |-> 0]
  /\ direct = [c \in W |-> c = "old" /\ Mode = "keep"]
  /\ lane = [m \in Mem |-> [w \in W |-> IF w = "old" THEN [b |-> 1, h |-> [e |-> 1, s |-> <<>>, r |-> 0]] ELSE NoLane]]
  /\ valid = Mem /\ fly = {} /\ floor = 1 /\ disk = <<>> /\ seen = {}
  /\ img = NoImg
  /\ times = [k \in 1..MaxAns |-> 0] /\ passed = {} /\ chain = [e |-> 1, s |-> <<>>] /\ effects = {}
  /\ restored = {} /\ bad = "" /\ fails = 0 /\ lates = 0
  /\ hush = {} /\ att = TRUE /\ rst = FALSE

(* ---- the machine runs: an answer is made, and a batch is written ----
   The write is answered to the machine at once. Its batch lies in the kept
   memory of the owner's server, as a part of the machine's state. *)
Step(c) ==
  /\ pc[c] = "run" /\ Len(st[c]) < MaxAns
  /\ st' = [st EXCEPT ![c] = Append(@, ep[c])]
  /\ UNCHANGED <<inn, my, pc, ep, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- the pool ----
   The pool of a disk is a log of numbered batches. In the model it is the
   list `disk`: batch k is the k-th row of the machine's state. A batch goes to
   its own place, so writing one that is there changes nothing, and a batch
   of another state at the same place gives a pool that fits no state.
   The owner pushes only what is agreed: the push of a strict machine stops at
   the end of its newest agreed save. A keep machine pushes all it has. *)
Pushed(c) == IF direct[c] THEN st[c] ELSE SubSeq(st[c], 1, kn[c])
Over(new, old) == new \o SubSeq(old, Len(new) + 1, Len(old))
Push(c) ==
  /\ pc[c] = "run" /\ ~dq[c].on /\ ~Pre(Pushed(c), disk)
  /\ dq' = [dq EXCEPT ![c] = [on |-> TRUE, s |-> Pushed(c), e |-> ep[c]]]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* The push may land long after its sender stopped. The receiver compares the
   owner number with its floor right before the write lands. *)
DiskLand(c) ==
  /\ dq[c].on
  /\ dq' = [dq EXCEPT ![c] = NoDq]
  /\ IF direct[c] \/ V = "no-floor" \/ dq[c].e >= floor
     THEN /\ disk' = Over(dq[c].s, disk)
          /\ effects' = Effect(dq[c].e)
          /\ UNCHANGED <<pc, own>>
     ELSE /\ UNCHANGED <<disk, effects>>
          /\ IF pc[c] = "run" /\ dq[c].e = ep[c] THEN Refused(c) ELSE UNCHANGED <<pc, own>>
  /\ UNCHANGED <<inn, ep, direct, mems, floor, seen, img,
                 times, passed, chain, restored, bad, count>>

(* ---- Publish(epoch, save, digest): the owner writes a save, then looks ---- *)
Publish(c) ==
  /\ pc[c] = "run" /\ ~direct[c] /\ ~pb[c] /\ Len(st[c]) > Len(sv[c].s)
  /\ sv' = [sv EXCEPT ![c] = [s |-> st[c], r |-> rr[c]]]
  /\ pb' = [pb EXCEPT ![c] = TRUE] /\ ph' = [ph EXCEPT ![c] = Blank]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, hi, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

WritePub(c, m) ==
  /\ pc[c] = "run" /\ pb[c] /\ ph[c][m] = "-" /\ m \in valid
  /\ lane' = [lane EXCEPT ![m][c].h = MyHead(c)]
  /\ ph' = [ph EXCEPT ![c][m] = "w"]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, hi, bs, dq, direct, valid, fly, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* A higher number in any lane stops the owner: its output stays closed. *)
LookPub(c, m) ==
  /\ pc[c] = "run" /\ pb[c] /\ ph[c][m] = "w" /\ m \in valid
  /\ LET ok == V = "no-look" \/ (lane[m][c].h = MyHead(c) /\ NoNewer(c, m)) IN
     IF ~ok
     THEN Refused(c) /\ UNCHANGED <<chain, bad>>
     ELSE IF OkCount(c) + 1 >= Q
     THEN /\ pb' = [pb EXCEPT ![c] = FALSE] /\ kn' = [kn EXCEPT ![c] = Len(sv[c].s)]
          /\ ph' = [ph EXCEPT ![c] = Blank] /\ pc' = pc
          /\ Agree(ep[c], sv[c].s)
          /\ UNCHANGED <<st, rr, my, xs, be, src, sv, hi, bs>>
     ELSE /\ ph' = [ph EXCEPT ![c][m] = "ok"]
          /\ UNCHANGED <<pc, pb, kn, chain, bad, st, rr, my, xs, be, src, sv, hi, bs>>
  /\ UNCHANGED <<inn, ep, dq, direct, mems, recv, img,
                 times, passed, effects, restored, count>>

(* ---- Release(epoch, save): one answer goes to the receiver ----
   Each answer is an event with a number of its own, its place in the queue.
   The receiver knows the places it passed on, across owner numbers, for the
   answers that it can tell apart. Those in Raw it cannot tell apart.
   The sender writes down that an answer left in a later step (Note). *)
CanSend(c) ==
  IF direct[c] THEN Len(st[c])
  ELSE IF V = "early" /\ pb[c] /\ \E m \in Mem : ph[c][m] # "-" THEN Len(sv[c].s)
  ELSE kn[c]
Release(c) ==
  /\ pc[c] = "run" /\ xs[c] = 0 /\ rr[c] < CanSend(c)
  /\ LET rest == <<st, my, kn, be, src, pb, sv, ph, hi, bs>>
         k == rr[c] + 1
         (* an answer without identity is sent again only by the owner that
            made it and by the owner that took the machine from that one *)
         skip == k \in Raw /\ ~direct[c] /\ V # "resend-all" /\ st[c][k] \notin {ep[c], be[c]}
         pass == direct[c] \/ V = "no-floor" \/ ep[c] >= floor
         dup  == ~direct[c] /\ k \notin Raw /\ k \in seen IN
     IF skip
     THEN /\ rr' = [rr EXCEPT ![c] = k] /\ UNCHANGED <<pc, xs, seen, times, passed, effects, rest>>
     ELSE IF ~pass
     THEN Refused(c) /\ UNCHANGED <<seen, times, passed, effects>>
     ELSE IF dup
     THEN /\ xs' = [xs EXCEPT ![c] = 1] /\ UNCHANGED <<pc, rr, seen, times, passed, effects, rest>>
     ELSE /\ xs' = [xs EXCEPT ![c] = 1]
          /\ times' = [times EXCEPT ![k] = @ + 1]
          /\ passed' = passed \cup {[k |-> k, g |-> st[c][k]]}
          /\ seen' = IF k \in Raw \/ direct[c] THEN seen ELSE seen \cup {k}
          /\ effects' = Effect(ep[c])
          /\ UNCHANGED <<pc, rr, rest>>
  /\ UNCHANGED <<inn, ep, dq, direct, mems, floor, disk, img,
                 chain, restored, bad, count>>
Note(c) ==
  /\ pc[c] = "run" /\ xs[c] = 1
  /\ rr' = [rr EXCEPT ![c] = @ + 1] /\ xs' = [xs EXCEPT ![c] = 0]
  /\ UNCHANGED <<inn, my, pc, ep, st, kn, be, src, pb, sv, ph, hi, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- Claim(machine, owner, boot, epoch): the preparation vote ----
   There is one machine. The owner and its boot are the writer c: a program
   that starts again is another writer. The number is any higher one.
   A writer in Back that was refused may claim too (see Restore, "own"). *)
Rest(c) == IF my[c] > 0 THEN "closed" ELSE "idle"
Claim(c, e) ==
  /\ Mode = "strict" /\ ~direct[c] /\ e \in (ep[c] + 1)..MaxEpoch
  /\ \/ c \in Con /\ pc[c] = "idle"
     \/ c \in Back /\ pc[c] = "closed"
  (* an owner that was refused keeps its stopped copy, and the number under
     which that copy ran *)
  /\ my' = [my EXCEPT ![c] = IF pc[c] = "closed" /\ @ = 0 THEN ep[c] ELSE @]
  /\ ep' = [ep EXCEPT ![c] = e] /\ pc' = [pc EXCEPT ![c] = "prep"]
  /\ ph' = [ph EXCEPT ![c] = Blank] /\ hi' = [hi EXCEPT ![c] = NoHead]
  /\ UNCHANGED <<inn, st, rr, xs, kn, be, src, pb, sv, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

WritePrep(c, m) ==
  /\ pc[c] = "prep" /\ ph[c][m] = "-" /\ m \in valid
  /\ lane' = [lane EXCEPT ![m][c].b = ep[c]]
  /\ ph' = [ph EXCEPT ![c][m] = "w"]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, hi, bs, dq, direct, valid, fly, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* The highest state in any lane of the memories it looked at is carried forward. *)
LookPrep(c, m) ==
  /\ pc[c] = "prep" /\ ph[c][m] = "w" /\ m \in valid
  /\ LET ok  == lane[m][c].b = ep[c] /\ \A w \in W \ {c} : lane[m][w].b < ep[c] /\ lane[m][w].h.e < ep[c]
         top == Top({lane[m][w].h : w \in W})
         h2  == IF V = "no-carry" THEN (IF OkCount(c) = 0 THEN top ELSE hi[c])
                ELSE IF Newer(top, hi[c]) THEN top ELSE hi[c] IN
     IF ~ok
     THEN /\ pc' = [pc EXCEPT ![c] = Rest(c)] /\ ph' = [ph EXCEPT ![c] = Blank]
          /\ hi' = [hi EXCEPT ![c] = NoHead]
     ELSE /\ hi' = [hi EXCEPT ![c] = h2]
          /\ IF OkCount(c) + 1 >= Q
             THEN pc' = [pc EXCEPT ![c] = "won"] /\ ph' = [ph EXCEPT ![c] = Blank]
             ELSE pc' = pc /\ ph' = [ph EXCEPT ![c][m] = "ok"]
  /\ UNCHANGED <<inn, my, ep, st, rr, xs, kn, be, src, pb, sv, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- the silence rule ----
   While no one owns the address of the machine, the node where the callers
   come in would answer a packet with a reset, and the caller's connection
   would be gone. So before a writer shuts the old owner out, it puts a rule on
   that node that drops such resets: the caller meets silence and tries again.
   The rule carries the number of the writer. An owner that starts takes away
   its own rule and those of lower numbers, never one of a higher number: that
   writer may be about to shut it out. *)
Hush(c) ==
  /\ pc[c] = "won" /\ V \notin {"read-first", "fence-first"}
  /\ hush' = hush \cup {ep[c]} /\ pc' = [pc EXCEPT ![c] = "hushed"]
  /\ UNCHANGED <<att, rst, my, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>
(* a packet from outside comes in while no one is attached and no rule stands *)
Reset ==
  /\ Mode = "strict" /\ ~att /\ hush = {} /\ ~rst /\ rst' = TRUE
  /\ UNCHANGED <<hush, att, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, mems, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- Fence(epoch): the receivers refuse every lower number from now on ---- *)
Fence(c) ==
  /\ pc[c] = (IF V = "read-first" THEN "read" ELSE IF V = "fence-first" THEN "won" ELSE "hushed")
  /\ IF floor > ep[c]
     THEN pc' = [pc EXCEPT ![c] = Rest(c)] /\ Forget(c) /\ UNCHANGED <<floor, seen, att>>
     ELSE /\ floor' = ep[c]
          /\ seen' = IF V = "forgets" /\ ep[c] > floor THEN {} ELSE seen
          (* the owner that was attached is shut out: from now on no one
             answers for the address of the machine *)
          /\ att' = IF ep[c] > floor THEN FALSE ELSE att
          /\ pc' = [pc EXCEPT ![c] = IF V = "read-first" THEN "acc" ELSE "fenced"]
          /\ UNCHANGED <<hi, bs, src>>
  /\ UNCHANGED <<hush, rst, my, ep, st, rr, xs, kn, be, pb, sv, ph, dq, direct, mems, disk, img,
                 times, passed, chain, effects, restored, bad, count>>

(* What starting the machine does to a writer. Its state is the one it chose. *)
Open(c) ==
  /\ pc' = [pc EXCEPT ![c] = "run"] /\ st' = [st EXCEPT ![c] = bs[c].s]
  /\ rr' = [rr EXCEPT ![c] = bs[c].r] /\ kn' = [kn EXCEPT ![c] = Len(bs[c].s)]
  /\ be' = [be EXCEPT ![c] = bs[c].e] /\ sv' = [sv EXCEPT ![c] = [s |-> bs[c].s, r |-> bs[c].r]]
  /\ pb' = [pb EXCEPT ![c] = FALSE] /\ ph' = [ph EXCEPT ![c] = Blank]
  /\ restored' = Started(bs[c], disk)
  /\ hi' = [hi EXCEPT ![c] = NoHead] /\ bs' = [bs EXCEPT ![c] = NoBase] /\ src' = src
  /\ xs' = [xs EXCEPT ![c] = 0] /\ my' = [my EXCEPT ![c] = 0]
  /\ att' = TRUE /\ rst' = rst
  /\ hush' = IF V = "one-rule" THEN {} ELSE {e \in hush : e > ep[c]}
  (* the second Linux runs the machine in the server's own memory: the record
     of the crash instant does not stand for that memory any more *)
  /\ img' = IF c = "l2" /\ img.k # "none" THEN [img EXCEPT !.k = "used"] ELSE img

(* The crash instant can be read when its record is complete and no state
   under a higher owner number was seen. A neighbour that cannot read it (the
   card of that server was reset, the server lost its power) takes the save:
   every search holds that choice, so it needs no step of its own. *)
ImgOk == img.k = "ready" \/ (V = "no-record" /\ img.k = "taking")
CanExact(c) == ImgOk /\ (V = "image-first" \/ img.e >= hi[c].e)

(* An owner that was refused may go on from its own stopped copy, under its
   new number, when it saw no state under a higher number than that of the
   copy. Then no one else made the machine go on, and the copy holds all that
   was agreed. Its disk is put back to the state of the copy through the
   receiver: a row that was refused before is written again under the new
   number. Answers that the copy made and that were not agreed stay held, and
   leave after the acceptance vote. When a state under a higher number was
   seen, the copy and those answers are thrown away. *)
CanOwn(c) == my[c] > 0 /\ (V = "own-first" \/ hi[c].e <= my[c])

(* ---- read the winning state: the writer reads, and keeps what it chose ---- *)
Base(c, x) ==
  IF x = "exact"
  THEN [e |-> img.e, s |-> img.s, r |-> img.r, cpu |-> img.s,
        ram |-> IF img.k = "taking" THEN Append(img.s, 0) ELSE img.s]
  ELSE IF x = "own"
  THEN [e |-> my[c], s |-> st[c], r |-> rr[c], cpu |-> st[c], ram |-> st[c]]
  ELSE [e |-> hi[c].e, s |-> hi[c].s, r |-> hi[c].r, cpu |-> hi[c].s, ram |-> hi[c].s]
Restore(c, x) ==
  /\ pc[c] = (IF V = "read-first" THEN "won" ELSE "fenced")
  /\ x = "exact" => CanExact(c)
  /\ x = "own" => CanOwn(c)
  /\ bs' = [bs EXCEPT ![c] = Base(c, x)] /\ src' = [src EXCEPT ![c] = x]
  /\ hi' = [hi EXCEPT ![c] = NoHead]
  /\ pc' = [pc EXCEPT ![c] = IF V = "read-first" THEN "read"
                             ELSE IF V \in {"put-first", "no-accept"} THEN "putting" ELSE "acc"]
  /\ IF V = "no-accept" THEN Agree(ep[c], Base(c, x).s) ELSE UNCHANGED <<chain, bad>>
  /\ UNCHANGED <<inn, my, ep, st, rr, xs, kn, be, pb, sv, ph, dq, direct, mems, recv, img,
                 times, passed, effects, restored, count>>

(* ---- the acceptance vote: the state under the new number, in two memories ----
   It comes BEFORE the pool is touched. So the pool never holds a batch that
   is not agreed, and whoever claims later finds this state in a memory and
   takes it (CanExact, CanOwn). *)
AccHead(c) == [e |-> ep[c], r |-> bs[c].r,
               s |-> IF V = "short-head" /\ Len(bs[c].s) > 0 THEN SubSeq(bs[c].s, 1, Len(bs[c].s) - 1) ELSE bs[c].s]
WriteAcc(c, m) ==
  /\ pc[c] = "acc" /\ ph[c][m] = "-" /\ m \in valid
  /\ lane' = [lane EXCEPT ![m][c].h = AccHead(c)]
  /\ ph' = [ph EXCEPT ![c][m] = "w"]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, hi, bs, dq, direct, valid, fly, recv, img,
                 times, passed, chain, effects, restored, bad, count>>
LookAcc(c, m) ==
  /\ pc[c] = "acc" /\ ph[c][m] = "w" /\ m \in valid
  /\ LET ok == lane[m][c] = [b |-> ep[c], h |-> AccHead(c)] /\ NoNewer(c, m) IN
     IF ~ok
     THEN /\ pc' = [pc EXCEPT ![c] = Rest(c)] /\ ph' = [ph EXCEPT ![c] = Blank] /\ Forget(c)
          /\ UNCHANGED <<chain, bad>>
     ELSE IF OkCount(c) + 1 < Q
     THEN /\ ph' = [ph EXCEPT ![c][m] = "ok"] /\ UNCHANGED <<pc, hi, bs, src, chain, bad>>
     ELSE /\ pc' = [pc EXCEPT ![c] = IF V = "put-first" THEN "ready" ELSE "putting"]
          /\ ph' = [ph EXCEPT ![c] = Blank]
          /\ Agree(ep[c], AccHead(c).s) /\ UNCHANGED <<hi, bs, src>>
  /\ UNCHANGED <<inn, my, ep, st, rr, xs, kn, be, pb, sv, dq, direct, mems, recv, img,
                 times, passed, effects, restored, count>>

(* ---- put the pool to the chosen state, through the receiver ----
   A pool only gets batches added, one in a step. A writer that stops in the
   middle leaves a pool that is the start of the agreed state, and the next
   one goes on from what is there. A pool that is not the start of the chosen
   state (it holds more, or a batch of another state) is refused by name: this
   writer does not start the machine, and it does not take an older state in
   its place. *)
PutDisk(c) ==
  /\ pc[c] = "putting"
  /\ LET want == bs[c].s
         skip == \/ V = "own-disk-as-is" /\ src[c] = "own"
                 \/ V = "put-once" /\ src[c] = "save" /\ bs[c].e > 1
         next == IF V = "put-first" THEN "acc" ELSE "ready" IN
     IF ~(V = "no-floor" \/ ep[c] >= floor)
     THEN /\ pc' = [pc EXCEPT ![c] = Rest(c)] /\ Forget(c)
          /\ UNCHANGED <<dq, disk, effects>>
     ELSE IF skip \/ disk = want
     THEN /\ pc' = [pc EXCEPT ![c] = next]
          /\ UNCHANGED <<hi, bs, src, dq, disk, effects>>
     ELSE IF ~Pre(disk, want)
     THEN /\ pc' = [pc EXCEPT ![c] = "refused"] /\ Forget(c)
          /\ UNCHANGED <<dq, disk, effects>>
     ELSE /\ disk' = Append(disk, want[Len(disk) + 1])
          /\ effects' = Effect(ep[c])
          (* what the stopped copy still had on its way to the pool carries
             the old number: the receiver refuses it from now on *)
          /\ dq' = IF src[c] = "own" THEN [dq EXCEPT ![c] = NoDq] ELSE dq
          /\ pc' = [pc EXCEPT ![c] = IF Len(disk) + 1 = Len(want) THEN next ELSE @]
          /\ UNCHANGED <<hi, bs, src>>
  /\ UNCHANGED <<inn, my, ep, st, rr, xs, kn, be, pb, sv, ph, direct, mems, floor, seen, img,
                 times, passed, chain, bad, restored, count>>

(* ---- the start. The receiver compares the number once more when it opens
   the disk for the new owner. A writer whose vote ended late, after a higher
   number came, does not start a copy. *)
Start(c) ==
  /\ pc[c] = "ready"
  /\ IF V \in {"no-recheck", "no-floor"} \/ ep[c] >= floor
     THEN Open(c)
     ELSE /\ pc' = [pc EXCEPT ![c] = Rest(c)] /\ Forget(c)
          /\ UNCHANGED <<st, rr, xs, kn, be, pb, sv, ph, my, restored, img, inn>>
  /\ UNCHANGED <<ep, dq, direct, mems, recv, times, passed, chain, effects, bad, count>>

(* Broken version only: the refused owner goes on at once under the number of
   the floor, without a vote of its own. *)
BackNoVote(c) ==
  /\ V = "back-no-vote" /\ c \in Back /\ pc[c] = "closed" /\ ~direct[c] /\ floor > ep[c]
  /\ ep' = [ep EXCEPT ![c] = floor] /\ pc' = [pc EXCEPT ![c] = "run"]
  /\ disk' = st[c] /\ dq' = [dq EXCEPT ![c] = NoDq] /\ xs' = [xs EXCEPT ![c] = 0]
  /\ UNCHANGED <<inn, my, st, rr, kn, be, src, pb, sv, ph, hi, bs, direct, mems, floor, seen, img,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- the local door of a keep machine: no vote, no fence, no receiver ---- *)
OpenLocal ==
  /\ (Mode = "keep" \/ V = "local-start") /\ pc["l2"] = "idle" /\ img.k = "ready"
  /\ pc' = [pc EXCEPT !["l2"] = "run"] /\ st' = [st EXCEPT !["l2"] = img.s]
  /\ rr' = [rr EXCEPT !["l2"] = img.r] /\ ep' = [ep EXCEPT !["l2"] = img.e]
  /\ be' = [be EXCEPT !["l2"] = img.e] /\ direct' = [direct EXCEPT !["l2"] = TRUE]
  /\ src' = [src EXCEPT !["l2"] = "local"] /\ img' = [img EXCEPT !.k = "used"]
  /\ UNCHANGED <<inn, my, xs, kn, pb, sv, ph, hi, bs, dq, mems, recv,
                 times, passed, chain, effects, restored, bad, count>>

(* ---- faults ---- *)
(* The first Linux dies and the second starts. The processors are caught at
   once, the record that the instant is complete comes later, or never. *)
Panic ==
  /\ pc["old"] # "dead"
  /\ pc' = [pc EXCEPT !["old"] = "dead", !["l2"] = "idle"]
  (* a copy that stands still while its owner claims a new number is caught
     under the number under which it ran *)
  /\ img' = [k |-> "taking", e |-> IF my["old"] > 0 THEN my["old"] ELSE ep["old"], s |-> st["old"], r |-> rr["old"]]
  /\ Tidy("old", FALSE)
  /\ UNCHANGED <<inn, ep, dq, direct, mems, recv,
                 times, passed, chain, effects, restored, bad, count>>
Settle ==
  /\ img.k = "taking" /\ img' = [img EXCEPT !.k = "ready"]
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, mems, recv,
                 times, passed, chain, effects, restored, bad, count>>
(* A memory loses its power or its server starts again. It is empty then. In
   the design it never counts again. The model lets any memory go at any time,
   also while the programs of its server go on: more than can really happen. *)
LoseMem(m) ==
  /\ m \in valid /\ fails < MaxFail /\ fails' = fails + 1
  /\ lane' = [lane EXCEPT ![m] = [w \in W |-> NoLane]]
  /\ valid' = IF V = "empty-votes" THEN valid ELSE valid \ {m}
  /\ fly' = {f \in fly : f.m # m}
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, recv, img,
                 times, passed, chain, effects, restored, bad, lates>>
(* A connection breaks while a write is on its way, and the writer goes on
   over a new connection. In the design the new connection has a lane of its
   own and readers take the newest of both, so the old write changes nothing
   that is read: Land is empty by the way the model is written, not by search.
   The broken version writes on into the same lane. *)
Reconnect(c, m) ==
  /\ pc[c] \notin {"off", "dead"} /\ lates < MaxLate /\ fly = {} /\ m \in valid
  /\ fly' = {[m |-> m, w |-> c, rec |-> lane[m][c]]} /\ lates' = lates + 1
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, lane, valid, recv, img,
                 times, passed, chain, effects, restored, bad, fails>>
Land ==
  /\ \E f \in fly :
       /\ f.m \in valid
       /\ lane' = IF V = "reused-lane" THEN [lane EXCEPT ![f.m][f.w] = f.rec] ELSE lane
  /\ fly' = {}
  /\ UNCHANGED <<inn, my, pc, ep, st, rr, xs, kn, be, src, pb, sv, ph, hi, bs, dq, direct, valid, recv, img,
                 times, passed, chain, effects, restored, bad, count>>

Next ==
  \/ \E c \in W : Step(c) \/ Push(c) \/ DiskLand(c) \/ Publish(c) \/ Release(c) \/ Note(c)
  \/ \E c \in W, m \in Mem : WritePub(c, m) \/ LookPub(c, m) \/ Reconnect(c, m)
  \/ \E c \in W, e \in 2..MaxEpoch : Claim(c, e)
  \/ \E c \in W, m \in Mem : WritePrep(c, m) \/ LookPrep(c, m) \/ WriteAcc(c, m) \/ LookAcc(c, m)
  \/ \E c \in W : Fence(c) \/ Restore(c, "save") \/ Restore(c, "exact") \/ Restore(c, "own")
  \/ \E c \in W : Hush(c) \/ PutDisk(c) \/ Start(c) \/ BackNoVote(c)
  \/ Reset
  \/ \E m \in Mem : LoseMem(m)
  \/ OpenLocal \/ Panic \/ Settle \/ Land
Spec == Init /\ [][Next]_vars

(* ---- what must always hold ---- *)
(* the copies that could have an effect outside right now *)
Authorized == {c \in W : pc[c] = "run" /\ (direct[c] \/ ep[c] >= floor)}
OneOwner == Cardinality(Authorized) <= 1
(* every answer that left belongs to the agreed state: nothing that the
   outside saw is ever taken back *)
SafeAnswer == \A a \in passed : a.k <= Len(chain.s) /\ chain.s[a.k] = a.g
Once == \A k \in (1..MaxAns) \ Raw : times[k] <= 1
AtMostTwice == \A k \in Raw : times[k] <= 2
NoLateEffect == \A e \in effects : e.epoch = e.acceptedEpoch
Whole == \A s \in restored : s.ram = s.cpu /\ s.cpu = s.disk
Kept == bad = ""
(* the pool holds nothing that is not agreed *)
PoolAgreed == Pre(disk, chain.s)
(* no writer that won its votes is refused at the pool *)
NotRefused == \A c \in W : pc[c] # "refused"
(* no caller ever gets a reset because the machine changed its owner *)
NoReset == ~rst

(* for the keep machine *)
KeepLocal == pc["nb"] = "idle"
AllTwice == \A k \in 1..MaxAns : times[k] <= 2

(* ---- states that must be reachable: each is checked as a rule that must break ---- *)
NeverDoor1 == ~(pc["l2"] = "run" /\ ~direct["l2"])
NeverDoor2 == pc["nb"] # "run"
NeverDoor1Exact == ~(pc["l2"] = "run" /\ src["l2"] = "exact")
NeverDoor2Exact == ~(pc["nb"] = "run" /\ src["nb"] = "exact")
NeverBothInTurn == ~(pc["l2"] = "run" /\ pc["nb"] = "run")
NeverOldRefused == ~(pc["old"] = "closed" /\ pc["nb"] = "run")
NeverTie == ~(valid = Mem /\ pc["l2"] = "idle" /\ pc["nb"] = "idle" /\ ep["l2"] = MaxEpoch /\ ep["nb"] = MaxEpoch /\ floor = 1)
(* Each door tried. One holds the single vote that is left and waits for a
   second for good, the other was refused or waits as well. *)
NeverNoQuorum ==
  ~(/\ Cardinality(valid) = 1
    /\ \A c \in Con : ep[c] > 1 /\ (pc[c] = "idle" \/ (pc[c] = "prep" /\ \A m \in valid : ph[c][m] = "ok"))
    /\ \E c \in Con : pc[c] = "prep")
(* a neighbour raised the floor against an owner that was not dead, and then
   took no more steps: the machine stands still though no server crashed *)
NeverStoppedHealthy == ~(pc["old"] = "closed" /\ pc["nb"] = "fenced" /\ pc["l2"] = "off")
(* Not a rule either: a vote counts a memory that it read before that memory
   was lost. So with two memories lost an owner can still end one vote. *)
NeverAfterTwoLost ==
  [][Cardinality(valid) < 2 => (chain' = chain /\ \A c \in W : kn'[c] <= kn[c] /\ (pc'[c] = "run" => pc[c] = "run"))]_vars
(* the way out of that state: the refused owner runs the machine again *)
NeverBackAgain == ~(pc["old"] = "run" /\ src["old"] = "own" /\ pc["nb"] = "fenced")
(* a writer stopped between its vote and the end of PutDisk, and a later one
   took the same state, went on with the pool and runs the machine *)
NeverWentOn == ~(\E x, y \in W : pc[x] = "putting" /\ pc[y] = "run" /\ ep[y] > ep[x] /\ Len(disk) > 0)
(* a packet from outside meets silence: no one is attached, a rule stands *)
NeverSilent == att \/ hush = {}
NeverLocal == pc["l2"] # "run"
NeverTwiceRaw == \A k \in Raw : times[k] < 2
NeverTwiceAny == \A k \in 1..MaxAns : times[k] < 2

Symm == Permutations(Mem)
=============================================================================
