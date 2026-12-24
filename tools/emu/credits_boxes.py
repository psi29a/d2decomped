# SPDX-License-Identifier: GPL-3.0-or-later
"""The credits (FUN_00431050, FUN_00430ef0, FUN_00430c80) in stock game.exe 1.14d: what goes in the three boxes, and
how they scroll.

    cd tools/emu && uv run --no-sync python credits_boxes.py check        # the model below; a made-up file, then the real one
    cd tools/emu && uv run --no-sync python credits_boxes.py inc          # C++ rows for d2d's test (the made-up file only)

# gaps-runs: FUN_00431050 FUN_00430ef0 FUN_00430c80 FUN_0042e5d0 FUN_00430cd0 FUN_004fc9b0 FUN_004fcda0 FUN_004fbab0

The boxes are the exe's own records 0x2f (left), 0x30 (right), 0x31 (centre), built by FUN_004f93c0 and filled by the
exe's own code. FUN_00430cd0 reads the file given (Storm's calls are answered here), in both byte orders. Hooked: the
font, with FontFormal10's own widths for the real file and 6 to 10 pixels for the made-up one. `check` then draws the
centre box until it is empty (FUN_004fbf30, 2 pixels a draw) and runs the timer 0x4341f0 after each draw.
"""
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

RECORDS, BOXES = 0x708D10, {"left": (0x2F, 0x77995C), "right": (0x30, 0x779960), "centre": (0x31, 0x779964)}
FILL, TIMER, DRAW, SET_TOP, END_MARK, TITLE = 0x431050, 0x4341F0, 0x4FBF30, 0x4FBA30, 0x77996C, 0x4336C0
NO_HEADING = "Job\r\nName\r\n"
MADE_UP = ("*A Heading\r\nJob\r\nName One\r\nOther Job\r\nName Two\r\n*Next Heading that is far too long to fit in one row of the box\r\n"
           "Lonely line\r\n*Third\r\nOne\r\nTwo\r\nThree\r\n*Fourth\r\nA job\r\n\r\n*Fifth\r\nLast job\r\nLast name\r\n(No letter)\r\nNever shown\r\n")
WHITE, HEADING, GOLD = 0, 1, 4


class Machine(emu.Emu):
    def __init__(self, widths, height):
        super().__init__()
        self.widths, self.height, self.file = widths, height, b""
        self.crt_init()
        self.hook(0x525150, lambda e: 0, 0)                      # the language: English
        self.hook(0x502EF0, lambda e: 0, 0)
        self.hook(0x501A40, lambda e: self.height, 0)
        self.hook(0x5017D0, lambda e: self.measure(e.mu.reg_read(UC_X86_REG_EDX)), 0)
        self.hook(0x501820, lambda e: self.measure(0x7FFFFFFF), 0)
        self.hook(0x4068E0, lambda e: 1, 0)
        self.hook(0x406930, lambda e: len(self.file), 0)
        self.hook(0x4068F0, lambda e: 1, 0)
        self.hook(0x406900, self.read_file, 5)
        self.hook(0x502320, lambda e: 0, 3)

    def read_file(self, e):
        e.mu.mem_write(e.mu.reg_read(UC_X86_REG_EDX), self.file)
        return 1

    def measure(self, count):
        at, total, index = self.mu.reg_read(UC_X86_REG_ECX), 0, 0
        count = count - (1 << 32) if count >> 31 else count
        while index < count and (unit := self.r16(at + 2 * index)):
            total += 0 if unit == 10 else self.widths(unit)
            index += 1
        return total


def units(text):
    return "".join(map(chr, text))


def rows_of(machine, box):
    rows, at = [], machine.r32(box + 0x48)
    while at:
        text, cell = [], machine.r32(at)
        while unit := machine.r16(cell + 2 * len(text)):
            text.append(unit)
        rows.append((units(text), machine.r32(at + 0x14)))
        at = machine.r32(at + 0x1C)
    return rows


class Column:
    """A box as the fill sees it: its rows, and the row at its top (+0x58)."""

    def __init__(self, width, height, spacing, measure):
        self.width, self.measure, self.rows = width, measure, []
        pitch = height + spacing
        self.visible = (610 - pitch) // pitch + 1

    def add(self, text, colour=GOLD):                            # FUN_004fc9b0, FUN_004fcda0
        text = text.lstrip(" \t\n\r\v\f")
        if text and self.measure(text) >= self.width:
            space, cut = None, len(text)
            for index, letter in enumerate(text):
                if letter == " ":
                    space = index
                if self.measure(text[:index + 1]) >= self.width:
                    cut = index if space is None else space
                    break
            if 0 < cut < len(text):
                self.add(text[:cut], colour)
                self.add(text[cut:], colour)
                return
        self.rows.append((text, colour))

    def top(self):
        return max(len(self.rows) - self.visible, 0)


