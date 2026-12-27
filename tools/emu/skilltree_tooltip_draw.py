# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x4ab310 skill-tree tooltip of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python skilltree_tooltip_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004ab310

`FUN_004ab310` (0x4ab310..0x4ab52b, `RET 4`) draws the tooltip of one skill-tree entry. Its single stack
argument is the kind of panel asking; the cursor comes from two globals through one-instruction getters:

    004ab319  call 0x468730 / MOV edi,eax   ; the cursor's x, DAT_0x7a6ab0 (cursor-in-offset-rect.md)
    004ab320  call 0x468740 / MOV esi,eax   ; ... its y, DAT_0x7a6aac
    004ab338  call 0x4fb180                 ; no pushes: the three stack words above it are this frame's
                                            ; EDI, ESI and EBX, so the colour is asked for (x, y, 0)
    004ab33d  MOV byte ptr [0x7c0c50],al    ; ... and only its low byte survives to the draw

The column test and the row bands then pick one of three strings, each drawn beside a box:

    004ab342  MOV eax,[0x71146c] / SUB eax,[0x7a2858]   ; the screen width less its origin x
    004ab34d  LEA ecx,[eax - 0x59] / CMP edi,ecx        ; ... and the cursor's x against it minus 0x59:
    004ab358  ADD eax,1 / CMP edi,eax                   ; the window runs up to width - origin x + 1; outside
                                            ; it nothing is drawn at all
    004ab363  MOV eax,[ebp + 8]                         ; past here EDI stands for 1 on every path
    004ab429  LEA eax,[oy + h - 0x108]                  ; the row edges are origin y plus screen height
    004ab41e  LEA ecx,[edx + edi - 0x9c]                ; less one of 0x9c, 0x108, 0x174 and 0x30
    004ab46d  MOV ecx,edi / CALL 0x502ef0               ; the font is set once, with 1, drawn or not
    004ab49c  PUSH 6 / PUSH colour / PUSH 0x14 / PUSH 0x5a
              LEA edx,[ebx + 5] / SUB ecx,0x59 / CALL 0x46efd0   ; a box at (width - origin x - 0x59, edge + 5)
    004ab4ae  MOV ecx,0x1082 / CALL 0x524a30            ; then the string of whichever band was taken ...
    004ab4c8  PUSH eax / PUSH 0x5a / LEA edx,[ebx + 0x14] / CALL 0x4a7080   ; ... centred in that box

One flag is ever set, and it says which: `[ebp-0xc]` with the near edge (origin y + height - 0x108) draws
string 0x1081, `[ebp-0x10]` with the far edge (- 0x174) draws 0x1080 and `[ebp-8]` with the top edge
(- 0x9c) draws 0x1082. Kind one reads a near band and a far band; kinds two and three each read a first
band and a top band, over different edges, and any other kind draws nothing. The three text calls pass the
centring width first (`PUSH 0x5a`) and the string second, over a `PUSH 0` laid down before the string
lookup; `FUN_004a7080` pops all three (`RET 0xc`) and centres in the box's own width. Only caller
`FUN_004ac690`; names.tsv has this function as `skilltree_tooltip_draw`.

## The oracle

The five callees are hooked, so no palette or font table is needed: each records its registers and stack
words in order, the colour lookup answers a word whose high byte the slot drops and the string lookup answers
from the id it was handed. Named cases cover a kind this body does not read, both ends of the column test and
every band of kinds one, two and three; random cases put the cursor on an edge or next to one.
`--mutation-check` plants one defect at a time in the model and requires each of them to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as x86

import emu

FUNC = 0x4AB310
NAME = "skilltree_tooltip_draw"
STOCK = bytes.fromhex("558BEC83EC10535657")   # push ebp; mov ebp,esp; sub esp,0x10; push ebx/esi/edi

