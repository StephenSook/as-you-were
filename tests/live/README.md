# A page from inside a machine whose servers crash

Two virtual servers and one virtax machine. Round after round the Linux of the server under the machine panics. The machine
goes on in the second Linux of that server and moves to the other one while it runs. The crashed server is restarted, and when
it is protected again, the other one is next. The machine serves a page about it. One connection to it is opened before the
first crash and has to stay open.

| File | What it does |
|---|---|
| `live.sh` | makes the servers, starts them, runs the loop, stops them |
| `loop.py` | crash, move, restart, again. A line for each round, and a stop at the first loss. First the same without a crash |
| `guest.py` | runs in the machine: the page, one answer that does not end, and a look at the machine's memory every five seconds |
| `page/` | what a browser gets. The large number counts the lines that this browser heard over one request |
| `console.py` | tells the page from the computer around the servers what their consoles say, while the machine is silent |
| `door.sh` | lets visitors of this computer in to the page: two Linuxes that forward, and no program between |
| `crowd.sh`, `crowd.py` | many visitors at once, who stay or come and go, while the servers crash |
| `crowd_count.py` | what became of them, from the files that `crowd.py` and the loop wrote down |
| `stand_in.py` | the smallest proxy there can be, for `crowd.sh` alone |
| `test_live.py` | the parts that need no server |
| `door-test.sh` | `door.sh` in networks made for the test, as root |

    AYW_STATE=<folder> AYW_NET=<free number> live.sh prepare <our release>
    AYW_STATE=<folder> AYW_NET=<same number> live.sh play <our release> <new folder> --rounds 3 --every 120

Before the first crash `play` lets the loop do two rounds without one (`loop.py try`): the machine moves there and back, and each
server is restarted once. In a round, `rounds.jsonl` says at which moments our end repeated its request during the silence and when
the machine was first heard (`wait`), and `second-linux.txt` who held the memory of the second Linux, what lay on its drive and by
which steps it came up. When more than 79 of 100 parts of that memory are in use after a round, the loop ends by itself with code 4:
the next machine could stand still for lack of it.

## A visitor's connection

Each visitor has one request, and its answer does not end. A line of it comes every 100 ms with the next number, and the browser
counts them and measures the silences.

- **Is it the same machine?** For each visitor the machine draws a secret in its memory and gives the end of a chain of 6,000
  hashes that begins there. After each panic it shows the link before. The browser checks that it leads to the one it had. The link
  comes from somebody who has what that memory held before the panic. It says nothing about where else it may have been. The loop's
  own stream checks it too, and a wrong or a missing link is a loss that ends the loop. A browser counts hashes only for a page that
  came over https or from its own computer. Otherwise the page says "Not checked".
  A chain is enough for eight days with a panic every two minutes. Then the machine has no link left, and the loop ends.
- **How many went through a panic?** The machine counts the streams that were open when the server panicked. One went on when the
  other side has confirmed all that waited for it. Behind a proxy the other side is the proxy.
- **What is lost?** A browser whose stream ended, or that heard nothing for two minutes, says "You have lost stream 12.",
  opens no other one in its place, and tells the machine as soon as it gets through again. The machine counts that once, for
  whoever knows the end of that chain, and at most 20 for one visitor's address behind a proxy. A report changes nothing but this
  count, and a false one can only make it worse. A browser that never gets through again cannot tell. From the machine a closed
  tab looks like a connection that broke, so those are not among the losses.

The counts are in the machine's memory. If it ever starts anew they begin at zero, and the loop has ended with a loss. One of the
connections is the loop's own.

## Many visitors at once

    AYW_STATE=<folder> AYW_NET=<same number> crowd.sh <our release> <new folder> --seed 1 --stay 150 --come 49 -- --rounds 100 --every 110

It plays `live.sh play` in networks of its own, behind `stand_in.py`. With the loop's own stream these visitors take all 200 places.
150 come at the beginning and stay. The other 49 places have one visitor after the other, and the seed says when each comes and goes,
whatever the servers do at that moment. Each has an address of its own, claims another one, and opens its one connection once.

