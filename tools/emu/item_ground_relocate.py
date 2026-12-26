# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004C43E0 (item_ground_relocate), the mode-4 ground-item packet.

    cd tools/emu && .venv/bin/python item_ground_relocate.py --exe <game.exe> --mutation-check

# gaps-runs: 004c43e0

EAX a parsed packet block and one stack word the packet struct (items.md's
remaining-routine table; FUN_004C45C0 dispatches mode 4 here): client_player
must answer, then the located unit comes from client_unit_find([[struct]+4],
type 4) — a miss returns silently. The block's +8 byte and +0x10 byte go to
FUN_004C1910 (the first on the stack), and the +0x10 byte lands in
FUN_00628280 stacked over the struct pointer's low byte replaced by it. The
player's +0x60 must be set (else the assert at line 0x963); the block's +4/+6
words go through the static x/y setters, a pickup check (0x629bb0 with 0xd)
gates FUN_004c0d20(0), and reinsertion (0x63b210) gates dropping the item
again — whose zero answer takes the assert at line 0x970. Then a mouse-move
refresh and FUN_004c2180 on the unit. Checked against game.exe only; d2d's
client moves items its own way.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "find_id_wrong_source",
    "player_null_continues",
    "set_body_arg_order",
    "carrier_word_clean",
    "inv_assert_line_wrong",
    "set_xy_swapped",
    "pickup_const_wrong",
    "update_applied_unconditionally",
    "recheck_gate_always",
    "recheck_args_wrong",
    "recheck_zero_continues",
    "finish_order_swapped",
)

FUNC = 0x4C43E0
NAME = "item_ground_relocate"
CLIENT_PLAYER = 0x463DD0         # no args: [0x7a6a70], the client's own player
CLIENT_UNIT_FIND = 0x463990      # (ECX id, EDX type), nstack 0: the located unit or 0
SET_BODY = 0x4C1910              # fastcall ECX unit, EDX 0, four stack words, RET 0x10
FLAG_BYTE = 0x628280             # (unit, the carrier word), RET 8: writes its low byte
STATIC_X = 0x620470              # (unit, coordinate word), RET 8
STATIC_Y = 0x6204C0              # (unit, coordinate word), RET 8
PICKUP_CHECK = 0x629BB0          # (unit, 0xd), RET 8: nonzero takes the update
UPDATE_APPLY = 0x4C0D20          # one stack word, RET 4
REINSERT = 0x63B210              # (inventory, unit, 2), RET 0xc: nonzero continues
POS_X_GET = 0x45ADF0             # ECX unit: the unit's x through its path, nstack 0
DROP_RECHECK = 0x63C4F0          # (inventory, unit, x), RET 0xc: zero asserts line 0x970
MOUSE_REFRESH = 0x453B00         # the WM_MOUSEMOVE broadcast, nstack 0
FINISH = 0x4C2180                # thiscall on the unit, plain RET
ASSERT_CALLER = 0x408090         # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60          # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09          # ends emulation for real via Fatal below
PLAYER_INV_AT = 0x60             # [player+0x60]: the inventory, asserted at line 0x963
ERROR_FILE = 0x6CC837            # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A       # what the assert hook hands back to the report


