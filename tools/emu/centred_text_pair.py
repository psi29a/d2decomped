# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045fc60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python centred_text_pair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045fc60

0x45fc60..0x45fd13 (180 bytes, 53 instructions), disassembled 2026-12-05:

    PUSH ESI; PUSH EDI; MOV ECX,1; CALL 0x502ef0        set_font(1) -> the old font
    PUSH 0; MOV ECX,0x1430; MOV ESI,EAX; CALL 0x524a30  the TBL string 0x1430
    PUSH EAX; MOV EAX,[0x7a2858]; ADD EAX,0x1c4; PUSH EAX
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xbe; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; SUB ECX,0x84; MOV EDX,EDI; CALL 0x4a7080
    CALL 0x408f20; TEST EAX,EAX; PUSH 0; JZ other
        MOV ECX,0x5578; CALL 0x524a30
        MOV ECX,[0x7a2858]; PUSH EAX; ADD ECX,0x1c4; PUSH ECX; JMP drawn
    other:
        MOV ECX,0x1431; CALL 0x524a30
        MOV EDX,[0x7a2858]; PUSH EAX; ADD EDX,0x1c4; PUSH EDX
    drawn:
    MOV EAX,[0x71146c]; CDQ; SUB EAX,EDX; MOV EDI,0xcd; SUB EDI,[0x7a285c]
    MOV ECX,EAX; SAR ECX,1; MOV EDX,EDI; SUB ECX,0x84; CALL 0x4a7080
    POP EDI; MOV ECX,ESI; POP ESI; JMP 0x502ef0          set_font(the old font)

It takes no argument and ends on the tail `JMP` to `set_font` `FUN_00502ef0` (a
plain `RET`), which restores the font id that `set_font(1)` answered. Both glyph
draws go to `centered_glyph_draw` `FUN_004a7080`, which ends on `RET 0xc` and so
pops its three words: `ECX` the left x `((w >> 1) - 0x84` with `w` the width of
`DAT_0071146c` taken through `CDQ; SUB EAX,EDX`, that is `w + 1` when `w` is
negative as a signed word and `w` otherwise, shifted right by one as a signed
word), `EDX` the colour `0xbe` then `0xcd` less `DAT_007a285c`, and the stack
words `DAT_007a2858 + 0x1c4`, the TBL string and 0 (client-frontier.md). The
string of the second draw is `0x5578` when `0x408f20` answers non-zero and
`0x1431` when it answers 0.

