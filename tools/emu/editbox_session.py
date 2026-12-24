# SPDX-License-Identifier: GPL-3.0-or-later
"""The menus' edit box (Src/D2WinEditBox.cpp) as a whole, in stock game.exe 1.14d: whole typing sessions.

    cd tools/emu && uv run --no-sync python editbox_session.py check [sessions]   # the model below, every step
    cd tools/emu && uv run --no-sync python editbox_session.py inc [sessions]     # C++ rows for d2d's test

# gaps-runs: FUN_004feae0 FUN_004ff050 FUN_004ffbf0 FUN_004ffe10 FUN_004ff5a0 FUN_004fe7c0 FUN_004fe9f0 FUN_004fdd00
# gaps-runs: FUN_004fdcc0 FUN_004fdc70 FUN_004fe350 FUN_004fda80 FUN_004fdad0 FUN_004fdb00 FUN_004fdd50 FUN_004f91c0
# gaps-runs: FUN_00502550 FUN_00430590 FUN_005001d0 FUN_004f93c0

The box is built by FUN_004f93c0 from the exe's own menu records: 0xcc, a character's name (its filter FUN_00430590,
limit 16), and 0x10d, the TCP/IP address (no filter, limit 0x100). A session is random characters, keys, presses, drags,
releases and pastes; after each step the text, caret, view and selection must be the model's. Hooked: the font (widths
from WIDTHS, no font file), the clipboard, Shift and the clock. The model is what d2d ports, name for name
(components/rules/ui/edit_box.hpp).

A session ends where the caret or a selection end is past the text: Backspace, Delete and a new text leave an empty
selection (+0x54 == +0x58, from Shift + an arrow and back) where it was. A paste then goes in "there": in game.exe the
caret lands past the end and letters typed next are lost, or old text comes back. d2d clamps all three to the text.
"""
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

RECORDS, NAME, ADDRESS = 0x708D10, 0xCC, 0x10D
BUILD, SET_LIMIT, SET_FILTER, NAME_FILTER, SET_TEXT = 0x4F93C0, 0x4FDD50, 0x4FDAD0, 0x430590, 0x4FFE10
CHARACTER, KEY, MOUSE, RELEASE = 0x4FEAE0, 0x4FF050, 0x4FFBF0, 0x4FE350
KEY_STATE_IMPORT, TICK_COUNT_IMPORT = 0x6CC45C, 0x6CC260
BACK, END, HOME, LEFT, UP, RIGHT, DOWN, DELETE = 0x08, 0x23, 0x24, 0x25, 0x26, 0x27, 0x28, 0x2E
ALL, COPY, PASTE, CUT = 1, 3, 0x16, 0x18
WIDTHS = [7 + code * 5 % 11 for code in range(0x100)]          # made up: 7..17 pixels, '_' too


def width(units):
    return sum(WIDTHS[unit & 0xFF] for unit in units if unit != 10)


def printable(unit):                                             # FUN_00502550: the bitmap at 0x6dc9b8
    return 0x20 <= unit < 0x7F or unit in (0x91, 0x92) or 0xA0 <= unit < 0xFF


def name_allows(box, unit, caret):                               # FUN_00430590
    letter = 0x41 <= unit <= 0x5A or 0x61 <= unit <= 0x7A
    return letter or (unit in (0x2D, 0x5F) and caret != 0 and not {0x2D, 0x5F} & set(box.text))


