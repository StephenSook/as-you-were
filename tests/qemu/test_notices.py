"""The list of what is linked into our programs: a crate that a program names and the list does not is a fault."""
import importlib.util
import json
import pathlib
import subprocess
import sys

import pytest

HERE = pathlib.Path(__file__).parent
spec = importlib.util.spec_from_file_location("notices", HERE / "notices.py")
notices = importlib.util.module_from_spec(spec)
spec.loader.exec_module(notices)

AT = b"/cargo/registry/src/index.crates.io-1949cf8c6b5b557f/"
LIST = """Software of others
serde 1.0.2 | MIT OR Apache-2.0 | in one, raise/bin/two
    https://crates.io/crates/serde/1.0.2
github.com/some/thing/v3 v3.0.3 | see its text | in one
    https://github.com/some/thing/v3
""" + "\n" + notices.RULE + "\nserde 1.0.2\n" + notices.RULE + "\n\nignored 1.0.0 | MIT | in one\n"


@pytest.fixture
def parts(tmp_path):
    (tmp_path / "raise/bin").mkdir(parents=True)
    (tmp_path / "one").write_bytes(b"\x7fELF" + AT + b"serde-1.0.2/src/lib.rs\0github.com/some/thing/v3@v3.0.3/a.go")
    (tmp_path / "raise/bin/two").write_bytes(b"\x7fELF\0" + AT + b"serde-1.0.2/src/lib.rs")
    (tmp_path / "script").write_bytes(AT + b"other-1.0.0/src/lib.rs")
    (tmp_path / "THIRD-PARTY.txt").write_text(LIST)
    return tmp_path


def check(parts):
    done = subprocess.run([sys.executable, "-I", HERE / "notices.py", "check", parts, parts / "THIRD-PARTY.txt"], capture_output=True, text=True)
    return done.returncode, done.stdout + done.stderr


def test_all_are_named(parts):
    assert check(parts) == (0, "notices: 2 are linked in and listed, 3 times one was found in a program, 0 faults\n")


@pytest.mark.parametrize("more, said", [
    (AT + b"ignored-1.0.0/src/lib.rs", "ignored-1.0.0 is in raise/bin/two"),
    (AT + b"serde-1.0.3/src/lib.rs", "serde-1.0.3 is in raise/bin/two"),
    (b"github.com/some/thing/v3@v3.0.3/a.go", "github.com/some/thing/v3@v3.0.3 is in raise/bin/two"),
    (b"/cargo/git/checkouts/fork-0123/89ab/src/lib.rs", "a crate from git, fork-0123 is in raise/bin/two"),
    (b"GLIBC_TUNABLES", "Ubuntu's C library is in raise/bin/two"),
])
def test_one_that_is_not_named_for_this_program_is_a_fault(parts, more, said):
    with open(parts / "raise/bin/two", "ab") as program:
        program.write(b"\0" + more)
    code, out = check(parts)
    assert code == 1 and f"notices: {said}, and THIRD-PARTY.txt does not say so" in out and "1 faults" in out


def test_a_program_that_the_list_does_not_know_is_a_fault(parts):
    (parts / "three").write_bytes(b"\x7fELF")
    assert check(parts)[0] == 1 and "THIRD-PARTY.txt says nothing about three" in check(parts)[1]


def test_nothing_to_compare_is_no_good_end(parts):
    for name in ("one", "raise/bin/two"):
        (parts / name).write_bytes(b"\x7fELF")
    code, out = check(parts)
    assert code == 1 and "nothing could be compared" in out


def test_texts_are_found_wherever_they_lie_and_code_is_not(tmp_path):
    for name in ("LICENSE-MIT", "vendored/COPYING", "LICENSES/ISC.txt", "src/license.rs", "README.md", "notice.txt"):
        (tmp_path / name).parent.mkdir(exist_ok=True)
        (tmp_path / name).write_text(f" {name}\r\n")
    assert notices.texts(tmp_path) == {name: name for name in ("LICENSE-MIT", "vendored/COPYING", "LICENSES/ISC.txt", "notice.txt")}


