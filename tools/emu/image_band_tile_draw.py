# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fd470 (image_band_tile_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python image_band_tile_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fd470

FUN_004fd470 is the method a kind-2 control carries at +0x1c (FUN_004fd770 stores
it there, as it stores widget_entry_hit_dispatch at +0x24). It takes the control in
ECX and no stack argument. The dword at +0 must be exactly 2, else the abort trio
runs: FUN_00408090(0x10f) (assert_caller_address), FUN_00408A60(DAT_0x6cc837, the
address it returned, 0x10f) and FUN_00681E09(-1).

Past that gate it clears a 72-byte local at [EBP-0xa8] with the CRT memset
(0x681ef0, run for real), stores the control's +4 word at local +0x34 and the
dword 0 at local +0 and local +0x40. Four cut arrays are then built from the
control: X = {0, a, 0x100-a, 0x100} from +0x4c, Y = {0, b, 0x100-b, 0x100} from
+0x50, WX = {w, w+a, w+h-a, w+h} from +0xc, +0x4c, +0x14 and WY = {u-v, u-v+b,
u-b, u} from +0x10 and +0x18. Three outer steps over the Y/WY pairs (0, 4, 8)
and three inner steps over the X/WX pairs call FUN_004fd340 (tile_rect_fill)
nine times with arg1 = the A pair block, ESI = the B pair block and arg2 = the
cleared local, which tile_rect_fill passes through untouched. The return is 1.

The oracle hooks tile_rect_fill (nstack 2) and reads both pair blocks and the
local at the call, records the local's offset from the caller's EBP (still live
at the hook) and its 18 dwords, and hooks the three abort calls; the fatal exit
raises, because game.exe exits there. The control block and its guard bands must
come back byte-identical.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FD470
TILE_FILL = 0x4FD340     # tile_rect_fill, hooked: (A*, state*) with ESI = B*
ASSERT_CALLER = 0x408090
DIAGNOSTIC = 0x408A60
FATAL_EXIT = 0x681E09
LOG_GLOBAL = 0x6CC837
ASSERT_RETURN = 0xDEAD1234   # what the hooked assert_caller_address answers
KIND = 2
ERROR_LINE = 0x10F
STATE_SIZE = 72          # the cleared local; +0x34 receives the control's +4 word
STATE_P_OFF = 0x34
STATE_OFFSET = -0xA8     # the local sits this far below the caller's EBP
SIZE = 0x60              # control block, covering +0x50 with slack
GUARD = 128
LIMIT = 200_000

# control fields the draw reads, in the order the model takes them
OFF_KIND, OFF_P, OFF_W, OFF_U, OFF_H, OFF_V, OFF_A, OFF_B = 0x0, 0x4, 0xC, 0x10, 0x14, 0x18, 0x4C, 0x50


def i32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= (1 << 31) else v


