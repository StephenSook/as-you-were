# Machines that had worked for hours when their server crashed

In the counted rounds the machines are seconds or minutes old when the crash comes. This trial asks what becomes of older ones, and whether anything of ours fills up while they work. It was made with As You Were itself (build 00354d0e3) on a rented server. It is one trial with one crash, not a counted round. `before.md` was written before it began, with what we expected.

**What was done.** Four machines worked for 3.5 hours: <!-- fact: age-hours --> two of them made ten small transactions a second in SQLite, each flushed to the disk, and read their whole table again every five minutes; one changed 600 MiB of its memory page by page and checked each page before; one only answered. 32 connections <!-- fact: age-connections --> stayed open the whole time, 20 from another server beside it and 12 from a computer at home, and asked once a second. Then the server's kernel was crashed on purpose, and everything was watched for ten more minutes.

**What came of it.**

- All four machines went on, the last one 1,989 ms after the processors had stopped. <!-- fact: age-goes-on -->
- All 32 connections stayed open. Nothing was wrong and no number went back, before the crash and after it. <!-- fact: age-bad -->
- The 20 connections from the other server waited 2.04 s in the middle <!-- fact: age-caller-waited --> and 3.32 s at the longest <!-- fact: age-caller-waited-longest --> over the crash. In all the hours before and in the ten minutes after it none of them waited longer than a second. <!-- fact: age-long-waits-elsewhere -->
- Both SQLite machines read their table twice more after the crash: 20,001 rows each, none of them bad. <!-- not a result: said-by-the-machines.txt, one trial -->
- The machines' clocks were right: against a straight line through the hour before, they were at most 0.45 ms off after the crash, <!-- fact: age-clock-off --> which is less than an exchange with the other server takes.

**What grew in the hours before.** There were 211 looks, one each minute, and `raise status` said yes in each of them. <!-- fact: age-looks, age-not-protected --> `/keep` did not change by one KiB. <!-- fact: age-keep-grew --> The storage server took much more memory, and that is a page of its own: `results/metal/storage-memory`. `virtax-control` took 12 MiB more, the worker and `virtax-ingress` less than 8, <!-- not a result: from check.txt, one trial --> and we did not look into why. The table is in `check.txt`.

**What we had expected and what was not so.** That after the first ten minutes the memory of the monitors, the worker, the storage server and `raise-net` stays the same within a tenth. The worker and `raise-net` did. The monitors of the two SQLite machines took 15 % more, and the storage server took 42 % more. <!-- not a result: worked out from the table in check.txt, one trial --> That `/keep` takes 60 to 140 MiB with four machines: it took 47.

**Six answers that are set aside.** <!-- fact: age-set-aside --> In them "done" seems to go back, five times before the crash and once nine minutes after it. <!-- not a result: from the rows marked WENT BACK in asked-*.jsonl --> It is our own program in the machine "memory": it writes a 0 into a shared place before each new number, and a reader can see that. `half.md` has the proof, made without any machine, and the rule for setting such an answer aside. Both were written two hours before the crash. In all six the clocks went on, and the next answers are higher again.

**What it does not show.** 3.5 hours are not weeks. One crash, one server, four small machines, little traffic. Machines were not made and removed in between.

**The files.** `looks-*.txt` the looks. `asked-*.jsonl` what the callers saw, thinned out: from an hour before the crash on (at home three minutes) each row is there, before that every tenth good one and each that is not good. The last row of each file says how many rows the whole one has. The computer at home lost its own line for 3.7 s about every 36 s, so its waits above one second before the crash are only counted there. `crash-at.txt` when each caller's own clock saw the crash. `steps.txt` and `console.txt` the comeback, `log.txt` the trial's steps, `status-before.txt` what `raise status` said, `said-by-the-machines.txt` their own words. The programs are `rig/age.py.txt` and `rig/age`.
