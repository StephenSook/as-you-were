"""Exercise the command in a small repository, with no dependency on this tree's line numbers."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


class TestJump(unittest.TestCase):
    def setUp(self):
        project = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(project.cleanup)
        self.root = Path(project.name)
        self.script = self.file("tests/ci/jump.py", Path(__file__).with_name("jump.py").read_bytes())
        self.page = self.root / "README.md"

    def file(self, path, data):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data if isinstance(data, bytes) else data.encode())
        return path

    def run_jump(self, *args, expected=0):
        result = subprocess.run([sys.executable, "-I", "-B", self.script, *args],
                                cwd=self.root, capture_output=True, text=True)
        self.assertEqual(result.returncode, expected, result.stdout + result.stderr)
        self.assertEqual(result.stderr, "")
        return result.stdout

    def verify(self, file, source, lines):
        self.file("src/" + file, source)
        links = [f"[see `{file}::{name}`](src/{file}" for name in lines]
        self.file("README.md", " ".join(link + ")" for link in links))
        self.run_jump("--write")
        expected = " ".join(f"{link}#L{line})" for link, line in zip(links, lines.values()))
        self.assertEqual(self.page.read_bytes(), expected.encode())

    def test_rust(self):
        self.verify("lib.rs", """pub mod inner {
    pub struct Car;
    impl Car { pub fn go(&self) {} }
    impl Bus { pub fn go(&self) {} }
    pub enum State { Idle, Run(u32), Stop { hard: bool } }
    pub trait Ride { fn ride(&self); }
    type Alias = Car;
    static mut N: usize = 0;
    const K: usize = 1;
    macro_rules! jump { () => {} }
    /// Start here.
    #[inline]
    pub async fn start() {}
}
""", {"inner": 1, "Car": 2, "Car::go": 3, "Bus::go": 4, "State": 5,
      "State::Run": 5, "Stop": 5, "Ride": 6, "Alias": 7, "N": 8, "K": 9,
      "jump": 10, "inner::start": 13})

    def test_cfg(self):
        self.verify("lib.rs", """fn move_it() {}
#[cfg(test)]
mod checks {
    fn move_it() {}
    #[tokio::test]
    async fn trial() {}
}
fn trial() {}
""", {"move_it": 1, "trial": 6})

    def test_c(self):
        self.verify("io.c", """#define MAX(a,b) ((a) > (b) ? (a) : (b))
static const int limit = 2;
typedef struct { int n; } Box;
enum Mode { Read, Write };
int send(int n);
/* int send(int n) { return 0; } */
static const char *example = "int send(void) {}";
int
send(int n)
{ return n; }
""", {"MAX": 1, "limit": 2, "Box": 3, "Mode::Write": 4, "send": 9})

    def test_zig(self):
        self.verify("a.zig", """const Mode = enum { on, off };
pub const Box = struct {
    pub fn open() void {}
};
var n: u32 = 0;
test "opens" { Box.open(); }
""", {"Mode": 1, "Mode::off": 1, "Box::open": 3, "n": 5, "opens": 6})

    def test_python(self):
        self.verify("a.py", '''"""def serve(): pass"""
LIMIT: int = 2
class App:
    @staticmethod
    async def serve(): pass
''', {"LIMIT": 2, "App": 3, "App::serve": 5})

    def test_shell(self):
        self.verify("a.sh", """# start() { :; }
cat <<'EOF'
start() { :; }
EOF
start () {
    run
}
function run
{ :; }
""", {"start": 5, "run": 8})

    def test_move(self):
        code = self.file("a.rs", "fn go() {}\n")
        self.file("README.md", "[`a.rs::go`](a.rs#L1)")
        self.assertEqual(self.run_jump("--check"), "")
        code.write_bytes(b"\n" * 40 + code.read_bytes())
        report = self.run_jump("--check", expected=1)
        self.assertIn("stale", report)
        self.assertIn("#L41", report)
        self.assertEqual(self.page.read_bytes(), b"[`a.rs::go`](a.rs#L1)")
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), b"[`a.rs::go`](a.rs#L41)")
        self.assertEqual(self.run_jump("--check"), "")

    def test_ambiguous(self):
        self.file("a.rs", "impl A { fn go() {} }\nimpl B { fn go() {} }\n")
        self.file("README.md", "[`a.rs::go`](a.rs#L2)")
        self.assertIn("ambiguous", self.run_jump("--write"))
        self.assertEqual(self.page.read_bytes(), b"[`a.rs::go`](a.rs#L2)")
        self.assertIn("ambiguous", self.run_jump("--check", expected=1))

    def test_a_bare_name_is_the_one_outside_every_type(self):
        self.file("a.rs", "impl A {\n    fn go() {}\n}\nfn go() {}\n")
        self.file("README.md", "[`a.rs::go`](a.rs) [`a.rs::A::go`](a.rs)")
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), b"[`a.rs::go`](a.rs#L4) [`a.rs::A::go`](a.rs#L2)")

    def test_not_definitions(self):
        self.file("a.rs", '''// fn go() {}
/* /* nested */ fn go() {} */
const S: &str = r#"hello " ; fn go() {} "#;
fn caller() { go(); called(); }
''')
        self.file("b.c", "int only(int);\nvoid caller(void) { only(2); }\n")
        data = (b"[`a.rs::go`](a.rs) [`b.c::only`](b.c) [`lost.sh::run`](lost.sh) "
                b"[`a.rs::called`](a.rs)")
        self.file("README.md", data)
        report = self.run_jump("--check", expected=1).splitlines()
        self.assertEqual(len(report), 4)
        self.assertIn("no definition", report[0])
        self.assertIn("no definition", report[1])
        self.assertIn("no such file", report[2])
        self.assertIn("no definition", report[3])
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), data)

    def test_markdown(self):
        self.file("a.rs", "impl A { fn go() {} }\n")
        link = "[`A::go`](a.rs)"
        ignored = (f"~~~rs\n{link}\n~~~\n````\n```\n{link}\n````\n"
                   f"<!-- {link}\n{link} --> [`a.rs::go`](https://example.org/a.rs) "
                   "[`a.rs::go`](a.rs#section) [`go`](a.rs) [`A::go` and `B::go`](a.rs) ")
        self.file("README.md", ignored + link)
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), (ignored + "[`A::go`](a.rs#L1)").encode())

    def test_crlf(self):
        self.file("a.py", "def go(): pass\n")
        self.file("README.md", b"\xef\xbb\xbfHi\r\n[`a.py::go`](a.py)  \r\n")
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), b"\xef\xbb\xbfHi\r\n[`a.py::go`](a.py#L1)  \r\n")

    def test_second_write(self):
        self.verify("a.rs", "fn go() {}\n", {"go": 1})
        before = self.page.read_bytes()
        old = self.page.stat().st_mtime - 60
        os.utime(self.page, (old, old))
        stamp = self.page.stat().st_mtime_ns
        self.run_jump("--write")
        self.assertEqual(self.page.read_bytes(), before)
        self.assertEqual(self.page.stat().st_mtime_ns, stamp)

    def test_pages(self):
        self.file("a.rs", "fn go() {}\n")
        for page, up in [("CLAIMS.md", ""), ("docs/deep/page.md", "../../"), ("results/README.md", "../")]:
            self.file(page, f"[`a.rs::go`]({up}a.rs)")
        self.file("results/other.md", "[`a.rs::go`](../a.rs)")
        self.assertIn("stale: 3", self.run_jump())
        self.assertEqual(len(self.run_jump("--check", expected=1).splitlines()), 3)
        self.run_jump("--write")
        self.assertIn("current: 3", self.run_jump())
