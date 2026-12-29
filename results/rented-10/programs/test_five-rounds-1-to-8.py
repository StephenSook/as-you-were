# SPDX-License-Identifier: Apache-2.0
"""five.py without a server: does the word on the way of a death come out right, and does each order name what it has to?"""
import sys, tempfile, time, types
from pathlib import Path
sys.argv = ["five.py"]
import five as ways
import as_way

END = ways.USUAL + ": "
SAID = dict(
    oops="[1] die: oops: on processor 3, in insmod (77)\n[1] BUG: kernel NULL pointer dereference, address: 0000000000000008\n[1] Oops: Oops: 0002 [#1] SMP NOPTI\n[1] CPU: 3 UID: 0 PID: 77 Comm: insmod\n[1]  <TASK>\n[1]  </TASK>\n",
    irq="[1] die: irq: on processor 3, in insmod (77)\n[1] die: irq: in the hard interrupt of a timer: yes, over swapper/3 (0)\n[1] kernel BUG at /root/ayw-die/die.c:50!\n[1] Oops: invalid opcode: 0000 [#1] SMP NOPTI\n[1] <IRQ>\n[1] RIP: 0010:in_interrupt_of_a_timer+0x30/0x40 [die]\n",
    vcpu="[1] die: vcpu: an interrupt took processor 5 out of a machine, in its thread cpu 1 (4711)\n[1] Kernel panic - not syncing: die: in the thread of a machine\n[1] <IRQ>\n[1] out_of_a_machine+0x50/0x60 [die]\n",
    lockup="[1] die: lockup: on processor 3, in insmod (77)\n[30] watchdog: CPU3: Watchdog detected hard LOCKUP on cpu 3\n[30] Comm: insmod\n[30] Kernel panic - not syncing: Hard LOCKUP\n",
    write="[1] die: write: 524288 bytes go to nvme0n1 at sector 88064 next, and 17 other writes are under way, over kworker/3:1 (99)\n[1] Kernel panic - not syncing: die: right before a write\n[1] handed_over+0x90/0xa0 [die]\n")
cases = [(f"{way}: its own console", ways.this_way(way, said), lambda w, way=way: w == f"THIS WAY: {way}") for way, said in SAID.items()]
cases += [(f"{way}: the console of {other}", ways.this_way(way, SAID[other]), lambda w: w.startswith("NOT THIS WAY")) for way in SAID for other in SAID if other != way]
cases += [(f"{way}: without the first line of its death", ways.this_way(way, said.replace(as_way.FIRST[way], "another line ")), lambda w: w.startswith("NOT THIS WAY")) for way, said in SAID.items()]
cases += [(f"{way}: the usual ordered crash", ways.this_way(way, "[1] sysrq: Trigger a crash\n[1] Kernel panic - not syncing: sysrq triggered crash\n"), lambda w: w.startswith("NOT THIS WAY")) for way in SAID]


def order(way, rows):
    """What would be ordered, on a server with these threads"""
    ways.on = lambda n, command, seconds=60, **more: rows
    it = ways.Way.__new__(ways.Way); it.args, it.n = types.SimpleNamespace(way=way), "2"
    try: it.told = it.words(7); return it.order(9)
    except ways.Incomplete as error: return f"Incomplete: {error}"


def crash(way, text, login=0, goes=True):
    """The seconds of a crash, with this console"""
    it = ways.Way.__new__(ways.Way); it.args, it.told, it.meta, it.folder = types.SimpleNamespace(way=way), f"way={way}", {}, Path(tempfile.mkdtemp())
    it.ends = lambda n: 0; it.console = lambda n, begin: text.encode() if time.monotonic() > since + 0.2 else b""
    it.goes_on = lambda n: goes; ways.real.ORDERS = it.folder / "orders.txt"
    since, ways.reach, was, ways.DIES = time.monotonic(), lambda n, order: ["sh", "-c", f"exit {login}"], ways.DIES, 7 if login else 1
    try: it.crash("2", 3); said = it.meta["died"]["line"]
    except ways.Loss as error: said = f"Loss: {error}"
    finally: ways.DIES = was
    return types.SimpleNamespace(said=said, notes=(it.folder / "way.txt").read_text(), begin=it.said_from, orders=ways.real.ORDERS.read_text() if ways.real.ORDERS.exists() else "")


