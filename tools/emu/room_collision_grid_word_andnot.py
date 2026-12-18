# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064cbe0 (room_collision_grid_word_andnot) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python room_collision_grid_word_andnot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064cbe0

FUN_0064cbe0 takes four stack dwords and returns with `ret 0x10`: the room
record a0, x in a1, y in a2 and a flag word in a3. It clears the low word of a3
from one cell of the room's collision grid — the clear twin of the OR setter
`FUN_0064cb90`, the pair collision.md describes as "the clear twin at 0064cbe0
(NOT then AND)". The lookups happen first and are hooked here so this test
supplies every value: `FUN_00463740` (the point lookup, called with ECX=a0,
EDX=x and y on the stack) picks a cell record; then `FUN_0061a010`
(`room_collision_grid_get`) returns that cell's grid record. The grid fields at
+0, +4 and +8 feed

    index = ((y - [g+4]) * [g+8] - [g+0] + x)   (32-bit wrap)

and the function ANDs ~a3 into word `index` of the array at [g+0x20], so only
the low 16 bits of a3 reach memory and they act as a clear mask. There is no
bounds check: a bad index writes wherever it lands. A zero from any lookup, or
a null base at [g+0x20], stops the function without writing; the hook
reproduces `FUN_00463740`'s own null-ECX guard so a null room record takes the
same path. EAX records where each stop lands: 0 after a failed lookup or grid,
the grid record when its base is null, and the cell address on the write path.

Callers: two sites in `FUN_004afce0` on surfacing clear 0x1000 then 0x100, the
same cells `d2d_missile_do_stamp_then_strike` ORs 0x40 into (collision.md).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64CBE0
POINT_LOOKUP = 0x463740       # FUN_00463740(room, x, y); one stack dword (y) at [esp+4]
GRID_GET = 0x61A010           # room_collision_grid_get: returns the cell's grid record
WORDS = 512                   # grid cells; each is a 16-bit word in memory
MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def wrap32(value):
    return value & MASK32


def stock_index(case):
    """The stock 32-bit expression, from the case's own inputs."""
    g0, g4, g8 = case["grid_fields"]
    return wrap32((case["y"] - g4) * g8 - g0 + case["x"])


def expected_image(case, bend=None):
    """The whole 16-bit-cell array after the call; `bend` distorts the model.

    A write happens exactly when the stock code writes one (`case['writes']`);
    a bend only moves or changes that write, so guard cases stay identical on
    both sides and each bend is caught by its own writing scenario.
    """
    image = bytearray()
    for word in case["words"]:
        image += (word & 0xFFFF).to_bytes(2, "little")
    if not case["writes"]:
        return bytes(image)

    g0, g4, g8 = case["grid_fields"]
    x, y = case["x"], case["y"]
    index = stock_index(case)
    if bend == "xy_roles_swapped":                 # x plays the row and y the column
        index = wrap32((x - g4) * g8 - g0 + y)
    elif bend == "column_origin_y_ignored":        # the - [g+4] term is dropped
        index = wrap32(y * g8 - g0 + x)
    elif bend == "cell_origin_x_ignored":          # the - [g+0] term is dropped
        index = wrap32((y - g4) * g8 + x)

    if case["writes"]:
        cleared_mask = (~case["mask"]) & 0xFFFF
        if bend == "invert_skipped":               # ANDs the mask instead of its complement
            cleared_mask = case["mask"] & 0xFFFF
        at = index * 2
        if bend == "cell_scale_ignored":           # the byte offset skips the *2
            at = index
        if 0 <= at and at + 2 <= len(image):       # a bent write may land outside the model
            old = int.from_bytes(image[at:at + 2], "little")
            image[at:at + 2] = (old & cleared_mask).to_bytes(2, "little")
    return bytes(image)


# Each bend must diverge from the stock expectation on at least one fixed case.
MUTATIONS = {
    "xy_roles_swapped": "the row uses x and the column uses y",
    "column_origin_y_ignored": "the - [g+4] origin term is dropped",
    "cell_origin_x_ignored": "the - [g+0] origin term is dropped",
    "invert_skipped": "the cell ANDs a3's low word instead of its complement",
    "cell_scale_ignored": "the cell address skips the *2 scaling",
}


