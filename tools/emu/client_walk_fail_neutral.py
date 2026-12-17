#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00460830 (client_walk_fail_neutral): the failed-walk neutral of the client's command paths.

    cd tools/emu && .venv/bin/python client_walk_fail_neutral.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x460830 0x4608c0`, 2026-12-17) is: the walk-fail
neutral collision.md "The client's command switch" names (`FUN_00460830(unit,
neutral mode, 1)` after a failed walk or ask, and the stamina-run failure at
collision.md "Stamina"), called from `client_run_stamina_stop` (`FUN_00463260`)
at 0x46337e and `client_unit_command` (`FUN_00461250`) at 0x4613e8. The unit
arrives in ESI, the mode in EDX and one stack word at `[EBP+8]`; the body
calls the mode setter `FUN_00480e70` (UNITMODE_SetAnimMode) with them, then a
clear stack word or a unit that is not the local player (`client_player_bno`
`FUN_00463de0` against `0x7a6a70`) ends it with the setter's answer or the
player pointer. For the player's own unit the word at `[unit]` picks the
source of the coordinates: types 2, 4 and 5 read the dwords at `+0xc` and
`+0x10` of `[unit+0x2c]` directly, the other types (signed, so a negative type
qualifies) take `path_get_x` / `path_get_y` (`0x6488c0` / `0x648900`, the
words at path `+2` / `+6`, zero-extended) when `[unit+0x2c]` is set and 0
otherwise. A zero x or y ends it with y in EAX; otherwise
`client_position_correction` `FUN_004804e0` (unit in ECX, x in EDX, the y and
three zeros on the stack, `RET 0x10`) answers. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x460830 0x4608c0 /tmp/d.txt

# gaps-runs: 00460830

The oracle hooks the mode setter and the position correction as recorders and
runs `client_player_bno` and the two path getters as game.exe's own code; the
player global, the unit's type word, its `+0x2c` pointer and the coordinate
block are set per case. Each case checks the ordered events, EAX, the seven
registers at the `RET` (ECX is the unit, except a direct-type gate that leaves
the `+0x2c` pointer there; EDX is the mode, except the correction path that leaves
the x; ESI is the unit; EBX/EDI/EBP are the entry values), ESP and EIP
== RET_MAGIC. Fixed cases cover a getter-type run into the correction, types 2, 4
and 5, the type-3 and type-6 boundaries, a signed-negative type, the clear
stack word, a foreign unit, both zero-coordinate gates, a null `+0x2c` on a
getter type, a subtile word with its high bit set and a direct-type gate;
random cases add other units, modes, types, coordinates and answers.
Twenty-seven planted bugs are checked:
the setter call dropped with its arguments swapped or its ECX zeroed, the
stack-word and the player-unit checks dropped or inverted, the type dispatch
forced to one side, the direct fields swapped, the getter reading path `+0` or
sign-extending, the null path giving 1, the two gates dropped or answering 0,
the direct gate's ECX taken as the unit, the position call dropped with its
ECX zeroed or its y word zeroed, EAX zeroed on the clear-word path and taken
as the setter's answer on the foreign-unit path or as y on the correction
path, EBX/ECX/ESI/EDI left wrong at the `RET`, EDX left as the mode on the
correction path and the `RET` word off.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "setter_dropped",
    "setter_args_swapped",
    "setter_ecx_zero",
    "arg_check_dropped",
    "player_check_inverted",
    "type_direct_forced",
    "type_getter_forced",
    "direct_fields_swapped",
    "getter_word_at_0",
    "getter_sign_extend",
    "null_path_one",
    "gate_x_dropped",
    "gate_y_dropped",
    "gate_eax_zero",
    "ecx_direct_gate_is_unit",
    "pos_dropped",
    "pos_ecx_zero",
    "pos_words_zero",
    "eax_early_zero",
    "eax_setter_on_player_mismatch",
    "eax_not_pos_answer",
    "edi_not_restored",
    "esi_clobbered",
    "ebx_clobbered",
    "ecx_at_ret_wrong",
    "edx_at_ret_wrong",
    "ret_word_wrong",
)

FUNC = 0x460830
NAME = "client_walk_fail_neutral"
MODE_SET = 0x480E70                      # UNITMODE_SetAnimMode, fastcall, plain RET
PLAYER_BNO = 0x463DE0                    # client_player_bno: EAX = [0x7a6a70], runs as-is
PATH_GET_X = 0x6488C0                    # path_get_x: the word at path +2, runs as-is
PATH_GET_Y = 0x648900                    # path_get_y: the word at path +6, runs as-is
POS_CORR = 0x4804E0                      # client_position_correction, RET 0x10
PLAYER = 0x7A6A70                        # the local player's unit pointer
TYPE_OFFSET = 0x0                        # the unit type word at [unit]
PTR_OFFSET = 0x2C                        # the coordinate block pointer at [unit+0x2c]
DIRECT_X = 0xC                           # direct types: x at block +0xc
DIRECT_Y = 0x10                          # direct types: y at block +0x10
PATH_X = 2                               # getter types: the subtile word at path +2
PATH_Y = 6                               # getter types: the subtile word at path +6
UNIT = emu.HEAP + 0x700000               # a rigged unit block
UNIT2 = emu.HEAP + 0x720000              # a second rigged unit block
PATH = emu.HEAP + 0x710000               # a rigged coordinate block
PLAYER_ALT = emu.HEAP + 0x740000         # a player value the unit does not have
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def _s16(v):
    v &= 0xFFFF
    return v - 0x10000 if v >= 0x8000 else v


def entry_stack():
    """The ESP machine.call starts the function at (before its argument words)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def incoming_of(seed):
    """The registers the entry sees beyond the convention's, distinctive per seed."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def is_direct(type_word):
    """The signed type test: 2, or above 3 and up to 5, reads the block's dwords."""
    s = _s32(type_word)
    return s == 2 or 3 < s <= 5


def simulate(case, claim=None):
    """The ordered events and the register picture a run should leave; a claim
    bends the model, the hooks keep recording reality."""
    reg = incoming_of(case.seed)
    direct = is_direct(case.type)
    if claim == "type_direct_forced":
        direct = True
    elif claim == "type_getter_forced":
        direct = False

    if case.path == 0:
        x = y = 0
        if claim == "null_path_one":
            x = y = 1
    elif direct:
        x, y = case.dx, case.dy
        if claim == "direct_fields_swapped":
            x, y = y, x
    else:
        x, y = case.wx, case.wy
        if claim == "getter_word_at_0":
            x = case.w0
        elif claim == "getter_sign_extend":
            x = _s16(case.wx)

    events = []
    if claim != "setter_dropped":
        if claim == "setter_args_swapped":
            events.append(("setter", case.mode, case.unit))
        elif claim == "setter_ecx_zero":
            events.append(("setter", 0, case.mode))
        else:
            events.append(("setter", case.unit, case.mode))

    def ends_with(eax, ecx):
        if claim == "ecx_at_ret_wrong":
            ecx = 0
        regs = {"eax": eax, "ebx": 0 if claim == "ebx_clobbered" else reg["ebx"],
                "ecx": ecx, "edx": case.mode,
                "esi": 0 if claim == "esi_clobbered" else case.unit,
                "edi": 0 if claim == "edi_not_restored" else reg["edi"],
                "ebp": reg["ebp"]}
        return events, regs

    if case.arg == 0 and claim != "arg_check_dropped":
        return ends_with(0 if claim == "eax_early_zero" else case.setter_answer,
                         case.unit)
    if case.unit != case.player and claim != "player_check_inverted":
        eax = case.player
        if claim == "eax_setter_on_player_mismatch":
            eax = case.setter_answer
        return ends_with(eax, case.unit)

    if (x == 0 and claim != "gate_x_dropped") or (y == 0 and claim != "gate_y_dropped"):
        ecx = case.path if direct else case.unit
        if claim == "ecx_direct_gate_is_unit":
            ecx = case.unit
        eax = 0 if claim == "gate_eax_zero" else _u32(y)
        return ends_with(eax, ecx)

    words = (0, 0, 0, 0) if claim == "pos_words_zero" else (_u32(y), 0, 0, 0)
    if claim != "pos_dropped":
        events.append(("pos", 0 if claim == "pos_ecx_zero" else case.unit,
                       _u32(x), *words))
    regs = {"eax": 0 if claim == "eax_not_pos_answer" else case.pos_answer,
            "ebx": 0 if claim == "ebx_clobbered" else reg["ebx"],
            "ecx": 0 if claim == "ecx_at_ret_wrong" else case.unit,
            "edx": case.mode if claim == "edx_at_ret_wrong" else _u32(x),
            "esi": 0 if claim == "esi_clobbered" else case.unit,
            "edi": 0 if claim == "edi_not_restored" else reg["edi"],
            "ebp": reg["ebp"]}
    return events, regs


class World:
    """The rig: the mode setter and the position correction hooked as recorders;
    the player global, the unit blocks and the coordinate block set per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(MODE_SET, self.on_setter, 0)
        machine.hook(POS_CORR, self.on_pos, 4)

    def reset(self, case):
        self.events = []
        self.case = case
        m = self.machine
        m.w32(PLAYER, case.player)
        m.w32(case.unit + TYPE_OFFSET, case.type)
        m.w32(case.unit + PTR_OFFSET, case.path)
        if case.path:
            m.mu.mem_write(case.path, struct.pack("<HH", case.w0, case.wx))
            m.mu.mem_write(case.path + 4, struct.pack("<HH", 0, case.wy))
            m.w32(case.path + DIRECT_X, case.dx)
            m.w32(case.path + DIRECT_Y, case.dy)

    def on_setter(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        self.events.append(("setter", cx, dx))
        return self.case.setter_answer

    def on_pos(self, m):
        cx = _u32(m.mu.reg_read(UC_X86_REG_ECX))
        dx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
        words = tuple(_u32(m.arg(i)) for i in range(4))
        self.events.append(("pos", cx, dx, *words))
        return self.case.pos_answer


class Case:
    """One call: the unit block, the mode, the stack word, the player global's
    value, the type word, the coordinate block and its fields, the two answers
    and the seed of the entry registers."""

    def __init__(self, unit, mode, arg, player, type_word, path, w0, wx, wy,
                 dx, dy, setter_answer, pos_answer, seed):
        self.unit = _u32(unit)
        self.mode = _u32(mode)
        self.arg = _u32(arg)
        self.player = _u32(player)
        self.type = _u32(type_word)
        self.path = _u32(path)
        self.w0 = _u32(w0) & 0xFFFF
        self.wx = _u32(wx) & 0xFFFF
        self.wy = _u32(wy) & 0xFFFF
        self.dx = _u32(dx)
        self.dy = _u32(dy)
        self.setter_answer = _u32(setter_answer)
        self.pos_answer = _u32(pos_answer)
        self.seed = seed


def show(events):
    return "[" + ", ".join("(" + ", ".join(v if isinstance(v, str) else f"{v:#x}"
                                           for v in event) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_regs = simulate(case, claim)
    diffs = []
    reg = incoming_of(case.seed)
    answer = machine.call(FUNC, case.arg, ecx=reg["ecx"], edx=case.mode,
                          regs={"eax": reg["eax"], "ebx": reg["ebx"],
                                "esi": case.unit, "edi": reg["edi"],
                                "ebp": reg["ebp"]},
                          limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_regs["eax"]:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_regs['eax']:#x}")
    for name, register in (("EBX", UC_X86_REG_EBX), ("ECX", UC_X86_REG_ECX),
                           ("EDX", UC_X86_REG_EDX), ("ESI", UC_X86_REG_ESI),
                           ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP)):
        got = mu.reg_read(register)
        want = _u32(want_regs[name.lower()])
        if got != want:
            diffs.append(f"{name} left at {got:#x}, the model wants {want:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(UNIT, 7, 1, UNIT, 0, PATH, 0x7777, 100, 200, 0x1111, 0x2222,
             0xAAAA0001, 0xBBBB0001, 11),        # a getter-type run into the correction
        Case(UNIT, 9, 1, UNIT, 2, PATH, 0x3333, 1, 2, 300, 400,
             0xAAAA0001, 0xBBBB0001, 12),                       # direct type 2
        Case(UNIT, 1, 1, UNIT, 4, PATH, 0x4444, 0x1234, 0x5678, 5, 6,
             0xCCCC0002, 0x62620002, 13),                       # direct type 4
        Case(UNIT, 0, 1, UNIT, 5, PATH, 0x5555, 7, 8, 9, 10,
             0xDDDD0003, 0x73730003, 14),                       # direct type 5
        Case(UNIT, 3, 1, UNIT, 3, PATH, 0x6666, 77, 88, 0x7777, 0x8888,
             0xAAAA0001, 0xBBBB0001, 15),                       # type 3 takes the getters
        Case(UNIT, 2, 1, UNIT, 6, PATH, 0x1111, 0x99, 0x88, 0x2222, 0x3333,
             0xCCCC0002, 0x62620002, 16),                       # type 6 takes the getters
        Case(UNIT, 5, 1, UNIT, 0x80000000, PATH, 0x2222, 0x99, 0x88, 0x4444, 0x5555,
             0xDDDD0003, 0x73730003, 17),                       # a signed-negative type
        Case(UNIT, 4, 0, UNIT, 0, PATH, 0x3333, 10, 20, 0x6666, 0x7777,
             0xCCCC0002, 0x62620002, 18),                       # the clear stack word
        Case(UNIT, 6, 1, PLAYER_ALT, 0, PATH, 0x4444, 50, 60, 0x8888, 0x9999,
             0xDDDD0003, 0x73730003, 19),                       # a foreign unit
        Case(UNIT, 8, 1, UNIT, 0, PATH, 0x5555, 0, 200, 0x1234, 0x5678,
             0xAAAA0001, 0xBBBB0001, 20),                       # the x gate
        Case(UNIT, 8, 1, UNIT, 1, PATH, 0x6666, 300, 0, 0x9999, 0xAAAA,
             0xCCCC0002, 0x62620002, 21),                       # the y gate
        Case(UNIT, 2, 1, UNIT, 1, 0, 0x7777, 0x11, 0x22, 0x33, 0x44,
             0xDDDD0003, 0x73730003, 22),                       # a null block on a getter type
        Case(UNIT, 10, 1, UNIT, 0, PATH, 0x1234, 0xFFFF, 1, 0x5678, 0x9ABC,
             0xAAAA0001, 0xBBBB0001, 23),                       # a subtile word with its high bit set
        Case(UNIT, 11, 1, UNIT, 2, PATH, 0x2345, 0x4321, 0x8765, 0, 300,
             0xCCCC0002, 0x62620002, 24),                       # a direct-type gate keeps the block in ECX
    ]


def random_cases(rng, count):
    """Other units, modes, stack words, players, types, blocks and answers."""
    cases = []
    for _ in range(count):
        unit = rng.choice((UNIT, UNIT2))
        type_word = rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 0xFFFF, 0x80000000,
                                rng.getrandbits(32)))
        path = rng.choice((PATH, PATH, PATH, 0))
        if path == 0 and is_direct(type_word):
            path = PATH                        # a direct type with a null block would fault
        cases.append(Case(unit,
                          rng.choice((0, 1, 2, 7, rng.getrandbits(32))),
                          rng.choice((0, 1, rng.getrandbits(32))),
                          rng.choice((unit, PLAYER_ALT, unit, rng.getrandbits(32) | 1)),
                          type_word, path,
                          rng.choice((0, 0x7777, rng.getrandbits(16))),
                          rng.choice((0, 1, 0x7FFF, 0x8000, 0xFFFF, rng.getrandbits(16))),
                          rng.choice((0, 1, 0x7FFF, 0x8000, 0xFFFF, rng.getrandbits(16))),
                          rng.getrandbits(32), rng.getrandbits(32),
                          rng.getrandbits(32), rng.getrandbits(32),
                          rng.getrandbits(24)))
    return cases[:count]


def describe(case):
    return (f"unit {case.unit:#x}, mode {case.mode}, arg {case.arg}, "
            f"player {case.player:#x}, type {_s32(case.type)}, path {case.path:#x}, "
            f"words ({case.w0:#x}, {case.wx:#x}, {case.wy:#x}), "
            f"fields ({case.dx:#x}, {case.dy:#x}), "
            f"setter {case.setter_answer:#x}, pos {case.pos_answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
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
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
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