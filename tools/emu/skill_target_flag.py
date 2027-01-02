#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0056c2d0 (skill_target_flag, Skills.cpp) in game.exe 1.14d.

# gaps-runs: 0056c2d0

FUN_0056c2d0 (55 bytes; ECX = game, EDX = unit, stack0 = unused word, RET 4):

  1. When unit != NULL, sets bit 0x40 in dword [unit + 0xc4] (preserving other
     bits).  When unit == NULL, skips the write without dereferencing null.
  2. Calls target = FUN_00553540(game, unit) (stdcall, RET 8).
  3. When target == 0, returns 0 (RET 4) without calling FUN_0057d4f0.
  4. When target != 0, calls FUN_0057d4f0(ECX = game, EDX = unit, stack0 = target,
     stack1 = 0) (RET 8) and returns 1 (RET 4).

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

FN_SKILL_TARGET_FLAG = 0x56C2D0
FN_GET_TARGET = 0x553540
FN_RESOLVE_HIT = 0x57D4F0

GAME_PTR = 0x12001000
TARGET_PTR = 0x12002000

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("wrong_flag_bit", 0x56C2DA, b"\x83\x8e\xc4\x00\x00\x00\x40", b"\x83\x8e\xc4\x00\x00\x00\x20"),
    ("skip_flag_or", 0x56C2D8, b"\x74\x07", b"\xeb\x07"),
    ("swap_target_args", 0x56C2E1, b"\x56\x57", b"\x57\x56"),
    ("null_target_calls_resolve", 0x56C2EA, b"\x75\x05", b"\x90\x90"),
    ("resolve_arg1_nonzero", 0x56C2F1, b"\x6a\x00", b"\x6a\x01"),
    ("ret1_returns_zero", 0x56C2FE, b"\xb8\x01\x00\x00\x00", b"\xb8\x00\x00\x00\x00"),
    ("ret0_stack_mismatch", 0x56C2EE, b"\xc2\x04\x00", b"\xc3\x90\x90"),
    ("ret1_stack_mismatch", 0x56C304, b"\xc2\x04\x00", b"\xc3\x90\x90"),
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


def run_one(path, patch, *, with_unit, initial_flags, target_ret, stack_word):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)
    log = []

    unit_ptr = 0
    if with_unit:
        unit_ptr = engine.alloc(0x100)
        engine.w32(unit_ptr + 0xC4, initial_flags)

    engine.hook(
        FN_GET_TARGET,
        lambda cur: log.append(("get_target", cur.arg(0), cur.arg(1))) or target_ret,
        2,
    )
    engine.hook(
        FN_RESOLVE_HIT,
        lambda cur: log.append((
            "resolve_hit",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
            cur.arg(1),
        )) or 0,
        2,
    )

    ret = call_checked(
        engine,
        FN_SKILL_TARGET_FLAG,
        stack_word,
        ecx=GAME_PTR,
        edx=unit_ptr,
    )
    after_flags = engine.r32(unit_ptr + 0xC4) if with_unit else None
    return ret, unit_ptr, after_flags, log


def run_cases(path, patch=None):
    cases = 0

    # 1. Non-null unit, target found -> sets bit 0x40 (preserving existing bits), resolves hit, returns 1.
    ret, unit_ptr, flags, log = run_one(
        path, patch, with_unit=True, initial_flags=0x105, target_ret=TARGET_PTR, stack_word=0xCAFE,
    )
    assert ret == 1 and flags == (0x105 | 0x40)
    assert log == [
        ("get_target", GAME_PTR, unit_ptr),
        ("resolve_hit", GAME_PTR, unit_ptr, TARGET_PTR, 0),
    ]
    cases += 1

    # 2. Non-null unit, bit 0x40 already set, null target -> keeps flags, skips resolve, returns 0.
    ret, unit_ptr, flags, log = run_one(
        path, patch, with_unit=True, initial_flags=0x40, target_ret=0, stack_word=0x1234,
    )
    assert ret == 0 and flags == 0x40
    assert log == [("get_target", GAME_PTR, unit_ptr)]
    cases += 1

    # 3. Non-null unit, bit 0x40 clear, null target -> still sets bit 0x40 before returning 0.
    ret, unit_ptr, flags, log = run_one(
        path, patch, with_unit=True, initial_flags=0, target_ret=0, stack_word=0,
    )
    assert ret == 0 and flags == 0x40
    assert log == [("get_target", GAME_PTR, unit_ptr)]
    cases += 1

    # 4. Null unit, null target -> skips flag write (no null deref), returns 0.
    ret, unit_ptr, flags, log = run_one(
        path, patch, with_unit=False, initial_flags=0, target_ret=0, stack_word=0x99,
    )
    assert ret == 0 and unit_ptr == 0 and flags is None
    assert log == [("get_target", GAME_PTR, 0)]
    cases += 1

    # 5. Null unit, target found -> skips flag write, calls resolve_hit(game, 0, target, 0), returns 1.
    ret, unit_ptr, flags, log = run_one(
        path, patch, with_unit=False, initial_flags=0, target_ret=TARGET_PTR, stack_word=0x77,
    )
    assert ret == 1 and unit_ptr == 0 and flags is None
    assert log == [
        ("get_target", GAME_PTR, 0),
        ("resolve_hit", GAME_PTR, 0, TARGET_PTR, 0),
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
    print(f"ok: {total} cases for FUN_0056c2d0")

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
