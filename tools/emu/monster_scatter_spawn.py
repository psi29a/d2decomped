# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004af1b0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python monster_scatter_spawn.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004af1b0

`monster_scatter_spawn` walks the monster table and calls a spawn helper
once per entry of a count array (0x4af1b0..0x4af2db, four stack words:
the unit, a value, an x offset base, a y offset base; `RET 0x10`; the
static trace in collision.md "A monster's local scatter spawn" matches):

    unit == 0, or [unit] != 1: return
    cls = [unit+4]; table = [0x744304]; base = [table+0xa78];
      count = [table+0xa80]
    0 <= cls < count and base + 0x1a8*cls != 0:
      id2 = signed short at (base + 0x1a8*cls)+2, else id2 = cls
    id2 < 0, id2 >= count, or id2 != 0x3f: return
    cls back in range and row2 = base + 0x1a8*cls != 0, else return
    FUN_00650e30 (&x)          (hooked; writes the seed x into the local)
    FUN_00650e40 (&x, 0x53454953)   (hooked; the tag word)
    idx = FUN_0044dcd0 () & 0xff    (hooked; the array index)
    n = signed short at row2 + 0x62 + 2*idx; n <= 0: return
    a = d = 5; t = [unit+0xc]
    n times (the LCG step, multiplier 0x6ac690c5, 64-bit):
      p = x*M; s = lo(p) + t (32-bit, carry into hi(p))
      s odd: a = -a
      v = (s * M) + (hi(p) + carry) (64-bit); x, t = lo(v), hi(v)
      v odd: d = -d
      FUN_004cdba0 (unit, value, a + xbase, d + ybase, 0, 1)

The table (base, count, the per-row code short at +2 and the count short
at +0x62+2*idx) lives in a fixture block on the emu heap, seeded per case,
and the global at 0x744304 points at it; the unit block carries the type
word, the class index and the +0xc state. The four helpers are hooked and
answer from the case spec; the observable is the logged call list (the
function is void, so EAX carries no meaning here).

The fixed cases take the happy path with three LCG steps, a null unit, a
type word other than 1, a negative class, a class at the count, a row
code other than 0x3f, a negative count, a zero-state LCG and a zero
count. `--mutation-check` plants one defect per run; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AF1B0                  # monster_scatter_spawn
TABLE_PTR = 0x744304             # [ptr] the monster table header
TABLE_BASE = 0xA78               # [table+0xa78] the row array base
TABLE_COUNT = 0xA80              # [table+0xa80] the row count
ROW_SIZE = 0x1A8                 # bytes per row
CODE_OFF = 0x2                   # [row+2] the signed short code
COUNTS_OFF = 0x62                # row + 0x62 + 2*idx: the count shorts
TAG = 0x53454953                 # the word FUN_00650e40 receives
MULT = 0x6AC690C5                # the LCG multiplier
SEED_FN = 0x650E30               # FUN_00650e30 (&x)
TAG_FN = 0x650E40                # FUN_00650E40 (&x, TAG)
INDEX_FN = 0x44DCD0              # FUN_0044dcd0 () -> AL the array index
SPAWN_FN = 0x4CDBA0              # FUN_004cdba0 (unit, value, dx, dy, 0, 1)
CALL_LIMIT = 200000
MASK32 = 0xFFFFFFFF
MASK64 = (1 << 64) - 1


def u32(v):
    return v & MASK32


def s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def word_at(mirror, addr):
    """The unsigned short at addr, from the dword mirror."""
    v = mirror.get(addr & ~3, 0)
    return (v >> 16 if addr & 2 else v) & 0xFFFF


