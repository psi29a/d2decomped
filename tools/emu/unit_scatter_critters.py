# SPDX-License-Identifier: GPL-3.0-or-later
"""The scatter spawn of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_scatter_critters.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0046c320

`FUN_0046c320` (0x46c320..0x46c457, fastcall ECX a unit, EDX an index into the
MonStats row table and one stack count, `RET 0x4`) makes up to that many critters
around the unit. XrefsTo on 2026-12-15 found two callers: FUN_004ad5f0 (Duriel's
mode-0xc handler passes class 0xe3 and 4, collision.md) and FUN_004bcbb0 (the
opened-object path passes 0x153 or 0x97 with 4, objects.md). critters.md leaves
this function unread; its room-level sibling FUN_0046c1a0 has the same shape.

The order the instructions show:

    0046c328  ESI = unit, EDI = index; [ebp-0x10] keeps the index
    0046c330  CALL FUN_00620bb0      ; unit_room(unit) -> [ebp-0x4]; a negative index exits
    0046c340..0046c388  row = [[DAT_00744304]+0xa78][index*0x1a8], signed word +0x18;
                        bounds against the count at +0xa80 and a bound at +0xa98;
                        record = [[[DAT_00744304]+0xa90]] + word*0x134, null exits
    0046c393  CALL FUN_00620870      ; unit_pos(unit, out) once; x at [ebp-0x18], y at [ebp-0x14]
    per attempt from 0046c3a0: the seed pair at unit +0x20/+0x24 goes through two
                        multiplies — block A computes m = (lo*0x6ac690c5 mod 2^32) + hi
                        with the product's high word carried into it, block B stores the
                        new pair m*0x6ac690c5 + that word — and each of the two low words
                        is reduced mod 5 through the 0xcccccccd trick; the remainders
                        shift x and y by -2..+2
    0046c3fc  CALL FUN_00463740      ; the room on the first attempt, then this attempt's
                        answer's predecessor in ECX (the check call stores each answer
                        into [ebp-4]), x (EDX) and y on the stack
    0046c41a  CALL FUN_0064d9b0      ; record (ECX), then probe answer, x, y, the signed
                        byte at record +8 and mask 0x3f11 — critters.md calls that check
                        "free for the size under mask 0x3f11"; TEST ax, AX decides,
                        so a zero low word spawns
    a nonzero answer spends the attempt without spawning; zero runs
    CALL FUN_00466730 critter_make(index, x, y, stack 1, 0) and drops the count by one
    bottom: stop at count <= 0 or after ten attempts

The model below transcribes those blocks instruction for instruction, carries and
signed compares included, so the seed state left behind is itself an observable.

The observables of a case are the event list (unit_room, unit_pos, then per attempt
the probe with its coordinates and answer, the spot check with its arguments and
answer, and each critter_make) and the final seed pair at unit +0x20/+0x24.
Fixed cases cover the early exits (negative index, out-of-table index, negative or
over-bound record word, null record), a carry-producing seed, ten spent attempts,
a zero count, occupied-then-free runs, several rows and wrapping coordinates; random
cases draw seeds, row layouts and answer sequences. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x46C320
NAME = "unit_scatter_critters"
UNIT_ROOM = 0x620BB0                # unit_room(unit): the room pointer or null
UNIT_POS = 0x620870                 # unit_pos(unit, out x y)
CELL_PROBE = 0x463740               # room (ECX), x (EDX), stack y
SPOT_CHECK = 0x64D9B0               # record (ECX); stack probe answer, x, y, size, mask
CRITTER_MAKE = 0x466730             # index (ECX), x (EDX); stack y, 1, 0
TABLE_G = 0x744304                  # PTR_DAT_00744304: rows at +0xa78, count +0xa80
ROW_STRIDE = 0x1A8                  # the MonStats row size (collision.md)
WORD_OFFSET = 0x18                  # the signed record word inside a row
REC_BASE_OFF = 0xA90                # the secondary record table's base pointer
REC_BOUND_OFF = 0xA98               # its bound, compared signed (JGE)
REC_STRIDE = 0x134                  # the secondary record size
SIZE_OFFSET = 8                     # the signed byte critters.md calls the size
SEED_MUL = 0x6AC690C5
DIV5_MUL = 0xCCCCCCCD
MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex(
    "558bec83ec1856578bf18bfa56897df0e87b481b0085ff8945fc0f8c1001"
    "00008b0d044374003bb9800a00000f8dfe0000008b81780a000069ffa801"
    "00000fbf44381885c00f8ce50000003b81980a00000f8dd900000069c034"
    "0100000381900a000085c08945f40f84c20000008d4de85156e8d8441b00"
    "c745f800000000538b4620bac590c66af7e28bc88b46248bfa33d203c813"
    "fab8cdccccccf7e1c1ea028d04928bd12bd08b45e88d5c02fe8bc1b9c590"
    "c66af7e18bc833c003cf13d0895624b8cdccccccf7e18b45ecc1ea028d14"
    "92894e202bca8d7c01fe8b4dfc578bd3e83973ffff8b4df40fbe51086811"
    "3f0000525753508945fce891151e006685c075138b4df06a006a01578bd3"
    "e8fda2ffff836d0801837d08007e128b45f883c00183f80a8945f80f8c51"
    "ffffff5b5f5e8be55dc20400")
CALL_LIMIT = 200_000


def s32(value):
    """The signed view of a dword, for the code's signed compares."""
    return ((value + 0x80000000) & MASK) - 0x80000000