WIDTH = 0x71146C                              # the screen width
HEIGHT = 0x711470                             # ... its height
ORIGIN_X = 0x7A2858                           # and the offsets these coordinates are read against
ORIGIN_Y = 0x7A285C
CURSOR_X = 0x7A6AB0                           # FUN_00468730 answers this dword ...
CURSOR_Y = 0x7A6AAC                           # ... and FUN_00468740 that one
COLOUR_SLOT = 0x7C0C50                        # the one byte of the colour that survives to the draw

COLOUR_FIND = 0x4FB180                        # nearest palette entry; here over three zeros
SET_FONT = 0x502EF0                           # thiscall over no stack word
RECT_DRAW = 0x46EFD0                          # width, height, colour, mode over x in ECX and y in EDX
CENTRED_TEXT = 0x4A7080                       # centring width, string, zero; RET 0xc
STRING_TEXT = 0x524A30                        # thiscall over a string id, returns its text

# what each hooked callee is given: the stack words it pops, and the registers this body leaves it meaningful
HOOKS = ((COLOUR_FIND, 3, "colour", (), (0, 1, 2)),
         (SET_FONT, 0, "font", ("ecx",), ()),
         (RECT_DRAW, 4, "box", ("ecx", "edx"), (0, 1, 2, 3)),
         (CENTRED_TEXT, 3, "text", ("ecx", "edx"), (0, 1, 2)),
         (STRING_TEXT, 1, "string", ("ecx",), (0,)))

COLOUR_ANSWER = 0x01A5                        # what the hooked colour lookup answers; the slot keeps its low byte
COLOUR_WORDS = (0, 0, 0)                       # the three zeros this body pushes for that call
STRING_BASE = 0x2B46                          # ... and the string lookup builds its answer from an id

BOX_WIDTH = 0x5A                              # the box's width, and the centring width it hands on
BOX_HEIGHT = 0x14
BOX_MODE = 6
COLUMN_LOW, COLUMN_HIGH = 0x59, 1            # the cursor's x window runs from
                                            # width - origin x - 0x59 up to width - origin x + 1
NEAR_EDGE, FAR_EDGE, TOP_EDGE, FLOOR_EDGE = 0x108, 0x174, 0x9C, 0x30   # the row edges' constants
BOX_ROW_STEP, TEXT_ROW_STEP = 5, 0x14         # where the box and its string sit against that edge

NEAR_BAND, FAR_BAND, TOP_BAND = "near", "far", "top"
TEXT_IDS = {TOP_BAND: 0x1082, NEAR_BAND: 0x1081, FAR_BAND: 0x1080}

CALL_LIMIT = 4000                             # no loop in this body reaches it
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

# geometry to try; the first is the 800x600 pair store.md records for these two offsets
GEOMETRY = ((800, 600, 80, -60), (640, 480, 0, 0), (800, 600, 0x1F4, 0x28), (320, 200, 8, -8))
NAMED_SHAPE = (800, 600, 80, -60)


class CaseFailure(Exception):
    """One case whose calls or colour slot are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it: the signed value of those 32 bits."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


class Rig:
    """One emulator for many runs; its five callees hooked to record."""

    def __init__(self, machine):
        head = bytes(machine.read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        self.machine = machine
        self.calls = []
        for addr, words, name, registers, given in HOOKS:
            machine.hook(addr, self.catcher(name, registers, given), words)

    def catcher(self, name, registers, given):
        """A handler that appends one call's registers and stack words."""
        def captured(current):
            """Record the call; the two readers answer a word of their own."""
            kept = tuple(wrap(current.mu.reg_read(getattr(x86, "UC_X86_REG_" + register.upper()))) for register in registers)
            words = tuple(wrap(current.arg(index)) for index in given)
            self.calls.append((name, *kept, *words))
            if name == "colour":
                return COLOUR_ANSWER
            return STRING_BASE + kept[0] if name == "string" else 0

        return captured


