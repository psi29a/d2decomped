# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fb5a0 (textbox_row_spacing) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textbox_row_spacing.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fb5a0

1. FUN_004fb5a0 (0x4fb5a0..0x4fb698) takes a font id in EAX, writes DAT_0072de90
   and answers with a dword. DAT_0072de90 is the extra space a kind-4 text box
   adds between rows: FUN_004fc7a0 reads it at 0x4fc8b5 into the box's +0xa8,
   and FUN_004fbab0 adds it to the font height for the row pitch.
2. The language id (FUN_00525150, language.md) picks the branch. Korean 7 and
   Chinese 9 call set_font (FUN_00502ef0) with the id, then read the current
   font's line height (FUN_00501a40, the TBL header byte +0xa) and store 8
   above 13, or 6 plus one above 7. The low path reads the height a second
   time to make the 6-plus-one test. Chinese then drops to 3 while
   DAT_00841b70 is nonzero: that flag is raised by the character screen through
   d2win_stub_4fb590 (FUN_0043ae30 stores 1, then 0).
3. Japanese 6 and Polish 10 store 4, or 0 with the flag up. The remaining
   languages store 4 and leave the flag alone.
4. Both CJK branches tail-jump back into set_font, with ECX holding the first
   call's answer, and hand that answer back. Stock set_font returns the id it
   was given, so the two calls carry the same id in a real run. Japanese
   returns what it stored. Polish and the default return without setting EAX,
   which by then holds the language id the failed getter test left there.
5. Five call sites pass a box's +0x94 font: FUN_004fbab0, FUN_004fbf30 (two),
   FUN_004fc2f0 and FUN_004fc7a0. The body has no assert path.

## The oracle

Three collaborators are hooked, each with the rule the disassembly and the
existing rows give: the language id, `set_font` (recording the ECX it is
called with and answering a configured dword) and the font line height. The
body is branching and stores, so each case writes DAT_00841b70, poisons
DAT_0072de90 and checks four observations against a Python model: the
stored spacing, the returned dword, the ordered list of font ids handed to
`set_font`, and the number of line-height reads.

The fixed cases cover the English default with the flag up and down, both
Polish and Japanese flag outcomes, the Korean and Chinese line-height steps
around 7 and 13 (including 13 and 14 exactly), a Chinese case where the flag
overrules a tall font, and a Korean case whose `set_font` answer differs from
the id so the tail call's argument is visible. Sixteen planted bugs are
checked: the language test dropped, both CJK thresholds moved, the low step
flattened and inverted, the Chinese flag ignored and inverted, the Japanese
and Polish flag rules wrong, both CJK return values taken from the wrong
register, `set_font` skipped or called once, the tail call's id dropped for
the original, the line-height read skipped, and the spacing store dropped.
Each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FB5A0
NAME = "textbox_row_spacing"

LANG_ID = 0x525150          # the language id (language.md), DAT_008829ec
SET_FONT = 0x502EF0         # set_font: ECX the font id (names.tsv)
LINE_HEIGHT = 0x501A40      # the current font's TBL header byte +0xa

SPACING = 0x72DE90          # DAT_0072de90, the extra row spacing
FLAG = 0x841B70             # DAT_00841b70, raised by the character screen

JPN, KOR, CHI, POL = 6, 7, 9, 10
TALL_AT = 13                # a line height above this stores HIGH_SPACING
WIDE_AT = 7                 # a line height above this adds one to BASE_SPACING
BASE_SPACING = 6
HIGH_SPACING = 8
PLAIN_SPACING = 4           # the step for Polish, Japanese and the rest
FLAG_SPACING = 3            # the Chinese step while DAT_00841b70 is up

CALL_LIMIT = 2000
POISON = 0xA5A5A5A5
FLAGGED = 0x2A2A2A2A        # a nonzero flag the code only tests against zero


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """One emulator for many runs: the hooks are registered once and read the
    per-case state the run sets before calling."""

    def __init__(self, machine):
        self.machine = machine
        self.lang = 0
        self.height = 0
        self.answer = 0
        self.fonts = []
        self.heights = 0

    def install(self):
        m = self.machine

        def lang_get(e):
            return self.lang

        def set_font(e):
            self.fonts.append(_u32(e.mu.reg_read(UC_X86_REG_ECX)))
            return self.answer

        def line_height(e):
            self.heights += 1
            return self.height

        m.hook(LANG_ID, lang_get, 0)
        m.hook(SET_FONT, set_font, 0)
        m.hook(LINE_HEIGHT, line_height, 0)

    def reset(self):
        self.fonts = []
        self.heights = 0


def build(machine, seed, **overrides):
    """The language, the flag, the line height and the font id; the hook
    answers come from them."""
    rng = random.Random(seed)
    cfg = dict(
        lang=rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13)),
        flag=rng.choice((0, 0, 1, FLAGGED)),
        height=rng.choice((0, 1, 6, 7, 8, 9, 12, 13, 14, 20, 40, 255)),
        font_id=rng.randrange(4),
        font_answer=None,
    )
    cfg.update(overrides)
    if cfg["font_answer"] is None:                    # stock set_font answers the id
        cfg["font_answer"] = cfg["font_id"]
    machine.w32(SPACING, POISON)
    machine.w32(FLAG, _u32(cfg["flag"]))
    return cfg


