#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044c5e0 (window activation/focus message handler) in game.exe 1.14d.

# gaps-runs: 0044c5e0

FUN_0044c5e0 (179 bytes; stack0 = msg record pointer, RET 4):

  Always stores DAT_0070f7e0 = [msg + 8] and clears [msg + 0x18] = 0.
  1. When [msg + 8] != 0:
     - Calls FUN_00455f20(ECX = 0xd, EDX = 1, stack0 = 0) (RET 4).
     - Clears DAT_007a0664 = 0 (Stand Still).
     - Calls FUN_00466fe0() (RET 0) and FUN_004fb130(ECX = 0) (RET 0).
  2. When [msg + 8] == 0:
     - Calls FUN_00469d90(ECX = 0x22, EDX = 1) (RET 0).  If non-zero, calls
       vk = FUN_00469aa0(ECX = 0x22, EDX = 1) (RET 0) and
       GetAsyncKeyState(vk & 0xffff) (IAT 0x6cc460, stdcall 1); when bit 15
       of the returned 16-bit state is clear (signed AX >= 0), clears
       DAT_007a065c = 0.
     - If DAT_0070f234 != 0x10, calls FUN_0044c060() (RET 0).
     - If DAT_0070f2bc != 0x10, sets DAT_0070f2bc = 0x10, DAT_007a0654 = 0,
       DAT_007a0670 = 1, DAT_007a0658 = 0, and calls FUN_00466ff0() (RET 0).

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

FN_ACTIVATE_MSG = 0x44C5E0

FN_LEFT_REFRESH = 0x44C060
FN_PANEL_SET = 0x455F20
FN_CURSOR_CLEAR_FE0 = 0x466FE0
FN_CURSOR_CLEAR_FF0 = 0x466FF0
FN_KEY_GET = 0x469AA0
FN_KEY_HAS = 0x469D90
FN_PALETTE_FADE = 0x4FB130

IAT_GET_ASYNC_KEY = 0x6CC460