class Box:
    """The model: d2d's EditBox."""

    def __init__(self, record, limit, allows):
        self.x, self.bottom, self.width, self.height, self.pad_x, self.pad_y = record
        self.limit, self.allows = limit, allows
        self.text, self.caret, self.anchor, self.end = [], 0, -1, 0
        self.first, self.last, self.held = 0, 0, False
        self.pressed_at, self.seen, self.clipboard = 0, False, []

    def state(self):
        return "".join(map(chr, self.text)), self.caret, self.anchor, self.end, self.first, self.last, self.held

    def selected(self):
        return self.anchor != -1 and self.anchor != self.end

    def clear_selection(self):
        self.anchor, self.end = -1, 0

    def select_all(self):
        self.anchor, self.end = 0, len(self.text)

    def erase_selection(self):
        low, high = sorted((self.anchor, self.end))
        self.text = self.text[:low] + self.text[high:]
        self.caret = min(low, len(self.text))
        self.clear_selection()

    def show_caret(self):                                        # FUN_004fe7c0
        room, bar, length = self.width - 2 * self.pad_x, width([0x5F]), len(self.text)
        at_end = self.caret == length
        if width(self.text) + (bar if at_end else 0) <= room:
            self.first, self.last = 0, length - 1
            return
        if at_end:
            room -= bar

        def span(first, last):
            return width(self.text[first:last + 1])

        def grow_last():
            self.last = self.first + 1
            while self.last < length and span(self.first, self.last) < room:
                self.last += 1
            self.last -= 1

        if self.caret > self.last:
            self.last, self.first = self.caret, self.caret - 1
            while self.first != 0 and span(self.first, self.last) < room:
                self.first -= 1
            self.first += 1
        elif self.caret <= self.first + 1:
            self.first = max(self.caret - 1, 0)
            grow_last()
        elif width(self.text[self.first:]) < room:
            self.last, self.first = length - 1, length - 2
            while self.first != 0 and width(self.text[self.first:]) < room:
                self.first -= 1
            self.first += 1
        else:
            grow_last()

    def set_text(self, units):                                   # FUN_004ffe10; the selection stays
        self.text = list(units)
        self.caret = len(units)
        self.show_caret()

    def character(self, unit):                                   # FUN_004feae0
        command = unit in (ALL, COPY, PASTE, CUT)
        if not command and (not printable(unit) or not self.allows(self, unit, self.caret)):
            return False
        if self.selected() and unit not in (ALL, COPY, CUT):
            self.erase_selection()                               # gone even when what follows is refused
        if unit == ALL:
            self.select_all()
        elif unit in (COPY, CUT):
            if self.selected():
                low, high = sorted((self.anchor, self.end))
                self.clipboard = self.text[low:high]
                if unit == CUT:
                    self.erase_selection()
        elif unit == PASTE:
            pasted = self.clipboard
            if len(self.text) + len(pasted) > self.limit - 1:
                return False
            if self.filtered and not all(printable(each) and self.allows(self, each, self.caret + index) for index, each in enumerate(pasted)):
                return False
            pasted = [each for each in pasted if each not in (0x0D, 0x0A)]
            at = self.caret if self.anchor == -1 else min(self.anchor, self.end)
            rest = self.caret if self.anchor == -1 else max(self.anchor, self.end)
            self.text = self.text[:at] + pasted + self.text[rest:]
            self.caret = at + len(pasted)
            self.clear_selection()
        else:
            if len(self.text) >= self.limit - 1:
                return False
            if len(self.text) < 0xFF:
                self.text.insert(self.caret, unit)
                self.caret += 1
                self.clear_selection()
        self.show_caret()
        return True

    def key(self, key, shift):                                   # FUN_004ff050, no line bit (+0x260 bit 3)
        erased = False
        if key in (BACK, DELETE):
            if self.selected():
                self.erase_selection()
                erased = True
        elif key in (END, HOME, LEFT, UP, RIGHT, DOWN):
            if not shift:
                self.clear_selection()
            elif self.anchor == -1:
                self.anchor = self.end = self.caret
        extend = shift and key in (END, HOME, LEFT, UP, RIGHT, DOWN)
        if key == BACK and not erased and self.caret > 0:
            self.caret -= 1
            del self.text[self.caret]
        elif key == DELETE and not erased and self.caret < len(self.text):
            del self.text[self.caret]
        elif key in (HOME, UP):
            self.caret = 0
        elif key in (END, DOWN):
            self.caret = len(self.text)
        elif key == LEFT:
            if self.caret == 0:
                extend = False
            self.caret = max(self.caret - 1, 0)
        elif key == RIGHT:
            if self.caret == len(self.text):
                extend = False
            self.caret = min(self.caret + 1, len(self.text))
        if extend:
            self.end = self.caret
        self.show_caret()
        return True

    def mouse(self, x, y, now, shift):                           # FUN_004ffbf0: a press, then each frame while held
        x -= self.x + self.pad_x
        y -= self.bottom - self.height
        inside = -self.pad_x <= x < self.width - self.pad_x and 0 < y < self.height
        twice = self.seen and now - self.pressed_at < 300
        self.seen, self.pressed_at = True, now
        if inside and not self.held and twice:
            self.select_all()
            return
        if self.held or inside:
            if self.held and not -self.pad_x <= x < self.width - self.pad_x:
                if x < 0:
                    self.caret = max(self.caret - 1, 0)
                else:
                    self.caret = min(self.caret + 1, len(self.text) - 1)
                self.show_caret()
            shown = self.text[self.first:]
            count = 1
            while width(shown[:count]) < x and count <= len(shown):
                count += 1
            before, self.caret = self.caret, self.first + count - 1
            if not shift and not self.held:
                self.clear_selection()
            else:
                if self.anchor == -1:
                    self.anchor = before
                self.end = self.caret
        self.held = True


