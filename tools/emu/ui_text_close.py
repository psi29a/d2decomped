#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a08c0 and its tail-jump thunk FUN_004a1760 in game.exe 1.14d.

# gaps-runs: 004a08c0 004a1760

FUN_004a08c0 (UI/text.cpp) is the text/dialog close dispatcher, and
FUN_004a1760 is its five-byte tail jump (`jmp 0x4a08c0`):

  1. Always writes DAT_007bf1bc = 1.
  2. Speech/NPC-text path (DAT_007bf20a != 0 || DAT_007bf1c0 == 1):
     - If callback DAT_007bf258 != 0: calls FUN_0049f960(), FUN_00453ae0(),
       then (*DAT_007bf258)(ecx=DAT_007bf25c, edx=1, stack0=DAT_007bf23f)
       (ret 4).  If the callback returns non-zero, clears DAT_007bf23f = 0
       and returns 1 immediately (leaving DAT_007bf20a and DAT_007bf27c
       untouched).  If it returns 0 and DAT_007bf20a != 0, calls
       FUN_004b3d10(ecx=DAT_007bf202).
     - Else (DAT_007bf258 == 0): if DAT_007bf20a != 0 calls
       FUN_004b3d10(ecx=DAT_007bf202), else calls FUN_0049f960(); then calls
       FUN_00453ae0().
     - Common tail: clears DAT_007bf20a = 0; if DAT_007bf27c == 1, clears it
       and calls FUN_00451e10(ecx=FUN_004f59a0(), edx=0x722600, stack0=7)
       (ret 4).  Clears DAT_007bf23f = 0 and returns 1.
  3. Alternate text-node path (DAT_007bf20a == 0 && DAT_007bf1c0 != 1):
     - If DAT_007bf1c4 != 1 or DAT_007bf1c8 == 1: clears DAT_007bf23f = 0
       and returns 0.
     - Otherwise calls FUN_0049d410(DAT_007bf1a8) (ret 4) and
       FUN_0040b3c0(ecx=DAT_007bf1a8, edx=0x6da13c, stack0=0x949, stack1=0)
       (ret 8), clears DAT_007bf1a8/1c4/1c8/23f, and returns 1.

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

FN_TEXT_CLOSE = 0x4A08C0
FN_TEXT_CLOSE_THUNK = 0x4A1760

FN_FOG_FREE = 0x40B3C0
FN_UI_CLOSE = 0x451E10
FN_INPUT_DELAY = 0x453AE0
FN_NODE_DESTROY = 0x49D410
FN_TEXT_CLEAR = 0x49F960
FN_NPC_CLOSE = 0x4B3D10
FN_GET_HWND = 0x4F59A0

DAT_SRC_FILE = 0x6DA13C
DAT_UI_QUEUE = 0x722600

DAT_NODE_PTR = 0x7BF1A8
DAT_CLOSED_FLAG = 0x7BF1BC
DAT_TEXT_ACTIVE = 0x7BF1C0
DAT_NODE_ACTIVE = 0x7BF1C4
DAT_NODE_LOCKED = 0x7BF1C8
DAT_NPC_ARG = 0x7BF202
DAT_SPEECH_ACTIVE = 0x7BF20A
DAT_CLOSE_ARG = 0x7BF23F
DAT_CALLBACK = 0x7BF258
DAT_CALLBACK_CTX = 0x7BF25C
DAT_QUEUED_UI7 = 0x7BF27C

ALL_GLOBALS = (
    DAT_NODE_PTR,
    DAT_CLOSED_FLAG,
    DAT_TEXT_ACTIVE,
    DAT_NODE_ACTIVE,
    DAT_NODE_LOCKED,
    DAT_NPC_ARG,
    DAT_SPEECH_ACTIVE,
    DAT_CLOSE_ARG,
    DAT_CALLBACK,
    DAT_CALLBACK_CTX,
    DAT_QUEUED_UI7,
)

