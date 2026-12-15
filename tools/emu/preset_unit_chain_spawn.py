# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's preset-unit chain walk, FUN_00466820.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u preset_unit_chain_spawn.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00466820

collision.md:3585 reads it as the room's client-only preset spawner, and
critters.md:10 lists it after the server-side preset pass. The body takes the
room in ECX, asks `FUN_00619fd0` (which hands the room's +0x10 member to
`FUN_0066bfa0` and answers its result) for the first record, then walks the
answer through +0xc. Each record whose +0x1c bit 0 is set gets the room origin
first — `FUN_00619730(room, block)` copies the eight words at room+0x4c into the
20-byte block the body keeps at EBP-0x20 — and is then spawned with
`critter_make` (`FUN_00466730`): ECX = record +0x4, EDX = record +0x8 plus the
x start at block +0, the stack holding record +0x18 plus the y start at block
+4, then record +0x14 and finally record +0. The answer of the call is whatever
the last hooked call left in EAX; a plain `RET` cleans nothing.

The oracle builds the chain in the heap and hooks the three callees as recorders
and as the source of the origin words, so both the flagged and the unflagged
legs run. It checks the recorded calls in order, the answer, the stack the `RET`
leaves and the preserved EBX/ESI/EDI/EBP.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x466820
FIRST_PRESET = 0x619FD0                    # the room's first preset record, one stack word
ROOM_ORIGIN = 0x619730                     # copies room+0x4c into the block, two stack words
CRITTER_MAKE = 0x466730                    # critter_make, three stack words
NEXT_OFF = 0xC                             # the record's next link
FLAG_OFF = 0x1C                            # the record's flag word
BLOCK_SIZE = 0x20                          # SUB ESP,0x20
RECORD_SIZE = 0x20                         # what the rig allocates per record
ORIGIN_RET = 0x1234
SPAWN_RET = 0x5678
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Record:
    """One preset record: the five words the spawn reads and the flag word."""

    def __init__(self, code, kind, x, y, extra, flags):
        self.code = code                   # +0x00, the third stack word
        self.kind = kind                   # +0x04, ECX
        self.x = x                         # +0x08, the x base for EDX
        self.y = y                         # +0x18, the y base for the first stack word
        self.extra = extra                 # +0x14, the second stack word
        self.flags = flags                 # +0x1c, bit 0 gates the spawn
        self.addr = 0                      # where the rig puts it


class Case:
    """One call: the room in ECX and the chain the first-preset call answers."""

    def __init__(self, room, records):
        self.room = room
        self.records = records


class World:
    """The rig: the chain in the heap, the three callees as recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.head = 0
        machine.hook(FIRST_PRESET, self._first, 1)
        machine.hook(ROOM_ORIGIN, self._origin, 2)
        machine.hook(CRITTER_MAKE, self._spawn, 3)

    def build(self, case):
        """Write the chain into the heap and answer the head pointer."""
        self.head = 0
        for _index, record in enumerate(case.records):
            record.addr = self.machine.alloc(RECORD_SIZE)
        for index, record in enumerate(case.records):
            addr = record.addr
            self.machine.w32(addr + 0x00, record.code)
            self.machine.w32(addr + 0x04, record.kind)
            self.machine.w32(addr + 0x08, record.x)
            self.machine.w32(addr + NEXT_OFF, case.records[index + 1].addr
                             if index + 1 < len(case.records) else 0)
            self.machine.w32(addr + 0x14, record.extra)
            self.machine.w32(addr + 0x18, record.y)
            self.machine.w32(addr + FLAG_OFF, record.flags)
        if case.records:
            self.head = case.records[0].addr
        return self.head

    def _first(self, machine):
        self.events.append(("first", machine.arg(0) & 0xFFFFFFFF))
        return self.head

    def _origin(self, machine):
        room = machine.arg(0)
        block = machine.arg(1)
        self.events.append(("origin", room & 0xFFFFFFFF, block & 0xFFFFFFFF))
        machine.w32(block, x_start(self.case.room))
        machine.w32(block + 4, y_start(self.case.room))
        return ORIGIN_RET

    def _spawn(self, machine):
        self.events.append(("spawn", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF,
                            machine.arg(2) & 0xFFFFFFFF))
        return SPAWN_RET


def x_start(room):
    """What the rig's room origin call leaves at block +0."""
    return ((room + 0x11) * 2654435761 >> 16) & 0x3FF


def y_start(room):
    """What the rig's room origin call leaves at block +4."""
    return ((room * 3 + 0x29) * 40503 >> 8) & 0x3FF