def step(state, mutation=None):
    """The seed pair's trip through the blocks at 0x46c3a0..0x46c3f8, carries included."""
    drop = mutation == "carry_dropped_in_state"
    lo, hi = state
    product = lo * SEED_MUL
    low_a, high_a = product & MASK, (product >> 32) & MASK
    middle = (low_a + hi) & MASK
    carry_one = 0 if drop else int(low_a + hi > MASK)
    word_b = (high_a + carry_one) & MASK
    x_high = ((middle * DIV5_MUL) >> 32) & MASK
    x_offset = (middle - ((x_high >> 2) * 5)) & MASK
    second = middle * SEED_MUL
    low_b, high_b = second & MASK, (second >> 32) & MASK
    new_lo = (low_b + word_b) & MASK
    carry_two = 0 if drop else int(low_b + word_b > MASK)
    new_hi = (high_b + carry_two) & MASK
    y_high = ((new_lo * DIV5_MUL) >> 32) & MASK
    y_offset = (new_lo - ((y_high >> 2) * 5)) & MASK
    return (new_lo, new_hi), x_offset, y_offset


def padded(queue):
    """A result queue long enough for ten attempts; a tail repeats its last entry."""
    out = list(queue) if queue else [0]
    while len(out) < 10:
        out.append(out[-1])
    return out


def fixed_cases():
    """Early exits, a carry seed, spent attempts and wrapping coordinates."""
    base = {"x": 100, "y": 200, "index": 2, "count": 3, "word": 1}
    cases = [
        dict(base, seed=(0x1234, 0x5678), checks=[0, 0, 0], probes=[1, 2, 3]),
        dict(base, seed=(1, MASK), word=1, count=1, checks=[0]),       # the carry one
        dict(base, seed=(9, 9), index=-1, checks=[], probes=[]),       # negative index
        dict(base, seed=(9, 9), index=8, g_count=8, checks=[], probes=[]),
        dict(base, seed=(9, 9), word=-2, checks=[], probes=[]),        # negative record word
        dict(base, seed=(9, 9), word=5, rec_bound=5, checks=[], probes=[]),
        dict(base, seed=(9, 9), word=0, rec_base_null=True, checks=[], probes=[]),
        dict(base, seed=(0xAABBCCDD, 11), word=1, count=1, checks=[1, 1, 0]),
        dict(base, seed=(7, 8), word=2, count=4, checks=[1] * 10),     # ten spent attempts
        dict(base, seed=(3, 4), word=1, count=0, checks=[0]),          # zero count: one attempt
        dict(base, seed=(MASK - 1, MASK - 2), x=MASK - 1, y=MASK - 1, word=1,
             count=2, checks=[0, 0]),                                  # wrapping coordinates
        dict(base, seed=(5, 6), index=3, rows={3: 1}, checks=[0, 1, 0], count=3),
        dict(base, seed=(2, 2), word=1, count=5, checks=[0, 1, 0, 1, 0]),
    ]
    for case in cases:
        case.setdefault("rows", {case["index"]: case["word"]} if case["index"] >= 0 else {})
        case.setdefault("g_count", max(case.get("index", 0) + 1, 8))
        case.setdefault("rec_bound", 64)
        case.setdefault("checks", [])          # padded() turns an empty queue into zeros
        case.setdefault("probes", [])
    return cases