def model(case, mutation=None):
    """What the function should do, from the case only."""
    events = []
    unit = case["unit"]

    def stop():
        return {"events": events}

    if unit == 0 and mutation != "unit_null_guard_dropped":
        return stop()
    if case["unit_type"] != 1 and mutation != "type_word_check_dropped":
        return stop()

    def cls_in_range(v):
        if mutation == "class_sign_check_dropped":
            return v < case["count"]
        if mutation == "class_upper_check_dropped":
            return v >= 0
        return 0 <= v < case["count"]

    cls = case["class"]
    base = case["base"]
    if cls_in_range(cls):
        row = u32(base + ROW_SIZE * cls)
        id2 = cls if row == 0 else s16(word_at(case["mirror"], row + CODE_OFF))
    else:
        id2 = cls
    if not 0 <= id2 < case["count"]:
        return stop()
    if id2 != 0x3F and mutation != "code_gate_dropped":
        return stop()
    if not cls_in_range(cls):
        return stop()
    row2 = u32(base + ROW_SIZE * cls)
    if row2 == 0:
        return stop()

    x = case["x0"]
    events.append(("buf_init", x))
    if mutation != "buf_tag_dropped":
        events.append(("buf_tag", TAG))
    events.append(("index_call",))
    idx = case["index"] if mutation == "index_mask_dropped" else case["index"] & 0xFF
    n = s16(word_at(case["mirror"], row2 + COUNTS_OFF + 2 * idx))
    if mutation == "count2_absolute":
        n = abs(n)
    if n <= 0:
        return stop()
    if mutation == "loop_count_off_by_one":
        n += 1

    a = d = 5
    t = case["t0_decoy"] if mutation == "t0_field_wrong" else case["t0"]
    value = 0 if mutation == "spawn_arg1_dropped" else case["value"]
    mult = (MULT + 2) & MASK32 if mutation == "lcg_multiplier_wrong" else MULT
    for _ in range(n):
        p = (x * mult) & MASK64
        lo, hi = p & MASK32, p >> 32
        if mutation == "first_add_dropped":
            s, carry = lo, 0
        else:
            s = (lo + t) & MASK32
            carry = 1 if (lo + t) > MASK32 else 0
        odd = bool(s & 1)
        if mutation == "sign_flip_threshold":
            odd = not odd
        if mutation == "a_flip_after_call":
            a_used = a
            if odd:
                a = -a
        else:
            if odd:
                a = -a
            a_used = a
        q = (s * mult) & MASK64
        v = q if mutation == "second_add_dropped" else (q + hi + carry) & MASK64
        x, t = v & MASK32, v >> 32
        if bool(v & 1) != (mutation == "sign_flip_threshold"):
            d = -d
        arg_a = u32(a_used + case["xbase"])
        arg_d = u32(d + case["ybase"])
        if mutation == "spawn_args_swapped":
            arg_a, arg_d = arg_d, arg_a
        flags = (0, 0) if mutation == "spawn_flags_dropped" else (0, 1)
        events.append(("spawn", u32(unit), u32(value), arg_a, arg_d) + flags)
    return {"events": events}


MUTATIONS = ("unit_null_guard_dropped", "type_word_check_dropped",
             "class_sign_check_dropped", "class_upper_check_dropped",
             "code_gate_dropped", "index_mask_dropped", "count2_absolute",
             "lcg_multiplier_wrong", "first_add_dropped",
             "second_add_dropped", "sign_flip_threshold",
             "a_flip_after_call", "spawn_args_swapped", "spawn_flags_dropped",
             "spawn_arg1_dropped", "buf_tag_dropped", "t0_field_wrong",
             "loop_count_off_by_one")

OBSERVABLES = ("events",)