def made(tmp_path, monkeypatch, licence, text, program=b"", **more):
    """A program with one crate, as cargo tells of it. Nothing is built."""
    crate, parts = tmp_path / "crate", tmp_path / "parts"
    (parts / "LICENSES").mkdir(parents=True)
    (parts / "LICENSES/MIT.txt").write_text("MIT")
    (parts / "one").write_bytes(b"\x7fELF" + AT + b"small-1.0.0/src/lib.rs\0" + program)
    crate.mkdir()
    if text:
        (crate / "LICENSE").write_text(text)
    said = {"packages": [{"name": "small", "version": "1.0.0", "source": "registry+x", "license": licence, "authors": ["Somebody"],
                          "manifest_path": str(crate / "Cargo.toml")}]}
    rust = tmp_path / "share/doc/rust/COPYRIGHT-library.html"
    rust.parent.mkdir(parents=True)
    rust.write_text("Rust")
    answers = {"cargo metadata": json.dumps(said), "cargo tree": "small v1.0.0\n", "rustc --print": str(tmp_path), "readelf -lW": "INTERP", **more}
    monkeypatch.setattr(notices, "run", lambda folder, *command, **more: answers[" ".join(command[:2])])
    notices.write(parts, parts / "THIRD-PARTY.txt", [f"{tmp_path}:*:one"])
    return (parts / "THIRD-PARTY.txt").read_text()


def test_the_text_of_a_crate_stands_in_the_list(tmp_path, monkeypatch):
    said = made(tmp_path, monkeypatch, "MIT", "Copyright Somebody")
    assert "small 1.0.0 | MIT | in one\n" in said and said.endswith(f"{notices.RULE}\nsmall 1.0.0\n{notices.RULE}\n\nCopyright Somebody\n")


def test_a_crate_without_a_text_needs_one_that_we_have(tmp_path, monkeypatch):
    said = made(tmp_path, monkeypatch, "Apache-2.0 OR MIT", "")
    assert "It comes without a text of its licence. Its authors: Somebody." in said


def test_a_crate_whose_text_is_nowhere_ends_it(tmp_path, monkeypatch):
    with pytest.raises(SystemExit, match="small 1.0.0 has no text of its licence, and Zlib AND MIT is not in LICENSES"):
        made(tmp_path, monkeypatch, "Zlib AND MIT", "")


@pytest.mark.parametrize("program, has_it", [(notices.GLIBC, True), (b"a program with musl", False)])
def test_only_a_program_with_ubuntus_c_library_in_it_names_it(tmp_path, monkeypatch, program, has_it):
    """Its own version and that of its source are not always the same, and the source goes by its own."""
    (tmp_path / "copyright").write_text("its text")
    monkeypatch.setattr(notices, "debian", lambda path: ({"libc.a": "libc6-dev", "libgcc_eh.a": "libgcc-13-dev"}[path], "2.39-0ubuntu8.14+b1", "2.39-0ubuntu8.14", tmp_path / "copyright"))
    more = {"readelf -lW": "", **{f"gcc -print-file-name={file}": file for file in ("libc.a", "libgcc_eh.a")}}
    said = made(tmp_path, monkeypatch, "MIT", "Copyright Somebody", program, **more)
    assert ("in one\n    Its source is beside this package: as-you-were-<commit>-glibc-2.39-0ubuntu8.14-source.tar\n" in said) == has_it == ("libc6-dev" in said)


@pytest.mark.parametrize("own", [True, False])
def test_gos_text_is_found_in_its_own_folder_or_with_ubuntus_package(tmp_path, monkeypatch, own):
    go, says = tmp_path / "go", tmp_path / "copyright"
    go.mkdir()
    says.write_text("as Ubuntu has it")
    if own:
        (go / "LICENSE").write_text("as go.dev has it")
    answers = {"list": "", "GOROOT": f"{go}\n", "GOVERSION": "go1.22.2\n"}
    monkeypatch.setattr(notices, "run", lambda folder, *command, **more: answers[command[1 if command[1] == "list" else 2]])
    monkeypatch.setattr(notices, "debian", lambda path: {go / "bin/go": ("golang-1.22-go", "1", "1", says)}[path])
    linked = notices.Linked()
    linked.modules(tmp_path, ["one"])
    assert list(linked.all["go", "1.22.2"]["texts"].values()) == ["as go.dev has it" if own else "as Ubuntu has it"]
