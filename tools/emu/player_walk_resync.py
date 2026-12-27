# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_0054CC40 (player_walk_resync), the C->S 0x5f resync of a player.

    cd tools/emu && .venv/bin/python player_walk_resync.py --exe <game.exe> --mutation-check

# gaps-runs: 0054cc40

One stack argument (the game) plus incoming ECX/EAX (a point) and ESI (the
player unit); it returns with `ret 4` (net-packets.md "5f where I am": the
resync branch of handler FUN_0054cd50, after FUN_0054cb10). It puts the unit
at that point through the teleport FUN_00554ea0 with a trailing flag 1; when
that returns 0 it returns 0 and stops. Otherwise it stamps the player's ring
of five (FUN_00539360 then FUN_005393f0, net-join.md "A ring of five stamps"),
and when the ring is full and game + 0x6a is 0 it steps the unit's RNG at
unit + 0x20/+0x24 (seed * 0x6ac690c5 with the old high word folded in) and
draws seed % 100 over the table at 0x6e1064 -- (50, 1500), (25, 3000),
(25, 4500) -- instead of the default 0x7d frames. It then sets state 0x6c on
the unit for game + 0xa8 plus that many frames through a kind-2 stat list
(type/id from the unit, or 6/-1 when the unit is null), whose end routine is
LAB_0054cc30 (a pass-through that turns state 0x6c off) and which hangs on
the unit, and queues event 0xc at the same frame. Checked against game.exe
only; every callee is hooked, so the real teleport, list and queue code stay
out of scope and each helper's answer comes from this script.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "move_flag_zero",
    "move_args_swapped",
    "early_exit_ignored",
    "stamp_add_missing",
    "ring_full_skipped",
    "game_byte_ignored",
    "rng_high_word_dropped",
    "draw_from_old_seed",
    "table_scan_starts_at_one",
    "default_duration_wrong",
    "null_unit_ids_wrong",
    "end_routine_wrong",
)

FUNC = 0x54CC40                 # one stack argument, incoming ECX/EAX/ESI; ends in ret 4
NAME = "player_walk_resync"
MOVE = 0x554EA0                 # the teleport / put-a-unit-there; nstack 5
RING_ADD = 0x539360             # client_stamp_ring_add; fastcall ECX game, EDX unit
RING_FULL = 0x5393F0            # client_stamp_ring_full; fastcall, returns the scripted answer
SET_STATE = 0x639DB0            # state on/off; nstack 3
LIST_MAKE = 0x6251F0            # makes or finds a stat list; nstack 5
LIST_STATE = 0x6252D0           # sets the list's state word; nstack 2
LIST_END = 0x625CE0             # sets the list's end routine; nstack 2
LIST_LINK = 0x626E10            # hangs a list on a unit; nstack 3
QUEUE_EVENT = 0x5417D0          # queues an event; nstack 4

STATE_ID = 0x6C                 # the state this resync arms
LIST_KIND = 2                   # the stat-list kind it makes
END_ROUTINE = 0x54CC30          # LAB_0054cc30: turns state 0x6c off through SET_STATE
EVENT_ID = 0xC                  # the event queued at the expiry frame
DEFAULT_DURATION = 0x7D         # [ebp-4]'s default when no draw runs
TABLE_AT = 0x6E1064             # three (weight, value) pairs: (50, 1500), (25, 3000), (25, 4500)
TABLE = ((50, 1500), (25, 3000), (25, 4500))
RNG_MUL = 0x6AC690C5            # the unit RNG's multiplier
MASK = 0xFFFFFFFF

GAME_POOL_FIELD = 0x1C          # the game's allocation pool, passed to LIST_MAKE as-is
GAME_BYTE_FIELD = 0x6A          # the host byte: nonzero skips the draw even on a full ring
GAME_FRAME_FIELD = 0xA8         # the current frame; every expiry is built from it
UNIT_TYPE_FIELD = 0x0           # used for the list's type when the unit exists
UNIT_ID_FIELD = 0xC             # used for the list's id when the unit exists
UNIT_SEED_FIELDS = (0x20, 0x24)  # the unit RNG seed, low then high
NULL_TYPE = 6                   # what an absent unit contributes as the list's type
NULL_ID = -1                    # and as its id
LIST_TOKEN = 0xDEAC0000         # what LIST_MAKE answers; never dereferenced by this code


