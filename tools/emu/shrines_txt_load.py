# SPDX-License-Identifier: GPL-3.0-or-later
"""shrines.txt's registration: build the column list, call CompileTxt, keep the table pointer.

Run: cd tools/emu && .venv/bin/python shrines_txt_load.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00641320

`FUN_00641320` (shrines_txt_load, 0x641320..0x6414a1) takes no stack argument;
its only caller FUN_00619300 passes ECX = EDI, a pool pointer it forwards
unchanged (`0x619452 mov ecx, edi`). The body zeroes the fields of a 0xdc-byte
frame and writes eleven column-list entries of 0x14 bytes (`{name, type, size,
record offset, link}`, the last the `end` terminator) before calling CompileTxt
(FUN_006122f0, stdcall, five arguments: the pool, the name at 0x6eb178 "shrines",
&list, &DAT_0096d46c, 0xb8), and stores the returned table pointer at
DAT_0096d468 — the slot shrine_row_at (FUN_006414b0) walks.

The oracle runs the function with CompileTxt hooked. The hook reads the five
arguments off the stack, parses the list back through the columns pointer (the
read bin_columns.py does when it boots the whole table load), and answers a
sentinel; DAT_0096d46c is planted and left alone, since in real life CompileTxt
writes the row count there. Checks: the recorded event matches the transcribed
model, DAT_0096d468 ends up holding the sentinel, DAT_0096d46c keeps its value.
`--mutation-check` reports the planted deviations it catches.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x641320
COMPILE_TXT = 0x6122F0          # stdcall: pool, name, columns, &rows, record size (ret 0x14)
RESULT_ADDR = 0x96D468          # where the table pointer is stored
ROWSOUT_ADDR = 0x96D46C         # &rows handed to CompileTxt; shrines_count returns this slot
NAME_ADDR = 0x6EB178            # "shrines"
REC_SIZE = 0xB8                 # the record size, and the stride shrine_row_at uses
SENTINEL = 0xCAFE1234           # what the hooked CompileTxt returns

# The ten columns and the terminator, transcribed from the disassembly
# (tools/emu/txt_fields.py 641320 agrees: same names, types, sizes and offsets).
_ROWS = [
    ("Code", 4, 0x00), ("Arg0", 2, 0x04), ("Arg1", 2, 0x08),
    ("Duration in frames", 2, 0x0C), ("reset time in minutes", 4, 0x10),
    ("rarity", 4, 0x11), ("view name", 1, 0x12), ("niftyphrase", 1, 0x32),
    ("effectclass", 4, 0xB2), ("LevelMin", 2, 0xB4),
]
COLUMNS = [(name, kind, 0x1F if name == "view name" else (0x7F if name == "niftyphrase" else 0), off)
           for name, kind, off in _ROWS]
END = ("end", 0, 0, 0x00)


class CaseFailure(Exception):
    pass


class Model:
    """What the function should hand CompileTxt and leave in memory, with mutation hooks."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, pool, planted):
        columns = list(COLUMNS) + [END]
        name, rec_size, rowsout = "shrines", REC_SIZE, ROWSOUT_ADDR
        if self.m == "recsize_wrong":
            rec_size = 0xB4                     # the last offset, not past its field
        elif self.m == "rowsout_wrong":
            rowsout = 0x96D470                  # the next slot's address
        elif self.m == "name_string_wrong":
            name = "shrine"
        elif self.m == "list_truncated":
            columns.pop()                       # stops before the terminator
        elif self.m == "entry_after_terminator":
            columns.append(("LevelMax", 2, 0, 0xB6))
        elif self.m == "view_name_size_off":
            columns = [(n, kind, 0x20 if n == "view name" else size, off)
                       for (n, kind, size, off) in columns]
        elif self.m == "niftyphrase_offset_shifted":
            columns = [(n, kind, size, 0x33 if n == "niftyphrase" else off)
                       for (n, kind, size, off) in columns]
        elif self.m == "rarity_offset_wrong":
            columns = [(n, kind, size, 0x10 if n == "rarity" else off)
                       for (n, kind, size, off) in columns]
        elif self.m == "effectclass_type_word":
            columns = [(n, 3 if n == "effectclass" else kind, size, off)
                       for (n, kind, size, off) in columns]
        pool_arg = 0 if self.m == "pool_not_forwarded" else pool
        event = ("compile", name, pool_arg, columns, rec_size, rowsout)
        fields = {RESULT_ADDR: SENTINEL, ROWSOUT_ADDR: planted}
        if self.m == "result_store_off":
            fields = {ROWSOUT_ADDR: SENTINEL, RESULT_ADDR: 0}
        return event, fields


