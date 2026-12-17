# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's path move wrapper, FUN_00650be0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u path_move_to_subtile.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00650be0

Five stack dwords, `RET 0x14`: a dynamic path record (the record of
docs/research/re/path.md, at unit +0x2c and on a missile's own path), a unit
pointer the body reads nothing of, a room, and the two subtile words. The body
packs the two subtiles into one dword — the low word from the fourth argument,
the high word from the fifth, each cut to 16 bits — then calls FUN_00650910
with EAX the record and those two dwords on the stack. A zero answer from the
callee returns 0 and leaves the record unchanged; a non-zero answer zeroes the
path point count at +0x28 and returns the constant 1 (not the callee's stack
return value).

The oracle hooks the move as a recorder, scripts the record and the unit block,
and checks the call tuple, the return dword, both blocks byte for byte, the
restored EBP/ESI/EBX/EDI, ESP after the `RET 0x14` and the stop at RET_MAGIC.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x650BE0
MOVE = 0x650910                        # the move: EAX the record, two stack dwords
POINTS_OFF = 0x28                      # the path point count of the record (path.md)
INDEX_OFF = 0x24                       # the path point index above it
PATH_SIZE = 0x30                       # the record bytes the oracle scripts
UNIT_SIZE = 0x10                       # the unit block the oracle watches
FILL = 0x5A                            # the sentinel byte both blocks start as
ARG_WORDS = 5                          # the five stack dwords of the RET 0x14
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344


class CaseFailure(Exception):
    pass


class Case:
    """One call: the record, the unit, the room, the two subtiles and the move answer."""

    def __init__(self, room, x, y, answer, index, count):
        self.room = room
        self.x = x
        self.y = y
        self.answer = answer
        self.index = index
        self.count = count
        self.path = 0
        self.unit = 0
        self.path_image = b""
        self.unit_image = b""


class World:
    """The rig: the move as a recorder answering from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answer = 0
        machine.hook(MOVE, self._move, 2)

    def _move(self, machine):
        self.events.append(("move", machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF))
        return self.answer


def entry_stack():
    """The ESP machine.call starts FUN_00650be0 at: the return word plus five dwords."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + ARG_WORDS)


def packed_for(case, claim=None):
    """The dword the body builds: the two subtiles cut to 16 bits, x low and y high."""
    low = case.x & 0xFFFF
    high = case.y & 0xFFFF
    if claim == "packed_halves_swapped":
        low, high = high, low
    elif claim == "packed_high_kept":
        return case.x & 0xFFFFFFFF            # the word write at +0x16 never lands
    elif claim == "packed_low_unmasked":
        return (case.x | ((case.y & 0xFFFF) << 16)) & 0xFFFFFFFF
    elif claim == "packed_y_dropped":
        high = 0
    return (low & 0xFFFF) | ((high & 0xFFFF) << 16)


def write_case(world, case):
    """Script the record and the unit block, and keep both blocks' bytes."""
    machine = world.machine
    case.path = machine.alloc(PATH_SIZE)
    case.unit = machine.alloc(UNIT_SIZE)
    for address, size in ((case.path, PATH_SIZE), (case.unit, UNIT_SIZE)):
        machine.mu.mem_write(address, bytes([FILL]) * size)
    machine.w32(case.path + INDEX_OFF, case.index)
    machine.w32(case.path + POINTS_OFF, case.count)
    case.path_image = machine.read(case.path, PATH_SIZE)
    case.unit_image = machine.read(case.unit, UNIT_SIZE)


def model(case, claim=None):
    """(events, the return dword, the point count, the offset written) from the case alone."""
    room = case.room
    if claim == "room_from_the_unit_slot":
        room = case.unit                    # the body reads no field of that argument
    packed = packed_for(case, claim)
    events = [("move", case.path, room, packed)]
    if claim == "move_stack_args_swapped":
        events = [("move", case.path, packed, room)]
    moved = case.answer != 0
    if claim == "gate_inverted":
        moved = not moved
    elif claim == "gate_never":
        moved = False
    elif claim == "gate_always":
        moved = True
    ret = case.answer if claim == "returns_the_move_answer" else (1 if moved else 0)
    count = case.count
    offset = POINTS_OFF
    if claim == "points_not_cleared":
        count = case.count
    elif claim == "points_offset_wrong":
        count = case.count
        offset = INDEX_OFF
    if moved and claim not in ("points_not_cleared", "points_offset_wrong"):
        count = 0
    return events, ret, count, offset


CLAIMS = (
    "gate_inverted",
    "gate_never",
    "gate_always",
    "points_not_cleared",
    "points_offset_wrong",
    "returns_the_move_answer",
    "packed_halves_swapped",
    "packed_high_kept",
    "packed_low_unmasked",
    "packed_y_dropped",
    "room_from_the_unit_slot",
    "move_stack_args_swapped",
)


def fixed_cases():
    """(name, Case): the move landing, the answers around the gate and wide subtiles."""
    return [
        ("move_lands", Case(0x1234, 3, 5, 1, 2, 7)),
        ("move_answers_wide", Case(0x2000, 1, 1, 0x1234ABCD, 0, 3)),
        ("move_answers_zero", Case(0x3000, 7, 9, 0, 4, 11)),
        ("wide_subtiles", Case(0x4000, 0xFFFF8001, 0x12345678, 1, 1, 5)),
        ("zero_subtiles", Case(0x5000, 0, 0, 1, 0, 0)),
        ("wide_subtiles_no_move", Case(0x6000, 0x7FFFFFFF, 0x80000001, 0, 6, 2)),
        ("subtiles_at_the_word_edge", Case(0x7000, 0xFFFF, 0xFFFF, 1, 3, 9)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append(("random", Case(rng.randrange(0, 1 << 20),
                                     rng.randrange(0, 1 << 32),
                                     rng.randrange(0, 1 << 32),
                                     rng.choice((0, 0, 1, rng.randrange(1, 1 << 32))),
                                     rng.randrange(0, 78),
                                     rng.randrange(0, 78))))
    return cases


def describe(case):
    return (f"room={case.room:#x} x={case.x:#x} y={case.y:#x} answer={case.answer:#x} "
            f"count={case.count}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    write_case(world, case)
    world.events = []
    world.answer = case.answer
    sp = entry_stack()
    ret = machine.call(ADDR, case.path, case.unit, case.room, case.x, case.y,
                       limit=200, regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    want_events, want_ret, want_count, want_offset = model(case, claim)
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the move saw {got}, the model wants {want_events}")
    if ret != want_ret:
        raise CaseFailure(f"{describe(case)}: the call returned {ret:#x}, the model wants {want_ret:#x}")
    want_path = bytearray(case.path_image)
    want_path[want_offset:want_offset + 4] = want_count.to_bytes(4, "little")
    if machine.read(case.path, PATH_SIZE) != bytes(want_path):
        raise CaseFailure(f"{describe(case)}: the record changed beyond +{want_offset:#x}")
    if machine.read(case.unit, UNIT_SIZE) != case.unit_image:
        raise CaseFailure(f"{describe(case)}: the unit block moved")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4 + 4 * ARG_WORDS:
        raise CaseFailure(f"{describe(case)}: ESP left at {left:#x}, the model wants "
                          f"{sp + 4 + 4 * ARG_WORDS:#x}")
    for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            raise CaseFailure(f"{describe(case)}: register {register:#x} moved")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    return 0


def main():
    parser = argparse.ArgumentParser(description="the path move wrapper of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00650be0 path_move_to_subtile")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00650be0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()