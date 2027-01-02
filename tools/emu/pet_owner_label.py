#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00452c70 (pet_owner_label, class 0x164 text) in game.exe 1.14d.

# gaps-runs: 00452c70

FUN_00452c70 (UI/ui.cpp, 168 bytes; EAX = unit, EBX = &flag, stack0 = &name,
stack1 = &width, RET 8) fills the hover label for a class-0x164 unit from its
pet-list owner's roster entry:

  1. Looks up the owner id via FUN_00479150(ECX = unit ? unit->id (+0xc) : -1).
     If the result is -1, returns 0 with all outputs untouched.
  2. If unit is null or unit->mode (+0x10) is 0 (death) or 0xc (dead), returns
     1 with all outputs untouched.
  3. Looks up the owner's narrow name via FUN_0047a1f0(ECX = owner_id).
     If null, returns 0 with all outputs untouched.
  4. Widens the name with FUN_00526320(ECX = &name, EDX = owner_name, stack0 = 0x80)
     (RET 4).
  5. Reads the owner's life byte via FUN_0047a6b0(ECX = owner_id) and stores
     trunc((life << 7) / 100) into *width.
  6. Sets *flag = 0, queries local = FUN_00463dd0() (id = local ? local->id : -1),
     calls FUN_0047a070(ECX = local_id, EDX = owner_id), sets *flag = 1 when
     non-zero, and returns 1.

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

FN_PET_OWNER_LABEL = 0x452C70

FN_LOCAL_PLAYER = 0x463DD0
FN_PET_OWNER = 0x479150
FN_IS_HOSTILE_OR_UNKNOWN = 0x47A070
FN_ROSTER_NAME = 0x47A1F0
FN_ROSTER_LIFE = 0x47A6B0
FN_UTF8_TO_UNITS = 0x526320

SENTINEL_FLAG = 3
SENTINEL_WIDTH = 0x12345678
OWNER_NAME_PTR = 0x12000100

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("null_unit_not_minus1", 0x452C7B, b"\x83\xc9\xff", b"\x31\xc9\x90"),
    ("no_owner_not_rejected", 0x452C8A, b"\x83\xfe\xff", b"\x83\xfe\x00"),
    ("dead_mode_0c_not_skipped", 0x452CA2, b"\x83\xff\x0c", b"\x83\xff\x0d"),
    ("wrong_name_limit", 0x452CB5, b"\x68\x80\x00\x00\x00", b"\x68\x40\x00\x00\x00"),
    ("wrong_width_shift", 0x452CCA, b"\xc1\xe1\x07", b"\xc1\xe1\x06"),
    ("null_local_not_minus1", 0x452CF2, b"\x83\xc8\xff", b"\x31\xc0\x90"),
    ("hostile_flag_not_set", 0x452D05, b"\x74\x06", b"\xeb\x06"),
    ("ret_stack_mismatch", 0x452D15, b"\xc2\x08\x00", b"\xc2\x04\x00"),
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


def call_checked(engine, addr, *args, regs=None):
    ret = engine.call(addr, *args, regs=regs, require_return=True)
    sp = engine.mu.reg_read(uc.UC_X86_REG_ESP)
    assert sp == BASE_SP, f"ESP mismatch after {addr:#x}: {sp:#x} != {BASE_SP:#x}"
    return ret


def trunc_div_100(life_u32):
    signed_val = (life_u32 << 7) & 0xFFFFFFFF
    if signed_val >= 0x80000000:
        signed_val -= 0x100000000
    return int(signed_val / 100) & 0xFFFFFFFF


