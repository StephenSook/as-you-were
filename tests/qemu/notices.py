#!/usr/bin/env python3
"""Whose software is linked into our programs, and what its licences ask to be handed on with them.

notices.py write <parts> <out> <folder>:<package or *>:<program>[,<program>...]...
                                  <folder> has a Cargo.toml, <program> is a file in <parts>. Makes <out> from what cargo and go
                                  say is linked in, and then does what check does
notices.py check <parts> <out>    looks into the programs themselves: a crate or Go module whose path stands in one, and that
                                  <out> does not name for it, ends this with 1

Nothing is loaded: the sources are those that the programs were just built from. virtax's own release names its lock files and
carries no such texts, so there was none to take over.
"""
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys

TARGET = "x86_64-unknown-linux-gnu"
TEXT = re.compile(r"(?i)^(licen[cs]es?|copying|copyright|notice|unlicense|patents)([-_.].*)?$")
CODE = (".rs", ".go", ".c", ".h", ".py", ".sh", ".js")
CRATE = re.compile(rb"/cargo/registry/src/[^/\0]+/([A-Za-z0-9_-]+-[0-9]+\.[0-9]+\.[0-9]+[A-Za-z0-9.+-]*)/")
CHECKOUT = re.compile(rb"/cargo/git/checkouts/([A-Za-z0-9_.-]+)/")
MODULE = re.compile(rb"([a-z0-9-]+(?:\.[a-z0-9-]+)+/[A-Za-z0-9_./-]*[A-Za-z0-9_-]@v[0-9]+\.[0-9]+\.[0-9]+(?:-[0-9A-Za-z.-]+)?(?:\+incompatible)?)/")
LINE = re.compile(r"^(\S+) (\S+) \| (.+) \| in (.+)$")
GLIBC = b"GLIBC_TUNABLES"  # what it looks for when a program starts, so it stands in each one that has it linked in
RULE = "=" * 100


def run(folder, *command, **more):
    done = subprocess.run(command, cwd=folder, stdout=subprocess.PIPE, text=True, env={**os.environ, **more})
    if done.returncode:
        sys.exit(f"notices: {' '.join(command[:3])} ended with {done.returncode} in {folder}")
    return done.stdout


def texts(folder):
    """The licences and notices in a folder of source, those of code that it has copied in as well. Or one such file."""
    if folder.is_file():
        return {folder.name: folder.read_text(encoding="utf-8").strip()}
    found = [path for path in folder.rglob("*") if path.is_file() and path.suffix not in CODE and
             (TEXT.match(path.name) or path.parent.name.lower() in ("licenses", "licences"))]
    return {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip()
            for path in sorted(found)}