class Rig:
    """Runs scripted cases against the two hooked callees, once per emulator."""

    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = {"lookup": 0, "grid": 0}
        machine.hook(POINT_LOOKUP, self.on_lookup, 1)
        machine.hook(GRID_GET, self.on_grid, 0)

    @classmethod
    def use(cls, machine, case):
        rig = getattr(machine, "_collision_grid_rig", None)
        if rig is None:
            rig = cls(machine)
            machine._collision_grid_rig = rig
        rig.case = case
        rig.calls = {"lookup": 0, "grid": 0}
        return rig

    def on_lookup(self, e):
        # A faithful stand-in for the real callee's guard: null ECX returns 0.
        self.calls["lookup"] += 1
        if e.mu.reg_read(UC_X86_REG_ECX) == 0:
            return 0
        return self.case.get("cell")

    def on_grid(self, e):
        self.calls["grid"] += 1
        return self.case.get("grid") or 0


def scenario(machine, case):
    """Script the fake cell and grid records; return where things live."""
    assert len(case["words"]) == WORDS
    span = machine.alloc(2 * WORDS)
    for i, word in enumerate(case["words"]):
        machine.w32(span + 2 * i, word & 0xFFFF)

    case["cell"] = None
    case["grid"] = None
    case["writes"] = False
    if case.get("use_cell"):
        case["cell"] = machine.alloc(8)            # contents are never read by the code
        if case.get("use_grid"):
            g0, g4, g8 = case["grid_fields"]
            grid = machine.alloc(0x24)
            view = machine.view("grid", grid)
            view.x = wrap32(g0)
            view.y = wrap32(g4)
            view.w = wrap32(g8)
            view.cells = span
            if case.get("base_null"):
                view.cells = 0                     # a null base stops the write too
            else:
                # A null room record never reaches this far: the lookup guard returns 0.
                case["writes"] = case["room_arg"] != 0
            case["grid"] = grid
    return {"span": span, "grid": case["grid"]}


def expected_counts(case):
    """Hook call counts the stock code must produce for this case."""
    lookup_happens = 1                             # the point lookup always runs
    grid_happens = 1 if (case.get("use_cell") and case["room_arg"] != 0) else 0
    return {"lookup": lookup_happens, "grid": grid_happens}


def expected_eax(case, info):
    """Where the stock code leaves EAX: a failed lookup answers 0, a null grid
    record answers 0, a null base leaves the grid record, the write path leaves
    the cell address."""
    if not case.get("use_cell") or case["room_arg"] == 0 or not case.get("use_grid"):
        return 0
    if case.get("base_null"):
        return info["grid"] & MASK32
    return wrap32(info["span"] + stock_index(case) * 2)


