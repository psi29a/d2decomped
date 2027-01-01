# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065ca30 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python stat_param_decode.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065ca30

`stat_param_decode` pulls a quadrant and two signed 10-bit angles out of a
packed word and re-mixes them (0x65ca30..0x65caee, six stack words,
`RET 0x18`, no calls):

    EAX = [EBP + 8]                       ; the packed word V
    EDI = ((V >> 12) & 0x3ff) - 0x100     ; the first angle, signed
    ESI = ((V >> 2)  & 0x3ff) - 0x100     ; the second angle, signed
    ECX = V & 3                           ; the quadrant
    [EBP+0x14] non-null: *it = ECX        ; the quadrant out
    [EBP+0x18] non-null: *it = ESI        ; the second angle out
    [EBP+0x1c] non-null: *it = EDI        ; the first angle out
    EAX = [EBP+0x10] - 90 * ECX; if negative, NEG      ; |a - 90*q|
    EAX = (EAX + 7) then the signed divide by 15 through the magic 0x88888889
        (EDX:EAX = sign_extend(ECX) * magic, EDX += ECX, EDX >>= 3,
         EDX += EDX<0)
    ECX = that * 15, kept when positive (else 0)
    at or over 0x167 (359): take 359; over 0xb4 (180): 0x168 - it;
    the 359 arm falls through the mirror, so it lands on 1
    EAX = EDI - the signed divide of (EDI - ESI) * it by 180 through the
        magic 0xb60b60b7 (EDX:EAX = sign_extend(ECX) * magic, EDX += ECX,
         EDX >>= 7, EDX += EDX<0)

`[EBP + 0xc]` is not read; the case passes a watched block in its place. The
callers carried are `FUN_00485ee0`, `FUN_004e4d80`, `FUN_00626200` and two
more (unnamed-frontier.md).

The function makes no calls, so no hook is needed: the case drives the six
stack words (the packed word, the unread word as a pointer to a watched block,
the `a` value, and up to three output pointers, some null), and the
observables are `EAX`, the three output dwords (0 where the pointer was null),
and the watched block's bytes, which must stay the pre-call pattern. The model
reproduces the 32- and 64-bit multiply/shift semantics of the two magic-number
divides exactly, including the sign-extended `IMUL` products and the wraps.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65CA30                 # stat_param_decode
M32 = 0xFFFFFFFF
MAGIC1 = 0x88888889             # the divide-by-15 magic
MAGIC2 = 0xB60B60B7             # the divide-by-180 magic
OUTS = 0x10                     # bytes of output block (three dwords, padded)
JUNK = 0x20                     # bytes of the watched unread-word block
CALL_LIMIT = 100000


def s32(x):
    """The signed reading of a 32-bit word."""
    x &= M32
    return x - (1 << 32) if x >> 31 else x


def wrap(x):
    return x & M32


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; each case refills the output and junk blocks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.outs = self.machine.alloc(OUTS)
        self.junk = self.machine.alloc(JUNK)

    def run(self, func, case):
        """(v, a, sel1, sel2, sel3, seed): call the function with the packed
        word, the unread word, the a value and the chosen output pointers,
        and return what it did and left behind."""
        (v, a, sel1, sel2, sel3, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.outs, pattern(OUTS, seed & 0x7F))
        machine.mu.mem_write(self.junk, pattern(JUNK, (seed + 1) & 0x7F))
        machine.call(func, v, self.junk, a,
                     self.outs if sel1 else 0,
                     self.outs + 4 if sel2 else 0,
                     self.outs + 8 if sel3 else 0,
                     limit=CALL_LIMIT)
        return {
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "outs": bytes(machine.read(self.outs, OUTS)),
            "junk": bytes(machine.read(self.junk, JUNK)),
        }