SENTINEL_HWND = 0x11002233

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("no_set_flag_bc", 0x4A08D3, b"\x89\x3d\xbc\xf1\x7b\x00", b"\x90" * 6),
    ("skip_c8_guard", 0x4A08F9, b"\x75\x09", b"\xeb\x09"),
    ("wrong_free_line", 0x4A0939, b"\x68\x49\x09\x00\x00", b"\x68\x48\x09\x00\x00"),
    ("callback_wrong_edx", 0x4A0983, b"\x8b\xd7", b"\x31\xd2"),
    ("ignore_callback_nonzero", 0x4A098D, b"\x75\x57", b"\x90\x90"),
    ("wrong_ui_id", 0x4A09CD, b"\x6a\x07", b"\x6a\x08"),
    ("skip_clear_23f", 0x4A09E9, b"\x89\x35\x3f\xf2\x7b\x00", b"\x90" * 6),
    ("thunk_noop", 0x4A1760, b"\xe9\x5b\xf1\xff\xff", b"\x31\xc0\xc3\x90\x90"),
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


def setup_machine(path, patch, cb_return=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)
    log = []

    engine.hook(FN_TEXT_CLEAR, lambda cur: log.append(("clear_text",)) or 0, 0)
    engine.hook(FN_INPUT_DELAY, lambda cur: log.append(("delay_input",)) or 0, 0)
    engine.hook(
        FN_NPC_CLOSE,
        lambda cur: log.append(("npc_close", cur.mu.reg_read(uc.UC_X86_REG_ECX))) or 0,
        0,
    )
    engine.hook(FN_GET_HWND, lambda cur: log.append(("get_hwnd",)) or SENTINEL_HWND, 0)
    engine.hook(
        FN_UI_CLOSE,
        lambda cur: log.append((
            "close_ui",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
        )) or 0,
        1,
    )
    engine.hook(
        FN_NODE_DESTROY,
        lambda cur: log.append(("node_destroy", cur.arg(0))) or 0,
        1,
    )
    engine.hook(
        FN_FOG_FREE,
        lambda cur: log.append((
            "fog_free",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
            cur.arg(0),
            cur.arg(1),
        )) or 1,
        2,
    )

    for gaddr in ALL_GLOBALS:
        engine.w32(gaddr, 0)

    cb_addr = 0
    if cb_return is not None:
        def cb_handler(cur):
            log.append((
                "cb",
                cur.mu.reg_read(uc.UC_X86_REG_ECX),
                cur.mu.reg_read(uc.UC_X86_REG_EDX),
                cur.arg(0),
            ))
            return cb_return

        cb_addr = make_stub(engine, "text_close_cb", cb_handler, 1)

    return engine, log, cb_addr


