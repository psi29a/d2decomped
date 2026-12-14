# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's room2 depth visit, FUN_0061b490.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u room_depth_visit.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0061b490

drlg.md:1548 and monsters.md:140 read it as one step of the near-list walk: the
room2 in EDI, the depth in BL. It first sends the room one depth deeper through
`FUN_0061b390` (ECX = [[room+0x58]+0x1b4]+0x478, EDX the room, one stack word
BL+1, `RET 4`), then compares the status byte at room+0x44 with the depth: when
the status reaches it, the counters at room+0xc (a u16 per depth) are scanned
from 0 to the depth, and while they are clear the callback the table at 0x744384
holds for that depth runs with ECX the room. Either way the counter at room+0xc
plus twice the depth goes up by one.

The oracle hooks the walk and the eight table entries as recorders and scripts
what both leave in EAX, and builds the room with its two-level pointer chain in
the heap. It checks the recorded calls in order, the answer, the counter the
visit leaves behind, the stack the plain `RET` takes and the preserved EBX/EDI.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x61B490
WALK = 0x61B390                          # the near-list walk, RET 4, one stack word
TABLE = 0x744384                         # the callbacks by depth, read 2026-12-14
CALLBACKS = (0x61B2C0, 0x61B2D0, 0x61BB10, 0x61B320,
             0x61B530, 0x61B540, 0x61B550, 0x61B560)
