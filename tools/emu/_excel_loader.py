# SPDX-License-Identifier: GPL-3.0-or-later
"""Run game.exe 1.14d's own table loaders on a .txt, its parser included.

The table load (FUN_00619300) runs once on your own tables, then one loader
again on whatever rows a check wants (load_*.py): CompileTxt (FUN_006122f0),
the column parser (FUN_006bd780), the code and name links and the loader's
own code after them are all game.exe's, as with -txt: each .txt compiled to
a .bin (0x96c8b4) and that read back. Hooked: Storm's file calls, and the
two writes of a .bin (FUN_006121f0, FUN_00613e90's), kept in memory.

A made-up table is written as `column|column` and `cell|cell` lines, so it
reads the same here and in the d2d tests that share it (tests/table_dump.hpp).
"""
# gaps-runs: 00619300
import argparse
import re
import struct
import sys
from pathlib import Path

import emu

ROOT = Path(__file__).resolve().parents[2]
COMPILE_TXT = 0x96C8B4               # -txt: CompileTxt compiles the .txt first and stores its .bin, then reads that
STORE_TABLE = 0x6121F0               # (name, records, bytes, rows): writes a .bin, its row count first
FOPEN, FWRITE, FCLOSE = 0x68239A, 0x684449, 0x681FDC
LOAD_TABLES = 0x619300
PROPERTIES_LINK, TYPES_LINK, COLOURS_LINK, SOUNDS_LINK = 0x96BCD8, 0x96C824, 0x96C5E4, 0x96BDC8
ITEMS, ITEM_COUNT, ITEM_SIZE = 0x96CA5C, 0x96CA58, 0x1A8


def table_bytes(text):
    """A made-up table's .txt bytes."""
    return text.replace("|", "\t").replace("\n", "\r\n").encode("latin-1")


def digest(lines):
    """FNV-1a (64 bits) of the lines, as tests/table_dump.hpp takes it."""
    value = 0xCBF29CE484222325
    for byte in "".join(line + "\n" for line in lines).encode("latin-1"):
        value = (value ^ byte) * 0x100000001B3 & 0xFFFFFFFFFFFFFFFF
    return f"{value:016x}"


