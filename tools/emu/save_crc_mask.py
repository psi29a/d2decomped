#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00531e30 (save CRC-32 with header masking) and FUN_006c99f6 in game.exe 1.14d.

# gaps-runs: 00531e30 006c99f6

FUN_00531e30 (fastcall: ECX = save buffer, EDX = length, RET 0) hashes a
save buffer through FUN_006c99f6 (IEEE CRC-32 via table 0x6fd3e8, start and
end inverted).  When the u32 version word at buffer +0x04 is strictly above
0x5b (unsigned), FUN_00531e30 saves and zeroes four volatile dwords at
offsets +0x0c, +0x30, +0x34 and +0xab before calling FUN_006c99f6, then
restores all four dwords in place before returning the CRC-32 in EAX.
Versions <= 0x5b are hashed verbatim without masking.

--mutation-check injects nine bytecode defects into stock game.exe memory
and confirms the oracle catches each one.
"""
import argparse
import hashlib
import random
import struct
import sys
import zlib
from pathlib import Path

import unicorn.x86_const as uc

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

FN_SAVE_CRC = 0x531E30
FN_CRC32 = 0x6C99F6

MASK_OFFSETS = (0x0C, 0x30, 0x34, 0xAB)

# (name, address, original_bytes, mutated_bytes)
MUTATIONS = (
    ("signed_version_cmp", 0x531E4E, b"\x76\x27", b"\x7e\x27"),
    ("version_thresh_5c", 0x531E42, b"\x83\xff\x5b", b"\x83\xff\x5c"),
    ("skip_zero_0c", 0x531E68, b"\x89\x46\x0c", b"\x90\x90\x90"),
    ("skip_zero_30", 0x531E6B, b"\x89\x46\x30", b"\x90\x90\x90"),
    ("skip_zero_34", 0x531E6E, b"\x89\x46\x34", b"\x90\x90\x90"),
    ("skip_zero_ab", 0x531E71, b"\x89\x86\xab\x00\x00\x00", b"\x90" * 6),
    ("skip_restore_0c", 0x531E8F, b"\x89\x5e\x0c", b"\x90\x90\x90"),
    ("skip_restore_ab", 0x531E95, b"\x89\x96\xab\x00\x00\x00", b"\x90" * 6),
    ("crc_no_final_not", 0x6C9A34, b"\xf7\xd0", b"\x90\x90"),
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


def model_save_crc(buf):
    work = bytearray(buf)
    version = struct.unpack_from("<I", work, 4)[0]
    if version > 0x5B:
        for off in MASK_OFFSETS:
            work[off : off + 4] = b"\x00\x00\x00\x00"
    return zlib.crc32(work) & 0xFFFFFFFF


def run_cases(path, patch=None):
    engine = emu.Emu(str(path))
    apply_patch(engine, patch)
    buf_addr = engine.alloc(0x400)
    rng = random.Random(0x531E30)
    cases = 0

    # Test key version boundary values (including unsigned high-bit versions)
    # and distinct non-zero patterns in all four masked dwords.
    test_specs = [
        (0x00000000, 0xC0),
        (0x0000005B, 0xC0),
        (0x0000005C, 0xC0),
        (0x00000060, 0x100),
        (0x80000000, 0xC0),
        (0xFFFFFFFF, 0xC0),
    ]
    for version, length in test_specs:
        raw = bytearray(rng.getrandbits(8) for _ in range(length))
        struct.pack_into("<I", raw, 4, version)
        # Ensure each masked dword is guaranteed non-zero.
        for idx, off in enumerate(MASK_OFFSETS, start=1):
            struct.pack_into("<I", raw, off, 0x11223300 + idx)
        expected = model_save_crc(raw)

        engine.mu.mem_write(buf_addr, bytes(raw))
        got = call_checked(engine, FN_SAVE_CRC, ecx=buf_addr, edx=length)
        after = bytes(engine.mu.mem_read(buf_addr, length))
        assert got == expected, f"version={version:#x}: {got:#x} != {expected:#x}"
        assert after == bytes(raw), f"buffer not restored for version={version:#x}"
        cases += 1

    # Also test direct FUN_006c99f6 on small and larger buffers.
    for length in (1, 7, 64, 255):
        raw = bytes(rng.getrandbits(8) for _ in range(length))
        expected = zlib.crc32(raw) & 0xFFFFFFFF
        engine.mu.mem_write(buf_addr, raw)
        got = call_checked(engine, FN_CRC32, ecx=buf_addr, edx=length)
        assert got == expected, f"crc32 len={length}: {got:#x} != {expected:#x}"
        cases += 1

    return cases


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    path = executable(args)

    total = run_cases(path)
    print(f"ok: {total} cases across FUN_00531e30 and FUN_006c99f6")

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
