# SPDX-License-Identifier: GPL-3.0-or-later
"""Format one record-table row's text line, verified on local game.exe 1.14d.

Run: uv run python item_prop_line_format.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004e5e90

`FUN_004e5e90` (0x4e5e90..0x4e6076, RET 0x8) walks a fixed six-record table at
0x72d6c0 whose count global sits at 0x72d720, and its only call site is
FUN_004e60a0 at 0x4e60e8 — the item property-line joiner item-names.md
describes ("joins the lines with separators"). EAX takes the table base (the
caller passes 0x72d6c0), [ebp+8] a unit pointer and [ebp+0xc] a destination
buffer. For every record whose +0 code equals the key FUN_00629da0 answers
for that unit, the body reads stat 0x47 through FUN_00625480, formats the
resolved text of the record's +8 word with FUN_00413a40/FUN_00526320 into two
frame buffers and appends the pieces — plus the whole frame — into the
destination. The kind field at +4 must be 1 and the flag at +0xc must be 2;
either miss reaches the assert-then-fatal exit arm (FUN_00408a60 report, then
FUN_00681e09 with -1), which no case here enters (oracle-scope.md).

Calling shape used here: EAX the table base, two stack words p then D; the
table itself is planted at its real address so the hoisted +0xc flag read and
the count read hit the same bytes the caller's data does. Every dependency
except the pure loop arithmetic runs through recording stand-ins (the pattern
label_row_build.py uses): the stand-ins copy nothing, so the destination
buffer must survive untouched and the recorded pointers are labelled against
T372's frame base, which a fixed sp keeps identical on both sides.

Checks game.exe only — no d2d counterpart can be claimed yet. The function is
unnamed in names.tsv, so this doc names it `item_prop_line_format` for what
it does. Mutants are planted in the model (item-prop-line-format.md).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E5E90

TEXT_FOR_ID = 0x524A30            # a text by id (tbl-strings.md); no MPQ reads here
CODE_OF_UNIT = 0x629DA0           # type-checks the unit and answers its row code
STAT_VALUE = 0x625480             # unit_stat_value(unit, stat, layer), RET 0xc
VSNIP = 0x413A40                  # the vsnprintf_cut wrapper around FUN_00413a00
UTF8_TO_UNITS = 0x526320          # utf8_to_units in names.tsv: ECX dst, EDX src, n
WIDE_COPY = 0x5267E0              # wide_copy: ECX dst, EDX src, up to and incl. NUL
WIDE_APPEND = 0x526700            # the append sibling: finds dst's end, appends text

TABLE_BASE = 0x72D6C0             # EAX at the call site (0x4e60e3)
COUNT_ADDR = 0x72D720             # the record count global the body reads
PLANT_N = 6                       # real table size; the count word sits right after
KIND_OK, FLAG_OK = 1, 2           # rec +4 / +0xc values the guards demand
SHIFT_SET = {6, 7, 8, 9, 10, 11}  # the codes that take the stat through SAR 8
TEXT_BASE = 0x5A00_0000           # fake text pointers, one per distinct id
D_SIZE = 0x100                    # the caller-supplied destination buffer

# Frame slots relative to EBP from the disassembly: two zeroed 0x100-byte frames
# (STOSD at 0x4e5ea5/0x4e5eb2), the vsnprintf output at -0x3c and the ten-word
# utf8 destination stamped with SI at -0x1c. ESI is zeroed at entry and never
# written again, so the "CMP EDI,ESI" tests are all against zero and the two
# MOV word,...,SI stores write zeros into the frame heads.
SLOT_LO = -0x23C                  # first STOSD target; the line accumulator
SLOT_HI = -0x13C                  # second STOSD target; holds the fa2 text arm
SLOT_VOUT = -0x3C                 # where FUN_00413a40 writes
SLOT_FMT = -0x1C                  # ten SI words stamped before the vsnprintf call

# The three up-front lookups and their frame slots: f9e -> -0x28, f9b -> -0x20,
# fa2 -> -0x2c (stores at 0x4e5ec9/0x4e5ed6/0x4e5ede). The per-record lookup of
# rec+8 lands in -0x4 when the shifted stat is positive.
ID_F9E, ID_F9B, ID_FA2 = 0xF9E, 0xF9B, 0xFA2


def s32(x):
    return x & 0xFFFFFFFF


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.n = 1                # records the count global announces
        self.key = 0              # what CODE_OF_UNIT answers for the unit
        self.codes = [0, 1, 2, 3, 7, 9][:PLANT_N]   # rec +0 words (real-table codes)
        self.strids = []          # distinct u16 ids per planted record (+8/+0xa)
        self.stats = []           # raw stat answers, one per matched record in order

    def shift(self, key):
        return key in SHIFT_SET


SHAPES = ["zero", "nomatch", "one", "many", "shift_gate", "partial", "count_edge"]


def make_case(rng, shape=None):
    """One case per shape; every shape leaves its guard on the normal side.

    Codes come from the real table's set {0,1,2,3,7,9}; `shift_gate` forces a
    key inside SHIFT_SET with one raw stat that lands on 0 after SAR 8 and one
    that does not, so both the skip and the format arms run in one case.
    """
    if shape is None:
        shape = rng.choice(SHAPES)
    case = Case()
    pool = list(range(0xD00, 0x1100))
    case.strids = [rng.choice(pool) for _ in range(PLANT_N)]

    def other(key):                          # a code guaranteed to differ from key
        return (key + rng.randrange(1, 5)) % 12 if key != 0xFFFF else rng.randrange(0, 12)

    if shape == "zero":
        case.n = 0
    elif shape == "nomatch":
        case.n = rng.randrange(1, PLANT_N + 1)
        case.key = 0xFFFF                     # no planted code can match it
    elif shape == "one":
        case.n = rng.randrange(1, PLANT_N + 1)
        hit = rng.randrange(case.n)
        case.key = rng.choice([0, 1, 2, 3, 7, 9])
        for i in range(case.n):               # exactly one record matches
            case.codes[i] = case.key if i == hit else other(case.key)
    elif shape == "many":
        case.n = rng.randrange(3, PLANT_N + 1)
        case.key = rng.choice([0, 1, 2, 3, 7, 9])   # codes stay the real table's set
    elif shape == "shift_gate":
        case.n = rng.randrange(2, PLANT_N + 1)
        case.key = rng.choice([7, 9])          # inside SHIFT_SET, as two real codes are
        case.codes[case.n - 1] = case.key      # the last record always matches...
        case.codes[0] = case.key               # ...and so does the first (n >= 2)
    elif shape == "count_edge":               # forcing for an off-by-one count mutant
        case.n = rng.randrange(2, 5)
        case.key = rng.choice([0, 1, 2, 3, 7, 9])
        for i in range(case.n + 1):            # record n matches; the first n do not
            case.codes[i] = case.key if i == case.n else other(case.key)
    else:                                     # partial: key matches one of several records
        case.n = rng.randrange(3, PLANT_N + 1)
        hit = rng.randrange(case.n)
        case.key = rng.choice([0, 1, 2, 3, 7, 9])
        for i in range(case.n):
            case.codes[i] = case.key if i == hit else other(case.key)

    matched = [i for i in range(min(case.n, PLANT_N)) if case.codes[i] == case.key]
    raws = []
    for j in range(len(matched)):
        if shape == "shift_gate" and j % 2 == 0:
            raws.append(0xFF)                 # >> 8 gives 0: the record contributes nothing
        else:
            # never below 0x100, so an in-SHIFT_SET key still leaves EDI > 0 and the
            # tail-entry mutants always see their swapped branches
            raws.append(rng.randrange(0x100, 0x4000))
    case.stats = raws + [rng.randrange(0x100, 0x4000) for _ in range(PLANT_N)]
    return case                               # padding keeps off-by-one mutants from IndexError


def text_pointers(case):
    """One distinct fake pointer per resolved id; unknown ids share a sentinel."""
    texts = {}
    n = 0
    for msg_id in (ID_F9E, ID_F9B, ID_FA2) + tuple(dict.fromkeys(case.strids)):
        texts[msg_id] = TEXT_BASE + n * 0x40
        n += 1
    return texts


def resolve(texts, msg_id):
    return texts.get(msg_id, 0x5FFF_FFFF)


class Model:
    """FUN_004e5e90's own logic; each branch below cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        texts = text_pointers(case)

        def sref(msg_id):
            return f"{resolve(texts, msg_id):#x}"     # the fake text pointer as the rig labels it

        tr = []
        for msg_id in (ID_F9E, ID_F9B, ID_FA2):       # 0x4e5eba..0x4e5ed9
            tr.append(("id", f"{msg_id:#x}"))
        tr.append(("key", "unit"))                    # 0x4e5ee1..0x4e5ee5
        key = case.key
        n = case.n
        if m == "count_off_by_one":                   # the count global read one record off
            n += 1
        stat_i = 0
        for i in range(min(n, PLANT_N)):              # loop head 0x4e5f10, tail 0x4e6058
            code, strid = case.codes[i], case.strids[i]
            if m != "match_gate_dropped" and code != key:      # CMP [EBX],ECX / JNZ at 0x4e5f13
                continue                               # the record is skipped whole
            raw = case.stats[stat_i]
            stat_i += 1
            tr.append(("stat", "unit", 0x47, 0))       # pushes ESI/0x47/p at 0x4e5f1e..0x4e5f21
            edi = (raw >> 8) if (case.shift(key) and m != "shift_skipped") else raw
            if edi == 0:                               # CMP EDI,ESI / JZ at 0x4e5f7b->0x4e6058
                continue                               # the record contributes nothing further
            if edi < 0:
                raise CaseFailure(                     # a negative stat would reach the tail
                    "negative shifted stat: the -0x4 slot holds 0 and wide_copy would read it")
            text4 = None
            if edi > 0:                                # CMP EDI,ESI / JLE at 0x4e5f65
                tr.append(("id", f"{strid:#x}"))       # rec +8 word looked up at 0x4e5f73
                text4 = resolve(texts, strid)          # stored to -0x4 at 0x4e5f78
            tr.append(("vsnp", "vout", 0xA, f"{0x6D6454:#x}", edi))   # 0x4e5f83..0x4e5fb7
            tr.append(("u2u", "fmt", "vout", 9))       # 0x4e5fc1..0x4e5fc7
            if edi > 0:                                # JLE at 0x4e5fe0 taken only when stat<=0
                tr.append(("wcopy", "hi", sref(ID_FA2)))    # 0x4e5fe2..0x4e5fe5
                tr.append(("app", "hi", "fmt"))             # 0x4e5fea..0x4e5ff3
            tail = [("wcopy", "lo", f"{text4:#x}"),    # 0x4e600f..0x4e6018: -0x4 holds text4
                    ("app", "lo", sref(ID_F9B)),       # 0x4e601d: -0x20 holds the f9b text
                    ("app", "lo", "hi"),               # 0x4e6037: the whole hi frame
                    ("app", "lo", sref(ID_F9E))]       # 0x4e6045: -0x28 holds the f9e text
            if m == "tail_pair_swapped":               # the f9b append and the hi copy trade
                tail[1], tail[2] = tail[2], tail[1]
            if m == "ids_swapped":                     # -0x28/-0x20 hold the two texts traded
                tail[1] = ("app", "lo", sref(ID_F9E))
                tail[3] = ("app", "lo", sref(ID_F9B))
            for entry in tail:                         # 0x4e600f..0x4e6045
                tr.append(entry)
            if m == "final_append_swapped":            # dst and src trade on the last append
                tr.append(("app", "lo", "dst"))        # 0x4e604a..0x4e6053 would be reversed
            else:
                tr.append(("app", "dst", "lo"))        # [ebp+0xc] is the destination
        return tr


