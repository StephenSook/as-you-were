#!/usr/bin/env python3
"""Says all at once what this computer lacks to be the outside of a test server, and the one line that repairs it.

Nothing is changed here. try.py asks whether it may run that line.
"""
import grp
import os
import pathlib
import platform
import pwd
import re
import shlex
import shutil
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parent))
import kvm  # noqa: E402

# What the scripts call on this computer, and the Ubuntu package it comes from.
TOOLS = {
    "qemu-system-x86_64": "qemu-system-x86", "qemu-img": "qemu-utils", "ip": "iproute2", "ssh": "openssh-client",
    "ssh-keygen": "openssh-client", "curl": "curl", "jq": "jq", "git": "git", "mke2fs": "e2fsprogs", "flock": "util-linux",
    "setsid": "util-linux", "tar": "tar",
}
GROUP = "kvm"
ELSEWHERE = pathlib.Path(__file__).with_name("elsewhere.txt")
PROCESSOR = pathlib.Path(__file__).resolve().parents[2] / "raise/install/processor.sh"


def size(count):
    return f"{count / 1e9:.1f} GB"


class Report:
    """What is there and what is not. Only two things are ever offered to be done as root: to install packages of the list
    above, and to put this user into the group kvm. Whatever else is wrong is said, and is for a person to look at."""

    def __init__(self):
        self.fine, self.missing, self.later, self.packages, self.member = [], [], [], [], None
        self.join = self.by_hand = self.elsewhere = False

    def lacks(self, what, package=None, by_hand=False, elsewhere=False):
        self.missing.append(what)
        if package and package not in self.packages:
            self.packages.append(package)
        self.by_hand |= by_hand
        self.elsewhere |= elsewhere

    def repair(self):
        """The commands that repair all of it, each a list of words that no shell reads; None if that is not possible."""
        if self.by_hand or self.elsewhere or not (self.packages or self.member) or (self.packages and not shutil.which("apt-get")):
            return None
        commands = []
        if self.packages:
            commands += [["apt-get", "update", "-q"], ["apt-get", "install", "-y", "--no-install-recommends", *self.packages]]
        if self.member:
            commands.append(["usermod", "-aG", GROUP, "--", self.member])
        return [["sudo", *command] for command in commands] if os.getuid() else commands


def leaves(packages, member):
    """The commands that take back what repair() did, for a person to read and to run. Whatever the note about it says, only
    what repair() can have done is named, and only what is still there."""
    commands = []
    there = sorted({package for tool, package in TOOLS.items() if package in packages and shutil.which(tool)})
    if there:
        commands.append(["apt-get", "remove", "--auto-remove", *there])
    me = pwd.getpwuid(os.getuid()).pw_name
    if member == me and any(group.gr_name == GROUP and me in group.gr_mem for group in grp.getgrall()):
        commands.append(["gpasswd", "--delete", me, GROUP])
    return [["sudo", *command] for command in commands] if os.getuid() else commands


def tools(report, wanted=None):
    lost = {tool: package for tool, package in (wanted or TOOLS).items() if not shutil.which(tool)}
    for tool, package in lost.items():
        report.lacks(f"{tool} is not installed", package)
    if not lost:
        report.fine.append("all programs that it calls are installed")


def virtual_processor(report, device="/dev/kvm"):
    if not os.path.exists(device):
        report.lacks(f"there is no {device}: no KVM on this computer, or it is a virtual one that was given none", elsewhere=True)
        return
    if not os.access(device, os.R_OK | os.W_OK):
        me, what = pwd.getpwuid(os.getuid()).pw_name, os.stat(device)
        kvm_group = next((group for group in grp.getgrall() if group.gr_name == GROUP), None)
        if not kvm_group or what.st_gid != kvm_group.gr_gid or what.st_mode & 0o060 != 0o060 or what.st_gid in (os.getegid(), *os.getgroups()):
            report.lacks(f"the user {me} may not open {device}: its owner is {what.st_uid}, its group {what.st_gid}, its mode {what.st_mode & 0o777:o}."
                         f" On Ubuntu the group is {GROUP} and may read and write (660). Look at why it is not so here", by_hand=True)
        elif me in kvm_group.gr_mem:
            report.join = True  # we are in the group already, only this login does not know it yet
            member(report)
        else:
            report.member = me
            report.lacks(f"the user {me} may not open {device}")
            report.later.append(f"whether KVM runs a virtual processor: only a member of the group {GROUP} can see that")
        return
    try:
        kvm.run(device)
    except (OSError, RuntimeError) as error:
        report.lacks(f"KVM runs no virtual processor here: {error}", elsewhere=True)
        return
    report.fine.append("KVM runs a virtual processor")


