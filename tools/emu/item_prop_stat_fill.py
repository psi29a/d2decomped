# SPDX-License-Identifier: GPL-3.0-or-later
"""Pack an item's property stats into a 0xa8-byte summary block, verified on local game.exe 1.14d.

Run: uv run python item_prop_stat_fill.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004e49c0

`FUN_004e49c0` (0x4e49c0..0x4e4bd7, RET 0x4) zeroes a 0xa8-byte output block with the
zero-fill thunk at 0x681ef0 (the caller pops the three words itself), then walks the entry
table at 0x72cdd0 — stride 16 bytes, only each record's +0 dword read — while its count is
positive ([0x72cdcc]). For every entry code that the dispatch handles, the body pulls one
stat through FUN_00625d00 (a thunk to the stat getter FUN_00625350; three stack words, RET
0xc) and stores it into a fixed slot of the block. Codes 0x15/0x16 re-query ids 0x17/0x18
when the first answer is 0, and code 0x3b afterwards reads unit_stat_value(item, 0x146, 0)
through FUN_00625480 into one extra slot. A tail then sets a summary word to 1 for each of
seven field pairs that are both > 0, and the function returns 1 on every path (MOV EAX,1 at
0x4e4b5f/0x4e4b69 runs before the first pair write on all exits).

Calling shape: one stack word — the item pointer for unit_stat_value (the sole call site is
FUN_004e60a0 at 0x4e6213, `PUSH EBX` with the item in EBX) — plus EDI, which the caller's own
register flow fills from a lookup made earlier in that function. The oracle passes two
distinct pointers (unit for the stat getter, item for unit_stat_value), pinning each role to
the register the disassembly uses.

Checks game.exe only — no d2d counterpart can be claimed yet. The function is unnamed in
names.tsv; this doc names it `item_prop_stat_fill` for what it does (item-prop-stat-fill.md).
Mutants are planted in the model; shapes force every mutation branch.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E49C0

ENTRY_TABLE = 0x72CDD0          # the entry records the walk reads, 16 bytes apart
COUNT_ADDR = 0x72CDCC           # the count word sits immediately before the table
PLANT_N = 8                     # records planted per case; codes lists stay within this
OUT_SIZE = 0xA8                 # the zeroed output block
OUT_SLOTS = OUT_SIZE // 4       # dwords of the block (slots named by index here)

ZERO_FILL = 0x681EF0            # dst/val/n zero fill; bare thunk, the caller adds 0xc
STAT_GET = 0x625D00             # the stat-getter thunk to FUN_00625350(unit, id, val=0)
UNIT_STAT_VALUE = 0x625480      # unit_stat_value(item, 0x146, 0): three stack words

# The dispatch cases and their slots (Ghidra's switch over the entry dword; the raw jump
# goes through a byte map at 0x4e4c1c into the table at 0x4e4bdc). fb is None for codes
# with no fallback re-query. Code 0x3b's second read (unit_stat_value) is not in this map;
# expected() adds it. 0x38 and every other in-range code have no case: the walk skips them.
HANDLED = {
    0x11: (7, None), 0x12: (6, None),
    0x15: (0, 0x17), 0x16: (1, 0x18),
    0x30: (24, None), 0x31: (25, None), 0x32: (18, None), 0x33: (19, None),
    0x34: (36, None), 0x35: (37, None), 0x36: (12, None), 0x37: (13, None),
    0x39: (30, None), 0x3a: (31, None), 0x3b: (32, None),
}
WIDENED_CODE, WIDENED_SLOT = 0x38, 41   # an in-range code the real dispatch has no case for
UNHANDLED = (-1, 0x38, 0x5B, 0xFC, 0xFE, 0x7D)     # codes that appear but do nothing
STAT_146 = 0x146                   # the extra stat read in case 0x3b


def s32(x):
    return x & 0xFFFFFFFF


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.n = 1                # records the count word announces
        self.codes = [0x38] * PLANT_N   # entry +0 words, one per record
        self.responses = {}       # stat getter answers, keyed by queried id
        self.sval = 1             # unit_stat_value(item, 0x146, 0)


SHAPES = ["zero", "nomatch", "one", "many", "fallback", "summary_pair",
          "skip_in_range", "count_edge", "pairs", "extra_read"]


def pos(rng):
    """A stat answer that is positive but small enough to stay a plausible stat."""
    return rng.randrange(1, 0x4000)


def make_case(rng, shape=None):
    """One case per shape; every mutant's forcing branch appears in its own shape."""
    if shape is None:
        shape = rng.choice(SHAPES)
    case = Case()

    def unhandled():                          # a code the dispatch skips whole
        return rng.choice(UNHANDLED)

    def handled_pool(count):                  # distinct handled codes without 0x38/0x15/0x16
        pool = [c for c in sorted(HANDLED) if c not in (0x38, 0x15, 0x16)]
        return rng.sample(pool, count)

    def fill(n):                              # pad the rest with codes that do nothing
        case.codes = list(case.codes[:n]) + [unhandled() for _ in range(PLANT_N - n)]

    if shape == "zero":                       # count 0: the walk is skipped entirely
        case.n = 0
        fill(1)
    elif shape == "nomatch":                  # every code unhandled, even in-range ones
        case.n = rng.randrange(1, PLANT_N + 1)
        codes = [unhandled() for _ in range(case.n)]
        if rng.randrange(2):
            codes[0] = WIDENED_CODE           # in-range but caseless: still skipped
        fill(len(codes))
        case.codes[:len(codes)] = codes
    elif shape == "one":                      # exactly one handled code among skips
        case.n = rng.randrange(1, PLANT_N + 1)
        hit = rng.randrange(case.n)
        v = rng.choice(handled_pool(1))
        codes = [unhandled() for _ in range(case.n)]
        codes[hit] = v
        fill(len(codes))
        case.codes[:len(codes)] = codes
        case.responses[v] = pos(rng)
    elif shape == "many":                     # several distinct handled codes at once
        case.n = rng.randrange(3, PLANT_N + 1)
        k = rng.randrange(2, min(5, case.n) + 1)
        hits = rng.sample(range(case.n), k)
        values = handled_pool(k)
        codes = [unhandled() for _ in range(case.n)]
        for slot, v in zip(hits, values):
            codes[slot] = v
            case.responses[v] = pos(rng)
        fill(len(codes))
        case.codes[:len(codes)] = codes
    elif shape == "fallback":                 # 0x15/0x16 both answer 0: both re-queries run
        case.n = rng.randrange(2, min(4, PLANT_N) + 1)
        codes = [unhandled() for _ in range(case.n)]
        codes[0], codes[1] = 0x15, 0x16
        fill(len(codes))
        case.codes[:len(codes)] = codes
        # every id any side can query: the two zero answers, both real fallbacks and the
        # one id past them (a wrong-id mutant queries 0x18/0x19 instead of 0x17/0x18)
        case.responses = {0x15: 0, 0x16: 0, 0x17: pos(rng), 0x18: pos(rng) + 1, 0x19: pos(rng) + 2}
    elif shape == "summary_pair":             # pair (0,1) both positive; pair (12,13) only half
        case.n = rng.randrange(3, min(6, PLANT_N) + 1)
        codes = [unhandled() for _ in range(case.n)]
        a, b, half = rng.sample(range(case.n), 3)   # distinct slots: both codes plus the lone one
        codes[a], codes[b] = 0x15, 0x16      # out[0] and out[1] land positive: summary word 4 fires
        case.responses[0x15] = pos(rng)
        case.responses[0x16] = pos(rng)
        if rng.randrange(2):                  # sometimes the lone slot is filler, sometimes half a pair
            codes[half] = unhandled()
        else:
            codes[half] = 0x36
            case.responses[0x36] = pos(rng)   # slot 12 alone: its summary word stays 0 either way
        fill(len(codes))
        case.codes[:len(codes)] = codes
    elif shape == "skip_in_range":            # the caseless in-range code 0x38 rides along
        case.n = rng.randrange(2, min(5, PLANT_N) + 1)
        v = rng.choice(handled_pool(1))
        codes = [unhandled() for _ in range(case.n)]
        codes[0], codes[-1] = WIDENED_CODE, v
        fill(len(codes))
        case.codes[:len(codes)] = codes
        case.responses[v] = pos(rng)
        case.responses[WIDENED_CODE] = pos(rng)   # scripted for the widened-gate mutant only
    elif shape == "count_edge":               # record n is handled; the real walk stops at n-1
        case.n = rng.randrange(2, min(6, PLANT_N))
        codes = [unhandled() for _ in range(case.n)]
        fill(case.n + 1)                      # one planted record past the announced count
        case.codes[:case.n] = codes
        case.codes[case.n] = rng.choice(handled_pool(1))
        case.responses[case.codes[case.n]] = pos(rng)
    elif shape == "pairs":                    # slots 6/7 fed by two distinct handled codes
        case.n = rng.randrange(2, min(5, PLANT_N) + 1)
        codes = [unhandled() for _ in range(case.n)]
        a, b = rng.sample(range(case.n), min(2, case.n))
        ra = pos(rng)
        rb = ra + 1                           # one apart, so swapping the slots is observable
        codes[a], codes[b] = 0x11, 0x12
        fill(len(codes))
        case.codes[:len(codes)] = codes
        case.responses[0x11], case.responses[0x12] = ra, rb
    else:                                     # extra_read: only code 0x3b (its pair of reads)
        case.n = rng.randrange(1, min(3, PLANT_N) + 1)
        codes = [unhandled() for _ in range(case.n)]
        codes[0] = 0x3B
        fill(len(codes))
        case.codes[:len(codes)] = codes
        case.responses[0x3B] = pos(rng)

    case.sval = pos(rng)                      # every shape reaches the tail; sval is read whenever 0x3b fires
    return case