class Rig:
    def __init__(self):
        machine = self.machine = emu.Emu()
        machine.crt_init()
        self.shift, self.clock = False, 1000
        machine.slots[machine.r32(KEY_STATE_IMPORT)] = ("GetKeyState", lambda e: (0x8001 if self.shift else 1, 1))
        machine.slots[machine.r32(TICK_COUNT_IMPORT)] = ("GetTickCount", lambda e: (self.clock, 0))
        self.copied = None
        self.clipboard = machine.alloc(0x400)
        machine.hook(0x502EF0, lambda e: 0, 0)
        machine.hook(0x5017D0, lambda e: self.measure(e.mu.reg_read(UC_X86_REG_EDX)), 0)
        machine.hook(0x501820, lambda e: self.measure(0x7FFFFFFF), 0)
        machine.hook(0x4FDB40, lambda e: self.clipboard, 0)
        machine.hook(0x4FDBB0, self.copy, 0)

    def measure(self, count):
        at, units = self.machine.mu.reg_read(UC_X86_REG_ECX), []
        count = count - (1 << 32) if count >> 31 else count
        while len(units) < count and (unit := self.machine.r16(at + 2 * len(units))):
            units.append(unit)
        return width(units)

    def copy(self, e):
        at, self.copied = e.mu.reg_read(UC_X86_REG_ECX), []
        while byte := e.read(at + len(self.copied), 1)[0]:
            self.copied.append(byte)
        return 1

    def build(self, record):
        machine, at = self.machine, RECORDS + record * 0x30
        self.box = machine.call(BUILD, at)
        box = Box([machine.s32(at + field) for field in (4, 8, 0xC, 0x10, 0x14, 0x18)], 0x100, lambda *_: True)
        box.filtered = record == NAME
        if record == NAME:
            machine.call(SET_LIMIT, ecx=self.box, edx=0x10)
            machine.call(SET_FILTER, ecx=self.box, edx=NAME_FILTER)
            box.limit, box.allows = 0x10, name_allows
        self.message = machine.alloc(0x20)
        machine.w32(self.message, self.box)
        machine.w32(self.message + 4, 0x201)
        machine.w32(0x841B78, 0)
        return box

    def state(self):
        e, box = self.machine, self.box
        units, at = [], box + 0x5C
        while unit := e.r16(at + 2 * len(units)):
            units.append(unit)
        return ("".join(map(chr, units)), *(e.s32(box + field) for field in (0x25C, 0x54, 0x58, 0x4C, 0x50)), bool(e.r32(box + 0x280)))

    def step(self, step):
        e, kind, values = self.machine, step[0], step[1:]
        if kind == "text":
            e.call(SET_TEXT, ecx=self.box, edx=e.put(bytes(values[0]) + b"\0"))
        elif kind == "char":
            return e.call(CHARACTER, ecx=self.box, edx=values[0])
        elif kind == "paste":
            e.mu.mem_write(self.clipboard, bytes(values[0]) + b"\0")
            return e.call(CHARACTER, ecx=self.box, edx=PASTE)
        elif kind == "key":
            self.shift = values[1]
            return e.call(KEY, ecx=self.box, edx=values[0])
        elif kind == "mouse":
            x, y, now, self.shift = values
            e.w32(0x7D55A4, x)
            e.w32(0x7D55A8, y)
            self.clock = now
            e.call(MOUSE, self.message)
        else:
            e.call(RELEASE, self.message)
        return 1


