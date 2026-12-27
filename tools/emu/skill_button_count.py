# SPDX-License-Identifier: GPL-3.0-or-later
"""The number on Throw's and Left Hand Throw's skill button: game.exe 1.14d's FUN_004a9690 with the hands' reads
(FUN_0063bef0, FUN_0063bde0), the item tests (FUN_00629bb0, FUN_0062ba80, FUN_006289f0) and the number's draw
FUN_004a9260 run for real, against a model.

Run: cd tools/emu && uv run python skill_button_count.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004a9690 FUN_004a9260 FUN_0063bef0 FUN_0063bde0 FUN_00629bb0 FUN_0062ba80 FUN_006289f0

Given: the skill (2 Throw, 4 Left Hand Throw, 0 Attack), each hand's item (made-up Items and ItemTypes rows: its type a
weapon, Throwable, Items stackable) and quantity (stat 0x46), and which hand holds the wielded one. Hooked: the inventory's body page FUN_0063add0, the stat read FUN_00625480, the icon's blit and
hotkey label, the cursor, the text's width FUN_00501820 (8 a letter) and the text's draw FUN_00502320, which logs the
text, its place and its colour.

`--dump` prints tests/skill_button_count_cases.inc for tests/game/test_skill_button.cpp: skill, right code, right
quantity, left code, left quantity, the wielded hand (0 none, 1 right, 2 left), the number drawn (0 none).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ITEM_ROW, TYPE_ROW, WEAPON = 0x1A8, 0xE4, 0x2D
KINDS = {                                                    # code: a weapon, its type's Throwable, stackable
    "jav": (True, True, True), "opl": (True, True, True), "one": (True, True, False), "bow": (True, False, True),
    "hax": (True, False, False), "arr": (False, False, True), "odd": (False, True, True), "buc": (False, False, False)}
CODES = ("", *KINDS)
X, Y = 117, 600
MUTATIONS = ("same_hand", "attack_too", "any_stack", "any_thrown", "any_type", "zero_drawn", "right_always")


def model(case, bug=None):
    """The number drawn, 0 for none."""
    skill, right, right_count, left, left_count, wielded = case
    if skill not in (2, 4) and bug != "attack_too":
        return 0
    hands = [(right, right_count), (left, left_count)]
    if skill == 2 or bug == "same_hand":
        code, count = hands[wielded - 1] if wielded else ("", 0)
    else:                                                     # the cell that isn't the wielded one's; both none: the left
        code, count = hands[1] if (wielded == 1 or (not right and not wielded)) and bug != "right_always" else hands[0]
    weapon, throws, stacks = KINDS.get(code, (False, False, False))
    if not (weapon or bug == "any_type") or not (throws or bug == "any_stack") or not (stacks or bug == "any_thrown"):
        return 0
    return count or (1 if bug == "zero_drawn" else 0)


class Rig:
    def __init__(self, exe):
        self.machine = machine = emu.Emu(str(exe))
        self.player, self.inventory = machine.alloc(0x100), machine.alloc(0x40)
        self.page, self.body, self.entry = machine.alloc(0x20), machine.alloc(0x40), machine.alloc(0x10)
        self.items = [machine.alloc(0x80), machine.alloc(0x80)]
        machine.w32(self.player + 0x60, self.inventory)
        machine.w32(self.inventory, 0x1020304)
        machine.w32(self.page + 0xC, self.body)
        tables, items, types, masks = machine.alloc(0x1000), machine.alloc(ITEM_ROW * 10), machine.alloc(TYPE_ROW * 0x40), machine.alloc(0x400)
        skills, looks = machine.alloc(0x23C * 8), machine.alloc(0x120)
        machine.w32(0x744304, tables)
        machine.w32(0x96CA58, len(KINDS))
        machine.w32(0x96CA5C, items)
        for offset, value in ((0xB98, skills), (0xBA0, 8), (0xB8C, looks), (0xB94, 1), (0xBF8, types), (0xBFC, 0x40), (0xC00, 2), (0xC04, masks)):
            machine.w32(tables + offset, value)
        self.rows = {code: index for index, code in enumerate(KINDS)}
        for index, (weapon, throws, stacks) in enumerate(KINDS.values()):
            kind = index + 1                                 # its own ItemTypes row
            machine.mu.mem_write(items + index * ITEM_ROW + 0x11E, kind.to_bytes(2, "little"))
            machine.mu.mem_write(items + index * ITEM_ROW + 0x132, bytes([stacks]))
            machine.mu.mem_write(types + kind * TYPE_ROW + 0x10, bytes([throws]))
            machine.w32(masks + 8 * kind + 4 * (WEAPON >> 5), 1 << (WEAPON & 31) if weapon else 0)

        def text(_):
            words = bytearray()
            at = machine.mu.reg_read(UC_X86_REG_ECX)
            while (pair := machine.read(at, 2)) != b"\0\0":
                words += pair
                at += 2
            return words.decode("utf-16-le")

        def draw(_):
            self.drawn.append((text(None), machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1), machine.arg(2)))
            return 0

        for address, answer, count in (
                (0x63ADD0, lambda _: self.page, 1), (0x625480, lambda _: self.quantity(machine.arg(0), machine.arg(1)), 3),
                (0x463DD0, lambda _: self.player, 0), (0x468730, lambda _: 0, 0), (0x468740, lambda _: 0, 0),
                (0x4F64B0, lambda _: 1, 6), (0x4A8ED0, lambda _: 0, 1), (0x4A9300, lambda _: 0, 1),
                (0x501820, lambda _: 8 * len(text(None)), 0), (0x502320, draw, 3)):
            machine.hook(address, answer, count)

    def quantity(self, item, stat):
        if stat != 0x46:
            raise SystemExit(f"FAIL stat {stat:#x} read")
        return self.counts[self.items.index(item)]

    def put(self, code, at, unit_id):
        self.machine.w32(at, 4)
        self.machine.w32(at + 4, self.rows[code])
        self.machine.w32(at + 0xC, unit_id)

    def run(self, case):
        skill, right, right_count, left, left_count, wielded = case
        machine, self.counts, self.drawn = self.machine, (right_count, left_count), []
        for index, (code, cell) in enumerate(((right, 4), (left, 5))):
            if code:
                self.put(code, self.items[index], 100 + index)
            machine.w32(self.body + 4 * cell, self.items[index] if code else 0)
        machine.w32(self.inventory + 0x1C, 99 + wielded if wielded else 0xFFFFFFFF)
        machine.w32(self.entry, skill)
        machine.call(0x4A9690, 0xFFFFFFFF, 0, 0, X, Y, 1, ecx=0, edx=self.entry, limit=200000)
        if not self.drawn:
            return 0
        (number, *place), = self.drawn
        if place != [X + 4, Y - 1, 3, 0]:
            raise SystemExit(f"FAIL {case}: drawn at {place}")
        return int(number)


def wieldable(right, left):
    """The hands that can hold the wielded weapon (0 none)."""
    return [0] + [hand for hand, code in ((1, right), (2, left)) if code and KINDS[code][0]]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=2000)
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--dump", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig, rng = Rig(exe), random.Random(args.seed)
    cases = [(skill, right, right_count, left, left_count, wielded)
             for skill in (2, 4) for right, left in (("jav", ""), ("", "jav"), ("jav", "jav"), ("jav", "hax"), ("hax", "jav"), ("opl", "buc"), ("bow", "arr"), ("one", "odd"), ("", ""))
             for right_count, left_count in ((0, 1), (1, 0), (80, 12)) for wielded in wieldable(right, left)]
    if args.dump:
        cases.append((0, "jav", 80, "", 0, 1))
        for skill, right, right_count, left, left_count, wielded in cases:
            case = (skill, right, right_count if right else 0, left, left_count if left else 0, wielded)
            print("{ %d, \"%s\", %d, \"%s\", %d, %d, %d }," % (*case, rig.run(case)))
        return
    for _ in range(args.count - len(cases)):
        right, left = rng.choice(CODES), rng.choice(CODES)
        cases.append((rng.choice((0, 2, 2, 4, 4)), right, rng.choice((0, 1, 9, 80, 511)), left, rng.choice((0, 1, 9, 80, 511)), rng.choice(wieldable(right, left))))
    runs = [rig.run(case) for case in cases]

    def difference(bug=None):
        return next((f"skill, right, its count, left, its count, wielded {case}: game.exe {got}, model {model(case, bug)}"
                     for case, got in zip(cases, runs) if got != model(case, bug)), None)

    if found := difference():
        raise SystemExit(f"FAIL {found}")
    print(f"ok: {len(runs)} buttons, {sum(got > 0 for got in runs)} with a number at x + 4, y - 1 in colour 3")
    if args.mutation_check:
        for bug in MUTATIONS:
            if not (caught := difference(bug)):
                raise SystemExit(f"FAIL mutation {bug} not caught")
            print(f"caught {bug}: {caught}")


if __name__ == "__main__":
    main()
