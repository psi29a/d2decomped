# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the numbered chat draw FUN_0047b5c0 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chat_numbered_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0047b5c0

FUN_0047b5c0 (`0x47b5c0..0x47b715`, no stack words, plain `RET`) draws the chat window's numbered
lines from the record at `DAT_007bb5f4`:

    0047b5c3  mov eax,[0x7bb5f4] / test eax,eax / je done      ; no record, nothing drawn
    0047b5d6  mov ecx,[eax+0x14]                               ; the number of lines to show
    0047b5e1..0047b5f2   with a count, the first index sits at +0x10 and the end is
                         min(+8, first + count); without one, from index 0 to min(+8, 0x14)
    0047b60e  call 0x501a40                                    ; the current font's line height
                         (DAT_0072dffc through 0x841db0, its byte +0xa), once for the whole window
    0047b613  cmp esi,[ebp-4] / jge done                       ; an empty window draws nothing
    0047b625  lea ecx,[eax+esi*4+0x18]                         ; per line: the record's own array at
                         +0x18 holds offsets, and the text sits at record + that offset
    0047b63c  add ebx,[ebp-0x18]                               ; the height goes into EBX each line
    0047b644..0047b67f   a counter starting at 1 is written as "%d: " (0x6d7298) and widened by
                         FUN_00526f20 (narrow_to_wide, ECX destination, EDX source, a word count of
                         0x14) into its own buffer
    0047b69e  call 0x502320                                    ; drawn at EBX + [0x711470] - 0x170,
                         with the height word 0x14 and three words that are zero but one
    0047b6a5..0047b6c5   the line's text goes through MultiByteToWideChar (0x6cc29c, six words: code
                         page 0, flag 1, the text, -1, a buffer of 0x101 units) and a nonzero answer
                         draws that buffer with height word 0x1e at the same y
    0047b6f1  cmp ebx,0x118 / jg done                          ; then EBX is compared with 0x118 and
                         the window ends past it; otherwise the next index runs while it stays under
                         the end

Two details worth writing down. The number a line carries counts drawn lines from 1, so a window that starts part-way down still numbers its first visible line 1; and the stop test is `EBX > 0x118`, made after the draws, so the line that crosses it is drawn before the window ends.

## The oracle

The record global points at a planted record whose +0x18 array holds offsets to planted texts, and the
screen global carries a planted number. Every callee is hooked: the font accessor answers the planted
height, the writer renders `"%d: "` into its buffer, the widener writes what FUN_00526f20 writes for
itself (a NUL word, one of them dropped when the count truncates), both draws only record and read back
the text they were handed, and `MultiByteToWideChar` answers what the case plants so the second draw
can be reached or refused. The model derives the same window bounds, the same numbers, the same y for
each line and the same stop line, then diffs them against the run.

`--mutation-check` bends the model one defect at a time and requires each to fail; the fixed cases go
first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x47B5C0
STOCK = bytes.fromhex("558bec")        # push ebp; mov ebp,esp
assert len(STOCK) == 3, f"STOCK is {len(STOCK)} bytes"

RECORD_G = 0x7BB5F4            # the chat record (names.tsv)
SCREEN_G = 0x711470            # the screen height the window is measured against
CONVERT_SLOT_G = 0x6CC29C      # MultiByteToWideChar's IAT slot, resolved with pefile
LINE_HEIGHT = 0x501A40         # the current font's line height; it takes no word (a plain RET)
WRITER = 0x6823FD               # a printf: three words the caller pops itself
WIDENER = 0x526F20              # narrow_to_wide(ECX dst, EDX src, one word): ret 4
DRAW = 0x502320                 # the draw: three words, ECX a wide string and its height in EDX
PREFIX_FMT = "%d: "             # 0x6d7298
WIDEN_COUNT = 0x14              # the word count pushed at 0x47b677
CODE_PAGE = 0                   # MultiByteToWideChar's first word (0x47b6c3)
CONVERT_FLAG = 1                # and its second (0x47b6c1)
CONVERT_BYTES = 0xFFFFFFFF      # its -1, the length it measures itself (0x47b6be)
TEXT_SIZE = 0x101               # the units it is told about (0x47b6a5)
PREFIX_HEIGHT = 0x14            # the height word of the numbered prefix (0x47b696)
TEXT_HEIGHT = 0x1E              # and of the line's text (0x47b6e1)
RECORD_TOTAL = 0x08             # how many lines the record holds
RECORD_FIRST = 0x10             # its first visible index
RECORD_COUNT = 0x14             # how many it shows
RECORD_LINES = 0x18             # the offsets to their texts, four bytes an entry
SCREEN_OFFSET = 0x170           # the window's top, subtracted at 0x47b68c and 0x47b6d7
STOP_AFTER = 0x118              # the EBX the window stops past (0x47b6f1)
SMALL_WINDOW = 0x14             # the cap of a record without a count (0x47b5fc)
READ_BLOCK = 0x200              # how much is read at once to find a string's end
TEXT_SLOT = 0x40                # room one planted text gets in the record
CASE_TEXTS = 8                  # texts a random case plants
CALL_LIMIT = 200_000


