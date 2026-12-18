# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005429b0 (check_dead_monster_at_coords) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python check_dead_monster_at_coords.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005429b0

FUN_005429b0 (0x5429b0..0x542ab6, the gaps row records 263 bytes; ECX game, EDX
room, stack x, y, class, `RET 0xc`, the answer in EAX) answers whether a dead
monster of one class lies at a point. A null game, a null room or a zero x or y
raises the internal error with the lines 0x6da / 0x6db / 0x6dc through the trio
FUN_00408090 (takes the pushed line), FUN_00408a60 (the word 0x6cc837, the
answer and the line) and FUN_00681e09(-1), runtime-support.md "The internal-error
path". The act comes from the *argument* room: FUN_0061a1b0 (room_level_id,
names.tsv) and FUN_006427f0 (level_act_index, names.tsv) over the room's level
id, the act in AL zero-extended into EDI. Then

    cell = FUN_00463740(room, x, y)     # ECX the room, EDX the x, y on the stack
    if cell == 0:
        room2 = FUN_00619da0(game, [game + 0xbc + act*4], x, y)   # the act search
        cell = room2
    if cell != 0:
        head = [cell + 0x74]
        walk head: [u] == 1 and [u+4] == class -> FUN_005541b0(u) (the dead
        test, combat.md:126) nonzero answers 1; next at [u + 0xe8]

    node = FUN_00541d20(game, act, y, create=0) with x in EBX (inactive_node_find_or_add,
    names.tsv)
    if node == 0 or [node + 0xc] == 0: answer 0
    walk the record chain: [r+8] == class and the byte at [r+0x18] with bit 4
    answers 1; next at [r + 0x58]; else 0