DAT_LEFT_BTN = 0x70F234
DAT_RIGHT_BTN = 0x70F2BC
DAT_ACTIVE_FLAG = 0x70F7E0
DAT_RIGHT_HOLD = 0x7A0654
DAT_HOLD_FLAG_58 = 0x7A0658
DAT_RUN_KEY = 0x7A065C
DAT_STAND_STILL = 0x7A0664
DAT_RIGHT_REL_70 = 0x7A0670

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("skip_store_70f7e0", 0x44C5ED, b"\xa3\xe0\xf7\x70\x00", b"\x90" * 5),
    ("wrong_panel_id", 0x44C5FB, b"\x8d\x4f\x0d", b"\x8d\x4f\x0c"),
    ("skip_clear_stand_still", 0x44C603, b"\x89\x3d\x64\x06\x7a\x00", b"\x90" * 6),
    ("wrong_key_action_id", 0x44C61E, b"\xb9\x22\x00\x00\x00", b"\xb9\x21\x00\x00\x00"),
    ("invert_async_key_sign", 0x44C646, b"\x78\x06", b"\x79\x06"),
    ("wrong_left_btn_cmp", 0x44C64E, b"\x83\x3d\x34\xf2\x70\x00\x10", b"\x83\x3d\x34\xf2\x70\x00\x11"),
    ("skip_right_btn_reset", 0x44C663, b"\x74\x25", b"\xeb\x25"),
    ("ret_stack_mismatch", 0x44C690, b"\xc2\x04\x00", b"\xc3\x90\x90"),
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

    msg = engine.alloc(0x40)
    state = {"key_has": 0, "key_vk": 0x10, "async_state": 0}
    log = []

    engine.hook(
        FN_PANEL_SET,
        lambda cur: log.append((
            "panel_set",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
        )) or 0,
        1,
    )
    engine.hook(FN_CURSOR_CLEAR_FE0, lambda cur: log.append(("clear_fe0",)) or 0, 0)
    engine.hook(FN_CURSOR_CLEAR_FF0, lambda cur: log.append(("clear_ff0",)) or 0, 0)
    engine.hook(
        FN_PALETTE_FADE,
        lambda cur: log.append(("palette_fade", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or 0,
        0,
    )
    engine.hook(
        FN_KEY_HAS,
        lambda cur: log.append((
            "key_has",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or state["key_has"],
        0,
    )
    engine.hook(
        FN_KEY_GET,
        lambda cur: log.append((
            "key_get",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or state["key_vk"],
        0,
    )
    engine.hook(FN_LEFT_REFRESH, lambda cur: log.append(("left_refresh",)) or 0, 0)

    async_stub = make_stub(
        engine,
        "GetAsyncKeyState",
        lambda cur: log.append(("async_key", cur.arg(0))) or state["async_state"],
        1,
    )
    engine.w32(IAT_GET_ASYNC_KEY, async_stub)

    def reset_state(*, msg8, left_btn=0x10, right_btn=0x10):
        engine.w32(msg + 8, msg8)
        engine.w32(msg + 0x18, 1)
        engine.w32(DAT_ACTIVE_FLAG, 0x9999)
        engine.w32(DAT_STAND_STILL, 1)
        engine.w32(DAT_RUN_KEY, 1)
        engine.w32(DAT_LEFT_BTN, left_btn)
        engine.w32(DAT_RIGHT_BTN, right_btn)
        engine.w32(DAT_RIGHT_HOLD, 1)
        engine.w32(DAT_HOLD_FLAG_58, 1)
        engine.w32(DAT_RIGHT_REL_70, 0)

    cases = 0

    # 1. [msg+8] != 0: clears panel 0xd, Stand Still, cursor, palette fade, [msg+0x18].
    log.clear()
    reset_state(msg8=1)
    call_checked(engine, FN_ACTIVATE_MSG, msg)
    assert engine.r32(DAT_ACTIVE_FLAG) == 1
    assert engine.r32(DAT_STAND_STILL) == 0
    assert engine.r32(msg + 0x18) == 0
    assert log == [
        ("panel_set", 0x0D, 1, 0),
        ("clear_fe0",),
        ("palette_fade", 0),
    ]
    cases += 1

    # 2. [msg+8] == 0, key_has=0, both mouse buttons already 0x10 -> no refresh/reset.
    log.clear()
    state["key_has"] = 0
    reset_state(msg8=0, left_btn=0x10, right_btn=0x10)
    call_checked(engine, FN_ACTIVATE_MSG, msg)
    assert engine.r32(DAT_ACTIVE_FLAG) == 0
    assert engine.r32(DAT_RUN_KEY) == 1
    assert engine.r32(DAT_RIGHT_HOLD) == 1
    assert engine.r32(DAT_RIGHT_REL_70) == 0
    assert engine.r32(msg + 0x18) == 0
    assert log == [("key_has", 0x22, 1)]
    cases += 1

    # 3. [msg+8] == 0, key_has=1, key UP (0x0001, bit 15 clear), left != 0x10, right != 0x10.
    log.clear()
    state["key_has"] = 1
    state["key_vk"] = 0x12340052  # upper 16 bits masked by movzx ecx, ax -> 0x52
    state["async_state"] = 0x0001
    reset_state(msg8=0, left_btn=0x04, right_btn=0x08)
    call_checked(engine, FN_ACTIVATE_MSG, msg)
    assert engine.r32(DAT_ACTIVE_FLAG) == 0
    assert engine.r32(DAT_RUN_KEY) == 0
    assert engine.r32(DAT_RIGHT_BTN) == 0x10
    assert engine.r32(DAT_RIGHT_HOLD) == 0
    assert engine.r32(DAT_RIGHT_REL_70) == 1
    assert engine.r32(DAT_HOLD_FLAG_58) == 0
    assert engine.r32(msg + 0x18) == 0
    assert log == [
        ("key_has", 0x22, 1),
        ("key_get", 0x22, 1),
        ("async_key", 0x0052),
        ("left_refresh",),
        ("clear_ff0",),
    ]
    cases += 1

    # 4. [msg+8] == 0, key_has=1, key DOWN (0x8000, bit 15 set) -> keeps DAT_007a065c = 1.
    log.clear()
    state["key_has"] = 1
    state["key_vk"] = 0x0010
    state["async_state"] = 0x8000
    reset_state(msg8=0, left_btn=0x10, right_btn=0x10)
    call_checked(engine, FN_ACTIVATE_MSG, msg)
    assert engine.r32(DAT_RUN_KEY) == 1
    assert engine.r32(msg + 0x18) == 0
    assert log == [
        ("key_has", 0x22, 1),
        ("key_get", 0x22, 1),
        ("async_key", 0x0010),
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
    print(f"ok: {total} cases for FUN_0044c5e0")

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
