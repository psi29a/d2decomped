# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fbee0 (text_fit_chars) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python text_fit_chars.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fbee0

FUN_004fbee0 takes the wide text in EBX and the width as one stack word, and
its `ret 4` cleans that word (src-frontier.md). It measures the text with
FUN_00526800 (`wide_length`) and, when that count is not positive, writes a
zero word at index 0 and returns 0. Otherwise it walks the text one character
at a time: FUN_005017d0 gives the width of the prefix, and the first prefix
whose width reaches the target stops the walk, keeping the character count
before it. The walk also stops at the text's own length. The count it keeps
gets a zero word, and that count comes back.

The measuring function runs here. It sums glyph-record byte +3 through the
pointer at 0x841da0, skipping the linefeed, so the oracle installs a fixture
table at that pointer: a block of 0x80 records whose +3 byte is 1 plus the
character modulo 5. The glyph calls are logged, which shows the prefixes the
walk measured. The comparison covers EAX, that log and the text after the call.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FBEE0                # the walk itself
WIDE_LENGTH = 0x526800         # wide_length: runs for real
MEASURE = 0x5017D0             # the prefix width: runs for real
GLYPH_POINTER = 0x841DA0       # the glyph record pointer MEASURE calls

GLYPH_RECORD_SIZE = 8
GLYPH_WIDTH_FIELD = 3          # the byte MEASURE adds up
GLYPH_CHARS = 0x80             # fixture records for characters below 0x80
LINEFEED = 0x0A
TEXT_SIZE = 0x40
TEXT_FILL = 0x5A5A
LIMIT = 20000            # the walk plus the real measuring function runs a while


def wrap32(value):
    return value & 0xFFFFFFFF


def glyph_width(character):
    """The fixture's width for one character."""
    return 1 + (character % 5)


class Rig:
    """The glyph fixture table and its stub, built once per emulator, with the
    glyph pointer aimed at them."""

    def __init__(self, machine):
        self.log = []
        glyphs = machine.alloc(GLYPH_RECORD_SIZE * GLYPH_CHARS)
        machine.mu.mem_write(glyphs, bytes(GLYPH_RECORD_SIZE * GLYPH_CHARS))
        for character in range(GLYPH_CHARS):
            machine.w32(glyphs + character * GLYPH_RECORD_SIZE,
                        glyph_width(character) << (8 * GLYPH_WIDTH_FIELD))
        self.glyphs = glyphs
        self.stub = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[self.stub] = ("glyph_record", self.on_glyph)
        machine.w32(GLYPH_POINTER, self.stub)

    def reset(self):
        """Clear the glyph log before one run."""
        self.log = []

    def on_glyph(self, e):
        character = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFF
        self.log.append(character)
        return (self.glyphs + (character % GLYPH_CHARS) * GLYPH_RECORD_SIZE, 0)


