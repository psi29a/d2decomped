# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c8a60 (gdi_rect_mode_draw) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python gdi_rect_mode_draw.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c8a60

`FUN_006c8a60` (0x6c8a60..0x6c8bf5, 405 bytes) is the GDI renderer's rectangle
in a draw mode: the word at renderer-table slot +0xb8 (0x74c560, the base
0x74c4a8 of gdi-cel-draw.md), the call `cel_dispatch` (FUN_006c8c00, slot
+0xbc) makes once it has turned the alpha byte into a mode code, and the GDI
twin of the DirectDraw rectangle of loading-screen.md:148.

    stdcall, ret 0x10
    ECX  x0            EDX  y0
    [ebp+0x8]  x1      (a0)
    [ebp+0xc]  y1      (a1)
    [ebp+0x10] colour  (a2)
    [ebp+0x14] mode    (a3)

    table = FUN_006c8250(mode, &[ebp-8])    # the blend table, the mode's kind
    x0 = min(max(x0, 0), W - 1)             # W = [0x7c9138], H = [0x7c913c]
    x1 = min(max(x1, 0), W - 1)
    if x0 == x1: return x0                  # a flat column
    y0 = min(max(y0, 0), H - 1)
    y1 = min(max(y1, 0), H - 1)
    if y0 == y1: return x0                  # a flat row
    if y1 < y0: the fatal arm: PUSH 0x32, FUN_00408090 (which answers the
                caller address 0x6c8af6, names.tsv row 00408090), then
                FUN_00408a60(DAT_006cc837, that caller) and exit(-1);
                the pushed 0x32 is left unread
    dest = [0x7c9154] + y0 * W + x0         # rows = y1 - y0, cols = x1 - x0
    switch (kind) {
    case 1:  per row, per pixel  p[i] = table[p[i]]            # 256 entries
    case 2:  per row, per pixel  p[i] = table[(p[i] << 8) | (colour & 0xff)]
    default: per row  FUN_00681ef0(dest, colour & 0xff, cols)  # the fill
    }
    return ...        # x0 on the flat arms, the table pointer for kind 1,
                      # (last pixel << 8) | table byte for kind 2 (MOV AL keeps
                      # the index's high byte), the last row pointer for the fill

The two x edges are clamped before the flat-column test and the two y edges
after it, so a flat column answers even when the rows are inverted. Mode 5 of
the dispatch (mode code 5, and any code above 6) answers table 0 and takes the
fill arm, which leaves it unread.

`FUN_006c8250` (0x6c8250) reads the kind byte from the table at 0x74c5a0 and
the table pointer from the palette object at [0x7c9150]: mode 0 -> +0x8,
1 -> +0x4, 2 -> +0x0, 3 -> +0x104, 4 -> +0x108, 5 -> 0 (and 0 for any code
above 6), 6 -> +0x10c. The kind table holds 2, 2, 2, 1, 1, 0, 1 for modes
0..6, so modes 0/1/2 take the 64k arm, 3/4/6 the 256-entry arm and 5 the
fill; the words past mode 6 read 0, 0xffffff and 0 from the image.