class Linked:
    """All that is linked in, by name and version, with the programs that it is in."""

    def __init__(self):
        self.all, self.known = {}, {}

    def add(self, name, version, licence, folder, programs, source, authors=()):
        entry = self.all.setdefault((name, version), {"licence": licence, "in": set(), "texts": texts(folder), "source": source, "authors": authors})
        entry["in"].update(programs)

    def crates(self, folder, package, programs):
        """What cargo links, without what only runs while it builds: procedural macros and build scripts."""
        folder = folder.resolve()
        if folder not in self.known:
            said = json.loads(run(folder, "cargo", "metadata", "--locked", "--format-version", "1", "--filter-platform", TARGET))
            self.known[folder] = {(x["name"], x["version"], x["source"] is None): x for x in said["packages"]}
        chosen = ["--workspace"] if package == "*" else ["--package", package]
        said = run(folder, "cargo", "tree", "--locked", "--edges", "normal,no-proc-macro", "--target", TARGET, "--prefix", "none",
                   "--no-dedupe", "--format", "{p}", *chosen)
        for line in sorted(set(said.splitlines()) - {""}):
            name, version, *where = line.split(" ", 2)
            ours = bool(where) and where[0].startswith("(/")
            crate = self.known[folder][name, version[1:], ours]
            root = pathlib.Path(crate["manifest_path"]).parent
            if not ours:
                self.add(name, version[1:], crate["license"] or "see its text", root, programs,
                         f"https://crates.io/crates/{name}/{version[1:]}" if crate["source"].startswith("registry+") else crate["source"], crate["authors"])
            elif (root / "go.mod").exists():
                self.modules(root, programs)
            elif name == "virtax-network":
                # Its build script compiles the programs for the kernel's network, each with a list of crates of its own.
                parts = re.findall(r'directory: "([^"]+)"', (root / "build.rs").read_text())
                if not parts:
                    sys.exit(f"notices: {root}/build.rs does not say any more which programs for the kernel it makes")
                for part in parts:
                    self.crates(root / part, "*", programs)

    def modules(self, folder, programs):
        said = run(folder, "go", "list", "-deps", "-f", "{{with .Module}}{{if .Version}}{{.Path}} {{.Version}} {{.Dir}}{{end}}{{end}}", ".",
                   CGO_ENABLED="1", GOTOOLCHAIN="local", GOPROXY="off", GOFLAGS="-mod=readonly")
        for line in sorted(set(said.splitlines()) - {""}):
            name, version, root = line.split(" ", 2)
            self.add(name, version, "see its text", pathlib.Path(root), programs, f"https://{name}")
        go = pathlib.Path(run(folder, "go", "env", "GOROOT", GOTOOLCHAIN="local").strip())
        # Ubuntu's package of Go, which virtax/setup installs, has the text with those of all packages and not in Go's own folder.
        text = go / "LICENSE" if (go / "LICENSE").is_file() else debian(go / "bin/go")[3]
        self.add("go", run(folder, "go", "env", "GOVERSION", GOTOOLCHAIN="local").strip()[2:], "BSD-3-Clause", text, programs, "https://go.dev")


def debian(path):
    """The Ubuntu package that a file is of, the version of its source, and what it says of its licences."""
    path = pathlib.Path(path).resolve()
    package = run("/", "dpkg", "-S", str(path)).split(": ")[0]
    name, version, source = run("/", "dpkg-query", "-W", "-f", "${Package} ${Version} ${source:Version}", package).split()
    return name, version, source, pathlib.Path("/usr/share/doc") / name / "copyright"


