# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify how game.exe 1.14d picks its language folder and font folder.

Run: uv run python language.py [--exe /path/to/Game.exe] [--mutation-check]

Each function runs for real in the emulator and is compared with a small
Python model written from the disassembly; the model's tables are the ones
components/game/gamedata/language.hpp holds:

- FUN_00525150 (language id): the first byte of data\\local\\use, read once
  (DAT_008829f0); 14 or more is 0; no file keeps DAT_008829ec (BSS, 0).
  Every byte 0..255 and no file.
- FUN_00525260 mode 0 (the folder code, table 0x7303dc, 13 rows of 0x18
  bytes, the id at +0x10): ids 0..12. Id 13 passes FUN_00525150 but has no
  row; the scan ends on row 13, past the table, whose code pointer is 0x4d,
  so the copy faults (checked).
- FUN_00502c60 (the font folder DAT_00841d8c, the glyph finder DAT_00841da0,
  the FontInGameChat-from-KOR flag DAT_00841ec6 and the three font numbers
  DAT_0072e000 / 0072e004 / 0072e008, language_font_scales): ids 0..13.
- FUN_0042fd10 (a localized path's fallback): the code's folder, then ENG,
  or CHI when the id is 0. Every id, with each of the three present.
- FUN_00432ef0: language 9 changes exactly 16 frontend record bottoms.

HOOKED: the file read FUN_00517079 (answers from the script), the free
FUN_0040b3c0, Storm's open FUN_004192f0 (logs the path, answers from the
script) and close FUN_004198d0, and the font loads FUN_00502c60 skips when
DAT_00841dbc / DAT_00841da4 are set (set here); its two FUN_00526320 calls
are hooked. Not covered: the string tables and the fonts themselves, the
glyph finders (LAB_00501650 and FUN_00501690: font_glyph_find.py),
default.map (FUN_00527790), d2d's port (tests/test_language.cpp holds the
same tables).

`--mutation-check` plants one deliberate defect at a time in the model and
requires the check to fail on it.
"""
import argparse
import sys

import emu
from unicorn import UcError

if not __debug__:
    sys.exit("language.py requires assertions; do not use python -O")

CALL_LIMIT = 200000
LANGUAGE_ID = 0x525150
LANGUAGE_CODE = 0x525260
FONT_SETUP = 0x502C60
PATH_FALLBACK = 0x42FD10
FRONTEND_POSITIONS = 0x432EF0
READ_FILE = 0x517079
FREE = 0x40B3C0
STORM_OPEN = 0x4192F0
STORM_CLOSE = 0x4198D0
READ_ONCE, CACHED_ID = 0x8829F0, 0x8829EC
FONT_DIR, FINDER, CHAT_FROM_KOR = 0x841D8C, 0x841DA0, 0x841EC6
FONT_LOADED, INDICATORS_LOADED = 0x841DBC, 0x841DA4
LATIN_FINDER, SEARCH_FINDER = 0x501650, 0x501690
FONT_NUMBERS = 0x72E000   # three u32: pitch, line, lift
FRONTEND_RECORDS = 0x708D10

CODES = ["ENG", "ESP", "DEU", "FRA", "POR", "ITA", "JPN", "KOR", "SIN", "CHI", "POL", "RUS", "ENG"]
FONTS = {6: "JPN", 7: "KOR", 8: "CHI", 9: "CHI", 10: "LATIN2", 11: "CYR", 12: "LATIN"}
SCALES = {6: (14, 15, 5), 7: (16, 17, 5), 8: (14, 14, 2), 9: (14, 14, 2), 10: (13, 13, 3)}

mutation = None


class Mismatch(Exception):
    """A check disagreed with the model."""


def require(condition, message):
    """Raise Mismatch with message unless condition holds."""
    if not condition:
        raise Mismatch(message)


def broken(name):
    """True while the named model defect is planted."""
    return mutation == name


def model_id(first_byte):
    """FUN_00525150 for data\\local\\use's first byte (None: no file)."""
    if first_byte is None:
        return 0
    limit = 13 if broken("id_limit_13") else 14
    return first_byte if first_byte < limit else 0


