#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044e380 (client disconnect handler) in game.exe 1.14d.

# gaps-runs: 0044e380

FUN_0044e380 (125 bytes; ECX = reason, RET 0):

  1. Early-returns (leaving all state untouched) if any of three guards holds:
     - FUN_0044e040(ECX = 0x7a0684) (tick_window_check) returns non-zero;
     - DAT_007a0604 != 0;
     - DAT_007a062c != 0.
  2. Stores reason into DAT_007a05d4; if signed reason >= 0x1d (29), replaces
     DAT_007a05d4 with 9 (negative values pass signed `jl` unchanged).
  3. Calls FUN_00456300(ECX = 1, EDX = 0) (RET 0).
  4. Reads GetTickCount() (IAT 0x6cc260) and writes:
       - DAT_007a0684 = now
       - DAT_007a0688 = 0x9c4 (2500 ms)
       - DAT_007a0620 = 1
       - DAT_007a061c = 0
       - DAT_007a0618 = 0
  5. Tail-jumps to FUN_0044b880(ECX = 0) (RET 0).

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

FN_DISCONNECT = 0x44E380
FN_TAIL_CLEANUP = 0x44B880
FN_TICK_WINDOW = 0x44E040
FN_LOADING_END_WRAP = 0x456300

IAT_GET_TICK = 0x6CC260

DAT_REASON = 0x7A05D4
DAT_GUARD_604 = 0x7A0604
DAT_CONNECT_618 = 0x7A0618
DAT_FLAG_61C = 0x7A061C
DAT_FLAG_620 = 0x7A0620
DAT_GUARD_62C = 0x7A062C
DAT_WIN_BASE = 0x7A0684
DAT_WIN_DUR = 0x7A0688

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("skip_window_guard", 0x44E38D, b"\x85\xc0", b"\x31\xc0"),
    ("skip_flag_604_guard", 0x44E397, b"\x75\x62", b"\x90\x90"),
    ("skip_flag_62c_guard", 0x44E39F, b"\x75\x5a", b"\x90\x90"),
    ("unsigned_reason_cmp", 0x44E3AA, b"\x7c\x0a", b"\x72\x0a"),
    (
        "wrong_reason_fallback",
        0x44E3AC,
        b"\xc7\x05\xd4\x05\x7a\x00\x09\x00\x00\x00",
        b"\xc7\x05\xd4\x05\x7a\x00\x08\x00\x00\x00",
    ),
    (
        "wrong_window_duration",
        0x44E3CB,
        b"\xc7\x05\x88\x06\x7a\x00\xc4\x09\x00\x00",
        b"\xc7\x05\x88\x06\x7a\x00\xc5\x09\x00\x00",
    ),
    (
        "skip_clear_618",
        0x44E3E9,
        b"\xc7\x05\x18\x06\x7a\x00\x00\x00\x00\x00",
        b"\xc7\x05\x18\x06\x7a\x00\x01\x00\x00\x00",
    ),
    ("tail_arg_nonzero", 0x44E3F3, b"\x33\xc9", b"\xb1\x01"),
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

    state = {"win_active": 0, "tick": 0, "tail_ret": 0x1357}
    log = []

    engine.hook(
        FN_TICK_WINDOW,
        lambda cur: log.append(("tick_window", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or state["win_active"],
        0,
    )
    engine.hook(
        FN_LOADING_END_WRAP,
        lambda cur: log.append((
            "loading_end_wrap",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or 0,
        0,
    )
    engine.hook(
        FN_TAIL_CLEANUP,
        lambda cur: log.append(("tail_cleanup", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or state["tail_ret"],
        0,
    )
    tick_stub = make_stub(engine, "GetTickCount", lambda cur: log.append(("get_tick",)) or state["tick"], 0)
    engine.w32(IAT_GET_TICK, tick_stub)

    def reset_globals(guard_604=0, guard_62c=0):
        engine.w32(DAT_REASON, 0x7777)
        engine.w32(DAT_GUARD_604, guard_604)
        engine.w32(DAT_GUARD_62C, guard_62c)
        engine.w32(DAT_CONNECT_618, 1)
        engine.w32(DAT_FLAG_61C, 1)
        engine.w32(DAT_FLAG_620, 0)
        engine.w32(DAT_WIN_BASE, 0x1111)
        engine.w32(DAT_WIN_DUR, 0x2222)

    cases = 0

    # 1..3. Each early-return guard blocks disconnect and leaves all globals untouched.
    for win_active, g604, g62c in ((1, 0, 0), (0, 1, 0), (0, 0, 1)):
        log.clear()
        state["win_active"] = win_active
        state["tick"] = 0x5555
        reset_globals(guard_604=g604, guard_62c=g62c)
        call_checked(engine, FN_DISCONNECT, ecx=8)
        assert log == [("tick_window", DAT_WIN_BASE)]
        assert engine.r32(DAT_REASON) == 0x7777
        assert engine.r32(DAT_CONNECT_618) == 1
        assert engine.r32(DAT_FLAG_61C) == 1
        assert engine.r32(DAT_FLAG_620) == 0
        assert engine.r32(DAT_WIN_BASE) == 0x1111
        assert engine.r32(DAT_WIN_DUR) == 0x2222
        cases += 1

    # 4..8. Active disconnect across reason boundaries (including signed negative -1).
    reason_specs = (
        (0, 0, 0x00010000),
        (0x1C, 0x1C, 0x00020000),
        (0x1D, 9, 0x00030000),
        (100, 9, 0x00040000),
        (0xFFFFFFFF, 0xFFFFFFFF, 0x00050000),
    )
    for raw_reason, want_reason, now in reason_specs:
        log.clear()
        state["win_active"] = 0
        state["tick"] = now
        reset_globals()
        ret = call_checked(engine, FN_DISCONNECT, ecx=raw_reason)
        assert ret == state["tail_ret"]
        assert log == [
            ("tick_window", DAT_WIN_BASE),
            ("loading_end_wrap", 1, 0),
            ("get_tick",),
            ("tail_cleanup", 0),
        ]
        assert engine.r32(DAT_REASON) == want_reason
        assert engine.r32(DAT_WIN_BASE) == now
        assert engine.r32(DAT_WIN_DUR) == 0x9C4
        assert engine.r32(DAT_FLAG_620) == 1
        assert engine.r32(DAT_FLAG_61C) == 0
        assert engine.r32(DAT_CONNECT_618) == 0
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases for FUN_0044e380")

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
