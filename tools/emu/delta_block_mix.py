# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00413f30 (a 12-byte-block byte-string mixer keyed by a golden-ratio delta) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python delta_block_mix.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00413f30

`FUN_00413f30` (0x413f30..0x414114, RET 4) makes no calls of its own. Params: ECX = a byte buffer,
EDX = the byte count, and one stack dword (an accumulator seed). The function walks the buffer in
12-byte groups while a counter derived from count*0xaaaaaaab says there are enough bytes, mixing
three words through an XOR/shift lattice seeded by 0x9e3779b9; the EAX result is fed back mid-round
(`MOV EBX,EAX`), so each group chains onto the previous one's state. Bytes left over (count mod 12)
are folded in after `s += count` through an 11-entry jump table at 0x414118 whose entries point into
one linear fall-through ladder: entry r adds buffer byte r and the statements below it, so the
statements run exactly when the remainder has a byte at that offset (byte j runs for idx >= j). A
final mix round runs from either path — with the ladder or skipped — and EAX is the return value.
Counts below 12 skip the group loop; a zero remainder skips the ladder bytes but still runs the
final round over whatever state the prologue left (seed in ESI, delta in both EDI and EBX).

Its one caller chain: FUN_00414150 lowercases a..z, maps '/' to '\\', copies at most 0x3ff bytes
into a frame buffer and hashes it through this function; that normalizer has two callers (edit-box
text handlers FUN_00432080/FUN_0043e860). What the digest feeds is not recorded anywhere, so the
doc names the mechanics rather than a purpose.

The oracle runs the real function on synthetic buffers and compares its EAX against a Python model
transcribed instruction by instruction (each write masked to 32 bits). Five mutants are claimed:
a swapped shift pair in the top ladder group, the X state not fed back between groups, one extra
group when bytes remain, the tail adding the group count instead of the byte count, and a block-round
shift taken as 13 where the disasm shows 12 — each must be caught on the default sweep.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x413F30

M = 0xFFFFFFFF
DELTA = 0x9E3779B9
MAGIC = 0xAAAAAAAB


def u(v):
    return v & M


class CaseFailure(Exception):
    pass


