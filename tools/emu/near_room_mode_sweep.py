# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's near-room mode sweep, FUN_004608c0.

Run: cd tools/emu; .venv/bin/python -u near_room_mode_sweep.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 004608c0

The sweep the client player unit init (FUN_00460bf0) and its free
(FUN_00460d50) end with: 111 bytes, no arguments, a plain RET. It takes the
client player (FUN_00463de0) and its room (FUN_004646a0), stops when either is
null, reads the room's near list through FUN_00619790 and then, for each near
room, walks the unit list at room + 0x74 through unit + 0xe8. A unit whose
type word at + 0 is 1 gets the state test FUN_00639df0(unit, 0x3f), and when
that passes, gfx_unit_mode_load (FUN_00470610) runs on it with EDX zero.

FUN_00619790 runs for real here: it copies room + 0 into the array and
room + 0x24 into the count and asserts a null room, so the offsets it reads
are part of what the cases pin. The rig hooks the two lookups, the state test
and the mode load, each recording what it was handed. Fixed cases cover an
empty near list, each type word, a state test that fails, a mixed chain, three
rooms, a null player, a null room and a room with no units; 20 more are
random. `--mutation-check` plants defects in the model and requires each to be
caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4608C0
PLAYER_QUERY = 0x463DE0                         # the client player, no arguments
ROOM_QUERY = 0x4646A0                           # the player's room, no arguments
NEAR_LIST = 0x619790                            # room to array and count, native
STATE_TEST = 0x639DF0                           # the state test, RET 8
MODE_LOAD = 0x470610                            # gfx_unit_mode_load
STATE = 0x3F                                    # the state index the sweep asks
STATE_OFF = 0x3E                                # a planted wrong index
KIND = 1                                        # the unit type the sweep keeps
KIND_OFF = 0                                    # a planted wrong type
HOME = 0x30                                     # the bytes of the player's room
HOME_ARRAY = 0x00                               # the near-list array word
HOME_COUNT = 0x24                               # the near-list count word
ROOM = 0x80                                     # the bytes of one near room
ROOM_HEAD = 0x74                                # a near room's unit list head
UNIT = 0xF0                                     # the bytes of one unit
UNIT_TYPE = 0x00                                # the unit's type word
UNIT_NEXT = 0xE8                                # the unit's next
PLAYER = 0x20                                   # the bytes of the fake player
KEPT = ((UC_X86_REG_EBX, 0x5150), (UC_X86_REG_ESI, 0x61626364),
        (UC_X86_REG_EDI, 0x71727374), (UC_X86_REG_EBP, 0x41424344))
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Unit:
    """One unit: the type word at + 0, the next at + 0xe8, and the test's answer."""

    def __init__(self, machine, kind=KIND, answer=1):
        self.address = machine.alloc(UNIT)
        self.kind = kind & 0xFFFFFFFF
        self.answer = answer & 0xFFFFFFFF


class Room:
    """One near room: the units on its list, head at + 0x74."""

    def __init__(self, machine, units):
        self.address = machine.alloc(ROOM)
        self.units = list(units)


class Case:
    """One sweep: the player, its room, the near list and the units on it."""

    def __init__(self, machine, home, rooms, player=None, room=None):
        self.home = home
        self.rooms = list(rooms)
        self.player = machine.alloc(PLAYER) if player is None else player
        self.room = home if room is None else room
        self.array = machine.alloc(4 * max(1, len(self.rooms)))