def run(rig, cfg):
    """The calls and the colour slot after one call, as game.exe left them."""
    machine = rig.machine
    for address, value in ((WIDTH, cfg["width"]), (HEIGHT, cfg["height"]), (ORIGIN_X, cfg["origin_x"]),
                           (ORIGIN_Y, cfg["origin_y"]), (CURSOR_X, cfg["cursor_x"]), (CURSOR_Y, cfg["cursor_y"])):
        machine.w32(address, value)
    machine.mu.mem_write(COLOUR_SLOT, b"\0")
    rig.calls = []
    machine.call(FUNC, cfg["kind"], limit=CALL_LIMIT)
    return list(rig.calls), machine.read(COLOUR_SLOT, 1)[0]


def edges(cfg, claim=None):
    """The four row edges and the two ends of the cursor's x window, as this frame computes them."""
    origin_x = 0 if claim == "origin_x_dropped" else cfg["origin_x"]
    height = cfg["width"] if claim == "row_edges_from_width" else cfg["height"]
    rows = [wrap(cfg["origin_y"] + height - step) for step in (TOP_EDGE, NEAR_EDGE, FAR_EDGE, FLOOR_EDGE)]
    span = wrap(cfg["width"] - origin_x)
    return *rows, wrap(span - COLUMN_LOW), wrap(span + COLUMN_HIGH)


def band_of(kind, cursor_y, top, near, far, floor):
    """The band a kind takes at this row: none unless the cursor is inside one."""
    if kind == 1:
        if near <= cursor_y <= top:
            return NEAR_BAND, near
        return (FAR_BAND, far) if far <= cursor_y < near else (None, None)
    if kind in (2, 3):
        first = (FAR_BAND, far) if kind == 2 else (NEAR_BAND, near)
        window = (far, near) if kind == 2 else (near, top)
        if window[0] <= cursor_y <= window[1]:
            return first
        return (TOP_BAND, top) if top <= cursor_y <= floor else (None, None)
    return None, None


def model(cfg, claim=None):
    """The calls and the colour slot as the disassembly says."""
    cursor_x, cursor_y = cfg["cursor_x"], cfg["cursor_y"]
    top, near, far, floor, low, high = edges(cfg, claim)

    column_low = low - (1 if claim == "column_lower_off" else 0)
    column_high = high + (1 if claim == "column_upper_off" else 0)
    in_column = claim == "column_never_misses" or column_low <= cursor_x <= column_high

    calls = [("colour", *COLOUR_WORDS), ("font", 1 if claim != "font_arg_zero" else 0)]
    slot = COLOUR_ANSWER if claim == "colour_not_truncated" else COLOUR_ANSWER & 0xFF

    band, edge = band_of(cfg["kind"], cursor_y, top, near, far, floor) if in_column else (None, None)
    if claim == "kind_one_band_to_top" and cfg["kind"] == 1 and band == FAR_BAND:
        band, edge = TOP_BAND, top
    elif claim == "kind_two_band_to_near" and cfg["kind"] == 2 and band == FAR_BAND:
        band, edge = NEAR_BAND, near
    elif claim == "kind_three_band_to_far" and cfg["kind"] == 3 and band == TOP_BAND:
        band, edge = FAR_BAND, far

    if band is None:
        return calls, slot

    row = wrap(edge + (0 if claim == "box_row_unshifted" else BOX_ROW_STEP))
    calls.append(("box", low, row, BOX_WIDTH, BOX_HEIGHT, COLOUR_ANSWER & 0xFF, BOX_MODE))

    identifier = TEXT_IDS[band] + (1 if claim == "string_ids_rotated" else 0)
    calls.append(("string", identifier, 0))     # the id arrives in ECX over the stray PUSH 0
    text = STRING_BASE + identifier
    centre, handed_on = (text, text) if claim == "text_arguments_swapped" else (BOX_WIDTH, text)
    text_row = wrap(edge + (TEXT_ROW_STEP if claim != "text_row_from_box" else BOX_ROW_STEP))
    calls.append(("text", low, text_row, centre, handed_on, 0))
    return calls, slot