class Model:
    """FUN_004e49c0's own logic; each branch below cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        tr = [("fill", 0, OUT_SIZE)]          # the zero-fill thunk at entry (0x4e49cd)
        out = [0] * OUT_SLOTS                 # the block starts all-zero (0xa8 STOSD pass)
        n = case.n
        if m == "loop_off_by_one":            # mutant: one record past the count word
            n += 1
        for i in range(min(n, PLANT_N)):      # loop head 0x4e49f0, tail compare 0x4e4b47
            v = case.codes[i]                 # MOV EAX,[EAX] at 0x4e49f3: the entry's +0 word
            slot_and_fb = HANDLED.get(v)
            if m == "range_gate_widened" and v == WIDENED_CODE:   # mutant accepts a caseless code
                slot_and_fb = (WIDENED_SLOT, None)
            if slot_and_fb is None:           # CMP -1 / range gate to 0x2a at 0x4e49f5..0x4e4a04
                continue                      # the record is skipped whole (JZ/JA to 0x4e4b40)
            slot, fb = slot_and_fb
            if m == "pair_slots_swapped" and v in (0x11, 0x12):   # mutant trades slots 6 and 7
                slot ^= 1                    # (the two case blocks are 0x4e4a29/0x4e4a18)
            tr.append(("stat", "unit", v))    # PUSH 0 / PUSH EAX(v) / PUSH EDI; CALL at each case block
            resp = case.responses[v]          # the stat getter's answer for id v
            out[slot] = resp
            if fb is not None and resp == 0 and m != "fallback_skipped":
                # TEST EAX,EAX / JNZ at 0x4e4af5..0x4e4af9 (case 0x15); the mutant skips it
                fb_id = fb + (1 if m == "fallback_id_wrong" else 0)   # mutant queries the wrong id
                tr.append(("stat", "unit", fb_id))                   # PUSH EAX(=0) / PUSH fb / PUSH EDI
                out[slot] = case.responses[fb_id]                    # stored again over the zero answer
            if v == 0x3B:                     # the block at 0x4e4ac9..0x4e4ae4 stores then reads on
                tr.append(("sval", "item", STAT_146, 0))             # unit_stat_value(item,0x146,0)
                out[34 if m == "sval_slot_off" else 33] = case.sval  # [ESI+0x84]; mutant writes one slot on
        for (a, b), dst in (((0, 1), 4), ((6, 7), 10), ((12, 13), 16), ((18, 19), 22),
                            ((24, 25), 28), ((30, 31), 34), ((36, 37), 40)):   # 0x4e4b53..0x4e4bd4
            if out[a] > 0 and out[b] > 0:     # CMP word,0 / JLE pair per summary
                if m == "summary_skipped" and dst == 4:      # mutant drops this one store only
                    continue                       # (0x4e4b5f..0x4e4b64 writes slot 4 first)
                out[dst] = 1              # MOV EAX,1 then the store; every path sets EAX=1 first
        return tr, out


class Rig:
    """Runs one case on game.exe with the stat getter and unit_stat_value hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.out = self.machine.alloc(OUT_SIZE + 16)
        self.unit = self.machine.alloc(0x40)
        self.item = self.machine.alloc(0x40)
        for hook, handler, nstack in ((ZERO_FILL, self.on_fill, 0),       # the caller pops 0xc
                                      (STAT_GET, self.on_stat_get, 3),    # unit/id/val stack words
                                      (UNIT_STAT_VALUE, self.on_stat_value, 3)):
            self.machine.hook(hook, handler, nstack)
        self.case = None
        self.trace = []

    # --- stand-ins: each records what FUN_004e49c0 hands over and answers per case
    def on_fill(self, e):
        dst, val, size = self.machine.arg(0), self.machine.arg(1), self.machine.arg(2)
        if (val, size) != (0, OUT_SIZE):
            raise CaseFailure(f"the fill thunk got val {val:#x}, size {size:#x}")
        self.mu.mem_write(dst, b"\0" * OUT_SIZE)          # the stub performs the fill in Python
        self.trace.append(("fill", 0, OUT_SIZE))
        return 0

    def on_stat_get(self, e):
        unit = self.machine.arg(0)                        # EDI pushed first: the stat source
        stat_id = s32(self.machine.arg(1))                # the entry code v (or a fallback id)
        val = self.machine.arg(2)
        if unit != self.unit:
            raise CaseFailure(f"the stat getter got {unit:#x}, not the unit pointer")
        if val != 0:
            raise CaseFailure(f"the stat getter got layer {val}, expected 0")
        if stat_id not in self.case.responses:
            raise CaseFailure(f"unscripted stat id {stat_id:#x}")
        self.trace.append(("stat", "unit", stat_id))
        return s32(self.case.responses[stat_id])

    def on_stat_value(self, e):
        args = tuple(s32(self.machine.arg(i)) for i in range(3))
        if args != (self.item, STAT_146, 0):              # [ebp+8] pushed last into the call
            raise CaseFailure(f"unit_stat_value args {tuple(map(hex, args))} are not (item,0x146,0)")
        self.trace.append(("sval", "item", STAT_146, 0))
        return s32(self.case.sval)

    # --- plumbing
    def plant(self):
        """Writes the fake entries and count at their real addresses so both fixed reads hit them."""
        mu = self.mu
        for i in range(PLANT_N):
            code = case_code(self.case, i)
            mu.mem_write(ENTRY_TABLE + i * 16, struct.pack("<I", s32(code)))
        mu.mem_write(COUNT_ADDR, struct.pack("<I", self.case.n & 0xFFFFFFFF))

    def run(self, case):
        self.case = case
        self.trace = []
        self.plant()
        eax = self.machine.call(FUNC, self.item, regs={"EDI": self.unit, "ESI": self.out},
                                limit=4_000_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"count {case.n}: did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        out = [s32(v) for v in struct.unpack("<%di" % OUT_SLOTS, self.mu.mem_read(self.out, OUT_SIZE))]
        return list(self.trace), out, eax


def case_code(case, i):
    """Entry +0 word for record i; records past the codes list read as zero (unhandled)."""
    return case.codes[i] if i < len(case.codes) else 0


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got_trace, got_out, eax = rig.run(case)
    want_trace, want_out = Model(mutation).expected(case)
    if got_trace != want_trace:
        raise CaseFailure(f"count {case.n}: trace mismatch\n  got  {got_trace}\n  want {want_trace}")
    if got_out != want_out:
        diffs = [f"slot{i}: {g:#x} != {w:#x}" for i, (g, w) in enumerate(zip(got_out, want_out))
                 if g != w]
        raise CaseFailure(f"count {case.n}: block mismatch ({', '.join(diffs)})")
    if eax != 1:                              # MOV EAX,1 at both tail exits; no path skips it
        raise CaseFailure(f"count {case.n}: returned {eax:#x}, expected 1")


SHAPE_FOR_MUTATION = {
    "fallback_skipped": "fallback",
    "fallback_id_wrong": "fallback",
    "range_gate_widened": "skip_in_range",
    "loop_off_by_one": "count_edge",
    "summary_skipped": "summary_pair",
    "pair_slots_swapped": "pairs",
    "sval_slot_off": "extra_read",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261213)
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
    while made < args.count:                  # every shape runs at least once in the list
        if made < len(SHAPES):
            case = make_case(rng, shape=SHAPES[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} item_prop_stat_fill")

    if args.mutation_check:
        mutants = [
            ("re-queries nothing when the stat answer is 0", "fallback_skipped"),
            ("re-queries the id one past the real fallback", "fallback_id_wrong"),
            ("accepts the caseless in-range code 0x38", "range_gate_widened"),
            ("walks one record past the count word", "loop_off_by_one"),
            ("skips the first summary pair's write", "summary_skipped"),
            ("writes slots 6 and 7 for the two swapped codes", "pair_slots_swapped"),
            ("stores unit_stat_value's answer one slot on", "sval_slot_off"),
        ]
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR_MUTATION[mutation])   # structural forcing
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()