def random_case(rng):
    """A seed, a row layout and a mix of spot answers."""
    index = rng.randrange(0, 6)
    word = rng.choice([-1, 0, 1, 2, 3, 7, 300])
    probes = [rng.randrange(0, 4) for _ in range(10)]
    return {"seed": (rng.getrandbits(32), rng.getrandbits(32)),
            "index": index, "word": word, "count": rng.randrange(0, 5),
            "checks": [rng.choice([0, 0, 1]) for _ in range(rng.randrange(1, 12))],
            "probes": probes, "x": rng.getrandbits(32), "y": rng.getrandbits(32),
            "rows": {index: word},
            "g_count": max(index + 1, rng.randrange(6, 40)),
            "rec_bound": rng.choice([2, 8, 300])}


class Rig:
    """One emulator; each case plants a unit, a fake table and the scripted answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.events, self.case = [], None
        self.unit = machine.alloc(0x40)
        self.room = machine.alloc(16)
        self.g = machine.alloc(0xB00)
        machine.w32(TABLE_G, self.g)
        machine.hook(UNIT_ROOM, self.on_unit_room, 1)
        machine.hook(UNIT_POS, self.on_unit_pos, 2)
        machine.hook(CELL_PROBE, self.on_probe, 1)
        machine.hook(SPOT_CHECK, self.on_check, 5)
        machine.hook(CRITTER_MAKE, self.on_make, 3)

    def on_unit_room(self, current):
        """unit_room(unit): the fake room."""
        self.events.append(("unit_room", current.arg(0) & MASK))
        return self.room

    def on_unit_pos(self, current):
        """unit_pos(unit, out): the case's position into the two dwords."""
        x, y = self.case["x"], self.case["y"]
        current.mu.mem_write(current.arg(1), x.to_bytes(4, "little") + y.to_bytes(4, "little"))
        self.events.append(("unit_pos", current.arg(0) & MASK))
        return 0

    def on_probe(self, current):
        """FUN_00463740(room ECX, x EDX, stack y): the next scripted answer."""
        room = current.mu.reg_read(UC_X86_REG_ECX)
        x_att, y_att = current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)
        value = self.probes.pop(0)
        self.events.append(("probe", room & MASK, x_att & MASK, y_att & MASK, value))
        return value

    def on_check(self, current):
        """FUN_0064d9b0(record ECX; probe answer, x, y, size byte, mask)."""
        record = current.mu.reg_read(UC_X86_REG_ECX)
        probe_answer, x_att, y_att = current.arg(0), current.arg(1), current.arg(2)
        size_byte, mask = current.arg(3), current.arg(4)
        value = self.checks.pop(0)
        self.events.append(("check", record & MASK, probe_answer & MASK, x_att & MASK,
                            y_att & MASK, size_byte & 0xFF, mask & MASK))
        return value

    def on_make(self, current):
        """FUN_00466730(index ECX, x EDX; stack y, 1, 0)."""
        self.events.append(("make", current.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return 0

    def run(self, case):
        machine = self.machine
        self.case = case
        self.events = []
        seed_lo, seed_hi = case["seed"]
        rows = machine.alloc(ROW_STRIDE * (max(case["rows"]) + 1 if case["rows"] else 1), zero=False)
        for position, word in case["rows"].items():
            machine.mu.mem_write(rows + position * ROW_STRIDE + WORD_OFFSET,
                                 struct_pack_s16(word))
        recs = 0 if case.get("rec_base_null") else machine.alloc(REC_STRIDE * 8)
        self.recs = recs
        if recs:
            for slot in range(8):
                machine.mu.mem_write(recs + slot * REC_STRIDE + SIZE_OFFSET,
                                     bytes([case.get("size_byte", 3)]))
        machine.w32(self.g + 0xA78, rows)
        machine.w32(self.g + 0xA80, case["g_count"] & MASK)
        machine.w32(self.g + 0xA90, recs)
        machine.w32(self.g + 0xA98, case.get("rec_bound", 64) & MASK)
        machine.mu.mem_write(self.unit + 0x20, seed_lo.to_bytes(4, "little"))
        machine.mu.mem_write(self.unit + 0x24, seed_hi.to_bytes(4, "little"))
        self.probes = padded(case["probes"])
        self.checks = padded(case["checks"])
        machine.call(FUNC, case.get("count", 3) & MASK, ecx=self.unit, edx=case["index"] & MASK,
                     limit=CALL_LIMIT)
        raw = machine.mu.mem_read(self.unit + 0x20, 8)
        state = int.from_bytes(raw[:4], "little"), int.from_bytes(raw[4:], "little")
        return {"events": list(self.events), "state": state}


def struct_pack_s16(value):
    """A word the way MOVSX reads it: two's complement little-endian."""
    return (value & 0xFFFF).to_bytes(2, "little")


def expected(case, ctx, mutation=None):
    """What the function should do for this case, from its inputs only."""
    events = [("unit_room", ctx["unit"])]
    state = tuple(ctx["seed"])
    index = case["index"]
    word = case["rows"].get(index) if 0 <= index < case["g_count"] else None
    rec_ok = (word is not None and 0 <= s32(word & 0xFFFF) < case.get("rec_bound", 64)
              and not (case.get("rec_base_null") and s32(word & 0xFFFF) == 0))
    if not rec_ok:
        return events, state
    events.append(("unit_pos", ctx["unit"]))
    checks, probes = padded(case["checks"]), padded(case["probes"])
    count = case.get("count", 3)
    attempts = 0
    limit = 9 if mutation == "attempt_cap_nine" else 10
    rec_addr = (ctx["recs"] + s32(word & 0xFFFF) * REC_STRIDE) & MASK
    first = True
    prev = ctx["room"]                # the probe's ECX: room first, then each answer
    while True:
        if not (mutation == "state_read_once" and not first):
            state, x_offset, y_offset = step(state, mutation)
        attempts += 1
        if mutation == "offsets_swapped":
            x_off, y_off = y_offset, x_offset
        else:
            x_off, y_off = x_offset, y_offset
        shift = 1 if mutation == "offset_minus_one" else 2
        x_att = (ctx["x"] + x_off - shift) & MASK
        y_att = (ctx["y"] + y_off - shift) & MASK
        probe_answer = probes.pop(0)
        if mutation == "probe_answer_always_one":
            probe_answer = 1
        events.append(("probe", prev, x_att, y_att, probe_answer))
        prev = probe_answer
        result = checks.pop(0)
        if mutation == "check_result_always_zero":
            result = 0
        size_byte = case.get("size_byte", 3) & 0xFF
        mask = 0 if mutation == "mask_arg_zero" else 0x3F11
        events.append(("check", rec_addr, probe_answer & MASK, x_att, y_att, size_byte, mask))
        creates = (result & 0xFFFF) == 0 or (mutation == "found_creates_anyway" and (result & 0xFFFF) != 0)
        if creates:
            events.append(("make", index & MASK))
            count -= 1
        first = False
        if count <= 0 or attempts >= limit:
            break
    return events, state


MUTATIONS = ("offset_minus_one", "offsets_swapped", "check_result_always_zero",
             "found_creates_anyway", "attempt_cap_nine", "state_read_once",
             "mask_arg_zero", "carry_dropped_in_state", "probe_answer_always_one")


def describe(got, want):
    """The first difference between two event lists."""
    if len(got) != len(want):
        return f"event count got={len(got)} want={len(want)}"
    for number, (left, right) in enumerate(zip(got, want)):
        if left != right:
            return f"event {number}: got={left!r} want={right!r}"
    return None


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; report the first difference."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        ctx = {"unit": rig.unit, "room": rig.room, "recs": rig.recs,
               "seed": tuple(case["seed"]), "x": case["x"], "y": case["y"]}
        want_events, want_state = expected(case, ctx, mutation)
        difference = describe(got["events"], want_events)
        if difference:
            return f"case {number} FUN_{FUNC:08x}: {difference}"
        if got["state"] != want_state:
            return (f"case {number} FUN_{FUNC:08x}: state: got={tuple(hex(v) for v in got['state'])} "
                    f"want={tuple(hex(v) for v in want_state)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()