def simulate(buf, count, seed, mutation=None):
    """Expected EAX. buf is a padded byte list; only the first `count` bytes exist in reality."""
    s = u(seed)                 # ESI word
    d = u(DELTA)                # EDI word (delta at entry)
    x = u(DELTA)                # EBX: delta at entry, fed back mid-round later on

    consumed = u(count)         # [EBP-4]: bytes not yet grouped
    cur = 0                     # byte cursor into buf
    blocks = 0                  # group count; only computed when the loop runs

    if count >= 12:             # CMP EDX,0xc / JC past the loop when below
        blocks = ((count * MAGIC) >> 32) >> 3     # MUL high word, SHR 3
        if mutation == "blocks_plus_one" and count % 12 != 0:
            blocks += 1         # planted: one group past the floor

        def b(k):
            return buf[cur + k]

        for _ in range(blocks):
            # builder 1 -> EDI (0x413f60..0x413f7f): bytes 4..7, delta feeds in before the shl
            a = u((b(7) << 8) | b(6))
            a = u((a << 8) | b(5))
            d = u(u(b(4) + d) + ((a << 8) & M))       # LEA EDI,[EDX+EAX] after SHL EAX,8

            # builder 2 -> ESI (0x413f82..0x413fa1): bytes 8..0xb, seed feeds in
            a = u((b(0xB) << 8) | b(0xA))
            a = u((a << 8) | b(9))
            s = u(u(b(8) + s) + ((a << 8) & M))

            # builder 3 -> EAX (0x413fa4..0x413fc0): bytes 0..3, big-endian
            a = u((b(3) << 8) | b(2))
            a = u((a << 8) | b(1))
            a = u(((a << 8) & M) + b(0))

            # mixing chain (0x413fc2..0x414029); s and d above are the new words
            a = u(a - s)                        # SUB EAX,ESI
            a = u(a - d)                        # SUB EAX,EDI
            d1 = u(d - s)                       # SUB EDI,ESI
            a = u(a + x)                        # ADD EAX,EBX (x: delta or the last feedback)
            a ^= s >> 13                        # MOV EDX,ESI; SHR 0xd; XOR

            d2 = u(d1 - a)                      # SUB EDI,EAX
            d2 ^= (a << 8) & M                  # SHL EDX,8; XOR EDI,EDX

            s1 = u(s - d2)                      # SUB ESI,EDI
            s2 = u(s1 - a)                      # SUB ESI,EAX
            s2 ^= d2 >> 13                      # MOV EDX,EDI; SHR 0xd; XOR ESI

            a = u(a - s2)                       # SUB EAX,ESI
            a = u(a - d2)                       # SUB EAX,EDI
            sh = 0xC if mutation != "block_shift_13_for_12" else 0xD   # planted shift swap
            a ^= s2 >> sh                       # MOV EDX,ESI; SHR; XOR

            dB = u(d2 - s2)                     # SUB EDI,ESI (edi held d2 here)
            dB = u(dB - a)                      # SUB EDI,EAX
            dB ^= (a << 16) & M                 # SHL EDX,0x10; XOR

            consumed = u(consumed - 12)         # bookkeeping at 0x413ffb

            s3 = u(s2 - dB)                     # SUB ESI,EDI
            s4 = u(s3 - a)                      # SUB ESI,EAX
            s4 ^= dB >> 5                       # MOV EDX,EDI; SHR 5; XOR

            a = u(a - s4)                       # SUB EAX,ESI
            a = u(a - dB)                       # SUB EAX,EDI (edi still holds dB here)
            a ^= s4 >> 3                        # MOV EDX,ESI; SHR 3; XOR

            dC = u(dB - s4)                     # SUB EDI,ESI @00414015
            if mutation != "x_state_not_fed_back":
                x = a                            # MOV EBX,EAX @00414017 — the feedback step
            D = u(dC - x)                       # SUB EDI,EBX
            D ^= (a << 10) & M                  # SHL EAX,0xa; XOR EDI

            s5 = u(s4 - D)                      # SUB ESI,EDI @00414020
            s6 = u(s5 - x)                      # SUB ESI,EBX @00414024
            s6 ^= D >> 15                       # MOV EDX,EDI; SHR 0xf; XOR

            s, d = s6, D                        # new state for the next group
            cur += 12                           # ADD ECX,0xc; counter-- / JNZ

    # tail head (0x414038..0x414048): ESI += byte count runs on either path, then the ladder index
    s = u(s + count if mutation != "tail_add_groups" else s + blocks)
    idx = u(consumed - 1)
    if idx <= 10:                               # CMP EAX,0xa; JA past the ladder when 0xff..
        def o(k):
            return buf[cur + k]
        # One fall-through ladder (0x41404f..0x4140a9); entry at index r runs each statement from
        # byte r down. Byte j's statement therefore runs exactly when idx >= j, and the top group
        # only runs when the remainder reaches 11 bytes. Shifts: high offset first within each group.
        if mutation == "ladder_shift_swap" and idx >= 10:
            s = u(s + (o(0xA) << 8))            # planted: the two top shifts swapped in that group
            s = u(s + (o(9) << 16))
            s = u(s + (o(8) << 24))
        elif idx >= 10:                         # 0x41404f..0x414056: byte 10 into ESI
            s = u(s + (o(0xA) << 24))
        if idx >= 9:                            # 0x414058..0x41405f: byte 9 into ESI
            s = u(s + (o(9) << 16))
        if idx >= 8:                            # 0x414061..0x414068: byte 8 into ESI
            s = u(s + (o(8) << 8))
        if idx >= 7:                            # 0x41406a..0x414071: byte 7 into EDI
            d = u(d + (o(7) << 24))
        if idx >= 6:                            # 0x414073..0x41407a: byte 6 into EDI
            d = u(d + (o(6) << 16))
        if idx >= 5:                            # 0x41407c..0x414083: byte 5 into EDI
            d = u(d + (o(5) << 8))
        if idx >= 4:                            # 0x414085..0x414089: bare byte 4 into EDI
            d = u(d + o(4))
        if idx >= 3:                            # 0x41408b..0x414092: byte 3 into EBX
            x = u(x + (o(3) << 24))
        if idx >= 2:                            # 0x414094..0x41409b: byte 2 into EBX
            x = u(x + (o(2) << 16))
        if idx >= 1:                            # 0x41409d..0x4140a4: byte 1 into EBX
            x = u(x + (o(1) << 8))
        x = u(x + o(0))                         # 0x4140a6..0x4140a9: bare byte 0, on each ladder arm

    # final mix round (0x4140ab..0x41410c); EAX at the end is the return value
    ebx, d_, s_ = x, d, s
    ebx = u(ebx - s_)                       # SUB EBX,ESI
    ebx = u(ebx - d_)                       # SUB EBX,EDI
    d_ = u(d_ - s_)                         # SUB EDI,ESI
    ebx ^= s_ >> 13                         # MOV ECX,ESI; SHR 0xd; XOR EBX
    d_ = u(d_ - ebx)                        # SUB EDI,EBX
    d_ ^= (ebx << 8) & M                    # SHL EDX,8; XOR EDI
    s_ = u(s_ - d_)                         # SUB ESI,EDI
    s_ = u(s_ - ebx)                        # SUB ESI,EBX
    s_ ^= d_ >> 13                          # MOV EAX,EDI; SHR 0xd; XOR ESI

    ebx = u(ebx - s_)                       # round 2
    ebx = u(ebx - d_)
    d_ = u(d_ - s_)                         # SUB EDI,ESI @004140d0
    ebx ^= s_ >> 12                         # MOV ECX,ESI; SHR 0xc; XOR EBX
    d_ = u(d_ - ebx)                        # SUB EDI,EBX (edi still holds the old d_)
    d_ ^= (ebx << 16) & M                   # SHL EDX,0x10; XOR
    s_ = u(s_ - d_)                         # SUB ESI,EDI
    s_ = u(s_ - ebx)                        # SUB ESI,EBX @004140e6 (after MOV EAX,EDI)
    s_ ^= d_ >> 5                           # MOV EAX,EDI; SHR 5; XOR

    eax = s_                                # MOV EAX,ESI @004140ed — round-3 accumulator
    ebx = u(ebx - eax)                      # SUB EBX,EAX
    ebx = u(ebx - d_)                       # SUB EBX,EDI (edi still the old value)
    d_ = u(d_ - eax)                        # SUB EDI,EAX @004140f5 — after the two EBX subs
    ebx ^= eax >> 3                         # MOV ECX,EAX; SHR 3; XOR EBX
    d_ = u(d_ - ebx)                        # SUB EDI,EBX
    d_ ^= (ebx << 10) & M                   # SHL EDX,0xa; XOR EDI
    eax = u(eax - d_)                       # SUB EAX,EDI
    eax = u(eax - ebx)                      # SUB EAX,EBX
    return eax ^ (d_ >> 15)                 # SHR EDI,0xf; XOR EAX,EDI


