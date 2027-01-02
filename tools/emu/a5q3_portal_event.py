#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058a730 (Quests/a5q3.cpp, object 0xbd event 7) in game.exe 1.14d.

# gaps-runs: 0058a730

FUN_0058a730 (153 bytes; ECX = quest_rec, EDX = obj_unit, RET 0):

  1. Reads mode = obj_unit ? [obj_unit + 0x10] : 0 and dispatches:
     - mode 1: FUN_00624690(obj_unit, 2) (RET 8).
     - mode 2: loads qdata = [quest_rec + 0x18] and level =
       FUN_0061a1b0(FUN_00620bb0(obj_unit)) (RET 4 each):
         * level == 0x6d (Harrogath): increments dword [qdata + 0xdc]; if
           signed [qdata + 0xdc] > 5, sets byte [qdata + 0xae] = 1; then if
           byte [qdata + 0xae] != 0, calls FUN_00624690(obj_unit, 3).
         * level != 0x6d: if byte [qdata + 0xad] != 0, calls
           FUN_00624690(obj_unit, 3) (counter +0xdc untouched).
     - mode 3: FUN_00624690(obj_unit, 4).
     - other modes (0, >= 4, or null obj_unit): no mode change.
  2. Always re-queues event 7 at game->frame (+0xa8) + 0x19 (25 frames) via
     FUN_005417d0(ECX = [quest_rec + 4], EDX = obj_unit, 7, frame + 25, 0, 0)
     (RET 0x10).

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

FN_A5Q3_EVENT = 0x58A730

FN_QUEUE_EVENT = 0x5417D0
FN_ROOM_LEVEL = 0x61A1B0
FN_UNIT_ROOM = 0x620BB0
FN_SET_MODE = 0x624690

