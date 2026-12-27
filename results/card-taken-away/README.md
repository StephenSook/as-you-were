# A card is taken away from the running Linux

24 December 2026, a virtual server with an AMD EPYC 4345P, 4 processors and 8 GiB, whose Linux keeps two more cards than it needs: a USB controller and a network card. Linux can take a card off its list (`echo 1 > /sys/bus/pci/devices/<card>/remove`), and the card stays in the server. `raise` then makes the second Linux anew without it. After a crash that second Linux finds a card that it was not told of. Does the machine still go on, and if not, did `raise status` say so before?

`bash tests/qemu/taken.sh <server> usb|net leave|remove|writes <folder>` plays one round: `before.txt` is what `raise status` said before the planted crash, `after.txt` what the server had written down and said after it, `console.txt` its console from the crash on.

- `leave`: the card stays. This is the control.
- `remove`: Linux takes the card away, and the card's driver takes the bus from it, so it writes nowhere.
- `writes`: as `remove`, and then the card gets the bus again, as one has it that was lost while it worked.

## Before the repair, commit e38305cdf

| Folder | `raise status` before the crash | After the crash |
|---|---|---|
| `before-usb-leave` | protected: yes | the machine went on |
| `before-usb-remove` | protected: yes, and not a word about the card | nothing went on: `card 0000:00:03.0 (1b36:000d) may write into memory and is not on the list of the loader` |

So the answer was yes and no machine came back. The second Linux had reset the card with its own driver by then. It did not count that, because the card was on no list.

## After it, commit 8348f9eca

| Folder | `raise status` before the crash | After the crash |
|---|---|---|
| `usb-leave` | protected: yes | the machine went on |
| `usb-remove` | protected: yes | the machine went on: `reset by xhci_hcd`, whose driver shows that the card stopped |
| `usb-writes` | protected: yes | the machine went on, for the same reason |
| `net-leave` | protected: yes | the machine went on |
| `net-remove` | protected: yes, with a note that names the card | the machine went on, because the card has no bus |
| `net-writes` | protected: yes, with a note that names the card and says that no machine goes on if it writes | nothing went on: `card 0000:00:04.0 (8086:10d3) may write into memory and is not on the list of the loader` |

`net-writes` is the round that has to end like this. No driver of the second Linux's own kernel resets this card, so nothing shows that it stopped, and the check still refuses.

## Two more things that belong to these rounds

- `first-pass` has the same rounds on 8348f9eca, played once before. The test did not take its machines away again then, so each round began with one more. In the fourth, `raise status` said that the kept region is too small for all of them, and in the fifth it said that the second Linux has too little memory for five. Both were true. The fourth round failed for that reason, although its machine went on. The fifth was ended by hand while it waited, before its crash, and so was the sixth as it began. The test now takes its machine away after each round.
- `another-build.txt`: before all of this, a round was begun by mistake on a server that still had the programs of e38305cdf, with the installer of a later commit over them. `raise loaded` refused, and `raise status` named the program that did not fit: `virtax-control, process 892, is of another build`. No round was played there.

Taken out of the consoles: the hash of a key that Ubuntu's kernel makes for itself, and one word, the name of an application in Ubuntu's own list of AppArmor profiles, because our check of what goes into this repository refuses it. `SHA256SUMS` is of the files as they are here.