Watched memory is the 0x80 bytes from `entry ESP - 0x40` to `entry ESP + 0x40`,
planted as a sentinel pattern: the last glyph draw's return address at -0x18, its
`DAT_007a2858 + 0x1c4` word at -0x14, the second string at -0x10, the 0 that the
`PUSH 0` at 0x45fcb1 leaves at -0xc, the saved `EDI` and `ESI` at -0x8 and -0x4,
the return address at the entry ESP and a sentinel elsewhere. The registers kept
are `ESI` (the old font id, pushed and popped) and `EDI` (pushed and popped);
`EBP` is not touched. The tail `JMP` leaves the ESP the entry ESP + 4. `EAX` after
the run is the answer of that last `set_font`. The three globals are read, not
written, and are checked after the call and before they are restored.
`--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EDX)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x45FC60
FONT = 0x502EF0               # set_font: ECX the id, a plain RET, answers the old one
STRING = 0x524A30             # the TBL string: ECX the id, a plain RET
GLYPH = 0x4A7080              # centered_glyph_draw: RET 0xc, three words popped
EXPANSION = 0x408F20          # the expansion check, a plain RET
WIDTH = 0x71146C              # DAT_0071146c, halved for the left x
BASE = 0x7A2858               # DAT_007a2858, added to 0x1c4
TOP = 0x7A285C                # DAT_007a285c, subtracted from the two colours
GLOBALS = (WIDTH, BASE, TOP)
COLOURS = (0xBE, 0xCD)
STRING_IDS = (0x1430, 0x5578, 0x1431)
PTR_OFFSET = 0x1C4
SIBLING_PTR_OFFSET = 0x1C0    # a decoy offset
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4        # emu.call pushes RET_MAGIC, there is no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4  # the tail JMP lands on the return address
FRAME_LOW = ENTRY_ESP - 0x40
FRAME_WORDS = 0x80 // 4
# the dword index of each slot of the frame, from FRAME_LOW
I_SITE = (0x40 - 0x18) // 4
I_PTR = I_SITE + 1
I_TEXT = I_SITE + 2
I_ZERO = I_SITE + 3
I_EDI = I_SITE + 4
I_ESI = I_SITE + 5
I_RET = I_SITE + 6
SAVED_ESI = 0x22222222        # the incoming ESI, the old font is kept in it
SAVED_EDI = 0x55555555        # the incoming EDI, not used afterwards
SAVED_EBP = 0x44444444        # the incoming EBP, not touched
IN_EAX = 0x12345678           # the incoming EAX, the last set_font's answer lands here
# the sites the disassembly puts on the stack, the return address of each call
SITE_FONT = 0x45FC6C
SITE_STRING1 = 0x45FC7A
SITE_GLYPH1 = 0x45FCAA
SITE_EXPANSION = 0x45FCAF
SITE_STRING2_LOD = 0x45FCBF
SITE_STRING2_BASE = 0x45FCD9
SITE_GLYPH2 = 0x45FD0B
# the ends of the dword for the three globals
ENDS = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
# (width, base, top, the answer of the expansion check)
FIXED = (
    (0, 0x100, 0xFFFFFFC4, 1),
    (0, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 0),
    (1, 0x100, 0xFFFFFFC4, 1),
    (0x7FFFFFFF, 0, 0, 1),
    (0x80000000, 0, 0, 0),
    (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF, 1),
    (0x80000000, 0x7FFFFFFF, 0x80000000, 0),
    (2, 1, 1, 1),
    (0x7FFFFFFF, 0x80000000, 1, 0),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 1),
    (0xFFFFFFFE, 0x300, 0x7FFFFFFF, 0),
)


class Rig:
    """One emulator with the three globals planted and the frame watched."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = tuple(self.machine.r32(address) for address in GLOBALS)
        self.fonts = ()
        self.strings = ()
        self.draws = ()
        self.expansions = ()
        self.answers = ()
        self.machine.hook(FONT, self.on_font, 0)
        self.machine.hook(STRING, self.on_string, 0)
        self.machine.hook(GLYPH, self.on_glyph, 3)
        self.machine.hook(EXPANSION, self.on_expansion, 0)

    def on_font(self, e):
        """0x502ef0: records the return address it is entered with (the entry ESP
        on the tail JMP) and ECX, and answers one word per call."""
        self.fonts += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                        e.mu.reg_read(UC_X86_REG_ESP),
                        e.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[len(self.fonts) - 1]

    def on_string(self, e):
        """0x524a30: records the return address it is called from and the id in
        ECX, and answers one word per call."""
        self.strings += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                          e.mu.reg_read(UC_X86_REG_ECX)),)
        return self.answers[2 + len(self.strings) - 1]

    def on_glyph(self, e):
        """0x4a7080: records the return address it is called from, ECX, EDX and
        the three words it takes, and answers one word per call."""
        self.draws += ((e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                        e.mu.reg_read(UC_X86_REG_ECX),
                        e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2)),)
        return self.answers[4 + len(self.draws) - 1]

    def on_expansion(self, e):
        """0x408f20: records the return address it is called from and answers the
        word the case says."""
        self.expansions += (e.r32(e.mu.reg_read(UC_X86_REG_ESP)),)
        return self.answers[6]

    def run(self, width, base, top, expansion, answers):
        """Plant the globals and the sentinel frame, call the traced function once
        and return what it wrote and left behind."""
        machine = self.machine
        for address, value in zip(GLOBALS, (width, base, top)):
            machine.w32(address, value)
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS,
                                                    *([SENTINEL] * FRAME_WORDS)))
        self.fonts = ()
        self.strings = ()
        self.draws = ()
        self.expansions = ()
        self.answers = answers
        machine.call(FUNC, ecx=0x99999999, edx=0x88888888,
                     regs=dict(ebp=SAVED_EBP, esi=SAVED_ESI, edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        left = tuple(machine.r32(address) for address in GLOBALS)
        for address, value in zip(GLOBALS, self.saved_globals):
            machine.w32(address, value)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "fonts": self.fonts,
            "strings": self.strings,
            "draws": self.draws,
            "expansions": self.expansions,
            "left": left,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
        }


def fixed_cases():
    """The cases of FIXED with a distinct answer per call: the expansion check
    answers what the case says (0 and 1 over the list), the width, the base and
    the top run over the ends of the dword, and each string answers its own word."""
    cases = []
    for position, case in enumerate(FIXED):
        answers = (0x0F0F0001, 0x0F0F0002, 0xAAAA0001, 0xBBBB0002, 0xCCCC0001,
                   0xDDDD0002, case[3])
        cases.append((case, answers))
    return cases


def random_case(rng):
    """The expansion check answers 0 half of the time so both string ids are
    reached; the three globals run over the ends of the dword, so the halved width
    takes the negative and the positive side of the CDQ and the two colours take
    their ends; each call answers a distinct word."""
    width = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    base = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    top = rng.choice(ENDS) if rng.getrandbits(2) else rng.getrandbits(32)
    expansion = rng.getrandbits(1)
    if rng.getrandbits(4) == 0:
        expansion = rng.getrandbits(32)
    answers = tuple(rng.getrandbits(32) for _ in range(6)) + (expansion,)
    return ((width, base, top, expansion), answers)


def half(word, mutation=None):
    """DAT_0071146c through CDQ / SUB EAX,EDX then SAR ECX,1 less 0x84."""
    fixed = word + 1 if word >= 0x80000000 else word
    if mutation == "x_sign_fix_dropped":
        fixed = word                                    # bug: the CDQ/SUB dropped

    def shift(value):
        """SAR ECX,1: the sign bit is kept."""
        signed = value - 0x100000000 if value >= 0x80000000 else value
        return (signed >> 1) & 0xFFFFFFFF

    shifted = shift(fixed)
    if mutation == "x_shift_logical":
        shifted = (fixed >> 1) & 0x7FFFFFFF             # bug: a logical shift
    elif mutation == "x_no_shift":
        shifted = fixed                                 # bug: the SAR dropped
    x = (shifted - 0x84) & 0xFFFFFFFF
    if mutation == "x_offset_zero":
        x = shifted                                     # bug: the -0x84 dropped
    elif mutation == "x_offset_sibling":
        x = (shifted - 0x80) & 0xFFFFFFFF               # bug: the sibling's 0x80
    return x


def colour(index, top, mutation=None):
    """0xbe then 0xcd less DAT_007a285c."""
    value = (COLOURS[index] - top) & 0xFFFFFFFF
    if mutation == "colour_no_top":
        value = COLOURS[index]                          # bug: the global not read
    elif mutation == "colour_sign_dropped":
        value = (COLOURS[index] + top) & 0xFFFFFFFF     # bug: the SUB read as an ADD
    elif mutation == "colour_constants_swapped":
        value = (COLOURS[1 - index] - top) & 0xFFFFFFFF  # bug: the two colours swapped
    return value


def model(case, answers, mutation=None):
    """What the function should do and leave behind."""
    width, base, top, expansion = case
    x = half(width, mutation)
    first, second = colour(0, top, mutation), colour(1, top, mutation)
    if mutation == "expansion_test_inverted":
        picked = STRING_IDS[2] if expansion != 0 else STRING_IDS[1]   # bug inverted
    elif mutation == "expansion_ignored":
        picked = STRING_IDS[1]                          # bug: the same id on both arms
    elif mutation == "string_id_sibling":
        picked = STRING_IDS[0]                          # bug: the first draw's id
    else:
        picked = STRING_IDS[1] if expansion != 0 else STRING_IDS[2]
    site_string2 = SITE_STRING2_LOD if picked == STRING_IDS[1] else SITE_STRING2_BASE
    ptr = (base + PTR_OFFSET) & 0xFFFFFFFF
    if mutation == "ptr_word_zero":
        ptr = 0                                         # bug: the global not read
    elif mutation == "ptr_offset_sibling":
        ptr = (base + SIBLING_PTR_OFFSET) & 0xFFFFFFFF  # bug: a wrong offset
    text1, text2 = answers[2], answers[3]
    if mutation == "string_answers_swapped":
        text1, text2 = text2, text1                     # bug: the wrong call's word
    fonts = ((SITE_FONT, ENTRY_ESP - 12, 1), (emu.RET_MAGIC, ENTRY_ESP, answers[0]))
    if mutation == "font_id_zero":
        fonts = ((SITE_FONT, ENTRY_ESP - 12, 0), fonts[1])     # bug: set_font(0)
    elif mutation == "font_restore_zero":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, 0))       # bug: the old id lost
    elif mutation == "font_restore_from_string":
        fonts = (fonts[0], (emu.RET_MAGIC, ENTRY_ESP, text1))   # bug: another word
    elif mutation == "tail_call_dropped":
        fonts = (fonts[0],)                              # bug: no restore at all
    strings = ((SITE_STRING1, STRING_IDS[0]), (site_string2, picked))
    if mutation == "site_second_call_sibling":
        strings = (strings[0], (SITE_STRING1, picked))   # bug: the first call's site
    draws = ((SITE_GLYPH1, x, first, ptr, text1, 0),
             (SITE_GLYPH2, x, second, ptr, text2, 0))
    if mutation == "glyph_site_sibling":
        draws = (draws[0], (SITE_GLYPH1,) + draws[1][1:])  # bug: the first call's site
    elif mutation == "final_word_one":
        draws = (draws[0], draws[1][:5] + (1,))         # bug: the last word not 0
    elif mutation == "call_sites_empty":
        draws = ()                                      # bug: no draw predicted
    words = [SENTINEL] * FRAME_WORDS
    words[I_SITE] = SENTINEL if mutation == "site_dropped" else SITE_GLYPH2
    words[I_PTR] = SENTINEL if mutation == "ptr_word_dropped" else ptr
    words[I_TEXT] = text2
    words[I_ZERO] = SENTINEL if mutation == "push_zero_dropped" else 0
    words[I_EDI] = SENTINEL if mutation == "edi_not_stored" else SAVED_EDI
    words[I_ESI] = SENTINEL if mutation == "esi_not_stored" else SAVED_ESI
    words[I_RET] = emu.RET_MAGIC
    eax = answers[1]
    if mutation == "returned_zero":
        eax = 0                                         # bug: EAX cleared
    elif mutation == "returned_string":
        eax = text1                                     # bug: another call's word
    elif mutation == "returned_incoming":
        eax = IN_EAX                                    # bug: EAX left alone
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *words),
        "fonts": fonts,
        "strings": strings,
        "draws": draws,
        "expansions": (SITE_EXPANSION,),
        "left": (width, base, top),
        "esp": ENTRY_ESP + (8 if mutation == "esp_tail_cleans" else 4),
        "eax": eax,
        "esi": 0 if mutation == "esi_not_restored" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_restored" else SAVED_EDI,
        "ebp": 0 if mutation == "ebp_clobbered" else SAVED_EBP,
    }


MUTATIONS = (
    "x_sign_fix_dropped", "x_shift_logical", "x_no_shift", "x_offset_zero",
    "x_offset_sibling", "colour_no_top", "colour_sign_dropped",
    "colour_constants_swapped", "expansion_test_inverted", "expansion_ignored",
    "string_id_sibling", "string_answers_swapped", "ptr_word_zero",
    "ptr_offset_sibling", "final_word_one", "font_id_zero", "font_restore_zero",
    "font_restore_from_string", "tail_call_dropped", "site_second_call_sibling",
    "glyph_site_sibling", "site_dropped", "ptr_word_dropped", "push_zero_dropped",
    "edi_not_stored", "esi_not_stored", "returned_zero", "returned_string",
    "returned_incoming", "esi_not_restored", "edi_not_restored", "ebp_clobbered",
    "esp_tail_cleans", "call_sites_empty",
)

KEYS = ("frame", "fonts", "strings", "draws", "expansions", "left", "esp", "eax",
        "esi", "edi", "ebp")


def check(seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        inputs, answers = case
        got = RIG.run(*inputs, answers=answers)
        want = model(inputs, answers, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={short(got[key])!r} want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def short(value):
    """A frame image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    return value


RIG = None


def main():
    global RIG
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    RIG = Rig(str(exe))
    difference = check(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} centred_text_pair")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()