# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00411b90 (record_extents) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_extents.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00411b90

FUN_00411b90 is a fastcall helper (no stack cleanup, plain RET) over a small
record at EAX whose +3 byte carries two flag bits. When bit 2 (value 4) is
set it copies the dword at [EDX-0x10] through the pointer in ESI and writes
[R+2] + 0x1c to ECX. Otherwise the base is [R+2] + 8, plus 2 more when bit 0
(value 1) of [R+3] is set: that base goes to ECX and (u16)[R] - base, computed
with wrapping dwords, goes through ESI. Callers: FUN_004122f0, FUN_004127e0,
FUN_00412b10 and FUN_00412f30.

The draws cover all four flag-bit combinations plus bit patterns that would
distinguish the gates (a case with only bit 4 set or only bit 0 set), type
bytes chosen so the +0x1c arm stays distinct from +8/+10, and word counts both
small and near 65535 so the subtraction can wrap as well as stay small.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x411B90

GUARD = 8                              # pads around every slot below
OFF_R = GUARD                          # 8-byte record at [EAX]
OFF_SI = OFF_R + 16                    # dword written through ESI lives here
OFF_BE = OFF_SI + 16                   # base written through ECX (a pointer param) lives here
OFF_SRC = OFF_BE + 16                  # the dword branch A reads is placed here
EDX_PTS_OFF = OFF_SRC + 16             # EDX points 0x10 past the source dword
SIZE = OFF_SRC + 4 + GUARD

PAD = b"\xa7"


def model(rec, src_dword, flag_bits, mutation, eax_in):
    """The expected (out_si, out_be, return EAX) for FUN_00411b90; rec is the record.
    Branch B never touches EAX, so the return stays at whatever it came in with."""
    word = struct.unpack("<H", rec[:2])[0]
    ty = rec[2] & 0xFF
    if flag_bits & 4:                                          # TEST byte [EAX+3],0x4
        arm_a = True
        if mutation == "gate_uses_bit0":                       # bug: tests bit 0 instead of bit 4
            arm_a = (flag_bits & 1) != 0
        if arm_a:
            out_be = (ty + (0x8 if mutation == "arm_uses_eight" else 0x1c)) & 0xFFFFFFFF
            return src_dword, out_be, out_be                   # EAX holds the base on this path
    base = ty + (2 if (flag_bits & 1 and mutation != "bit0_never_adds") else 0) + 8
    out_be = base & 0xFFFFFFFF
    if mutation == "word_sign_extended":                       # bug: MOVSX instead of MOVZX
        signed = word - 0x10000 if word >= 0x8000 else word
        out_si = (signed - out_be) & 0xFFFFFFFF
    elif mutation == "sub_operands_swapped":                   # bug: base - word
        out_si = (out_be - word) & 0xFFFFFFFF
    else:
        out_si = (word - out_be) & 0xFFFFFFFF                  # MOVZX word; SUB through ECX
    return out_si, out_be, eax_in                              # arm B leaves EAX alone


def draw(rng):
    """One case; every flag-bit combination and both narrow/wide counts appear."""
    word = rng.choice((rng.randrange(0, 64), rng.randrange(0xFFFE, 0x10000)))
    ty = rng.choice((0, 1, 28, 30, rng.randrange(0, 256)))     # distinguishes +0x1c from +8/+10
    flag_bits = rng.choice((0, 1, 4, 5, rng.randrange(0, 8)))
    src_dword = rng.randrange(0, 0x100000000)
    return word, ty, flag_bits, src_dword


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

    def check_one(word, ty, flag_bits, src_dword, mutation):
        buf = machine.alloc(SIZE)
        rec = bytearray(8)                                     # the record itself: exactly 8 bytes
        struct.pack_into("<H", rec, 0, word & 0xFFFF)          # count at +0..+1
        rec[2] = ty & 0xFF                                     # type byte
        rec[3] = flag_bits & 0xFF                              # both flag bits live here
        r_ptr, si_p, be_p = buf + OFF_R, buf + OFF_SI, buf + OFF_BE
        world = bytearray(PAD * SIZE)
        world[OFF_R:OFF_R + 8] = rec
        struct.pack_into("<I", world, OFF_SRC, src_dword)      # [EDX-0x10] when EDX points at +0x10 past it
        machine.mu.mem_write(buf, bytes(world))
        edx_ptr = buf + EDX_PTS_OFF
        got = machine.call(ADDR, ecx=be_p, edx=edx_ptr,
                           regs={"EAX": r_ptr, "ESI": si_p}, limit=10_000)
        want_si, want_be, want_ret = model(rec, src_dword, flag_bits, mutation, r_ptr & 0xFFFFFFFF)
        problems = []
        after_si = bytes(machine.read(si_p, 4))
        if after_si != struct.pack("<I", want_si & 0xFFFFFFFF):
            problems.append(f"[ESI target]={after_si.hex()} want={struct.pack('<I', want_si & 0xFFFFFFFF).hex()}")
        after_be = bytes(machine.read(be_p, 4))
        if after_be != struct.pack("<I", want_be & 0xFFFFFFFF):
            problems.append(f"[ECX target]={after_be.hex()} want={struct.pack('<I', want_be & 0xFFFFFFFF).hex()}")
        if got & 0xFFFFFFFF != want_ret:
            problems.append(f"return EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(*case, None)
        if problems:
            raise SystemExit(f"case {number}: {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_00411b90 (record_extents)")

    if args.mutation_check:
        for mutation in ("arm_uses_eight", "gate_uses_bit0", "bit0_never_adds",
                         "word_sign_extended", "sub_operands_swapped"):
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