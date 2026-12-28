# SPDX-License-Identifier: GPL-3.0-or-later
"""A click on one of the Party screen's four boxes in stock game.exe 1.14d.

    cd tools/emu && uv run python party_box_click.py
    uv run python party_box_click.py --mutation-check
    uv run python party_box_click.py --inc ../../tests/party_box_click_cases.inc

# gaps-runs: 0049b990 00479da0 00479de0 00479e20 00479fe0 00478740

Runs FUN_0049b990 (EAX the box: 1 hostile, 2 loot, 3 hear, 4 squelch; ECX the record) for every
relation we can hold toward the player, their level around 9, softcore and hardcore, in our party,
another one or none. The roster, the relation nodes and the packet builder FUN_00478740 run as stock;
the seven bytes it gives FUN_00478350 are the answer. Hooked: that send, the relation node allocator
0x40b380, the two redraws 0x479ab0 and 0x49a640, the ignore list's getter 0x611560 (its add and delete
are recorded, not run) and FUN_0044b7b0, the Battle.net chat a squelch is also told to (0: none).

Each case is checked against a model: the packet, our relation after, whether our own record left the
party and what the ignore list was told. `--mutation-check` breaks the model once per defect and wants
each one caught. The .inc: flag, our relation before, their level, the packet's type byte (0: nothing
sent) and its on byte; hardcore only, as the panel shows the loot box there alone.
"""
import argparse
import struct
import sys

import emu

HEAD, PLAYER, GAME = 0x7B_B5C0, 0x7A_6A70, 0x7A_0438
SELF, OTHER = 1, 0x0102_0304
BOXES = {8: 1, 1: 2, 2: 3, 4: 4}                          # relation flag -> FUN_0049b990's box
LEVELS = (0, 1, 8, 9, 10, 99, 0x8000, 0xFFFF)
PARTIES = ((0xFFFF, 0xFFFF), (3, 3), (3, 4), (3, 0xFFFF), (0xFFFF, 3))      # ours, theirs
MUTATIONS = ("type-is-flag", "squelch-type-4", "level-8", "level-10", "level-signed", "hostile-stays-shut",
             "on-is-masked", "always-on", "softcore-loot", "never-leaves", "leaves-any-party", "leaves-on-clear", "ignore-swapped")


def model(flag, ours, level, hardcore, parties, broken=None):
    """(packet or None, relation after, left our party, ignore-list call or None)."""
    if flag == 1 and not hardcore and broken != "softcore-loot":
        return None, ours, False, None
    word = level - 0x10000 if broken == "level-signed" and level & 0x8000 else level
    least = {"level-8": 8, "level-10": 10}.get(broken, 9)
    if flag == 8 and word < least and (not ours & 8 or broken == "hostile-stays-shut"):
        return None, ours, False, None
    after = ours | flag if broken == "always-on" else ours ^ flag
    kind = {1: 1, 2: 2, 4: 3, 8: 4}[flag]
    if broken == "type-is-flag":
        kind = flag
    if broken == "squelch-type-4" and flag == 4:
        kind = 4
    on = after & flag if broken == "on-is-masked" else int(after & flag != 0)
    mine, theirs = parties
    left = flag == 8 and (after & 8 != 0 or broken == "leaves-on-clear") and theirs != 0xFFFF \
        and (mine == theirs or broken == "leaves-any-party") and broken != "never-leaves"
    told = None
    if flag == 4:
        told = "add" if (after & 4 != 0) != (broken == "ignore-swapped") else "delete"
    return struct.pack("<BBBI", 0x5D, kind, on, OTHER), after, left, told