def member(report):
    """The same look, as a member of the group that this login does not know of yet."""
    if not shutil.which("sg"):
        report.lacks(f"this login began before you were in the group {GROUP}, and there is no sg: log out and in", by_hand=True)
        return
    words = shlex.join([sys.executable, "-I", kvm.__file__])
    run = subprocess.run(["sg", GROUP, "-c", words], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if run.returncode:
        report.lacks(f"KVM runs no virtual processor here, also for the group {GROUP}: {(run.stdout + run.stderr).strip()[-200:]}", elsewhere=True)
    else:
        report.fine.append(f"KVM runs a virtual processor for the group {GROUP}. This login does not know yet that you are in it, ./try sees to that")


def nested(report, places=None):
    places = places or {module: f"/sys/module/{module}/parameters/nested" for module in ("kvm_amd", "kvm_intel")}
    for module, place in places.items():
        if os.path.exists(place):
            if pathlib.Path(place).read_text().strip() in ("1", "Y"):
                report.fine.append("a virtual computer can run virtual ones itself")
            else:
                report.lacks(f"KVM inside of KVM is switched off: {module} has to be loaded with nested=1", by_hand=True)
            return
    if os.path.exists("/dev/kvm"):
        report.lacks("neither kvm_amd nor kvm_intel is loaded", elsewhere=True)


def kind(said=None):
    """The processor of this computer, and whether the computer is a virtual one itself."""
    # SEEN is where processor.sh looks too, when a test gives it another computer to look at.
    said = pathlib.Path(os.environ.get("SEEN", "") + "/proc/cpuinfo").read_text() if said is None else said
    name = re.search(r"(?m)^model name\s*: *(.*)$", said)
    flags = re.search(r"(?m)^flags\s*: *(.*)$", said)
    return name[1].strip() if name else "a processor without a name", bool(flags) and "hypervisor" in flags[1].split()


def computer():
    """One sentence for whoever reads why something did not end here."""
    name, virtual = kind()
    return f"This computer: {name}" + (", and it is a virtual one itself. A machine in a server in it is slow, see docs/LIMITS.md." if virtual else ".")


def not_kept():
    """Why our build could not keep a machine on this computer, or nothing if it can. The test server has the processor that
    this one has, so the script that decides it for a server is asked here too."""
    run = subprocess.run(["bash", str(PROCESSOR), "check"], stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if run.returncode == 0:
        return ""
    return (run.stdout or run.stderr).strip().removeprefix("NOT PROTECTED: ") or f"{PROCESSOR.name} ended with {run.returncode} and without a word"


def rights(status="/proc/self/status"):
    """What root may do here, a bit for each right, as Linux says it of a program of root's. None if sudo runs none just now."""
    if os.getuid() == 0:
        said = pathlib.Path(status).read_text()
    elif shutil.which("sudo"):
        run = subprocess.run(["sudo", "-n", "cat", status], stdin=subprocess.DEVNULL, capture_output=True, text=True)
        said = run.stdout if run.returncode == 0 else ""
    else:
        said = ""
    found = re.search(r"(?m)^CapEff:\s*([0-9a-f]+)$", said)
    return int(found[1], 16) if found else None


def cable(report, status="/proc/self/status", asked=False):
    """Whether root may put up the server's network cable. Without that right the device opens all the same, and only the cable
    is refused, after all was loaded. asked: sudo has the password by now."""
    may = rights(status)
    if may is None and not asked:
        report.later.append("whether root may put up a network cable: ./try looks at that when sudo has your password, before it loads anything")
    elif may is None:
        report.lacks("sudo does not run a program as root for you, and the server's network cable needs that", by_hand=True)
    elif not may >> 12 & 1:
        report.lacks("root may not put up a network cable here: a container needs CAP_NET_ADMIN for that (docker run --cap-add NET_ADMIN)", by_hand=True)


def network(report, device="/dev/net/tun"):
    try:
        os.close(os.open(device, os.O_RDWR))  # opening it makes nothing yet
    except OSError as error:
        report.lacks(f"{device}, which carries the server's network cable, does not open: {error.strerror}. Is the kernel module tun there?", by_hand=True)


def room(report, folders, disk, memory):
    """disk: {folder: bytes that are still to come}, memory: bytes that the server gets."""
    free = int(re.search(r"MemAvailable: +(\d+)", pathlib.Path("/proc/meminfo").read_text())[1]) * 1024
    line = f"{size(memory)} of memory are needed, {size(free)} are free"
    report.fine.append(line) if free >= memory else report.lacks(line, elsewhere=True)
    wanted = {}
    for folder, count in zip(folders, disk):
        at = pathlib.Path(folder)
        while not at.exists():
            at = at.parent
        wanted.setdefault(at.stat().st_dev, [at, 0])[1] += count
    for at, count in wanted.values():
        free = shutil.disk_usage(at).free
        line = f"{size(count)} of disk are needed, {size(free)} are free at {at}"
        report.fine.append(line) if free >= count else report.lacks(line, by_hand=True)


def root(report):
    if os.getuid() and not shutil.which("sudo"):
        report.lacks("sudo is missing, and the server's network cable needs root", by_hand=True)
    else:
        cable(report)


def password():
    """Whether sudo wants one now. It is asked for once, before anything is made."""
    return os.getuid() != 0 and shutil.which("sudo") is not None and subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, capture_output=True).returncode != 0


def look(folders, disk, memory):
    report = Report()
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        report.lacks(f"{platform.system()} on {platform.machine()}", elsewhere=True)
        return report
    tools(report)
    virtual_processor(report)
    nested(report)
    network(report)
    root(report)
    if password():
        report.later.append("whether sudo takes your password: ./try asks for it once, before it makes anything")
    room(report, folders, disk, memory)
    return report


def show(report, out=sys.stdout):
    for line in report.fine:
        print(f"  fine     {line}", file=out)
    for line in report.missing:
        print(f"  missing  {line}", file=out)
    for line in report.later:
        print(f"  not yet  {line}", file=out)
    if report.missing:
        commands = report.repair()
        if commands:
            print(f"\nThis one line repairs all of it:\n\n  {' && '.join(map(shlex.join, commands))}\n", file=out)
        elif report.packages:
            print(f"\nUbuntu calls the packages: {' '.join(report.packages)}\n", file=out)
        if report.elsewhere:
            print(f"\n{ELSEWHERE.read_text()}", file=out)
