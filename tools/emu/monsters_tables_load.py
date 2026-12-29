# SPDX-License-Identifier: GPL-3.0-or-later
"""The monster table load order: four unique name tables, then thirteen loaders in sequence.

Run: cd tools/emu && .venv/bin/python monsters_tables_load.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 0065a400

`FUN_0065a400` (monsters_tables_load, 0x65a400..0x65a586) takes no stack
argument; its only caller FUN_00619300 passes the pool in ECX (`0x65a416 mov
esi, ecx`) and forwards it to everything below.

It compiles four tables first, each through CompileTxt (FUN_006122f0, stdcall
five words: the pool, a name, &list, a count slot, 2) with one column entry of
0x14 bytes — `Name` at 0x6ea354, type 0x16, size 0, record offset 0, link
0x6117b0 (DATATBLS_LookupStringId, datatbls.md) — and the `end` terminator:
uniquetitle (0x6ed5ec) into DAT_0096d488 with its count at DAT_0096d498,
uniqueprefix (0x6ed5dc) into DAT_0096d48C / DAT_0096d49C, uniquesuffix
(0x6ed5cc) into DAT_0096d490 / DAT_0096d4A0 and uniqueappellation (0x6ed5b8)
into DAT_0096d494 / DAT_0096d4A4. The same entry is FUN_00653db0's, which does
one of them for an index (datatbls.md "Schemas").

Then thirteen thiscalls on the pool, in this order: `monlvl_load` (FUN_00659500),
`treasure_classes_load` (FUN_0065a390, the only one with a stack word — the pool
itself, and `ret 4`), MonStats2 (FUN_006571a0), monprop (FUN_00658720),
`monsounds_load` (FUN_00656930), `monseq_load` (FUN_00659c60), MonStats
(FUN_00651210), `monumod_load` (FUN_00655030), `superuniques_load`
(FUN_006552e0), `monpreset_load` (FUN_00659a10), `hireling_load` (FUN_00655720),
`npc_load` (FUN_00656620) and `monequip_load` (FUN_00659e60).

The oracle runs the function with CompileTxt and all thirteen loaders hooked, so
nothing is read from an MPQ. Each compile answers a sentinel of its own; the
hook also requires the previous compile's slot to hold that sentinel already,
which is what puts the four stores in order. The four count slots are planted
and must come back unchanged (CompileTxt writes them in real life). Checks: the
event sequence matches the model and the five result and four count slots match.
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
FUNC = 0x65A400
COMPILE_TXT = 0x6122F0          # stdcall: pool, name, columns, &rows, record size (ret 0x14)

# (table name, its name string, the slot its table pointer lands in, its count slot)
UNIQUE_TABLES = (
    ("uniquetitle", 0x6ED5EC, 0x96D488, 0x96D498),
    ("uniqueprefix", 0x6ED5DC, 0x96D48C, 0x96D49C),
    ("uniquesuffix", 0x6ED5CC, 0x96D490, 0x96D4A0),
    ("uniqueappellation", 0x6ED5B8, 0x96D494, 0x96D4A4),
)
COLUMN_NAME = 0x6EA354          # "Name"
COLUMN_TYPE = 0x16              # a string id through the link, stored as a word (table-loaders.md)
LINK_FUNCTION = 0x6117B0        # DATATBLS_LookupStringId
REC_SIZE = 2

# The loaders in order; only treasure_classes_load takes a stack word (the pool), ret 4.
LOADER_ADDRESSES = (0x659500, 0x65A390, 0x6571A0, 0x658720, 0x656930, 0x659C60, 0x651210,
                    0x655030, 0x6552E0, 0x659A10, 0x655720, 0x656620, 0x659E60)
ARG_LOADER = 0x65A390           # treasure_classes_load: one stack word, the pool handed back
PREFILL = 0xA5A5A5A5            # what the four result slots hold before the run


class CaseFailure(Exception):
    pass


def sentinel(index):
    """The answer a hooked CompileTxt gives for its index-th call."""
    return 0xC0DE0000 + index


class Model:
    """What the function should do to CompileTxt and the thirteen loaders, with mutation hooks."""

    def __init__(self, mutation=None):
        self.m = mutation

    def tables(self):
        tables = list(UNIQUE_TABLES)
        if self.m == "table_order_swapped":
            tables[0], tables[1] = tables[1], tables[0]
        return tables

    def expected(self, pool, planted):
        """The rows the run should record — one per call, in order — then the nine slots."""
        rows = []
        results = {}
        for index, (name, _address, slot, count_slot) in enumerate(self.tables()):
            link = 0 if self.m == "link_function_dropped" else LINK_FUNCTION
            kind = 0x15 if self.m == "column_type_name_lookup" else COLUMN_TYPE
            offset = 4 if self.m == "column_offset_shifted" else 0
            rec_size = 4 if self.m == "record_size_word" else REC_SIZE
            rows.append(("compile", name, pool,
                         (("Name", kind, 0, offset, link), ("end", 0, 0, 0, 0)), rec_size, count_slot))
            results[slot] = sentinel(index)
        loaders = list(LOADER_ADDRESSES)
        arguments = {ARG_LOADER: pool}
        if self.m == "call_dropped":
            loaders.remove(ARG_LOADER)
            arguments.pop(ARG_LOADER)
        elif self.m == "calls_reordered":
            loaders[3], loaders[4] = loaders[4], loaders[3]
        elif self.m == "treasure_argument_dropped":
            arguments.pop(ARG_LOADER)
        asked_with = 0 if self.m == "pool_not_forwarded" else pool
        for address in loaders:
            rows.append(("load", address, asked_with, arguments.get(address)))
        fields = {table[2]: results[table[2]] for table in UNIQUE_TABLES}
        fields.update({table[3]: planted[table[3]] for table in UNIQUE_TABLES})
        if self.m == "suffix_result_not_stored":
            fields[UNIQUE_TABLES[2][2]] = PREFILL      # the slot keeps what the run planted there
        if self.m == "count_slot_off":
            counts = [table[3] for table in UNIQUE_TABLES]
            fields.update({slot: fields[counts[(index + 1) % 4]] for index, slot in enumerate(counts)})
        return rows, fields


class Rig:
    """Runs the real function with CompileTxt and the thirteen loaders hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.rows = []
        self.compile_count = 0
        for address, name in ((COLUMN_NAME, "Name"), (0x6D9060, "end")):
            held = self.cstr(address)
            if held != name:
                raise CaseFailure(f"{address:#x} holds {held!r}, not the {name!r} this oracle reads")
        head = bytes(self.mu.mem_read(FUNC, 6))
        if head != bytes.fromhex("558bec83ec28"):      # push ebp; mov ebp,esp; sub esp,0x28
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with push ebp; mov ebp,esp; sub esp,0x28")
        self.machine.hook(COMPILE_TXT, self.on_compile, 5)   # callee pops five dwords
        for address in LOADER_ADDRESSES:
            nstack = 1 if address == ARG_LOADER else 0
            self.machine.hook(address, self.load_hook(address, nstack), nstack)

    def cstr(self, address):
        data = bytes(self.mu.mem_read(address, 64))
        text = data.split(b"\0")[0]
        return text.decode("latin-1") if all(32 <= b < 127 for b in text) else None

    def parse_columns(self, ptr):
        """Read the list back through its columns pointer; the last entry is the terminator."""
        columns = []
        for _ in range(64):
            name_va, kind, size, off, link = struct.unpack("<5I", self.mu.mem_read(ptr, 20))
            text = self.cstr(name_va) if 0x400000 <= name_va < 0x80000000 else None
            columns.append((text, kind, size, off, link))
            ptr += 20
            if text == "end" and kind == 0 and size == 0 and off == 0 and link == 0:
                return columns
        raise CaseFailure("no 'end' terminator within 64 entries")

    def on_compile(self, e):
        index = self.compile_count
        self.compile_count += 1
        if index:                      # the previous result must already be in its slot
            _, _, previous_slot, _ = UNIQUE_TABLES[index - 1]
            held = self.machine.r32(previous_slot)
            if held != sentinel(index - 1):
                raise CaseFailure(f"{previous_slot:#x} holds {held:#x} when the {index + 1}-th table "
                                  f"compiles, not the {sentinel(index - 1):#x} the last one answered")
        self.rows.append(("compile", self.cstr(e.arg(1)), e.arg(0), self.parse_columns(e.arg(2)),
                          e.arg(4), e.arg(3)))
        return sentinel(index)

    def load_hook(self, address, nstack):
        """A hooked loader: which one, the pool it is given and its stack word when it has one."""
        def handler(machine):
            ecx = machine.mu.reg_read(emu.UC_X86_REG_ECX)
            self.rows.append(("load", address, ecx, machine.arg(0) if nstack else None))
            return 0
        return handler

    def run(self, case):
        for slot, value in case.planted.items():
            self.machine.w32(slot, value)
        for table in UNIQUE_TABLES:
            self.machine.w32(table[2], PREFILL)
        self.rows.clear()
        self.compile_count = 0
        self.machine.call(FUNC, ecx=case.pool, limit=200_000)


