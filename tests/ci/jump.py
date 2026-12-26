"""Keep local Markdown links to named definitions on their source lines."""

import argparse
import ast
import os
import re
from bisect import bisect_right
from collections import Counter
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Definition:
    name: str
    line: int
    testing: bool = False
    test: bool = False


def python_names(source):
    def visit(node, prefix):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + child.name
                yield Definition(name, child.lineno)
                yield from visit(child, name + "::")
            elif isinstance(child, (ast.Assign, ast.AnnAssign)):
                for target in child.targets if isinstance(child, ast.Assign) else [child.target]:
                    if isinstance(target, ast.Name) and child.value is not None:
                        yield Definition(prefix + target.id, target.lineno)
            else:
                yield from visit(child, prefix)

    yield from visit(ast.parse(source), "")


def blank(match):
    """Hide text without moving offsets or newlines."""
    return re.sub(r"[^\n]", " ", match[0])


def shell_names(source):
    source = re.sub(r"""(?m)<<-?\s*['"]?(\w+)['"]?[^\n]*\n[\s\S]*?^\t*\1$|"""
                    r'''#[^\n]*|'[^']*'|"(?:\\.|[^"\\])*"''', blank, source)
    for m in re.finditer(r"(?m)^[ \t]*(?:(?:function\s+([\w-]+)(?:\s*\(\s*\))?|([\w-]+)\s*\(\s*\))\s*[{(]"
                         r"|(?:readonly\s+|declare\s+-r\s+)?(\w+)=)", source):
        yield Definition(m[m.lastindex], source.count("\n", 0, m.start()) + 1)


# Strings, character literals (but not Rust lifetimes), and comments.
LITERAL = re.compile(r'//[^\n]*|/\*|r(#+)".*?"\1|"(?:\\.|[^"\\])*"|'
                     r"""'(?:\\.|[^'\\\n])'""", re.S)


def clean(source, kind):
    if kind == ".zig":
        source = re.sub(r"(?m)^[ \t]*\\\\.*", blank, source)
    parts = []
    start = 0
    while m := LITERAL.search(source, start):
        parts.append(source[start:m.start()])
        start = m.end()
        if m[0] == "/*":
            depth = 1
            for end in re.compile(r"/\*|\*/").finditer(source, start):
                if end[0] == "*/":
                    depth -= 1
                elif kind == ".rs":
                    depth += 1
                if not depth:
                    start = end.end()
                    break
            else:
                start = len(source)
        parts.append(re.sub(r"[^\n]", " ", source[m.start():start]))
    return "".join(parts) + source[start:]


RUST = re.compile(r"(?:pub(?:\s*\([^)]*\))?\s+)?(?:(?:unsafe|async|default|extern|const(?=\s+(?:unsafe|extern|fn)\b))\s+)*"
                  r"(macro_rules\s*!|(?:fn|struct|union|enum|type|mod|trait|static|const|macro)\b)"
                  r"\s*(?:mut\s+)?(?:r#)?(\w+)\b")
ZIG = re.compile(r"(?:(?:pub|export|inline|noinline|extern|threadlocal)\s+)*(fn|const|var)\s+(\w+)")
ATTRIBUTE = re.compile(r"#!?\s*\[(?:[^\[\]]|\[[^\]]*\])*\]\s*")


def c_name(head, body):
    """A function must have both a return type and a body."""
    if body and "=" not in head:
        return (re.fullmatch(r"(?:typedef\s+)?(?:struct|union|enum)\s+(\w+)", head)
                or re.match(r"(?:\w+[\s*]+)+(\w+)\s*\(", head))
    if re.match(r"typedef\b", head):
        return re.search(r"\(\s*\*\s*(\w+)\s*\)", head) or re.search(r"(\w+)$", head)
    if not re.match(r"extern\b|(?:struct|enum|union)\s+\w+$", head):
        return re.match(r"(?:\w+[\s*]+)+(\w+)\s*(?:\[[^]]*\]\s*)*(?:=|$)", head)


def braced_names(source, kind):
    """Read item headers at each brace depth. Skip argument lists and array sizes."""
    code = clean(source, kind)
    c = kind in (".c", ".h")
    newlines = [m.start() for m in re.finditer("\n", code)]

    def line(pos):
        return bisect_right(newlines, pos) + 1

    if c:
        for m in re.finditer(r"(?m)^[ \t]*#[ \t]*define\s+(\w+)", code):
            yield Definition(m[1], line(m.start(1)))
        code = re.sub(r"(?m)^[ \t]*#(?:\\\n|[^\n])*", blank, code)
    elif kind == ".zig":
        for m in re.finditer(r'\btest\s+"([^"\n]+)"\s*\{', source):
            if code.startswith("test", m.start()):
                yield Definition(m[1], line(m.start()), test=True)

    # Save the enclosing scope while reading a body.
    stack = []
    prefix, testing, enum = "", False, False
    start = depth = 0
    for mark in re.finditer(r"[][(){};,]", code):
        end, char = mark.start(), mark[0]
        if char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif not depth and (char != "," or enum):
            head = code[start:end].lstrip()
            pos = end - len(head)
            head = head.rstrip()
            start = end + 1
            cfg, test = testing, False
            while attr := ATTRIBUTE.match(head):
                text = re.sub(r"\s+", "", attr[0])
                cfg |= text == "#[cfg(test)]"
                test |= bool(re.match(r"#\[(?:\w+::)*test\b", text))
                head = head[attr.end():]
                pos += attr.end()

            body = char == "{"
            scope, cases, typedef = "", False, False
            if enum:
                if m := re.match(r"(\w+)\b", head):
                    yield Definition(prefix + m[1], line(pos), cfg)
            elif c:
                if not stack:
                    if m := c_name(head, body):
                        scope = m[1]
                        yield Definition(scope, line(pos + m.start(1)))
                    cases = bool(re.match(r"(typedef\s+)?enum\b", head))
                    typedef = head.startswith("typedef")
            elif m := (RUST if kind == ".rs" else ZIG).match(head):
                tag, scope = m.groups()
                if tag != "fn" or body:
                    yield Definition(prefix + scope, line(pos + m.start(2)), cfg, test)
                cases = tag == "enum" or bool(re.search(r"=\s*enum\b", head))
            elif m := re.match(r"(?:unsafe\s+)?impl\b(?:\s*<[^>]*>)?\s+(?:.*?\s+for\s+)?(?:\w+::)*(\w+)", head, re.S):
                scope = m[1]

            if body:
                stack.append((prefix, testing, enum, typedef))
                if scope:
                    prefix += scope + "::"
                testing, enum = cfg, cases
            elif char == "}" and stack:
                prefix, testing, enum, typedef = stack.pop()
                if typedef and (alias := re.compile(r"\s*(\w+)\s*;").match(code, start)):
                    yield Definition(alias[1], line(alias.start(1)))