class Rig:
    """Runs one case on game.exe with the string, stat and text copiers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.dst = self.machine.alloc(D_SIZE)
        self.unit = self.machine.alloc(0x40)
        for hook, handler in ((TEXT_FOR_ID, self.on_text), (CODE_OF_UNIT, self.on_code),
                              (STAT_VALUE, self.on_stat), (VSNIP, self.on_vsnip),
                              (UTF8_TO_UNITS, self.on_u2u), (WIDE_COPY, self.on_wide_copy),
                              (WIDE_APPEND, self.on_append), (0x408090, self.on_assert_line),
                              (0x408A60, self.on_report), (0x681E09, self.on_fatal)):
            nstack = {STAT_VALUE: 3, CODE_OF_UNIT: 1, UTF8_TO_UNITS: 1}.get(hook, 0)
            self.machine.hook(hook, handler, nstack)
        self.case = None
        self.ebp = None
        self.trace = []
        self.stat_i = 0

    # --- stand-ins: each records what FUN_004e5e90 hands over and answers per case
    def on_text(self, e):
        msg_id = self.mu.reg_read(UC_X86_REG_ECX)
        self.ebp = self.capture(e)
        self.trace.append(("id", f"{msg_id:#x}"))
        return resolve(text_pointers(self.case), msg_id)

    def on_code(self, e):
        unit = self.machine.arg(0)
        self.ebp = self.capture(e)
        if unit != self.unit:
            raise CaseFailure(f"CODE_OF_UNIT got {unit:#x}, not the unit pointer")
        self.trace.append(("key", "unit"))
        return s32(self.case.key)

    def on_stat(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        unit = self.machine.r32(sp + 4)
        stat = self.machine.r32(sp + 8)
        layer = self.machine.r32(sp + 12)
        if (unit, stat, layer) != (self.unit, 0x47, 0):
            raise CaseFailure(f"STAT_VALUE args {(unit, hex(stat), hex(layer))} are not (unit,0x47,0)")
        self.ebp = self.capture(e)
        raw = self.case.stats[self.stat_i] if self.stat_i < len(self.case.stats) else 0
        self.stat_i += 1
        self.trace.append(("stat", "unit", 0x47, 0))
        return s32(raw)

    def on_vsnip(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        dst = self.machine.r32(sp + 4)               # the output at -0x3c
        size = self.machine.r32(sp + 8)
        magic = self.machine.r32(sp + 12)
        value = s32(self.machine.r32(sp + 16))       # the shifted stat, pushed first
        self.ebp = self.capture(e)
        self.trace.append(("vsnp", self.label(dst), size, f"{magic:#x}", value))

    def on_u2u(self, e):
        sp = self.mu.reg_read(UC_X86_REG_ESP)
        self.ebp = self.capture(e)
        self.trace.append(("u2u", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX)), self.machine.r32(sp + 4)))

    def on_wide_copy(self, e):
        self.ebp = self.capture(e)
        self.trace.append(("wcopy", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))

    def on_append(self, e):
        self.ebp = self.capture(e)
        self.trace.append(("app", self.label(self.mu.reg_read(UC_X86_REG_ECX)),
                           self.label(self.mu.reg_read(UC_X86_REG_EDX))))

    def on_assert_line(self, e):                      # FUN_00408090: record the line number
        self.errors.append(self.machine.arg(0))
        return 0

    def on_report(self, e):                           # FUN_00408a60: swallow the report call
        return 0

    def on_fatal(self, e):                            # FUN_00681e09: never returns here
        raise Fatal(self.errors[-1] if self.errors else -1)

    def capture(self, e):
        return self.mu.reg_read(UC_X86_REG_EBP)

    # --- plumbing
    def label(self, addr):
        """Frame slots become names; the planted buffers stay recognisable."""
        if self.ebp is not None:
            for name, off in (("lo", SLOT_LO), ("hi", SLOT_HI), ("vout", SLOT_VOUT),
                              ("fmt", SLOT_FMT)):
                if addr == s32(self.ebp + off):
                    return name
        if addr == self.unit:
            return "unit"
        if addr == self.dst:
            return "dst"
        return f"{addr:#x}"

    def plant(self):
        """Writes the fake table at its real address so both hoisted reads hit it."""
        mu = self.mu
        for i in range(PLANT_N):
            rec = TABLE_BASE + i * 16
            code, kind = s32(self.case.codes[i]), KIND_OK
            strid = struct.pack("<H", self.case.strids[i])
            mu.mem_write(rec, struct.pack("<II", code, kind) + strid * 2 +
                        struct.pack("<I", FLAG_OK))
        mu.mem_write(COUNT_ADDR, struct.pack("<I", self.case.n & 0xFFFFFFFF))

    def run(self, case):
        self.case = case
        self.trace = []
        self.ebp = None
        self.errors = []
        self.stat_i = 0
        self.plant()
        self.mu.mem_write(self.dst, bytes([0xCD]) * D_SIZE)   # the stand-ins copy nothing
        eax = self.machine.call(FUNC, self.unit, self.dst, regs={"EAX": TABLE_BASE},
                                limit=4_000_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"count {case.n}: did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        if self.mu.mem_read(self.dst, D_SIZE) != bytes([0xCD]) * D_SIZE:
            raise CaseFailure("the stand-ins copy nothing; the destination buffer changed")
        return list(self.trace), eax


class Fatal(Exception):
    def __init__(self, value):
        super().__init__(value)
        self.value = value


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got, eax = rig.run(case)
    want = Model(mutation).expected(case)
    if got != want:
        raise CaseFailure(f"count {case.n} key {case.key:#x}: trace mismatch\n  got  {got}\n  want {want}")
    expected_ret = case.n if case.n > 0 else 0
    if eax != expected_ret:
        raise CaseFailure(f"count {case.n}: returned {eax:#x}, expected {expected_ret:#x}")


SHAPE_FOR_MUTATION = {
    "ids_swapped": "one",
    "count_off_by_one": "count_edge",
    "match_gate_dropped": "partial",
    "shift_skipped": "shift_gate",
    "tail_pair_swapped": "one",
    "final_append_swapped": "one",
}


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
    shapes = ["zero", "nomatch", "one", "many", "shift_gate", "partial"]

    made = 0
    while made < args.count:                          # every arm appears at least once
        if made < len(shapes):
            case = make_case(rng, shape=shapes[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} item_prop_line_format")

    if args.mutation_check:
        mutants = [
            ("resolves f9e and f9b into swapped frame slots", "ids_swapped"),
            ("walks one record past the count global", "count_off_by_one"),
            ("formats every record instead of only matching codes", "match_gate_dropped"),
            ("leaves the stat unshifted for codes 6..11", "shift_skipped"),
            ("appends the f9b text and the hi frame in swapped order", "tail_pair_swapped"),
            ("swaps the final append's destination and source", "final_append_swapped"),
        ]
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR_MUTATION[mutation])   # structural forcing
            check_case(rig, case)                # the witness must agree before the mutant runs
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()