class Rig:
    """One emulator; each case seeds the monster table (the base, the count,
    the row code and the count shorts), the global at 0x744304 and the unit
    block, and hooks the four helpers so they answer from the case spec and
    log the call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        m = self.machine
        m.hook(SEED_FN, self.on_seed, 0)
        m.hook(TAG_FN, self.on_tag, 0)
        m.hook(INDEX_FN, self.on_index, 0)
        m.hook(SPAWN_FN, self.on_spawn, 4)

    @staticmethod
    def rcx(e):
        return e.mu.reg_read(UC_X86_REG_ECX)

    @staticmethod
    def rdx(e):
        return e.mu.reg_read(UC_X86_REG_EDX)

    def on_seed(self, e):
        e.w32(self.rcx(e), self.answers["x0"])
        self.events.append(("buf_init", self.answers["x0"]))
        return 0

    def on_tag(self, e):
        self.events.append(("buf_tag", self.rdx(e)))
        return 0

    def on_index(self, e):
        self.events.append(("index_call",))
        return self.answers["index"]

    def on_spawn(self, e):
        self.events.append(("spawn", self.rcx(e), self.rdx(e),
                            e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def setup(self, spec):
        """A spec: the unit and its words, the table count, the row code and
        the count shorts (seeded for the class index -1 through the count so
        the boundary cases stay in range), and the answers the helpers give.
        The rows sit after a 0xc00-byte header holding the base and count."""
        m = self.machine
        self.events = []
        count = spec["count"]
        size = 0xC00 + ROW_SIZE * (count + 1)
        table = m.alloc(size)
        base = table + 0xC00
        m.w32(table + TABLE_BASE, base)
        m.w32(table + TABLE_COUNT, count)
        idx = spec["index"] & 0xFF
        for i in range(-1, count + 1):
            row = base + ROW_SIZE * i
            if table <= row < table + size:
                m.mu.mem_write(row + CODE_OFF, struct.pack("<h", spec["code"]))
                m.mu.mem_write(row + COUNTS_OFF + 2 * idx,
                               struct.pack("<h", spec["count2"]))
        m.w32(TABLE_PTR, table)
        unit = m.alloc(0x20) if spec["unit"] else 0
        if unit:
            m.w32(unit + 0x00, spec["unit_type"])
            m.w32(unit + 0x04, spec["class"])
            m.w32(unit + 0x08, spec["t0_decoy"])
            m.w32(unit + 0x0C, spec["t0"])
        self.answers = {"x0": spec["x0"], "index": spec["index"]}
        mirror = {}
        for addr in range(table, table + size, 4):
            mirror[addr] = m.r32(addr)
        if unit:
            for addr in range(unit, unit + 0x20, 4):
                mirror[addr] = m.r32(addr)
        return dict(spec, table=table, base=base, unit=unit, mirror=mirror)

    def run(self, case):
        m = self.machine
        m.call(FUNC, case["unit"], case["value"], case["xbase"],
               case["ybase"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        return {"events": list(self.events)}


def case(unit=1, unit_type=1, class_=2, count=0x44, code=0x3F, index=0x102,
         count2=3, x0=0x1234, t0=0x77, t0_decoy=0x5A5A, value=0x99,
         xbase=0x11, ybase=0x22):
    return {"unit": unit, "unit_type": unit_type, "class": class_,
            "count": count, "code": code, "index": index, "count2": count2,
            "x0": x0, "t0": t0, "t0_decoy": t0_decoy, "value": value,
            "xbase": xbase, "ybase": ybase}


def fixed_cases():
    """The happy path with three LCG steps; a null unit; a type word other
    than 1; a negative class; a class at the count; a row code other than
    0x3f; a negative count; a zero-state LCG with one step; a zero count."""
    return [
        case(),                                            # f1 the happy path
        case(unit=0, count2=2),                            # f2 null unit
        case(unit_type=0, count2=2),                       # f3 type word 0
        case(class_=-1, count2=1),                         # f4 negative class
        case(class_=0x44, count2=1),                       # f5 class at count
        case(code=7, count2=3),                            # f6 code gate
        case(count2=-3),                                   # f7 negative count
        case(class_=1, count2=1, index=0, x0=0, t0=0,      # f8 zero-state LCG
             unit_type=1, value=0x33, xbase=0x44, ybase=0x55),
        case(count2=0),                                    # f9 zero count
    ]


def random_case(rng):
    """The class from one below zero to one past the count; the row code
    from its three choices; the count, the index and the count short from
    small ranges; the LCG state and the offset bases any value; the unit
    type any of three; the unit occasionally null."""
    count = rng.randrange(0x40, 0x47)
    return case(unit=rng.randrange(8) != 0,
                unit_type=rng.choice([1, 1, 0, 2]),
                class_=rng.randrange(-1, count + 2), count=count,
                code=rng.choice([0x3F, 7, 0x40]),
                index=rng.choice([0, 1, 2, 3, 0x102]),
                count2=rng.choice([-3, -1, 0, 1, 2, 3, 4, 6]),
                x0=rng.getrandbits(32), t0=rng.getrandbits(32),
                t0_decoy=rng.getrandbits(32),
                value=rng.getrandbits(32), xbase=rng.getrandbits(32),
                ybase=rng.getrandbits(32))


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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} monster_scatter_spawn")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()