DEPTHS = len(CALLBACKS)
ROOM_SIZE = 0x80                         # the rig's room2, +0x58 the level pointer
COUNTERS_OFF = 0xC                       # a u16 per depth
STATUS_OFF = 0x44                        # the status byte (the rig writes the word)
LEVEL_OFF = 0x58
CHAIN_A = 0x1B4
CHAIN_B = 0x478
A_SIZE, B_SIZE = 0x1C0, 0x480
WALK_STACK = 1
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One visit: the depth, the status word, the counters and what the callees answer."""

    def __init__(self, depth, status, counters, level, walk_ret, callback_ret):
        self.depth = depth
        self.status = status                 # the word the rig writes at room+0x44
        self.counters = tuple(counters)
        self.level = level
        self.walk_ret = walk_ret
        self.callback_ret = callback_ret
        self.room = 0                        # where the rig puts the room


class World:
    """The rig: the room and its pointer chain, the walk and the callbacks as recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(WALK, self._walk, WALK_STACK)
        for depth, address in enumerate(CALLBACKS):
            machine.hook(address, self._callback(depth), 0)

    def build(self, case):
        """Write the room, its level chain and the counters, and answer the room pointer."""
        room = self.machine.alloc(ROOM_SIZE)
        case.room = room
        first = self.machine.alloc(A_SIZE)
        second = self.machine.alloc(B_SIZE)
        self.machine.w32(room + LEVEL_OFF, first)
        self.machine.w32(first + CHAIN_A, second)
        self.machine.w32(second + CHAIN_B, case.level)
        self.machine.w32(room + STATUS_OFF, case.status)
        for index, value in enumerate(case.counters):
            self.machine.w32(room + COUNTERS_OFF + 2 * index, value)
        return room

    def _walk(self, machine):
        self.events.append(("walk", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF))
        return self.case.walk_ret

    def _callback(self, depth):
        def hook(machine):
            self.events.append(("callback", depth,
                                machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
            return self.case.callback_ret
        return hook


def entry_stack():
    """The ESP machine.call starts FUN_0061b490 at: one return word, the room in EDI."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def scan(counters, start, stop):
    """The first counter in the range that is set, or None when the range is clear."""
    for index in range(start, stop):
        if counters[index]:
            return index
    return None


def model(case, claim=None):
    """(events, the answer, the counter slot the visit bumps) from the case alone."""
    depth = case.depth
    step = (depth + 1) & 0xFF
    if claim == "depth_argument_not_bumped":
        step = depth
    events = []
    if claim != "walk_skipped":
        level, room = case.level, case.room
        if claim == "walk_room_and_level_swapped":
            level, room = room, level
        events.append(("walk", level, room, step))

    status = case.status
    if claim == "status_read_as_a_word":
        reached = status >= depth
    elif claim == "status_test_dropped":
        reached = True
    elif claim == "status_test_inverted":
        reached = status < depth
    else:
        reached = (status & 0xFF) >= depth

    start = 1 if claim == "counter_scan_starts_at_one" else 0
    stop = depth + 1
    if claim == "counter_scan_excludes_the_depth":
        stop = depth
    hit = scan(case.counters, start, stop)
    if claim == "counter_test_inverted":
        fire = hit is not None
    else:
        fire = hit is None

    if not reached:
        answer = case.walk_ret
    elif fire:
        answer = case.walk_ret if claim == "answer_ignores_the_callback" else case.callback_ret
        if claim != "callback_not_called":
            tag = depth + 1 if claim == "callback_index_off_by_one" else depth
            events.append(("callback", tag, case.room))
        else:
            answer = depth + 1
    else:
        answer = hit

    if claim == "counter_not_incremented":
        slot = None
    elif claim == "counter_increment_at_the_wrong_slot":
        slot = max(0, depth - 1)
    else:
        slot = depth
    return events, answer, slot


CLAIMS = (
    "walk_skipped",
    "depth_argument_not_bumped",
    "walk_room_and_level_swapped",
    "status_test_dropped",
    "status_test_inverted",
    "status_read_as_a_word",
    "counter_scan_starts_at_one",
    "counter_scan_excludes_the_depth",
    "counter_test_inverted",
    "callback_not_called",
    "callback_index_off_by_one",
    "answer_ignores_the_callback",
    "counter_not_incremented",
    "counter_increment_at_the_wrong_slot",
)


def fixed_cases():
    """(name, Case): the depths drlg.md lists, then the legs one by one."""
    return [
        ("depth_zero_clear", Case(0, 0, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("depth_one_clear", Case(1, 1, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("depth_two_clear", Case(2, 2, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("depth_three_clear", Case(3, 3, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("status_below_the_depth", Case(2, 1, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("shallow_counter_set", Case(2, 2, (4, 0, 0, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("own_counter_set", Case(2, 2, (0, 0, 7, 0, 0, 0, 0, 0), 0x40000, 0x11, 0x22)),
        ("status_word_high_half", Case(1, 0x00000100, (0, 0, 0, 0, 0, 0, 0, 0), 0x40000,
                                       0x11, 0x22)),
        ("depth_seven", Case(7, 7, (0, 0, 0, 0, 0, 0, 0, 0), 0x41000, 0x11, 0x22)),
        ("counters_already_high", Case(3, 255, (0xFFFF, 1, 0, 0, 0, 0, 0, 0xFFFF), 0x42000,
                                       0x99, 0x88)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        counters = tuple(rng.choice((0, 0, 0, rng.getrandbits(16))) for _ in range(DEPTHS))
        cases.append(("random", Case(rng.randrange(DEPTHS), rng.getrandbits(32), counters,
                                     rng.getrandbits(31) | 0x1000, rng.getrandbits(16),
                                     rng.getrandbits(16))))
    return cases


def describe(case):
    return (f"depth={case.depth} status={case.status:#x} counters=" +
            ",".join(f"{c:#x}" for c in case.counters) +
            f" level={case.level:#x} walk={case.walk_ret:#x} callback={case.callback_ret:#x}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.case = case
    world.events = []
    room = world.build(case)
    sp = entry_stack()
    want_events, want_answer, want_slot = model(case, claim)
    ebx = (EBX_IN & ~0xFF) | case.depth        # the depth arrives in BL
    answer = machine.call(ADDR, ecx=room, limit=CALL_LIMIT,
                          regs={"ebx": ebx, "esi": ESI_IN, "edi": room, "ebp": EBP_IN})
    diffs = []
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the visit recorded {got}, the model wants "
                          f"{want_events}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    if want_slot is None:
        for index, before in enumerate(case.counters):
            after = machine.r32(room + COUNTERS_OFF + 2 * index) & 0xFFFF
            if after != before:
                diffs.append(f"counter {index} moved to {after:#x} from {before:#x}")
    else:
        before = case.counters[want_slot]
        after = machine.r32(room + COUNTERS_OFF + 2 * want_slot) & 0xFFFF
        if after != (before + 1) & 0xFFFF:
            diffs.append(f"counter {want_slot} left at {after:#x}, the model wants "
                         f"{(before + 1) & 0xFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, ebx), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, room), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            diffs.append(f"register moved (wanted {want:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the room2 depth visit of game.exe")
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
    print(f"ok: {len(cases)} cases for FUN_0061b490 room_depth_visit")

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
            print(f"caught FUN_0061b490.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()