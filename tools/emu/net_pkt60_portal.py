#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004bdf30 (S->C 0x60 town portal state/level updater) in game.exe 1.14d.

# gaps-runs: 004bdf30

FUN_004bdf30 (146 bytes; ECX = 7-byte packet [0x60, flags, level, u32 unit_id],
RET 0; called by FUN_0045e610):

  1. Asserts pkt != NULL (line 0x556).
  2. Looks up object unit via FUN_00463990(ECX = *(u32*)(pkt + 3), EDX = 2)
     (RET 0).  If not found (null), returns cleanly.
  3. Asserts unit->class (+0x04) is 0x3b (Town Portal) or 0x3c (Permanent Town
     Portal) (line 0x560).
  4. Writes byte [unit->data (+0x14) + 4] = pkt[2] (destination level id).
  5. Reads current flags byte via real FUN_006222c0(unit) ([obj_data + 5]),
     ORs in bit 2 when (pkt[1] & 2) != 0 and bit 1 when (pkt[1] & 1) != 0
     (preserving all existing bits and ignoring higher bits of pkt[1]), and
     writes it back via real FUN_00622300(unit, flags).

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

FN_PKT60_PORTAL = 0x4BDF30
FN_FIND_UNIT = 0x463990

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("lookup_wrong_type", 0x4BDF5E, b"\xba\x02\x00\x00\x00", b"\xba\x01\x00\x00\x00"),
    ("wrong_id_offset", 0x4BDF5B, b"\x8b\x4f\x03", b"\x8b\x4f\x02"),
    ("wrong_level_offset", 0x4BDF82, b"\x8a\x47\x02", b"\x8a\x47\x01"),
    ("skip_level_store", 0x4BDF94, b"\x88\x41\x04", b"\x90\x90\x90"),
    ("wrong_flags_offset", 0x4BDF9F, b"\x8a\x47\x01", b"\x8a\x47\x02"),
    ("skip_flag_bit2", 0x4BDFA6, b"\x80\x4d\xfc\x02", b"\x90" * 4),
    ("skip_flag_bit1", 0x4BDFAE, b"\x80\x4d\xfc\x01", b"\x90" * 4),
    ("wrong_bit2_mask", 0x4BDFA2, b"\xa8\x02", b"\xa8\x04"),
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

    pkt = engine.alloc(16)
    unit = engine.alloc(0x40)
    obj_data = engine.alloc(0x20)
    engine.w32(unit + 0x00, 2)  # type = object
    engine.w32(unit + 0x14, obj_data)

    state = {"ret_unit": unit}
    log = []

    engine.hook(
        FN_FIND_UNIT,
        lambda cur: log.append((
            "find_unit",
            cur.mu.reg_read(uc.UC_X86_REG_ECX),
            cur.mu.reg_read(uc.UC_X86_REG_EDX),
        )) or state["ret_unit"],
        0,
    )

    cases = 0

    # 1. Unit not found (null) -> returns cleanly, obj_data untouched.
    log.clear()
    state["ret_unit"] = 0
    engine.mu.mem_write(pkt, struct.pack("<BBBI", 0x60, 0x03, 0x28, 0x11223344))
    engine.mu.mem_write(obj_data + 4, bytes((0xAA, 0x55)))
    call_checked(engine, FN_PKT60_PORTAL, ecx=pkt)
    assert log == [("find_unit", 0x11223344, 2)]
    assert engine.read(obj_data + 4, 2) == bytes((0xAA, 0x55))
    cases += 1

    # 2..8. Both portal classes (0x3b, 0x3c), all flag bits (0, 1, 2, 3, high-only 0xfc),
    # and preservation of existing obj_data[+5] bits.
    specs = (
        (0x3B, 0x01, 0x00, 0x01, 0x00, 0x00000010),
        (0x3B, 0x04, 0x01, 0x28, 0x80, 0x00000020),
        (0x3B, 0x07, 0x02, 0x4B, 0x40, 0x00000030),
        (0x3C, 0x09, 0x03, 0x67, 0x20, 0x00000040),
        (0x3C, 0x11, 0xFC, 0x6D, 0x10, 0xAABBCCDD),
        (0x3B, 0x22, 0x02, 0xFF, 0x01, 0x55667788),
    )
    for cls_id, init_lvl, pkt_flags, new_lvl, init_flags, unit_id in specs:
        log.clear()
        state["ret_unit"] = unit
        engine.w32(unit + 0x04, cls_id)
        engine.mu.mem_write(obj_data + 4, bytes((init_lvl, init_flags)))
        engine.mu.mem_write(pkt, struct.pack("<BBBI", 0x60, pkt_flags, new_lvl, unit_id))

        call_checked(engine, FN_PKT60_PORTAL, ecx=pkt)
        want_flags = init_flags | (pkt_flags & 3)
        assert log == [("find_unit", unit_id, 2)]
        assert engine.read(obj_data + 4, 2) == bytes((new_lvl, want_flags))
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases for FUN_004bdf30")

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
