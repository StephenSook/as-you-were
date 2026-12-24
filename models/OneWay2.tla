------------------------------- MODULE OneWay2 -------------------------------
(* Three control servers keep one agreed log. There is only ONE way to agree, for living and crashed servers alike:
   a writer writes into its OWN lane in a memory, THEN reads all lanes there. Two of three memories are enough.
   No program ever answers for its memory. A crash stops the program and keeps the memory. A power cut or a restart
   loses the memory; each server's own lane (its term and its log) is also on its own disk.
   Question: is an agreed change ever lost, are there ever two leaders of one term?

   V names one broken rule. V = "ours" is the design. *)
EXTENDS Naturals, Sequences, FiniteSets, TLC
CONSTANTS Server, None, MaxTerm, MaxLog, MaxFail, V, Late
VARIABLES cpu, valid, term, log, role, gr, acks, mt, ml, st, heard, late, chosen, ldr, bad, cb, fails
vars == <<cpu, valid, term, log, role, gr, acks, mt, ml, st, heard, late, chosen, ldr, bad, cb, fails>>

Last(l) == IF Len(l) = 0 THEN 0 ELSE l[Len(l)]
LE(a, b) == Last(a) < Last(b) \/ (Last(a) = Last(b) /\ Len(a) <= Len(b))
Pre(a, b) == Len(a) <= Len(b) /\ SubSeq(b, 1, Len(a)) = a
Up(s) == cpu[s] = "up"
Go(s) == Up(s) /\ valid[s]
Down == {s \in Server : ~Up(s)}
No == [k |-> "no", n |-> 0]
AllNo == [v \in Server |-> No]
Zero == [v \in Server |-> 0]
NoLate == [t |-> 0, l |-> <<>>]
(* the lane of w in the memory of v; the own lane is the server's own term and log *)
T(v, w) == IF w = v THEN term[v] ELSE mt[v][w]
L(v, w) == IF w = v THEN log[v] ELSE ml[v][w]

Init ==
  /\ cpu = [s \in Server |-> "up"] /\ valid = [s \in Server |-> TRUE]
  /\ term = [s \in Server |-> 0] /\ log = [s \in Server |-> <<>>]
  /\ role = [s \in Server |-> "F"] /\ gr = [s \in Server |-> {}] /\ acks = [s \in Server |-> Zero]
  /\ mt = [v \in Server |-> Zero] /\ ml = [v \in Server |-> [w \in Server |-> <<>>]]
  /\ st = [s \in Server |-> AllNo] /\ heard = [s \in Server |-> {}]
  /\ late = [v \in Server |-> [w \in Server |-> NoLate]]
  /\ chosen = <<>> /\ ldr = [t \in 1..MaxTerm |-> None] /\ bad = "" /\ cb = FALSE /\ fails = 0

Blind(c, v) == V = "no-second-look" \/ (V = "does-not-look-at-own" /\ c = v)

Campaign(c) ==
  /\ Go(c) /\ role[c] # "L" /\ term[c] < MaxTerm
  /\ term' = [term EXCEPT ![c] = @ + 1] /\ role' = [role EXCEPT ![c] = "C"] /\ gr' = [gr EXCEPT ![c] = {}]
  /\ st' = [st EXCEPT ![c] = [AllNo EXCEPT ![c] = [k |-> "vote", n |-> 0]]]
  /\ UNCHANGED <<cpu, valid, log, acks, mt, ml, heard, late, chosen, ldr, bad, cb, fails>>

WriteVote(c, v) ==
  /\ v # c /\ Go(c) /\ role[c] = "C" /\ valid[v] /\ v \notin gr[c] /\ st[c][v] = No
  /\ mt' = [mt EXCEPT ![v][c] = term[c]] /\ st' = [st EXCEPT ![c][v] = [k |-> "vote", n |-> 0]]
  /\ UNCHANGED <<cpu, valid, term, log, role, gr, acks, ml, heard, late, chosen, ldr, bad, cb, fails>>

LookVote(c, v) ==
  /\ Go(c) /\ role[c] = "C" /\ valid[v] /\ st[c][v].k = "vote"
  /\ LET ok == Blind(c, v) \/ \A w \in Server \ {c} : T(v, w) < term[c] /\ LE(L(v, w), log[c])
         g == gr[c] \cup {v} IN
     IF ok /\ Cardinality(g) >= 2
     THEN /\ role' = [role EXCEPT ![c] = "L"] /\ gr' = [gr EXCEPT ![c] = {}]
          /\ log' = [log EXCEPT ![c] = Append(@, term[c])] /\ acks' = [acks EXCEPT ![c] = Zero]
          /\ st' = [st EXCEPT ![c] = [AllNo EXCEPT ![c] = [k |-> "app", n |-> Len(log[c]) + 1]]]
          /\ bad' = (IF ldr[term[c]] \notin {None, c} THEN "two leaders of one term" ELSE bad)
          /\ ldr' = [ldr EXCEPT ![term[c]] = c]
     ELSE /\ gr' = (IF ok THEN [gr EXCEPT ![c] = g] ELSE gr) /\ st' = [st EXCEPT ![c][v] = No]
          /\ UNCHANGED <<role, log, acks, ldr, bad>>
  /\ UNCHANGED <<cpu, valid, term, mt, ml, heard, late, chosen, cb, fails>>

(* take a newer log out of any lane of any memory that can be reached, the own memory included; also how a follower learns *)
Take(c, v, w) ==
  /\ w # c /\ Go(c) /\ role[c] # "L" /\ valid[v] /\ LE(log[c], L(v, w)) /\ L(v, w) # log[c]
  /\ (V # "own-memory-not-read" \/ v # c)
  /\ log' = [log EXCEPT ![c] = L(v, w)] /\ role' = [role EXCEPT ![c] = "F"] /\ gr' = [gr EXCEPT ![c] = {}]
  /\ st' = [st EXCEPT ![c] = AllNo]
  /\ UNCHANGED <<cpu, valid, term, acks, mt, ml, heard, late, chosen, ldr, bad, cb, fails>>

Propose(c) ==
  /\ Go(c) /\ role[c] = "L" /\ Len(log[c]) < MaxLog
  /\ log' = [log EXCEPT ![c] = Append(@, term[c])] /\ st' = [st EXCEPT ![c][c] = [k |-> "app", n |-> Len(log[c]) + 1]]
  /\ UNCHANGED <<cpu, valid, term, role, gr, acks, mt, ml, heard, late, chosen, ldr, bad, cb, fails>>

(* A lane is written on after the part that is there. A lane that does not fit the log is cut first (see Cut). *)
WriteLog(c, v) ==
  /\ v # c /\ Go(c) /\ role[c] = "L" /\ valid[v] /\ acks[c][v] < Len(log[c]) /\ st[c][v] = No
  /\ Pre(ml[v][c], log[c])
  /\ mt' = [mt EXCEPT ![v][c] = term[c]] /\ ml' = [ml EXCEPT ![v][c] = log[c]]
  /\ st' = [st EXCEPT ![c][v] = [k |-> "app", n |-> Len(log[c])]]
  /\ UNCHANGED <<cpu, valid, term, log, role, gr, acks, heard, late, chosen, ldr, bad, cb, fails>>

LookLog(c, v) ==
  /\ Go(c) /\ role[c] = "L" /\ valid[v] /\ st[c][v].k = "app"
  /\ LET ok == Blind(c, v) \/ \A w \in Server \ {c} : T(v, w) <= term[c]
         n == st[c][v].n
         k == [acks[c] EXCEPT ![v] = n]
         l == SubSeq(log[c], 1, n) IN
     IF ~ok
     THEN /\ role' = [role EXCEPT ![c] = "F"] /\ acks' = [acks EXCEPT ![c] = Zero] /\ st' = [st EXCEPT ![c] = AllNo]
          /\ UNCHANGED <<chosen, bad>>
     ELSE /\ acks' = [acks EXCEPT ![c] = k] /\ st' = [st EXCEPT ![c][v] = No] /\ role' = role
          /\ IF Cardinality({x \in Server : k[x] >= n}) >= 2 /\ ~Pre(l, chosen)
             THEN IF ~Pre(chosen, l) THEN chosen' = chosen /\ bad' = "agreed change lost"
                  ELSE /\ chosen' = l
                       /\ bad' = (IF V = "ask-alone" /\ Cardinality(Down) = 2 /\ Len(chosen) > 0 /\ Last(chosen) < term[c]
                                  THEN "alone, after others had agreed" ELSE bad)
             ELSE UNCHANGED <<chosen, bad>>
  /\ UNCHANGED <<cpu, valid, term, log, gr, mt, ml, heard, late, ldr, cb, fails>>

(* ---- failures ---- *)
Wipe(s) ==
  /\ mt' = [mt EXCEPT ![s] = Zero] /\ ml' = [ml EXCEPT ![s] = [w \in Server |-> <<>>]]
  /\ late' = [late EXCEPT ![s] = [w \in Server |-> NoLate]]
  /\ st' = [x \in Server |-> IF x = s THEN AllNo ELSE IF V = "old-step-counts" THEN st[x] ELSE [st[x] EXCEPT ![s] = No]]
Still(s) == role' = [role EXCEPT ![s] = "F"] /\ gr' = [gr EXCEPT ![s] = {}] /\ acks' = [acks EXCEPT ![s] = Zero]

Crash(s) ==
  /\ Up(s) /\ fails < MaxFail /\ fails' = fails + 1 /\ cpu' = [cpu EXCEPT ![s] = "crashed"] /\ Still(s)
  /\ st' = [st EXCEPT ![s] = AllNo] /\ heard' = [heard EXCEPT ![s] = {}]
  /\ \/ late' = late
     \/ \E v \in Server \ {s} : Late /\ role[s] = "L" /\ valid[v] /\ late[v][s] = NoLate
                                /\ late' = [late EXCEPT ![v][s] = [t |-> term[s], l |-> log[s]]]
  /\ UNCHANGED <<valid, term, log, mt, ml, chosen, ldr, bad, cb>>

Power(s) ==
  /\ cpu[s] # "off" /\ fails < MaxFail /\ fails' = fails + 1 /\ cpu' = [cpu EXCEPT ![s] = "off"]
  /\ valid' = [valid EXCEPT ![s] = FALSE] /\ Wipe(s) /\ Still(s) /\ heard' = [heard EXCEPT ![s] = {}]
  /\ UNCHANGED <<term, log, chosen, ldr, bad, cb>>

Boot(s) ==
  /\ ~Up(s) /\ cpu' = [cpu EXCEPT ![s] = "up"] /\ Wipe(s) /\ valid' = [valid EXCEPT ![s] = (V = "votes-at-once")]
  /\ heard' = [heard EXCEPT ![s] = {}]
  /\ UNCHANGED <<term, log, role, gr, acks, chosen, ldr, bad, cb, fails>>

(* a restarted server asks both others what they have ever written: their own lane, from a running program (its disk) or out of a crashed server's memory *)
Hear(s, w) ==
  /\ w # s /\ Up(s) /\ ~valid[s] /\ w \notin heard[s] /\ (Up(w) \/ valid[w])
  /\ heard' = [heard EXCEPT ![s] = @ \cup {w}] /\ mt' = [mt EXCEPT ![s][w] = term[w]] /\ ml' = [ml EXCEPT ![s][w] = log[w]]
  /\ valid' = [valid EXCEPT ![s] = (Cardinality(heard[s]) + 1 >= (IF V = "hears-one" THEN 1 ELSE 2))]
  /\ UNCHANGED <<cpu, term, log, role, gr, acks, st, late, chosen, ldr, bad, cb, fails>>

(* A write of a crashed leader that was still on its way. In the design a new connection has a field of its own,
   so the old write never lies over newer data. The broken version writes into the same field again. *)
Land(v, w) == LET x == late[v][w] IN
  /\ x # NoLate /\ valid[v] /\ late' = [late EXCEPT ![v][w] = NoLate]
  /\ IF V = "same-field-again" THEN mt' = [mt EXCEPT ![v][w] = x.t] /\ ml' = [ml EXCEPT ![v][w] = x.l]
     ELSE /\ mt' = [mt EXCEPT ![v][w] = IF @ > x.t THEN @ ELSE x.t]
          /\ ml' = [ml EXCEPT ![v][w] = IF LE(x.l, @) THEN @ ELSE x.l]
  /\ UNCHANGED <<cpu, valid, term, log, role, gr, acks, st, heard, chosen, ldr, bad, cb, fails>>

(* THE RULE OF A CUT. Only a leader cuts its lane, only back to the part that its lane and its log share, with its
   new vote in the same head, and never from nothing. A cut never removes an agreed entry: cb says that one did.
   Broken versions:
     "writes-anew"         a writer starts its lane again from nothing, whatever it is
     "cuts-one-more"       a leader cuts one entry more than the shared part
     "anyone-cuts"         a writer that does not lead cuts too
     "cut-keeps-old-vote"  the head of the cut keeps the old vote *)
Common(a, b) == LET S == {n \in 0..Len(a) : n <= Len(b) /\ SubSeq(a, 1, n) = SubSeq(b, 1, n)} IN
                SubSeq(a, 1, CHOOSE n \in S : \A m \in S : m <= n)
Cut(c, v) ==
  /\ v # c /\ Go(c) /\ valid[v] /\ ml[v][c] # <<>>
  /\ LET old == ml[v][c]
         keep == Common(old, log[c])
         new == IF V = "writes-anew" THEN <<>>
                ELSE IF V = "cuts-one-more" /\ Len(keep) > 0 THEN SubSeq(keep, 1, Len(keep) - 1)
                ELSE keep
         may == IF V = "writes-anew" THEN TRUE
                ELSE IF V = "anyone-cuts" THEN ~Pre(old, log[c])
                ELSE role[c] = "L" /\ ~Pre(old, log[c]) IN
     /\ may
     /\ ml' = [ml EXCEPT ![v][c] = new]
     /\ mt' = IF V \in {"writes-anew", "cut-keeps-old-vote"} \/ role[c] # "L" THEN mt ELSE [mt EXCEPT ![v][c] = term[c]]
     /\ cb' = (cb \/ \E i \in (Len(new) + 1)..Len(old) : i <= Len(chosen) /\ SubSeq(old, 1, i) = SubSeq(chosen, 1, i))
  /\ UNCHANGED <<cpu, valid, term, log, role, gr, acks, st, heard, late, chosen, ldr, bad, fails>>

Next ==
  \/ \E s, v \in Server : Cut(s, v)
  \/ \E s \in Server : Campaign(s) \/ Propose(s) \/ Crash(s) \/ Power(s) \/ Boot(s)
  \/ \E s, v \in Server : WriteVote(s, v) \/ LookVote(s, v) \/ WriteLog(s, v) \/ LookLog(s, v) \/ Hear(s, v) \/ Land(s, v)
  \/ \E s, v, w \in Server : Take(s, v, w)
Spec == Init /\ [][Next]_vars

Safe == bad = "" /\ \A c \in Server : (Up(c) /\ role[c] = "L" /\ Last(chosen) < term[c]) => Pre(chosen, log[c])
CutKeeps == ~cb

(* ---- narrow searches: each allows one story and every order of events inside it ---- *)
(* a leads, crashes with a write on the way, comes back, leads again, loses power; then c leads. b never leads. *)
Story == cpu["b"] = "up" /\ cpu["c"] = "up" /\ role["b"] = "F" /\ log["b"] = <<>> /\ (role["c"] # "F" => cpu["a"] = "off")
         /\ (log["c"] # <<>> => cpu["a"] = "off") /\ (term["c"] > 0 => cpu["a"] = "off")
(* a leads and something is agreed, then a and b crash, then only c acts. b never leads. *)
Alone == role["b"] = "F" /\ term["b"] = 0 /\ log["b"] = <<>> /\ (cpu["a"] = "up" => term["c"] = 0 /\ log["c"] = <<>>)
         /\ (term["c"] > 0 => Cardinality(Down) = 2) /\ (log["c"] # <<>> => Cardinality(Down) = 2)
         /\ (Cardinality(Down) > 0 => Len(chosen) > 0)
(* a leads and something is agreed, all three crash, only b comes back (empty memory) and acts; c may lose its power at any time after that *)
AllBack == role["c"] = "F" /\ term["c"] = 0 /\ log["c"] = <<>>
           /\ (fails < 3 => term["b"] = 0 /\ log["b"] = <<>> /\ cpu["b"] # "off") /\ (fails > 0 => Len(chosen) > 0)
           /\ (fails > 2 => cpu["a"] # "up" /\ cpu["c"] # "up") /\ (fails < 3 => \A x \in Server : cpu[x] # "off")
           /\ (fails > 0 /\ fails < 3 => role["a"] = "F" \/ cpu["a"] = "up")
(* two leaders in turn: a and c take turns, b only lends its memory. Here a lane really has to be cut back. *)
Turns == role["b"] = "F" /\ term["b"] = 0 /\ log["b"] = <<>>

(* Not a rule: with three terms it is false. A search must break it, else that search never reached a cut. *)
Grows == \A c, v \in Server : (Go(c) /\ role[c] = "L" /\ v # c /\ valid[v]) => Pre(ml[v][c], log[c])
Symm == Permutations(Server)
=============================================================================
