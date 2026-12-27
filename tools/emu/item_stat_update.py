# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004C1F30 (item_stat_update), the 0x3e item-stat packet handler.

    cd tools/emu && .venv/bin/python item_stat_update.py --exe <game.exe> --mutation-check

# gaps-runs: 004c1f30

Fastcall ECX an item id, EDX a flag byte, then three stack words (status,
value, param; RET 0xc): items.md "Remaining UNIT/Item.cpp routines" and
net-packets.md's 0x3e line. The located unit comes from client_unit_find
(0x463990) with type 4; a null unit returns at once. Status 0xcc (charged
skill) goes to FUN_004c1e40 with the param word shifted by [table+0xc6c]
and masked by [table+0xc70], the value masked to its low byte, and only
when client_player answers nonzero. Any other status applies the stat
through FUN_00627260 when the flag byte is exactly 1, then — player still
present — a second client_player's answer goes to equipment_check
(0x4c1350, EBX). Status 0x46 (quantity) with a positive value instead
clears item flags 4 and 0x4000 when each FLAG_TEST answers nonzero, via
FUN_006280d0. Checked against game.exe only; d2d's client-side item stat
handling has its own code.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "null_unit_continues",
    "cc_needs_player",
    "charged_value_mask_missing",
    "charged_shift_missing",
    "charged_c70_mask_missing",
    "set_stat_param_not_zero",
    "set_stat_never_called",
    "equip_check_gets_unit",
    "flag_block_needs_positive_value",
    "flag_order_swapped",
    "clear_flag_missing",
    "clear_flag_unconditional",
)

FUNC = 0x4C1F30
NAME = "item_stat_update"
CLIENT_UNIT_FIND = 0x463990      # (ECX id, EDX type), nstack 0: the located unit or 0
CLIENT_PLAYER = 0x463DD0         # no args: [0x7a6a70], the client's own player
SET_STAT = 0x627260              # (unit, status, value, 0), RET 0x10
CHARGED_SKILL = 0x4C1E40         # fastcall ECX unit, EDX the shifted param, two stack words
EQUIPMENT_CHECK = 0x4C1350       # EBX the unit, nstack 0
FLAG_TEST = 0x6280A0             # (unit, mask, line, file), RET 0x10: held flags of an item
CLEAR_FLAG = 0x6280D0            # (unit, mask, on), RET 0xc
TABLE_POINTER = 0x744304         # the game's data-table pointer word
SHIFT_OFF = 0xC6C                # [table+0xc6c]: a shift count byte
MASK_OFF = 0xC70                 # [table+0xc70]: the charged-skill value mask
ITEM_CPP_FILE = 0x6DAB78         # the ".\\UNIT\\Item.cpp" string the asserts read
LINE_MASK_4 = 0xA38              # Item.cpp's line for flag 4
LINE_MASK_0x4000 = 0xA3C         # ... and for 0x4000
CHARGED_STATUS = 0xCC
QUANTITY_STATUS = 0x46


def base():
    """The stack top machine.call starts at; the function's RET 0xc restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Case:
    """One run: a packet's stat fields and the client state they act on."""

    def __init__(self, unit_id=0x31, flags=1, status=0x52, value=0x77, param=0x2A,
                 unit_present=True, player_present=True, shift=3, mask_word=0x0FF0,
                 held_flags=0x4004):
        self.unit_id = unit_id & 0xFFFFFFFF
        self.flags = flags & 0xFF
        self.status = status & 0xFFFFFFFF
        self.value = value & 0xFFFFFFFF
        self.param = param & 0xFFFF           # the packet word at [ebp+0x10]
        self.unit_present = unit_present
        self.player_present = player_present
        self.shift = shift
        self.mask_word = mask_word
        self.held_flags = held_flags          # what FLAG_TEST reports as set
        self.unit_ptr = 0                     # planted by arm()
        self.player_ptr = 0

    def plant(self, machine):
        """The located pointers and the fake data table; sets the globals in play."""
        if self.unit_present:
            self.unit_ptr = machine.alloc(0x40)
        if self.player_present:
            self.player_ptr = machine.alloc(0x40)
        table = machine.alloc(0xD00)
        machine.w32(table + SHIFT_OFF, self.shift)
        machine.w32(table + MASK_OFF, self.mask_word)
        machine.w32(TABLE_POINTER, table)