class CaseFailure(Exception):
    pass


class Machine(emu.Emu):
    """The emulator with the fields these hooks and the model read."""

    def __init__(self, path):
        super().__init__(path)
        self.height = 0            # what the font accessor answers
        self.screen = 0            # what DAT_711470 reads as this case's screen height
        self.convert_answer = 0    # what MultiByteToWideChar answers


def signed(value):
    """A dword as `cmp`/`jge`, `cmp`/`jl` and `cmp`/`jg` see it."""
    return value - (1 << 32) if value >> 31 else value


def text_of(machine, address):
    """The NUL-terminated text at an address, read in one block.

    A byte at a time from inside a code hook never finishes here.
    """
    raw = machine.read(address, READ_BLOCK)
    end = raw.find(b"\0")
    if end < 0:
        raise SystemExit(f"no terminator in the {READ_BLOCK} bytes at {address:#x}")
    return raw[:end].decode("latin-1")


def wide_text_of(machine, address):
    """The UTF-16 string at an address game.exe handed a draw, up to its NUL unit."""
    raw = machine.read(address, READ_BLOCK - 1)
    units = []
    for step in range(0, len(raw) - 1, 2):
        unit = raw[step] | (raw[step + 1] << 8)
        if not unit:
            break
        units.append(chr(unit))
    return "".join(units)


def widened(source, count):
    """What FUN_00526f20 leaves of `source` in its buffer when it is given `count` words.

    It copies up to `count` bytes and stops at a NUL, then writes one NUL word: after what it copied
    when the source ended, and over its last word when the count truncated the source.
    """
    data = source.encode("latin-1")
    copied = min(count, len(data))
    if len(data) > count:
        return data[:count - 1].decode("latin-1")
    return data[:copied].decode("latin-1")


def plant(machine, case):
    """The record global and its record with planted texts, then the screen height."""
    machine.w32(SCREEN_G, case["screen"])
    if case["record_null"]:
        machine.w32(RECORD_G, 0)
        return
    texts = case["texts"]
    entries = max(len(texts), case["total"], (case["first"] + case["count"]) & 0xFFFFFFFF)
    head = RECORD_LINES + 4 * entries
    record = machine.alloc(head + TEXT_SLOT * len(texts))
    machine.w32(record + RECORD_TOTAL, case["total"])
    machine.w32(record + RECORD_FIRST, case["first"])
    machine.w32(record + RECORD_COUNT, case["count"])
    for index in range(entries):          # a window can reach past the record's own lines
        machine.w32(record + RECORD_LINES + 4 * index, head + TEXT_SLOT * (index % len(texts)))
    for index, text in enumerate(texts):
        machine.mu.mem_write(record + head + TEXT_SLOT * index, text.encode("latin-1") + b"\0")
    case["record"] = record
    machine.w32(RECORD_G, record)