def model_code(language):
    """FUN_00525260 mode 0, or None where it faults."""
    codes = list(CODES)
    if broken("code_pol_is_plk"):
        codes[10] = "PLK"
    return codes[language] if language < len(codes) else None


def model_font(language):
    """FUN_00502c60: (folder, finder, chat font from KOR, (pitch, line, lift))."""
    fonts = dict(FONTS)
    if broken("font_rus_latin"):
        fonts[11] = "Latin"
    folder = fonts.get(language, "Latin")
    finder = LATIN_FINDER if language < 6 or language == 12 else SEARCH_FINDER
    if broken("finder_pol_latin") and language == 10:
        finder = LATIN_FINDER
    scales = (16, 16, 3) if language < 6 else SCALES.get(language, (16, 17, 3))
    if broken("scales_rus_latin") and language == 11:
        scales = (16, 16, 3)
    return folder, finder, language == 12, scales


def model_fallback(language, present):
    """FUN_0042fd10: the folders it opens in order, stopping at the first present."""
    order = [model_code(language), "CHI" if language == 0 else "ENG"]
    if broken("fallback_always_eng"):
        order[1] = "ENG"
    tried = []
    for folder in order:
        tried.append(folder)
        if folder in present:
            break
    return tried


def new_engine(exe):
    """game.exe with the CRT's heap and per-thread data up, enough for sprintf."""
    engine = emu.Emu(exe=exe)
    engine.hook(0x408A60, emu.Emu.fatal, 0)
    engine.hook(0x681B00, lambda machine: (machine.w32(machine.arg(0), 2), 0)[1], 0)
    engine.hook(0x681BAF, lambda machine: (machine.w32(machine.arg(0), 6), 0)[1], 0)
    engine.call(0x68C7D1, 1)     # __heap_init
    engine.call(0x688FBB)        # __mtinit
    return engine


def set_id(engine, language):
    """FUN_00525150's cache: read once, this id."""
    engine.mu.mem_write(READ_ONCE, b"\x01")
    engine.w32(CACHED_ID, language)


def check_ids(engine):
    """FUN_00525150 over every first byte and no file."""
    answer = {"bytes": None}
    buffer = engine.alloc(16)
    def read_file(machine):
        if answer["bytes"] is None:
            return 0
        machine.mu.mem_write(buffer, answer["bytes"])
        return buffer
    engine.hook(READ_FILE, read_file, 3)
    engine.hook(FREE, lambda machine: 0, 2)
    cases = 0
    for first in [None] + list(range(256)):
        engine.mu.mem_write(READ_ONCE, b"\x00")
        engine.w32(CACHED_ID, 0)
        answer["bytes"] = None if first is None else bytes([first, 0xAA])
        got = engine.call(LANGUAGE_ID, limit=CALL_LIMIT)
        again = engine.call(LANGUAGE_ID, limit=CALL_LIMIT)      # read once: the same
        want = model_id(first)
        require(got == again == want, f"FUN_00525150 use={first}: game {got}/{again} model {want}")
        cases += 1
    return cases


def check_codes(engine):
    """FUN_00525260 mode 0 for ids 0..13."""
    cases = 0
    out = engine.alloc(64)
    for language in range(14):
        set_id(engine, language)
        engine.mu.mem_write(out, b"\0" * 16)
        try:
            engine.call(LANGUAGE_CODE, out, 0, limit=CALL_LIMIT)
            got = engine.cstr(out)
        except (UcError, RuntimeError, SystemExit):
            got = None
        want = model_code(language)
        require(got == want, f"FUN_00525260 id {language}: game {got!r} model {want!r}")
        cases += 1
    return cases


