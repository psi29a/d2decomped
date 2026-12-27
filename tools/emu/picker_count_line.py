# SPDX-License-Identifier: GPL-3.0-or-later
r"""The picker's count line: FUN_004aa1f0 of game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python picker_count_line.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004aa1f0

`FUN_004aa1f0` (picker_count_line, 0x4aa1f0..0x4aa399, `ret 0xc`) is called for an
item entry of the skill picker instead of its icon (`FUN_004a8d50` draws the level
one; skills.md "FUN_004aa3a0") and by the skill button's draw. ECX is a record whose
first word goes to `FUN_004e6ce0`, EDX a state word, and its three stack words are a
number, a box's left edge and that box's bottom edge.

It reads the cursor twice (`FUN_00468730` / `FUN_00468740`, the two rounds at
0x4aa202 and 0x4aa23e) and keeps 1 in its state word when the cursor is outside the
0x30 x 0x30 box [left, left + 0x30] x [bottom - 0x30, bottom], or when the state came
in as 1; inside the box the state becomes 0 unless it was already 1. The second round
returning outside ends the function with nothing kept. Otherwise it resolves the line
break text (`FUN_00524a30`, id 0xf9e) into EBX, reads the record's two string ids
(`FUN_004e6ce0` with 0 then 1), copies the second one's text into a 0x200-byte local
with `FUN_005267e0`, appends the break, the texts of 0x105c and 0xf9d, then the number
written "%i" (0x6d6454) by wsprintfA into a scratch at -0x28 and decoded from there by
`FUN_00526320`, which is handed nine on the stack and keeps eight units of it — measured:
a nine-character number arrives with its last character dropped. Then the break again and
the first id's text. It
hands all of that to `FUN_00502280`, which keeps a hover text and its place: the box's
left edge in EDX, `bottom - 0x32` and the state word on the stack, then 1.

The oracle plants a cursor, a record word, two string ids per record, one text per id
and the three arguments, hooks the two cursor getters, the record read, the text getter
and `FUN_00502280` (snapshotting the wide text it is handed), lets wsprintfA and
utf8_to_units run as emu runs them, and checks each case against a model of the two
rounds, the lookup order and that text.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AA1F0
STOCK = bytes.fromhex("558bec81ec28020000")     # push ebp; mov ebp,esp; sub esp,0x228

CURSOR_X = 0x468730            # the cursor's x (DAT_007a6ab0), cursor-in-offset-rect.md
CURSOR_Y = 0x468740            # the cursor's y (DAT_007a6aac)
RECORD_IDS = 0x4E6CE0          # a record-table word: an index in ECX, +8 or +0xa by EDX
TEXT_FOR_ID = 0x524A30         # the text of a string id (tbl-strings.md)
HOVER_TEXT = 0x502280          # keeps the hover text and its place, RET 0xc (char-panel.md)

NUMBER_FORMAT = "%i"           # at 0x6D6454
ID_BREAK = 0xF9E               # string.tbl's line break (skill-tooltips.md "The string")
ID_THIRD = 0x105C              # two further ids, their texts planted here
ID_FOURTH = 0xF9D
ROW_FIRST_ID, ROW_SECOND_ID = 0x2100, 0x2101   # the two ids a record read answers with

BOX = 0x30                     # the box the cursor is measured against
HOVER_DROP = 0x32              # bottom - 0x32 is what the hover call is handed
NUMBER_UNITS = 8               # what FUN_00526320 keeps of the nine it is handed
TEXT_SIZE = 0x40

TEXTS_PLANTED = {ID_BREAK: "N", ID_THIRD: "T", ID_FOURTH: "F",
                 ROW_FIRST_ID: "First", ROW_SECOND_ID: "Second"}


class CaseFailure(Exception):
    pass


def units_of(text):
    """One 16-bit unit per character, the way the planted texts and wsprintfA read."""
    return [ord(char) for char in text]


class Texts:
    """One planted buffer per id; the resolver stand-in answers with these."""

    def __init__(self, machine):
        self.address = {key: machine.alloc(TEXT_SIZE) for key in TEXTS_PLANTED}
        for key, text in TEXTS_PLANTED.items():
            data = text.encode("utf-16-le") + b"\0\0"
            machine.mu.mem_write(self.address[key], data.ljust(TEXT_SIZE, b"\0"))


class Case:
    """One call: where the cursor is, what the record and the three arguments hold."""

    def __init__(self, tag, cursor=(100, 100), box=(80, 120), word=7, state=0, number=-12):
        self.tag = tag
        self.cursor = cursor                    # the two answers of the cursor getters
        self.box = box                          # (left, bottom) of the 0x30 x 0x30 box
        self.word = word                        # the record's first word, to FUN_004e6ce0
        self.state = state                      # EDX: 1 holds the hover text through
        self.number = number                    # the stack word written "%i"

    def inside(self, cursor=None):
        left, bottom = self.box
        x, y = self.cursor if cursor is None else cursor
        return left <= x <= left + BOX and bottom - BOX <= y <= bottom


NAMED_CASES = (
    Case("the cursor far off the box", cursor=(10, 10)),
    Case("the cursor one pixel below the box's left edge", cursor=(79, 100)),
    Case("the cursor above the box's bottom edge", cursor=(100, 130)),
    Case("the cursor on the box's corner", cursor=(80, 90)),
    Case("the state held over a record", cursor=(100, 100), state=1),
    Case("a state that is neither zero nor one", cursor=(100, 100), state=7),
    Case("a long negative number", cursor=(100, 100), number=-2147483648),
    Case("the largest positive number", cursor=(100, 100), number=2147483647),
)


def make_case(rng):
    left = rng.choice((0, 40, 80, 400))
    bottom = rng.choice((0x40, 120, 300, 600))
    inside = rng.random() < 0.6
    x = rng.randrange(left - 2, left + BOX + 3) if inside else rng.randrange(0, 900)
    y = rng.randrange(bottom - BOX - 2, bottom + 3) if inside else rng.randrange(0, 900)
    number = rng.choice((0, 1, 9, 12, -1, -12, 65535, 4294967295, -2147483648, 123456789))
    return Case("random", cursor=(x, y), box=(left, bottom), word=rng.randrange(-2, 40),
                state=rng.choice((0, 0, 1, 7)), number=number)


class Rig:
    """Runs the real function with the five dependencies hooked and the record planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.texts = Texts(self.machine)
        self.rows = []
        self.case = None
        head = bytes(self.machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        held = self.machine.cstr(0x6D6454)
        if held != NUMBER_FORMAT:
            raise CaseFailure(f"{0x6D6454:#x} holds {held!r}, not the {NUMBER_FORMAT!r} this oracle reads")
        self.record = self.machine.alloc(4)
        for address, handler, words in ((CURSOR_X, self.on_cursor_x, 0), (CURSOR_Y, self.on_cursor_y, 0),
                                        (RECORD_IDS, self.on_record_ids, 0), (TEXT_FOR_ID, self.on_text, 0),
                                        (HOVER_TEXT, self.on_hover, 3)):
            self.machine.hook(address, handler, words)

    # ---- the hooks ------------------------------------------------------
    def on_cursor_x(self, event):
        self.rows.append(("read_x",))
        return self.case.cursor[0]

    def on_cursor_y(self, event):
        self.rows.append(("read_y",))
        return self.case.cursor[1]

    def on_record_ids(self, event):
        word = event.mu.reg_read(UC_X86_REG_ECX)
        which = event.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.rows.append(("ids", word, which))
        return ROW_FIRST_ID if which == 0 else ROW_SECOND_ID

    def on_text(self, event):
        held = event.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        self.rows.append(("text", held))
        if held not in self.texts.address:
            raise CaseFailure(f"the text of {held:#x} is asked for and nothing is planted for it")
        return self.texts.address[held]

    def on_hover(self, event):
        text = []
        for _ in range(0x400):
            unit = self.machine.r16(event.mu.reg_read(UC_X86_REG_ECX) + 2 * len(text))
            if not unit:
                break
            text.append(unit)
        self.rows.append(("hover", event.mu.reg_read(UC_X86_REG_EDX), event.arg(0), event.arg(1),
                          event.arg(2), "".join(chr(unit) for unit in text)))
        return 0

    # ---- one run --------------------------------------------------------
    def run(self, case):
        self.case = case
        self.rows = []
        self.machine.w32(self.record, case.word & 0xFFFFFFFF)
        left, bottom = case.box
        self.machine.call(FUNC, case.number, left, bottom, ecx=self.record, edx=case.state, limit=400_000)
        return list(self.rows)


class Model:
    """The calls one case makes and the text it hands the hover draw, with its defects."""

    def __init__(self, case, mutation=None):
        self.case = case
        self.m = mutation or ""

    def state_word(self):
        case = self.case
        if self.m == "the_state_is_set_inside":
            return 1
        if self.m == "any_state_that_is_not_zero_holds":
            return int(case.state != 0)
        return int(case.state == 1)

    def number_units(self):
        case = self.case
        word = case.number & 0xFFFFFFFF
        signed = word - 0x1_0000_0000 if self.m != "the_number_is_written_unsigned" and word >= 0x8000_0000 \
            else word
        cap = 7 if self.m == "the_number_is_capped_at_seven_units" else NUMBER_UNITS
        return units_of(NUMBER_FORMAT % signed)[:cap]

    def text(self):
        mutation = self.m
        first, second = ROW_FIRST_ID, ROW_SECOND_ID
        if mutation == "the_two_record_reads_are_swapped":
            first, second = second, first
        parts = [units_of(TEXTS_PLANTED[second]), units_of(TEXTS_PLANTED[ID_BREAK]),
                 units_of(TEXTS_PLANTED[ID_THIRD]), units_of(TEXTS_PLANTED[ID_FOURTH]),
                 self.number_units(), units_of(TEXTS_PLANTED[ID_BREAK]), units_of(TEXTS_PLANTED[first])]
        if mutation == "the_line_break_is_added_once":
            del parts[5]
        elif mutation == "the_count_text_comes_before_the_two_texts":
            parts[1], parts[4] = parts[4], parts[1]
        elif mutation == "the_first_record_id_is_used_twice":
            parts[0] = units_of(TEXTS_PLANTED[first])
        return "".join(chr(unit) for part in parts for unit in part)

    def build(self):
        case = self.case
        rows = [("read_x",), ("read_y",)] * 2
        if self.m == "the_cursor_is_read_only_once":
            rows = rows[:2] if not case.inside() else rows
        inside = case.inside()
        if self.m == "the_horizontal_box_starts_a_pixel_below":
            inside = case.box[0] - 1 <= case.cursor[0] <= case.box[0] + BOX and \
                case.box[1] - BOX <= case.cursor[1] <= case.box[1]
        elif self.m == "the_vertical_box_keeps_only_its_lower_edge":
            inside = case.box[0] <= case.cursor[0] <= case.box[0] + BOX and \
                case.box[1] - BOX <= case.cursor[1]
        if not inside:
            return rows
        left, bottom = case.box
        first, second = ROW_FIRST_ID, ROW_SECOND_ID
        if self.m == "the_two_record_reads_are_swapped":
            first, second = second, first
        rows += [("text", ID_BREAK), ("ids", case.word & 0xFFFFFFFF, 0),
                 ("ids", case.word & 0xFFFFFFFF, 1), ("text", second),
                 ("text", ID_THIRD), ("text", ID_FOURTH), ("text", first)]
        x = left + BOX if self.m == "the_hover_is_given_the_box_right_edge" else left
        y = bottom if self.m == "the_hover_keeps_the_box_bottom" else bottom - HOVER_DROP
        state = 0 if self.m == "the_state_word_is_dropped" else self.state_word()
        last = 0 if self.m == "the_last_hover_word_is_zero" else 1
        rows.append(("hover", x, y, state, last, self.text()))
        return rows


MUTANTS = (
    ("reads the cursor once when it is off the box", "the_cursor_is_read_only_once"),
    ("starts the box's left edge a pixel below", "the_horizontal_box_starts_a_pixel_below"),
    ("keeps only the box's lower vertical edge", "the_vertical_box_keeps_only_its_lower_edge"),
    ("holds the hover text whenever the cursor is on the box", "the_state_is_set_inside"),
    ("holds any state that is not zero", "any_state_that_is_not_zero_holds"),
    ("reads the record's two string ids the other way round", "the_two_record_reads_are_swapped"),
    ("adds the line break once", "the_line_break_is_added_once"),
    ("puts the count text before the two texts", "the_count_text_comes_before_the_two_texts"),
    ("uses the record's first id twice", "the_first_record_id_is_used_twice"),
    ("writes the number as unsigned", "the_number_is_written_unsigned"),
    ("keeps only seven units of the number", "the_number_is_capped_at_seven_units"),
    ("hands the hover draw the box's right edge", "the_hover_is_given_the_box_right_edge"),
    ("keeps the box's bottom as the hover's y", "the_hover_keeps_the_box_bottom"),
    ("drops the state word at the hover call", "the_state_word_is_dropped"),
    ("drops the last hover word", "the_last_hover_word_is_zero"),
)


def check_case(rig, case, mutation=None):
    """One case: every call it makes and the text it hands over."""
    got = rig.run(case)
    want = Model(case, mutation).build()
    if got != want:
        raise CaseFailure(f"{case.tag}: the calls are {got}, expected {want}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = list(NAMED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for case in cases:
        check_case(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} picker_count_line")

    if args.mutation_check:
        for description, mutation in MUTANTS:
            caught = next((str(err) for err in mismatches(rig, cases, mutation)), None)
            if caught is None:
                raise CaseFailure(f"mutant {description} ({mutation}) was not caught")
            print(f"mutant {description}: caught — {caught}")
        print("mutants ok")


def mismatches(rig, cases, mutation):
    """The cases a mutant shows up on."""
    for case in cases:
        try:
            check_case(rig, case, mutation)
        except CaseFailure as err:
            yield err


if __name__ == "__main__":
    main()