def model(cfg, claim=None):
    """What the run should look like, from the disassembly; a claim plants one
    wrong rule so the real code has to disagree with it."""
    lang = cfg["lang"]
    flag = _u32(cfg["flag"]) != 0
    height = cfg["height"]
    font_id = _u32(cfg["font_id"])
    answer = _u32(cfg["font_answer"])
    fonts = []
    heights = 0

    if claim == "language_ignored":                  # the language test dropped
        lang = -1

    if lang in (KOR, CHI):
        if claim != "set_font_skipped":
            fonts.append(font_id)
        tall = height > (TALL_AT + 1 if claim == "korean_threshold_14" else TALL_AT)
        if claim == "korean_low_flat":
            low = BASE_SPACING
        elif claim == "korean_low_test_inverted":
            low = BASE_SPACING + (1 if height <= WIDE_AT else 0)
        else:
            low = BASE_SPACING + (1 if height > WIDE_AT else 0)
        spacing = HIGH_SPACING if tall else low
        if claim == "line_height_skipped":           # the height is never read
            spacing = HIGH_SPACING
            heights = 0
        else:
            heights = 1 if tall else 2               # the low path reads it a second time
        if lang == CHI:
            raised = (flag == 0) if claim == "chi_flag_test_swapped" else flag
            if raised and claim != "chi_flag_ignored":
                spacing = FLAG_SPACING
        if claim != "set_font_called_once":
            fonts.append(font_id if claim == "set_font_id_dropped" else answer)
        return spacing, answer, tuple(fonts), heights

    if lang == JPN:
        spacing = (PLAIN_SPACING if flag else 0) if claim == "jpn_flag_inverted" \
            else (0 if flag else PLAIN_SPACING)
        return spacing, (font_id if claim == "jpn_returns_font_id" else spacing), (), 0

    # Both paths below leave EAX holding the language id: the last call before
    # the return is the getter whose test just failed.
    if lang == POL:
        spacing = PLAIN_SPACING if (claim == "pol_flag_ignored" or not flag) else 0
        return spacing, (spacing if claim == "pol_returns_stored" else lang), (), 0

    spacing = 5 if claim == "default_spacing_five" else PLAIN_SPACING
    if claim == "spacing_write_dropped":
        spacing = POISON                             # the store never lands
    return spacing, lang, (), 0


def verify(machine, rig, cfg, claim=None):
    rig.lang = cfg["lang"]
    rig.height = cfg["height"]
    rig.answer = _u32(cfg["font_answer"])
    rig.reset()

    answer = machine.call(FUNC, regs={"eax": _u32(cfg["font_id"])}, limit=CALL_LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise CaseFailure(f"{cfg!r}: did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"{cfg!r}: left ESP at 0x{esp:08x}")
    got = _u32(answer)
    spacing = _u32(machine.r32(SPACING))
    want = model(cfg, claim)
    seen = (spacing, got, tuple(rig.fonts), rig.heights)
    problems = [f"{name}: {g} != {w}" for name, g, w
                in zip(("spacing", "eax", "fonts", "heights"), seen, want, strict=True) if g != w]
    if problems:
        raise CaseFailure(f"{cfg!r}: " + "; ".join(problems))


FIXED = (
    ("english_plain", dict(lang=0, flag=0, height=10, font_id=1)),
    ("english_flagged", dict(lang=0, flag=FLAGGED, height=10, font_id=1)),
    ("polish_plain", dict(lang=POL, flag=0, height=10, font_id=2)),
    ("polish_flagged", dict(lang=POL, flag=FLAGGED, height=10, font_id=2)),
    ("japanese_plain", dict(lang=JPN, flag=0, height=10, font_id=3)),
    ("japanese_flagged", dict(lang=JPN, flag=FLAGGED, height=10, font_id=3)),
    ("korean_short", dict(lang=KOR, flag=0, height=5, font_id=1)),
    ("korean_step", dict(lang=KOR, flag=0, height=8, font_id=1)),
    ("korean_below_tall", dict(lang=KOR, flag=0, height=13, font_id=0)),
    ("korean_tall", dict(lang=KOR, flag=0, height=14, font_id=0)),
    ("korean_answer_other", dict(lang=KOR, flag=0, height=10, font_id=1, font_answer=0x1234)),
    ("chinese_plain", dict(lang=CHI, flag=0, height=10, font_id=2)),
    ("chinese_flagged", dict(lang=CHI, flag=FLAGGED, height=10, font_id=2)),
    ("chinese_tall_flagged", dict(lang=CHI, flag=1, height=40, font_id=0)),
    ("language_thirteen", dict(lang=13, flag=0, height=255, font_id=0)),
    ("korean_short_answer_other", dict(lang=KOR, flag=0, height=5, font_id=1, font_answer=9)),
)

CLAIMS = (
    "language_ignored",
    "korean_threshold_14",
    "korean_low_flat",
    "korean_low_test_inverted",
    "chi_flag_ignored",
    "chi_flag_test_swapped",
    "jpn_flag_inverted",
    "pol_flag_ignored",
    "jpn_returns_font_id",
    "pol_returns_stored",
    "set_font_skipped",
    "set_font_called_once",
    "set_font_id_dropped",
    "line_height_skipped",
    "default_spacing_five",
    "spacing_write_dropped",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for _name, overrides in FIXED:
                cfg = build(machine, args.seed + 900000, **overrides)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()
