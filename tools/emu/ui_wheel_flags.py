#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004bc050 (scrollbar/arrow widget wheel handler) in game.exe 1.14d.

# gaps-runs: 004bc050

FUN_004bc050 (71 bytes; ECX = widget, stack0 = msg record, RET 4; vtable
0x6da844 slot +0x08):

  1. Reads the signed 16-bit wheel delta at [msg + 0xa]:
     - delta > 0: sets [widget + 0x34] = 1, [widget + 0x38] = 0, [widget + 0x20] = 1.
     - delta < 0: sets [widget + 0x34] = 0, [widget + 0x38] = 1, [widget + 0x20] = 1.
     - delta == 0: leaves [widget + 0x34], [widget + 0x38], and [widget + 0x20]
       untouched.
  2. Always marks the message handled ([msg + 0x18] = 1, [msg + 0x1c] = 0),
     calls FUN_00420290(msg) (break_cmd_add, RET 4), and returns 1.

--mutation-check injects eight bytecode defects into stock game.exe memory
and confirms the oracle catches each one.
"""
import argparse
import hashlib
import struct
import sys
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

FN_WHEEL_HANDLER = 0x4BC050
FN_BREAK_CMD_ADD = 0x420290

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("delta_wrong_off", 0x4BC056, b"\x0f\xb7\x42\x0a", b"\x0f\xb7\x42\x08"),
    ("up_unsigned_jbe", 0x4BC063, b"\x7e\x0c", b"\x76\x0c"),
    ("up_no_clear_38", 0x4BC068, b"\xc7\x41\x38\x00\x00\x00\x00", b"\xc7\x41\x38\x01\x00\x00\x00"),
    ("down_no_clear_34", 0x4BC073, b"\xc7\x41\x34\x00\x00\x00\x00", b"\xc7\x41\x34\x01\x00\x00\x00"),
    ("zero_sets_20", 0x4BC071, b"\x7d\x0d", b"\x7f\x0d"),
    ("skip_set_20", 0x4BC07D, b"\x89\x71\x20", b"\x90\x90\x90"),
    ("msg_result_nonzero", 0x4BC084, b"\xc7\x42\x1c\x00\x00\x00\x00", b"\xc7\x42\x1c\x01\x00\x00\x00"),
    ("ret_stack_mismatch", 0x4BC094, b"\xc2\x04\x00", b"\xc3\x90\x90"),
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

    widget = engine.alloc(0x80)
    msg = engine.alloc(0x40)
    log = []

    engine.hook(FN_BREAK_CMD_ADD, lambda cur: log.append(("break_cmd_add", cur.arg(0))) or 0, 1)

    cases = 0

    # Test positive (scroll up), negative (scroll down), and zero deltas,
    # with distinct non-zero values in the neighbor low word at [msg+0x8].
    specs = (
        (120, 0x0000, (1, 0, 1)),
        (1, 0xFFFF, (1, 0, 1)),
        (0x7FFF, 0x0000, (1, 0, 1)),
        (-120, 0x0001, (0, 1, 1)),
        (-1, 0x0005, (0, 1, 1)),
        (-32768, 0x0001, (0, 1, 1)),
        (0, 0x0078, (7, 8, 9)),
    )
    for delta, low_word, (want_34, want_38, want_20) in specs:
        log.clear()
        engine.w32(widget + 0x20, 9)
        engine.w32(widget + 0x34, 7)
        engine.w32(widget + 0x38, 8)
        engine.mu.mem_write(msg + 0x08, struct.pack("<Hh", low_word, delta))
        engine.w32(msg + 0x18, 0)
        engine.w32(msg + 0x1C, 0x55)

        ret = call_checked(engine, FN_WHEEL_HANDLER, msg, ecx=widget)
        assert ret == 1
        assert engine.r32(widget + 0x34) == want_34
        assert engine.r32(widget + 0x38) == want_38
        assert engine.r32(widget + 0x20) == want_20
        assert engine.r32(msg + 0x18) == 1
        assert engine.r32(msg + 0x1C) == 0
        assert log == [("break_cmd_add", msg)]
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases for FUN_004bc050")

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