The rig installs a 40x24 buffer, a palette object with six distinct tables
(three 64k, three 256 byte) and the four globals, hooks the fatal reporter
0x408a60 and lets the dispatch, the answer routine 0x408090 and the fill
0x681ef0 run for real. The observables are the 4096 working bytes, the
result, ESP and EIP. Generated cases keep x1 >= x0: the routine guards the
y inversion and the two flat arms but subtracts the x edges without a test,
so an inverted x span would loop 2^32 times. Mode 13 of the image's kind
table pairs kind 1 with the null table the dispatch answers above mode 6,
so that mode stays out of the generated cases too. `--mutation-check` plants
one defect per run in the model; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x6C8A60
NAME = "gdi_rect_mode_draw"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MODE_TABLE = 0x6C8250          # the mode -> (kind, table) dispatch, left for real
FILL = 0x681EF0                # memset(dest, byte, count), left for real
ANSWER = 0x408090              # returns its own argument, left for real
FATAL = 0x408A60               # the fatal reporter, hooked
W_GLOBAL = 0x7C9138            # the draw-buffer width
H_GLOBAL = 0x7C913C            # the draw-buffer height
BASE_GLOBAL = 0x7C9154         # the draw-buffer base
OBJECT_GLOBAL = 0x7C9150       # the palette object of the blend tables
KIND_TABLE = 0x74C5A0          # mode -> kind, read from the image
FATAL_FILE = 0x6CC837          # the file word of the fatal arm
FATAL_CALLER = 0x6C8AF6        # what FUN_00408090 answers here: its own caller
FATAL_LINE = 0x32              # pushed for that call, and left unread
CODE_OFFSET = {0: 0x8, 1: 0x4, 2: 0x0, 3: 0x104, 4: 0x108, 6: 0x10C}
CODE_TABLE = {0: 0, 1: 1, 2: 2, 3: 3, 4: 4, 6: 5}   # mode -> table slot
WIDE_SLOTS = 3
OBJECT_SIZE = 0x110
KIND_ENTRIES = 17              # the image's words past mode 6 are read too
WIDTH = 40
HEIGHT = 24
WORK = 4096                   # the screen plus the reach of a wrong clamp
LIMIT = 200000
KEYS = ("result", "buffer", "esp", "eip")


def screen_bytes():
    """The buffer's starting content, a known function of the byte index."""
    return bytes((i * 37 + 11) & 0xFF for i in range(WORK))


def wide_table(slot):
    """A 64k table whose entry depends on both index bytes."""
    return bytes(((j & 0xFF) * 7 + (j >> 8) * 13 + slot * 0x3B) & 0xFF
                 for j in range(0x10000))


def small_table(slot):
    """A 256-entry table."""
    return bytes((v * 11 + slot * 0x51 + 0x9E) & 0xFF for v in range(256))


SCREEN = screen_bytes()
WIDE = tuple(wide_table(slot) for slot in range(WIDE_SLOTS))
SMALL = tuple(small_table(slot) for slot in range(3))


class Halt(Exception):
    """game.exe took the fatal-error path; args[0] is (file word, line)."""


def table_for(code, mutation):
    """The table bytes the mode's pointer names, or None when the dispatch
    answers table 0 (mode 5 and any mode above 6)."""
    if code > 6 or code == 5:
        return None
    slot = CODE_TABLE[code]
    if mutation == "object_offset_swapped" and code in (3, 4):
        slot = 4 if code == 3 else 3
    return WIDE[slot] if slot < WIDE_SLOTS else SMALL[slot - WIDE_SLOTS]


