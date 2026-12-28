# What `vx node get` says of a server that may crash

`vx node get <worker>` of my build has one line more than virtax's: "Protected". It says whether the machines on that server would go on if its Linux crashed. A yes that is wrong is the worst that this line can do. So these rounds look for one.

Three virtual servers with virtax 0.1.19 and my build `d24c16b48` (a lab commit, not public under this id, [its id here](../../docs/COMMITS.md)), on 26 and 27 December 2026. Other builds and tests ran on the same computer meanwhile, so no time in here is one to hold a server to.

| Round | What | What became of it |
|---|---|---|
| `cases-2` | Ten cases, one after the other. For each the whole sentence that `vx` has to show was written down before (`tests/rounds/protected_cases.json`) | PASS |
| `round-2` | A machine is made, another one is made, the first is stopped and started, a minute without a change, the server's Linux crashes, and a minute later the server is restarted as usual | PASS |
| `cases-1` | The turn before it. My script wrote the word `off` into a file and crashed the server before that file was on the disk. So the case with the switch did not come about | INCOMPLETE |
| `round-1` | The turn before it. virtax started the stopped machine on the other server, and my script waited for it on this one | INCOMPLETE |

An INCOMPLETE round shows nothing, neither good nor bad. The programs were the same in all four. Between the two turns only my scripts changed: the file is written through to the disk now, and the other server is kept out while that one machine starts.

## The ten cases

In each case all three control nodes were asked, and each ended with this sentence. `N` is a number of seconds.

| Case | What was done | "Protected:" |
|---|---|---|
| `ready` | A machine is made | yes (1 machine, asked N s ago) |
| `silent` | A machine is ordered whose init never answers | not known, because silent is to run there, and the worker has not said yet that it does (asked N s ago) |
| `firmware` | A machine runs that cannot come back | no, because 1 of 2 machines would end: firmware (it was started by firmware, whose timer and host bridge are not written down) (asked N s ago) |
| `plugged` | The machine gets one more disk | yes (1 machine, asked N s ago) |
| `worker_gone` | The worker is stopped, its machine runs on | not known, because this server does not answer |
| `switched_off` | `raise grow` is switched off, and the server's Linux crashes | no, because raise grow is switched off here (/etc/raise/grow says off), so this Linux keeps the little memory that it woke with, and only a restart of the server brings back the rest and the second Linux (asked N s ago) |
| `switched_on` | It is switched on again, without a restart | yes (1 machine, asked N s ago) |
| `not_looked` | The server restarts with raise's services held back | not known, because nothing has looked at that on this server since its Linux started (no /run/raise/server.json) (asked N s ago) |
| `looked` | raise's services are started | yes (no machine there, asked N s ago) |
| `without` | My second Linux is removed, and the server restarts | no such line |

In the six cases without a yes there were 469 calls, and none of them said yes, not even for a moment.

## The round with a crash

`round-2` has 1,626 answers: 1,436 said yes, 18 no and 172 not known. None of the yes was wrong. In the minute without a change all 577 said yes. After the crash the line said "not known" until the server answered. Then it said yes again without a person, once `raise status` said so on the server itself. After the usual restart it said "not known", then "no" because no second Linux was loaded yet, then yes.

One call got no answer. It went to the control node on the server that crashed, at that moment, and the program that asks gave it up after its own limit. `session.cast` in the archive is what a terminal showed.

## Reading them again

`tests/rounds/test_node_line.py` unpacks all four and has their judges read them once more. By hand, for one:

```
tar -xJf results/node-line/round-2.tar.xz -C /tmp
python3 -I tests/rounds/protected.py check /tmp/round-2
```

For the cases it is `protected_cases.py check`.

What this does not show:

- A real server. These were virtual ones.
- How often. This is one turn of each.
- A control node that is cut off from the others, and one of virtax's own build beside mine. Tests of the programs have both, these rounds do not.