def scenario(machine, case):
    """Build the text block: the characters, their terminator, then a fill."""
    text = machine.alloc(TEXT_SIZE)
    machine.mu.mem_write(text, struct.pack("<H", TEXT_FILL) * (TEXT_SIZE // 2))
    for index, character in enumerate(case["chars"]):
        machine.mu.mem_write(text + 2 * index, struct.pack("<H", character))
    machine.mu.mem_write(text + 2 * len(case["chars"]), struct.pack("<H", 0))
    case["text"] = text
    case["image"] = machine.read(text, TEXT_SIZE)


def measure(chars, count):
    """What FUN_005017d0 gives for the first `count` characters.

    The linefeed is skipped before the glyph record is looked up, so it adds
    nothing and the oracle does not see a glyph call for it.
    """
    total = 0
    seen = []
    for character in chars[:count]:
        if character != LINEFEED:
            seen.append(character)
            total += glyph_width(character)
    return total, seen


def predict(case):
    """What must happen, from inputs only: (eax, the glyph log, the text after)."""
    chars = case["chars"]
    if len(chars) <= 0:
        return (0, [], cut(case["image"], 0))
    count = 0
    log = []
    while True:
        candidate = count + 1
        width, seen = measure(chars, candidate)
        log.extend(seen)
        if width >= case["target"]:
            break
        count = candidate
        if count >= len(chars):
            break
    return (count, log, cut(case["image"], count))


def cut(image, index):
    """The text image with the word at `index` zeroed."""
    out = bytearray(image)
    out[2 * index:2 * index + 2] = (0).to_bytes(2, "little")
    return bytes(out)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    chars = case["chars"]
    if name == "length_test_is_lt":
        if len(chars) == 0:
            return (1, measure(chars, 1)[1], cut(case["image"], 1))
        return predict(case)
    if name == "length_check_uses_le" and len(chars) and case["target"] > 0:
        count = len(chars)
        log = []
        while count < len(chars) + 1:
            _, seen = measure(chars, count + 1)
            log.extend(seen)
            width, _ = measure(chars, count + 1)
            count += 1
            if width >= case["target"] or count > len(chars):
                break
        return (count, log, cut(case["image"], count))
    if name == "width_counts_one_character":
        count = 0
        log = []
        while True:
            candidate = count + 1
            character = chars[candidate - 1]
            log.append(character)
            width = 0 if character == LINEFEED else glyph_width(character)
            if width >= case["target"]:
                break
            count = candidate
            if count >= len(chars):
                break
        return (count, log, cut(case["image"], count))
    answer, log, image = predict(case)
    if name == "terminator_index_is_count_plus_one":
        if len(chars) > 0:
            image = cut(case["image"], min(answer + 1, len(chars)))
    elif name == "stop_after_the_wide_character":
        if len(chars) and answer < len(chars):
            answer += 1
            image = cut(case["image"], answer)
    elif name == "width_compare_is_gt":
        count = 0
        log = []
        while True:
            candidate = count + 1
            width, seen = measure(chars, candidate)
            log.extend(seen)
            if width > case["target"]:
                break
            count = candidate
            if count >= len(chars):
                break
        answer, image = count, cut(case["image"], count)
    elif name == "linefeed_measured" and chars:
        count = 0
        log = []
        while True:
            candidate = count + 1
            width = sum(glyph_width(c) for c in chars[:candidate])
            _, seen = measure(chars, candidate)
            log.extend(seen)
            if width >= case["target"]:
                break
            count = candidate
            if count >= len(chars):
                break
        answer, image = count, cut(case["image"], count)
    elif name == "returns_the_length":
        answer = len(chars)
        image = cut(case["image"], answer)
    return (answer, log, image)


MUTATIONS = {
    "length_test_is_lt": "the length test lets an empty text into the walk",
    "length_check_uses_le": "the walk may run one character past the length",
    "width_counts_one_character": "the width of one character decides, not the prefix",
    "terminator_index_is_count_plus_one": "the zero word lands one character further",
    "stop_after_the_wide_character": "the character that reached the width is kept",
    "width_compare_is_gt": "the walk needs a width strictly above the target",
    "linefeed_measured": "the linefeed counts its width",
    "returns_the_length": "the walk answers the text's length",
}


def make_case(rng):
    alphabet = [0x0A] + list(range(0x41, 0x45)) + list(range(0x20, 0x30))
    return {"chars": [rng.choice(alphabet) for _ in range(rng.randrange(0, 7))],
            "target": rng.choice([0, 1, 2, 3, 5, 8, 13, rng.randrange(0, 40)])}


FIXED_CASES = [
    {"chars": [0x41, 0x42, 0x43], "target": 100},       # the walk runs to the length
    {"chars": [0x41, 0x42, 0x43], "target": 1},         # the first character is wide enough
    {"chars": [0x41, 0x42, 0x43], "target": 2},         # it stops after the first
    {"chars": [], "target": 5},                         # an empty text
    {"chars": [0x0A, 0x41, 0x42], "target": 2},         # a linefeed in front
    {"chars": [0x0A, 0x41], "target": 1},               # a linefeed alone adds no width
    {"chars": [0x41, 0x42], "target": 5},               # the whole text still fits
    {"chars": [0x44], "target": -1},                    # a negative target
    {"chars": [0x41], "target": 1},                     # one character, exactly its width
]


def compare(machine, case, want, got):
    diffs = []
    eax, log, image = got
    want_eax, want_log, want_image = want
    if eax != want_eax:
        diffs.append(f"EAX is {eax:#010x}, the model says {want_eax:#010x}")
    if log != want_log:
        diffs.append(f"the glyph calls are {log}, the model says {want_log}")
    after = machine.read(case["text"], TEXT_SIZE)
    if after != want_image:
        spot = next(i for i, (a, b) in enumerate(zip(after, want_image)) if a != b)
        diffs.append(f"the text differs at byte {spot:#x}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are (eax, the glyph log, the text after)."""
    value = machine.call(FUNC, case["target"], regs={"ebx": case["text"]}, limit=LIMIT)
    return (wrap32(value), list(rig.log), machine.read(case["text"], TEXT_SIZE))


def check_case(machine, rig, case):
    scenario(machine, case)
    rig.reset()
    want = predict(case)
    diffs = compare(machine, case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL chars={[hex(c) for c in case['chars']]} "
                         f"target={case['target']}: {'; '.join(diffs)}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    rig.reset()
    bent = mutated_predict(name, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return (f"the real run gave eax {got[0]:#010x}, glyphs {got[1]}, "
            f"the bent model says eax {bent[0]:#010x}, glyphs {bent[1]}, "
            f"text differs: {got[2] != bent[2]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} text_fit_chars")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()