def write(parts, out, groups):
    linked = Linked()
    whole = []
    for group in groups:
        folder, package, programs = group.split(":")
        programs = programs.split(",")
        linked.crates(pathlib.Path(folder), package, programs)
        whole += [x for x in programs if GLIBC in (parts / x).read_bytes() and "INTERP" not in run(parts, "readelf", "-lW", x)]
    rust = pathlib.Path(run(pathlib.Path(groups[0].split(":")[0]), "rustc", "--print", "sysroot").strip()) / "share/doc/rust/COPYRIGHT-library.html"
    if not rust.is_file():
        sys.exit(f"notices: {rust} is missing, and it is what Rust's makers say of their library")
    out.with_name("THIRD-PARTY-rust-library.html").write_bytes(rust.read_bytes())
    # Those that have no libraries beside them and Ubuntu's C library in them. The others have musl, which comes with Rust.
    if whole:
        for file, licence in (("libc.a", "LGPL-2.1-or-later"), ("libgcc_eh.a", "GPL-3.0-or-later WITH GCC-exception-3.1")):
            name, version, source, says = debian(run("/", "gcc", f"-print-file-name={file}").strip())
            linked.all[name, version] = {"licence": licence, "in": set(whole), "texts": {"copyright": says.read_text(encoding="utf-8").strip()},
                                         "source": f"Its source is beside this package: as-you-were-<commit>-glibc-{source}-source.tar" if file == "libc.a"
                                         else "https://launchpad.net/ubuntu/+source/gcc-13", "authors": ()}

    known, bare = {}, []
    lines = ["Software of others that is linked into the programs here",
             "",
             "Made by tests/qemu/notices.py while these programs were built. Each line: name, version, licence as its makers name it,",
             "and the programs that it is in. Rust's own library is in all of them: THIRD-PARTY-rust-library.html is what its makers",
             "say of it. virtax, Linux and what is in the guest of a machine: virtax-licences/NOTICE.",
             "Below the list are the texts, each once, with all that it came with.", ""]
    for (name, version), entry in sorted(linked.all.items()):
        lines.append(f"{name} {version} | {entry['licence']} | in {', '.join(sorted(entry['in']))}")
        lines.append(f"    {entry['source']}")
        for text in entry["texts"].values():
            known.setdefault(hashlib.sha256(re.sub(r"\s+", " ", text).encode()).digest(), (text, []))[1].append(f"{name} {version}")
        if not any(entry["texts"].values()):
            lines.append("    It comes without a text of its licence. " + (f"Its authors: {', '.join(entry['authors'])}. " if entry["authors"] else "It names no authors. ") +
                         "The text is in LICENSES or virtax-licences/LICENSES.")
            bare.append((name, version, entry["licence"]))
    here = {path.stem for path in parts.glob("**/LICENSES/*")}
    for name, version, licence in bare:
        # Of one with "or" one is enough. 0BSD asks for nothing to be handed on.
        if not any(set(re.split(r" AND | WITH ", one.strip("() "))) <= here | {"0BSD"} for one in re.split(r" OR |/", licence)):
            sys.exit(f"notices: {name} {version} has no text of its licence, and {licence} is not in LICENSES")
    for text, names in sorted(known.values(), key=lambda pair: pair[1]):
        lines += ["", RULE, *names, RULE, "", text]
    out.write_text("\n".join(lines) + "\n", encoding="utf-8")


def check(parts, out):
    """The programs say themselves what they were made from: the places in the source that their messages name."""
    listed = {}
    for line in out.read_text(encoding="utf-8").split(RULE)[0].splitlines():
        if entry := LINE.match(line):
            for program in entry[4].split(", "):
                listed.setdefault(program, set()).add((entry[1], entry[2]))
    if not listed:
        sys.exit(f"notices: {out} names no program")
    bad = seen = 0
    for path in sorted(p for p in parts.rglob("*") if p.is_file() and not p.is_symlink()):
        data = path.read_bytes()
        if data[:4] != b"\x7fELF":
            continue
        name = path.relative_to(parts).as_posix()
        named = {f"{crate}-{version}" for crate, version in listed.get(name, ())} | {f"{crate}@{version}" for crate, version in listed.get(name, ())}
        there = {found.decode() for pattern in (CRATE, MODULE) for found in pattern.findall(data)}
        there |= {f"a crate from git, {found.decode()}" for found in CHECKOUT.findall(data)}
        if GLIBC in data and "libc6-dev" not in {crate for crate, _ in listed.get(name, ())}:
            there.add("Ubuntu's C library")
        seen += len(there)
        if name not in listed:
            print(f"notices: {out.name} says nothing about {name}")
            bad += 1
        for missing in sorted(there - named):
            print(f"notices: {missing} is in {name}, and {out.name} does not say so")
            bad += 1
    if not seen:
        sys.exit("notices: no program names a single crate, so nothing could be compared")
    print(f"notices: {len(set().union(*listed.values()))} are linked in and listed, {seen} times one was found in a program, {bad} faults")
    return 1 if bad else 0


if __name__ == "__main__":
    if len(sys.argv) > 4 and sys.argv[1] == "write":
        write(pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve(), sys.argv[4:])
    elif len(sys.argv) != 4 or sys.argv[1] != "check":
        sys.exit(__doc__)
    sys.exit(check(pathlib.Path(sys.argv[2]).resolve(), pathlib.Path(sys.argv[3]).resolve()))