`crowd_count.py` holds each stream against each panic during which it was open. It says `held` when the link for this panic came and
leads to the one before, no line is missing, and the visitor noticed the crash. All else is `LOST`, and so is a stream that ends or
falls silent at any other time. A visitor goes by himself only in the moment in which the next line comes, and not within 65 s after
a silence. So whoever was lost can not look like one who went. `beside` are those who came or went within half a second of the panic:
the machine may have them as not there, and their stream has to be alive all the same. Whoever asked while the server was dead and got
no answer within 60 s, or an error, is shown as `in vain`. Without an answer at any other time he is `LOST`.

Every 2 s a newcomer asks for the page. During a silence he waits for it, or gets an error 502 of the proxy. The count says how many
got one, and how long the slowest of the others waited.

## The console of the server that died

While the Linux under the machine is dead the machine says nothing, so it cannot tell of the panic. With `CONSOLE=<port>` `live.sh`
starts `console.py` on the computer around the servers. It follows the files into which the two servers' serial consoles go, and
sends each new line to the page over a second connection, with the time at which it read the line. The page then shows the panic
during the silence and not after it.

- It has no plan of the loop, and nothing on the page about a panic comes from a clock. A panic stands there because a console
  said so, or later because the loop did.
- Twice a second it sends a word without a line. When the page has heard none for two seconds, it says that this stream is late,
  and takes nothing from it about a server.
- Five kinds of lines leave the computer, those of `SHOWN`, and none with an address in it. Visitors can ask it for nothing else.
- `CONSOLE_EACH` is the bound of one address, also for connections that have not asked yet. Behind a proxy all have one address:
  there it needs `CONSOLE_VISITOR`, as the page needs `--visitor`, and that needs `DOOR_FROM`. It does not start with a bound that
  would be none.
- The page may ask the address behind `--console` and no other one. The browser gets that as a rule from the machine.

This second connection does not go through the servers. It may be opened again as often as it breaks, and nothing is counted over it.

Where connections end: the loop's own caller opens its TCP connection to a port of `vx port`. Kernels forward it, and it ends in
the machine. The page says this of a visitor's connection only with `--way tcp`, which `loop.py` refuses beside a proxy, and only
when the page itself did not come over https: the machine speaks http, so then something in between made https of it. With
`--way proxy` it says that the visitor's connection ends at the proxy, and that the proxy's own one to the machine is the one that
goes on. That is for a proxy of which it was measured. Without a word the way is `unsaid`: the page claims neither, and calls what
the visitor has a stream and not a connection.

`guest.py` takes a feed from elsewhere only for a try outside of a machine. The page then has the mark "MADE-UP FEED" on it. In the
machine there is no word for that.

`DOOR=<port>` lets those in who come to that port of the computer. They get to the page and to nothing else, and the servers
cannot open a connection to the outside through it. It changes the computer's network, so it is only for one that is ours alone.
The machine sees one address for all who come that way. `DOOR_FROM=<address>` lets in a proxy alone.

Strangers may open the page, so every wait of `guest.py` has a bound, for those who do not ask and for those who do not read.
The bounds are counted in the program's own ticks. After a crash all clocks of a machine make one step forward, by the time that
it stood still, and a bound by the clock would then end everybody at once. When all places are taken, a newcomer gets the place of
whoever has been still for longest. Behind a proxy or the door all visitors have one address, and then a single one could
take all 200 streams. With `--way proxy --each <n> --visitor <name>` each visitor gets n of them, by the address that the proxy
writes into that line of the request. This holds only for a proxy that replaces what a visitor wrote there, and only with
`DOOR_FROM`: whoever comes past the proxy could write any address. Without all of that one visitor can take every stream.

## What this does not show

- The servers are virtual ones on one computer.
- The control node and the server with the way in do not crash.
- The machine's memory and its connections are looked at, its disk is not.
- It is a look and no judge. Nothing of it is counted among the results.