class Screen:
    """game.exe with a roster of two and the click's outward calls recorded."""

    def __init__(self):
        self.machine = machine = emu.Emu()
        from unicorn.x86_const import UC_X86_REG_EDI
        self.unit, self.game = machine.alloc(0x100), machine.alloc(0x400)
        self.records = [machine.alloc(0x84), machine.alloc(0x84)]
        self.cells = [machine.alloc(4), machine.alloc(4)]
        self.node = machine.alloc(12)
        self.sent, self.told = [], []
        machine.w32(self.unit + 0xC, SELF)
        machine.w32(PLAYER, self.unit)
        machine.w32(GAME, self.game)
        machine.w32(HEAD, self.records[0])
        for number, record in enumerate(self.records):
            machine.w32(record + 0x10, (SELF, OTHER)[number])
            machine.w32(record + 0x34, self.cells[number])
            machine.mu.mem_write(record + 0x66, (b"Me\0", b"Bo\0")[number])
        machine.w32(self.records[0] + 0x80, self.records[1])
        machine.hook(0x47_8350, lambda e: self.sent.append(e.read(e.arg(0), e.mu.reg_read(UC_X86_REG_EDI))) or 0, 1)
        machine.hook(0x40_B380, lambda e: self.node, 2)
        machine.stub(0, {0x47_9AB0: 0, 0x49_A640: 0, 0x44_B7B0: 0})
        slots, self.ignore_list = machine.alloc(8), machine.alloc(4)
        machine.w32(self.ignore_list, slots)
        for offset, name, address in ((0, "add", 0x61_0D60), (4, "delete", 0x61_0F90)):     # any two code addresses to hook
            machine.hook(address, lambda e, name=name: self.told.append((name, e.cstr(e.arg(0)))) or 0, 1)
            machine.w32(slots + offset, address)
        machine.hook(0x61_1560, lambda e: self.ignore_list, 0)

    def click(self, flag, ours, level, hardcore, parties):
        """What model() gives, from game.exe."""
        machine = self.machine
        self.sent.clear(), self.told.clear()
        machine.mu.mem_write(self.game + 0x1EF, bytes([4 * hardcore]))
        machine.w32(self.node, OTHER), machine.w32(self.node + 4, ours), machine.w32(self.node + 8, 0)
        machine.w32(self.cells[0], self.node if ours else 0)         # no relation yet: FUN_004dc320 makes the node
        machine.w32(self.cells[1], 0)
        for record, party in zip(self.records, parties, strict=True):
            machine.mu.mem_write(record + 0x20, struct.pack("<HH", level if record == self.records[1] else 99, party))
            machine.w32(record + 0x30, 0)
        answer = machine.call(0x49_B990, regs={"eax": BOXES[flag], "ecx": self.records[1]})
        after = machine.r32(self.node + 4) if machine.r32(self.cells[0]) else 0
        assert bool(answer) == (after & flag != 0) or not self.sent, "the answer is the box's new state"
        left = machine.r16(self.records[0] + 0x22) == 0xFFFF and machine.r32(self.records[0] + 0x30) == 1
        assert len(self.sent) <= 1 and len(self.told) <= 1 and all(name == "Bo" for _, name in self.told)
        return self.sent[0] if self.sent else None, after, left, self.told[0][0] if self.told else None


def cases():
    """Every input run."""
    return [(flag, ours, level, hardcore, parties) for flag in (1, 2, 4, 8) for ours in range(16)
            for level in LEVELS for hardcore in (0, 1) for parties in PARTIES]


def main():
    """Command line."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--mutation-check", action="store_true", help="want every deliberate model defect caught")
    parser.add_argument("--inc", help="write the C++ test's cases here")
    options = parser.parse_args()
    screen = Screen()
    answers = [(case, screen.click(*case)) for case in cases()]
    for case, answer in answers:
        if answer != model(*case):
            sys.exit(f"differs: {case}: game.exe {answer}, model {model(*case)}")
    print(f"ok: {len(answers)} box clicks as the model has them")
    if options.mutation_check:
        for name in MUTATIONS:
            if all(answer == model(*case, name) for case, answer in answers):
                sys.exit(f"NOT caught: {name}")
            print(f"caught: {name}")
    if options.inc:
        rows = [(flag, ours, level, *(answer[0][1:3] if answer[0] else (0, 0)))
                for (flag, ours, level, hardcore, parties), answer in answers if hardcore and parties == PARTIES[0]]
        with open(options.inc, "w", encoding="utf-8", newline="\n") as file:
            file.write("// Stock game.exe 1.14d; tools/emu/party_box_click.py --inc.\n// flag, ours, their level, 0x5d's type (0: nothing sent), on\n")
            file.writelines(f"    {{ {', '.join(map(str, row))} }},\n" for row in rows)
        print(f"{len(rows)} cases -> {options.inc}")


if __name__ == "__main__":
    main()
