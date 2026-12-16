# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's reach check, FUN_00548ef0.

Run: cd tools/emu; .venv/bin/python -u unit_reach_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548ef0

The check the C->S handlers run before they act on a spot. net-packets.md:1348
reads the shared location check `FUN_005496f0` as "FUN_00548ef0 with the unit in
EAX, range 0x32 in EBX and the packet's x (u16 +1) and y (u16 +3)", and
player-frontier.md:107 calls it the reach check of `c2s_use_belt`. XrefsTo
lists twelve call sites in ten functions, `FUN_00548f80` (three),
`FUN_00549570`, `d2d_location_check`, `FUN_0054b1e0`, `FUN_0054b560`,
`FUN_0054b930`, `FUN_0054bf60`, `FUN_0054c520`, `d2d_c2s_check_book` and
`FUN_00549410`.

The unit comes in EAX, the subtiles range in EBX and the two subtiles as stack
words, x at [EBP+8] and y at [EBP+0xc], each read as a word. The call site in
`d2d_location_check` at 0x549749 pushes the packet's y (word [EBX+3]) and then
its x (word [EBX+1]) with the range 0x32 in EBX. The unit's first dword is its
type: 2, 4 or 5 take the position straight out of the record at +0x2c, the
dwords at +0xc and +0x10, with no null test, while the remaining types take it
from `FUN_006488c0` and `FUN_00648900` (names.tsv's `path_get_x` and
`path_get_y`) on that record, or 0 and 0 with no record.
collision.md:1182 describes the same split in `FUN_00649400`. The answer is 1
when either signed distance is greater than the range in EBX, else 0, both
comparisons signed after a JNS/NEG pair. ECX keeps the x distance only when x is
signed-greater than the range; otherwise it holds the zero-extended y argument. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x548ef0 0x548f7a`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EBP)

import emu

FUNC = 0x548EF0                                # the reach check
NAME = "reach_check"
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
UNIT_TYPE = 0x0                                # the unit's type, its first dword
UNIT_ALT_TYPE = 0x4                            # the decoy type a wrong offset would read
UNIT_ALT_PATH = 0x28                           # the decoy path a wrong offset would read
UNIT_PATH = 0x2C                               # structs.tsv: unit +0x2c, the path
STATIC_X = 0xC                                 # the position fields types 2, 4, 5 read
STATIC_Y = 0x10
STATIC_TYPES = (2, 4, 5)                       # collision.md:1182's split
DECOY_TYPE = 7                                 # a type outside the static set
DECOY_X = 0x77                                 # the decoy record's x field
DECOY_Y = 0x88                                 # and its y field
GET_X = 0x6488C0                               # path_get_x
GET_Y = 0x648900                               # path_get_y
X_ANSWER = 0x1234                              # what the rig hands back for x
Y_ANSWER = 0x5678                              # and for y
KEEP_ESI = 0x40000011                          # a register the run must restore
KEEP_EDI = 0x50000022                          # a register the run must restore
KEEP_EBP = 0x60000033                          # a register the run must restore
UNIT_SIZE = 0x40                               # the bytes of the unit block
PATH_SIZE = 0x20                               # the bytes of a path record
MASK = 0xFFFFFFFF
ENTRY_ARGS = 12                                # a return word plus the two subtiles
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


def signed(value):
    """A dword as the signed comparisons of the function read it."""
    value &= MASK
    return value - 0x100000000 if value & 0x80000000 else value


def away(value):
    """The JNS/NEG pair: the magnitude of a difference, still read signed."""
    return signed((-value) & MASK if value < 0 else value)


def gap_of(left, right):
    """SUB of two positions, the dword the function then makes a magnitude."""
    return signed((left - right) & MASK)


class Case:
    """One check: the unit, its path record, the range and the two subtiles."""

    def __init__(self, machine, kind=1, path=True, rng=0x32, sx=0x11, sy=0x22,
                 x_word=0x11, y_word=0x22, x_value=X_ANSWER, y_value=Y_ANSWER):
        self.unit = machine.alloc(UNIT_SIZE)
        self.path = machine.alloc(PATH_SIZE) if path else 0
        self.decoy = machine.alloc(PATH_SIZE)
        self.kind = kind
        self.rng = signed(rng)
        self.sx, self.sy = sx, sy
        self.x_word, self.y_word = x_word, y_word
        self.x_value, self.y_value = x_value, y_value

    def arm(self, machine):
        """Write the unit, its record and the decoy the way a check starts."""
        machine.w32(self.unit + UNIT_TYPE, self.kind)
        machine.w32(self.unit + UNIT_ALT_TYPE, DECOY_TYPE)
        machine.w32(self.unit + UNIT_ALT_PATH, self.decoy)
        machine.w32(self.unit + UNIT_PATH, self.path)
        if self.path:
            machine.w32(self.path + STATIC_X, self.sx)
            machine.w32(self.path + STATIC_Y, self.sy)
        machine.w32(self.decoy + STATIC_X, DECOY_X)
        machine.w32(self.decoy + STATIC_Y, DECOY_Y)


def entry_stack():
    """The ESP machine.call starts FUN_00548ef0 at: a return word and two words."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_ARGS


def position(case, claim=None):
    """The x and y the check compares, plus the getter calls they cost."""
    events = []
    kind = DECOY_TYPE if claim == "type_read_at_offset_wrong" else case.kind
    window = STATIC_TYPES
    if claim == "static_type_three":
        window = STATIC_TYPES + (3,)
    elif claim == "static_types_swapped":
        window = (2, 3, 5)
    elif claim == "type_gate_dropped":
        window = ()
    path = case.decoy if claim == "path_offset_wrong" else case.path
    if kind in window:
        if claim == "path_offset_wrong":
            return DECOY_X, DECOY_Y, events
        left, right = case.sx, case.sy
        if claim == "static_x_offset_wrong":
            left = case.sy
        elif claim == "static_y_offset_wrong":
            right = case.sx
        return left, right, events
    if path == 0:
        if claim == "null_path_gate_dropped":
            return case.x_value, case.y_value, [("get_x", path), ("get_y", path)]
        return 0, 0, events
    if claim == "get_x_call_dropped":
        return 0, case.y_value, [("get_y", path)]
    events.append(("get_x", path))
    if claim == "get_y_call_dropped":
        return case.x_value, 0, events
    events.append(("get_y", path))
    left, right = case.x_value, case.y_value
    if claim == "x_and_y_swapped_getters":
        left, right = right, left
    if claim == "get_x_answer_dropped":
        left = 0
    if claim == "get_y_answer_dropped":
        right = 0
    return left, right, events


def model(case, claim=None):
    """What the run should record and leave, from the disassembly and the case."""
    left, right, events = position(case, claim)
    x_word, y_word = case.x_word, case.y_word
    if claim == "x_argument_offset_wrong":
        x_word, y_word = y_word, x_word
    bent_word = claim == "argument_not_zero_extended"
    x_arg = signed(x_word) if bent_word else x_word & 0xFFFF
    y_arg = signed(y_word) if bent_word else y_word & 0xFFFF
    x_gap = gap_of(left, x_arg)
    y_gap = gap_of(right, y_arg)
    if claim != "absolute_dropped":
        x_gap, y_gap = away(x_gap), away(y_gap)
    limit = case.rng
    if claim == "compare_unsigned":
        x_out, y_out = (x_gap & MASK) > limit, (y_gap & MASK) > limit
    elif claim == "compare_off_by_one":
        x_out, y_out = x_gap >= limit, y_gap >= limit
    elif claim == "range_ignored":
        x_out = y_out = False
    else:
        x_out, y_out = x_gap > limit, y_gap > limit
    if claim == "x_check_dropped":
        x_out = False
    if claim == "y_check_dropped":
        y_out = False
    if claim == "check_order_swapped" and y_out:
        tail = away(y_gap)
    elif x_out:
        tail = x_gap
    else:
        tail = y_word & 0xFFFF
    if claim == "ecx_not_the_y_word" and not x_out:
        tail = 0
    refused = x_out or y_out
    answer = (0 if refused else 1) if claim == "answers_swapped" else (1 if refused else 0)
    kept = {"eax": answer,
            "ebx": case.rng & MASK,               # the range arrives in EBX and stays
            "ecx": tail,
            "edx": x_word if claim == "edx_not_the_x_word" else x_word & 0xFFFF,
            "esi": KEEP_ESI, "edi": KEEP_EDI, "ebp": KEEP_EBP}
    esp = entry_stack() + (8 if claim == "stack_words_wrong" else ENTRY_ARGS)
    return events, kept, esp


CLAIMS = (
    "type_read_at_offset_wrong",
    "type_gate_dropped",
    "static_type_three",
    "static_types_swapped",
    "path_offset_wrong",
    "static_x_offset_wrong",
    "static_y_offset_wrong",
    "null_path_gate_dropped",
    "get_x_call_dropped",
    "get_y_call_dropped",
    "get_x_answer_dropped",
    "get_y_answer_dropped",
    "x_and_y_swapped_getters",
    "x_argument_offset_wrong",
    "argument_not_zero_extended",
    "x_check_dropped",
    "y_check_dropped",
    "absolute_dropped",
    "compare_unsigned",
    "compare_off_by_one",
    "range_ignored",
    "check_order_swapped",
    "answers_swapped",
    "ecx_not_the_y_word",
    "edx_not_the_x_word",
    "stack_words_wrong",
    "esi_not_restored",
    "edi_not_restored",
)


class World:
    """The rig: the two position getters hooked, each call recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(GET_X, self.on_x, 1)
        machine.hook(GET_Y, self.on_y, 1)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_x(self, machine):
        """path_get_x(path): scripted, the real body raises on a null record."""
        self.events.append(("get_x", machine.arg(0)))
        return self.case.x_value

    def on_y(self, machine):
        """path_get_y(path): scripted, the real body raises on a null record."""
        self.events.append(("get_y", machine.arg(0)))
        return self.case.y_value


def show(events):
    return "[" + ", ".join(f"({name}, {value & MASK:#x})" for name, value in events) + "]"


def verify(machine, world, case, claim=None):
    """One real check against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_regs, want_esp = model(case, claim)
    answer = machine.call(FUNC, case.x_word, case.y_word, limit=CALL_LIMIT,
                          regs={"eax": case.unit, "ebx": case.rng & MASK,
                                "esi": KEEP_ESI, "edi": KEEP_EDI, "ebp": KEEP_EBP})
    mu = machine.mu
    diffs = []
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    for name, register, wanted in (("EAX", UC_X86_REG_EAX, want_regs["eax"]),
                                   ("EBX", UC_X86_REG_EBX, want_regs["ebx"]),
                                   ("ECX", UC_X86_REG_ECX, want_regs["ecx"]),
                                   ("EDX", UC_X86_REG_EDX, want_regs["edx"]),
                                   ("ESI", UC_X86_REG_ESI, want_regs["esi"]),
                                   ("EDI", UC_X86_REG_EDI, want_regs["edi"]),
                                   ("EBP", UC_X86_REG_EBP, want_regs["ebp"])):
        left = mu.reg_read(register)
        if claim == name.lower() + "_not_restored":
            wanted = 0
        if left != wanted:
            diffs.append(f"{name} left at {left:#x}, the model wants {wanted:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if answer != want_regs["eax"]:
        diffs.append(f"the call returned {answer:#x}, the model wants {want_regs['eax']:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                          # a player, both gaps wide
        Case(machine, kind=2, sx=0x43),                         # an object, x on the range
        Case(machine, kind=4, sx=0x80000011),                   # type 4, a signed top bit
        Case(machine, kind=5, sx=0x11, x_word=0x100),           # type 5, a negative gap
        Case(machine, kind=3, x_value=0x11, y_value=0x200),     # type 3, y over the range
        Case(machine, path=False),                              # a unit with no record
        Case(machine, kind=2, rng=-1),                          # a negative range
        Case(machine, x_word=0x12345678, y_word=0x9abcdef0),    # words above the low half
        Case(machine, x_value=0x200, y_value=0x11),             # x over the range, y inside
        Case(machine, kind=6, rng=0xFFFF, x_value=0, y_value=0, x_word=0, y_word=0),
        Case(machine, kind=2, sx=0x11, sy=0x300),               # static, y over the range
    ]


def random_cases(rng, machine, count):
    """Checks with other types, ranges, subtiles and getter answers."""
    cases = []
    for _ in range(count):
        kind = rng.choice((0, 1, 2, 3, 4, 5, 6, 9))
        cases.append(Case(machine, kind=kind,
                          path=rng.randrange(8) != 0 or kind in STATIC_TYPES,
                          rng=rng.choice((0, 1, 0x32, 0x7FFF, -1, -0x32)),
                          sx=rng.choice((0, 0x11, 0x7FFF, -1, 0x80000011)),
                          sy=rng.choice((0, 0x22, 0x7FFF, -1, 0x80000011)),
                          x_word=rng.choice((0, 1, 0x11, 0xFFFF, 0x12345678)),
                          y_word=rng.choice((0, 1, 0x22, 0xFFFF, 0x9abcdef0)),
                          x_value=rng.choice((0, 0x11, 0x7FFF, -1)),
                          y_value=rng.choice((0, 0x22, 0x7FFF, -1))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"unit {case.unit:#x}, type {case.kind}, record {case.path:#x}, "
            f"range {case.rng & MASK:#x}, x {case.x_word:#x}, y {case.y_word:#x}")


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
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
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
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()