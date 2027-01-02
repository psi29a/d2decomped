#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00515c60 (sample volume ramp) in game.exe 1.14d.

# gaps-runs: 00515c60

FUN_00515c60 (114 bytes; ECX = sample, EDX = target volume, stack0 = duration,
RET 4):

  1. Asserts sample != NULL (line 0x39e).
  2. Calls FUN_00513b50() (sound_get_881768, RET 0); if 0, returns immediately
     without touching the critical section or sample fields.
  3. Under critical section 0x88174c (EnterCriticalSection / LeaveCriticalSection),
     writes:
       - [sample + 0x4c] = 1
       - [sample + 0x50] = [sample + 0x38] (current volume)
       - [sample + 0x54] = target (EDX)
       - [sample + 0x58] = now (GetTickCount())
       - [sample + 0x5c] = (now + duration) & 0xffffffff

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

FN_VOLUME_RAMP = 0x515C60
FN_SOUND_UP = 0x513B50

IAT_LEAVE_CS = 0x6CC214
IAT_ENTER_CS = 0x6CC218
IAT_GET_TICK = 0x6CC260

DAT_SOUND_CS = 0x88174C

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("sound_gate_ignored", 0x515C93, b"\x74\x37", b"\x90\x90"),
    ("wrong_cs_enter", 0x515C95, b"\x68\x4c\x17\x88\x00", b"\x68\x50\x17\x88\x00"),
    ("flag_4c_not_1", 0x515CA3, b"\xc7\x46\x4c\x01\x00\x00\x00", b"\xc7\x46\x4c\x02\x00\x00\x00"),
    ("start_vol_wrong_off", 0x515CA0, b"\x8b\x46\x38", b"\x8b\x46\x3c"),
    ("target_not_stored", 0x515CAD, b"\x89\x7e\x54", b"\x90\x90\x90"),
    ("end_tick_no_add", 0x515CBC, b"\x03\xc1", b"\x90\x90"),
    ("wrong_cs_leave", 0x515CBE, b"\x68\x4c\x17\x88\x00", b"\x68\x50\x17\x88\x00"),
    ("ret_stack_mismatch", 0x515CCF, b"\xc2\x04\x00", b"\xc3\x90\x90"),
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


def make_stub(engine, name, handler, nstack):
    addr = emu.STUB + 16 * (len(engine.slots) + 1)
    engine.slots[addr] = (name, lambda cur: (handler(cur), nstack))
    return addr


def run_cases(path, patch=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)

    sample = engine.alloc(0x80)
    state = {"sound_up": 0, "tick": 0}
    log = []

    engine.hook(FN_SOUND_UP, lambda cur: log.append(("sound_up",)) or state["sound_up"], 0)

    enter_stub = make_stub(engine, "EnterCriticalSection", lambda cur: log.append(("enter_cs", cur.arg(0))) or 0, 1)
    leave_stub = make_stub(engine, "LeaveCriticalSection", lambda cur: log.append(("leave_cs", cur.arg(0))) or 0, 1)
    tick_stub = make_stub(engine, "GetTickCount", lambda cur: log.append(("get_tick",)) or state["tick"], 0)
    engine.w32(IAT_ENTER_CS, enter_stub)
    engine.w32(IAT_LEAVE_CS, leave_stub)
    engine.w32(IAT_GET_TICK, tick_stub)

    cases = 0

    # 1. Sound off (FUN_00513b50 == 0) -> leaves sample untouched, never touches CS or tick.
    log.clear()
    state["sound_up"] = 0
    state["tick"] = 0x1000
    engine.w32(sample + 0x38, 80)
    engine.w32(sample + 0x3C, 999)
    for off, val in ((0x4C, 7), (0x50, 8), (0x54, 9), (0x58, 10), (0x5C, 11)):
        engine.w32(sample + off, val)
    call_checked(engine, FN_VOLUME_RAMP, 200, ecx=sample, edx=0)
    assert log == [("sound_up",)]
    for off, val in ((0x4C, 7), (0x50, 8), (0x54, 9), (0x58, 10), (0x5C, 11)):
        assert engine.r32(sample + off) == val
    cases += 1

    # 2..5. Sound up: fade out, fade in, zero duration, and 32-bit tick wraparound.
    specs = (
        (127, 999, 0, 200, 0x00010000),
        (0, 555, 100, 500, 0x12345678),
        (64, 111, 32, 0, 0x0000ABCD),
        (90, 222, 10, 0x200, 0xFFFFFF00),
    )
    for cur_vol, neighbor_3c, target, duration, now in specs:
        log.clear()
        state["sound_up"] = 1
        state["tick"] = now
        engine.w32(sample + 0x38, cur_vol)
        engine.w32(sample + 0x3C, neighbor_3c)
        for off in (0x4C, 0x50, 0x54, 0x58, 0x5C):
            engine.w32(sample + off, 0xDEADBEEF)
        call_checked(engine, FN_VOLUME_RAMP, duration, ecx=sample, edx=target)
        assert log == [
            ("sound_up",),
            ("enter_cs", DAT_SOUND_CS),
            ("get_tick",),
            ("leave_cs", DAT_SOUND_CS),
        ]
        assert engine.r32(sample + 0x4C) == 1
        assert engine.r32(sample + 0x50) == cur_vol
        assert engine.r32(sample + 0x54) == target
        assert engine.r32(sample + 0x58) == now
        assert engine.r32(sample + 0x5C) == ((now + duration) & 0xFFFFFFFF)
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases for FUN_00515c60")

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
