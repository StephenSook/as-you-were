"""Does grown.py name who wrote a page, and does it say UNKNOWN when it cannot? The memory here is a file with a small kept region."""

import json
import struct
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.dont_write_bytecode = True  # still.sh copies every file that lies here
import grown  # noqa: E402

PAGE = grown.PAGE
START = 1 << 20
TABLES, NOTES, ROOM, STRUCTS, GIVEN, END = PAGE, 0xC01000, 0xC0A000, 0xC0B000, 0xC53000, 0x1200000
WORDS = 64
# The first page of the stand-in.
OWN = 0xC80


class Memory:
    """The module's lists, and behind them the pages that are given out. All pages of the region have a number, also those of the lists."""

    def __init__(self, path):
        self.path = path
        with path.open("wb") as file:
            file.truncate(START + END)
        head = grown.HEAD.pack(grown.MAGIC, grown.VERSION, 0, START, END, TABLES, NOTES - TABLES, NOTES, ROOM - NOTES, ROOM, STRUCTS - ROOM,
                               STRUCTS, GIVEN - STRUCTS, GIVEN, 0, WORDS)
        self.write(0, head)

    def write(self, at, text):
        with self.path.open("r+b") as file:
            file.seek(START + at)
            file.write(text)

    def page(self, number, layer, index, text):
        """As the module gives a page out: its bytes, what `struct page` says, and its note."""
        note = layer << grown.INDEX | index
        self.write(number * PAGE, text)
        self.write(STRUCTS + number * WORDS, struct.pack("<Q", note))
        self.write(NOTES + number * 8, struct.pack("<Q", note))

    def stand_in(self, first=OWN, layer=2, region=1, pages=64):
        self.write(TABLES + layer * grown.LAYER, b"a layer")
        entry = bytearray(grown.REGION // 2)
        struct.pack_into("<I", entry, grown.DEPTH, 1)
        struct.pack_into("<I", entry, grown.CHAIN, layer)
        self.write(TABLES + grown.LAYERS * grown.LAYER + region * grown.REGION, entry)
        for index in range(pages):
            self.page(first + index, layer, index, grown.filled(index))


@pytest.fixture
def memory(tmp_path, monkeypatch):
    memory = Memory(tmp_path / "memory")
    monkeypatch.setattr(grown, "MEMORY", str(memory.path))
    monkeypatch.setattr(grown, "BOOT", tmp_path / "boot", raising=False)
    (tmp_path / "boot").write_text("aa5c6597-a05b-4e76-bd17-72b5076b8f40\n")
    return memory


def said(tmp_path, capsys, change, what="kept region", at=START, size=END):
    """What `grown.py anew` says of a piece when this has happened to it."""
    piece = {"at": at, "bytes": size, "what": what}
    (tmp_path / "before").write_text(json.dumps({"held": [piece | grown.seen(piece)]}))
    change()
    grown.anew(tmp_path / "before", tmp_path / "after")
    return [line for line in capsys.readouterr().out.splitlines() if not line.startswith("wrote: at ")]


def test_nothing_changed(memory, tmp_path, capsys):
    assert said(tmp_path, capsys, lambda: None) == [f"since: kept region: pages {END // PAGE}, changed 0"]


def test_a_stand_in_and_the_four_pages_about_it(memory, tmp_path, capsys):
    assert said(tmp_path, capsys, memory.stand_in) == [
        f"since: kept region: pages {END // PAGE}, changed 68",
        "wrote: since: kept region: 4 pages, the module's lists about that stand-in",
        "wrote: since: kept region: 64 pages, the stand-in of this test",
    ]


def test_a_stand_in_where_the_one_of_an_earlier_linux_was(memory, tmp_path, capsys, monkeypatch):
    """A restart leaves the kept memory as it is, and the module gives out the same pages again."""
    monkeypatch.setattr(grown, "BOOT", tmp_path / "boot")
    for boot in "aa5c6597-a05b-4e76-bd17-72b5076b8f40\n", "0b1c2d3e-a05b-4e76-bd17-72b5076b8f40\n":
        grown.BOOT.write_text(boot)
        lines = said(tmp_path, capsys, memory.stand_in)
        assert "wrote: since: kept region: 64 pages, the stand-in of this test" in lines, boot


@pytest.mark.parametrize("at, part", [(0, "head"), (TABLES + 9 * PAGE, "tables"), (NOTES + PAGE, "notes"), (ROOM, "room"), (STRUCTS, "structs"),
                                      (GIVEN, "pages"), ((OWN + 44) * PAGE, "pages")])
def test_another_write_is_not_taken_for_its(memory, tmp_path, capsys, at, part):
    """Also beside a stand-in, and in the middle of it."""

    def both():
        memory.stand_in()
        memory.write(at + (200 if at == 0 else 8), b"another")

    assert f"wrote: since: kept region: 1 pages, UNKNOWN, in its {part}" in said(tmp_path, capsys, both)


def test_a_page_of_a_stand_in_at_a_wrong_place(memory, tmp_path, capsys):
    def swapped():
        memory.stand_in()
        memory.write(OWN * PAGE, grown.filled(1) + grown.filled(0))

    assert "wrote: since: kept region: 2 pages, UNKNOWN, in its pages" in said(tmp_path, capsys, swapped)


def test_the_ring_of_an_iommu(memory, tmp_path, capsys):
    ring = dict(what="ring of commands", at=START + GIVEN, size=2 * PAGE)
    memory.write(GIVEN, struct.pack("<4I", 0x1001, 1 << 28, 7, 0) * 200)
    wait, forget = struct.pack("<4I", 0x2001, 1 << 28, 8, 0), struct.pack("<4I", 0, 3 << 28, 0xFFFFF003, 0x7FFFFFFF)
    assert said(tmp_path, capsys, lambda: memory.write(GIVEN, (forget + wait) * 128), **ring) == [
        "since: ring of commands: pages 2, changed 1", "wrote: since: ring of commands: 1 pages, commands of this Linux to its IOMMU"]
    assert "wrote: since: ring of commands: 1 pages, UNKNOWN, no commands" in said(
        tmp_path, capsys, lambda: memory.write(GIVEN + 64, struct.pack("<4I", 1, 0xF << 28, 0, 0)), **ring)


@pytest.mark.parametrize("driver, who", [(True, "the entry of a card that this Linux has a driver for"), (False, "UNKNOWN, the entry of 0000_01_02.3")])
def test_the_table_of_an_iommu(memory, tmp_path, capsys, monkeypatch, driver, who):
    (tmp_path / "cards" / "0000_01_02.3").mkdir(parents=True)
    monkeypatch.setattr(grown, "card", lambda number: tmp_path / "cards" / f"0000_{number >> 8:02x}_{number >> 3 & 31:02x}.{number & 7}")
    if driver:
        (tmp_path / "drivers" / "nvme").mkdir(parents=True)
        (tmp_path / "cards" / "0000_01_02.3" / "driver").symlink_to(tmp_path / "drivers" / "nvme")
    entry = (1 << 8 | 2 << 3 | 3) * 32
    lines = said(tmp_path, capsys, lambda: memory.write(GIVEN + entry, b"\7" * 32), "table of devices", START + GIVEN, 4 * PAGE)
    assert lines[0] == "since: table of devices: pages 4, changed 1"
    assert lines[1] == f"entry: 0000_01_02.3, {'nvme' if driver else 'no driver'}"
    assert lines[2] == "wrote: since: table of devices: 1 pages, " + who


def test_a_piece_that_has_no_writer(memory, tmp_path, capsys):
    lines = said(tmp_path, capsys, lambda: memory.write(GIVEN, b"x"), "page tables of 0000:00:06.0", START + GIVEN, 2 * PAGE)
    assert lines == ["since: page tables: pages 2, changed 1", "wrote: since: page tables: 1 pages, UNKNOWN"]


def test_what_the_next_linux_wrote_over(memory, tmp_path, capsys, monkeypatch):
    at = START + 5 * PAGE
    piece = {"at": at, "bytes": PAGE, "what": "what the next Linux writes over"}
    file = tmp_path / "held"
    file.write_text(json.dumps({"held": [piece | grown.seen(piece), {"at": START, "bytes": PAGE, "what": "ring of commands", "hashes": []}]}))
    monkeypatch.setattr(grown, "MARK", tmp_path / "mark")
    monkeypatch.setattr(type(grown.MARK), "write_text", lambda path, text: memory.write(int(text, 16) - START, b"\xcc" * PAGE) if path == grown.MARK else path.write_bytes(text.encode()))
    grown.mark(file)
    grown.marked(file)
    memory.write(5 * PAGE + 0xF98, bytes(16))
    grown.marked(file)
    memory.write(5 * PAGE + 8, b"x")
    grown.marked(file)
    assert capsys.readouterr().out.splitlines() == [
        "marked: 1 pages for the next Linux to write over",
        "written: 0 bytes of that page",
        "written: 16 bytes of that page, from 0xf98 on, all zeros",
        "written: 17 bytes of that page, from 0x8 on, not all zeros",
    ]
    # And who compares it later finds the mark, not what was there before.
    assert json.loads(file.read_text())["held"][0]["hashes"] == [grown.short(b"\xcc" * PAGE)]
