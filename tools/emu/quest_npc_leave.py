# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005928c0 (Tristram Cain, class 0x92) and FUN_005890b0 (the frozen Anya, class 0x20f)
in stock game.exe 1.14d: what a quest does when it takes an NPC away.

    uv run python quest_npc_leave.py [--mutation-check]

Both are `ECX game, EDX unit, stack (one word), ret 4`, run by FUN_005537d0 over the monsters. A unit
that is null or of another class does nothing and answers 0. Otherwise the talker cell is read from the
unit (type 1, data +0x14, data +0x30) and FUN_00572dc0 (run for real) says whether anyone is listed:
  - someone listed: FUN_00573180(game, unit, callback, 0) with the callback FUN_00592880 / FUN_00589070
    and a zero flag; the unit is not removed, the quest record is not touched; answer 1;
  - no one: FUN_005a7e60(unit, 0 / 0xc, buf) and FUN_005a7c20(game, buf, 1) (the unit removed), then
    FUN_00543640(game, 4 / 0x21) and, when it answers a record, record +0x18 byte +0x61 / +0xe3 set; answer 1.
Callees other than FUN_00572dc0 are hooked and logged, not claimed. `--mutation-check` breaks the model
one defect at a time and requires each to fail. No MPQs are read.
"""
import random
import sys

import _monster_world as mw
from _monster_world import require

LEAVE_CAIN, LEAVE_ANYA = 0x5928C0, 0x5890B0
SPECS = {  # entry: (class, callback, packet word, quest id for FUN_00543640, byte offset in the record data)
    LEAVE_CAIN: (0x92, 0x592880, 0, 4, 0x61),
    LEAVE_ANYA: (0x20F, 0x589070, 0xC, 0x21, 0xE3),
}
MUTATIONS = ("remove-while-listed", "no-clear-when-listed", "callback-swapped", "flag-set", "class-ignored",
             "record-byte-wrong", "quest-id-wrong", "answer-0-when-listed", "null-unit-answers-1")
mutation = None


def mut(name):
    """True while the model carries this deliberate defect."""
    return mutation == name


def make_unit(world, rng, cls, listed):
    """A type-1 unit of class `cls` whose talker cell has a node with a talker when `listed`."""
    machine = world.m
    node = machine.alloc(12)
    world.put_words(node, [rng.choice((5, 9, 0x1234)) if listed else 0, rng.choice((0, 1, 2)), 0])
    cell = machine.alloc(4)
    machine.w32(cell, node)
    unit = machine.alloc(0x40)
    data = machine.alloc(0x80)
    machine.w32(data + 0x30, cell)
    machine.w32(unit, 1)
    machine.w32(unit + 4, cls)
    machine.w32(unit + 0x14, data)
    return unit


def check(world, rng, entry):
    """One call: a null unit, another class, a listed unit, an unlisted one, with and without a record."""
    cls, callback, packet, quest, offset = SPECS[entry]
    machine = world.m
    game = rng.randrange(1, 1 << 30)
    kind = rng.choice(("null", "other", "listed", "unlisted", "unlisted"))
    unit = 0 if kind == "null" else make_unit(world, rng, cls + (1 if kind == "other" else 0), kind == "listed")
    record_data = machine.alloc(0x200)
    record = machine.alloc(0x40)
    machine.w32(record + 0x18, record_data)
    has_record = rng.random() < 0.7
    world.script["record"] = record if has_record else 0
    got = world.run(entry, rng.randrange(1 << 30), ecx=game, edx=unit, nstack=1)
    want = []
    answer = 0
    writes = False
    if kind == "null":
        answer = 1 if mut("null-unit-answers-1") else 0
    elif kind == "other" and not mut("class-ignored"):
        answer = 0
    else:
        listed = kind == "listed"
        if mut("remove-while-listed"):
            listed = False
        if listed:
            answer = 0 if mut("answer-0-when-listed") else 1
            if not mut("no-clear-when-listed"):
                call_back = 0x589070 if (entry == LEAVE_CAIN and mut("callback-swapped")) else callback
                want.append(("clear", game, unit, call_back, 1 if mut("flag-set") else 0))
        else:
            answer = 1
            want.append(("unit-record", unit, packet))
            want.append(("remove", game, 1))
            want.append(("quest", game, quest + 1 if mut("quest-id-wrong") else quest))
            writes = has_record
    seen = world.log
    require(seen == want, f"{entry:#x} {kind}: log\n{seen}\n!=\n{want}")
    require(got == answer, f"{entry:#x} {kind}: answered {got}, want {answer}")
    wrote = machine.mu.mem_read(record_data + (offset + 1 if mut("record-byte-wrong") else offset), 1)[0]
    require(wrote == (1 if writes else 0), f"{entry:#x} {kind}: the record byte +{offset:#x} is {wrote}, want {int(writes)}")


def run_all():
    """Run every check on seeded random inputs; returns the case count."""
    rng = random.Random(0x5928C0)
    world = mw.World()
    machine = world.m
    world.script["record"] = 0

    def clear(current):
        """FUN_00573180: log its registers and stack (callback, flag)."""
        world.log.append(("clear", current.mu.reg_read(mw.REGISTERS["ecx"]), current.mu.reg_read(mw.REGISTERS["edx"]),
                          current.arg(0), current.arg(1)))
        return 0
    machine.hook(0x57_3180, clear, 2)
    machine.hook(0x5A_7E60, lambda c: world.log.append(("unit-record", c.arg(0), c.arg(1))) or 0, 3)
    machine.hook(0x5A_7C20, lambda c: world.log.append(("remove", c.arg(0), c.arg(2))) or 0, 3)
    machine.hook(0x54_3640, lambda c: world.log.append(("quest", c.mu.reg_read(mw.REGISTERS["ecx"]),
                                                         c.mu.reg_read(mw.REGISTERS["edx"]))) or world.script["record"], 0)
    cases = 0
    for entry in SPECS:
        for _ in range(150):
            check(world, rng, entry)
            cases += 1
    return cases


def main():
    """Command line entry. A mutation check first runs the unmutated model, outside the shared driver's
    handler, so an unsupported game.exe (World raising Mismatch) or a baseline mismatch fails instead of
    counting as a caught mutation."""
    if "--mutation-check" in sys.argv[1:]:
        run_all()
    mw.drive(__doc__, sys.modules[__name__], run_all, "NPC leave cases")


if __name__ == "__main__":
    main()