def w32(v):
    return v & 0xFFFFFFFF


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line, the diagnostic words
    and the argument the exit call was handed."""

    def __init__(self, line, words, exit_arg):
        super().__init__(line)
        self.line = line
        self.words = words
        self.exit_arg = exit_arg


def model(control, mutation):
    """The nine tile_rect_fill calls, computed only from the control's words.

    `control` is (kind, p, w, u, h, v, a, b). Returns ("fatal", line, words) or
    ("ok", eax, calls). Mutations are defects planted in this expectation.
    """
    kind, p, w, u, h, v, a, b = control
    line = ERROR_LINE + 1 if mutation == "error_line_wrong" else ERROR_LINE
    words = (LOG_GLOBAL, ASSERT_RETURN, line)
    if kind != KIND and mutation != "guard_widened":
        if mutation == "fatal_args_swapped":
            words = (LOG_GLOBAL, line, ASSERT_RETURN)
        return ("fatal", line, words)
    if mutation == "guard_inverted" and kind == KIND:
        return ("fatal", line, words)

    frame = 0x80 if mutation == "frame_not_256" else 0x100
    if mutation == "field_w_from_u":
        w = u
    x_cuts = [0, a, frame - a, frame]
    y_cuts = [0, b, frame - b, frame]
    wx_cuts = [w, w32(w + a), w32(w + h - a), w32(w + h)]
    wy_cuts = [w32(u - v), w32(u - v + b), w32(u - b), w32(u)]
    if mutation == "wx_drops_minus_a":
        wx_cuts[2] = w32(w + h)
    if mutation == "wy_sign_flipped":
        wy_cuts[0] = w32(v - u)
    if mutation == "wy_third_plus":
        wy_cuts[2] = w32(u + b)

    steps = (0, 4, 8)
    if mutation == "loop_stride_wrong":
        steps = (0, 8)
    elif mutation == "loop_bound_wrong":
        steps = (0, 4)

    calls = []
    if mutation == "loop_order_swapped":
        pairs = [(i, j) for j in steps for i in steps]
    else:
        pairs = [(i, j) for i in steps for j in steps]
    for i, j in pairs:                       # i and j are byte offsets; the arrays are indexed by word
        row, col = i // 4, j // 4
        if mutation == "axes_swapped":
            a_block = (y_cuts[col], y_cuts[col + 1], x_cuts[row], x_cuts[row + 1])
            b_block = (wy_cuts[col], wy_cuts[col + 1], wx_cuts[row], wx_cuts[row + 1])
        elif mutation == "clip_from_frame":
            a_block = (x_cuts[col], x_cuts[col + 1], y_cuts[row], y_cuts[row + 1])
            b_block = a_block
        else:
            a_block = (x_cuts[col], x_cuts[col + 1], y_cuts[row], y_cuts[row + 1])
            b_block = (wx_cuts[col], wx_cuts[col + 1], wy_cuts[row], wy_cuts[row + 1])
        a_block = tuple(w32(word) for word in a_block)
        b_block = tuple(w32(word) for word in b_block)
        if mutation == "blocks_swapped":
            a_block, b_block = b_block, a_block
        state = [0] * (STATE_SIZE // 4)
        state[STATE_P_OFF // 4] = 0 if mutation == "state_p_missing" else p
        if mutation == "state_offset_wrong":
            state = [0] * (STATE_SIZE // 4)
            state[0x30 // 4] = p
        if mutation == "zero_word_stored":
            state[0] = a
        offset = 0x100 if mutation == "passthrough_is_frame" else STATE_OFFSET
        row = (tuple(a_block), tuple(b_block), offset)
        calls.append(row if mutation == "state_tuple_dropped" else row + (tuple(state),))
    return ("ok", 0 if mutation == "return_wrong" else 1, calls)


MUTATIONS = (
    "guard_widened",        # any marker passes instead of exactly 2
    "guard_inverted",       # marker 2 takes the abort path
    "error_line_wrong",     # abort reports 0x110 instead of 0x10f
    "fatal_args_swapped",   # the diagnostic's second and third words exchanged
    "frame_not_256",        # the band frame is 0x80 instead of 0x100
    "field_w_from_u",       # the WX base read from +0x10 instead of +0xc
    "wx_drops_minus_a",     # WX[2] = w+h, losing the "-a"
    "wy_sign_flipped",      # WY[0] = v-u instead of u-v
    "wy_third_plus",        # WY[2] = u+b instead of u-b
    "loop_stride_wrong",    # outer/inner steps of 8, two rows
    "loop_bound_wrong",     # steps stop at 4, two rows
    "loop_order_swapped",   # the x steps outermost
    "axes_swapped",         # the x cuts drive the rows and the y cuts the columns
    "clip_from_frame",      # the clip block copies the target block
    "blocks_swapped",       # arg1 and ESI exchanged
    "state_p_missing",      # the local's +0x34 left at 0
    "state_offset_wrong",   # the +4 word stored at +0x30
    "zero_word_stored",     # the local's +0 word stores a, not 0
    "passthrough_is_frame", # arg2 reported at +0x100 instead of -0xa8
    "state_tuple_dropped",  # the local's dwords left out of the observation
    "return_wrong",         # returns 0 instead of 1
)


def fixed_controls():
    """(kind, p, w, u, h, v, a, b). Each shape reaches a different branch."""
    return [
        (2, 0x1234, 12, 300, 256, 40, 40, 96),     # the ordinary case: h == 0x100
        (2, 0, 0, 0, 0, 0, 0, 0),                  # what FUN_004fd770 leaves behind
        (2, 7, -20, -300, 128, 512, 0, 0),         # negative bases, a and b at 0
        (2, 0xFFFF, 100, 100, 256, 256, 200, 8),   # a past the middle: 0x100-a goes negative
        (2, 5, 4, 6, 8, 10, 12, 14),               # every band tiny, all arrays distinct
        (2, 9, 0x7FFFFFFF, 0x80000000, 1, 2, 3, 4),  # the wrap shapes
        (1, 1, 2, 3, 4, 5, 6, 7),                  # the abort path, marker 1
        (3, 1, 2, 3, 4, 5, 6, 7),                  # the abort path, marker 3
        (0, 0, 0, 0, 0, 0, 0, 0),                  # the abort path, marker 0
    ]


def random_controls(rng, n):
    out = []
    while len(out) < n:
        kind = KIND if rng.random() < 0.75 else rng.getrandbits(8)
        words = [rng.getrandbits(32) for _ in range(7)]
        out.append((kind, *words))
    return out


def build_block(control):
    """Sentinel-filled control bytes with the case's eight words written in."""
    block = bytearray(SIZE)
    for i in range(SIZE):
        block[i] = (i * 37 + control[1]) % 251 or 0x5B
    for off, value in zip((OFF_KIND, OFF_P, OFF_W, OFF_U, OFF_H, OFF_V, OFF_A, OFF_B),
                          control, strict=True):
        struct.pack_into("<I", block, off, value & 0xFFFFFFFF)
    return bytes(block)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    state = {"calls": None, "lines": None}

    def on_tile(current):
        a_ptr = current.arg(0)
        b_ptr = current.mu.reg_read(emu.UC_X86_REG_ESI)
        ebp = current.mu.reg_read(emu.UC_X86_REG_EBP)
        local = current.arg(1)
        a_block = tuple(current.r32(a_ptr + 4 * k) for k in range(4))
        b_block = tuple(current.r32(b_ptr + 4 * k) for k in range(4))
        words = tuple(current.r32(local + 4 * k) for k in range(STATE_SIZE // 4))
        state["calls"].append((a_block, b_block, i32(local - ebp), words))
        return 0x55

    machine.hook(TILE_FILL, on_tile, 2)

    def on_assert(current):                   # FUN_00408090: the line, then a fixed address
        state["lines"].append(current.arg(0))
        return ASSERT_RETURN

    machine.hook(ASSERT_CALLER, on_assert, 0)   # cdecl: the caller cleans its word

    def on_diagnostic(current):               # FUN_00408A60: log file, address, line
        state["diag"] = (current.arg(0), current.arg(1), current.arg(2))
        return 0

    machine.hook(DIAGNOSTIC, on_diagnostic, 3)

    def on_fatal(current):                    # FUN_00681E09(-1): game.exe exits here
        raise Fatal(state["lines"][-1] if state["lines"] else -1, state.get("diag"),
                    current.arg(0) & 0xFFFFFFFF)

    machine.hook(FATAL_EXIT, on_fatal, 1)

    low = bytes([(i * 13 + 7) % 256 for i in range(GUARD)])
    high = bytes([(i * 29 + 101) % 256 for i in range(GUARD)])
    fixed = fixed_controls()
    cases = list(fixed) + random_controls(rng, args.count - len(fixed))

    def run_case(control):
        state["calls"] = []
        state["lines"] = []
        state["diag"] = None
        whole = low + build_block(control) + high
        mem = machine.alloc(GUARD + SIZE + GUARD)
        machine.mu.mem_write(mem, whole)
        block = mem + GUARD
        try:
            eax = machine.call(ADDR, ecx=block, limit=LIMIT)
        except Fatal as err:
            region = machine.read(mem, GUARD + SIZE + GUARD)
            return ("fatal", err.line, err.words, region, err.exit_arg), whole
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:
            raise SystemExit(f"control={control}: did not return (EIP {eip_after:#x})")
        region = machine.read(mem, GUARD + SIZE + GUARD)
        return ("ok", eax, list(state["calls"]), region), whole

    def compare(number, control, got, want, mutation):
        kind = got[0]
        if kind != want[0]:
            report(number, control, f"path: got {kind}, want {want[0]}", mutation)
            return
        if kind == "fatal":
            if got[1] != want[1]:
                report(number, control, f"abort line: got {got[1]:#x}, want {want[1]:#x}", mutation)
                return
            if got[2] != want[2]:
                report(number, control, f"diagnostic words: got {got[2]}, want {want[2]}", mutation)
                return
            if got[4] != 0xFFFFFFFF:
                report(number, control, f"fatal exit argument: got {got[4]:#x}, want 0xffffffff", mutation)
                return
        elif got[1] != want[1]:
            report(number, control, f"eax: got {got[1]}, want {want[1]}", mutation)
            return
        elif got[2] != want[2]:
            for step, (g, e) in enumerate(zip(got[2], want[2], strict=False)):
                if g != e:
                    report(number, control, f"call {step}: got {g}, want {e}", mutation)
                    return
            if len(got[2]) != len(want[2]):
                report(number, control, f"call count: got {len(got[2])}, want {len(want[2])}", mutation)
                return
        if got[3] != want[3]:
            at = next(i for i in range(len(got[3])) if got[3][i] != want[3][i])
            report(number, control, f"control block: first difference at +{at:#x}", mutation)

    errors = []
    notes = []

    def report(number, control, why, mutation):
        note = f"case {number} {control}: {why}"
        (errors if mutation is None else notes).append(note)

    def check_all(mutation):
        notes.clear()
        for number, control in enumerate(cases):
            kind, *rest = model(control, mutation)
            got, whole = run_case(control)
            want = (kind, *rest, whole)
            compare(number, control, got, want, mutation)
        return list(notes)

    check_all(None)
    for note in errors:
        print(f"FAIL {note}")
    if not errors:
        print(f"ok: {len(cases)} cases for FUN_004fd470 (image_band_tile_draw)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            found = check_all(mutation)
            if found:
                caught += 1
                print(f"caught FUN_004fd470.{mutation}: {found[0]}")
            else:
                print(f"FAIL mutation {mutation} not caught")
                errors.append(f"mutation {mutation} not caught")
        print(f"ok: {caught} mutations caught for FUN_004fd470" if caught == len(MUTATIONS)
              else f"FAIL: {caught} of {len(MUTATIONS)} mutations caught")
    raise SystemExit(1 if errors else 0)


if __name__ == "__main__":
    main()
