# SPDX-License-Identifier: GPL-3.0-or-later
r"""Check the skill tree hover tip FUN_004ab630 in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skilltree_hover_tip.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ab630

FUN_004ab630 (`0x4ab630..0x4ab7a9`, no arguments, plain `RET`) draws one string
by id when the cursor sits over the close button of one skill tree tab. Its
state word is DAT_00724ce0, which FUN_004ab530 writes from the tab offsets at
DAT_00724ce4: −0x95 gives 1, −0xdc gives 2 and −0x131 gives 3 (0x4ab550..0x4ab580),
the three x gaps this function then repeats.

    004ab630  mov eax,[0x724ce0] / cmp eax,1 ... cmp eax,2 ... cmp eax,3   ; any other state leaves
    004ab63d..004ab68a   x = [0x71146c] - [0x7a2858] - (0x95 or 0xdc) and the bottom
                        y = [0x7a285c] + [0x711470] - 0x3f; the cursor, read through
                        FUN_00468730 / FUN_00468740 (the globals DAT_007a6ab0 and
                        DAT_007a6aac, which this oracle plants), has to sit inside
                        that 0x22 wide by 0x22 high box (every compare signed)
    004ab75a  push 0x22 / push 0x22 / call 0x4ab5f0                          ; state 3 asks the same
             test eax,eax / je done                                          ; question through the
                                                                              ; bounds helper instead
    004ab6a7..004ab6b6 (and 0x4ab72a, 0x4ab783)   push 1 / push 0 / push ([0x7a285c] + [0x711470] - 0x62)
                                                  and x = [0x71146c] - [0x7a2858] - (0x86, 0xcd or 0x122)
    004ab797  mov ecx,0x1030 / call 0x524a30                                  ; the string by id ...
    004ab7a0  call 0x502280                                                    ; ... and its draw: ECX
             ret                                                                ; the text, EDX its x,
                                                                              ; three words it pops

The bounds helper `FUN_004ab5f0` (skill-tree.md "Close control") tests inclusive
bounds of width and height 0x22 around an x in EAX and a bottom in EBX.

## The oracle

The state word, the screen's two words, the panel's two words and the cursor's
two globals are planted; `FUN_00468730`, `FUN_00468740` and the bounds helper
then run for real on them. The string by id is hooked to plant a text pointer,
and the draw (which pops three words) is hooked to record its text, its x and
those three words. The model derives the same rows, then diffs them against the
run: no row at all when the state or the box says no.

`--mutation-check` bends the model one defect at a time and requires each to
fail; the fixed cases go first so `--count 1` reaches them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4AB630
STOCK = bytes.fromhex("a1e04c7200")     # mov eax,[0x724ce0]
assert len(STOCK) == 5, f"STOCK is {len(STOCK)} bytes"

STATE_G = 0x724CE0            # the tab state FUN_004ab530 writes (1, 2 or 3)
WIDTH_G = 0x71146C            # the screen's width
HEIGHT_G = 0x711470           # and its height
PANEL_X_G = 0x7A2858          # the panel spot's x (hireling.md)
PANEL_Y_G = 0x7A285C          # and the word added to the screen height for a row
CURSOR_X_G = 0x7A6AB0         # FUN_00468730 reads this
CURSOR_Y_G = 0x7A6AAC         # FUN_00468740 reads this
STRING_ID = 0x1030            # the string this tip shows (0x4ab792)
BOX_WIDTH = 0x22              # the box's width and height (0x4ab5f0 and the inline tests)
BOTTOM_GAP = 0x3F             # the bottom sits at panel y + screen height - this (0x4ab654)
TEXT_ROW_GAP = 0x62           # and the drawn row at less this (0x4ab6ab)
BOX_BASES = {1: 0x95, 2: 0xDC, 3: 0x131}        # the x the box starts at, per state
TEXT_X = {1: 0x86, 2: 0xCD, 3: 0x122}           # and the x the string is drawn at

MASK = 0xFFFFFFFF


def wrap(value):
    """A dword result, as the CPU would leave it."""
    return value & MASK


def signed(value):
    """The same dword read as a signed word; every compare here is signed."""
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


class CaseFailure(Exception):
    pass


class World:
    """One emulator's hooks: the string by id plants a pointer, the draw records itself."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.text_pointer = 0x6F1234
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} head bytes "
                             f"the oracle reads")
        machine.hook(0x524A30, self._string, 0)      # tbl_string_by_id: ECX the id
        machine.hook(0x502280, self._text, 3)        # its draw: three words it pops

    def _string(self, event):
        """The string by id and the pointer this case plants for it."""
        registers = event.mu
        self.log.append(("string", registers.reg_read(emu.UC_X86_REG_ECX)))
        return self.text_pointer

    def _text(self, event):
        """Its draw: the text, the x in EDX and the three words the caller pushed."""
        registers = event.mu
        self.log.append(("text", registers.reg_read(emu.UC_X86_REG_ECX),
                         wrap(registers.reg_read(emu.UC_X86_REG_EDX)), event.arg(0), event.arg(1),
                         event.arg(2)))
        return 0


def claim_on(case, name):
    """Whether this run plants that defect in the model."""
    return case.get("claim") == name


