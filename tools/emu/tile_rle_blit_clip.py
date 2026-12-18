# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f7ea0 (tile_rle_blit_clip) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python tile_rle_blit_clip.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004f7ea0

`FUN_004f7ea0` (0x4f7ea0..0x4f8044, 420 bytes) blits an RLE control stream into
the frame buffer at the tile the view box names, clipping each run against the
view box on the arm the bounds pick. lighting.md:349 places it on the wall-block
path and names its caller `FUN_004f8120`; game-calls.tsv lists its four callees
and the data reference at 0x72da64. Its pair grammar is the one
`tile_rle_light_blit` (`FUN_004f71a0`, rle-light-blit.md) uses, and the globals
it reads are the ones `view_box_set` (`FUN_004f7da0`) writes.

    stdcall, ret 0x4
    ECX  the control stream
    EDX  col
    [ebp+0x8]  row            (a0)

    if row < [0x7d232c] or row >= [0x7c978c]: return row
    if col < [0x7c9794] or col >= [0x7d2324]: return row
    if ![0x7d5448]: line 0x2f4 with file word DAT_006cc837, then exit(-1)
    dest = [0x7d5448] + [0x7c9828 + row*4] + col
    if 0 <= row < [0x7c9790] and [0x7d2328] <= col < [0x7c9784]:
        the plain arm: 32 zero pairs end it, each run memmove'd whole
    else:
        the clipped arm: a row index that stops at [0x7c97a0] on a run, draws
        nothing while the row is below [0x7d2334], and clips each run between
        [0x7ca318] and [0x7d233c]

Each arm reads control pairs until its counter reaches 32; a pair of two zero
bytes ends a row (the destination advances by the stride global [0x7d544c] and
the cursor returns to that row origin), any other pair is a run whose payload
follows the pair inline. The two counters count zero pairs, so a run leaves the
plain arm's counter alone. The clipped arm's clip is a window on the column the
run reaches, its row origin offset plus col: the run starts at the later of
[0x7ca318] less that column and zero, and ends at the earlier of [0x7d233c] less
that column and the run length.

`view_box_set` writes those globals from its x, y and the mode-2 half-shifted x
(ESI): 0x7d232c = -0x20, 0x7c978c and 0x7c97a0 = y-0x2f, 0x7c9794 = ESI-0x20,
0x7d2324 and 0x7d233c = x, 0x7c9790 = y-0x4f, 0x7d2328 and 0x7ca318 = ESI,
0x7c9784 = x-0x20, 0x7ca31c and 0x7d2334 = 0. The rig installs them from
x = 0x60, y = 0x80 and ESI = 0x18.

The rig keeps a frame block, the row offset table at 0x7c9828 (row * 64 over the
indices the cases use, the progression `view_step_fill` `FUN_004f7e70` writes from
0x7c97a8 as -32p, -31p, ... so the entry a row reads is row * p), the stride, the
view globals and the control stream,
hooks the fatal reporter 0x408a60 and lets the memmove at 0x6829c0 run for real
(it copies backwards when the destination sits inside the source). The
observables are the frame bytes, EAX, ESP and the fatal marker. Generated cases
keep row >= -32 so the row offset read stays inside the installed table.
`--mutation-check` plants one defect per run in the model; a mutant must be
caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

FUNC = 0x4F7EA0
NAME = "tile_rle_blit_clip"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MEMMOVE = 0x6829C0             # the run copy, left for real
ANSWER = 0x408090              # answers its own caller, left for real
FATAL = 0x408A60               # the fatal reporter, hooked
EXIT = 0x681E09                # exit(-1), not reached: the reporter halts first
ROWTAB = 0x7C9828              # the row offset table the entry row reads
FRAME_BASE = 0x7D5448          # the frame buffer base
STRIDE = 0x7D544C              # the frame row stride
FATAL_FILE = 0x6CC837
FATAL_CALLER = 0x4F7EF4        # what FUN_00408090 answers at that site
FATAL_LINE = 0x2F4             # pushed for that call, and left unread
# the view globals, from view_box_set's algebra with x = 0x60, y = 0x80, ESI = 0x18
LO_A = -0x20                   # 0x7d232c, the row floor
HI_A = 0x80 - 0x2F             # 0x7c978c, the row ceiling
LO_C = 0x18 - 0x20             # 0x7c9794, the column floor
HI_C = 0x60                    # 0x7d2324, the column ceiling
A_TOP = 0                      # 0x7ca31c, the plain arm's row floor
A_TOP_B = 0x80 - 0x4F          # 0x7c9790, the plain arm's row ceiling
C_MID = 0x18                   # 0x7d2328, the plain arm's column floor
C_MID_B = 0x60 - 0x20          # 0x7c9784, the plain arm's column ceiling
STOP_ROW = 0x80 - 0x2F         # 0x7c97a0, the clipped arm's row ceiling
SKIP_ROW = 0                   # 0x7d2334, rows below it draw nothing
CLIP_L = 0x18                  # 0x7ca318, the clip's left edge
CLIP_R = 0x60                  # 0x7d233c, the clip's right edge
VIEW_GLOBS = {                 # the twelve globals the function reads
    0x7C9784: C_MID_B, 0x7C978C: HI_A, 0x7C9790: A_TOP_B, 0x7C9794: LO_C,
    0x7C97A0: STOP_ROW, 0x7CA318: CLIP_L, 0x7CA31C: A_TOP, 0x7D2324: HI_C,
    0x7D2328: C_MID, 0x7D232C: LO_A, 0x7D2334: SKIP_ROW, 0x7D233C: CLIP_R,
}
ROW_STEP = 64                  # the installed row offset: row * ROW_STEP
                           # view_step_fill writes that table with row * stride
