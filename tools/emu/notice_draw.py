# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the notice draw FUN_0048bc10 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python notice_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048bc10

FUN_0048bc10 (`0x48bc10..0x48bd78`, no arguments, plain `RET`) draws the recipe-scroll notice: its
art in four frames and its text under font 4.

    0048bc16  call 0x44dcc0 / test eax,eax / je done      ; is_expansion: a non-English game stops here
    0048bc28  call 0x4538d0 with ECX 0x25                  ; the UI state, and zero stops here too
    0048bc36  mov esi,[0x7bce8c]                           ; the cached cel handle ...
    0048bc40  call 0x4520c0 with ECX 0x6d9d80               ; ... else ui_dc6_load("menu\\recipescroll")
             and a null answer leaves without drawing
    0048bc5a..0048bc62   a 0x48-byte descriptor is memset to zero (the CRT's own, left running), its
                         +0x34 gets the cel handle
    0048bca0  call 0x4f6480 four times                      ; renderer slot +0x84 through it, colour -1,
                         mode 5 and a final 0: frame 0 at DAT_007a2858 by [DAT_00711470] - 0xe0,
                         frame 1 0x100 further along x, frame 2 on the bottom row ([...] - 0x30) and
                         frame 3 at both
    0048bd3f  call 0x502ef0 with ECX 4                      ; font 4, its answer kept ...
    0048bd68  call 0x502320                                 ; ... for the text at [DAT_007bcea4], drawn
                         with ECX 0x7bcea8, EDX DAT_007a2858 + 0x50 and the stack word
                         0x82 - DAT_007a285c
    0048bd6f  call 0x502ef0                                 ; then the font it kept goes back

The frame a descriptor draws sits at its +0 and the cel it draws at its +0x34, the pair
[cel-descriptor-draw.md](../../../docs/research/re/cel-descriptor-draw.md) reads for `FUN_0047e860`.

## The oracle

Every gate is answered from the case: `is_expansion`, the UI state and the cel load, with the cache at
`DAT_007bce8c` planted either holding a handle or empty. game.exe builds its own descriptor and keeps
its own cache; `FUN_004f6480`, `set_font` and the text draw are hooked to record what they are handed,
reading the descriptor's two words out of memory where the art is concerned, and the CRT `memset` runs
for real. The model derives the same rows in the same order, then diffs them against the run.

`--mutation-check` bends the model one defect at a time and requires each to fail; the fixed cases go
first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48BC10
STOCK = bytes.fromhex("558bec")        # push ebp; mov ebp,esp
assert len(STOCK) == 3, f"STOCK is {len(STOCK)} bytes"

EXPANSION = 0x44DCC0         # is_expansion (names.tsv), the first gate
UI_STATE = 0x4538D0          # the UI state getter; ECX an index (net-packets.md:1063)
STATE_INDEX = 0x25           # the index it is asked with (0x48bc23)
DC6_LOAD = 0x4520C0          # ui_dc6_load(ECX a name under DATA\\GLOBAL\\UI\\)
DC6_NAME_G = 0x6D9D80        # "menu\\recipescroll", read out of the image
CACHE_G = 0x7BCE8C           # the cel handle it caches
SCREEN_G = 0x711470          # the screen height (as in H181's chat draw)
PANEL_X_G = 0x7A2858         # the panel spot's x (hireling.md)
PANEL_WORD_G = 0x7A285C      # and the word subtracted from the screen to reach a row
TEXT_G = 0x7BCEA4            # the notice's own text, read as a pointer (names.tsv)
MEMSET = 0x681EF0            # the CRT's memset, left running
CEL_DRAW = 0x4F6480          # renderer slot +0x84: six words, ret 0x18
SET_FONT = 0x502EF0          # set_font(ECX an id), its answer the font it replaces
TEXT_DRAW = 0x502320         # the text draw: three words and a height-free style word, ret 0xc
DESCRIPTOR_CEL = 0x34        # where the descriptor carries the cel (cel-descriptor-draw.md)
DESCRIPTOR_FRAME = 0x0       # and the frame it draws
TOP_ROW_GAP = 0xE0           # the top row sits at the screen height less this (0x48bc7c)
BOTTOM_ROW_GAP = 0x30        # and the bottom row at less 0x30 (0x48bcea)
COLUMN_STEP = 0x100          # the second column's offset in x (0x48bcc3)
FRAMES = ((0, 0, TOP_ROW_GAP), (1, COLUMN_STEP, TOP_ROW_GAP),
          (2, 0, BOTTOM_ROW_GAP), (3, COLUMN_STEP, BOTTOM_ROW_GAP))
DRAW_COLOUR = 0xFFFFFFFF     # the word pushed at 0x48bc7a: -1 as a dword
DRAW_MODE = 5                # and at 0x48bc78
TEXT_FONT = 4                # the font the text goes out under (0x48bd3a)
TEXT_STYLE_SLOT = 0x7BCEA8   # the address handed to the text draw in ECX (0x48bd63)
TEXT_X_STEP = 0x50           # the panel offset it adds (0x48bd60)
TEXT_ROW_BASE = 0x82         # and the base its row subtracts DAT_007a285c from (0x48bd53)


class CaseFailure(Exception):
    pass


class World:
    """One emulator's hooks: the gates' answers, the cel load, the art, the font and the text."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.expansion = 0
        self.state_answer = 0
        self.load_answer = 0
        self.kept_font = 0
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(EXPANSION, self._expansion, 0)
        machine.hook(UI_STATE, self._state, 0)
        machine.hook(DC6_LOAD, self._load, 0)
        machine.hook(CEL_DRAW, self._cel_draw, 6)
        machine.hook(SET_FONT, self._font, 0)
        machine.hook(TEXT_DRAW, self._text, 3)

    def _expansion(self, event):
        """is_expansion: the case's answer."""
        return self.expansion

    def _state(self, event):
        """The UI state: the index it was asked with and the case's answer."""
        index = event.mu.reg_read(emu.UC_X86_REG_ECX)
        self.log.append(("state", index))
        return self.state_answer

    def _load(self, event):
        """ui_dc6_load: the name it was handed and the handle the case plants."""
        name = event.cstr(event.mu.reg_read(emu.UC_X86_REG_ECX))
        self.log.append(("load", name))
        return self.load_answer

    def _cel_draw(self, event):
        """Renderer slot +0x84: the descriptor's frame and cel, then its four words."""
        machine = self.machine
        descriptor = event.arg(0)
        self.log.append(("cel", machine.r32(descriptor + DESCRIPTOR_FRAME),
                         machine.r32(descriptor + DESCRIPTOR_CEL), event.arg(1), event.arg(2),
                         event.arg(3), event.arg(4), event.arg(5)))
        return 0

    def _font(self, event):
        """set_font: the id it is given, and the font it replaces."""
        self.log.append(("font", event.mu.reg_read(emu.UC_X86_REG_ECX)))
        return self.kept_font

    def _text(self, event):
        """The text draw: ECX, EDX and its three words."""
        registers = event.mu
        self.log.append(("text", registers.reg_read(emu.UC_X86_REG_ECX),
                         registers.reg_read(emu.UC_X86_REG_EDX), event.arg(0), event.arg(1),
                         event.arg(2)))
        return 0


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def expected(machine, before, case):
    """The rows one case should record.

    `before` carries the four globals as they stood before the call: game.exe writes the cel cache
    back into DAT_007bce8c itself, so reading it afterwards would show the load's own answer.
    """
    log = []
    screen, panel_x, panel_word, cached = before
    if not case["expansion"] and not claim_on(case, "expansion_gate_dropped"):
        return log
    log.append(("state", STATE_INDEX))
    if not case["state_answer"] and not claim_on(case, "state_gate_dropped"):
        return log
    cel = cached
    if not cel or claim_on(case, "cache_ignored"):
        log.append(("load", machine.cstr(DC6_NAME_G)))
        cel = case["load_answer"]
    if not cel and not claim_on(case, "null_cel_draws_anyway"):
        return log
    for frame, step, gap in FRAMES:
        drawn_frame = 0 if claim_on(case, "frames_all_zero") else frame
        x_step = 0 if claim_on(case, "second_column_not_offset") else step
        y_gap = gap
        if claim_on(case, "rows_at_the_top"):
            y_gap = TOP_ROW_GAP
        elif claim_on(case, "rows_swapped"):
            y_gap = BOTTOM_ROW_GAP if gap == TOP_ROW_GAP else TOP_ROW_GAP
        colour = 0 if claim_on(case, "draw_colour_zero") else DRAW_COLOUR
        mode = 6 if claim_on(case, "draw_mode_bent") else DRAW_MODE
        row_y = (screen + panel_word - y_gap) & 0xFFFFFFFF   # the lea at 0x48bc7c and its three again
        log.append(("cel", drawn_frame, cel, (panel_x + x_step) & 0xFFFFFFFF, row_y, colour, mode, 0))
    log.append(("font", TEXT_FONT))
    row = ((panel_word + TEXT_ROW_BASE) if claim_on(case, "text_row_added")
           else (TEXT_ROW_BASE - panel_word) & 0xFFFFFFFF)
    log.append(("text", TEXT_STYLE_SLOT,
                (panel_x + (0 if claim_on(case, "text_x_step_dropped") else TEXT_X_STEP))
                & 0xFFFFFFFF, row, machine.r32(TEXT_G), 0))
    if not claim_on(case, "font_not_restored"):
        log.append(("font", case["kept_font"]))
    return log


def verify(machine, world, case, claim=None):
    """Run the draw and diff its rows against the model."""
    planted = dict(case)
    planted["claim"] = claim
    machine.w32(CACHE_G, case["cached"])
    machine.w32(SCREEN_G, case["screen"])
    machine.w32(PANEL_X_G, case["panel_x"])
    machine.w32(PANEL_WORD_G, case["panel_word"])
    machine.w32(TEXT_G, case["text_pointer"])
    world.expansion = case["expansion"]
    world.state_answer = case["state_answer"]
    world.load_answer = case["load_answer"]
    world.kept_font = case["kept_font"]
    world.log.clear()
    before = (machine.r32(SCREEN_G), machine.r32(PANEL_X_G), machine.r32(PANEL_WORD_G),
              machine.r32(CACHE_G))
    machine.call(FUNC, limit=60_000)
    want = expected(machine, before, planted)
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


def make(seed, **overrides):
    """A case: three gate answers, a cached handle and the screen's own numbers."""
    rng = random.Random(seed)
    case = {"seed": seed, "expansion": 1, "state_answer": 1, "cached": rng.choice((0, 0x2f00c0)),
            "load_answer": rng.choice((0, 0x31a40, 0x44c80)), "screen": rng.choice((480, 600, 768)),
            "panel_x": rng.randrange(0, 200), "panel_word": rng.randrange(-0x200, 0x40),
            "text_pointer": rng.choice((0x6f1234, 0x704a0, 0)), "kept_font": rng.choice((0, 1, 3)),
            "claim": None}
    case.update(overrides)
    return case


FIXED = (
    ("a_non_expansion_game", {"expansion": 0}),
    ("the_state_refuses", {"state_answer": 0}),
    ("an_uncached_cel", {"cached": 0, "load_answer": 0x31a40}),
    ("a_load_that_fails", {"cached": 0, "load_answer": 0}),
    ("the_cached_cel", {"cached": 0x2f00c0}),
    ("narrow_screen", {"screen": 480, "panel_word": 0, "panel_x": 0}),
    ("a_wide_panel", {"screen": 768, "panel_word": -0x100, "panel_x": 0xff}),
)

CLAIMS = ("expansion_gate_dropped", "state_gate_dropped", "cache_ignored", "null_cel_draws_anyway",
          "frames_all_zero", "second_column_not_offset", "rows_at_the_top", "rows_swapped",
          "draw_colour_zero", "draw_mode_bent", "text_x_step_dropped", "text_row_added",
          "font_not_restored")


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

    machine = emu.Emu(str(exe))
    world = World(machine)

    fixed = []
    for index, (name, overrides) in enumerate(FIXED):
        case = make(640_000 + index * 57, **overrides)
        run_case(machine, world, case)
        fixed.append((name, case))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        case = make(seed + made)
        run_case(machine, world, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} notice_draw ({len(fixed)} of them fixed)")

    if args.mutation_check:
        for claim in CLAIMS:
            caught, probe = False, 0
            while not caught and probe < 60:      # the fixed cases first, then random probes
                if probe < len(fixed):
                    case, label = fixed[probe][1], f"fixed {fixed[probe][0]}"
                else:
                    step = seed + 9_000 + probe
                    case = make(step)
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