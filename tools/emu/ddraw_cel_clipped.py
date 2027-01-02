#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00512250 (DirectDraw clipped cel drawer) in game.exe 1.14d.

# gaps-runs: 00512250

FUN_00512250 (133 bytes; ECX = cel_ctx, EDX = x, stack0 = y,
stack1 = clip_rect, stack2 = draw_mode, RET 0xc; renderer vtable +0x98):

  1. Zeroes a 4-dword local clip output {clip_x0, clip_x1, row_start, row_count}
     and resolves the cel via FUN_006001f0(cel_ctx, 0, 1) (RET 0xc).
     If that returns 0, exits immediately without clipping or drawing.
  2. Clips against the screen via rect_clip_to_screen:
     FUN_00511e80(EAX = clip_rect, ECX = y, EDX = [cel_ctx + 0x3c],
     stack0 = x, stack1 = &out_clip) (RET 8).  If non-zero (clipped out),
     exits without calling the row writer or drawer.
  3. Resolves the mode writer via FUN_00511d70(ECX = draw_mode, EDX = &[ebp+0xc])
     (RET 0), then invokes FUN_00601650 (RET 0x34) with 13 stack arguments:
       (cel_ctx, x, y, out_clip[0], out_clip[1], DAT_007c9154, DAT_007c913c,
        DAT_007c9138, 0, mode_writer, out_clip[2], out_clip[3], 0).

