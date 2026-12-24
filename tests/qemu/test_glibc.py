"""A release hands out the source of the C library that is in it, and of no other version. Ubuntu's archive is a folder here, and
the programs that say what this computer has are played."""
import hashlib
import os
import pathlib
import re
import shutil
import subprocess
import tarfile

import pytest

HERE = pathlib.Path(__file__).resolve().parent
OLD, NEW, OTHER = "2.39-0ubuntu8.13", "2.39-0ubuntu8.14", "2.39-0ubuntu8.99"
SHARED = ("glibc_2.39.orig.tar.xz", "glibc_2.39.orig.tar.xz.asc")


def rows():
    found = {}
    for line in (HERE / "glibc.txt").read_text().splitlines():
        if not line.startswith("#"):
            version, sha, size, path = line.split()
            found.setdefault(version, {})[path.rsplit("/", 1)[1]] = (sha, int(size))
    return found


def names(version):
    return {f"glibc_{version}.dsc", f"glibc_{version}.debian.tar.xz", *SHARED}


def test_each_version_has_its_four_files():
    found = rows()
    assert {OLD, NEW} <= set(found)
    for version, files in found.items():
        assert set(files) == names(version)
        assert {name: files[name] for name in SHARED} == {name: found[OLD][name] for name in SHARED}
    # Two versions with one hash between them were copied, and not looked up.
    assert len({files[f"glibc_{version}{end}"] for version, files in found.items() for end in (".dsc", ".debian.tar.xz")}) == 2 * len(found)


@pytest.fixture
def played(tmp_path):
    """The scripts, a list with the same versions, and an archive with small files of those names."""
    scripts, pool = tmp_path / "repo/tests/qemu", tmp_path / "ubuntu/pool/main/g/glibc"
    pool.mkdir(parents=True)
    shutil.copytree(HERE, scripts, ignore=lambda *_: ["__pycache__"])
    lines = []
    for version in (OLD, NEW):
        for name in sorted(names(version) - {f"glibc_{version}.dsc"}):
            (pool / name).write_text(f"this is {name}\n")
        said = [f"{hashlib.sha256((pool / name).read_bytes()).hexdigest()} {(pool / name).stat().st_size} {name}" for name in sorted(names(version) - {f"glibc_{version}.dsc"})]
        dsc = pool / f"glibc_{version}.dsc"
        dsc.write_text(f"Source: glibc\nVersion: {version}\nChecksums-Sha1:\n 0 0 other\nChecksums-Sha256:\n " + "\n ".join(said) + "\nFiles:\n 0 0 other\n")
        said.append(f"{hashlib.sha256(dsc.read_bytes()).hexdigest()} {dsc.stat().st_size} {dsc.name}")
        lines += [f"{version} {' '.join(line.split()[:2])} pool/main/g/glibc/{line.split()[2]}" for line in said]
    (scripts / "glibc.txt").write_text("# a list\n" + "\n".join(lines) + "\n")
    image = scripts / "image.sh"
    changed, n = re.subn(r"(?m)^archives=.*$", f"archives=(file://{tmp_path}/ubuntu/)", image.read_text())
    assert n == 1
    image.write_text(changed)
    os.environ.pop("AYW_WORK", None)
    return tmp_path


def image(played, version):
    done = subprocess.run(["bash", played / "repo/tests/qemu/image.sh", "glibc", version, played / "source.tar"], capture_output=True, text=True,
                          env=dict(os.environ, AYW_CACHE=str(played / "cache")))
    return done.returncode, done.stderr


def packed(archive):
    with tarfile.open(archive) as tar:
        return {member.name: tar.extractfile(member).read().decode() for member in tar}


def test_each_version_gets_its_own_source(played):
    """Both lie in one folder by then."""
    for version in (OLD, NEW, OLD):
        assert image(played, version)[0] == 0
        found = packed(played / "source.tar")
        assert set(found) == names(version) and f"\nVersion: {version}\n" in found[f"glibc_{version}.dsc"]


def test_a_version_without_a_line_is_named(played):
    code, said = image(played, OTHER)
    assert code == 1 and f"the C library here is glibc {OTHER}, and glibc.txt has the source of {OLD} and {NEW}:" in said
    assert not (played / "source.tar").exists() and not (played / "cache/glibc").exists()