def parse(case, mutation, rig):
    """The model: the working bytes, the result and the fatal marker."""
    x0, y0, x1, y1, colour, code = case
    width, height = rig.width, rig.height
    kind = rig.kind_table[code + 1 if mutation == "kind_table_off_one" else code]
    if kind == 1 and mutation == "kind1_as_fill":
        kind = 0
    elif kind == 2 and mutation == "kind2_as_translate":
        kind = 1
    tab = table_for(code, mutation)
    buf = bytearray(SCREEN)
    out = {"result": None, "buffer": None, "esp": None, "eip": None}

    def clamp(value, limit, axis):
        low = value if value > 0 else 0
        if mutation == "clamp_low_ignored":
            low = value
        if axis == "x" and mutation == "clamp_x_uses_height":
            limit = height
        elif axis == "y" and mutation == "clamp_y_uses_width":
            limit = width
        top = limit if mutation == "clamp_bound_off_one" else limit - 1
        if mutation == "clamp_high_ignored":
            return low
        return top if low >= top else low

    def answer(value):
        out["result"] = ("ret", value)
        out["buffer"] = bytes(buf)
        return out

    left = clamp(x0, width, "x")
    right = clamp(x1, width, "x")
    if left == right and mutation != "flat_x_check_dropped":
        return answer(right if mutation == "flat_returns_x1" else left)
    top = clamp(y0, height, "y")
    bottom = clamp(y1, height, "y")
    if top == bottom and mutation != "flat_y_check_dropped":
        return answer(right if mutation == "flat_returns_x1" else left)
    if bottom < top:
        word = 0x6CC838 if mutation == "fatal_file_wrong" else FATAL_FILE
        caller = FATAL_LINE if mutation == "fatal_passes_line" else FATAL_CALLER
        out["result"] = ("fatal", (word, caller))
        out["buffer"] = bytes(buf)
        return out

    rows = bottom - top
    cols = right - left
    if mutation == "row_count_off_one":
        rows -= 1
    dest = left * width + top if mutation == "dest_origin_swapped" else top * width + left
    stride = 1 if mutation == "row_advance_one" else width
    byte = colour & 0xFF
    if mutation == "fill_colour_arg_wrong":
        byte = code & 0xFF

    if kind == 2:
        last_new = 0
        last_old = 0
        for row_index in range(rows):
            row = dest + row_index * stride
            for column in range(cols):
                last_old = buf[row + column]
                if mutation == "mode2_index_bytes_swapped":
                    index = (byte << 8) | last_old
                elif mutation == "mode2_pixel_not_shifted":
                    index = last_old | byte
                else:
                    index = (last_old << 8) | byte
                last_new = tab[index]
                buf[row + column] = last_new
        if mutation == "mode2_eax_drops_new":
            return answer(last_old << 8)
        return answer((last_old << 8) | last_new)
    if kind == 1:
        for row_index in range(rows):
            row = dest + row_index * stride
            for column in range(cols):
                buf[row + column] = tab[buf[row + column]]
        return answer(0 if mutation == "mode1_returns_zero" else rig.table_addr(code))

    count = cols + 1 if mutation == "fill_count_off_one" else cols
    last = dest
    for row_index in range(rows):
        row = dest + row_index * stride
        for column in range(count):
            buf[row + column] = byte
        last = row
    return answer(rig.buffer + (dest if mutation == "fill_returns_first_dest" else last))