def definitions(path):
    source = path.read_text(encoding="utf-8", errors="surrogateescape")
    if path.suffix == ".py":
        return python_names(source)
    if path.suffix in (".sh", ".bash", ".zsh"):
        return shell_names(source)
    return braced_names(source, path.suffix)


def lookup(items, name):
    matches = [d for d in items if d.name == name or d.name.endswith("::" + name)]
    tests = [d for d in matches if d.test]
    ordinary = [d for d in matches if not d.testing]
    found = tests or ordinary or matches
    # A bare name means the one outside every type. A method can be named with its type.
    return [d for d in found if d.name == name] or found


FENCE = re.compile(r"(?m)^ {0,3}(`{3,}|~{3,})[^\n]*|<!--")
LINK = re.compile(r"(?<![!\\])\[([^\[\]\n]*)\]\(([^\s()#:]+?\.(?:rs|c|h|zig|py|sh|bash|zsh))(#L\d+|)\)")
NAME = re.compile(r"`([\w./@-]+(?:::[\w-]+)+)`")


def visible(page):
    """Skip entire fences before looking for comments inside them, and vice versa."""
    start = 0
    while m := FENCE.search(page, start):
        yield start, m.start()
        if m[1]:
            close = re.compile(r"(?m)^ {0,3}" + m[1] + m[1][0] + r"*[ \t]*\r?$")
            end = close.search(page, m.end())
            if not end:
                return
            start = end.end()
        else:
            end = page.find("-->", m.end())
            if end < 0:
                return
            start = end + 3
    yield start, len(page)


def links(page, paper, root):
    for start, end in visible(page):
        for m in LINK.finditer(page, start, end):
            names = NAME.findall(m[1])
            if len(names) != 1:
                continue
            if m[2].startswith(("/", "\\")):
                continue
            target = Path(os.path.normpath(paper.parent / m[2]))
            if not target.is_relative_to(root):
                continue
            target = target.resolve()
            if not target.is_relative_to(root):
                continue
            path, _, name = names[0].partition("::")
            if "/" not in path and "." not in path and path != target.stem:
                name = names[0]  # Type::method without a file in the label
            yield m, target, name


def main(argv=None, root=Path(__file__).resolve().parents[2]):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true")
    mode.add_argument("--write", action="store_true")
    args = parser.parse_args(argv)
    counts = Counter()
    cache = {}
    papers = [root / p for p in ("README.md", "CLAIMS.md", "results/README.md")]
    for paper in papers + sorted((root / "docs").rglob("*.md")):
        if not paper.is_file() or not paper.resolve().is_relative_to(root):
            continue
        page = paper.read_bytes().decode("utf-8", "surrogateescape")
        edits = []
        for m, path, name in links(page, paper, root):
            detail = ""
            if not path.is_file():
                status = "no such file"
            else:
                if path not in cache:
                    cache[path] = list(definitions(path))
                found = lookup(cache[path], name)
                if len(found) != 1:
                    status = "ambiguous" if found else "no definition"
                    if found:
                        detail = " at " + ", ".join(f"L{d.line}" for d in found)
                else:
                    anchor = f"#L{found[0].line}"
                    status = "current" if anchor == m[3] else "stale"
                    if status == "stale":
                        edits.append((*m.span(3), anchor))
                        detail = f", expected {anchor}"
            counts[status] += 1
            if status != "current" and (args.check or (args.write and status != "stale")):
                number = page.count("\n", 0, m.start()) + 1
                print(f"{paper.relative_to(root).as_posix()}:{number}: {m[0]}: {status}{detail}")
        if args.write and edits:
            for start, end, anchor in reversed(edits):
                page = page[:start] + anchor + page[end:]
            paper.write_bytes(page.encode("utf-8", "surrogateescape"))
    if not args.check and not args.write:
        for status in ("current", "stale", "ambiguous", "no definition", "no such file"):
            print(f"{status}: {counts[status]}")
    return int(args.check and counts.total() != counts["current"])


if __name__ == "__main__":
    raise SystemExit(main())