class Rig:
    """Runs the real function with CompileTxt hooked; records what it hands over."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.events = []
        held = self.cstr(NAME_ADDR)
        if held != "shrines":
            raise CaseFailure(f"{NAME_ADDR:#x} holds {held!r}, not the 'shrines' this oracle reads")
        head = bytes(self.mu.mem_read(FUNC, 9))
        if head != bytes.fromhex("558bec81ecdc000000"):
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with push ebp; mov ebp,esp; sub esp,0xdc")
        self.machine.hook(COMPILE_TXT, self.on_compile, 5)   # callee pops five dwords

    def cstr(self, address):
        data = bytes(self.mu.mem_read(address, 64))
        text = data.split(b"\0")[0]
        return text.decode("latin-1") if all(32 <= b < 127 for b in text) else None

    def parse_columns(self, ptr):
        """Read the list back through its columns pointer; the last entry is the terminator."""
        columns = []
        for _ in range(64):
            name_va, kind, size, off, link = struct.unpack("<5I", self.mu.mem_read(ptr, 20))
            if link != 0:
                raise CaseFailure(f"entry {len(columns)} at {ptr:#x}: link {link:#x}, not zero")
            text = self.cstr(name_va) if 0x400000 <= name_va < 0x80000000 else None
            columns.append((text, kind, size, off))
            ptr += 20
            if text == "end" and kind == 0:
                return columns
        raise CaseFailure("no 'end' terminator within 64 entries")

    def on_compile(self, e):
        if e.arg(1) != NAME_ADDR:
            raise CaseFailure(f"the name argument is {e.arg(1):#x}, not the string at {NAME_ADDR:#x}")
        self.events.append(("compile", self.cstr(e.arg(1)), e.arg(0),
                            self.parse_columns(e.arg(2)), e.arg(4), e.arg(3)))
        return SENTINEL

    def run(self, case):
        self.machine.w32(ROWSOUT_ADDR, case.planted)
        eax = self.machine.call(FUNC, ecx=case.pool, limit=100_000)
        fields = {RESULT_ADDR: self.machine.r32(RESULT_ADDR), ROWSOUT_ADDR: self.machine.r32(ROWSOUT_ADDR)}
        return eax, self.events, fields


class Case:
    def __init__(self, pool, planted):
        self.pool = pool
        self.planted = planted


def make_case(rng):
    return Case(rng.randrange(1, 0xFFFF), rng.randrange(1 << 32))


def check_case(rig, case, mutation=None):
    rig.events.clear()
    eax, events, fields = rig.run(case)
    want_event, want_fields = Model(mutation).expected(case.pool, case.planted)
    if (eax, tuple(tuple(e) for e in events)) != (SENTINEL, (want_event,)):
        raise CaseFailure(f"got {events}, expected one compile call: {want_event}")
    if fields != want_fields:
        got = {k: f"{v:#x}" for k, v in fields.items()}
        exp = {k: f"{v:#x}" for k, v in want_fields.items()}
        raise CaseFailure(f"the two slots after the call: got {got}, expected {exp}")


MUTANTS = (
    ("hands CompileTxt a record size that stops short of the last field", "recsize_wrong"),
    ("points the row-count argument at the next slot", "rowsout_wrong"),
    ("passes a name that is not shrines", "name_string_wrong"),
    ("stops the list before the terminator", "list_truncated"),
    ("claims an entry past the terminator", "entry_after_terminator"),
    ("gives view name a size one larger than the column's", "view_name_size_off"),
    ("shifts niftyphrase's record offset by one", "niftyphrase_offset_shifted"),
    ("reads rarity at reset time in minutes' offset", "rarity_offset_wrong"),
    ("reads effectclass as a word, not a byte", "effectclass_type_word"),
    ("forgets to forward the pool argument", "pool_not_forwarded"),
    ("stores the table pointer at the row-count address", "result_store_off"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    made = 0
    while made < args.count:
        check_case(rig, make_case(rng))
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} shrines_txt_load")

    if args.mutation_check:
        for description, mutation in MUTANTS:
            try:
                check_case(rig, make_case(rng), mutation)
            except CaseFailure as err:
                print(f"mutant {description}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {mutation} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()