class Loaders:
    """game.exe with every table loaded; `load` runs one loader again on other files."""

    def __init__(self, compile_txt=True, names_from=None):
        self.files, self.stored = {}, {}
        self.e = e = emu.Emu()
        real = e.mpq_file

        def file(name):
            stem = name.lower().rsplit("\\", 1)[-1]
            return self.files.get(stem) or self.stored.get(stem) or real(name)

        def store(e):
            """A compiled table's .bin."""
            self.stored[e.cstr(e.arg(0)).lower()] = struct.pack("<I", e.arg(3)) + e.read(e.arg(1), e.arg(2))
            return 0

        def fopen(e):
            """A code buffer's .bin (FUN_00613e90)."""
            self.writing = e.cstr(e.arg(0)).lower().rsplit("\\", 1)[-1]
            self.stored[self.writing] = b""
            return 0x4F00

        def fwrite(e):
            self.stored[self.writing] += e.read(e.arg(0), e.arg(1) * e.arg(2))
            return e.arg(2)

        e.mpq_file = file
        emu.serve_files(e)
        e.hook(STORE_TABLE, store, 4)
        e.hook(FOPEN, fopen, 0)
        e.hook(FWRITE, fwrite, 0)
        e.hook(FCLOSE, lambda e: 0, 0)
        e.crt_init()
        e.w32(0x74F0DC, 1)
        e.w32(0x74F0D8, 1)
        e.w32(COMPILE_TXT, int(compile_txt))
        e.call(LOAD_TABLES, 0, 1, 1, require_return=True)
        self.item_codes = [e.read(e.r32(ITEMS) + row * ITEM_SIZE + 0x80, 4).decode("latin-1").rstrip(" \0")
                           for row in range(e.r32(ITEM_COUNT))]
        # A .bin holds no property or sound names, type or colour codes, and leaves their links empty: another
        # run's from the .txt.
        self.properties = names_from.properties if names_from else self.names(PROPERTIES_LINK)
        self.sounds = names_from.sounds if names_from else self.names(SOUNDS_LINK)
        self.types = names_from.types if names_from else self.codes(TYPES_LINK)
        self.colours = names_from.colours if names_from else self.codes(COLOURS_LINK)

    def load(self, address, tables, *args):
        """Run the loader at `address` with made-up `tables` ({file stem: text or bytes}) in place of the real ones."""
        self.files = {f"{name.lower()}.txt": text if isinstance(text, bytes) else table_bytes(text) for name, text in tables.items()}
        self.e.w32(COMPILE_TXT, 1)
        self.e.call(address, *args, require_return=True)
        self.files = {}

    def text(self, name):
        """A real table's bytes."""
        return self.e.mpq_file(f"data\\global\\excel\\{name}.txt")

    def names(self, link):
        """{row: name} of a name link (FUN_006bd500's tree: name, row +0x20, children +0x24 / +0x28)."""
        out, todo = {}, [self.e.r32(self.e.r32(link) + 0xC)]
        while todo:
            node = todo.pop()
            if node:
                out[self.e.r32(node + 0x20)] = self.e.cstr(node)
                todo += [self.e.r32(node + 0x24), self.e.r32(node + 0x28)]
        return out

    def codes(self, link):
        """{row: code} of a code link (FUN_006bd230: count, room, the sorted {code, row} pairs)."""
        count, _, pairs = struct.unpack("<3I", self.e.read(self.e.r32(link), 12))
        rows = struct.iter_unpack("<4sI", self.e.read(pairs, 8 * count))
        return {row: code.decode("latin-1").rstrip(" \0") for code, row in rows}

    def mods(self, record, count):
        """The property mods at `record` ({code, param, min, max}, 0x10 bytes each) as text; a code of -1 is none. A `state`
        mod's param (a States row) is left out as "?": d2d's apply_mod finds no state by name."""
        found = [struct.unpack("<4i", self.e.read(record + 0x10 * at, 0x10)) for at in range(count)]
        return " ".join("-" if code < 0 else f"{self.properties[code]}/{'?' if self.properties[code] == 'state' else param}/{low}/{high}"
                        for code, param, low, high in found)

    def string_id(self, key):
        """The string a key names (FUN_00524d30), 0 for a key no table has."""
        where = self.e.put(key.encode("latin-1") + b"\0")
        return self.e.call(0x524D30, where, self.e.alloc(4)) & 0xFFFF

    def s16(self, address):
        return struct.unpack("<h", self.e.read(address, 2))[0]

    def u16(self, address):
        return struct.unpack("<H", self.e.read(address, 2))[0]


def d2d_lines(path):
    """What a d2d test printed with `real` (its lines start with "= "; the others are d2d's log)."""
    text = Path(path).read_text(encoding="utf-8", errors="replace")
    return [line[2:] for line in text.splitlines() if line.startswith("= ")]


def show_diff(ours, theirs, most=20):
    """Print the lines that differ; returns how many."""
    differ = [(left, right) for left, right in zip(ours + [""] * (len(theirs) - len(ours)), theirs + [""] * (len(ours) - len(theirs)), strict=True) if left != right]
    for left, right in differ[:most]:
        print(f"  d2d      {left}\n  game.exe {right}")
    return len(differ)


def changed_cells(tables, name, row, columns=None, other=None):
    """The made-up tables with one cell of `row` changed in turn: a number is one more, anything else `other`
    ({column: text}) or blank. Yields (column, tables)."""
    rows = [line.split("|") for line in tables[name].splitlines()]
    for at, title in enumerate(rows[0]):
        if columns is not None and title not in columns:
            continue
        changed = [list(cells) for cells in rows]
        cell = changed[row][at]
        changed[row][at] = (other or {}).get(title) or (str(int(cell) + 1) if cell.lstrip("-").isdigit() else "")
        assert changed[row][at] != cell, f"{title}: nothing to change"
        yield title, {**tables, name: "\n".join("|".join(cells) for cells in changed) + "\n"}