def run_cases(path, patch=None):
    cases = 0

    # 1. Branch A: speech active, no callback, queued UI 7 set.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_SPEECH_ACTIVE, 1)
    engine.w32(DAT_NPC_ARG, 0x5151)
    engine.w32(DAT_QUEUED_UI7, 1)
    engine.w32(DAT_CLOSE_ARG, 9)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_SPEECH_ACTIVE) == 0
    assert engine.r32(DAT_QUEUED_UI7) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("npc_close", 0x5151),
        ("delay_input",),
        ("get_hwnd",),
        ("close_ui", SENTINEL_HWND, DAT_UI_QUEUE, 7),
    ]
    cases += 1

    # 2. Branch A: text active (speech inactive), no callback, no queued UI 7.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_TEXT_ACTIVE, 1)
    engine.w32(DAT_CLOSE_ARG, 4)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_SPEECH_ACTIVE) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [("clear_text",), ("delay_input",)]
    cases += 1

    # 3. Branch A: callback returns non-zero -> early exit preserves speech & UI7 flags.
    engine, log, cb_addr = setup_machine(path, patch, cb_return=1)
    engine.w32(DAT_SPEECH_ACTIVE, 1)
    engine.w32(DAT_CALLBACK, cb_addr)
    engine.w32(DAT_CALLBACK_CTX, 0xBEEF)
    engine.w32(DAT_CLOSE_ARG, 0x2A)
    engine.w32(DAT_QUEUED_UI7, 1)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_SPEECH_ACTIVE) == 1
    assert engine.r32(DAT_QUEUED_UI7) == 1
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("clear_text",),
        ("delay_input",),
        ("cb", 0xBEEF, 1, 0x2A),
    ]
    cases += 1

    # 4. Branch A: callback returns 0 with speech active -> calls npc_close, clears speech.
    engine, log, cb_addr = setup_machine(path, patch, cb_return=0)
    engine.w32(DAT_SPEECH_ACTIVE, 1)
    engine.w32(DAT_CALLBACK, cb_addr)
    engine.w32(DAT_CALLBACK_CTX, 0xCAFE)
    engine.w32(DAT_NPC_ARG, 0x7777)
    engine.w32(DAT_CLOSE_ARG, 5)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_SPEECH_ACTIVE) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("clear_text",),
        ("delay_input",),
        ("cb", 0xCAFE, 1, 5),
        ("npc_close", 0x7777),
    ]
    cases += 1

    # 5. Branch A: callback returns 0 with text-only active and queued UI 7.
    engine, log, cb_addr = setup_machine(path, patch, cb_return=0)
    engine.w32(DAT_TEXT_ACTIVE, 1)
    engine.w32(DAT_CALLBACK, cb_addr)
    engine.w32(DAT_CALLBACK_CTX, 0x1234)
    engine.w32(DAT_CLOSE_ARG, 3)
    engine.w32(DAT_QUEUED_UI7, 1)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_QUEUED_UI7) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("clear_text",),
        ("delay_input",),
        ("cb", 0x1234, 1, 3),
        ("get_hwnd",),
        ("close_ui", SENTINEL_HWND, DAT_UI_QUEUE, 7),
    ]
    cases += 1

    # 6. Branch B: node inactive (DAT_007bf1c4 != 1) -> returns 0, clears close arg.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_CLOSE_ARG, 11)
    assert call_checked(engine, FN_TEXT_CLOSE) == 0
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == []
    cases += 1

    # 7. Branch B: node active but locked (DAT_007bf1c8 == 1) -> returns 0, node untouched.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_NODE_ACTIVE, 1)
    engine.w32(DAT_NODE_LOCKED, 1)
    engine.w32(DAT_NODE_PTR, 0x12340010)
    engine.w32(DAT_CLOSE_ARG, 12)
    assert call_checked(engine, FN_TEXT_CLOSE) == 0
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_NODE_PTR) == 0x12340010
    assert engine.r32(DAT_NODE_ACTIVE) == 1
    assert engine.r32(DAT_NODE_LOCKED) == 1
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == []
    cases += 1

    # 8. Branch B: node active and unlocked -> destroys and frees node, clears globals, returns 1.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_NODE_ACTIVE, 1)
    engine.w32(DAT_NODE_PTR, 0x12340020)
    engine.w32(DAT_CLOSE_ARG, 13)
    assert call_checked(engine, FN_TEXT_CLOSE) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_NODE_PTR) == 0
    assert engine.r32(DAT_NODE_ACTIVE) == 0
    assert engine.r32(DAT_NODE_LOCKED) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("node_destroy", 0x12340020),
        ("fog_free", 0x12340020, DAT_SRC_FILE, 0x949, 0),
    ]
    cases += 1

    # 9. FUN_004a1760 tail jump into Branch A.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_SPEECH_ACTIVE, 1)
    engine.w32(DAT_NPC_ARG, 0x8888)
    engine.w32(DAT_QUEUED_UI7, 1)
    engine.w32(DAT_CLOSE_ARG, 7)
    assert call_checked(engine, FN_TEXT_CLOSE_THUNK) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_SPEECH_ACTIVE) == 0
    assert engine.r32(DAT_QUEUED_UI7) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("npc_close", 0x8888),
        ("delay_input",),
        ("get_hwnd",),
        ("close_ui", SENTINEL_HWND, DAT_UI_QUEUE, 7),
    ]
    cases += 1

    # 10. FUN_004a1760 tail jump into Branch B.
    engine, log, _ = setup_machine(path, patch)
    engine.w32(DAT_NODE_ACTIVE, 1)
    engine.w32(DAT_NODE_PTR, 0x12340030)
    engine.w32(DAT_CLOSE_ARG, 2)
    assert call_checked(engine, FN_TEXT_CLOSE_THUNK) == 1
    assert engine.r32(DAT_CLOSED_FLAG) == 1
    assert engine.r32(DAT_NODE_PTR) == 0
    assert engine.r32(DAT_NODE_ACTIVE) == 0
    assert engine.r32(DAT_CLOSE_ARG) == 0
    assert log == [
        ("node_destroy", 0x12340030),
        ("fog_free", 0x12340030, DAT_SRC_FILE, 0x949, 0),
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
    print(f"ok: {total} cases across FUN_004a08c0 and FUN_004a1760")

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
