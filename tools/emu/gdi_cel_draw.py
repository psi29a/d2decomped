# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006c84b0 (gdi_cel_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python gdi_cel_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006c84b0

FUN_006c84b0 (`0x6c84b0..0x6c8595`, ECX the cel, EDX x, `RET 0x10` with y,
a frame byte, a kind and a word the draw hands on) is the GDI driver's cel
draw, the body behind slot `+0x84` of the table at `0x74c4a8` (`0x74c52c`);
`FUN_006c8910` (`gdi_cel_draw_forward`, source-frontier.md) reaches it with
four of its five driver arguments.

1. `FUN_006001f0(cel, 0, 1)` reads the cel's data (video-drivers.md:364 gives
   the same call). A null answer returns 0.
2. The four header getters of `[cel+0x3c]` give the width (`0x6018c0`), the
   height (`0x6018f0`), offset_x (`0x601920`) and offset_y (`0x601950`) —
   src-cel-box-overlap.md names them. The box tests follow
   `cel_box_screen_overlap`: `offset_x + x` under the buffer width
   `DAT_007c9138`, `width + offset_x + x` not negative, `offset_y + y` not
   negative, `offset_y + y - height` under the buffer height `DAT_007c913c`. A
   test that fails returns 0; only a horizontal rejection returns before the
   offset_y getter, a vertical rejection has already read it.
3. `FUN_006c8250(kind, &frame)` writes the dword at `[kind*4 + 0x74c5a0]` over
   the frame word and answers the blend entry. The frame's old low byte picks
   `[[0x7c9150] + 0xc + (byte >> 3) * 4]`; a byte of 0xff picks none, and kind
   7 takes `[[0x7c9150] + 0x118]` instead.
4. `FUN_006014c0` draws the cel with eleven words: the cel, x, y,
   `DAT_0098a168`, `DAT_0098a16c` (the two cels.md:51 leaves untraced), the
   buffer `DAT_007c9154`, the height, the width, the blend, the helper's answer
   and the fourth argument. The answer is 1.

`FUN_00511fb0` is the DirectDraw copy: 232 bytes, the same seven call sites,
six of them resolving to the same addresses, the helper to `0x511d70` and the
two origin words to `DAT_0x88129c` / `DAT_0x8812a0`.

## The oracle