class Rig:
    """The emulated game with the buffer, the palette object and the four
    globals installed, and the fatal reporter hooked. The 4096 working bytes cover
the 40x24 screen and the rows and columns a wrong clamp reaches."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.width = WIDTH
        self.height = HEIGHT
        self.kind_table = tuple(machine.r32(KIND_TABLE + 4 * i)
                                for i in range(KIND_ENTRIES))
        # A mode above 6 answers table 0; the image's kind word for mode 13 is
        # 1, so that mode would translate through a null pointer. Those modes
        # stay out of the generated cases.
        self.safe_codes = tuple(code for code in range(KIND_ENTRIES)
                                if code <= 6 or self.kind_table[code] not in (1, 2))
        self.init = SCREEN
        self.buffer = machine.alloc(WORK)
        machine.mu.mem_write(self.buffer, SCREEN)
        self.tables = []
        for slot in range(WIDE_SLOTS):
            block = machine.alloc(len(WIDE[slot]))
            machine.mu.mem_write(block, WIDE[slot])
            self.tables.append(block)
        for slot in range(3):
            block = machine.alloc(len(SMALL[slot]))
            machine.mu.mem_write(block, SMALL[slot])
            self.tables.append(block)
        self.object = machine.alloc(OBJECT_SIZE)
        for code, offset in CODE_OFFSET.items():
            machine.w32(self.object + offset, self.tables[CODE_TABLE[code]])
        machine.w32(W_GLOBAL, self.width)
        machine.w32(H_GLOBAL, self.height)
        machine.w32(BASE_GLOBAL, self.buffer)
        machine.w32(OBJECT_GLOBAL, self.object)
        machine.hook(FATAL, self.on_fatal, 0)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def table_addr(self, code):
        """The palette-object entry the dispatch answers for a mode."""
        if code > 6 or code == 5:
            return 0
        return self.tables[CODE_TABLE[code]]

    def on_fatal(self, machine):
        raise Halt((machine.arg(0), machine.arg(1)))

    def run(self, case):
        machine = self.machine
        machine.mu.mem_write(self.buffer, self.init)
        x0, y0, x1, y1, colour, code = case
        try:
            machine.call(FUNC, x1, y1, colour, code, ecx=x0, edx=y0, limit=LIMIT)
            result = ("ret", machine.mu.reg_read(UC_X86_REG_EAX))
        except Halt as halt:
            result = ("fatal", halt.args[0])
        return {"result": result,
                "buffer": bytes(machine.read(self.buffer, WORK)),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(x0=5, y0=4, x1=20, y1=12, colour=0x3C, code=0):
    return (x0, y0, x1, y1, colour, code)


def fixed_cases():
    """The six table modes, the fill, the mode codes above the table, the four
    clamp edges, the two flat arms, the fatal arm and the colour masking."""
    return [
        case(),                                       # mode 0: the 64k arm
        case(code=1),                                 # mode 1: another 64k table
        case(code=2),                                 # mode 2: a third 64k table
        case(code=3),                                 # mode 3: the 256-entry arm
        case(code=4),                                 # mode 4: another one
        case(code=6),                                 # mode 6: a third one
        case(code=5),                                 # mode 5: the fill
        case(code=7),                                 # past the table: kind 0
        case(code=8),                                 # past the table: 0xffffff
        case(code=9),                                 # past the table: kind 0
        case(x0=-3, y0=-2),                           # both near edges below 0
        case(x1=99, y1=99),                           # both far edges past the screen
        case(x0=0, y0=0, x1=39, y1=23),               # the clamped extremes
        case(x1=40),                                  # one past the width
        case(y1=24),                                  # one past the height
        case(x0=30, x1=35),                           # x past the height bound
        case(y0=20, y1=30),                           # y past the width bound
        case(x0=7, y0=7, x1=7, y1=15),                # a flat column
        case(x0=4, y0=9, x1=30, y1=9),                # a flat row
        case(y0=15, y1=6),                            # the rows inverted
        case(colour=0x1FF),                           # the colour above a byte
        case(colour=0x1FF, code=5),                   # the fill byte masked
        case(colour=0),                               # mode 2 with colour 0
        case(x0=0, y0=0, x1=1, y1=1),                 # one pixel
        case(x0=38, y0=22, x1=39, y1=23, code=3),     # the bottom-right corner
        case(x0=1, y0=1, x1=38, y1=22, code=5),       # a wide fill
    ]


MUTATIONS = (
    "clamp_low_ignored", "clamp_high_ignored", "clamp_bound_off_one",
    "clamp_x_uses_height", "clamp_y_uses_width", "flat_x_check_dropped",
    "flat_y_check_dropped", "flat_returns_x1", "fatal_passes_line",
    "fatal_file_wrong", "kind_table_off_one", "kind1_as_fill",
    "kind2_as_translate", "object_offset_swapped", "mode2_index_bytes_swapped",
    "mode2_pixel_not_shifted", "mode2_eax_drops_new", "mode1_returns_zero",
    "fill_colour_arg_wrong", "fill_count_off_one", "fill_returns_first_dest",
    "row_count_off_one", "row_advance_one", "dest_origin_swapped",
)


def random_case(rng, codes):
    """Random boxes on the x1 >= x0 side, a mode of the image's table that
    keeps its table pointer, and colours that exercise the low byte."""
    x0 = rng.randrange(-4, WIDTH + 4)
    x1 = x0 + rng.randrange(0, WIDTH + 4)
    return case(x0=x0, x1=x1, y0=rng.randrange(-4, HEIGHT + 4),
                y1=rng.randrange(0, HEIGHT + 8), colour=rng.getrandbits(16),
                code=rng.choice(codes))


def describe(key, got, want, width):
    """A short line naming the first difference of one observable."""
    if key == "buffer":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"byte {index} (x={index % width}, y={index // width}): "
                        f"got={left if left is None else hex(left)} "
                        f"want={right if right is None else hex(right)}")
        return f"{len(got)} bytes against {len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng, rig.safe_codes))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        if got["result"][0] == "ret":
            want["esp"] = rig.sp_init
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key], rig.width)}")
        if got["result"][0] == "ret" and got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip={got['eip']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()