def test_a_beginning_of_a_version_is_not_that_version(played):
    assert image(played, OLD[:-1])[0] == 1 and image(played, OLD.replace(".", "x"))[0] == 1


def test_files_of_two_versions_are_no_source(played):
    listed = played / "repo/tests/qemu/glibc.txt"
    lines = listed.read_text().splitlines()
    of_old, = [line for line in lines if line.startswith(OLD) and line.endswith(".debian.tar.xz")]
    of_new, = [line for line in lines if line.startswith(NEW) and line.endswith(".debian.tar.xz")]
    listed.write_text("\n".join(NEW + of_old.removeprefix(OLD) if line == of_new else line for line in lines) + "\n")
    code, said = image(played, NEW)
    assert code == 1 and f"glibc.txt has other files for glibc {NEW} than glibc_{NEW}.dsc names" in said and not (played / "source.tar").exists()


def release(played, version, verify="", building=None):
    """release.sh up to where it would build: its first call of zig ends it. Or with this in the place of all that it builds."""
    repo, tools, libc = played / "repo", played / "tools", played / "libc.a"
    if building:
        script = repo / "tests/qemu/release.sh"
        before, rest = script.read_text().split("\nparts=$work/parts\n")
        script.write_text(f"{before}\n{building}\n# Ubuntu can update itself while this builds." + rest.split("# Ubuntu can update itself while this builds.")[1])
    libc.write_text("a library")
    tools.mkdir()
    for name, says in {"gcc": f"echo {libc}", "dpkg": f"[ $1 = -S ] && echo libc6-dev:amd64: {libc} || printf '{verify}'", "dpkg-query": f"echo {version}",
                       "zig": "echo zig was called >&2; exit 9", **dict.fromkeys(("cargo", "bpf-linker", "rpmbuild", "dpkg-deb", "rpm"), "exit 9")}.items():
        (tools / name).write_text(f"#!/bin/sh\n{says}\n")
        (tools / name).chmod(0o755)
    git = ["git", "-C", repo, "-c", "user.name=x", "-c", "user.email=x@localhost", "-c", "core.hooksPath=/dev/null"]
    (repo / "virtax").mkdir()
    (repo / "virtax/file").touch()
    (repo / "docs").mkdir()
    for step in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "virtax"]):
        subprocess.run([*git, *step], check=True)
    first = subprocess.run([*git, "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    (repo / "docs/VIRTAX-IMPORT.md").write_text(f"Import commit: `{first}`\n")
    for step in (["add", "-A"], ["commit", "-q", "-m", "ours"]):
        subprocess.run([*git, *step], check=True)
    done = subprocess.run(["bash", repo / "tests/qemu/release.sh", "HEAD", played / "out"], capture_output=True, text=True,
                          env=dict(os.environ, AYW_CACHE=str(played / "cache"), PATH=f"{tools}:{os.environ['PATH']}"))
    return done.returncode, done.stderr, sorted((played / "out").iterdir())


@pytest.mark.parametrize("version", [OLD, NEW])
def test_a_release_takes_the_source_of_the_library_that_is_here(played, version):
    code, said, (archive,) = release(played, version)
    assert code and "packing the source of the memory module" in said, said
    assert re.fullmatch(rf"as-you-were-[0-9a-f]{{12}}-glibc-{re.escape(version)}-source\.tar", archive.name)
    assert set(packed(archive)) == names(version)


def test_a_release_ends_before_it_builds_when_the_library_is_not_known(played):
    code, said, made = release(played, OTHER)
    assert code == 1 and f"the C library here is glibc {OTHER}, and glibc.txt has the source of {OLD} and {NEW}:" in said, said
    assert made == [] and "packing" not in said


def test_a_library_that_is_not_as_ubuntu_made_it_is_not_linked_in(played):
    code, said, made = release(played, NEW, verify="??5?????? /usr/lib/x86_64-linux-gnu/libc.a")
    assert code == 1 and "the files of libc6-dev:amd64 are not as Ubuntu made them" in said and made == [], said


@pytest.mark.parametrize("building, changed", [("true", False), ("echo 'another library' > $(gcc)", True)])
def test_a_library_that_is_updated_during_the_build_ends_it(played, building, changed):
    code, said, _ = release(played, NEW, building=building)
    assert code and (f"the C library here is not the one any more that it was at the beginning, glibc {NEW}: start again" in said) == changed, said
    assert ("release/glibc-needed" in said) != changed, said
