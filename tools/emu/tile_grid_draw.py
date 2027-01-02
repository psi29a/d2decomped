#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004de630 (isometric tile-grid draw wrapper) in game.exe 1.14d.

# gaps-runs: 004de630

FUN_004de630 (132 bytes; ECX = view_ctx, stack0 = tx, stack1 = ty, RET 8):

  1. Projects (tx, ty + 5) through real FUN_00643260 (RET 8):
         sx = ((tx - (ty + 5)) << 4)
         sy = ((tx + (ty + 5)) << 3)
  2. Adds 0x28 to sy, asserts room = DAT_007a0634 is non-null (line 0xdf),
     then adds view_ctx[+0x3c] to sx and view_ctx[+0x40] to sy.
  3. Queries tile_list = FUN_00619720(room) (RET 4); if null, returns without
     drawing.
  4. Otherwise invokes FUN_004de410(ECX = view_ctx, tile_list, 1, sx, sy, tx, ty)
     (RET 0x18).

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

FN_TILE_GRID_DRAW = 0x4DE630

FN_DRAW_LIST = 0x4DE410
FN_ROOM_TILES = 0x619720

DAT_CUR_ROOM = 0x7A0634

ROOM_PTR = 0x12008000
TILE_LIST_PTR = 0x12009000

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("ty_offset_wrong", 0x4DE646, b"\x8d\x43\x05", b"\x8d\x43\x04"),
    ("sy_pad_wrong", 0x4DE65A, b"\x83\x45\x08\x28", b"\x83\x45\x08\x29"),
    ("wrong_view_off_x", 0x4DE681, b"\x8b\x4e\x3c", b"\x8b\x4e\x40"),
    ("wrong_view_off_y", 0x4DE684, b"\x8b\x56\x40", b"\x8b\x56\x3c"),
    ("skip_null_list_guard", 0x4DE695, b"\x74\x14", b"\x90\x90"),
    ("draw_flag_zero", 0x4DE6A1, b"\x6a\x01", b"\x6a\x00"),
    ("swap_tx_ty_draw", 0x4DE69D, b"\x53\x57", b"\x57\x53"),
    ("ret_stack_mismatch", 0x4DE6B1, b"\xc2\x08\x00", b"\xc2\x04\x00"),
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

    view_ctx = engine.alloc(0x80)
    engine.w32(DAT_CUR_ROOM, ROOM_PTR)

    state = {"tile_list": TILE_LIST_PTR}
    log = []

    engine.hook(
        FN_ROOM_TILES,
        lambda cur: log.append(("room_tiles", cur.arg(0))) or state["tile_list"],
        1,
    )
    engine.hook(
        FN_DRAW_LIST,
        lambda cur: log.append((
            "draw_list",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.arg(0),
            cur.arg(1),
            cur.arg(2),
            cur.arg(3),
            cur.arg(4),
            cur.arg(5),
        )) or 0,
        6,
    )

    cases = 0

    # 1. Null tile_list -> skips FUN_004de410 cleanly.
    log.clear()
    state["tile_list"] = 0
    engine.w32(view_ctx + 0x3C, 100)
    engine.w32(view_ctx + 0x40, 200)
    call_checked(engine, FN_TILE_GRID_DRAW, 10, 20, ecx=view_ctx)
    assert log == [("room_tiles", ROOM_PTR)]
    cases += 1

    # 2..5. Active draws across positive, zero, and negative tile/view offsets.
    specs = (
        (10, 20, 100, 250),
        (0, 0, -50, 75),
        (-15, 30, 400, -120),
        (125, 45, 0, 16),
    )
    for tx, ty, off_x, off_y in specs:
        log.clear()
        state["tile_list"] = TILE_LIST_PTR
        engine.w32(view_ctx + 0x3C, off_x & 0xFFFFFFFF)
        engine.w32(view_ctx + 0x40, off_y & 0xFFFFFFFF)
        call_checked(engine, FN_TILE_GRID_DRAW, tx & 0xFFFFFFFF, ty & 0xFFFFFFFF, ecx=view_ctx)

        want_sx = (((tx - (ty + 5)) << 4) + off_x) & 0xFFFFFFFF
        want_sy = (((tx + (ty + 5)) << 3) + 0x28 + off_y) & 0xFFFFFFFF
        assert log == [
            ("room_tiles", ROOM_PTR),
            (
                "draw_list",
                view_ctx,
                TILE_LIST_PTR,
                1,
                want_sx,
                want_sy,
                tx & 0xFFFFFFFF,
                ty & 0xFFFFFFFF,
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
    print(f"ok: {total} cases for FUN_004de630")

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