ROW_INDEX_MIN = -32
ROW_INDEX_MAX = 96
FRAME_SIZE = 0x4000
FRAME_GUARD = 0x1000           # the base sits this far into the block
STREAM_MAX = 2048
STREAM_PAD = 512               # zero bytes past the built stream
STRIDE_VALUE = 64              # the same stride view_step_fill multiplies by
MAX_STEPS = 4096               # a model that loops past this has diverged
M32 = 0xFFFFFFFF
LIMIT = 400000
KEYS = ("result", "frame")
ROUNDS = 32                    # the zero pairs an arm reads before it stops


class Halt(Exception):
    """game.exe took the fatal-error path; args[0] is (file word, caller)."""


def payload_byte(index):
    """The stream's payload bytes, a known function of their position."""
    return (index * 29 + 7) & 0xFF


def build_stream(rows):
    """The control stream: per row the pairs with their payloads inline, then a
    zero pair. The model and the rig both read it through `stream_byte`."""
    out = bytearray()
    position = 0
    for row in rows:
        for delta, count in row:
            out.append(delta & 0xFF)
            out.append(count & 0xFF)
            for _ in range(count):
                out.append(payload_byte(position))
                position += 1
        out.append(0)
        out.append(0)
    return bytes(out)


def stream_byte(stream, index):
    """The stream byte at an index, zero past the end."""
    return stream[index] if 0 <= index < len(stream) else 0


def row_offset(index):
    """The installed row offset of a row index."""
    return index * ROW_STEP


def copy_run(frame, dest, data, src, count):
    """The memmove at 0x6829c0: it walks backwards when dest sits inside src."""
    order = range(count - 1, -1, -1) if dest > src and dest < src + count else range(count)
    for index in order:
        frame[dest + index] = stream_byte(data, src + index)


