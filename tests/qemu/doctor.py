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
ELSEWHERE = pathlib.Path(__file__).with_name("elsewhere.txt")


def size(count):
    return f"{count / 1e9:.1f} GB"


class Report:
    def __init__(self):
        self.fine, self.missing, self.packages, self.commands, self.group, self.hopeless = [], [], [], [], None, False

    def lacks(self, what, package=None, command=None, hopeless=False):
        self.missing.append(what)
        if package and package not in self.packages:
            self.packages.append(package)
        if command:
            self.commands.append(command)
        self.hopeless |= hopeless

    def repair(self):
        """One line for all of it, or None if a line cannot do it."""
        if self.hopeless or not (self.packages or self.commands) or (self.packages and not shutil.which("apt-get")):
            return None
        install = [f"apt-get update -q && apt-get install -y {' '.join(self.packages)}"] if self.packages else []
        return f"sudo sh -c '{' && '.join(install + self.commands)}'"


def tools(report, wanted=None):
    lost = {tool: package for tool, package in (wanted or TOOLS).items() if not shutil.which(tool)}
    for tool, package in lost.items():
        report.lacks(f"{tool} is not installed", package)
    if not lost:
        report.fine.append("all programs that it calls are installed")


def virtual_processor(report, device="/dev/kvm"):
    if not os.path.exists(device):
        report.lacks(f"there is no {device}: no KVM on this computer, or it is a virtual one that was given none", hopeless=True)
        return
    if not os.access(device, os.R_OK | os.W_OK):
        me, group = pwd.getpwuid(os.getuid()).pw_name, grp.getgrgid(os.stat(device).st_gid).gr_name
        if me in grp.getgrnam(group).gr_mem:
            report.group = group  # the group is ours already, only this login does not know it yet
        else:
            report.lacks(f"{me} may not open {device}", command=f"usermod -aG {group} {me}")
        return
    try:
        kvm.run(device)
    except (OSError, RuntimeError) as error:
        report.lacks(f"KVM runs no virtual processor here: {error}", hopeless=True)
        return
    report.fine.append("KVM runs a virtual processor")


def nested(report, places=("/sys/module/kvm_amd/parameters/nested", "/sys/module/kvm_intel/parameters/nested")):
    for place in filter(os.path.exists, places):
        module = pathlib.Path(place).parts[-3]
        if pathlib.Path(place).read_text()[:1] in "1Y":
            report.fine.append("a virtual computer can run virtual ones itself")
        else:
            # Taking the module out stops at a virtual computer that runs, so this cannot hurt one.
            report.lacks("KVM inside of KVM is switched off", command=f"modprobe -r {module} && modprobe {module} nested=1")
        return
    if os.path.exists("/dev/kvm"):
        report.lacks("neither kvm_amd nor kvm_intel is loaded", hopeless=True)


def network(report, device="/dev/net/tun"):
    if not os.path.exists(device):
        report.lacks(f"there is no {device}, which carries the server's network cable", command="modprobe tun")


def room(report, folders, disk, memory):
    """disk: {folder: bytes that are still to come}, memory: bytes that the server gets."""
    free = int(re.search(r"MemAvailable: +(\d+)", pathlib.Path("/proc/meminfo").read_text())[1]) * 1024
    line = f"{size(memory)} of memory are needed, {size(free)} are free"
    report.fine.append(line) if free >= memory else report.lacks(line, hopeless=True)
    wanted = {}
    for folder, count in zip(folders, disk):
        at = pathlib.Path(folder)
        while not at.exists():
            at = at.parent
        wanted.setdefault(at.stat().st_dev, [at, 0])[1] += count
    for at, count in wanted.values():
        free = shutil.disk_usage(at).free
        line = f"{size(count)} of disk are needed, {size(free)} are free at {at}"
        report.fine.append(line) if free >= count else report.lacks(line, hopeless=True)


def root(report):
    if os.getuid() and not shutil.which("sudo"):
        report.lacks("sudo is missing, and the server's network cable needs root", hopeless=True)


def password():
    """Whether sudo wants one now. It is asked for once, before anything is made."""
    return os.getuid() != 0 and subprocess.run(["sudo", "-n", "true"], stdin=subprocess.DEVNULL, capture_output=True).returncode != 0


def look(folders, disk, memory):
    report = Report()
    if (platform.system(), platform.machine()) != ("Linux", "x86_64"):
        report.lacks(f"{platform.system()} on {platform.machine()}", hopeless=True)
        return report
    tools(report)
    virtual_processor(report)
    nested(report)
    network(report)
    root(report)
    room(report, folders, disk, memory)
    return report


def show(report, out=sys.stdout):
    for line in report.fine:
        print(f"  fine     {line}", file=out)
    for line in report.missing:
        print(f"  missing  {line}", file=out)
    if report.missing:
        line = report.repair()
        if line:
            print(f"\nThis one line repairs all of it:\n\n  {line}\n", file=out)
        elif report.packages:
            print(f"\nUbuntu calls the packages: {' '.join(report.packages)}\n", file=out)
        if report.hopeless:
            print(f"\n{ELSEWHERE.read_text()}", file=out)