def check_case(machine, case):
    info = scenario(machine, case)
    want_image = expected_image(case)              # from inputs, before the call

    rig = Rig.use(machine, case)
    machine.call(ADDR, case["room_arg"], case["x"], case["y"], case["mask"])
    got_image = bytes(machine.read(info["span"], 2 * WORDS))

    diffs = []
    if got_image != want_image:
        first = next((i for i in range(WORDS)
                      if got_image[2 * i:2 * i + 2] != want_image[2 * i:2 * i + 2]), None)
        diffs.append(f"cell {first} holds "
                     f"{int.from_bytes(got_image[2*first:2*first+2], 'little'):#06x}, "
                     f"the model says {int.from_bytes(want_image[2*first:2*first+2], 'little'):#06x}")
    if rig.calls != expected_counts(case):
        diffs.append(f"hook calls {rig.calls}, expected {expected_counts(case)}")
    want_eax = expected_eax(case, info)
    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & MASK32
    if got_eax != want_eax:
        diffs.append(f"EAX {got_eax:#x}, the model says {want_eax:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def random_words(rng):
    return [rng.randrange(0x10000) for _ in range(WORDS)]


def ensure_divergent(case, rng):
    """Make the written word differ from its cleared form so the AND is observable."""
    index = stock_index(case)
    mask = case["mask"] & 0xFFFF
    old = case["words"][index]
    if (old & mask) == 0:
        # no mask bit is set in the old word, so clearing it changes nothing;
        # plant one bit the clear will take away
        bits = [b for b in range(16) if (mask >> b) & 1] or [0]
        case["words"][index] = old | (1 << bits[0])
    return True                                   # the old value always stays observable


def make_case(rng):
    while True:
        g8 = rng.choice((1, 2, 3, 64, rng.randrange(1, 5)))
        y = rng.randrange(-4, 20)
        g4 = rng.randrange(y - 8, y + 2)
        x = rng.randrange(-40, 40)
        g0 = rng.randrange(-3000, 3000)
        index = wrap32((y - g4) * g8 - g0 + x)
        if not (0 <= index < WORDS - 1):
            continue                                # keep even the mutant's byte form inside
        words = random_words(rng)
        mask = rng.randrange(1, 0x10000)
        if rng.random() < 0.3:                      # junk above the word sometimes
            mask |= rng.randrange(0x8000, 0x10000) << 16
        case = {"room_arg": 0x2A2A2A2A if rng.random() < 0.9 else 0,
                "x": x, "y": y, "mask": mask, "grid_fields": (g0, g4, g8),
                "words": words, "use_cell": True, "use_grid": True, "base_null": False}
        # Null paths now and then, on top of the normal write path.
        roll = rng.random()
        if roll < 0.10:
            case["use_cell"] = False                # lookup returns null
            case["room_arg"] = 0x2A2A2A2A           # so the guard cannot mask it here
        elif roll < 0.16:
            case["use_grid"] = False                # the grid record itself is null
        elif roll < 0.20:
            case["base_null"] = True                # cell exists, [g+0x20] is null
        if ensure_divergent(case, rng):
            return case


def fixed_case(**kw):
    """A fixed scenario with a zero array unless words are given."""
    case = {"use_cell": True, "use_grid": True, "base_null": False,
            "words": [0] * WORDS}
    case.update(kw)
    return case


# Fixed scenarios; each bend below diverges on at least one of them.
FIXED_CASES = [
    fixed_case(room_arg=0x2A2A2A2A, x=9, y=2, mask=0x0040,     # mid-array clear of bit 6
               grid_fields=(37, -5, 64)),                       # index = 420
    fixed_case(room_arg=0x11111111, x=7, y=0, mask=0xABCD0040, # junk above the flag word
               grid_fields=(0, 0, 1)),                          # index = 7
    fixed_case(use_cell=False, room_arg=0x2A2A2A2A, x=4, y=3, mask=0x0008,
               grid_fields=(10, -2, 64)),                       # point lookup returns null
    fixed_case(use_grid=False, room_arg=0, x=5, y=5, mask=0x0020,
               grid_fields=(3, -1, 2)),                         # null room record stops at the guard
    fixed_case(use_grid=False, room_arg=0x2A2A2A2A, x=5, y=5, mask=0x0020,
               grid_fields=(3, -1, 2)),                         # grid getter returns null on a live room
    fixed_case(base_null=True, room_arg=0x2A2A2A2A, x=6, y=1, mask=0x0800,
               grid_fields=(5, -3, 8)),                         # grid exists but no base array
]

# Stamp the interesting old values so each clear is observable.
FIXED_CASES[0]["words"][420] = 0xFFFF                # bit 6 set so &~0x40 clears it to 0xFFBF
FIXED_CASES[1]["words"][7] = 0x007F                  # bit 6 set; the dword mask has high junk


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    info = scenario(machine, case)
    Rig.use(machine, case)                          # the same hooks as check_case
    machine.call(ADDR, case["room_arg"], case["x"], case["y"], case["mask"])
    got_image = bytes(machine.read(info["span"], 2 * WORDS))
    want_image = expected_image(case, bend=name)
    if got_image == want_image:
        return None
    first = next((i for i in range(WORDS)
                  if got_image[2 * i:2 * i + 2] != want_image[2 * i:2 * i + 2]), WORDS - 1)
    return (f"cell {first} holds "
            f"{int.from_bytes(got_image[2*first:2*first+2], 'little'):#06x}, "
            f"the bent model says {int.from_bytes(want_image[2*first:2*first+2], 'little'):#06x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    cases = [dict(case) for case in FIXED_CASES]
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(str(exe))
    total_calls = 0
    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except CaseFailure as e:
            raise SystemExit(f"case {index}: FAIL: {e}") from None
        total_calls += 1 + expected_counts(case)["grid"]
    print(f"ok: {total_calls} hooked calls of FUN_0064cbe0")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()