def plan(case, mutation=None):
    """The call list game.exe's own code produces; one expectation bends per claim."""
    events = []
    unit = case.unit_ptr if case.unit_present else 0
    player = case.player_ptr if case.player_present else 0
    events.append(("find", case.unit_id, 4))
    if unit == 0 and mutation != "null_unit_continues":
        return events

    if case.status == CHARGED_STATUS:
        events.append(("player",))
        param = case.param
        shifted = (param >> case.shift) & 0xFFFFFFFF
        if mutation == "charged_shift_missing":
            shifted = param
        masked_value = case.value & 0xFF
        if mutation == "charged_value_mask_missing":
            masked_value = case.value
        value_mask = case.mask_word & param
        if mutation == "charged_c70_mask_missing":
            value_mask = param
        if player != 0 or mutation == "cc_needs_player":
            events.append(("charged", unit, shifted, value_mask, masked_value))
        return events

    if case.flags == 1:
        third = 3 if mutation == "set_stat_param_not_zero" else 0
        if mutation != "set_stat_never_called":
            events.append(("set_stat", unit, case.status, case.value, third))

    events.append(("player",))
    if player == 0:
        return events

    if case.status != QUANTITY_STATUS:
        events.append(("player",))                # the second lookup, its answer to EBX
        target = unit if mutation == "equip_check_gets_unit" else player
        events.append(("equip_check", target))
        return events

    order = [(4, LINE_MASK_4), (0x4000, LINE_MASK_0x4000)]   # the assembly's order
    if mutation == "flag_order_swapped":
        order = [(0x4000, LINE_MASK_0x4000), (4, LINE_MASK_4)]
    quantity = case.value - 0x100000000 if case.value >= 0x80000000 else case.value
    positive = quantity > 0 or mutation == "flag_block_needs_positive_value"
    if not positive:
        return events
    for flag, line in order:
        events.append(("flag_test", unit, flag, line, ITEM_CPP_FILE))
        held = case.held_flags & flag
        if (held != 0 and mutation != "clear_flag_missing") \
                or mutation == "clear_flag_unconditional":
            events.append(("clear_flag", unit, flag, 0))
    return events


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}"
                           for v in event[1:]]) + ")" for event in events) + "]"


class Rig:
    """Every callee recorded and answered; the answers come from the armed case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        machine.hook(CLIENT_UNIT_FIND, self.on_find, 0)
        machine.hook(CLIENT_PLAYER, self.on_player, 0)
        machine.hook(SET_STAT, self.on_set_stat, 4)
        machine.hook(CHARGED_SKILL, self.on_charged, 2)
        machine.hook(EQUIPMENT_CHECK, self.on_equip_check, 0)
        machine.hook(FLAG_TEST, self.on_flag_test, 4)
        machine.hook(CLEAR_FLAG, self.on_clear_flag, 3)

    def arm(self, case):
        self.case = case

    def on_find(self, machine):
        mu = machine.mu
        self.events.append(("find", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return self.case.unit_ptr if self.case.unit_present else 0

    def on_player(self, machine):
        self.events.append(("player",))
        return self.case.player_ptr if self.case.player_present else 0

    def on_set_stat(self, machine):
        self.events.append(("set_stat",) + tuple(machine.arg(i) for i in range(4)))
        return 0

    def on_charged(self, machine):
        mu = machine.mu
        self.events.append(("charged", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
        return 0

    def on_equip_check(self, machine):
        self.events.append(("equip_check", machine.mu.reg_read(UC_X86_REG_EBX)))
        return 0

    def on_flag_test(self, machine):
        self.events.append(("flag_test",) + tuple(machine.arg(i) for i in range(4)))
        return self.case.held_flags & machine.arg(1)

    def on_clear_flag(self, machine):
        self.events.append(("clear_flag",) + tuple(machine.arg(i) for i in range(3)))
        return 0


class CaseFailure(Exception):
    pass


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.arm(case)
    case.plant(machine)
    want_events = plan(case, claim)
    machine.call(FUNC, case.status, case.value, case.param, ecx=case.unit_id,
                 edx=case.flags, limit=200000)
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    mu = machine.mu
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                        # a plain stat with the flag set
        Case(status=CHARGED_STATUS, value=0x1AB, param=0xFFF8),   # the charged-skill encode
        Case(status=CHARGED_STATUS, value=5, player_present=False),  # no client player
        Case(flags=0, status=0x52),                    # the flag byte off: no stat apply
        Case(status=QUANTITY_STATUS, flags=0, value=3),           # clears flags 4 and 0x4000
        Case(status=QUANTITY_STATUS, value=0xFFFFFFFF),            # a quantity of -1: nothing
        Case(status=QUANTITY_STATUS, flags=0, value=2, held_flags=0),   # neither flag held
        Case(unit_present=False, status=0x52),         # the unit is not located: silent
    ]


def random_cases(rng, count):
    """Statuses, values and client states of their own."""
    cases = []
    for _ in range(count):
        status = rng.choice([QUANTITY_STATUS, CHARGED_STATUS, rng.randrange(0x100)])
        cases.append(Case(
            unit_id=rng.getrandbits(8), flags=rng.choice([0, 1, 2, 1]),
            status=status, value=rng.choice([rng.getrandbits(32), -1, 0, 0x7F, 0xFF]),
            param=rng.getrandbits(16), unit_present=rng.random() < 0.85,
            player_present=rng.random() < 0.85, shift=rng.randrange(8),
            mask_word=rng.getrandbits(16),
            held_flags=rng.choice([0, 4, 0x4000, 0x4004])))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    value = case.value - 0x100000000 if case.value >= 0x80000000 else case.value
    return (f"id {case.unit_id:#x}, flags {case.flags:#x}, status {case.status:#x}, "
            f"value {value}, param {case.param:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()