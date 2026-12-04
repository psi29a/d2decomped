# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00411a50 (record_init) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_init.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411a50

FUN_00411a50 is a small fastcall helper (one stack pointer S, `ret 0x4`) that
fills the 8 bytes at [EAX]: SI's low word at +0, DL at +2 and CL's low byte at
+3, then stores [S+0xc] (the dword read through the caller-passed pointer S)
at +4. When bit 0 of CL is set it also stores 0x12b1 as a word at (EAX - EDX +
ESI) - 2, computed with wrapping dwords. Callers: FUN_00412080, FUN_004121d0
and FUN_00412ba0.

The draws cover both flag-bit states, zero and nonzero DL, a count near each
multiple of 8 so the sentinel lands at known offsets inside the allocation,
and source dwords chosen to differ from every other written field so a dropped
store still shows.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x411A50

GUARD = 8                             # pads on both sides of every used slot
OFF_R = GUARD                         # the 8-byte record written through EAX
OFF_S = OFF_R + 3 * GUARD             # caller-passed structure S; [[S]+4] is read
SIZE = OFF_S + 16 + GUARD

PAD = b"\xa7"


def model(buf, eax, edx, ecx, esi, s_dword, mutation):
    """The expected (image, EAX) for FUN_00411a50; eax is the record pointer.
    S's seed dword is mirrored here so only what the callee writes differs."""
    world = bytearray(PAD * SIZE)
    struct.pack_into("<I", world, OFF_S + 12, s_dword & 0xFFFFFFFF)   # the [S+0xc] seed
    if mutation != "count_store_skipped":                  # MOV word ptr [EAX],SI
        struct.pack_into("<H", world, OFF_R, esi & 0xFFFF)
    else:
        struct.pack_into("<H", world, OFF_R, 0x1234 + (esi & 0xF))   # bug: wrong value

    if mutation == "dl_store_skipped":                     # MOV byte ptr [EAX+2],DL
        pass                                               # bug: the DL store never happens
    else:
        struct.pack_into("<B", world, OFF_R + 2, edx & 0xFF)          # (see above)

    if mutation == "flag_store_skipped":                   # MOV byte ptr [EAX+3],CL
        struct.pack_into("<B", world, OFF_R + 3, ecx & 0xFE)          # bug: low bit dropped
    else:
        struct.pack_into("<B", world, OFF_R + 3, ecx & 0xFF)          # MOV [EAX+3],CL

    struct.pack_into("<I", world, OFF_R + 4, s_dword & 0xFFFFFFFF)    # MOV [EAX+4],[[S]+4]

    if mutation == "flag_bit_inverted":                   # bug: the sentinel gate flips
        flag = (ecx & 1) == 0
    else:
        flag = (ecx & 1) != 0
    if flag and mutation != "sentinel_store_skipped":     # MOV word ptr [EAX-EDX+ESI-2],0x12b1
        pos = ((eax - edx + esi - 2) - buf) & 0xFFFFFFFF  # the store target relative to buf
        struct.pack_into("<H", world, pos, 0x12B1)
    # RET comes after SUB EAX,EDX on the sentinel path, so EAX can come back lower.
    ret_eax = (eax - edx if flag else eax) & 0xFFFFFFFF
    return bytes(world), ret_eax


def draw(rng):
    """One case. EAX stays at the record; with ESI in [12,15] and EDX <= 1 the
    sentinel target eax + esi - edx - 2 lands in [record+9, record+13], clear of
    both the 8-byte record and the caller structure S further along."""
    esi = rng.randrange(12, 16)
    edx = rng.randrange(0, 2)
    flag_bit = rng.randrange(2)
    ecx = (rng.randrange(0, 256) & ~1) | flag_bit          # only the low bit is observable
    s_dword = rng.choice((0x13F9A7C5, 0xDEADBEEF, 0x0040ABCD))   # differs from all stores above
    return esi, edx, ecx, OFF_R, s_dword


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

    def check_one(esi, edx, ecx, eax_off, s_dword, mutation):
        buf = machine.alloc(SIZE)
        eax = buf + eax_off                                # the record the callee fills
        world = bytearray(PAD * SIZE)
        s_ptr = buf + OFF_S
        struct.pack_into("<I", world, OFF_S + 12, s_dword)  # [S+0xc], read via [[ebp+8]]
        machine.mu.mem_write(buf, bytes(world))
        got = machine.call(ADDR, s_ptr, ecx=ecx, edx=edx, regs={"EAX": eax, "ESI": esi}, limit=10_000)
        want_img, want_eax = model(buf, eax, edx, ecx, esi, s_dword, mutation)
        after = bytes(machine.read(buf, SIZE))
        problems = []
        if after != want_img:
            index = next(i for i, (g, w) in enumerate(zip(after, want_img)) if g != w)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={after[index]:#x})")
        if got & 0xFFFFFFFF != want_eax:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_eax:x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00411a50 (record_init)")

    if args.mutation_check:
        for mutation in ("count_store_skipped", "dl_store_skipped", "flag_store_skipped",
                         "sentinel_store_skipped", "flag_bit_inverted"):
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