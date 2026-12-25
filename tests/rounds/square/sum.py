"""sum.py <folder of square.sh>: a row for each state, what each answer cost below it, and what that says to the questions that
hooks.yml has written down before. A state is not counted when an empty loop on this computer itself took more than OFF times
as long, or as short, as in the middle state: then the computer was another one."""
import json
import pathlib
import sys
from collections import Counter
from statistics import median

OFF, SLOWER, ALIKE = 1.3, 1.5, 1.25
# What KVM on AMD calls an exit (arch/x86/include/uapi/asm/svm.h).
NAMES = {0x4e: "fault", 0x60: "interrupt", 0x61: "nmi", 0x64: "window", 0x6e: "rdtsc", 0x72: "cpuid", 0x77: "pause", 0x78: "halt",
         0x79: "invlpg", 0x7a: "invlpga", 0x7b: "port", 0x7c: "msr", 0x80: "vmrun", 0x81: "vmmcall", 0x82: "vmload", 0x83: "vmsave",
         0x84: "stgi", 0x85: "clgi", 0x87: "rdtscp", 0x89: "wbinvd", 0x8d: "xsetbv", 0x400: "page", 0x401: "avic", 0x402: "avic-no"}
folder = pathlib.Path(sys.argv[1])
order = ["P", *(folder / "order.txt").read_text().split(), "Q"]
KIND = {"P": "virtax alone", "Q": "virtax alone again", "A": "not kept, alone", "B": "not kept, beside one", "C": "kept, alone",
        "D": "kept, beside one", "E": "C without hooks", "F": "C with them again", "G": "D without hooks", "S": "C, ours stand still"}


def name_of(reason):
    number = int(reason, 16)
    return NAMES.get(number) or (f"cr{number:#x}" if number < 0x20 else f"{number:#x}")


def each(rows, what):
    return [r for r in rows if r["what"] == what]


states, missing = {}, []
for letter in order:
    file = folder / letter / "rows.jsonl"
    rows = [json.loads(line) for line in file.open()] if file.exists() else []
    for name in sorted({r["name"] for r in rows}):
        mine = [r for r in rows if r["name"] == name]
        if name == "N":
            letter_ = f"{letter}n"
        else:
            letter_ = letter
        states[letter_] = mine
    if not rows or not each(rows, "loop"):
        missing.append(letter)

runner = {s: median(r["loops"]["runner"] for r in rows) for s, rows in states.items()}
usual = median(runner.values()) if runner else 0
counted = {s for s, ns in runner.items() if usual / OFF <= ns <= usual * OFF}
middle = {}
print(f"{'':4}{'':22}{'start ms':>9}{'answer ms':>10}{'9 of 10':>9}{'write ms':>9}{'loop ns: machine':>17}{'server':>7}{'below':>6}"
      f"{'steal %':>8}{'4 KiB':>7}{'2 MiB':>6}")
for s, rows in states.items():
    took = {what: [x / 1e6 for r in each(rows, what) for x in r["said"]] for what in ("start", "answer", "write")}
    middle[s] = {what: median(all_) for what, all_ in took.items()}
    spent = sum(r["took_ns"] for r in rows) / 1e9
    steal = sum(r["runner"].get("steal", 0) for r in rows) / spent
    pages = rows[-1]["pages"]
    print(f"{s:4}{KIND[s[0]] if len(s) == 1 else 'the one beside D or G':22}{middle[s]['start']:9.1f}{middle[s]['answer']:10.2f}"
          f"{sorted(took['answer'])[len(took['answer']) * 9 // 10]:9.2f}{middle[s]['write']:9.2f}"
          f"{median(r['said'][1] / r['said'][0] for r in each(rows, 'loop')):17.0f}{median(r['loops']['server'] for r in rows):7.0f}"
          f"{runner[s]:6.0f}{steal:8.1f}{pages.get('pages_4k', 0):7}{pages.get('pages_2m', 0):6}"
          f"{'' if s in counted else '  NOT COUNTED: this computer was another one'}")

print("\nfor each answer: exits by the server's KVM | by the KVM below: all, out of the machine, handed on to the server | the most, by reason")
for s, rows in states.items():
    mine, many = Counter(), 0
    for r in each(rows, "answer"):
        mine.update({k: v for k, v in r["runner"].items()})
        mine["server"] += r["server"].get("exits", 0)
        many += len(r["said"])
    of = {event: sum(v for k, v in mine.items() if k.startswith(f"{event}:")) / many for event in ("kvm_exit", "kvm_nested_vmexit", "kvm_nested_vmexit_inject")}
    most = Counter({k.split(":")[1]: v for k, v in mine.items() if k.startswith("kvm_exit:")}).most_common(7)
    print(f"{s:4}{mine['server'] / many:7.1f} |{of['kvm_exit']:8.1f}{of['kvm_nested_vmexit']:8.1f}{of['kvm_nested_vmexit_inject']:8.1f} | "
          + ", ".join(f"{name_of(k)} {v / many:.1f}" for k, v in most)
          + f" | its processors ran {mine['ran_ns'] / many / 1e6:.2f} ms and waited {mine['waited_ns'] / many / 1e6:.2f} ms")

print("\nfor each second at rest: exits of this machine, of all others on the server | the server's interrupts by kind")
for s, rows in states.items():
    rest, all_ = each(rows, "rest"), Counter()
    for r in rest:
        all_.update(r["server"])
    spent = sum(r["took_ns"] for r in rest) / 1e9
    kinds = Counter({k[4:]: v for k, v in all_.items() if k.startswith("irq_")}).most_common(7)
    print(f"{s:4}{all_['exits'] / spent:7.0f}{all_['others_exits'] / spent:7.0f} | " + ", ".join(f"{k} {v / spent:.0f}" for k, v in kinds)
          + f" | steal in the server {all_['server_steal'] / spent:.1f} %")


def says(one, other, what):
    """How the first is beside the second one, by the middle answer or the middle start of a program."""
    if not {one, other} <= counted:
        return "-"
    times = middle[one][what] / middle[other][what]
    word = "slower" if times > SLOWER else "faster" if times < 1 / SLOWER else "alike" if 1 / ALIKE <= times <= ALIKE else "between"
    return f"{word} ({times:.2f} times)"


print()
for question, pairs in (("is virtax alone the same at the end", ["QP"]), ("does our server make it slow, with a machine that is not kept", ["AP"]),
                        ("does it that it is kept", ["CA", "DB"]), ("does it go when the hooks go", ["EC", "GD"]),
                        ("and come back with them", ["FE"]), ("does it go when our own programs stand still", ["SC"]),
                        ("does a second machine", ["BA", "DC"])):
    for what in ("start", "answer"):
        print(f"{question}, by the {what}? " + "; ".join(f"{a} beside {b}: {says(a, b, what)}" for a, b in pairs if {a, b} & set(states)))
if missing:
    print(f"MISSING {len(missing)}: {' '.join(missing)}")
    sys.exit(1)
