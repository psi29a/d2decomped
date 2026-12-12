# SPDX-License-Identifier: GPL-3.0-or-later
"""objgroup.txt's registration: build the column list, call CompileTxt, keep the table pointer.

Run: uv run python objgroup_txt_load.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 00640f20

`FUN_00640f20` (d2d_objgroup_txt_load, 0x640f20..0x6412ee) takes no stack
argument; its only caller FUN_00619300 passes ECX = EDI, a pool pointer it
forwards unchanged. The body writes a 0x21c-byte frame holding 27 column-list
entries of 0x14 bytes (`{name, type, size, record offset, link}`) and calls
CompileTxt (FUN_006122f0, stdcall, five arguments: pool, the table name at
0x6eb07c, &list, &DAT_0096d47c, 0x34), storing the returned table pointer at
DAT_0096d478 — the slot objgroup_row (FUN_006412f0) walks.

The oracle runs the function with CompileTxt hooked. The hook reads the five
arguments off the stack, parses the list back through the columns pointer (the
read bin_columns.py does when it boots the whole table load), and answers a
sentinel. Checks: the recorded event matches the transcribed model, DAT_0096d478
ends up holding the sentinel, DAT_0096d47c keeps the planted value (CompileTxt
writes the row count there in real life; this wrapper leaves it alone).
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
FUNC = 0x640F20
COMPILE_TXT = 0x6122F0          # stdcall: pool, name, columns, &rows, record size
RESULT_ADDR = 0x96D478          # where the table pointer is stored
ROWSOUT_ADDR = 0x96D47C         # &rows handed to CompileTxt (it writes the count itself)
NAME_ADDR = 0x6EB07C            # "objgroup"
REC_SIZE = 0x34
SENTINEL = 0xCAFE1234           # what the hooked CompileTxt returns

# The 27 entries, transcribed from the disassembly (tools/emu/txt_fields.py agrees).
_ROWS = [
    ("ID0", 2, 0x00), ("DENSITY0", 4, 0x20), ("PROB0", 4, 0x28),
    ("ID1", 2, 0x04), ("DENSITY1", 4, 0x21), ("PROB1", 4, 0x29),
    ("ID2", 2, 0x08), ("DENSITY2", 4, 0x22), ("PROB2", 4, 0x2a),
    ("ID3", 2, 0x0c), ("DENSITY3", 4, 0x23), ("PROB3", 4, 0x2b),
    ("ID4", 2, 0x10), ("DENSITY4", 4, 0x24), ("PROB4", 4, 0x2c),
    ("ID5", 2, 0x14), ("DENSITY5", 4, 0x25), ("PROB5", 4, 0x2d),
    ("ID6", 2, 0x18), ("DENSITY6", 4, 0x26), ("PROB6", 4, 0x2e),
    ("ID7", 2, 0x1c), ("DENSITY7", 4, 0x27), ("PROB7", 4, 0x2f),
    ("SHRINES", 4, 0x30), ("WELLS", 4, 0x31),
]
COLUMNS = [(name, kind, 0, off) for name, kind, off in _ROWS]
END = ("end", 0, 0, 0x00)


class CaseFailure(Exception):
    pass


class Model:
    """What the function should hand CompileTxt and leave in memory, with mutation hooks."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, pool, planted):
        columns = list(COLUMNS) + [END]
        name, rec_size, rowsout = "objgroup", REC_SIZE, ROWSOUT_ADDR
        if self.m == "recsize_wrong":
            rec_size = 0x38
        elif self.m == "rowsout_wrong":
            rowsout = 0x96D480
        elif self.m == "name_string_wrong":
            name = "objgrp"
        elif self.m == "list_truncated":
            columns.pop()
        elif self.m == "density_prob_offsets_swapped":
            out = []
            for col in columns:
                n, k, s, o = col
                if n.startswith("DENSITY"):
                    o = 0x28 + int(n[7])
                elif n.startswith("PROB"):
                    o = 0x20 + int(n[4])
                out.append((n, k, s, o))
            columns = out
        elif self.m == "density_type_word":
            columns = [(n, 3 if n.startswith("DENSITY") else k, s, o) for (n, k, s, o) in columns]
        elif self.m == "first_offset_shifted":
            columns = [("ID0", 2, 0, 0x01)] + columns[1:]
        elif self.m == "sentinel_not_last":
            columns.append(("ID8", 2, 0, 0x34))     # an entry claimed after the sentinel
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
        self.machine.hook(COMPILE_TXT, self.on_compile, 5)   # callee pops five dwords

    def cstr(self, address):
        data = bytes(self.mu.mem_read(address, 64))
        text = data.split(b"\0")[0]
        return text.decode("latin-1") if all(32 <= b < 127 for b in text) else None

    def parse_columns(self, ptr):
        """Read the list back through its columns pointer; stop at the sentinel."""
        columns = []
        for _ in range(64):
            name_va, kind, size, off, link = struct.unpack("<5I", self.mu.mem_read(ptr, 20))
            if link != 0:
                raise CaseFailure(f"record {len(columns)} at {ptr:#x}: link {link:#x}, not zero")
            text = self.cstr(name_va) if 0x400000 <= name_va < 0x80000000 else None
            if text == "end" and kind == 0:
                columns.append((text, kind, size, off))   # nonzero fields must show up
                return columns
            columns.append((text, kind, size, off))
            ptr += 20
        raise CaseFailure("no 'end' terminator within 64 records")

    def on_compile(self, e):
        if e.arg(1) != NAME_ADDR:
            raise CaseFailure(f"name argument is {e.arg(1):#x}, not the string at {NAME_ADDR:#x}")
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
        raise CaseFailure(f"fields after the call: got {got}, expected {exp}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261212)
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
    print(f"ok: {made} cases for FUN_{FUNC:08x} objgroup_txt_load")

    if args.mutation_check:
        mutants = [
            ("hands CompileTxt a wrong record size", "recsize_wrong"),
            ("points the row-count argument elsewhere", "rowsout_wrong"),
            ("passes a name that is not objgroup", "name_string_wrong"),
            ("stops the list before the terminator", "list_truncated"),
            ("swaps the DENSITY and PROB record offsets", "density_prob_offsets_swapped"),
            ("reads density columns as words, not bytes", "density_type_word"),
            ("shifts ID0's record offset by one", "first_offset_shifted"),
            ("claims an entry after the sentinel", "sentinel_not_last"),
            ("forgets to forward the pool argument", "pool_not_forwarded"),
            ("stores the table pointer at the row-count address", "result_store_off"),
        ]
        for name, mutation in mutants:
            try:
                check_case(rig, make_case(rng), mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