The cel read, the four getters, the blend helper and the draw are hooked and
logged with every argument. The cel, the header word, the blend table, the two
buffer words, the buffer base and the two origin words are planted, the call
runs, and the model computes the log and the returned 0 or 1.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: its GDI path is not ported (cels.md "The anchor").
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C84B0
CEL_READ = 0x6001F0          # FUN_006001f0: the cel's data, 0 when it fails
GET_WIDTH = 0x6018C0         # the header's +0x04
GET_HEIGHT = 0x6018F0        # the header's +0x08
GET_OFFSET_X = 0x601920      # the header's +0x0c
GET_OFFSET_Y = 0x601950      # the header's +0x10
BLEND_HELPER = 0x6C8250      # FUN_006c8250: the kind word over the frame, the blend back
DRAW = 0x6014C0              # FUN_006014c0: the clip-and-place step (cels.md)
HEADER_FIELD = 0x3C          # cel +0x3c, the header the getters read
BUFFER_W = 0x7C9138          # the draw buffer's width
BUFFER_H = 0x7C913C          # the draw buffer's height
TABLE = 0x7C9150             # the blend table pointer
BUFFER = 0x7C9154            # the draw buffer base
ORIGIN_X = 0x98A168          # the GDI path's first untraced word
ORIGIN_Y = 0x98A16C          # the GDI path's second untraced word
BLEND_FIELD = 0xC            # the table's first blend entry
BLEND_SHIFT = 3              # the frame byte's shift into that table
BLEND_MODE7 = 0x118          # the entry kind 7 takes
MODE_SEVEN = 7
BYTE_END = 0xFF              # the frame byte that picks no blend entry
DRAW_WORDS = 11
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.answers = {}                # getter and helper answers for this case

    def install(self):
        m = self.machine

        def cel_read(e):
            self.log.append(("cel_read", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _u32(self.answers["read"])

        def getter(kind):
            def run(e):
                self.log.append((kind, _u32(e.arg(0))))
                return _u32(self.answers[kind])
            return run

        def blend_helper(e):
            slot = _u32(e.mu.reg_read(UC_X86_REG_EDX))
            old = _u32(m.r32(slot))
            m.w32(slot, _u32(self.answers["blend_word"]))
            self.log.append(("blend_helper", _u32(e.mu.reg_read(UC_X86_REG_ECX)), old,
                             _u32(self.answers["blend_word"])))
            return _u32(self.answers["blend_value"])

        def draw(e):
            self.log.append(("draw", tuple(_u32(e.arg(i)) for i in range(DRAW_WORDS))))
            return 0

        m.hook(CEL_READ, cel_read, 3)
        m.hook(GET_WIDTH, getter("width"), 1)
        m.hook(GET_HEIGHT, getter("height"), 1)
        m.hook(GET_OFFSET_X, getter("offset_x"), 1)
        m.hook(GET_OFFSET_Y, getter("offset_y"), 1)
        m.hook(BLEND_HELPER, blend_helper, 0)
        m.hook(DRAW, draw, DRAW_WORDS)


def build(machine, seed, **overrides):
    """A cel, its header word, a blend table and the draw buffer's words."""
    rng = random.Random(seed)
    cfg = {"read_ok": rng.random() < 0.9, "x": rng.choice((0, 40, -30)),
           "y": rng.choice((0, 60, -20)), "frame": rng.choice((0, 8, 0x69, 0xFF)),
           "kind": rng.choice((0, 3, 6, 7)), "tail": rng.choice((0, 5, 0x1234)),
           "width": rng.choice((8, 64, 120)), "height": rng.choice((8, 44, 96)),
           "offset_x": rng.choice((-4, 0, 12)), "offset_y": rng.choice((-20, 0, 30)),
           "buffer_w": rng.choice((640, 800)), "buffer_h": rng.choice((480, 600)),
           "origin_x": rng.choice((0x1000, 0x2000)), "origin_y": rng.choice((0x3000, 0x4000)),
           "blend_word": rng.choice((0, 0x11223344)), "blend_value": rng.choice((0, 7, 0x55))}
    cfg.update(overrides)

    cel = _u32(machine.alloc(0x80))
    header = _u32(machine.alloc(0x20))
    machine.w32(cel + HEADER_FIELD, header)
    table = _u32(machine.alloc(0x140))
    for index in range(0x140 // 4):
        machine.w32(table + 4 * index, _u32(0x1000 + 0x37 * index))
    machine.w32(TABLE, table)
    machine.w32(BUFFER_W, _u32(cfg["buffer_w"]))
    machine.w32(BUFFER_H, _u32(cfg["buffer_h"]))
    machine.w32(BUFFER, _u32(table + 0x400))
    machine.w32(ORIGIN_X, _u32(cfg["origin_x"]))
    machine.w32(ORIGIN_Y, _u32(cfg["origin_y"]))
    return dict(cfg, cel=cel, header=header, table=table, buffer=_u32(table + 0x400))


def arm(rig, cfg):
    """Point the rig, and the image globals, at the case's configuration."""
    m = rig.machine
    m.w32(TABLE, _u32(cfg["table"]))
    m.w32(BUFFER_W, _u32(cfg["buffer_w"]))
    m.w32(BUFFER_H, _u32(cfg["buffer_h"]))
    m.w32(BUFFER, _u32(cfg["buffer"]))
    m.w32(ORIGIN_X, _u32(cfg["origin_x"]))
    m.w32(ORIGIN_Y, _u32(cfg["origin_y"]))
    rig.answers = {"read": 1 if cfg["read_ok"] else 0, "width": _u32(cfg["width"]),
                   "height": _u32(cfg["height"]), "offset_x": _u32(cfg["offset_x"]),
                   "offset_y": _u32(cfg["offset_y"]), "blend_word": _u32(cfg["blend_word"]),
                   "blend_value": _u32(cfg["blend_value"])}


def box(cfg, claim):
    """The four header answers, with the getter defect planted."""
    if claim == "getter_order_swapped":
        return cfg["height"], cfg["width"], cfg["offset_x"], cfg["offset_y"]
    return cfg["width"], cfg["height"], cfg["offset_x"], cfg["offset_y"]


def blend_of(machine, cfg, claim):
    """The table word the frame byte and the kind pick out."""
    byte = BYTE_END if claim == "blend_byte_endless" else (_u32(cfg["frame"]) & 0xFF)
    value = 0
    if byte != BYTE_END:
        shift = 2 if claim == "blend_shift_wrong" else BLEND_SHIFT
        field = 0x8 if claim == "blend_index_wrong" else BLEND_FIELD
        value = _u32(machine.r32(_u32(cfg["table"]) + field + ((byte >> shift) * 4)))
    kind = cfg["kind"]
    if kind == MODE_SEVEN and claim != "mode_seven_ignored":
        value = _u32(machine.r32(_u32(cfg["table"]) + BLEND_MODE7))
    elif claim == "mode_seven_wrong" and kind == MODE_SEVEN - 1:
        value = _u32(machine.r32(_u32(cfg["table"]) + BLEND_MODE7))
    return value


def expected(machine, cfg, claim):
    """The call log and the answer, one defect planted."""
    log = []
    log.append(("cel_read", _u32(cfg["cel"]), 0, 1))
    if not cfg["read_ok"] and claim != "cel_read_ignored":
        return log, 0

    width, height, offset_x, offset_y = box(cfg, claim)
    header = 0 if claim == "header_arg_dropped" else _u32(cfg["header"])
    x = _signed(_u32(cfg["x"]))
    y = _signed(_u32(cfg["y"]))

    if claim == "offset_y_first":
        log.append(("offset_y", header))
    if claim == "getter_order_swapped":
        log.append(("height", header))
        log.append(("width", header))
    else:
        log.append(("width", header))
        log.append(("height", header))

    left = _signed(_u32(offset_x + x))
    log.append(("offset_x", header))
    wide = left <= _signed(_u32(cfg["buffer_w"])) if claim == "x_test_inclusive" \
        else left < _signed(_u32(cfg["buffer_w"]))
    if claim == "x_test_dropped":
        wide = True
    if not wide:
        return log, 0

    span = _signed(_u32(width + offset_x + x))
    if span < 0 and claim != "width_test_dropped":
        return log, 0

    if claim != "offset_y_first":
        log.append(("offset_y", header))
    top = _signed(_u32(offset_y + y))
    if top < 0 and claim != "y_test_dropped":
        return log, 0

    last = _signed(_u32(top - height))
    limit = _signed(_u32(cfg["buffer_h"]))
    low = last <= limit if claim == "height_test_inclusive" else last < limit
    if not low and claim != "height_test_dropped":
        return log, 0
    if claim == "draw_skipped":
        return log, 1

    log.append(("blend_helper", _u32(cfg["kind"]), _u32(cfg["frame"]), _u32(cfg["blend_word"])))
    if claim == "origin_args_swapped":
        origin_x, origin_y = _u32(cfg["origin_y"]), _u32(cfg["origin_x"])
    else:
        origin_x, origin_y = _u32(cfg["origin_x"]), _u32(cfg["origin_y"])
    buffer_base = 0 if claim == "buffer_arg_dropped" else _u32(cfg["buffer"])
    blend = blend_of(machine, cfg, claim)
    helper = 0 if claim == "blend_value_dropped" else _u32(cfg["blend_value"])
    left_word, top_word = (_u32(cfg["y"]), _u32(cfg["x"])) if claim == "blit_x_y_swapped" \
        else (_u32(cfg["x"]), _u32(cfg["y"]))
    h_word, w_word = (_u32(cfg["buffer_w"]), _u32(cfg["buffer_h"])) \
        if claim == "blit_width_height_swapped" else (_u32(cfg["buffer_h"]), _u32(cfg["buffer_w"]))
    tail = 0 if claim == "tail_arg_dropped" else _u32(cfg["tail"])
    log.append(("draw", (_u32(cfg["cel"]), left_word, top_word, origin_x, origin_y,
                         buffer_base, h_word, w_word, blend, helper, tail)))
    return log, 0 if claim == "return_zero" else 1


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    want_log, want_ret = expected(machine, cfg, claim)
    ret = _u32(machine.call(FUNC, _u32(cfg["y"]), _u32(cfg["frame"]), _u32(cfg["kind"]),
                            _u32(cfg["tail"]), ecx=_u32(cfg["cel"]), edx=_u32(cfg["x"]),
                            limit=CALL_LIMIT))
    if ret != want_ret:
        raise CaseFailure(f"return: got {ret} want {want_ret}")
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    return False


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("read_fails", {"read_ok": False}),
    ("culled_x", {"offset_x": 40, "x": 760, "buffer_w": 800}),
    ("culled_width", {"width": -80, "offset_x": 12, "x": 0}),
    ("culled_y", {"offset_y": -30, "y": 0}),
    ("culled_height", {"read_ok": True, "offset_x": 0, "x": 10, "width": 64,
                       "offset_y": 0, "y": 608, "height": 8, "buffer_h": 600}),
    ("draw_plain", {"offset_x": 0, "offset_y": 0, "x": 10, "y": 10, "width": 64,
                    "height": 44, "frame": 8, "kind": 3}),
    ("draw_frame_end", {"frame": 0xFF}),
    ("draw_mode_seven", {"frame": 0xFF, "kind": 7}),
    ("draw_mode_six", {"frame": 8, "kind": 6}),
    ("draw_first_entry", {"frame": 0, "kind": 0}),
)

CLAIMS = ("cel_read_ignored", "header_arg_dropped", "getter_order_swapped", "offset_y_first",
          "x_test_dropped", "x_test_inclusive", "width_test_dropped", "y_test_dropped",
          "height_test_dropped", "height_test_inclusive", "blend_byte_endless",
          "blend_shift_wrong", "blend_index_wrong", "mode_seven_ignored", "mode_seven_wrong",
          "draw_skipped", "origin_args_swapped", "buffer_arg_dropped", "blit_x_y_swapped",
          "blit_width_height_swapped", "blend_value_dropped", "tail_arg_dropped",
          "return_zero")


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

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 688_451 + index * 73, **over)
        arm(rig, cfg)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(rig, cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_006c84b0 gdi_cel_draw")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 688_451 + probe * 73, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {688_451 + probe * 73})"
                    else:
                        label = f"seed {seed + 7000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 688_451 + probe * 73, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_006c84b0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()