class Case:
    def __init__(self, pool, planted):
        self.pool = pool
        self.planted = planted


def make_case(rng):
    planted = {slot: rng.randrange(1 << 32) for _, _, _, slot in UNIQUE_TABLES}
    return Case(rng.randrange(1, 0xFFFF), planted)


def shape(rows):
    """One comparable form: a compile row's column entries as tuples, a load row's word as one."""
    out = []
    for row in rows:
        if row[0] == "compile":
            out.append((row[0], row[1], row[2], tuple(tuple(entry) for entry in row[3]), row[4], row[5]))
        else:
            out.append((row[0], row[1], row[2], row[3]))
    return out


def check_case(rig, case, mutation=None):
    rig.run(case)
    want_rows, want_fields = Model(mutation).expected(case.pool, case.planted)
    if shape(rig.rows) != shape(want_rows):
        raise CaseFailure(f"the call sequence: got {shape(rig.rows)}, expected {shape(want_rows)}")
    for slot, value in want_fields.items():
        held = rig.machine.r32(slot)
        if held != value:
            raise CaseFailure(f"{slot:#x} holds {held:#x}, expected {value:#x}")


MUTANTS = (
    ("compiles uniqueprefix before uniquetitle", "table_order_swapped"),
    ("leaves the suffix table pointer out of its slot", "suffix_result_not_stored"),
    ("hands CompileTxt a record size of a word's width", "record_size_word"),
    ("reads the Name column as a name lookup instead of a string id", "column_type_name_lookup"),
    ("drops the link function from the column entry", "link_function_dropped"),
    ("shifts the column's record offset", "column_offset_shifted"),
    ("gives each table the count slot before its own", "count_slot_off"),
    ("skips treasure_classes_load", "call_dropped"),
    ("swaps monprop and monsounds_load", "calls_reordered"),
    ("calls treasure_classes_load without the pool", "treasure_argument_dropped"),
    ("asks the loaders with a pool of 0", "pool_not_forwarded"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=24)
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
    print(f"ok: {made} cases for FUN_{FUNC:08x} monsters_tables_load")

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