def run_one(path, patch, *, unit_id, mode, owner_id, roster_name, life, local_id, hostile):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)
    log = []

    unit_ptr = 0
    if unit_id is not None:
        unit_ptr = engine.alloc(0x40)
        engine.w32(unit_ptr + 0x0C, unit_id)
        engine.w32(unit_ptr + 0x10, mode)

    local_ptr = 0
    if local_id is not None:
        local_ptr = engine.alloc(0x40)
        engine.w32(local_ptr + 0x0C, local_id)

    flag_ptr = engine.alloc(4)
    width_ptr = engine.alloc(4)
    name_ptr = engine.alloc(0x100)
    engine.w32(flag_ptr, SENTINEL_FLAG)
    engine.w32(width_ptr, SENTINEL_WIDTH)

    engine.hook(
        FN_PET_OWNER,
        lambda cur: log.append(("pet_owner", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or (owner_id & 0xFFFFFFFF),
        0,
    )
    engine.hook(
        FN_ROSTER_NAME,
        lambda cur: log.append(("roster_name", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or roster_name,
        0,
    )
    engine.hook(
        FN_UTF8_TO_UNITS,
        lambda cur: log.append((
            "utf8_to_units",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
        )) or 0,
        1,
    )
    engine.hook(
        FN_ROSTER_LIFE,
        lambda cur: log.append(("roster_life", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or (life & 0xFFFFFFFF),
        0,
    )
    engine.hook(
        FN_LOCAL_PLAYER,
        lambda cur: log.append(("local_player",)) or local_ptr,
        0,
    )
    engine.hook(
        FN_IS_HOSTILE_OR_UNKNOWN,
        lambda cur: log.append((
            "is_hostile",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or hostile,
        0,
    )

    ret = call_checked(
        engine,
        FN_PET_OWNER_LABEL,
        name_ptr,
        width_ptr,
        regs={"eax": unit_ptr, "ebx": flag_ptr},
    )
    return ret, engine.r32(flag_ptr), engine.r32(width_ptr), name_ptr, log


def run_cases(path, patch=None):
    cases = 0

    # 1. Non-null unit whose id has no pet owner (-1) -> returns 0, outputs untouched.
    ret, flag, width, _, log = run_one(
        path, patch, unit_id=0x55, mode=1, owner_id=-1,
        roster_name=OWNER_NAME_PTR, life=100, local_id=7, hostile=1,
    )
    assert ret == 0 and flag == SENTINEL_FLAG and width == SENTINEL_WIDTH
    assert log == [("pet_owner", 0x55)]
    cases += 1

    # 2. Null unit with owner found -> queries pet_owner(-1), returns 1, outputs untouched.
    ret, flag, width, _, log = run_one(
        path, patch, unit_id=None, mode=0, owner_id=42,
        roster_name=OWNER_NAME_PTR, life=100, local_id=7, hostile=1,
    )
    assert ret == 1 and flag == SENTINEL_FLAG and width == SENTINEL_WIDTH
    assert log == [("pet_owner", 0xFFFFFFFF)]
    cases += 1

    # 3. Null unit with no owner (-1) -> queries pet_owner(-1), returns 0.
    ret, flag, width, _, log = run_one(
        path, patch, unit_id=None, mode=0, owner_id=-1,
        roster_name=OWNER_NAME_PTR, life=100, local_id=7, hostile=1,
    )
    assert ret == 0 and flag == SENTINEL_FLAG and width == SENTINEL_WIDTH
    assert log == [("pet_owner", 0xFFFFFFFF)]
    cases += 1

    # 4. Dying (mode 0) and dead (mode 0xc) units -> return 1, outputs untouched.
    for dead_mode in (0, 0x0C):
        ret, flag, width, _, log = run_one(
            path, patch, unit_id=0x77, mode=dead_mode, owner_id=9,
            roster_name=OWNER_NAME_PTR, life=80, local_id=7, hostile=1,
        )
        assert ret == 1 and flag == SENTINEL_FLAG and width == SENTINEL_WIDTH
        assert log == [("pet_owner", 0x77)]
        cases += 1

    # 5. Live unit whose owner has no roster entry -> returns 0, outputs untouched.
    ret, flag, width, _, log = run_one(
        path, patch, unit_id=0x88, mode=1, owner_id=19,
        roster_name=0, life=100, local_id=7, hostile=1,
    )
    assert ret == 0 and flag == SENTINEL_FLAG and width == SENTINEL_WIDTH
    assert log == [("pet_owner", 0x88), ("roster_name", 19)]
    cases += 1

    # 6. Live unit, hostile=1, local player present, across representative life values.
    for life in (0, 1, 50, 99, 100, 127):
        ret, flag, width, name_ptr, log = run_one(
            path, patch, unit_id=0x99, mode=1, owner_id=23,
            roster_name=OWNER_NAME_PTR, life=life, local_id=7, hostile=1,
        )
        assert ret == 1 and flag == 1 and width == trunc_div_100(life)
        assert log == [
            ("pet_owner", 0x99),
            ("roster_name", 23),
            ("utf8_to_units", name_ptr, OWNER_NAME_PTR, 0x80),
            ("roster_life", 23),
            ("local_player",),
            ("is_hostile", 7, 23),
        ]
        cases += 1

    # 7. Live unit, friendly (hostile=0), local player null -> passes -1 to is_hostile, flag=0.
    ret, flag, width, name_ptr, log = run_one(
        path, patch, unit_id=0xAA, mode=5, owner_id=31,
        roster_name=OWNER_NAME_PTR, life=75, local_id=None, hostile=0,
    )
    assert ret == 1 and flag == 0 and width == trunc_div_100(75)
    assert log == [
        ("pet_owner", 0xAA),
        ("roster_name", 31),
        ("utf8_to_units", name_ptr, OWNER_NAME_PTR, 0x80),
        ("roster_life", 31),
        ("local_player",),
        ("is_hostile", 0xFFFFFFFF, 31),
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
    print(f"ok: {total} cases for FUN_00452c70")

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
