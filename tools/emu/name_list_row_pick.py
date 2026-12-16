# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005c19a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python name_list_row_pick.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005c19a0

`name_list_row_pick` picks one row of the name table the getter at 0x96caa0
holds and returns that row's index in the table, plus 1 (0x5c19a0..0x5c1aab,
stack: the item, ECX: the selector, `ret 4`; the "Rare" section of drops.md,
callers name_list_pick_by_quality, FUN_005c1bf0, FUN_005c1e80 and
item_rare_roll):

    PUSH EBP ; MOV EBP,ESP ; EAX = 0x1008 ; CALL 0x6831b0   ; stack
      reservation with page probing: the caller's ESP ends 0x1008 lower
    PUSH EBX ; PUSH ESI ; EBX = ECX (the selector)
    ESI = 0x634250 () = the table at 0x96caa0: [T] the row count, [T+4]
      the table base, [T+8] section a, [T+0xc] section b
    selector 0: cur = [T+8], else cur = [T+0xc]; cur null: return 0
    count1 = (cur - base) / 72 (magic 0x38e38e39, rounds toward zero)
    selector 0: count2 = ([T+0xc] - [T+8]) / 72, else
    count2 = (72*[T] - cur + base) / 72
    count2 <= 0: return 0 (the low word of EAX is zeroed)
    scan: walk = cur, i = 0; while i < count2: when 0x65e710 (item, walk)
      is non-zero and fewer than 511 rows (0x1ff) are kept, keep (i + count1,
      walk); walk += 72, i += 1
    kept none: return 0
    0x627d90 (item): the record word [item] == 4 and non-null:
      [item+0x14] + 4, else 0 (runs for real)
    0x472280 (n, ECX the state qword, EDX 0): the LCG at the pointer:
      st = lo*0x6ac690c5 + hi, stored back as the qword; the index is the
      low 32 bits of st modulo n (DIV divides EDX:EAX with EDX zeroed, so
      the high word plays no part; n a power of two takes a mask branch,
      (n-1) & lo, the same result) (runs for real; the first of the two
      pushed arguments stays on the stack and the callee's RET 4 pops the
      second, so n is the kept count)
    idx >= kept (unreachable): return 0; else the kept index + 1. Callers
      keep only AX (MOVZX), so a failure leaves the high word of EAX as
      whatever the last call left

The four callees: the stack reservation is hooked with the stub's stack
adjustment set to -0x1008/4 words, so ESP ends where the real trampoline
leaves it and the size argument must be 0x1008; the table getter (0 stack
words) answers the case's table fixture; the row filter (2 stack words)
answers per row address from the case's allow map, so no row memory is
read. The record accessor and the LCG run for real against the fixtures:
the item block carries the word 4 at +0 and the seed pointer at +0x14,
and the seed block carries the LCG qword. A case with kept rows and an
item word other than 4 would fault on a null read inside 0x472280, so
such cases keep the filter rejecting each row.

The observables are the return value masked to AX (what the callers keep;
the failure paths zero the low word), the seed qword after the run and
the filter call count (the scan count).

The fixed cases take a prefix-range pick (selector 1), a suffix-range pick
(selector 0), a null section a and b, an empty range, a reversed range
(count2 <= 0), no row passing, the 511 cap, an item word other than 4 with
no row passing, a single row, unaligned section offsets (the division
rounds toward zero), a larger multi-row pick and a large selector value.
`--mutation-check` plants one defect per run; a mutant must be caught by a
fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C19A0                  # name_list_row_pick
CHKSTK = 0x6831B0                # (EAX size): stack reservation, page probing
TABLE_GET = 0x634250             # (): the name table at 0x96caa0
ROW_PASS = 0x65E710              # (item, row): the row fits the item
REC_DATA = 0x627D90              # (item): the word-4 record data (runs for real)
RAND_BELOW = 0x472280            # (n, ECX state qword, EDX bias) (runs for real)
ROW_SIZE = 0x48
DIV_MAGIC = 0x38E38E39
LCG_MULT = 0x6AC690C5
CAP = 0x1FF
FRAME = 0x1008
CALL_LIMIT = 100000


def div72(x, mutation=None):
    """The disassembly's division by 72: toward zero, by the magic multiply."""
    if mutation == "div72_floor":
        return x // ROW_SIZE
    high = (x * DIV_MAGIC) >> 32
    high >>= 4
    return high + ((high & 0xFFFFFFFF) >> 31)


