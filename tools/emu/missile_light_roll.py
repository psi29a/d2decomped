# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's missile light roll, FUN_004cd1c0.

Run: cd tools/emu; .venv/bin/python -u missile_light_roll.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004cd1c0

The step the missile per-frame entry FUN_004d2c70 calls while the Missiles.txt
row's +0x131 byte is set, read in collision.md:1561. It takes the unit in EBX,
the caller's own register, not an argument: the row is the table at
`[0x744304] + 0xb64`, one 0x1a4 block per row, with the count at +0xb6c and
the index at unit + 4. When neither 0x100 nor 0x200 is set in the unit's
flags at +0x44 and its light record at +0x64 exists, the row's +0x130 byte is compared with
`FUN_00474350` of that record, the light's radius, and a roll of the unit's
seed at +0x20 below the row's +0x131 byte is added to it and handed to
`FUN_00474290`, which writes the light record's +0x1c.

Every callee is hooked and each records what it was handed, so the row lookup,
the two gates, the seed pair and the value written are part of what the cases
pin. Fixed cases cover an in-range index, the first and last row, a row whose
two bytes differ, an index past the count, a negative index, either flag bit,
a missing light record and a negative radius; 20 more are random.
`--mutation-check` plants defects in the model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CD1C0
RADIUS_QUERY = 0x474350                         # the light's radius, no arguments
SEED_ROLL = 0x45C3E0                            # seed_rand_below, no arguments
LIGHT_SET = 0x474290                            # writes the light record, no arguments
TABLE = 0x744304                                # the pointer to the record table
ROWS = 0xB64                                    # the table's row array
COUNT = 0xB6C                                   # the table's row count
STRIDE = 0x1A4                                  # one Missiles.txt row
BASE = 0x130                                    # the row's base byte
ROLL = 0x131                                    # the row's roll-count byte
INDEX = 0x04                                    # the unit's row index
SEED = 0x20                                     # the unit's seed pair
FLAGS = 0x44                                    # the unit's flag word
MASK = 0x300                                    # the two bits that stop the roll
MASK_OFF = 0x100                                # a planted wrong mask
LIGHT = 0x64                                    # the unit's light record
UNIT = 0x70                                     # the bytes of the unit
RECORD = 0x20                                   # the bytes of the light record
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Case:
    """One roll: the rows, the index, the unit and the answers."""

    def __init__(self, machine, rows, index, count=None, flags=0, light=True,
                 radius=0, low=0, high=0, roll=0):
        self.rows = list(rows)
        self.count = len(self.rows) if count is None else count
        self.index = index
        self.flags = flags & 0xFFFFFFFF
        self.radius = radius & 0xFFFFFFFF
        self.low = low & 0xFFFFFFFF
        self.high = high & 0xFFFFFFFF
        self.roll = roll & 0xFFFFFFFF
        self.unit = machine.alloc(UNIT)
        self.table = machine.alloc(COUNT + 8)
        self.block = machine.alloc(STRIDE * (len(self.rows) + 1))
        self.record = machine.alloc(RECORD) if light else 0


def entry_stack():
    """The ESP machine.call starts FUN_004cd1c0 at: a return word only."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def row_of(case, index, limit=None):
    """The row's two bytes, or None when the lookup would give no row."""
    count = case.count if limit is None else limit
    if index < 0 or index >= count or index >= len(case.rows):
        return None
    return case.rows[index]


def model(case, claim=None):
    """The events game.exe should record, from the case alone."""
    index = case.index
    if claim == "row_first":
        index = 0
    elif claim == "row_last":
        index = len(case.rows) - 1
    limit = case.count - 1 if claim == "count_minus_one" else case.count
    row = row_of(case, index, limit)
    events = []
    if row is None or (case.record == 0 and claim != "record_check_dropped"):
        return events
    mask = MASK_OFF if claim == "flags_mask_wrong" else MASK
    if case.flags & mask and claim != "flags_test_dropped":
        return events
    base, count = row
    if claim == "row_bytes_swapped":
        base, count = count, base
    if claim != "radius_call_dropped":
        events.append(("radius", case.record))
    if claim == "radius_gate_dropped":
        gate = True
    elif claim == "radius_gate_inverted":
        gate = not (case.radius < base)
    elif claim == "radius_compare_unsigned":
        gate = case.radius >= base
    else:
        signed = case.radius - 0x100000000 if case.radius >= 0x80000000 else case.radius
        gate = signed >= base
    if not gate:
        return events
    low, high = (case.high, case.low) if claim == "roll_seed_wrong" else (case.low, case.high)
    n = base if claim == "roll_n_wrong" else count
    events.append(("roll", case.unit + SEED, low, high, n))
    if claim != "light_call_dropped":
        value = case.roll if claim == "roll_base_missing" else base + case.roll
        target = case.unit if claim == "light_target_wrong" else case.record
        events.append(("light", target, value & 0xFFFFFFFF))
    return events