def build(rig, seed, kind=None, row=None, dx=None, shape=None):
    """A case: a panel kind, a cursor and the geometry its coordinates are read against."""
    rng = random.Random(seed)
    width, height, origin_x, origin_y = shape or rng.choice(GEOMETRY)
    cfg = dict(seed=seed, width=width, height=height, origin_x=origin_x, origin_y=origin_y,
               kind=rng.randrange(0, 6) if kind is None else kind)

    top, near, far, floor, low, _window_high = edges(cfg)
    rows = {"far": far, "near": near, "top": top, "floor": floor, "far_below": far - 1, "near_below": near - 1,
            "top_above": top + 1, "floor_above": floor + 1, "middle": (far + near) // 2}
    cfg["cursor_y"] = int(rows[row] if row is not None else rng.choice(list(rows.values())))
    offset = rng.choice((-1, 0, 1, 2, -COLUMN_LOW, BOX_WIDTH, -3)) if dx is None else dx
    cfg["cursor_x"] = low + offset
    return cfg


CLAIMS = ("column_lower_off", "column_upper_off", "column_never_misses", "origin_x_dropped",
          "row_edges_from_width", "kind_one_band_to_top", "kind_two_band_to_near", "kind_three_band_to_far",
          "box_row_unshifted", "text_row_from_box", "text_arguments_swapped", "string_ids_rotated",
          "colour_not_truncated", "font_arg_zero")


def verify(rig, cfg, claim=None):
    """One case against the model."""
    wanted_calls, wanted_slot = model(cfg, claim)
    calls, slot = run(rig, cfg)
    differing = next((index for index, (got, want) in enumerate(zip(calls, wanted_calls)) if got != want), None)
    if differing is None and len(calls) == len(wanted_calls) and slot == wanted_slot:
        return
    at = f"; call {differing} is {calls[differing]}, want {wanted_calls[differing]}" if differing is not None else ""
    raise CaseFailure(f"the calls differ, {len(calls)} against the model's {len(wanted_calls)};"
                      f" the colour slot is {slot:#x}, want {wanted_slot:#x}{at}")


NAMED_CASES = (
    ("a kind this body does not read", dict(shape=NAMED_SHAPE, kind=0)),
    ("the cursor left of the column", dict(shape=NAMED_SHAPE, kind=1, row="near", dx=-1)),
    ("the cursor past the right end of the column",
     dict(shape=NAMED_SHAPE, kind=2, row="top", dx=COLUMN_LOW + 2)),
    ("the near band of a first-kind tooltip", dict(shape=NAMED_SHAPE, kind=1, row="near")),
    ("a cursor above the near band", dict(shape=NAMED_SHAPE, kind=1, row="top_above")),
    ("the far band of a first-kind tooltip", dict(shape=NAMED_SHAPE, kind=1, row="far")),
    ("the far band from one pixel down", dict(shape=NAMED_SHAPE, kind=1, row="near_below")),
    ("the top band of a second-kind tooltip", dict(shape=NAMED_SHAPE, kind=2, row="top")),
    ("the far band of a second-kind tooltip", dict(shape=NAMED_SHAPE, kind=2, row="far", dx=1)),
    ("a cursor below the floor edge", dict(shape=NAMED_SHAPE, kind=2, row="floor_above")),
    ("the near band of a third-kind tooltip", dict(shape=NAMED_SHAPE, kind=3, row="near")),
    ("the top band of a third-kind tooltip", dict(shape=NAMED_SHAPE, kind=3, row="top_above", dx=2)),
)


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
    rig = Rig(machine)

    made = 0
    for name, overrides in NAMED_CASES:
        try:
            verify(rig, build(rig, args.seed + made, **overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_label, overrides) in enumerate(NAMED_CASES):
                try:
                    verify(rig, build(rig, args.seed + 900000 + index, **overrides), claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 80:
                try:
                    verify(rig, build(rig, args.seed + 9000 + probe), claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()