The oracle hooks the six callees with the conventions the repo already records
(collision.md:2033 for FUN_00463740's registers, names.tsv for the level and act
getters and FUN_00541d20, position_correction.py:197 for the act search's three
stack words, blood_golem.py:45 for the dead test's plain RET) and the assert trio
(the Fatal exception file_seek_checked.py raises). The chains themselves are
built in the emulator's heap, so the unit walk and the record walk run game.exe's
own code over them; the argument room is a word the hooks take and this function's
own code does not read through. The observable is the answer plus the ordered log
of the hooked calls. A mutant plants one wrong rule in the model; each is caught
when the run disagrees on a case. Checks game.exe only; d2d has no counterpart
here (not ported; the caller's port reads the answer as its catapult_gone input,
monster-ai.md:1266).
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x5429B0
NAME = "check_dead_monster_at_coords"
CELL_FIND = 0x463740          # FUN_00463740(room, x, y): ECX the room, EDX the x, y on the stack, RET 4
ROOM_LEVEL = 0x61A1B0         # FUN_0061a1b0 room_level_id (names.tsv): the room on the stack, RET 4
LEVEL_ACT = 0x6427F0          # FUN_006427f0 level_act_index (names.tsv): the level id on the stack, RET 4
ACT_ROOM_FIND = 0x619DA0      # FUN_00619da0 the act room search: ECX the game, three stack words, RET 0xc
DEAD_TEST = 0x5541B0          # FUN_005541b0 the dead test (combat.md:126): ECX the unit, plain RET
NODE_FIND = 0x541D20          # FUN_00541d20 inactive_node_find_or_add (names.tsv): stack game, act, y, create; x in EBX, RET 0x10
ASSERT = 0x408090             # the internal-error trio: takes the pushed line, answers a word
DIAGNOSTIC = 0x408A60         # the trio's diagnostic: the word, the answer and the line on the stack
EXIT = 0x681E09               # the trio's exit(-1)
WORD = 0x6CC837               # the diagnostic's word
LINE_GAME = 0x6DA             # the null-game line
LINE_ROOM = 0x6DB             # the null-room line
LINE_POINT = 0x6DC            # the zero x or y line
ASSERT_RETURN = 0xCAFEBABE    # what the assert hook answers; the diagnostic sees it pushed
UNIT_LIST = 0x74              # the cell / found room's unit chain head
UNIT_TYPE = 0x0               # the unit's first dword; 1 is the monster type
UNIT_KIND = 0x4               # the unit's class word, the class argument compares against
UNIT_NEXT = 0xE8              # the unit chain's next link
ACT_LISTS = 0xBC              # game + 0xbc + act * 4: the act's room-list word
NODE_RECORDS = 0xC            # the inactive node's record chain head
RECORD_KIND = 0x8             # the record's class word
RECORD_FLAGS = 0x18           # the record's flag byte; bit 4 marks the monster record
RECORD_NEXT = 0x58            # the record chain's next link
RECORD_FLAG_BIT = 0x4
ROOM_WORD = 0x01100000        # the argument room: the hooks take it, the code under test reads not through it
ACT_LIST_BASE = 0x01000000    # the room-list words the game block holds; only the hooked search takes them
LEVELS = {10: 0, 20: 1, 30: 2, 40: 3, 50: 4}   # the level ids a case gives and their acts
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (1 + 3)   # the return address plus x, y, class


class Fatal(Exception):
    """The exit(-1) the assert tail ends on."""


def act_of(level):
    """The act a level id maps to; an id outside the table answers 0, the getter's own fallback."""
    return LEVELS.get(level, 0)


def case(x=5, y=7, cls=3, level=20, game=True, room=True,
         cell=False, cell_units=(), act_room=False, act_room_units=(),
         node=False, records=()):
    """One input set: the point and class, and what the hooked callees answer."""
    return {"x": x, "y": y, "cls": cls, "level": level, "game": game, "room": room,
            "cell": cell, "cell_units": tuple(cell_units),
            "act_room": act_room, "act_room_units": tuple(act_room_units),
            "node": node, "records": tuple(records)}


def unit(unit_type, kind, dead):
    return {"type": unit_type, "kind": kind, "dead": dead}


def record(kind, flags):
    return {"kind": kind, "flags": flags}


def fixed_cases():
    """The fixed inputs; between them they drive each mutant to disagree."""
    return [
        # a null game: line 0x6da.
        case(game=False),
        # a null room: line 0x6db.
        case(room=False),
        # x zero: line 0x6dc.
        case(x=0),
        # y zero: line 0x6dc.
        case(y=0),
        # the cell holds no unit chain and the node lookup is null: 0.
        case(cell=True),
        # the cell's chain: a type-0 unit with a dead answer, a wrong-class unit with a
        # dead answer, a matching unit that is not dead, then a matching dead unit: 1.
        case(cell=True, node=True,
             cell_units=(unit(0, 3, 1), unit(1, 9, 1), unit(1, 3, 0), unit(1, 3, 1))),
        # the walk misses and the node's record matches: 1.
        case(cell=True, node=True, cell_units=(unit(1, 3, 0),), records=(record(3, 0x04),)),
        # no cell, the act search finds no room, the node lookup is null: 0.
        case(node=False),
        # no cell, the act search finds a room without a chain, its record matches: 1.
        case(act_room=True, node=True, records=(record(3, 0x24),)),
        # no cell, the act search's room holds a matching dead unit: 1, the node not queried.
        case(act_room=True, node=True, act_room_units=(unit(1, 3, 1),), records=(record(3, 0x04),)),
        # the level maps to act 2: the room-list word and the node call carry it: 1.
        case(level=30, act_room=True, node=True, records=(record(3, 0x04),)),
        # no cell, no act room, the node's record matches: 1.
        case(node=True, records=(record(3, 0x04),)),
        # the record chain: a kind match without the bit, a wrong-kind record with the bit,
        # then a kind match with the bit among others: 1.
        case(cell=True, node=True,
             records=(record(3, 0x00), record(9, 0x04), record(3, 0x24))),
        # the record's flag byte carries bit 3 but not bit 4: 0.
        case(cell=True, node=True, records=(record(3, 0x08),)),
        # the record's kind differs while its bit 4 is on: 0.
        case(cell=True, node=True, records=(record(9, 0x04),)),
        # the node holds no record chain: 0.
        case(cell=True, node=True),
        # the walk hits on the cell's own chain and the node query stays out: 1.
        case(cell=True, node=True, cell_units=(unit(1, 3, 1),), records=(record(3, 0x04),)),
        # the class argument is 0 and the level id sits outside the table (act 0): 1.
        case(cls=0, level=99, cell=True, cell_units=(unit(1, 0, 1),)),
    ]


OTHER_KINDS = (0, 1, 2, 9, 0x13)


def random_unit(rng, cls):
    kind = cls if rng.random() < 0.55 else rng.choice([k for k in OTHER_KINDS if k != cls] or OTHER_KINDS)
    return unit(rng.choice((1, 1, 1, 0, 2)), kind, int(rng.random() < 0.5))


def random_record(rng, cls):
    kind = cls if rng.random() < 0.55 else rng.choice([k for k in OTHER_KINDS if k != cls] or OTHER_KINDS)
    flags = 0
    if rng.random() < 0.60:
        flags |= RECORD_FLAG_BIT
    if rng.random() < 0.30:
        flags |= 0x08
    if rng.random() < 0.30:
        flags |= 0x20
    return record(kind, flags)


def random_case(rng):
    """A draw over the same fields: the point, the class, the chains and the node."""
    cls = rng.choice((0, 1, 3, 9, 0x13))
    def point():
        return rng.choice((0, rng.randrange(1, 41), -rng.randrange(1, 41))) & 0xFFFFFFFF
    return {"x": point(), "y": point(), "cls": cls,
            "level": rng.choice((*LEVELS, 99, 7)),
            "game": rng.random() < 0.97, "room": rng.random() < 0.97,
            "cell": rng.random() < 0.55,
            "cell_units": tuple(random_unit(rng, cls) for _ in range(rng.randrange(0, 5))),
            "act_room": rng.random() < 0.40,
            "act_room_units": tuple(random_unit(rng, cls) for _ in range(rng.randrange(0, 4))),
            "node": rng.random() < 0.55,
            "records": tuple(random_record(rng, cls) for _ in range(rng.randrange(0, 4)))}


def want(case, mutation=None):
    """What the function should do, from the case inputs and the disassembly only."""
    log = []

    def fatal(line):
        entries = log + [("assert", line), ("diag", WORD, ASSERT_RETURN, line), ("exit", 0xFFFFFFFF)]
        return {"result": None, "log": entries, "fatal": True}

    if not case["game"]:
        return fatal(LINE_GAME)
    if not case["room"]:
        return fatal(LINE_ROOM)
    x, y, cls = case["x"], case["y"], case["cls"]
    if x == 0 or y == 0:
        if mutation != "zero_point_not_fatal":
            return fatal(LINE_ROOM if mutation == "assert_line_mixup" else LINE_POINT)
    act = 0 if mutation == "act_index_dropped" else act_of(case["level"])
    if mutation != "cell_lookup_dropped":
        log.append(("cell", "room", x, y))
    cell = case["cell"] and mutation != "cell_lookup_dropped"
    log.append(("level", "room"))
    log.append(("act", case["level"]))
    if not cell:
        log.append(("actroom", "game", ACT_LIST_BASE + act * 0x1000, x, y))
        found = case["act_room"]
    else:
        found = True
    if cell:
        units, prefix = case["cell_units"], "cu"
    elif found:
        units, prefix = case["act_room_units"], "au"
    else:
        units, prefix = (), ""
    for index, item in enumerate(units):
        if mutation == "unit_walk_first_only" and index > 0:
            break
        matched = (item["type"] == 1 or mutation == "unit_type_check_dropped") and \
                  (item["kind"] == cls or mutation == "unit_class_check_dropped")
        if matched:
            log.append(("dead", prefix + str(index)))
            hit = item["dead"] == 0 if mutation == "dead_answer_inverted" else item["dead"] != 0
            if hit:
                return {"result": 1, "log": log, "fatal": False}
    if mutation == "phase_b_skipped":
        return {"result": 0, "log": log, "fatal": False}
    node_x, node_y = (y, x) if mutation == "node_xy_swapped" else (x, y)
    create = 1 if mutation == "create_flag_one" else 0
    log.append(("node", "game", act, node_x, node_y, create))
    records = case["records"] if case["node"] else ()
    if mutation == "record_walk_first_only" and records:
        records = records[:1]
    for item in records:
        bit = 0x8 if mutation == "record_bit_is_8" else RECORD_FLAG_BIT
        if (item["kind"] == cls or mutation == "record_class_check_dropped") and (item["flags"] & bit):
            return {"result": 1, "log": log, "fatal": False}
    return {"result": 1 if mutation == "zero_answer_is_one" else 0, "log": log, "fatal": False}


OBSERVABLES = ("result", "log", "fatal")

MUTATIONS = ("assert_line_mixup", "zero_point_not_fatal", "cell_lookup_dropped",
             "act_index_dropped", "unit_type_check_dropped", "unit_class_check_dropped",
             "dead_answer_inverted", "unit_walk_first_only", "phase_b_skipped",
             "create_flag_one", "node_xy_swapped", "record_bit_is_8",
             "record_class_check_dropped", "record_walk_first_only", "zero_answer_is_one")


class Rig:
    """One emulator; each case builds its blocks fresh and the callees answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.log = []
        self.dead = {}
        self.tokens = {}
        self.fatal_line = None
        self.game_addr = 0
        self.room = 0
        self.level = 0
        self.cell_addr = 0
        self.act_room_addr = 0
        self.node_addr = 0
        m = self.machine
        m.hook(CELL_FIND, self.on_cell, 1)
        m.hook(ROOM_LEVEL, self.on_level, 1)
        m.hook(LEVEL_ACT, self.on_act, 1)
        m.hook(ACT_ROOM_FIND, self.on_actroom, 3)
        m.hook(DEAD_TEST, self.on_dead, 0)
        m.hook(NODE_FIND, self.on_node, 4)
        m.hook(ASSERT, self.on_assert, 0)
        m.hook(DIAGNOSTIC, self.on_diag, 0)
        m.hook(EXIT, self.on_exit, 0)

    def on_cell(self, e):
        room = e.mu.reg_read(UC_X86_REG_ECX)
        x = e.mu.reg_read(UC_X86_REG_EDX)
        if room != self.room:
            sys.exit("the cell lookup does not take the case's room")
        self.log.append(("cell", "room", x, e.arg(0)))
        return self.cell_addr

    def on_level(self, e):
        if e.arg(0) != self.room:
            sys.exit("the level getter does not take the case's room")
        self.log.append(("level", "room"))
        return self.level

    def on_act(self, e):
        level = e.arg(0)
        self.log.append(("act", level))
        return act_of(level)

    def on_actroom(self, e):
        if e.mu.reg_read(UC_X86_REG_ECX) != self.game_addr:
            sys.exit("the act room search does not take the case's game")
        self.log.append(("actroom", "game", e.arg(0), e.arg(1), e.arg(2)))
        return self.act_room_addr

    def on_dead(self, e):
        block = e.mu.reg_read(UC_X86_REG_ECX)
        token = self.tokens.get(block)
        if token is None:
            sys.exit("the dead test takes a unit the case did not build")
        self.log.append(("dead", token))
        return self.dead[block]

    def on_node(self, e):
        if e.arg(0) != self.game_addr:
            sys.exit("the node lookup does not take the case's game")
        x = e.mu.reg_read(UC_X86_REG_EBX)
        self.log.append(("node", "game", e.arg(1), x, e.arg(2), e.arg(3)))
        return self.node_addr

    def on_assert(self, e):
        self.fatal_line = e.arg(0)
        self.log.append(("assert", self.fatal_line))
        return ASSERT_RETURN

    def on_diag(self, e):
        self.log.append(("diag", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_exit(self, e):
        self.log.append(("exit", e.arg(0)))
        raise Fatal()

    def build_units(self, m, items, prefix):
        """A unit chain in the heap; returns its head, 0 when the list is empty."""
        blocks = []
        for index, item in enumerate(items):
            block = m.alloc(0xF0)
            self.tokens[block] = prefix + str(index)
            m.w32(block + UNIT_TYPE, item["type"])
            m.w32(block + UNIT_KIND, item["kind"])
            self.dead[block] = item["dead"]
            blocks.append(block)
        for index, block in enumerate(blocks):
            m.w32(block + UNIT_NEXT, blocks[index + 1] if index + 1 < len(blocks) else 0)
        return blocks[0] if blocks else 0

    def build_records(self, m, items):
        """A record chain in the heap; returns its head, 0 when the list is empty."""
        blocks = []
        for index, item in enumerate(items):
            block = m.alloc(0x60)
            self.tokens[block] = "r" + str(index)
            m.w32(block + RECORD_KIND, item["kind"])
            m.mu.mem_write(block + RECORD_FLAGS, bytes([item["flags"] & 0xFF]))
            blocks.append(block)
        for index, block in enumerate(blocks):
            m.w32(block + RECORD_NEXT, blocks[index + 1] if index + 1 < len(blocks) else 0)
        return blocks[0] if blocks else 0

    def run(self, case):
        m = self.machine
        self.log = []
        self.dead = {}
        self.tokens = {}
        self.fatal_line = None
        game = 0
        if case["game"]:
            game = m.alloc(0xE0)
            self.tokens[game] = "game"
            for act in range(6):
                m.w32(game + ACT_LISTS + 4 * act, ACT_LIST_BASE + act * 0x1000)
        self.game_addr = game
        self.room = ROOM_WORD if case["room"] else 0
        self.level = case["level"]
        self.cell_addr = m.alloc(0x80) if case["cell"] else 0
        head = self.build_units(m, case["cell_units"], "cu")
        if self.cell_addr:
            m.w32(self.cell_addr + UNIT_LIST, head)
        self.act_room_addr = m.alloc(0x80) if case["act_room"] else 0
        head = self.build_units(m, case["act_room_units"], "au")
        if self.act_room_addr:
            m.w32(self.act_room_addr + UNIT_LIST, head)
        self.node_addr = m.alloc(0x20) if case["node"] else 0
        head = self.build_records(m, case["records"])
        if self.node_addr:
            m.w32(self.node_addr + NODE_RECORDS, head)
        try:
            eax = m.call(FUNC, case["x"], case["y"], case["cls"],
                         ecx=game, edx=self.room, limit=1_000_000)
        except Fatal:
            return {"result": None, "log": list(self.log), "fatal": True}
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        return {"result": eax, "log": list(self.log), "fatal": False, "eip": eip, "esp": esp}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        if got["fatal"] != expected["fatal"]:
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} fatal: "
                    f"got={got['fatal']!r} want={expected['fatal']!r}")
        if not got["fatal"] and (got["eip"], got["esp"]) != (emu.RET_MAGIC, ENTRY_ESP + 4 + 4 * 3):
            return (f"case {number} FUN_{FUNC:08x} inputs={case!r} did not return cleanly: "
                    f"eip={got['eip']:#x} esp={got['esp']:#x}")
        for key in OBSERVABLES:
            g = got[key]
            w = expected[key]
            if g != w:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: got={g!r} want={w!r}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()