def goes_on(boot="b1", lines=True, asks=None, more=1):
    """Whether a server and its machines go on, with this boot id, these connections and this load"""
    it = ways.Way.__new__(ways.Way); it.boot_before, it.crashed, it.asks = "b1", True, types.SimpleNamespace(poll=lambda: asks); began, seen = ways.now(), []
    def boot_of(n):
        if boot is None: raise RuntimeError("no answer")
        return boot
    it.boot_of, it.still = boot_of, lambda: None
    it.confirmed = lambda: seen.append(1) or (5 + more * len(seen), 0)
    it.watched = [types.SimpleNamespace(at=[ways.now() + 10**12 if lines else 0]) for _ in range(2)]
    it.until = lambda what, true, seconds: true() or (_ for _ in ()).throw(ways.Loss(what))
    return it.goes_on("2")


four = "10 virtax-vmm\n11 cpu 0\n12 cpu 1\n20 virtax-vmm\n21 cpu 0\n22 cpu 1\n"
cases += [("the order of an oops", order("oops", ""), lambda o: o == "taskset -c 9 insmod /root/ayw-die/die.ko way=oops"),
          ("the order of a write names how many others there have to be", order("write", ""), lambda o: o.endswith("way=write least=16")),
          ("the drawn number picks one of four threads", order("vcpu", four), lambda o: o.endswith("way=vcpu pid=22")),
          ("insmod is not bound for a machine's thread", order("vcpu", four), lambda o: o.startswith("insmod ")),
          *((f"{way}: its own death is seen", crash(way, said), lambda c, way=way: as_way.FIRST[way] in c.said and "ANOTHER" not in c.notes) for way, said in SAID.items()),
          *((f"{way}: an Oops of another kind is a death too", crash(way, "[1] BUG: unable to handle page fault for address: 01\n[1] Oops: Oops: 0000 [#1] SMP\n"), lambda c: c.said.startswith("Oops: ") and "ANOTHER END" in c.notes) for way in SAID),
          *((f"{way}: a BUG of another place", crash(way, "[1] kernel BUG at mm/slub.c:1!\n"), lambda c: "mm/slub.c" in c.said and "ANOTHER END" in c.notes) for way in SAID),
          ("a processor that is only slow is no death", crash("lockup", "[1] die: lockup: on processor 3\n[27] watchdog: BUG: soft lockup - CPU#0 stuck for 26s!\n"), lambda c: c.said == "Loss: NOT CRASHED: did not die within 90 s" and c.orders.count(" came to nothing: ") == 1),
          ("a server that stands still for good is a loss", crash("lockup", "[1] die: lockup: on processor 3\n", goes=False), lambda c: c.said.startswith("Loss: no line of a death came") and not c.orders),
          ("a module that was refused", crash("oops", "", 126), lambda c: c.said == "Loss: NOT CRASHED: the module was not loaded" and c.orders),
          ("a crash that a deaf console did not show is no order that did not arrive", crash("oops", "", 255, False), lambda c: c.said.startswith("Loss: no line of a death came") and not c.orders),
          ("an order that did not arrive", crash("oops", "", 255), lambda c: c.said == "Loss: NOT CRASHED: the order did not arrive" and c.orders),
          ("a login that ends with the server is no failed one", crash("oops", SAID["oops"], 255), lambda c: "NULL pointer" in c.said),
          ("all goes on", goes_on(), lambda g: g is True), ("another Linux runs", goes_on("b2"), lambda g: g is False), ("the server gives no answer", goes_on(None), lambda g: g is False),
          ("a connection of the asked machine gives no new line", goes_on(lines=False), lambda g: g is False), ("the load has ended", goes_on(asks=0), lambda g: g is False),
          ("the load confirms nothing more", goes_on(more=0), lambda g: g is False),
          ("three threads are not four", order("vcpu", four.replace("22 cpu 1\n", "")), lambda o: o.startswith("Incomplete: four threads"))]
hundred = Path("tests/hundred")
for way in SAID:
    for which in ("panics", "count"):
        text = (hundred / f"{which}.py").read_text(); new = as_way.changed(way, which, text)
        cases += [(f"{way}: {which}.py is changed in one line or in none", sum(a != b for a, b in zip(text.splitlines(), new.splitlines(), strict=True)), lambda n, way=way: n == (way in ("oops", "irq")))]
    first = [line for line in SAID[way].splitlines() if as_way.FIRST[way] in line]
    cases += [(f"{way}: its first line comes once", len(first), lambda n: n == 1)]
red = 0
for name, result, right in cases:
    fine = bool(right(result)); red += not fine; print("ok " if fine else "RED", name, "" if fine else result)
print(f"{len(cases)} cases, {red} RED"); sys.exit(bool(red))