def check_fonts(engine):
    """FUN_00502c60 for ids 0..13."""
    engine.hook(0x526320, lambda machine: 0, 1)
    cases = 0
    for language in range(14):
        set_id(engine, language)
        engine.w32(FONT_LOADED, 1)
        engine.w32(INDICATORS_LOADED, 1)
        engine.mu.mem_write(FONT_DIR, b"\0" * 8)
        engine.w32(FINDER, 0)
        for slot in range(3):
            engine.w32(FONT_NUMBERS + 4 * slot, 0xDEAD)
        engine.call(FONT_SETUP, limit=CALL_LIMIT)
        folder = engine.cstr(FONT_DIR)
        require(folder.endswith("\\"), f"FUN_00502c60 id {language}: folder {folder!r} has no backslash")
        got = (folder[:-1], engine.r32(FINDER), engine.read(CHAT_FROM_KOR, 1) == b"\x01",
               tuple(engine.r32(FONT_NUMBERS + 4 * slot) for slot in range(3)))
        want = model_font(language)
        require(got == want, f"FUN_00502c60 id {language}: game {got} model {want}")
        cases += 1
    return cases


def check_fallback(engine):
    """FUN_0042fd10 for ids 0..12 with each folder present and none."""
    opened, present = [], set()
    def storm_open(machine):
        path = machine.cstr(machine.arg(1))
        folder = path.split("\\")[3]
        opened.append(folder)
        if folder in present:
            machine.w32(machine.arg(3), 0x1234)
            return 1
        return 0
    engine.hook(STORM_OPEN, storm_open, 4)
    engine.hook(STORM_CLOSE, lambda machine: 0, 1)
    fmt = engine.put(b"%s\\video\\%s\\d2intro%s.bik\0")
    size = engine.put(b"640x292\0")
    out = engine.alloc(260)
    cases = 0
    for language in range(13):
        for present_set in (set(), {model_code(language)}, {"ENG"}, {"CHI"}):
            set_id(engine, language)
            present.clear()
            present.update(present_set)
            del opened[:]
            engine.call(PATH_FALLBACK, limit=CALL_LIMIT,
                        regs={"esi": out, "ebx": fmt, "edi": size})
            want = model_fallback(language, present_set)
            require(opened == want, f"FUN_0042fd10 id {language} present {sorted(present_set)}: game {opened} model {want}")
            cases += 1
    return cases


def check_frontend_positions(engine):
    """Compare every record byte after the language-9 adjustment."""
    record_size = 0x30
    pool_size = record_size * 0x13A
    original = engine.read(FRONTEND_RECORDS, pool_size)
    bottoms = {
        0x1A: 334, 0x1B: 388, 0x1C: 442, 0x1F: 240, 0x20: 344,
        0x51: 155, 0x5F: 156, 0xBD: 575, 0xBF: 555, 0xC1: 575,
        0xC3: 595, 0xC9: 506, 0xCA: 555, 0xD3: 555, 0x103: 70, 0x10C: 238,
    }
    if broken("frontend_join_unchanged"):
        bottoms[0x10C] = 250
    for language in range(14):
        engine.mu.mem_write(FRONTEND_RECORDS, original)
        engine.w32(READ_ONCE, 1)
        engine.w32(CACHED_ID, language)
        expected = bytearray(original)
        if language == 9:
            for record, bottom in bottoms.items():
                offset = record * record_size + 8
                expected[offset:offset + 4] = bottom.to_bytes(4, "little")
        engine.call(FRONTEND_POSITIONS, limit=CALL_LIMIT)
        require(engine.read(FRONTEND_RECORDS, pool_size) == expected,
                f"FUN_00432ef0 id {language}: frontend record pool differs")
    return 14


def run(exe):
    engine = new_engine(exe)
    return check_ids(engine) + check_codes(engine) + check_fonts(engine) + check_fallback(engine) + check_frontend_positions(engine)


MUTATIONS = ("id_limit_13", "code_pol_is_plk", "font_rus_latin", "finder_pol_latin", "scales_rus_latin",
             "fallback_always_eng", "frontend_join_unchanged")


def main():
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    print(f"language: {run(args.exe)} cases match")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(args.exe)
            except Mismatch as error:
                print(f"mutation {name}: caught ({error})")
                continue
            finally:
                mutation = None
            sys.exit(f"mutation {name}: not caught")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Mismatch as error:
        sys.exit(f"MISMATCH: {error}")