def apply(box, step):
    kind, values = step[0], step[1:]
    if kind == "text":
        box.set_text(values[0])
    elif kind == "char":
        return int(box.character(values[0]))
    elif kind == "paste":
        box.clipboard = list(values[0])
        return int(box.character(PASTE))
    elif kind == "key":
        return int(box.key(*values))
    elif kind == "mouse":
        box.mouse(*values)
    else:
        box.held = False
    return 1


def random_step(roll, box, clock):
    pick = roll.random()
    letters = "abcXYZ-_-_ 1.~\x7f\x91\x93\xe9\xff"
    if box.held:
        if pick < 0.3:
            return ("release",)
        return ("mouse", roll.randint(box.x - 40, box.x + box.width + 40), roll.randint(box.bottom - box.height - 3, box.bottom + 3), clock, roll.random() < 0.2)
    if pick < 0.45:
        return ("char", ord(roll.choice(letters if roll.random() < 0.4 else "abcdefgWm")))
    if pick < 0.5:
        return ("char", roll.choice((ALL, COPY, CUT, 2, 13)))
    if pick < 0.56:
        return ("paste", [ord(roll.choice("abcdefg" if roll.random() < 0.8 else "a-_ 1\r\n\t")) for _ in range(roll.randint(0, 9))])
    if pick < 0.86:
        return ("key", roll.choice((BACK, DELETE, HOME, END, LEFT, LEFT, LEFT, RIGHT, RIGHT, UP, DOWN, 0x41)), roll.random() < 0.4)
    if pick < 0.87:
        return ("text", [ord(roll.choice("abcdefgWm")) for _ in range(roll.randint(0, 15))])
    return ("mouse", roll.randint(box.x, box.x + box.width - 1), roll.randint(box.bottom - box.height, box.bottom - 1), clock, roll.random() < 0.3)


def sessions(count, steps=60):
    rig = Rig()
    for seed in range(count):
        roll = random.Random(seed)
        record = roll.choice((NAME, ADDRESS))
        box, clock = rig.build(record), 1000
        for _ in range(steps):
            clock += roll.choice((20, 100, 299, 300, 900))
            step = random_step(roll, box, clock)
            rig.copied, before = None, box.state()
            box.clipboard = []
            answer, expected = rig.step(step), apply(box, step)
            game = rig.state()
            if max(game[1:4]) > len(game[0]):                   # game.exe's own slip, above
                break
            yield seed, record, step, before, (game, answer), (box.state(), expected), (rig.copied, box.clipboard)


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in ("check", "inc"):
        raise SystemExit(__doc__)
    count = int(sys.argv[2]) if len(sys.argv) > 2 else (400 if sys.argv[1] == "check" else 40)
    differ = total = 0
    last = None
    if sys.argv[1] == "inc":
        print("// tools/emu/editbox_session.py inc: game.exe 1.14d's edit box, step by step (made-up glyph widths).")
        print("// { session, box (0 name, 1 address), step, value, x, y, ms, shift, \"pasted\", answer, \"text\", caret, anchor, end, first, last, held }")
    for seed, record, step, before, game, model, copied in sessions(count):
        total += 1
        if game != model or (step[0] == "char" and (copied[0] or []) != copied[1]):
            differ += 1
            if seed != last and differ < 20:
                print("differs", seed, hex(record), step, "from", before, "\n  game ", game, "\n  model", model, copied, file=sys.stderr)
            last = seed
        if sys.argv[1] == "inc":
            quoted = lambda units: '"' + "".join(chr(u) if 0x20 <= u < 0x7F and chr(u) not in '"\\' else f"\\{u:03o}" for u in units) + '"'
            value = step[1] if step[0] in ("char", "key") else 0
            x, y, now, shift = step[1:] if step[0] == "mouse" else (0, 0, 0, step[2] if step[0] == "key" else 0)
            pasted = step[1] if step[0] in ("text", "paste") else []
            (text, *fields, held), answer = game
            print(f"{{ {seed}, {int(record == ADDRESS)}, Step::{"letter" if step[0] == "char" else step[0]}, {value:#x}, {x}, {y}, {now}, {int(shift)}, {quoted(pasted)}, {answer}, "
                  f"{quoted(map(ord, text))}, {', '.join(map(str, fields))}, {int(held)} }},")
    print(f"editbox_session: {total} steps, {differ} differ", file=sys.stderr)
    sys.exit(differ != 0)


if __name__ == "__main__":
    main()
