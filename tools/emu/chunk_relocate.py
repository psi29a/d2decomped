# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00411c70 (chunk_relocate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chunk_relocate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411c70

FUN_00411c70 is a `ret 0x4` helper (one stack pointer) over a block at ECX
whose first word is n, an offset dword read through EDI and a manager in EBX
with fields +0x20 (cached end) and +0x38 (nine u32 slots). Let off = [[EDI]]
and diff = n - off (wrapping u32): when ECX + n equals the cached end it
stores off + ECX over the cache; otherwise with diff below 0x10 unsigned it
clears bit 4 of the byte at ECX + n + 3 and adds diff to both [[EDI]] and the
stack parameter; with diff >= 0x10 it writes the low word of diff, a zero byte
at +2 and 2 at +3 onto ECX + off, clamps (diff & 0xFFFF) >> 5 to 8, then pushes
that block through manager slot min(...): the old head lands at +4 of the new
block and the table entry is replaced. Callers: FUN_00412080, FUN_004121d0
and FUN_00412ba0.

The harness compares both full images (manager and block region) plus the two
u32 outputs, so any table write or flag byte that drifts shows up without a
hand-written list of effects. Draws straddle the 0x10 edge with exactly 15 and
16, run off beyond n so diff wraps into the clamp arm, and set the cached end
exactly (arm one) or deliberately off it for the other two arms.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x411C70

PAD = b"\xa7"
H_GUARD = 8
BLOCK_AREA = 640                    # n and off both stay below this
M_SIZE = 0x38 + 9 * 4               # cache field plus nine table slots


def expected(mgr_img, blk_src, h, blk_base, n, off, mutation):
    """Apply the callee's effect to copies of both images; returns (mgr, blk).
    The arm is decided from the inputs exactly as CMP/JNZ and JC decide on x86."""
    mgr = bytearray(mgr_img)
    blk = bytearray(blk_src)
    end = (h + n) & 0xFFFFFFFF                   # LEA ESI,[EAX + ECX*0x1]
    diff = (n - off) & 0xFFFFFFFF                # SUB EAX,EDX
    cached = struct.unpack("<I", mgr[0x20:0x24])[0]
    if end == cached:                            # boundary match arm
        new_cache = (off + h) & 0xFFFFFFFF       # ADD EDX,ECX; MOV [EBX+0x20],EDX
        if mutation == "cache_adds_n":           # bug: the size word instead of the block pointer
            new_cache = (off + n) & 0xFFFFFFFF
        struct.pack_into("<I", mgr, 0x20, new_cache)
        return mgr, blk, False                   # no output accumulator is touched

    small = diff <= 0x10 if mutation == "small_threshold_off_by_one" else diff < 0x10
    if small:                                    # trim arm (CMP EAX,0x10; JC taken when below)
        mask = 0xBF if mutation == "bit3_cleared_instead" else 0xEF   # AND byte [ESI+0x3],mask
        idx = end + 3 - blk_base                 # the byte lives in the block region
        if 0 <= idx < len(blk):
            blk[idx] &= mask
        return mgr, blk, True                    # [[EDI]] and the param both gain diff

    p = (h - blk_base) + off                     # relocate arm (diff >= 0x10): ECX + off
    stored = n & 0xFFFF if mutation == "relocate_word_keeps_n" else diff & 0xFFFF
    struct.pack_into("<H", blk, p, stored)       # MOV word ptr [ECX],AX
    blk[p + 2] = 0                               # MOV byte ptr [ECX+2],0x0
    blk[p + 3] = 1 if mutation == "flag_two_is_one" else 2   # MOV byte ptr [ECX+3],0x2
    slot = (diff & 0xFFFF) >> 5
    if mutation == "slot_off_by_one":            # bug: clamped one slot too low
        slot = max(min(slot, 8) - 1, 0)
    else:
        slot = min(slot, 8)                      # the clamp MOV EAX,0x8 past 7
    slot_idx = 0x38 + slot * 4                   # MOV EDX,[EBX+EAX*4+0x38]
    if mutation != "old_head_not_stored":        # MOV dword ptr [ECX+4],EDX reads the old head
        old_head = struct.unpack("<I", mgr_img[slot_idx:slot_idx + 4])[0]
        struct.pack_into("<I", blk, p + 4, old_head)
    struct.pack_into("<I", mgr, slot_idx, h + off)          # and replaces the entry
    return mgr, blk, False


