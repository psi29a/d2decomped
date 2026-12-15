# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's corpse take permission test, FUN_0057faf0.

Run: cd tools/emu; .venv/bin/python -u corpse_take_permitted.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0057faf0

The gate `player_take_corpse` (FUN_0057fb70, collision.md "Taking one's
corpse") runs before it touches the corpse. It takes the corpse in EAX and
the taker in ESI, both the caller's own registers, with the game pointer as
its one stack argument. Three guards come first, each one the internal
error path (`FUN_00408090` with its source line, `FUN_00408a60` with the
text at 0x6cc837 and that call site, then `FUN_00681e09(-1)`): a null
taker (line 0x38d), a null corpse (0x38e) and a taker whose first dword is
not zero (0x38f).

Then `FUN_0063d450` reads the owner id out of the record at corpse + 0x60.
When the taker's own owner id at + 0xc equals it the answer is 1 and no
further call runs. Otherwise `FUN_00552f60` (game, type 0, that owner id)
looks the unit up, and a unit found is handed to `FUN_0055b300` as self
with the taker as other and mask 1, the loot bit of party.md "The unit
relation list (server)"; the value that test answers is the answer. No unit
found answers 0.

Every callee is hooked and each records what it was handed, so the guard
lines, the record slot, the lookup triple and the relation triple are part
of what the cases pin. Fixed cases cover the owner match, a match and a
mismatch with the loot bit set and clear, a lookup that finds nothing, a
null record, a null game pointer, a relation answer with bits above the
mask and a negative one, and each of the three guards; 20 more are random.
`--mutation-check` plants defects in the model and requires each to be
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
ADDR = 0x57FAF0
ADDRESS_CALL = 0x408090                         # hands back its call site
ASSERT_MSG = 0x408A60                           # the internal error report
FATAL_EXIT = 0x681E09                           # exit, never returns
OWNER_ID = 0x63D450                             # the record's owner id
UNIT_FIND = 0x552F60                            # the unit a client id names
RELATION_TEST = 0x55B300                        # the relation flags test
ASSERT_TEXT = 0x6CC837                          # the report's text pointer
ASSERT_RESULT = 0xDEAD0057                      # what the hooked address call gives
LINE_TAKER = 0x38D                              # null taker
LINE_CORPSE = 0x38E                             # null corpse
LINE_HEAD = 0x38F                               # taker first dword not zero
SLOT = 0x60                                     # the corpse's owner record
NEIGHBOUR = 0x64                                # the dword after that slot
HEAD = 0x00                                     # the taker's first dword
OWNER = 0x0C                                    # the taker's owner id
NEAR = 0x10                                     # a dword after the owner id
MASK = 1                                        # the loot bit
MASK_OFF = 2                                    # a planted wrong bit
UNIT = 0x70                                     # the bytes of a unit
RECORD = 0x20                                   # the bytes of an owner record
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised by the hooked exit so a guard path ends the call."""


class Case:
    """One question: the two units, the game pointer and the three answers."""

    def __init__(self, machine, owner=0, taker_id=0, found=0, flags=0,
                 record=True, game=True, head=0, taker=True, corpse=True):
        self.owner = owner & 0xFFFFFFFF
        self.taker_id = taker_id & 0xFFFFFFFF
        self.found = found
        self.flags = flags & 0xFFFFFFFF
        self.head = head & 0xFFFFFFFF
        self.taker = machine.alloc(UNIT) if taker else 0
        self.corpse = machine.alloc(UNIT) if corpse else 0
        self.game = machine.alloc(8) if game else 0
        self.record = machine.alloc(RECORD)
        self.slot = self.record if record else 0
        self.corpse_after = machine.alloc(4)     # the dword the model plants at +0x64
        self.taker_after = self.taker_id + 1     # the dword the model plants at +0x10
        if self.taker:
            machine.w32(self.taker + HEAD, self.head)
            machine.w32(self.taker + OWNER, self.taker_id)
            machine.w32(self.taker + NEAR, self.taker_after)
        if self.corpse:
            machine.w32(self.corpse + SLOT, self.slot)
            machine.w32(self.corpse + NEIGHBOUR, self.corpse_after)


def entry_stack():
    """The ESP machine.call starts FUN_0057faf0 at: a return word and the game."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 8


def abort(line, claim):
    """The three guard events, and None for the value: the run does not return."""
    text = ASSERT_TEXT + 4 if claim == "report_text_wrong" else ASSERT_TEXT
    address = ASSERT_RESULT + 4 if claim == "report_address_wrong" else ASSERT_RESULT
    events = [("line", line), ("report", text, address)]
    if claim == "error_path_returns":
        return events, 0
    code = 0 if claim == "exit_code_wrong" else 0xFFFFFFFF
    events.append(("exit", code))
    return events, None


def model(case, claim=None):
    """The events game.exe should record, and the value it should leave in EAX."""
    if case.taker == 0:
        if claim != "taker_guard_dropped":
            line = LINE_CORPSE if claim == "line_taker_swapped" else LINE_TAKER
            return abort(line, claim)
    if case.corpse == 0:
        if claim != "corpse_guard_dropped":
            line = LINE_TAKER if claim == "line_corpse_swapped" else LINE_CORPSE
            return abort(line, claim)
    head = 0 if claim == "head_guard_dropped" else case.head
    if head:
        line = LINE_TAKER if claim == "line_head_swapped" else LINE_HEAD
        return abort(line, claim)
    slot = case.slot if claim != "slot_neighbour" else case.corpse_after
    events = [("owner", slot)]
    owner = case.owner
    taker_id = case.taker_after if claim == "taker_id_offset" else case.taker_id
    if taker_id == owner and claim != "match_branch_dropped":
        return events, 0 if claim == "match_value_zero" else 1
    game = case.taker if claim == "lookup_game_wrong" else case.game
    kind = 1 if claim == "lookup_type_wrong" else 0
    ident = taker_id if claim == "lookup_id_wrong" else owner
    events.append(("lookup", game, kind, ident))
    if case.found == 0 and claim != "lookup_result_dropped":
        return events, 0
    if claim == "relation_call_dropped":
        return events, 1
    if claim == "relation_operands_swapped":
        relation = (case.taker, case.found, MASK)
    else:
        relation = (case.found, case.taker, MASK)
    if claim == "relation_mask_wrong":
        relation = (relation[0], relation[1], MASK_OFF)
    events.append(("relation",) + relation)
    return events, 1 if claim == "relation_value_forced" else case.flags


class World:
    """The rig: the six callees, each recording what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ADDRESS_CALL, self.on_line, 0)
        machine.hook(ASSERT_MSG, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)
        machine.hook(OWNER_ID, self.on_owner, 1)
        machine.hook(UNIT_FIND, self.on_lookup, 1)
        machine.hook(RELATION_TEST, self.on_relation, 1)

    def reset(self, case):
        """Arm the rig with one case's answers."""
        self.events = []
        self.case = case

    def on_line(self, machine):
        self.events.append(("line", machine.arg(0)))
        return ASSERT_RESULT

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise Fatal()

    def on_owner(self, machine):
        self.events.append(("owner", machine.arg(0)))
        return self.case.owner

    def on_lookup(self, machine):
        self.events.append(("lookup", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.found

    def on_relation(self, machine):
        self.events.append(("relation", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.flags


def verify(machine, world, case, claim=None):
    """One real question against the model, or against a bent model when claimed."""
    world.reset(case)
    sp = entry_stack()
    events, want = model(case, claim)
    left_want = sp + 4 if claim == "stack_word_dropped" else sp + 8
    aborted = False
    got = 0
    try:
        got = machine.call(ADDR, case.game, limit=CALL_LIMIT,
                           regs={"eax": case.corpse, "esi": case.taker,
                                 "ebx": 0x42424242, "edi": 0x43434344})
    except Fatal:
        aborted = True
    diffs = []
    if world.events != events:
        diffs.append(f"the events were {world.events}, the model wants {events}")
    if (want is None) != aborted:
        diffs.append("the run aborted" if aborted else f"the run returned {got:#x}, the model aborts")
    if not aborted and got != want:
        diffs.append(f"EAX left at {got:#x}, the model wants {want:#x}")
    if not aborted:
        left = machine.mu.reg_read(UC_X86_REG_ESP)
        if left != left_want:
            diffs.append(f"ESP left at {left:#x}, the model wants {left_want:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        for register, wanted in ((UC_X86_REG_ESI, case.taker), (UC_X86_REG_EBX, 0x42424242),
                                 (UC_X86_REG_EDI, 0x43434344), (UC_X86_REG_EBP, 0)):
            if machine.mu.reg_read(register) != wanted:
                diffs.append(f"register {register:#x} moved (wanted {wanted:#x})")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "taker_guard_dropped",
    "corpse_guard_dropped",
    "head_guard_dropped",
    "line_taker_swapped",
    "line_corpse_swapped",
    "line_head_swapped",
    "report_text_wrong",
    "report_address_wrong",
    "exit_code_wrong",
    "error_path_returns",
    "slot_neighbour",
    "taker_id_offset",
    "match_branch_dropped",
    "match_value_zero",
    "lookup_game_wrong",
    "lookup_type_wrong",
    "lookup_id_wrong",
    "lookup_result_dropped",
    "relation_call_dropped",
    "relation_operands_swapped",
    "relation_mask_wrong",
    "relation_value_forced",
    "stack_word_dropped",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    found = machine.alloc(UNIT)
    other = machine.alloc(UNIT)
    return [
        Case(machine, owner=3, taker_id=3, flags=0x2A),                       # the owner match
        Case(machine, owner=3, taker_id=5, found=found, flags=1),             # loot granted
        Case(machine, owner=3, taker_id=5, found=found, flags=0),             # no loot
        Case(machine, owner=3, taker_id=5, found=0, flags=1),                 # no unit found
        Case(machine, owner=0xFFFFFFFF, taker_id=7, found=found, flags=1),    # no record
        Case(machine, owner=0xFFFFFFFF, taker_id=0xFFFFFFFF, flags=1),        # -1 matches -1
        Case(machine, owner=0, taker_id=0, found=other, flags=1),             # both zero
        Case(machine, owner=4, taker_id=9, found=found, flags=0x100),         # bits above the mask
        Case(machine, owner=4, taker_id=9, found=found, flags=0xFFFFFFFF),    # a negative answer
        Case(machine, owner=4, taker_id=9, found=found, flags=1, game=False), # a null game pointer
        Case(machine, owner=4, taker_id=9, found=found, flags=1, record=False),
        Case(machine, owner=4, taker_id=4, found=found, flags=1),             # a match past +0x10
        Case(machine, head=0x20202020, owner=4, taker_id=4),                  # the +0 guard
        Case(machine, taker=False, owner=4, taker_id=4),                      # a null taker
        Case(machine, corpse=False, owner=4, taker_id=4),                     # a null corpse
    ]


def random_cases(rng, machine, count):
    """Random questions: ids, answers and which guard fires."""
    cases = []
    for _ in range(count):
        pick = rng.randrange(20)
        if pick == 0:
            cases.append(Case(machine, taker=False, owner=rng.randrange(9)))
        elif pick == 1:
            cases.append(Case(machine, corpse=False, owner=rng.randrange(9)))
        elif pick == 2:
            cases.append(Case(machine, head=rng.choice((1, 0x80000000, 0x20202020)),
                              owner=rng.randrange(9)))
        else:
            cases.append(Case(machine,
                              owner=rng.choice((0, 1, 7, 0x7FFFFFFF, 0xFFFFFFFF)),
                              taker_id=rng.randrange(0x100000000),
                              found=rng.choice((0, machine.alloc(UNIT), machine.alloc(UNIT))),
                              flags=rng.randrange(0x100000000),
                              record=rng.random() < 0.8,
                              game=rng.random() < 0.9))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"owner {case.owner:#x}, taker id {case.taker_id:#x}, head {case.head:#x}, "
            f"found {case.found:#x}, flags {case.flags:#x}, slot {case.slot:#x}, "
            f"taker {case.taker:#x}, corpse {case.corpse:#x}")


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
    print(f"ok: {len(cases)} cases for FUN_0057faf0 corpse_take_permitted")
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
                raise SystemExit(f"UNCATCHED FUN_0057faf0.{claim}")
            print(f"caught FUN_0057faf0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()