def fill(text, width, height, measure):
    """FUN_00431050 over the file's text; d2d ports this (credits_columns). CR and LF both end a string, so every other one of a CRLF file is skipped."""
    left, right, centre = (Column(width, height, 4, measure) for _ in range(3))
    data = text.replace("\r", "\0").replace("\n", "\0") + "\0" * 4   # past the file's end game.exe reads what follows it: taken as 0 here
    at, count = 0, len(text)                                     # a heading's '*' is not counted off, so the count outlives the text by the headings

    def take():
        nonlocal at, count
        stop = data.index("\0", at)
        string, at = data[at:stop], stop + 2
        count -= len(string) + 2
        return string

    def next_is(letter):
        return at < len(data) and data[at] == letter

    def pad():                                                   # FUN_00430ef0
        middle, first, second = centre.top(), left.top(), right.top()
        while first > second:
            right.add("")
            second = right.top()
        while first < second:
            left.add("")
            first = left.top()
        while middle > first:
            left.add("")
            first = left.top()
            right.add("")
        while middle < first:
            centre.add("")
            middle = centre.top()
        for column in (centre, left, right):
            column.add("")

    for _ in range(50):
        for column in (centre, left, right):
            column.add("")
    while count != 0:
        if next_is("*"):
            left.add("")
            right.add("")
            at += 1
            centre.add(take(), HEADING)
        else:
            while count != 0:
                first = second = ""
                if at < len(data) and data[at] < "\x80" and data[at].isalpha():
                    first = take()
                    if count != 0 and not next_is("*"):
                        second = take()
                else:
                    count = 0                                    # anything but a letter ends the credits
                if first and second:
                    left.add(first)
                    right.add(second)
                else:
                    centre.add(first)
                centre.add("")
                if next_is("*"):
                    break
        pad()
    for _ in range(50):                                          # FUN_00430c80
        centre.add("")
    centre.add("The End")
    return left, right, centre


def run(machine, text, swapped=False):
    raw = text.encode("utf-16-le")
    machine.file = b"\xff\xfe" + raw
    if swapped:
        machine.file = b"\xfe\xff" + text.encode("utf-16-be")
    boxes = {}
    for name, (record, cell) in BOXES.items():
        boxes[name] = machine.call(0x4F93C0, RECORDS + record * 0x30)
        machine.w32(cell, boxes[name])
    machine.call(FILL)
    return boxes


def compare(label, machine, text, height, swapped=False):
    measure = lambda string: sum(machine.widths(ord(letter)) for letter in string if letter != "\n")
    boxes = run(machine, text, swapped)
    model = dict(zip(("left", "right", "centre"), fill(text, 250, height, measure)))
    for name, box in boxes.items():
        rows = rows_of(machine, box)
        if rows != model[name].rows:
            index = next((i for i, pair in enumerate(zip(rows, model[name].rows)) if pair[0] != pair[1]), min(len(rows), len(model[name].rows)))
            raise SystemExit(f"{label} {name}: row {index} differs: {rows[index - 2:index + 4]} / {model[name].rows[index - 2:index + 4]}")
        assert machine.r32(box + 0x58) == model[name].top(), (label, name, machine.r32(box + 0x58), model[name].top())
    print(f"credits_boxes: {label}: " + ", ".join(f"{name} {len(model[name].rows)} rows" for name in model) + f", end mark {machine.r32(END_MARK)}")
    return boxes, model


def main():
    if sys.argv[1:] not in (["check"], ["inc"]):
        raise SystemExit(__doc__)
    made_up = Machine(lambda unit: 6 + unit % 5, 10)
    if sys.argv[1] == "inc":
        columns = fill(MADE_UP, 250, 10, lambda string: sum(6 + ord(letter) % 5 for letter in string))
        print("// tools/emu/credits_boxes.py inc: { column (0 left, 1 right, 2 centre), row, colour, \"text\" }, the rows with text.")
        for index, column in enumerate(columns):
            for row, (text, colour) in enumerate(column.rows):
                if text:
                    print(f'{{ {index}, {row}, {colour}, "{text}" }},')
        return
    compare("made up", made_up, MADE_UP, 10)
    compare("no heading", made_up, NO_HEADING, 10)
    compare("runs to its end", made_up, MADE_UP[:MADE_UP.index("(No")], 10)
    compare("made up, big endian", made_up, MADE_UP, 10, swapped=True)
    machine = Machine(lambda unit: 0, 10)
    table = machine.mpq_file("data\\local\\FONT\\LATIN\\FontFormal10.tbl")
    widths = [table[12 + 14 * code + 3] for code in range((len(table) - 12) // 14)]
    machine.widths, machine.height = (lambda unit: widths[unit if unit < 0x100 else 0]), table[10]
    text = bytes(machine.mpq_file("data\\local\\UI\\ENG\\ExpansionCredits.txt"))
    boxes, model = compare("ExpansionCredits.txt", machine, text[2:].decode("utf-16-le"), table[10])
    ended = []
    machine.hook(TITLE, lambda e: ended.append(True) or 0, 0)
    centre, draws = boxes["centre"], 0
    for box in boxes.values():
        machine.call(SET_TOP, ecx=box, edx=20)
    while machine.r32(centre + 0x50) and not ended:
        machine.call(DRAW, ecx=centre)
        machine.call(TIMER, 0)
        draws += 1
    print(f"credits_boxes: the centre box is empty after {draws} draws ({draws * 40 // 1000} s); its top row (+0x58) reads "
          f"{machine.r32(centre + 0x58)}, the end mark {machine.r32(END_MARK)}: {'ends' if ended else 'never goes'} to the title by itself")


if __name__ == "__main__":
    main()