def entry_stack():
    """The ESP machine.call starts FUN_004608c0 at: a return word only."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def walk(rooms, claim):
    """The state and mode events of the rooms the model walks."""
    events = []
    for room in rooms:
        units = room.units
        if claim == "head_empty":
            units = []
        elif claim == "chain_first_only":
            units = units[:1]
        elif claim == "first_unit_skipped":
            units = units[1:]
        elif claim == "order_reversed":
            units = list(reversed(units))
        for unit in units:
            wanted = KIND_OFF if claim == "type_value_wrong" else KIND
            if claim == "type_test_dropped" or unit.kind == wanted:
                index = STATE_OFF if claim == "state_arg_wrong" else STATE
                events.append(("state", unit.address, index))
                if claim == "state_result_inverted":
                    fires = not unit.answer
                elif claim == "state_result_ignored":
                    fires = True
                else:
                    fires = bool(unit.answer)
                if fires and claim != "mode_dropped":
                    target = room.address if claim == "mode_unit_wrong" else unit.address
                    flag = 1 if claim == "mode_arg_wrong" else 0
                    events.append(("mode", target, flag))
    return events


def model(case, claim=None):
    """The events game.exe should record, from the case alone."""
    events = []
    if claim != "player_query_dropped":
        events.append(("player", case.player))
    has_player = case.player != 0 or claim == "player_check_dropped"
    if has_player:
        if claim != "room_query_dropped":
            events.append(("room", case.room))
        rooms = case.rooms
        if case.room == 0 and claim != "room_check_dropped":
            rooms = []
        if claim == "count_short":
            rooms = rooms[:-1]
        elif claim == "count_long":
            rooms = rooms + rooms[-1:]
        if claim != "walk_dropped":
            events += walk(rooms, claim)
    return events


CLAIMS = (
    "player_query_dropped",
    "room_query_dropped",
    "player_check_dropped",
    "room_check_dropped",
    "count_short",
    "count_long",
    "walk_dropped",
    "head_empty",
    "chain_first_only",
    "first_unit_skipped",
    "order_reversed",
    "type_test_dropped",
    "type_value_wrong",
    "state_arg_wrong",
    "state_result_inverted",
    "state_result_ignored",
    "mode_dropped",
    "mode_unit_wrong",
    "mode_arg_wrong",
)


def fixed_cases(machine):
    """Cases: an empty near list, each type, a failing test, a mixed chain, nulls."""
    home = machine.alloc(HOME)
    return [
        Case(machine, home, []),
        Case(machine, home, [Room(machine, [Unit(machine)])]),
        Case(machine, home, [Room(machine, [Unit(machine, kind=0)])]),
        Case(machine, home, [Room(machine, [Unit(machine, kind=3)])]),
        Case(machine, home, [Room(machine, [Unit(machine, answer=0)])]),
        Case(machine, home, [Room(machine, [Unit(machine, kind=0), Unit(machine),
                                            Unit(machine, kind=2),
                                            Unit(machine, kind=1, answer=0),
                                            Unit(machine, kind=5)])]),
        Case(machine, home, [Room(machine, [Unit(machine)]) for _ in range(3)]),
        Case(machine, home, [], player=0),
        Case(machine, home, [Room(machine, [Unit(machine)]) for _ in range(2)], room=0),
        Case(machine, home, [Room(machine, []), Room(machine, [Unit(machine)])]),
        Case(machine, home, [Room(machine, [Unit(machine) for _ in range(8)])]),
        Case(machine, home, [Room(machine, [Unit(machine, kind=k) for k in range(6)])]),
        Case(machine, home, [Room(machine, [Unit(machine, answer=k & 1) for k in range(6)])]),
    ]


def random_cases(rng, machine, count):
    cases = []
    for _ in range(count):
        rooms = [Room(machine, [Unit(machine, rng.choice((0, 1, 1, 2, 3, 5, rng.getrandbits(32))),
                                     answer=rng.choice((0, 1, rng.getrandbits(32))))
                                for _ in range(rng.randrange(0, 4))])
                 for _ in range(rng.randrange(0, 4))]
        player = 0 if rng.random() < 0.1 else None
        room = 0 if player is None and rng.random() < 0.1 else None
        cases.append(Case(machine, machine.alloc(HOME), rooms, player=player, room=room))
    return cases


def describe(case):
    rooms = "/".join(",".join(str(u.kind) for u in r.units) or "-" for r in case.rooms)
    return (f"player={case.player:#x} room={case.room:#x} home={case.home:#x} "
            f"array={case.array:#x} rooms=[{rooms}]")


class World:
    """The rig: the two lookups, the state test and the mode load."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.answers = {}
        machine.hook(PLAYER_QUERY, self.on_player, 0)
        machine.hook(ROOM_QUERY, self.on_room, 0)
        machine.hook(STATE_TEST, self.on_state, 2)
        machine.hook(MODE_LOAD, self.on_mode, 0)

    def reset(self, case):
        """Build the player's room, its near list and the units on it."""
        machine = self.machine
        self.events = []
        self.case = case
        self.answers = {u.address: u.answer for r in case.rooms for u in r.units}
        machine.w32(case.home + HOME_ARRAY, case.array)
        machine.w32(case.home + HOME_COUNT, len(case.rooms))
        for index, room in enumerate(case.rooms):
            machine.w32(case.array + 4 * index, room.address)
        for room in case.rooms:
            for index, unit in enumerate(room.units):
                machine.w32(unit.address + UNIT_TYPE, unit.kind)
                following = room.units[index + 1].address if index + 1 < len(room.units) else 0
                machine.w32(unit.address + UNIT_NEXT, following)
            machine.w32(room.address + ROOM_HEAD,
                         room.units[0].address if room.units else 0)

    def on_player(self, machine):
        self.events.append(("player", self.case.player))
        return self.case.player

    def on_room(self, machine):
        self.events.append(("room", self.case.room))
        return self.case.room

    def on_state(self, machine):
        unit = machine.arg(0)
        self.events.append(("state", unit, machine.arg(1)))
        return self.answers.get(unit, 0)

    def on_mode(self, machine):
        self.events.append(("mode", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0


def verify(machine, world, case, claim=None):
    """One real sweep against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events = model(case, claim)
    machine.call(ADDR, limit=CALL_LIMIT,
                 regs={"ebx": KEPT[0][1], "esi": KEPT[1][1],
                       "edi": KEPT[2][1], "ebp": KEPT[3][1]})
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want_value in KEPT:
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
    print(f"ok: {len(cases)} cases for FUN_004608c0 near_room_mode_sweep")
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
                raise SystemExit(f"UNCATCHED FUN_004608c0.{claim}")
            print(f"caught FUN_004608c0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()