def parse(case, mutation, rig):
    """The model: the frame bytes and EAX."""
    row, col, rows, base_zero = case
    frame = bytearray(rig.init)
    stream = rig.stream
    result = None

    def done(value):
        return {"result": ("ret", value & M32), "frame": bytes(frame)}

    # the entry gate, then the fatal arm of a missing frame base
    if mutation != "entry_lo_a_ignored" and row < LO_A + (mutation == "entry_lo_a_off_one"):
        return done(row)
    if mutation != "entry_hi_a_ignored" and row >= HI_A:
        return done(row)
    if mutation != "entry_lo_c_ignored" and col < LO_C:
        return done(row)
    if mutation != "entry_hi_c_ignored" and col >= HI_C:
        return done(row)
    if base_zero:
        file_word = FATAL_CALLER if mutation == "fatal_file_wrong" else FATAL_FILE
        second = FATAL_LINE if mutation == "fatal_passes_line" else FATAL_CALLER
        return {"result": ("fatal", (file_word, second)), "frame": bytes(frame)}
    if mutation == "entry_returns_zero":
        return done(0)

    # dest, then the arm the four bounds pick
    dest = (FRAME_GUARD + col
            if mutation == "dest_missing_col" else
            FRAME_GUARD + row_offset(row) if mutation == "dest_missing_rowtab" else
            FRAME_GUARD + row_offset(row) + col)
    row_ok = row >= A_TOP if mutation != "path_a_lower_dropped" else True
    row_up = row < (HI_A if mutation == "path_a_upper_wrong" else A_TOP_B)
    if mutation == "path_a_upper_dropped":
        row_up = True
    col_ok = col >= C_MID
    col_up = col < C_MID_B
    plain = row_ok and row_up and col_ok and col_up
    if mutation == "path_a_always":
        plain = True
    elif mutation == "path_a_never":
        plain = False

    if plain:
        counter = ROUNDS
        row_origin = dest
        cursor = dest
        position = 0
        for _ in range(MAX_STEPS):
            first = stream_byte(stream, position)
            second = stream_byte(stream, position + 1)
            position += 2
            zero = first == 0 and second == 0
            if mutation == "plain_zero_when_either_zero":
                zero = first == 0 or second == 0
            if zero:
                counter -= 1
                row_origin += 0 if mutation == "plain_row_advance_dropped" else STRIDE_VALUE
                cursor = row_origin if mutation != "plain_cursor_reset_dropped" else cursor
            else:
                cursor += 0 if mutation == "plain_delta_ignored" else first
                src = position + (mutation == "plain_payload_offset_wrong")
                copy_run(frame, cursor, stream, src, second)
                cursor += second
                if mutation != "plain_stream_advance_dropped":
                    position += second
                if mutation == "plain_counter_counts_runs":
                    counter -= 1
            if counter == 0:
                break
        else:
            return {"result": ("runaway",), "frame": bytes(frame)}
        return done(row if mutation == "plain_returns_row" else 0)

    counter = 0
    row_index = row
    row_origin = dest
    cursor = dest
    position = 0
    for _ in range(MAX_STEPS):
        first = stream_byte(stream, position)
        second = stream_byte(stream, position + 1)
        position += 2
        if first == 0 and second == 0:
            counter += 1
            row_index += 1
            row_origin += STRIDE_VALUE
            cursor = row_origin
        else:
            ceiling = STOP_ROW - (mutation == "stop_row_off_one")
            if mutation != "stop_row_ignored" and row_index >= ceiling:
                return done(0 if mutation == "stop_returns_zero" else first)
            cursor += 0 if mutation == "clip_delta_ignored" else first
            if mutation == "skip_row_ignored" or row_index >= SKIP_ROW:
                offset = first if mutation == "clip_position_deltas" else cursor - row_origin
                left = CLIP_R if mutation == "clip_globals_swapped" else CLIP_L
                right = CLIP_L if mutation == "clip_globals_swapped" else CLIP_R
                start = left - (offset + col)
                if mutation != "clip_start_unclamped":
                    start = max(0, start)
                if mutation == "clip_start_off_by_one":
                    start += 1
                keep = right - (offset + col)
                keep = max(0, keep)
                if mutation != "clip_end_unclamped":
                    keep = min(keep, second)
                length = keep - start
                if length > 0 and mutation != "clip_length_dropped":
                    copy_run(frame, row_origin + offset + start, stream, position + start, length)
            cursor += second
            position += second
        if counter >= ROUNDS:
            break
    else:
        return {"result": ("runaway",), "frame": bytes(frame)}
    return done(0)