def expected(case):
    """The rows one case should record: nothing at all when no tip goes out."""
    state = case["state"]
    if state not in BOX_BASES and not claim_on(case, "state_ignored"):
        return []
    known = state if state in BOX_BASES else 1
    base_gap = BOX_BASES[known]
    if claim_on(case, "x_base_offsets_swapped") and known == 2:
        base_gap = BOX_BASES[1]
    elif claim_on(case, "x_base_offsets_swapped") and known == 1:
        base_gap = BOX_BASES[2]
    left = wrap(case["width"] - case["panel_x"] - base_gap)
    bottom = wrap(case["panel_y"] + case["height"] - BOTTOM_GAP)
    if claim_on(case, "bottom_gap_misread"):
        bottom = wrap(case["panel_y"] + case["height"] - 0x63)
    window = 0x18 if claim_on(case, "window_width_misread") else BOX_WIDTH
    width_g = case["width"] if not claim_on(case, "screen_words_swapped") else case["height"]
    panel_x_g = case["panel_x"] if not claim_on(case, "panel_words_swapped") else case["panel_y"]
    left = wrap(width_g - panel_x_g - base_gap)
    cursor_x = case["cursor_y"] if claim_on(case, "cursor_words_swapped") else case["cursor_x"]
    cursor_y = case["cursor_x"] if claim_on(case, "cursor_words_swapped") else case["cursor_y"]
    inside = (signed(cursor_x) >= signed(left) and signed(cursor_x) <= signed(wrap(left + window))
              and signed(cursor_y) >= signed(wrap(bottom - window))
              and signed(cursor_y) <= signed(bottom))
    if not inside and not claim_on(case, "box_tests_skipped"):
        return []
    identifier = 0x1031 if claim_on(case, "string_id_misread") else STRING_ID
    text_x = wrap(case["width"] - case["panel_x"] - TEXT_X[known])
    if claim_on(case, "draw_x_follows_the_test_base"):
        text_x = left
    row = wrap(case["panel_y"] + case["height"] - TEXT_ROW_GAP)
    if claim_on(case, "draw_row_taken_from_the_bottom"):
        row = bottom
    words = [1, 0, row] if claim_on(case, "text_word_order_swapped") else [row, 0, 1]
    return [("string", identifier), ("text", case["text_pointer"], text_x, *words)]


def verify(machine, world, case, claim=None):
    """Run the tip and diff its rows against the model."""
    planted = dict(case)
    planted["claim"] = claim
    machine.w32(STATE_G, case["state"])
    machine.w32(WIDTH_G, case["width"])
    machine.w32(HEIGHT_G, case["height"])
    machine.w32(PANEL_X_G, case["panel_x"])
    machine.w32(PANEL_Y_G, case["panel_y"])
    machine.w32(CURSOR_X_G, case["cursor_x"])
    machine.w32(CURSOR_Y_G, case["cursor_y"])
    world.text_pointer = case["text_pointer"]
    world.log.clear()
    machine.call(FUNC, limit=60_000)
    want = expected(planted)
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
    """A case: a state, the screen's and panel's words, a cursor spot and a text pointer."""
    rng = random.Random(seed)

    state = rng.choice((1, 2, 3, 0, 4))
    case = {"seed": seed, "state": state, "width": rng.choice((800, 640, 1024)),
            "height": rng.choice((600, 480, 768)), "panel_x": wrap(rng.randrange(-0x100, 0x40)),
            "panel_y": wrap(rng.randrange(-0x200, 0x40)), "text_pointer": rng.choice((0x6F1234, 0))}
    base = BOX_BASES.get(state if state in BOX_BASES else 1, 0x95)
    centre_x = wrap(case["width"] - case["panel_x"] - base + 0x10)
    centre_y = wrap(case["panel_y"] + case["height"] - BOTTOM_GAP - 0x10)
    if rng.randrange(4):          # most cases sit inside the box, some just off an edge
        case["cursor_x"] = wrap(centre_x + rng.randrange(-0x10, 0x20))
        case["cursor_y"] = wrap(centre_y + rng.randrange(-0x10, 0x20))
    else:
        case["cursor_x"] = wrap(centre_x + rng.choice((-0x40, 0x60)))
        case["cursor_y"] = wrap(centre_y + rng.choice((-0x40, 0x60)))
    case.update(overrides)
    return case


FIXED = (
    ("the_first_tabs_tip", {"state": 1}),
    ("the_second_tabs_tip", {"state": 2}),
    ("the_third_tabs_tip", {"state": 3}),
    ("a_state_no_tab_writes", {"state": 0}),
    ("a_state_above_three", {"state": 4}),
    ("the_cursor_off_the_box", {"state": 2, "cursor_x": 0x10, "cursor_y": 0x20}),
    ("a_narrow_screen", {"state": 3, "width": 640, "height": 480, "panel_y": wrap(-0x14)}),
)

CLAIMS = ("state_ignored", "box_tests_skipped", "window_width_misread", "bottom_gap_misread",
          "x_base_offsets_swapped", "screen_words_swapped", "panel_words_swapped",
          "cursor_words_swapped", "string_id_misread", "draw_x_follows_the_test_base",
          "draw_row_taken_from_the_bottom", "text_word_order_swapped")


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
    print(f"ok: {made} cases for FUN_{FUNC:08x} skilltree_hover_tip ({len(fixed)} of them fixed)")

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