def entry_stack():
    """The ESP machine.call starts FUN_00466820 at: the room in ECX, one return word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def block_pointer():
    """Where the body keeps the origin block: EBP - 0x20, EBP the frame after the push."""
    return entry_stack() - 4 - BLOCK_SIZE


def gates(record, claim):
    """The bit the walk tests on this record under the claim."""
    bit = (record.flags >> 8) & 1 if claim == "flag_bit_high" else record.flags & 1
    if claim == "flag_bit_test_inverted":
        bit ^= 1
    if claim == "flag_bit_ignored":
        bit = 1
    return bool(bit)


def model(case, claim=None):
    """(events, the answer) from the case and the rig's chain."""
    room = case.room
    records = list(case.records)
    if claim in ("chain_walk_stops_early", "chain_next_offset_wrong"):
        records = records[:1]              # a wrong link offset lands on the rig's zero word
    if claim == "null_head_spawns" and not records:
        records = [Record(0, 0, 0, 0, 0, 1)]      # the walk entering on a null head

    block = block_pointer()
    spawns = []
    for record in records:
        if not gates(record, claim):
            continue
        origin = ("origin", room, block)
        if claim == "origin_arguments_swapped":
            origin = ("origin", block, room)
        kind = record.kind
        if claim == "ecx_field_wrong":
            kind = record.x
        xbase, ybase = record.x, record.y
        if claim == "origin_slots_swapped":
            xbase, ybase = record.y, record.x
        dx = xbase + y_start(room) if claim == "origin_slots_swapped" else xbase + x_start(room)
        if claim == "x_start_not_applied":
            dx = xbase
        if claim == "x_start_from_second_word":
            dx = xbase + y_start(room)
        dy = ybase + x_start(room) if claim == "origin_slots_swapped" else ybase + y_start(room)
        if claim == "y_start_not_applied":
            dy = ybase
        second = record.flags if claim == "second_stack_word_from_flag_field" else record.extra
        first, third = record.code, second
        if claim == "stack_words_rotated":
            first, second, third = second, third, first
        spawns.append([origin, ("spawn", kind, dx & 0xFFFFFFFF, dy & 0xFFFFFFFF,
                                second & 0xFFFFFFFF, first & 0xFFFFFFFF)])
    if claim == "spawn_order_reversed":
        spawns.reverse()

    events = [("first", room)]
    if claim == "origin_called_once":
        events.append(("origin", room, block))
        events += [pair[1] for pair in spawns]
    else:
        for pair in spawns:
            events += pair
    head = case.records[0].addr if case.records else 0
    answer = SPAWN_RET if spawns else head
    return events, answer


CLAIMS = (
    "flag_bit_ignored",
    "flag_bit_test_inverted",
    "flag_bit_high",
    "chain_walk_stops_early",
    "chain_next_offset_wrong",
    "null_head_spawns",
    "spawn_order_reversed",
    "origin_called_once",
    "origin_arguments_swapped",
    "origin_slots_swapped",
    "x_start_not_applied",
    "x_start_from_second_word",
    "y_start_not_applied",
    "ecx_field_wrong",
    "second_stack_word_from_flag_field",
    "stack_words_rotated",
)


def chain(*specs):
    return [Record(*spec) for spec in specs]


def fixed_cases():
    """(name, Case): the shapes collision.md describes, then the legs one by one."""
    return [
        ("one_flagged_record", Case(0x6F1234, chain((0x11, 0x22, 0x33, 0x44, 0x55, 1)))),
        ("none_flagged", Case(0x6F1234, chain((0x11, 0x22, 0x33, 0x44, 0x55, 0)))),
        ("no_records_at_all", Case(0x6F1234, chain())),
        ("mixed_chain", Case(0x6F2000, chain((1, 2, 3, 4, 5, 1), (6, 7, 8, 9, 10, 0),
                                             (11, 12, 13, 14, 15, 1)))),
        ("head_unflagged_then_flagged", Case(0x6F3000, chain((1, 2, 3, 4, 5, 0),
                                                             (6, 7, 8, 9, 10, 1)))),
        ("high_bit_set_low_clear", Case(0x6F4000, chain((1, 2, 3, 4, 5, 0x100),
                                                        (6, 7, 8, 9, 10, 0x101)))),
        ("wrap_around", Case(0xFFFFFFF0, chain((0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF,
                                                0xFFFFFFFF, 0xFFFFFFFF, 1)))),
        ("zeroed_record_flagged", Case(0x6F5000, chain((0, 0, 0, 0, 0, 1)))),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        length = rng.randrange(0, 5)
        records = [Record(rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
                          rng.getrandbits(32), rng.getrandbits(32),
                          rng.getrandbits(16) | (rng.randrange(2) << 8))
                   for _ in range(length)]
        cases.append(("random", Case(rng.getrandbits(31) | 0x1000, records)))
    return cases


def describe(case):
    return (f"room={case.room:#x} records=" +
            " ".join(f"[{r.code:#x},{r.kind:#x},{r.x:#x},{r.extra:#x},{r.y:#x},"
                     f"flags={r.flags:#x}]" for r in case.records))


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.case = case
    world.events = []
    world.build(case)
    sp = entry_stack()
    want_events, want_answer = model(case, claim)
    answer = machine.call(ADDR, ecx=case.room, limit=CALL_LIMIT,
                          regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN, "ebp": EBP_IN})
    diffs = []
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the walk recorded {got}, the model wants "
                          f"{want_events}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, EDI_IN), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            diffs.append(f"register moved (wanted {want:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the preset-unit chain walk of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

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
    print(f"ok: {len(cases)} cases for FUN_00466820 preset_unit_chain_spawn")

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
            print(f"caught FUN_00466820.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()