def made_table(columns, *rows):
    """A made-up table's text from its columns and {column: cell} rows; a column a row leaves out is blank."""
    for row in rows:
        assert set(row) <= set(columns), set(row) - set(columns)
    return "\n".join(["|".join(columns), *("|".join(str(row.get(column, "")) for column in columns) for row in rows)]) + "\n"


def quoted(text):
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def write_cases(path, script, tables, lines, real):
    """tests/<name>_cases.inc: the made-up tables, game.exe's lines for them, its digest of the real table."""
    out = [f"// Generated by tools/emu/{script} (game.exe 1.14d's own loader); don't edit, run it with `cases`.",
           "// The tables are made up; of the game's own only game.exe's digest is here.",
           "static constexpr d2d::test::MadeTable kTables[] = {"]
    out += [f"    {{ {quoted(name)},\n" + "\n".join("      " + quoted(row + "\n").replace("\n", "\\n") for row in text.splitlines()) + " }," for name, text in tables.items()]
    out += ["};", "static constexpr const char* kLines[] = {", *(f"    {quoted(line)}," for line in lines), "};",
            f"static constexpr const char* kRealDigest = \"{digest(real)}\";", f"static constexpr std::size_t kRealRows = {len(real)};", ""]
    Path(path).write_text("\n".join(out), encoding="utf-8", newline="\n")
    print(f"{path}: {len(lines)} made-up rows, {len(real)} real ones digested")


def agree(from_bin, from_txt, stale):
    """Whether a line from the .bin is the .txt's; a stale one (main's `stale`) differs, in its word's value alone."""
    word = next((word for start, word in stale.items() if from_bin.startswith(start)), None)
    if word is None:
        return from_bin == from_txt
    return from_bin != from_txt and len({re.sub(rf" {word} \S+", "", line) for line in (from_bin, from_txt)}) == 1


def main(doc, script, cases, made, dump, mutations, texts=None, stale=None):
    """The oracle's command line. made: {table: text}; dump(loaders, tables or None): the lines after running
    the loader on them (None: your own table); mutations(loaders): yields (what, lines) that must differ from
    the made-up table's lines; texts(loaders): more lines for --d2d, in your game's language; stale: {start: word}
    of the lines the shipped .bin has otherwise than its .txt, all of them, whose .bin's are kept: the value after `word` alone may differ."""
    parser = argparse.ArgumentParser(description=doc.splitlines()[0])
    parser.add_argument("what", nargs="?", choices=("check", "cases", "print"), default="check")
    parser.add_argument("--d2d", help="a file of what the d2d test prints with `real`: its lines for your own table against game.exe's")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    loaders = Loaders()
    real = dump(loaders, None)
    from_bin = dump(Loaders(compile_txt=False, names_from=loaders), None)
    if len(from_bin) != len(real) or not all(agree(one, other, stale or {}) for one, other in zip(from_bin, real, strict=True)):
        show_diff(from_bin, real)
        sys.exit("game.exe's lines from the .bin (above as d2d) and the .txt differ")
    real = from_bin
    lines = dump(loaders, made)
    path = ROOT / "tests" / cases
    if args.what == "print":
        print("\n".join(real))
        return
    if args.what == "cases":
        write_cases(path, script, made, lines, real)
        return
    before = path.read_text(encoding="utf-8")
    write_cases(path, script, made, lines, real)
    if path.read_text(encoding="utf-8") != before:
        path.write_text(before, encoding="utf-8", newline="\n")
        sys.exit(f"{cases} isn't what game.exe says now")
    if args.d2d:
        wanted = real + (texts(loaders) if texts else [])
        bad = show_diff(d2d_lines(args.d2d), wanted)
        if bad:
            sys.exit(f"{bad} lines differ")
        print(f"d2d: the same {len(wanted)} lines")
    if args.mutation_check:
        count = missed = 0
        for what, changed in mutations(loaders):
            count += 1
            if changed == lines:
                missed += 1
                print(f"  not seen: {what}")
        print(f"mutations: {count - missed} of {count} seen")
        if missed:
            sys.exit(1)
    print("ok")
