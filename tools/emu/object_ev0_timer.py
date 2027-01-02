#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00581700 (object event 0 timer/mode transition) in game.exe 1.14d.

# gaps-runs: 00581700

FUN_00581700 (146 bytes; ECX = game, EDX = unit, RET 0; object event table
0x6e19b0 entry 0):

  1. When unit != NULL and unit->mode (+0x10) == 1, updates unit->mode to 2.
     Other modes and a null unit leave memory untouched.
  2. Looks up room = FUN_00620bb0(unit) (RET 4), gets the 64-bit seed pointer
     via seed = FUN_00546fa0(ECX = game, EDX = room) (RET 0), and runs
     FUN_00581680(EDI = unit, stack0 = game) (RET 4).
  3. Advances the 64-bit D2 LCG in place at seed:
         prod = seed[0] * 0x6ac690c5 + seed[1]
         seed[0] = prod & 0xffffffff
         seed[1] = (prod >> 32) & 0xffffffff
  4. Re-queues object event 0 at fire_frame = game->frame (+0xa8) + 15 +
     (seed[0] % 35) (unsigned) via FUN_005417d0(ECX = game, EDX = unit,
     0, fire_frame, 0, 0) (RET 0x10).

--mutation-check injects eight bytecode defects into stock game.exe memory
and confirms the oracle catches each one.
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

FN_OBJ_EV0 = 0x581700

FN_QUEUE_EVENT = 0x5417D0
FN_ROOM_SEED = 0x546FA0
FN_OBJ_PULSE = 0x581680
FN_UNIT_ROOM = 0x620BB0

ROOM_PTR = 0x12003000

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("mode_not_set_to_2", 0x581717, b"\xc7\x47\x10\x02\x00\x00\x00", b"\xc7\x47\x10\x03\x00\x00\x00"),
    ("mode_guard_skipped", 0x581715, b"\x75\x07", b"\x90\x90"),
    ("lcg_mult_changed", 0x581737, b"\xb9\xc5\x90\xc6\x6a", b"\xb9\xc4\x90\xc6\x6a"),
    ("lcg_no_carry", 0x581753, b"\x13\xc2", b"\x01\xd0"),
    ("mod_divisor_wrong", 0x58176A, b"\x6b\xc0\x23", b"\x6b\xc0\x22"),
    ("delay_base_wrong", 0x581779, b"\x8d\x44\x0a\x0f", b"\x8d\x44\x0a\x10"),
    ("event_type_nonzero", 0x581780, b"\x6a\x00", b"\x6a\x01"),
    ("seed_lo_not_stored", 0x58176D, b"\x89\x0e", b"\x90\x90"),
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


def step_lcg(seed_lo, seed_hi):
    prod = seed_lo * 0x6AC690C5 + seed_hi
    return prod & 0xFFFFFFFF, (prod >> 32) & 0xFFFFFFFF


def run_cases(path, patch=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)

    game_ptr = engine.alloc(0x100)
    unit_ptr = engine.alloc(0x40)
    seed_ptr = engine.alloc(8)
    log = []

    engine.hook(FN_UNIT_ROOM, lambda cur: log.append(("unit_room", cur.arg(0))) or ROOM_PTR, 1)
    engine.hook(
        FN_ROOM_SEED,
        lambda cur: log.append((
            "room_seed",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or seed_ptr,
        0,
    )
    engine.hook(
        FN_OBJ_PULSE,
        lambda cur: log.append(("obj_pulse", cur.mu.reg_read(uc.UC_X86_REG_EDI), cur.arg(0))) or 0,
        1,
    )
    engine.hook(
        FN_QUEUE_EVENT,
        lambda cur: log.append((
            "queue_event",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
            cur.arg(1),
            cur.arg(2),
            cur.arg(3),
        )) or 0,
        4,
    )

    rng = random.Random(0x581700)
    cases = 0

    # Edge cases: carry overflow into hi, null unit, mode transitions (0, 1, 2, 5),
    # plus 24 pseudo-random seeds across the full 32-bit range.
    fixed_specs = [
        (True, 1, 100, 0xFFFFFFFF, 0xFFFFFFFF),
        (True, 1, 250, 0x00000001, 0xFFFFFFFF),
        (True, 0, 500, 0x12345678, 0x9ABCDEF0),
        (True, 2, 750, 0x00000000, 0x00000000),
        (True, 5, 999, 0x80000001, 0x7FFFFFFF),
        (False, 0, 42, 0xDEADBEEF, 0x01020304),
    ]
    for _ in range(24):
        fixed_specs.append((
            True,
            rng.choice((0, 1, 2, 3)),
            rng.randrange(0, 0x100000),
            rng.getrandbits(32),
            rng.getrandbits(32),
        ))

    for with_unit, init_mode, game_frame, seed_lo, seed_hi in fixed_specs:
        log.clear()
        engine.w32(game_ptr + 0xA8, game_frame)
        engine.w32(seed_ptr, seed_lo)
        engine.w32(seed_ptr + 4, seed_hi)
        uptr = unit_ptr if with_unit else 0
        if with_unit:
            engine.w32(unit_ptr + 0x10, init_mode)

        call_checked(engine, FN_OBJ_EV0, ecx=game_ptr, edx=uptr)

        want_lo, want_hi = step_lcg(seed_lo, seed_hi)
        want_frame = (game_frame + 15 + (want_lo % 35)) & 0xFFFFFFFF
        assert engine.r32(seed_ptr) == want_lo
        assert engine.r32(seed_ptr + 4) == want_hi
        if with_unit:
            want_mode = 2 if init_mode == 1 else init_mode
            assert engine.r32(unit_ptr + 0x10) == want_mode
        assert log == [
            ("unit_room", uptr),
            ("room_seed", game_ptr, ROOM_PTR),
            ("obj_pulse", uptr, game_ptr),
            ("queue_event", game_ptr, uptr, 0, want_frame, 0, 0),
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
    print(f"ok: {total} cases for FUN_00581700")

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