class Rig:
    """The emulated game with the frame block, the row offset table, the stride,
    the view globals and the control stream installed, and the fatal reporter
    hooked. The frame block carries a guard below the base so the clipped arm's
    negative offsets stay inside it."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.init = bytes(FRAME_SIZE)
        self.frame = machine.alloc(FRAME_SIZE)
        machine.mu.mem_write(self.frame, self.init)
        self.base = self.frame + FRAME_GUARD
        self.stream_block = machine.alloc(STREAM_MAX + STREAM_PAD)
        self.stream = b""
        machine.w32(STRIDE, STRIDE_VALUE)
        machine.hook(FATAL, self.on_fatal, 0)
        self.sp_init = emu.STACK + emu.STACK_SIZE - 0x1000

    def on_fatal(self, machine):
        raise Halt((machine.arg(0), machine.arg(1)))

    def install(self):
        machine = self.machine
        for index in range(ROW_INDEX_MIN, ROW_INDEX_MAX):
            machine.w32(ROWTAB + 4 * index, row_offset(index))
        for address, value in VIEW_GLOBS.items():
            machine.w32(address, value)

    def run(self, case):
        machine = self.machine
        row, col, rows, base_zero = case
        machine.mu.mem_write(self.frame, self.init)
        self.install()
        machine.w32(FRAME_BASE, 0 if base_zero else self.base)
        self.stream = build_stream(rows)
        machine.mu.mem_write(self.stream_block, self.stream + bytes(STREAM_PAD))
        try:
            machine.call(FUNC, row, ecx=self.stream_block, edx=col, limit=LIMIT)
            result = ("ret", machine.mu.reg_read(UC_X86_REG_EAX))
        except Halt as halt:
            result = ("fatal", halt.args[0])
        return {"result": result,
                "frame": machine.read(self.frame, FRAME_SIZE),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def case(row=8, col=32, rows=None, base_zero=False):
    return (row, col, [[(4, 6), (0, 3)], [(1, 5)]] if rows is None else rows, base_zero)


def fixed_cases():
    """Both arms, the four gate edges, the row table, the clip on each side, the
    row index stop, the rows that draw nothing, the fatal arm and the pairs a
    zero pair could be mistaken for."""
    return [
        case(),                                        # the plain arm, two rows
        case(row=0, col=24),                           # the plain arm's low corner
        case(row=48, col=63),                          # the plain arm's high corner
        case(row=60, col=32),                          # above the plain band: clipped
        case(row=20, col=8),                           # left of the plain band: clipped
        case(row=20, col=70),                          # right of the plain band: clipped
        case(row=-5, col=32),                          # below the plain band and below SKIP_ROW
        case(row=80, col=32, rows=[[(7, 9)], [(5, 6)]]),   # the row index reaches STOP_ROW
        case(row=20, col=-8, rows=[[(5, 200), (3, 200)]]), # the clip on the left, two runs
        case(row=20, col=90, rows=[[(9, 40)]]),         # the clip's right edge
        case(row=20, col=32, rows=[[(0, 6)]]),          # a run with a zero delta
        case(row=20, col=32, rows=[[(6, 0)]]),          # a run with a zero count
        case(row=20, col=40, rows=[[]]),                # a row with no run
        case(row=8, col=32, rows=[[(2, 5)]] * 20),      # past the plain arm's 32 zero pairs
        case(row=-32, col=32),                          # the row floor
        case(row=81, col=32),                           # one past the row ceiling
        case(row=-33, col=32),                          # one below the row floor
        case(row=8, col=96),                            # one past the column ceiling
        case(row=8, col=-9),                            # one below the column floor
        case(row=8, col=32, base_zero=True),            # the frame base is missing
        case(row=20, col=32, rows=[[(1, 3), (0, 0), (2, 4)]]),  # three runs in a row
        case(row=20, col=55, rows=[[(30, 12)]]),        # a run the clip halves
        case(row=-1, col=-8, rows=[[(4, 12)]]),         # the two floors at once
        case(row=49, col=64),                           # both plain ceilings
        case(row=8, col=32, rows=[[(-1, 4)]]),          # a pair the byte reads as 0xff
    ]


MUTATIONS = (
    "entry_lo_a_ignored", "entry_lo_a_off_one", "entry_hi_a_ignored",
    "entry_lo_c_ignored", "entry_hi_c_ignored", "entry_returns_zero",
    "fatal_passes_line", "fatal_file_wrong", "dest_missing_rowtab",
    "dest_missing_col", "path_a_always", "path_a_never",
    "path_a_lower_dropped", "path_a_upper_dropped", "path_a_upper_wrong",
    "plain_zero_when_either_zero", "plain_counter_counts_runs",
    "plain_row_advance_dropped", "plain_cursor_reset_dropped",
    "plain_stream_advance_dropped", "plain_delta_ignored",
    "plain_payload_offset_wrong", "plain_returns_row", "stop_row_ignored",
    "stop_row_off_one", "stop_returns_zero", "skip_row_ignored",
    "clip_position_deltas", "clip_start_unclamped", "clip_end_unclamped",
    "clip_start_off_by_one", "clip_globals_swapped", "clip_length_dropped",
    "clip_delta_ignored",
)


def random_case(rng):
    """Random tiles inside the gate, with a few runs per row."""
    rows = []
    for _ in range(rng.randrange(1, 5)):
        runs = []
        for _ in range(rng.randrange(0, 4)):
            runs.append((rng.choice([0, 1, rng.randrange(1, 41)]),
                         rng.choice([0, 1, rng.randrange(1, 41)])))
        rows.append(runs)
    return case(row=rng.randrange(ROW_INDEX_MIN, HI_A),
                col=rng.randrange(LO_C, HI_C), rows=rows)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "frame":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"byte {index} (tile x={index % ROW_STEP}, y={index // ROW_STEP}): "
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
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        try:
            want = parse(spec, mutation, rig)
        except IndexError:
            return (f"case {number} FUN_{FUNC:08x} inputs={spec!r}: the model "
                    f"writes outside the frame block")
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["result"][0] == "ret":
            if got["esp"] != rig.sp_init:
                return (f"case {number} FUN_{FUNC:08x} esp: got=0x{got['esp']:08x} "
                        f"want=0x{rig.sp_init:08x}")
            if got["eip"] != emu.RET_MAGIC:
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