--mutation-check injects eight bytecode defects into stock game.exe memory
and confirms the oracle catches each one.
"""
import argparse
import hashlib
import sys
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

FN_DDRAW_CEL_CLIPPED = 0x512250

FN_MODE_WRITER = 0x511D70
FN_RECT_CLIP = 0x511E80
FN_CEL_RESOLVE = 0x6001F0
FN_CEL_DRAW_BAND = 0x601650

DAT_SCREEN_W = 0x7C9138
DAT_SCREEN_H = 0x7C913C
DAT_BACKBUF = 0x7C9154

FRAME_PTR = 0x12004000
NEIGHBOR_38 = 0x12004100
CLIP_RECT_PTR = 0x12005000
BACKBUF_PTR = 0x13000000
WRITER_PTR = 0x14000080

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("resolve_flag_zero", 0x51225A, b"\x6a\x01", b"\x6a\x00"),
    ("skip_resolve_guard", 0x512275, b"\x74\x56", b"\x90\x90"),
    ("wrong_frame_offset", 0x512277, b"\x8b\x56\x3c", b"\x8b\x56\x38"),
    ("skip_clip_guard", 0x51228F, b"\x75\x3b", b"\x90\x90"),
    ("wrong_draw_mode_arg", 0x512299, b"\x8b\x4d\x10", b"\x8b\x4d\x08"),
    ("swap_screen_dims", 0x5122A5, b"\x8b\x0d\x3c\x91\x7c\x00", b"\x8b\x0d\x38\x91\x7c\x00"),
    ("arg8_nonzero", 0x5122B7, b"\x6a\x00", b"\x6a\x01"),
    ("ret_stack_mismatch", 0x5122D2, b"\xc2\x0c\x00", b"\xc2\x08\x00"),
)


def executable(args):
    path = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    return path


def apply_patch(engine, patch):
    if patch is None:
        return
    addr, orig, mutated = patch
    actual = bytes(engine.mu.mem_read(addr, len(orig)))
    if actual != orig:
        raise RuntimeError(f"patch mismatch at {addr:#x}: {actual.hex()} != {orig.hex()}")
    engine.mu.mem_write(addr, mutated)


def call_checked(engine, addr, *args, ecx=0, edx=0):
    ret = engine.call(addr, *args, ecx=ecx, edx=edx, require_return=True)
    sp = engine.mu.reg_read(uc.UC_X86_REG_ESP)
    assert sp == BASE_SP, f"ESP mismatch after {addr:#x}: {sp:#x} != {BASE_SP:#x}"
    return ret


def run_cases(path, patch=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)

    cel_ctx = engine.alloc(0x80)
    engine.w32(cel_ctx + 0x38, NEIGHBOR_38)
    engine.w32(cel_ctx + 0x3C, FRAME_PTR)
    engine.w32(DAT_SCREEN_W, 800)
    engine.w32(DAT_SCREEN_H, 600)
    engine.w32(DAT_BACKBUF, BACKBUF_PTR)

    state = {
        "resolve_ok": 1,
        "clip_ret": 0,
        "clip_out": (10, 120, 4, 28),
        "writer": WRITER_PTR,
    }
    log = []

    engine.hook(
        FN_CEL_RESOLVE,
        lambda cur: log.append(("resolve", cur.arg(0), cur.arg(1), cur.arg(2))) or state["resolve_ok"],
        3,
    )

    def on_clip(cur):
        out_ptr = cur.arg(1)
        # Confirm local out_clip was zeroed before FUN_00511e80 ran.
        init_words = tuple(cur.r32(out_ptr + 4 * idx) for idx in range(4))
        assert init_words == (0, 0, 0, 0), f"out_clip not zeroed: {init_words}"
        log.append((
            "clip",
            cur.mu.reg_read(uc.UC_X86_REG_EAX),
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
        ))
        if state["clip_ret"] == 0:
            for idx, val in enumerate(state["clip_out"]):
                cur.w32(out_ptr + 4 * idx, val)
        return state["clip_ret"]

    engine.hook(FN_RECT_CLIP, on_clip, 2)
    engine.hook(
        FN_MODE_WRITER,
        lambda cur: log.append(("mode_writer", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or state["writer"],
        0,
    )
    engine.hook(
        FN_CEL_DRAW_BAND,
        lambda cur: log.append(("draw_band", tuple(cur.arg(idx) for idx in range(13)))) or 0,
        13,
    )

    cases = 0

    # 1. Resolve fails (0) -> returns early without clipping or drawing.
    log.clear()
    state["resolve_ok"] = 0
    call_checked(engine, FN_DDRAW_CEL_CLIPPED, 200, CLIP_RECT_PTR, 5, ecx=cel_ctx, edx=150)
    assert log == [("resolve", cel_ctx, 0, 1)]
    cases += 1

    # 2. Resolve succeeds, rect_clip_to_screen returns 1 (clipped away) -> skips draw.
    log.clear()
    state["resolve_ok"] = 1
    state["clip_ret"] = 1
    call_checked(engine, FN_DDRAW_CEL_CLIPPED, 210, CLIP_RECT_PTR, 3, ecx=cel_ctx, edx=160)
    assert log == [
        ("resolve", cel_ctx, 0, 1),
        ("clip", CLIP_RECT_PTR, 210, FRAME_PTR, 160),
    ]
    cases += 1

    # 3..4. Visible draw across two screen dimensions and draw modes.
    for screen_w, screen_h, x, y, draw_mode, clip_out in (
        (800, 600, 140, 220, 5, (10, 120, 4, 28)),
        (640, 480, 32, 96, 1, (0, 64, 0, 48)),
    ):
        log.clear()
        engine.w32(DAT_SCREEN_W, screen_w)
        engine.w32(DAT_SCREEN_H, screen_h)
        state["resolve_ok"] = 1
        state["clip_ret"] = 0
        state["clip_out"] = clip_out
        call_checked(engine, FN_DDRAW_CEL_CLIPPED, y, CLIP_RECT_PTR, draw_mode, ecx=cel_ctx, edx=x)
        assert log == [
            ("resolve", cel_ctx, 0, 1),
            ("clip", CLIP_RECT_PTR, y, FRAME_PTR, x),
            ("mode_writer", draw_mode),
            (
                "draw_band",
                (
                    cel_ctx,
                    x,
                    y,
                    clip_out[0],
                    clip_out[1],
                    BACKBUF_PTR,
                    screen_h,
                    screen_w,
                    0,
                    WRITER_PTR,
                    clip_out[2],
                    clip_out[3],
                    0,
                ),
            ),
        ]
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases for FUN_00512250")

    if args.mutation_check:
        for name, addr, orig, mutated in MUTATIONS:
            try:
                run_cases(path, patch=(addr, orig, mutated))
            except AssertionError:
                print(f"mutation {name}: caught as required")
            except (RuntimeError, SystemExit) as err:
                print(f"mutation {name}: emulator fault ({err})", file=sys.stderr)
                raise SystemExit(1) from err
            else:
                raise SystemExit(f"mutation {name} was not caught")
        print(f"ok: all {len(MUTATIONS)} mutations caught")


if __name__ == "__main__":
    main()