CLAIMS = (
    "row_first",
    "row_last",
    "row_bytes_swapped",
    "count_minus_one",
    "flags_test_dropped",
    "flags_mask_wrong",
    "record_check_dropped",
    "radius_call_dropped",
    "radius_gate_dropped",
    "radius_gate_inverted",
    "radius_compare_unsigned",
    "roll_seed_wrong",
    "roll_n_wrong",
    "roll_base_missing",
    "light_call_dropped",
    "light_target_wrong",
)


def fixed_cases(machine):
    """Cases: in range, past the count, negative, each flag bit, no record, a negative radius."""
    plain = ((3, 5), (7, 9), (11, 13))
    return [
        Case(machine, plain, 1),
        Case(machine, plain, 0, radius=3, roll=2),
        Case(machine, plain, 2),
        Case(machine, plain, 3, light=False),
        Case(machine, plain, -1, light=False),
        Case(machine, plain, 1, flags=0x100),
        Case(machine, plain, 1, flags=0x200),
        Case(machine, plain, 1, flags=0x43),
        Case(machine, plain, 1, radius=0xFFFFFFFF, low=0x10, high=0x20),
        Case(machine, plain, 1, radius=2, low=1, high=2, roll=4),
        Case(machine, ((0, 0), (255, 1), (128, 128)), 2),
        Case(machine, ((1, 2),), 0, radius=1, low=0xFFFFFFFF, high=1, roll=2),
        Case(machine, plain, 1, flags=0x300, light=False),
        Case(machine, ((4, 6), (8, 1), (16, 32)), 2, radius=11, low=7, high=9, roll=3),
        Case(machine, plain, 1, light=False),
    ]


def random_cases(rng, machine, count):
    cases = []
    for _ in range(count):
        rows = tuple((rng.randrange(0, 256), rng.randrange(0, 8))
                     for _ in range(rng.randrange(1, 4)))
        table_count = rng.randrange(1, len(rows) + 1)
        index = rng.randrange(-2, len(rows) + 2)
        in_range = 0 <= index < table_count
        cases.append(Case(machine, rows, index, count=table_count,
                          flags=rng.choice((0, 0, 0x100, 0x200, 0x300, rng.getrandbits(32))),
                          light=in_range and rng.random() < 0.9,
                          radius=rng.choice((0, rng.getrandbits(8), rng.getrandbits(32))),
                          low=rng.getrandbits(32), high=rng.getrandbits(32),
                          roll=rng.getrandbits(32)))
    return cases


def describe(case):
    return (f"unit={case.unit:#x} record={case.record:#x} index={case.index} "
            f"count={case.count} rows={case.rows} flags={case.flags:#x} "
            f"radius={case.radius:#x} seed=({case.low:#x},{case.high:#x}) roll={case.roll:#x}")


class World:
    """The rig: the three callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(RADIUS_QUERY, self.on_radius, 0)
        machine.hook(SEED_ROLL, self.on_roll, 0)
        machine.hook(LIGHT_SET, self.on_light, 0)

    def reset(self, case):
        """Write the table, the rows, the unit and the light record."""
        machine = self.machine
        self.events = []
        self.case = case
        machine.w32(TABLE, case.table)
        machine.w32(case.table + ROWS, case.block)
        machine.w32(case.table + COUNT, case.count)
        for index, (base, count) in enumerate(case.rows):
            machine.mu.mem_write(case.block + STRIDE * index + BASE,
                                 struct.pack("<BB", base & 0xFF, count & 0xFF))
        unit_view = machine.view("unit", case.unit)
        unit_view["class"] = case.index & 0xFFFFFFFF
        unit_view.seed_low = case.low
        unit_view.seed_high = case.high
        machine.w32(case.unit + FLAGS, case.flags)
        machine.w32(case.unit + LIGHT, case.record)
        if case.record:
            machine.w32(case.record + 0x18, case.radius)

    def on_radius(self, machine):
        self.events.append(("radius", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.radius

    def on_roll(self, machine):
        seed = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("roll", seed, machine.r32(seed), machine.r32(seed + 4),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.roll

    def on_light(self, machine):
        self.events.append(("light", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0


def verify(machine, world, case, claim=None):
    """One real roll against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events = model(case, claim)
    machine.call(ADDR, limit=CALL_LIMIT,
                 regs={"ebx": case.unit, "esi": 0x61626364,
                       "edi": 0x71727374, "ebp": 0x41424344})
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in ((UC_X86_REG_EBX, case.unit), (UC_X86_REG_ESI, 0x61626364),
                                 (UC_X86_REG_EDI, 0x71727374), (UC_X86_REG_EBP, 0x41424344)):
        if machine.mu.reg_read(register) != want_value:
            diffs.append(f"register {register:#x} moved (wanted {want_value:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_004cd1c0 missile_light_roll")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_004cd1c0.{claim}")
            print(f"caught FUN_004cd1c0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
