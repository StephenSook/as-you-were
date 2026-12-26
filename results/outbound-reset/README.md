# A machine's own connection, and the restart of its old server: virtax v0.1.21 alone

A machine opens a connection to something outside the cluster. Then it is moved to another server, and the old server is restarted in the usual way. virtax still carries that connection over the card of the old server ([away from a crashed server and home again](../away/README.md)).

**It was reset in 3 of 3 restarts, with virtax v0.1.21 as its makers publish it, when the outside was the one that sends.** With everything the same and no restart it went on. Nothing of our build is in these rounds. We reported it to virtax's makers on 25 December 2026: [issue 2172](https://github.com/boxd-sh/virtax/issues/2172). They confirmed it the same evening with a test of their own. On 26 December they released a first step in v0.1.22 ([#2182](https://github.com/boxd-sh/virtax/pull/2182)): the restarted server answers no machine's connection with a reset any more. The second step is not built, and by their word a connection on which only the outside sends can still end at such a restart. These rounds were not played with v0.1.22.

**These four rounds are trials for that report, and count for no number of ours.** No list was written before them. They are all that were played in this way: none was left out, and none was played again.

| Round | The server's address answers | The reset | The server's network is open, at the earliest | What became of the connection |
|---|---:|---:|---:|---|
| `outside-1` | 4.41 s | 6.40 s | 7.22 s | reset, 0.50 ms after a packet from outside |
| `outside-2` | 4.40 s | 6.45 s | 7.13 s | reset, 0.05 ms after a packet from outside |
| `outside-3` | 4.80 s | 6.40 s | 7.19 s | reset, 0.07 ms after a packet from outside |
| `outside-still` | no restart | none | no restart | went on for 47 s, until the machine was stopped |

The seconds count from the machine's last packet before the restart.

- **What happens.** The old server has its address again before virtax's network is open there. What the outside repeats in that time meets a Linux that knows nothing of the connection, and that Linux answers with a reset. Each reset has a TTL of 64. What the machine sends arrives with 63, because it goes through that server. So the resets are the server's own.
- **The machine is not told.** It runs on, and so do the connections that callers opened to it. Its own side of the connection stayed open and quiet until the test stopped the machine 40 to 41 s later.
- **It can last longer than these rounds show.** Here each reset came before the server's network was open. virtax's makers write in the issue that the time ends only when the machine sends again, so a connection on which only the outside sends does not get past the restart.
- **It matters who sends.** Here the outside sends 1,000 bytes twenty times a second and the machine only reads, as in a download. In the [counted rounds](../away/README.md) the machine sends, and gets a short answer to each line. There the connection went on in all six, and in the seven practice rounds before them it was reset in two.

## How they were played

With `tests/rounds/away.py` of commit 585e95ed9 and `changes.patch` over it: v0.1.21 in place of v0.1.19, and the outside sends. `outside-still` had `no-restart.patch` over that as well: 8 s of waiting in place of the restart. Each round had a cluster of its own, of virtual servers on one computer, and was `away.py run <folder> --plain --from 61 --to 62 --seed 1 --settle 0`. Beside it ran `tcpdump -i any -n -U -s 128 'arp or tcp port 7700 or (tcp port 22 and tcp[13] & 7 != 0)'` on the computer below the servers.

The judge of `away.py` says FAIL for all four, because it looks for lines that the machine sends. That says nothing here.

## How to count again

`python3 tests/rounds/outbound_reset.py --check results/outbound-reset` reads each round again from its files:

- `capture.pcap`: the packets, as the computer below the servers saw them.
- `steps.jsonl`, `far.jsonl` and `old.jsonl`: when each step was ordered, what the outside sent, and what the machine told its caller about its own connection.
- `journal-a-home.txt`: the log of the old server since its new start. That server's clock can be behind after a start. So its log is set to the clock of the packets, by the moment it asks for the address of the pool. That is why the table says "at the earliest".

The other logs of these rounds are not here. No number on this page comes from them.

## What this does not show

- Real servers. These start in under 5 s, so it was the same repeat that fell into the gap each time, the one after about 6.4 s. On a server that starts more slowly it is a later one, and that one can miss the gap.
- How often it happens in use. When only the machine sends, nothing may arrive in the gap.
- `vx node drain`. The machine was moved with `vx machine move`.