def draw(rng):
    """One case; n/off decide the arm and whether diff wraps or hits the clamp."""
    shape = rng.choice(("cache", "trim_edge", "trim", "relocate", "wrap"))
    if shape == "cache":                         # end == cached: cache update only
        n = rng.randrange(1, 64)
        off = rng.randrange(0, n + 1)
        return n, off, True
    if shape == "trim_edge":                     # diff exactly 0x10 / 0xF against the threshold
        diff = rng.choice((0xF, 0x10))
        n = rng.randrange(max(diff, 1), 64)
        return n, (n - diff) & 0xFFFFFFFF, False
    if shape == "trim":                          # a small unsigned diff
        n = rng.randrange(1, 32)
        off = rng.randrange(0, min(n, 0x10) + 1)
        return n, off, False
    if shape == "relocate":                      # diff >= 0x10 up to the clamp boundary
        n = rng.randrange(0x10, 64)
        off = rng.randrange(0, max(n - 0xF, 1))
        return n, off, False
    n = rng.randrange(1, 32)                     # wrap: off beyond n; slot clamps to 8
    off = n + rng.randrange(1, 64)
    return n, off, rng.random() < 0.2            # a few wraps still hit the cache arm


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rng = random.Random(args.seed)
    machine = emu.Emu(str(exe))
    cases = [draw(rng) for _ in range(args.count)]

    def check_one(n, off, cached_exact, mutation):
        m_buf = machine.alloc(M_SIZE)                       # manager: +0x20 cache, +0x38 table
        h_area = BLOCK_AREA + 2 * H_GUARD
        h_buf = machine.alloc(h_area)
        o_buf = machine.alloc(16)                           # [0] = off value ([EDI]), [4] = param target
        h = h_buf + H_GUARD
        end = (h + n) & 0xFFFFFFFF

        mgr_world = bytearray(PAD * M_SIZE)
        struct.pack_into("<I", mgr_world, 0x20, end if cached_exact else (end ^ 0x1 | 0x2))
        for slot in range(9):                               # recognizable heads so moves are visible
            struct.pack_into("<I", mgr_world, 0x38 + slot * 4, 0xDEA10000 + slot)
        blk_world = bytearray(PAD * h_area)
        struct.pack_into("<H", blk_world, H_GUARD, n & 0xFFFF)     # [ECX] word read as n
        idx = end + 3 - h_buf                               # the byte arm C masks lives here
        if 0 <= idx < len(blk_world):
            blk_world[idx] |= 0x10                          # start with bit 4 set so the AND shows

        machine.mu.mem_write(m_buf, bytes(mgr_world))
        machine.mu.mem_write(h_buf, bytes(blk_world))
        o_world = bytearray(PAD * 16)                       # [0] = off value ([EDI]), [4] = param target
        struct.pack_into("<I", o_world, 0, off & 0xFFFFFFFF)
        param_init = 0xFACEF00D                             # stack parameter starts recognisable
        struct.pack_into("<I", o_world, 4, param_init)
        machine.mu.mem_write(o_buf, bytes(o_world))

        machine.call(ADDR, o_buf + 4, ecx=h, regs={"EBX": m_buf, "EDI": o_buf}, limit=10_000)

        want_mgr, want_blk, small_arm = expected(mgr_world, blk_world, h, h_buf, n, off, mutation)
        diff = (n - off) & 0xFFFFFFFF
        if small_arm and mutation != "edi_add_skipped":     # ADD [EDI],EAX; ADD [param],EAX
            want_edi = (off + diff) & 0xFFFFFFFF
            want_param = (param_init + diff) & 0xFFFFFFFF
        else:
            want_edi, want_param = off, param_init

        problems = []
        after_m = bytes(machine.read(m_buf, M_SIZE))
        after_b = bytes(machine.read(h_buf, h_area))
        if after_m != want_mgr:
            index = next(i for i, (g, w) in enumerate(zip(after_m, want_mgr)) if g != w)
            problems.append(f"manager differs at +{index:#x} (want={want_mgr[index]:#x}, got={after_m[index]:#x})")
        if after_b != want_blk:
            index = next(i for i, (g, w) in enumerate(zip(after_b, want_blk)) if g != w)
            problems.append(f"block differs at +{index:#x} (want={want_blk[index]:#x}, got={after_b[index]:#x})")
        got_edi = struct.unpack("<I", machine.read(o_buf, 4))[0]
        got_param = struct.unpack("<I", machine.read(o_buf + 4, 4))[0]
        if got_edi != want_edi:
            problems.append(f"[EDI]={got_edi:#x} want={want_edi:#x}")
        if got_param != want_param:
            problems.append(f"[param]={got_param:#x} want={want_param:#x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00411c70 (chunk_relocate)")

    if args.mutation_check:
        for mutation in ("cache_adds_n", "bit3_cleared_instead", "edi_add_skipped",
                         "small_threshold_off_by_one", "relocate_word_keeps_n",
                         "slot_off_by_one", "old_head_not_stored", "flag_two_is_one"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(*case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} {case} {problem}")


if __name__ == "__main__":
    main()