def make_cases(count):
    """Hand cases across both remainders of interest plus random filler; each buffer is padded
    with zeros so mutant reads past the logical count stay in mapped memory."""
    rng = random.Random(0xD12D)
    out = []

    def add(c, seed):
        raw = [rng.randrange(256) for _ in range(c)]
        out.append((raw + [0] * (96 - c), c, seed))

    for i, c in enumerate((0, 1, 2, 5, 8, 11, 12, 13, 14, 23, 24, 25, 36, 37, 48)):
        add(c, (0x12345678 + i * 0x9E3779B1) & M)
    fixed = len(out)                            # the hand cases always run, even at --count 1
    while len(out) < max(count, fixed):
        c = rng.randrange(0, 64)
        add(c, (len(out) * 0x9E3779B1) & M)
    return out[:max(count, fixed)]


class Rig:
    def __init__(self, exe):
        self.m = emu.Emu(exe)

    def run(self, buf, count, seed):
        m = self.m
        base = m.alloc(0x80)                    # zero-filled scratch for the input bytes
        data = bytes(bytearray(buf[:count]))
        m.mu.mem_write(base, data)
        m.call(FUNC, seed, ecx=base, edx=count)
        return u(m.mu.reg_read(UC_X86_REG_EAX))


def check(rig, case, mutation=None):
    buf, count, seed = case
    want = simulate(buf, count, seed, mutation=mutation)
    got = rig.run(buf, count, seed)
    if got != want:
        raise CaseFailure(f"count={count} seed={seed:#x}: real {got:#x} != model {want:#x}"
                          + (f" [mutant {mutation}]" if mutation else ""))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        import os
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    cases = make_cases(args.count)
    for case in cases:
        check(rig, case)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} delta_block_mix")

    if args.mutation_check:
        mutants = [
            ("swapped shifts in the top ladder group", "ladder_shift_swap"),
            ("X state not fed back between groups", "x_state_not_fed_back"),
            ("one extra group when bytes remain", "blocks_plus_one"),
            ("tail adds the group count", "tail_add_groups"),
            ("block-round shift 13 where the code shows 12", "block_shift_13_for_12"),
        ]
        for name, mutation in mutants:
            caught = False
            for case in cases:
                try:
                    check(rig, case, mutation=mutation)
                except CaseFailure as err:
                    print(f"mutant {name}: caught - {err}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {name} was not caught on any case")
        print("mutants ok")


if __name__ == "__main__":
    main()