def base():
    """The stack top machine.call starts at; ret 4 lands back on it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: the game's fields, the unit and its seed, and the scripted answers."""

    def __init__(self, frame=1000, host_byte=0, unit=(0, 7), seed=(60, 0),
                 x=3, y=4, move_result=1, ring_full=0):
        self.frame = frame
        self.host_byte = host_byte
        self.unit = unit                  # (type, id) or None for no unit
        self.seed = seed                  # the unit RNG's low and high words
        self.x = x
        self.y = y
        self.move_result = move_result    # what the teleport answers
        self.ring_full = ring_full        # what client_stamp_ring_full answers
        self.game = 0
        self.unit_ptr = 0
        self.pool = 0

    def plant(self, machine):
        self.game = machine.alloc(0x100)
        self.pool = 0x51F3A7              # the value at game + 0x1c, an opaque pointer
        machine.w32(self.game + GAME_POOL_FIELD, self.pool)
        machine.mu.mem_write(self.game + GAME_BYTE_FIELD, bytes([self.host_byte & 0xFF]))
        machine.w32(self.game + GAME_FRAME_FIELD, self.frame)
        if self.unit is None:
            self.unit_ptr = 0
            return
        self.unit_ptr = machine.alloc(0x100)
        machine.w32(self.unit_ptr + UNIT_TYPE_FIELD, self.unit[0])
        machine.w32(self.unit_ptr + UNIT_ID_FIELD, self.unit[1] & MASK)
        for offset, word in zip(UNIT_SEED_FIELDS, self.seed):
            machine.w32(self.unit_ptr + offset, word)