def base():
    """The stack top machine.call starts at; the function's RET 4 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


class Case:
    """One run: a packet block, its struct word and the answers each gate gives."""

    def __init__(self, unit_id=0x31, x_word=0x1234, y_word=0xABCD, body_byte=1,
                 flag_byte=0x35, player_present=True, inventory_present=True,
                 unit_found=True, pickup_answer=0, reinsert_answer=1, recheck_answer=1):
        self.unit_id = unit_id & 0xFFFFFFFF
        self.x_word = x_word & 0xFFFF
        self.y_word = y_word & 0xFFFF
        self.body_byte = body_byte & 0xFF
        self.flag_byte = flag_byte & 0xFF
        self.player_present = player_present
        self.inventory_present = inventory_present
        self.unit_found = unit_found
        self.pickup_answer = pickup_answer
        self.reinsert_answer = reinsert_answer
        self.recheck_answer = recheck_answer

    def plant(self, machine):
        """The block, the struct and the player; sets every word the code reads."""
        self.struct_ptr = machine.alloc(8)
        machine.w32(self.struct_ptr + 4, self.unit_id)
        self.block_ptr = machine.alloc(0x18)
        machine.mu.mem_write(self.block_ptr + 4, b"\0\0")
        machine.w32(self.block_ptr + 4, self.x_word)
        machine.w32(self.block_ptr + 6, self.y_word)
        machine.mu.mem_write(self.block_ptr + 8, bytes([self.body_byte]))
        machine.mu.mem_write(self.block_ptr + 0x10, bytes([self.flag_byte]))
        self.inventory_ptr = machine.alloc(0x20) if self.inventory_present else 0
        if self.player_present:
            self.player_ptr = machine.alloc(0x70)
            machine.w32(self.player_ptr + PLAYER_INV_AT,
                        self.inventory_ptr if self.inventory_present else 0)
        else:
            self.player_ptr = 0
        self.unit_ptr = machine.alloc(0x80) if self.unit_found else 0
        self.pos_x_value = 0x55AA          # what the x getter answers


class Rig:
    """Every callee recorded and answered; the triad hooks end a run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        machine.hook(CLIENT_PLAYER, self.on_player, 0)
        machine.hook(CLIENT_UNIT_FIND, self.on_find, 0)
        machine.hook(SET_BODY, self.on_set_body, 4)
        machine.hook(FLAG_BYTE, self.on_flag_byte, 2)
        machine.hook(STATIC_X, lambda m: self.record_two("set_x", m), 2)
        machine.hook(STATIC_Y, lambda m: self.record_two("set_y", m), 2)
        machine.hook(PICKUP_CHECK, self.on_pickup_check, 2)
        machine.hook(UPDATE_APPLY, self.on_update_apply, 1)
        machine.hook(REINSERT, self.on_reinsert, 3)
        machine.hook(POS_X_GET, self.on_pos_x_get, 0)
        machine.hook(DROP_RECHECK, self.on_recheck, 3)
        machine.hook(MOUSE_REFRESH, self.on_mouse_refresh, 0)
        machine.hook(FINISH, self.on_finish, 0)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def arm(self, case):
        self.case = case

    def record_two(self, name, machine):
        self.events.append((name, machine.arg(0), machine.arg(1)))
        return 0

    def record_n(self, name, machine, count):
        self.events.append((name,) + tuple(machine.arg(i) for i in range(count)))
        return 0

    def on_player(self, machine):
        self.events.append(("player",))
        return self.case.player_ptr

    def on_find(self, machine):
        mu = machine.mu
        self.events.append(("find", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return self.case.unit_ptr

    def on_set_body(self, machine):
        mu = machine.mu
        self.events.append(("set_body", mu.reg_read(UC_X86_REG_ECX),
                            mu.reg_read(UC_X86_REG_EDX))
                           + tuple(machine.arg(i) for i in range(4)))
        return 0

    def on_flag_byte(self, machine):
        self.record_two("flag_byte", machine)
        return 0

    def on_pickup_check(self, machine):
        self.record_two("pickup_check", machine)
        return self.case.pickup_answer & 0xFFFFFFFF

    def on_update_apply(self, machine):
        self.record_n("update_apply", machine, 1)
        return 0

    def on_reinsert(self, machine):
        self.record_n("reinsert", machine, 3)
        return self.case.reinsert_answer & 0xFFFFFFFF

    def on_recheck(self, machine):
        self.record_n("recheck", machine, 3)
        return self.case.recheck_answer & 0xFFFFFFFF

    def on_pos_x_get(self, machine):
        return self.case.pos_x_value

    def on_mouse_refresh(self, machine):
        self.events.append(("mouse_refresh",))
        return 0

    def on_finish(self, machine):
        self.events.append(("finish",))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                        # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


def triad(line):
    return [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    events = [("player",)]
    if not case.player_present and mutation != "player_null_continues":
        return events + triad(0x957)

    find_id = case.x_word & 0xFFFFFFFF if mutation == "find_id_wrong_source" \
        else case.unit_id                                 # the block's +4 word, not the struct's
    events.append(("find", find_id, 4))
    unit = case.unit_ptr
    if unit == 0:
        return events                                    # a miss returns, no triad

    carrier = (case.struct_ptr & 0xFFFFFF00) | case.flag_byte
    if mutation == "carrier_word_clean":
        carrier = case.flag_byte                         # a port losing the high bytes
    set_body = ("set_body", unit, 0, 0, 0, case.body_byte, 0)
    if mutation == "set_body_arg_order":
        set_body = ("set_body", unit, case.body_byte, 0, 0, 0, 0)
    events.append(set_body)
    events.append(("flag_byte", unit, carrier))

    inventory = case.inventory_ptr if case.inventory_present else 0
    if inventory == 0:
        line = 0x962 if mutation == "inv_assert_line_wrong" else 0x963
        return events + triad(line)

    x_word, y_word = case.x_word, case.y_word
    if mutation == "set_xy_swapped":
        x_word, y_word = y_word, x_word
    events.append(("set_x", unit, x_word))
    events.append(("set_y", unit, y_word))

    pickup_const = 0xE if mutation == "pickup_const_wrong" else 0xD
    events.append(("pickup_check", unit, pickup_const))
    if case.pickup_answer != 0 or mutation == "update_applied_unconditionally":
        events.append(("update_apply", 0))

    events.append(("reinsert", inventory, unit, 2))
    if case.reinsert_answer != 0 or mutation == "recheck_gate_always":
        recheck_x = y_word if mutation == "recheck_args_wrong" else case.pos_x_value
        events.append(("recheck", inventory, unit, recheck_x))
        if case.recheck_answer == 0 and mutation != "recheck_zero_continues":
            return events + triad(0x970)

    tail = [("mouse_refresh",), ("finish",)]
    if mutation == "finish_order_swapped":
        tail.reverse()
    return events + tail


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.arm(case)
    case.plant(machine)
    want_events = plan(case, claim)
    fatal_value = None
    try:
        machine.call(FUNC, case.struct_ptr, ecx=0, edx=0,
                     regs={"eax": case.block_ptr}, limit=200000)
    except Fatal as err:
        fatal_value = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if fatal_value is not None:
        if fatal_value != -1:
            diffs.append(f"the exit carried {fatal_value:#x}, the model wants -1")
    else:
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
        Case(),                                            # the happy path, no re-drop
        Case(player_present=False),                        # no client player: line 0x957
        Case(unit_found=False),                            # the unit is gone: silent
        Case(inventory_present=False),                     # no inventory: line 0x963
        Case(pickup_answer=1, reinsert_answer=0),          # applies the update, skips the recheck
        Case(recheck_answer=0),                            # the re-drop fails: line 0x970
    ]


def random_cases(rng, count):
    """Blocks and answers of their own."""
    cases = []
    for _ in range(count):
        cases.append(Case(
            unit_id=rng.getrandbits(32), x_word=rng.getrandbits(16),
            y_word=rng.getrandbits(16), body_byte=rng.randrange(8),
            flag_byte=rng.getrandbits(8),
            player_present=rng.random() < 0.9, inventory_present=rng.random() < 0.9,
            unit_found=rng.random() < 0.85, pickup_answer=rng.choice([0, 1, 2]),
            reinsert_answer=rng.choice([0, 1]), recheck_answer=rng.choice([0, 1])))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"id {case.unit_id:#x}, body {case.body_byte:#x}, flag {case.flag_byte:#x}, "
            f"unit {case.unit_found}, inv {case.inventory_present}")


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