def model(case, mutation=None):
    """What the function should do, from the case only."""
    sel = case["selector"]
    if sel:
        cur = case["sec_b"] if mutation != "selector_swap" else case["sec_a"]
    else:
        cur = case["sec_a"] if mutation != "selector_swap" else case["sec_b"]
    base = case["base"]
    if cur == 0:
        eax = 1 if mutation == "null_guard_wrong_answer" else 0
        return {"eax16": eax, "seed": case["seed_value"], "scans": 0}
    count1 = div72(cur - base, mutation)
    if mutation == "count1_zero":
        count1 = 0
    if mutation == "count1_uses_sec_a":
        count1 = div72(case["sec_a"] - base, mutation)
    if sel:
        end = ROW_SIZE * case["nrow"] - cur + base
        if mutation == "end_no_base":
            end = ROW_SIZE * case["nrow"] - cur
        count2 = div72(end, mutation)
        if mutation == "count2_from_n":
            count2 = case["nrow"] - count1
    else:
        count2 = div72(case["sec_b"] - case["sec_a"], mutation)
        if mutation == "count2_from_n":
            count2 = case["nrow"] - count1
    limit = count2 + 1 if mutation == "loop_off_by_one" else count2
    if limit <= 0:
        return {"eax16": 0, "seed": case["seed_value"], "scans": 0}
    stride = 0x40 if mutation == "stride_0x40" else ROW_SIZE
    cap = 0xFF if mutation == "cap_256" else CAP
    if mutation == "cap_dropped":
        cap = limit
    kept = []
    walk = base if mutation == "walk_starts_at_base" else cur
    scans = 0
    i = 0
    while i < limit:
        scans += 1
        answer = case["allow"].get(walk - case["rows"], 0)
        if mutation == "filter_inverted":
            answer = 0 if answer else 1
        if mutation == "filter_skipped":
            answer = 1
        if answer and len(kept) < cap:
            first = i if mutation == "count1_zero" else (i + count1) & 0xFFFFFFFF
            kept.append(first)
        if mutation != "walk_not_incremented":
            walk += stride
        i += 1
    count = len(kept)
    if count == 0:
        return {"eax16": 0, "seed": case["seed_value"], "scans": scans}
    lo, hi = case["seed_lo"], case["seed_hi"]
    mult = LCG_MULT - 1 if mutation == "lcg_mult_low_bit" else LCG_MULT
    state = lo * mult + (0 if mutation == "lcg_hi_dropped" else hi)
    state &= (1 << 64) - 1
    low = state & 0xFFFFFFFF
    if mutation == "idx_quotient":
        index = low // count
    elif mutation == "rand_n_scans":
        index = low % scans if scans else 0
    else:
        index = low % count
    new_seed = case["seed_value"] if mutation == "lcg_not_stored" else state
    if index >= count:
        return {"eax16": 0, "seed": new_seed, "scans": scans}
    first = kept[index]
    if mutation == "return_no_plus_one":
        return {"eax16": first & 0xFFFF, "seed": new_seed, "scans": scans}
    return {"eax16": (first + 1) & 0xFFFF, "seed": new_seed, "scans": scans}


MUTATIONS = ("selector_swap", "null_guard_wrong_answer", "count1_zero",
             "count1_uses_sec_a", "div72_floor", "end_no_base",
             "count2_from_n", "loop_off_by_one", "stride_0x40",
             "walk_not_incremented", "cap_256", "cap_dropped",
             "filter_inverted", "filter_skipped", "return_no_plus_one",
             "lcg_mult_low_bit", "lcg_hi_dropped", "lcg_not_stored",
             "idx_quotient", "rand_n_scans")

OBSERVABLES = ("eax16", "seed", "scans")


