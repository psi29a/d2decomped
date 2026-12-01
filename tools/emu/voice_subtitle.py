# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's voice subtitles (FUN_004a0200) against d2d's rules::voice_subtitle.

Run: uv run python voice_subtitle.py [--exe /path/to/Game.exe] [--mutation-check]

FUN_004a0200 (unit ECX, sound EDX) runs after a class line (FUN_004cb9c0)
and after FUN_004cbde0's monster lines. In languages 6, 7 and 9
(FUN_00525150) and for a sound in 0xb76..0x1230:

- a player (unit +0 == 0) looks the sound up among its class's (+4) 0x4a
  (sound, string) u16 pairs at the table 0x722f1c points to, and a match
  hands "\\xff\\xff%d" (the string id) to FUN_0049f410;
- a monster (+0 == 1) looks it up among the six pairs at 0x723750, and a
  match hands "%d".

FUN_0049f410 gets the text in EDX and FUN_00525150's id on the stack; it is
hooked here to record both. The model reads the two tables from
components/rules/sound/voice_subtitle.cpp, so a typo in d2d's copy fails
here. Cases: language 6 for every class and every sound 0xb70..0x1240,
monsters and type 2 too; languages 0, 7, 8, 9, 12 and 13 on every tenth
sound and every table sound.

`--mutation-check` plants one defect at a time in the model and requires
the check to fail on it.
"""
import argparse
import re
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EDX

if not __debug__:
    sys.exit("voice_subtitle.py requires assertions; do not use python -O")

SUBTITLE = 0x4A0200
OVERHEAD = 0x49F410
READ_ONCE, CACHED_ID = 0x8829F0, 0x8829EC
SOURCE = Path(__file__).resolve().parents[2] / "components/rules/sound/voice_subtitle.cpp"

mutation = None


class Mismatch(Exception):
    """A check disagreed with the model."""


def d2d_tables():
    """The class tables and the monster table as voice_subtitle.cpp writes them."""
    text = SOURCE.read_text()
    classes = text[text.index("kClassLines[7][0x4a]"):text.index("kMonsterLines")]
    monsters = text[text.index("kMonsterLines"):text.index("}  // namespace", text.index("kMonsterLines"))]
    pairs = [(int(sound), int(string)) for sound, string in re.findall(r"\{ (\d+), (\d+) \}", classes)]
    if len(pairs) != 7 * 0x4A:
        raise Mismatch(f"voice_subtitle.cpp: {len(pairs)} class pairs, not {7 * 0x4a}")
    return [pairs[index * 0x4A:(index + 1) * 0x4A] for index in range(7)], \
        [(int(sound), int(string)) for sound, string in re.findall(r"\{ (\d+), (\d+) \}", monsters)]


def model(tables, language, unit_type, cls, sound):
    """rules::voice_subtitle, as the text FUN_0049f410 would get (bytes), or None."""
    classes, monsters = tables
    languages = (6, 7, 8, 9) if mutation == "language_8" else (6, 7, 9)
    if language not in languages:
        return None
    last = 0xB76 + 0x6BB if mutation != "range_short" else 0xB76 + 0x600
    if not 0xB76 <= sound < last:
        return None
    if unit_type == 0:
        lines = classes[(cls + 1) % 7 if mutation == "class_shift" else cls]
        found = next((string for each, string in lines if each == sound), None)
        return None if found is None else b"\xff\xff" + str(found).encode()
    if unit_type == 1:
        found = next((string for each, string in monsters if each == sound), None)
        return None if found is None else str(found).encode()
    return None


def new_engine(exe):
    """game.exe with the CRT's heap and per-thread data up, enough for sprintf."""
    engine = emu.Emu(exe=exe)
    engine.hook(0x408A60, emu.Emu.fatal, 0)
    engine.hook(0x681B00, lambda machine: (machine.w32(machine.arg(0), 2), 0)[1], 0)
    engine.hook(0x681BAF, lambda machine: (machine.w32(machine.arg(0), 6), 0)[1], 0)
    engine.call(0x68C7D1, 1)     # __heap_init
    engine.call(0x688FBB)        # __mtinit
    return engine


def run(exe):
    engine = new_engine(exe)
    tables = d2d_tables()
    heard = []

    def overhead(machine):
        heard.append((machine.cstr(machine.mu.reg_read(UC_X86_REG_EDX)).encode("latin-1"), machine.arg(0)))
        return 0

    engine.hook(OVERHEAD, overhead, 1)
    unit = engine.alloc(16)
    table_sounds = sorted({sound for lines in tables[0] for sound, _ in lines} | {sound for sound, _ in tables[1]})
    cases = 0
    for language in (6, 0, 7, 8, 9, 12, 13):
        engine.mu.mem_write(READ_ONCE, b"\x01")
        engine.w32(CACHED_ID, language)
        sounds = range(0xB70, 0x1240) if language == 6 else sorted(set(range(0xB70, 0x1240, 10)) | set(table_sounds))
        for unit_type, classes in ((0, range(7)), (1, (0,)), (2, (0,))):
            for cls in classes:
                engine.w32(unit, unit_type)
                engine.w32(unit + 4, cls)
                for sound in sounds:
                    heard.clear()
                    engine.call(SUBTITLE, ecx=unit, edx=sound, limit=200000)
                    got = heard[0] if heard else None
                    want_text = model(tables, language, unit_type, cls, sound)
                    want = None if want_text is None else (want_text, language)
                    if got != want or len(heard) > 1:
                        raise Mismatch(f"FUN_004a0200 language {language} type {unit_type} class {cls} sound {sound:#x}: game {heard} model {want}")
                    cases += 1
    return cases


MUTATIONS = ("language_8", "range_short", "class_shift")


def main():
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    print(f"voice_subtitle: {run(args.exe)} cases match")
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
    sys.exit(main())