class Rig:
    """Every helper answers from the script; each call is recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(MOVE, self.on_move, 5)
        machine.hook(RING_ADD, self.on_ring_add, 0)
        machine.hook(RING_FULL, self.on_ring_full, 0)
        machine.hook(SET_STATE, self.on_set_state, 3)
        machine.hook(LIST_MAKE, self.on_list_make, 5)
        machine.hook(LIST_STATE, self.on_list_state, 2)
        machine.hook(LIST_END, self.on_list_end, 2)
        machine.hook(LIST_LINK, self.on_list_link, 3)
        machine.hook(QUEUE_EVENT, self.on_queue, 4)

    def arm(self, case):
        self.case = case

    @staticmethod
    def stack_args(machine, count):
        return tuple(machine.arg(index) for index in range(count))

    def on_move(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("move", ecx, edx, *self.stack_args(machine, 5)))
        return self.case.move_result

    def on_ring_add(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("stamp_add", ecx, edx))
        return 0

    def on_ring_full(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("ring_full", ecx, edx))
        return self.case.ring_full

    def on_set_state(self, machine):
        self.events.append(("state", *self.stack_args(machine, 3)))
        return 0

    def on_list_make(self, machine):
        self.events.append(("list_make", *self.stack_args(machine, 5)))
        return LIST_TOKEN

    def on_list_state(self, machine):
        self.events.append(("list_state", *self.stack_args(machine, 2)))
        return 0

    def on_list_end(self, machine):
        self.events.append(("list_end", *self.stack_args(machine, 2)))
        return 0

    def on_list_link(self, machine):
        self.events.append(("list_link", *self.stack_args(machine, 3)))
        return 0

    def on_queue(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("queue", ecx, edx, *self.stack_args(machine, 4)))
        return 0


def plan(case, mutation=None):
    """The events and register/memory end state game.exe's own code produces; one bends per claim.

    Mirrors 0x54cc40..0x54cd40: the teleport's answer gates everything, the ring
    answer plus game + 0x6a gate the draw over 0x6e1064, and the list and the
    queued event carry game + 0xa8 plus the chosen duration.
    """
    events = []
    x_in, y_in = case.x, case.y
    if mutation == "move_args_swapped":
        x_in, y_in = y_in, x_in
    flag = 0 if mutation == "move_flag_zero" else 1
    events.append(("move", case.game, case.unit_ptr, 0, x_in, y_in, 0, flag))

    seed_lo, seed_hi = case.seed
    if case.move_result == 0 and mutation != "early_exit_ignored":
        return events, {"eax": 0, "seed": (seed_lo, seed_hi)}

    if mutation != "stamp_add_missing":
        events.append(("stamp_add", case.game, case.unit_ptr))
    full = 0 if mutation == "ring_full_skipped" else case.ring_full
    events.append(("ring_full", case.game, case.unit_ptr))

    duration = 0x64 if mutation == "default_duration_wrong" else DEFAULT_DURATION
    draws = full != 0 and (case.host_byte == 0 or mutation == "game_byte_ignored")
    if draws:
        product = seed_lo * RNG_MUL
        low, high = product & MASK, product >> 32
        folded = 0 if mutation == "rng_high_word_dropped" else seed_hi
        total = low + folded
        seed_lo = total & MASK
        seed_hi = (high + (1 if total > MASK else 0)) & MASK
        draw_seed = case.seed[0] if mutation == "draw_from_old_seed" else seed_lo
        draw = draw_seed % 100
        entries = TABLE[1:] if mutation == "table_scan_starts_at_one" else TABLE
        for weight, value in entries:
            if draw < weight:
                duration = value
                break
            draw -= weight

    expiry = (case.frame + duration) & MASK
    if case.unit is None:
        unit_type, unit_id = NULL_TYPE, NULL_ID
        if mutation == "null_unit_ids_wrong":
            unit_type = 5
    else:
        unit_type, unit_id = case.unit
    events.append(("state", case.unit_ptr, STATE_ID, 1))
    events.append(("list_make", case.pool, LIST_KIND, expiry, unit_type & MASK, unit_id & MASK))
    events.append(("list_state", LIST_TOKEN, STATE_ID))
    routine = END_ROUTINE + 4 if mutation == "end_routine_wrong" else END_ROUTINE
    events.append(("list_end", LIST_TOKEN, routine))
    events.append(("list_link", case.unit_ptr, LIST_TOKEN, 1))
    events.append(("queue", case.game, case.unit_ptr, EVENT_ID, expiry, 0, 0))
    return events, {"eax": 1, "seed": (seed_lo, seed_hi)}


def show(events):
    def word(value):
        if isinstance(value, int) and value < 0:
            return f"{value & MASK:#x}"
        return f"{value:#x}" if isinstance(value, int) else str(value)
    return "[" + ", ".join("(" + ", ".join(word(item) for item in event) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    rig.arm(case)
    want_events, want_end = plan(case, claim)
    eax = machine.call(FUNC, case.game, ecx=case.x,
                       regs={"eax": case.y, "esi": case.unit_ptr}, limit=400000)
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if eax != want_end["eax"]:
        diffs.append(f"EAX was {eax:#x}, the model wants {want_end['eax']:#x}")
    if case.unit is not None:
        got_seed = tuple(machine.r32(case.unit_ptr + offset) for offset in UNIT_SEED_FIELDS)
        if got_seed != want_end["seed"]:
            diffs.append(f"the seed words were {got_seed[0]:#x}/{got_seed[1]:#x}, "
                         f"the model wants {want_end['seed'][0]:#x}/{want_end['seed'][1]:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(frame=1000, host_byte=0),                          # a plain resync, 125 frames
        Case(frame=900, move_result=0),                         # the teleport refuses: nothing else runs
        Case(frame=800, seed=(52, 0), ring_full=1),             # full ring: draw 4 -> 1500 frames
        Case(frame=700, host_byte=1, seed=(59, 0), ring_full=1),  # the host byte skips the draw
        Case(frame=600, unit=None),                             # no unit: the list carries 6 / -1
        Case(frame=500, seed=(137, 0xDEADBEEF), ring_full=1),   # a high-word seed folds into the new one
    ]


def random_cases(rng, count):
    """Starting values of their own."""
    cases = []
    for _ in range(count):
        unit = None if rng.randrange(8) == 0 else (rng.randrange(6), rng.randrange(1 << 20))
        # a null unit reads the seed from absolute 0x20, which nothing maps here
        full = 0 if unit is None else rng.randrange(2)
        cases.append(Case(frame=rng.randrange(1 << 24), host_byte=rng.randrange(2), unit=unit,
                          seed=(rng.getrandbits(32), rng.getrandbits(32)),
                          x=rng.randrange(1 << 8), y=rng.randrange(1 << 8),
                          move_result=rng.randrange(2), ring_full=full))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    unit = "no unit" if case.unit is None else f"type {case.unit[0]} id {case.unit[1]}"
    return (f"frame {case.frame}, host byte {case.host_byte}, {unit}, "
            f"move {case.move_result}, ring full {case.ring_full}")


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