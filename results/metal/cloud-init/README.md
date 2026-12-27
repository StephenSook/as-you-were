# A comeback that lost its network to another program

What a real server had that no virtual server of ours had shown: a program of the provider that sets up the network at each start. Two trials of As You Were itself on a rented server (build 5b1dc0e8e), one planted panic each, with no machine on the server. They differ in one word on the second Linux's kernel line.

**Without the word.** The second Linux had put the card's address and routes back before the server's own system started. Then cloud-init ran, as it does at each start of this server. It saw that the address was there and left it alone. It added its own default route, asked the provider, and took a default route away again; that is its last act on the routes in its log (`cloud-init.txt`). About two minutes later its own table of the routes has none for the world outside (`routes.txt`). The server was running, and we could not reach it. The watchdog, set to 600 s before the crash, ended that. <!-- not a result: the setting --> With the restart after it, the server answered again after eleven minutes. <!-- not a result: round.txt, one trial -->

**With the word.** `raise arm` now puts `cloud-init=disabled` on the second Linux's line. The same crash: the ping was silent for 2.25 s, <!-- fact: cloud-init-off-ping-silent --> and ssh for 11.42 s. <!-- fact: cloud-init-off-ssh-silent --> No unit of cloud-init that sets up the network ran.

**What it shows.** That a comeback can be right in every step of its own and still be lost to a program that does its usual work at a start. All later trials on this server had the word.

**What it does not show.** One trial each. Linux' table also has no route for the server's own net any more, and which act took that one away we did not find out. Another provider may set up its network with another program; [docs/LIMITS.md](../../../docs/LIMITS.md) says what must be left alone.

**The files.** `round.txt` the crash and the time until ssh answered. `cloud-init.txt` the lines of cloud-init's own log about the network. `journal.txt` the lines of the journal about cloud-init and its client for addresses. `routes.txt` the table. `outside.txt` what another computer saw that asked ten times a second. `steps.txt` the steps of the second Linux. `bash results/metal/check.sh` prints the table's lines again. Lines about anything else are left out, and addresses have a word in their place.