ROOM_PTR = 0x12006000

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("mode1_wrong_next", 0x58A79E, b"\x6a\x02", b"\x6a\x03"),
    ("mode3_wrong_next", 0x58A755, b"\x6a\x04", b"\x6a\x05"),
    ("wrong_harrogath_level", 0x58A768, b"\x83\xf8\x6d", b"\x83\xf8\x6e"),
    ("counter_thresh_4", 0x58A774, b"\x83\xbe\xdc\x00\x00\x00\x05", b"\x83\xbe\xdc\x00\x00\x00\x04"),
    ("counter_signed_to_unsigned", 0x58A77B, b"\x7e\x07", b"\x76\x07"),
    ("other_level_flag_wrong_off", 0x58A791, b"\x80\xbe\xad\x00\x00\x00\x00", b"\x80\xbe\xae\x00\x00\x00\x00"),
    ("requeue_wrong_delay", 0x58A7B6, b"\x83\xc2\x19", b"\x83\xc2\x1a"),
    ("requeue_wrong_event", 0x58A7BA, b"\x6a\x07", b"\x6a\x08"),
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

    quest_rec = engine.alloc(0x40)
    game_ptr = engine.alloc(0x100)
    qdata = engine.alloc(0x100)
    obj_unit = engine.alloc(0x40)
    engine.w32(quest_rec + 4, game_ptr)
    engine.w32(quest_rec + 0x18, qdata)

    state = {"level": 0x6D}
    log = []

    engine.hook(FN_UNIT_ROOM, lambda cur: log.append(("unit_room", cur.arg(0))) or ROOM_PTR, 1)
    engine.hook(FN_ROOM_LEVEL, lambda cur: log.append(("room_level", cur.arg(0))) or state["level"], 1)
    engine.hook(FN_SET_MODE, lambda cur: log.append(("set_mode", cur.arg(0), cur.arg(1))) or 0, 2)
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

    def reset(frame, *, mode=0, counter=0, flag_ad=0, flag_ae=0, level=0x6D):
        log.clear()
        state["level"] = level
        engine.w32(game_ptr + 0xA8, frame)
        engine.w32(obj_unit + 0x10, mode)
        engine.w32(qdata + 0xDC, counter & 0xFFFFFFFF)
        engine.mu.mem_write(qdata + 0xAD, bytes((flag_ad, flag_ae)))

    cases = 0

    # 1. Null obj_unit -> mode 0 default, no set_mode, still requeues ev7 at frame + 25.
    reset(100)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=0)
    assert log == [("queue_event", game_ptr, 0, 7, 125, 0, 0)]
    cases += 1

    # 2. Mode 0 and Mode 4 -> no set_mode, requeues ev7.
    for mode in (0, 4):
        reset(200, mode=mode)
        call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
        assert log == [("queue_event", game_ptr, obj_unit, 7, 225, 0, 0)]
        cases += 1

    # 3. Mode 1 -> sets mode 2 and requeues ev7.
    reset(300, mode=1)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert log == [
        ("set_mode", obj_unit, 2),
        ("queue_event", game_ptr, obj_unit, 7, 325, 0, 0),
    ]
    cases += 1

    # 4. Mode 3 -> sets mode 4 and requeues ev7.
    reset(400, mode=3)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert log == [
        ("set_mode", obj_unit, 4),
        ("queue_event", game_ptr, obj_unit, 7, 425, 0, 0),
    ]
    cases += 1

    # 5. Mode 2 in Harrogath (0x6d), counter 4 -> 5 (<= 5): flag_ae stays 0, no set_mode.
    reset(500, mode=2, counter=4, flag_ad=1, flag_ae=0, level=0x6D)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 5
    assert engine.read(qdata + 0xAE, 1) == b"\x00"
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("queue_event", game_ptr, obj_unit, 7, 525, 0, 0),
    ]
    cases += 1

    # 6. Mode 2 in Harrogath (0x6d), counter -2 -> -1 (signed <= 5): flag_ae stays 0.
    reset(550, mode=2, counter=-2, flag_ad=0, flag_ae=0, level=0x6D)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 0xFFFFFFFF
    assert engine.read(qdata + 0xAE, 1) == b"\x00"
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("queue_event", game_ptr, obj_unit, 7, 575, 0, 0),
    ]
    cases += 1

    # 7. Mode 2 in Harrogath (0x6d), counter 5 -> 6 (> 5): sets flag_ae = 1 and mode 3.
    reset(600, mode=2, counter=5, flag_ad=0, flag_ae=0, level=0x6D)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 6
    assert engine.read(qdata + 0xAE, 1) == b"\x01"
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("set_mode", obj_unit, 3),
        ("queue_event", game_ptr, obj_unit, 7, 625, 0, 0),
    ]
    cases += 1

    # 8. Mode 2 in Harrogath (0x6d), counter 0 -> 1, flag_ae already 1 -> sets mode 3.
    reset(650, mode=2, counter=0, flag_ad=0, flag_ae=1, level=0x6D)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 1
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("set_mode", obj_unit, 3),
        ("queue_event", game_ptr, obj_unit, 7, 675, 0, 0),
    ]
    cases += 1

    # 9. Mode 2 outside Harrogath (0x72), flag_ad=0, flag_ae=1 -> no set_mode, counter untouched.
    reset(700, mode=2, counter=5, flag_ad=0, flag_ae=1, level=0x72)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 5
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("queue_event", game_ptr, obj_unit, 7, 725, 0, 0),
    ]
    cases += 1

    # 10. Mode 2 outside Harrogath (0x72), flag_ad=1, flag_ae=0 -> sets mode 3, counter untouched.
    reset(800, mode=2, counter=2, flag_ad=1, flag_ae=0, level=0x72)
    call_checked(engine, FN_A5Q3_EVENT, ecx=quest_rec, edx=obj_unit)
    assert engine.r32(qdata + 0xDC) == 2
    assert log == [
        ("unit_room", obj_unit),
        ("room_level", ROOM_PTR),
        ("set_mode", obj_unit, 3),
        ("queue_event", game_ptr, obj_unit, 7, 825, 0, 0),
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
    print(f"ok: {total} cases for FUN_0058a730")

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