class Rig:
    """One emulator; each case seeds the table, the item and the seed qword,
    and the row filter answers from the case's allow map."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.scans = 0
        self.answers = {}
        m = self.machine
        m.hook(CHKSTK, self.on_chkstk, -(FRAME // 4))
        m.hook(TABLE_GET, self.on_table_get, 0)
        m.hook(ROW_PASS, self.on_row_pass, 2)

    def on_chkstk(self, e):
        size = e.mu.reg_read(UC_X86_REG_EAX)
        if size != FRAME:
            raise SystemExit(f"chkstk asked for {size:#x} bytes, not {FRAME:#x}")
        return 0

    def on_table_get(self, e):
        return self.answers["table"]

    def on_row_pass(self, e):
        self.scans += 1
        return self.answers["allow"].get(e.arg(1) - self.rows, 0)

    def setup(self, spec):
        """A spec: the selector, the table geometry (row count, section a and
        b offsets, None for a null section), the allow map, the item word and
        the seed qword. The blocks: the table, the rows, the item and the seed."""
        m = self.machine
        self.scans = 0
        self.rows = None
        nrow = spec["nrow"]
        table = m.alloc(0x20)
        rows = m.alloc(ROW_SIZE * max(nrow, 1) + 0x200)
        item = m.alloc(0x40)
        seed = m.alloc(0x10)
        sec_a = 0 if spec["sec_a_off"] is None else rows + spec["sec_a_off"]
        sec_b = 0 if spec["sec_b_off"] is None else rows + spec["sec_b_off"]
        m.w32(table + 0x00, nrow)
        m.w32(table + 0x04, rows)
        m.w32(table + 0x08, sec_a)
        m.w32(table + 0x0C, sec_b)
        m.w32(item + 0x00, spec["item_word"])
        m.w32(item + 0x14, seed - 4)
        m.w32(seed + 0x00, spec["seed_lo"])
        m.w32(seed + 0x04, spec["seed_hi"])
        self.answers = dict(spec)
        self.answers["table"] = table
        self.rows = rows
        return dict(spec, table=table, rows=rows, item=item, seed=seed,
                    base=rows, sec_a=sec_a, sec_b=sec_b,
                    seed_value=spec["seed_lo"] + (spec["seed_hi"] << 32))

    def run(self, case):
        m = self.machine
        m.call(FUNC, case["item"], ecx=case["selector"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        eax = self.machine.mu.reg_read(UC_X86_REG_EAX)
        seed = self.machine.r32(case["seed"]) + self.machine.r32(case["seed"] + 4) * (1 << 32)
        return {"eax16": eax & 0xFFFF, "seed": seed, "scans": self.scans}


def case(selector=1, nrow=9, sec_a_off=144, sec_b_off=360, allow=None,
         item_word=4, seed_lo=1, seed_hi=0x1234):
    return {"selector": selector, "nrow": nrow, "sec_a_off": sec_a_off,
            "sec_b_off": sec_b_off, "allow": allow or {}, "item_word": item_word,
            "seed_lo": seed_lo, "seed_hi": seed_hi}


def fixed_cases():
    """The prefix-range pick; the suffix-range pick; a null section a and b;
    an empty range; a reversed range; no row passing; the 511 cap; an item
    word other than 4 with no row passing; a single row; unaligned section
    offsets; a larger multi-row pick; a large selector value."""
    return [
        case(selector=1, allow={360 + 72: 1, 360 + 72 * 3: 1}),  # f1 pick
        case(selector=0, seed_lo=0,                # f2 suffix-range pick
             allow={144: 1, 144 + 72 * 2: 1}),
        case(selector=1, nrow=4, sec_a_off=0,      # f3 null section b
             sec_b_off=None),
        case(selector=0, nrow=4, sec_a_off=None, seed_lo=0),# f4 null section a
        case(selector=0, nrow=9, sec_a_off=72, sec_b_off=72,# f5 empty range
             seed_lo=0),
        case(selector=0, nrow=9, sec_a_off=360, sec_b_off=144,# f6 reversed
             seed_lo=0),
        case(selector=1, nrow=9, sec_a_off=0, sec_b_off=144,# f7 none pass
             seed_lo=0),
        case(selector=1, nrow=600, sec_a_off=0, sec_b_off=0,# f8 the cap
             allow={72 * i: 1 for i in range(600)}, seed_lo=152),
        case(selector=1, nrow=4, sec_a_off=0, sec_b_off=72,# f9 word other than 4
             item_word=5, seed_lo=0),
        case(selector=1, nrow=3, sec_a_off=0, sec_b_off=144,# f10 single row
             allow={144: 1}, seed_lo=7, seed_hi=0x99),
        case(selector=0, nrow=9, sec_a_off=-5, sec_b_off=211,# f11 unaligned
             allow={-5: 1, -5 + 72: 1, -5 + 72 * 2: 1}, seed_lo=0),
        case(selector=1, nrow=20, sec_a_off=72, sec_b_off=216,# f12 multi row
             allow={216 + 72 * i: 1 for i in (0, 2, 5, 7, 9, 12, 14, 16)},
             seed_lo=5),
        case(selector=0x7FFFFFFF, nrow=6, sec_a_off=0, sec_b_off=288,# f13
             allow={288 + 72: 1}, seed_lo=1),
    ]


def random_case(rng):
    """The selector zero or any value; the sections in order, reversed, at
    unaligned offsets or null; rows passing or not; the item word 4 or other
    (other keeps no row); the seed qword any value."""
    nrow = rng.choice([0, 1, 2, rng.randrange(0, 30)])
    span = max(nrow, 1) * ROW_SIZE
    off_a = rng.choice([0, 72, 144, rng.randrange(0, span + 1)])
    off_b = rng.choice([0, 72, rng.randrange(0, span + 1)])
    if rng.randrange(4) == 0:
        off_a = rng.randrange(-6, 7)
    selector = rng.choice([0, 1, rng.getrandbits(32)])
    word = rng.choice([4] * 9 + [5, 0])
    if word != 4:
        allow = {}
    else:
        cur = off_b if selector else off_a
        end = (ROW_SIZE * nrow - cur) if selector else (off_b - off_a)
        count2 = div72(end)
        allow = {}
        for i in range(max(count2, 0)):
            if rng.randrange(3) == 0:
                allow[cur + ROW_SIZE * i] = 1
    seed_lo = rng.getrandbits(32)
    seed_hi = rng.choice([0, 0x1234, rng.getrandbits(32)])
    return case(selector=selector, nrow=nrow, sec_a_off=off_a,
                sec_b_off=off_b, allow=allow, item_word=word,
                seed_lo=seed_lo, seed_hi=seed_hi)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} name_list_row_pick")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()