class World:
    """One emulator's hooks: the font height, the writer, the widener, two draws and a convert."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(LINE_HEIGHT, self._height, 0)
        machine.hook(WRITER, self._writer, 0)
        machine.hook(WIDENER, self._widen, 1)
        machine.hook(DRAW, self._draw, 3)
        (address,) = [a for a, (name, _) in machine.slots.items() if name == "MultiByteToWideChar"]
        if address != machine.r32(CONVERT_SLOT_G):
            raise SystemExit(f"MultiByteToWideChar's stub is not behind {CONVERT_SLOT_G:#x}")
        machine.slots[address] = ("MultiByteToWideChar", self._convert)

    def _height(self, event):
        """FUN_00501a40: the line height of the current font, whatever word the case planted."""
        return event.height

    def _writer(self, event):
        """The printf: its format, its value, and the text left in the buffer it was handed."""
        machine = self.machine
        text = text_of(machine, event.arg(1)) % event.arg(2)
        machine.mu.mem_write(event.arg(0), text.encode("latin-1") + b"\0")
        self.log.append(("prefix", text_of(machine, event.arg(1)), event.arg(2), text))
        return 0

    def _widen(self, event):
        """narrow_to_wide: the count it is given, its source and what it leaves behind."""
        machine = self.machine
        destination = event.mu.reg_read(UC_X86_REG_ECX)
        source = text_of(machine, event.mu.reg_read(UC_X86_REG_EDX))
        count = event.arg(0)
        data = widened(source, count).encode("latin-1")
        machine.mu.mem_write(destination, b"".join(bytes((byte, 0)) for byte in data) + b"\0\0")
        self.log.append(("widen", count, source))
        return 0

    def _draw(self, event):
        """A draw: the height word in EDX, its three words and the text it was handed."""
        machine = self.machine
        drawn = wide_text_of(machine, event.mu.reg_read(UC_X86_REG_ECX))
        self.log.append(("draw", event.mu.reg_read(UC_X86_REG_EDX), event.arg(0), event.arg(1),
                         event.arg(2), drawn))
        return 0

    def _convert(self, event):
        """MultiByteToWideChar: its words, the text behind them and what it answers."""
        machine = self.machine
        source = text_of(machine, event.arg(2))
        destination = event.arg(4)
        data = source.encode("latin-1") + b"\0"      # a -1 length measures itself, NUL included
        machine.mu.mem_write(destination, b"".join(bytes((byte, 0)) for byte in data))
        self.log.append(("convert", event.arg(0), event.arg(1), event.arg(3), event.arg(5), source))
        return (event.convert_answer, 6)        # a stub answers with the words it pops too


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def window(machine, record, case):
    """The first index and the end of the lines this record shows."""
    total = machine.r32(record + RECORD_TOTAL)
    count = machine.r32(record + RECORD_COUNT)
    if count:
        first = machine.r32(record + RECORD_FIRST)
        reach = (first + count) & 0xFFFFFFFF          # the add wraps at 0x47b5e7
        end = reach if claim_on(case, "limit_from_count_only") else min(total, reach)
        return signed(0 if claim_on(case, "start_ignored") else first), end
    cap = total if claim_on(case, "small_window_cap_dropped") else min(total, SMALL_WINDOW)
    return 0, cap


def expected(machine, world, case):
    """The rows one case should record."""
    log = []
    if case["record_null"]:
        return log
    record = machine.r32(RECORD_G)
    start, end = window(machine, record, case)
    if signed(start) >= signed(end):                  # the jge at 0x47b61c
        return log
    offset = 0
    number = 0
    index = start
    while True:
        offset = (offset + machine.height) & 0xFFFFFFFF
        if claim_on(case, "stop_checked_before_the_draw") and signed(offset) > signed(STOP_AFTER):
            break
        number = 1 if claim_on(case, "number_stays_zero") else number + 1
        shift = 0 if claim_on(case, "window_top_without_the_offset") else SCREEN_OFFSET
        top = (offset + machine.screen - shift) & 0xFFFFFFFF
        label = PREFIX_FMT % number
        log.append(("prefix", PREFIX_FMT, number, label))
        count = WIDEN_COUNT - 1 if claim_on(case, "widen_count_one_less") else WIDEN_COUNT
        log.append(("widen", count, label))
        log.append(("draw", PREFIX_HEIGHT, top, 0, 0, widened(label, count)))
        text_at = machine.r32(record + RECORD_LINES + 4 * index)
        line = text_of(machine, record + text_at)
        log.append(("convert", CODE_PAGE, CONVERT_FLAG, CONVERT_BYTES, TEXT_SIZE, line))
        shows = bool(case["convert_answer"])
        if claim_on(case, "second_draw_despite_a_zero"):
            shows = True
        if claim_on(case, "second_draw_skipped"):
            shows = False
        if shows:
            log.append(("draw", TEXT_HEIGHT, top, 0, 0, line))
        stop = signed(offset) > signed(STOP_AFTER)
        if claim_on(case, "stop_at_or_above"):
            stop = signed(offset) >= signed(STOP_AFTER)
        elif claim_on(case, "stop_later"):
            stop = signed(offset) > signed(STOP_AFTER + TEXT_SLOT)
        index += 1
        if stop or signed(index) >= signed(end):
            break
    return log


def verify(machine, world, case, claim=None):
    """Run the draw and diff its rows against the model."""
    planted = dict(case)
    planted["claim"] = claim
    machine.height = case["height"]
    machine.screen = case["screen"]
    machine.convert_answer = case["convert_answer"]
    plant(machine, planted)
    world.log.clear()
    want = expected(machine, world, planted)
    machine.call(FUNC, regs={"edi": case["incoming_edi"]}, limit=CALL_LIMIT)
    if world.log != want:
        raise CaseFailure(diff(world.log, want))
    return case


def diff(rows, want):
    """The first row that disagrees, for the failure text."""
    for index in range(max(len(rows), len(want))):
        got = rows[index] if index < len(rows) else None
        asked = want[index] if index < len(want) else None
        if got != asked:
            return f"row {index}: got {got} want {asked}"
    return "the run and the model differ past their last row"


def make(machine, seed, **overrides):
    """A case: a window into planted lines, a font height and a conversion answer."""
    rng = random.Random(seed)
    texts = tuple("line %d" % number for number in range(rng.randrange(1, CASE_TEXTS)))
    case = {"seed": seed, "record_null": False, "total": len(texts), "first": 0,
            "count": len(texts), "texts": texts, "screen": rng.choice((480, 600, 768)),
            "height": rng.choice((1, 14, 20, 0x40, 0x120)), "incoming_edi": rng.getrandbits(32),
            "convert_answer": rng.choice((3, 7, 0)), "record": 0, "claim": None}
    case.update(overrides)
    return case


# The stop line (0x118) is crossed at height 20 on the fourteenth line, which is what the claims
# about it need; every other case picks a height that stays clear of it or lands on it once.
FIXED = (
    ("window_from_the_top", {"total": 5, "first": 0, "count": 3, "height": 20}),
    ("a_window_part_way_down", {"total": 6, "first": 2, "count": 2, "height": 20}),
    # A short font is what shows the cap: with a tall one the stop test ends the window first.
    ("no_count_field", {"total": 40, "first": 0, "count": 0, "height": 1,
                        "texts": tuple("line %d" % number for number in range(CASE_TEXTS))}),
    ("a_start_below_the_window", {"total": 5, "first": 0xFFFFFFFF, "count": 2, "height": 20}),
    ("no_record_at_all", {"record_null": True, "height": 20}),
    ("window_past_the_end", {"total": 4, "first": 5, "count": 2, "height": 20}),
    ("the_stop_line_crossed", {"total": 20, "first": 0, "count": 20, "height": 20,
                               "texts": tuple("line %d" % number for number in range(CASE_TEXTS))}),
    ("a_tall_font_stops_at_once", {"total": 8, "first": 0, "count": 8, "height": 0x120,
                                   "texts": tuple("line %d" % number
                                                  for number in range(CASE_TEXTS))}),
    ("a_short_font_never_stops", {"total": 8, "first": 0, "count": 8, "height": 1,
                                  "texts": tuple("line %d" % number
                                                 for number in range(CASE_TEXTS))}),
    ("the_conversion_refuses", {"total": 3, "first": 0, "count": 3, "height": 20,
                                "convert_answer": 0}),
    ("empty_texts", {"total": 3, "first": 0, "count": 3, "height": 20, "texts": ("", "", "")}),
    ("one_line", {"total": 1, "first": 0, "count": 1, "height": 20, "texts": ("solo",)}),
)

CLAIMS = ("limit_from_count_only", "small_window_cap_dropped", "start_ignored",
          "number_stays_zero", "window_top_without_the_offset", "stop_at_or_above",
          "stop_later", "stop_checked_before_the_draw", "second_draw_despite_a_zero",
          "second_draw_skipped", "widen_count_one_less")


def baseline(machine, world, case, label):
    """The model and the run agree before any defect is planted."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"baseline probe failed ({label}): {err}") from None


def run_case(machine, world, case):
    """One case, with the seed in the failure text."""
    try:
        verify(machine, world, case)
    except CaseFailure as err:
        raise SystemExit(f"case failed (seed {case['seed']}): {err}") from None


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
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = Machine(str(exe))
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(machine, 640_000 + index * 57, **overrides)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(machine, seed + made)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} chat_numbered_draw "
          f"({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(machine, step)
                    label = f"seed {step}"
                baseline(machine, world, case, label)
                try:
                    verify(machine, world, case, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()