def fixed_cases():
    """(v, a, sel1, sel2, sel3, seed): zero and -1 packed words, negative and
    positive angle pairs with several quadrants, a large `a` (the 359 arm),
    `a` values that land the mirror arm, and a case with output pointers null.
    The last four drive the +7 step, the mirror threshold, the quadrant scale
    and the sign fixup of the second divide."""
    def angle(hi, lo):
        return ((hi & 0x3FF) << 12) | ((lo & 0x3FF) << 2)
    return [
        (0, 0, 1, 1, 1, 0),
        (0xFFFFFFFF, 1000, 1, 1, 1, 1),
        (angle(-5, 7) | 1, 0, 1, 1, 1, 2),
        (angle(100, -56) | 3, 50, 1, 1, 1, 3),
        (angle(255, -256) | 2, 100000, 1, 1, 1, 4),
        (angle(90, -90), 263, 1, 1, 1, 5),
        (0x12345678, 777, 1, 0, 1, 6),
        (angle(-1, -1) | 0, -300, 0, 1, 0, 7),
        (angle(1023, 0) | 0, 8, 1, 1, 1, 8),
        (angle(1023, 0) | 0, 165, 1, 1, 1, 9),
        (angle(0, 1023) | 1, 98, 1, 1, 1, 10),
        (angle(1023, 0) | 0, 1000, 1, 1, 1, 11),
    ]


def random_case(rng):
    """A case with a random packed word, a random signed or unsigned `a` and
    random output pointers."""
    if rng.randrange(2):
        a = rng.getrandbits(32) - (1 << 31)
    else:
        a = rng.getrandbits(32)
    return (rng.getrandbits(32), a,
            rng.randrange(2), rng.randrange(2), rng.randrange(2),
            rng.getrandbits(8))


def divide(x, magic, shift, fixup):
    """The stock signed divide: EDX:EAX = sign_extend(x) * magic, EDX += x,
    EDX >>= shift, then EDX += (EDX < 0) when the fixup stands."""
    xs = s32(x)
    hi = (xs * s32(magic)) >> 32
    edx = s32(wrap(hi + xs)) >> shift
    if fixup and edx < 0:
        edx = wrap(edx + 1)
    return s32(edx)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (v, a, sel1, sel2, sel3, seed) = case
    u = wrap(v)
    quad = u & (0xFF if mutation == "quad_mask_wrong" else 3)
    angle2 = s32(((u >> (3 if mutation == "shift2_wrong" else 2)) & 0x3FF)
                 - (0 if mutation == "bias_missing" else 0x100))
    angle1 = s32(((u >> 12) & (0xFFF if mutation == "mask12_wrong" else 0x3FF))
                 - (0 if mutation == "bias_missing" else 0x100))
    frame = bytearray(pattern(OUTS, seed & 0x7F))
    if sel1:
        struct.pack_into("<I", frame, 0, wrap(quad))
    if sel2 and mutation != "out2_store_skipped":
        struct.pack_into("<I", frame, 4, wrap(angle2))
    if sel3:
        struct.pack_into("<I", frame, 8, wrap(angle1))
    scale = 91 if mutation == "quad_scale_wrong" else 90
    t = wrap(s32(a) - scale * quad)
    if s32(t) < 0 and mutation != "abs_dropped":
        t = wrap(-s32(t))
    if mutation != "plus7_dropped":
        t = wrap(t + 7)
    q = divide(t, MAGIC1, 3, True)
    m = s32(wrap((q << 4) - q))                 # q * 15
    if m <= 0:
        m = 0
    cap = 358 if mutation == "clamp_const_wrong" else 359
    if m >= cap:
        m = cap
    if m > (150 if mutation == "mirror_threshold_wrong" else 180):
        if mutation != "mirror_dropped":
            m = wrap(360 - m)
    diff = angle2 - angle1 if mutation == "final_order_swapped" \
        else angle1 - angle2
    x = wrap(s32(diff) * m)
    r = divide(x, MAGIC2, 7, mutation != "sign_fixup_dropped")
    eax = wrap(angle1 - r)
    return {"eax": eax,
            "outs": bytes(frame),
            "junk": pattern(JUNK, (seed + 1) & 0x7F)}


MUTATIONS = ("mask12_wrong", "bias_missing", "shift2_wrong",
             "quad_mask_wrong", "quad_scale_wrong", "abs_dropped",
             "out2_store_skipped", "plus7_dropped", "clamp_const_wrong",
             "mirror_threshold_wrong", "mirror_dropped",
             "sign_fixup_dropped", "final_order_swapped")

OBSERVABLES = ("eax", "outs", "junk")


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(FUNC, case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} stat_param_decode")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()