# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004047d0 (record_code_gate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_code_gate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004047d0

FUN_004047d0 reads a word at EAX (a record) and classifies it like
FUN_00404730, then gates on fields of the same record. With R the record,
outA = [ESI] and outB = [EDX] as dword outputs:

* a word other than 0x10b / 0x20b: no writes at all, and EAX comes back with
  only AL cleared — the caller FUN_004049a0 (0x404a68) tests it with TEST AL;
* 0x10b or 0x20b: *outA = 0 and *outB = -1 are written first; then the gate
  dword at R+0x5c (for 0x10b) or R+0x6c (for 0x20b) must be above 6, or the
  function returns 0 while keeping those initial stores. Otherwise it reads
  a = [R+0x90]/[R+0xa0] and b = [R+0x94]/[R+0xa4], stores both to outA/outB,
  and returns 1 when a != 0 and b >= 0x1c (unsigned compare), or when a == 0
  and b == 0; every other combination returns 0.

The oracle builds the record plus two output slots in one guarded allocation,
pre-fills everything with patterns, and requires the whole memory image plus
EAX to match the model for each case. `--mutation-check` plants one defect at
a time and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4047d0
GUARD = 16           # guards around the record, so stray writes are visible
REC_LEN = 0xB0       # covers the last read at R+0xa4+4
SLOT = 16            # each output slot region; only its first dword is written

CODE_A = 0x10B       # kind 1: gate at +0x5c, a/b at +0x90/+0x94
CODE_B = 0x20B       # kind 2: gate at +0x6c, a/b at +0xa0/+0xa4

PAD = b"\xab"


def model(img, rec_ptr, mutation):
    """The expected (memory image, EAX) for FUN_004047d0."""
    out = bytearray(img)
    r = GUARD
    oa = 2 * GUARD + REC_LEN
    ob = oa + SLOT

    def field(off):
        return struct.unpack("<I", out[r + off:r + off + 4])[0]

    word = int.from_bytes(out[r:r + 2], "little")
    if word != CODE_A and word != CODE_B:
        if mutation == "unmatched_returns_zero":            # bug: zeroes the pointer bits too
            return bytes(out), 0
        return bytes(out), rec_ptr & 0xFFFFFF00              # XOR AL,AL clears only AL

    kind = 1 if word == CODE_A else 2
    gate_off = (0x5C if kind == 1 else 0x6C) ^ (0x0C if mutation == "gate_offset_swapped" else 0)
    a_off, b_off = (0x90 if kind == 1 else 0xA0), (0x94 if kind == 1 else 0xA4)

    out[oa:oa + 4] = struct.pack("<I", 0)                   # *outA = 0 at 0x4047e2
    if mutation != "no_init_stores":                        # bug: initial stores skipped
        out[ob:ob + 4] = struct.pack("<I", 0xFFFFFFFF)      # *outB = -1 at 0x4047e8

    gate = field(gate_off)
    stops = (gate < 6 if mutation == "gate_off_by_one" else gate <= 6)   # CMP,6; JBE
    if stops:
        return bytes(out), 0                                # early zero keeps the initial stores

    a, b = field(a_off), field(b_off)
    out[oa:oa + 4] = struct.pack("<I", a & 0xFFFFFFFF)      # *outA = a at 0x40482b
    out[ob:ob + 4] = struct.pack("<I", b & 0xFFFFFFFF)      # *outB = b at 0x404829
    if a != 0:
        threshold = 0x1D if mutation == "b_bound_off_one" else 0x1C   # CMP [EDX],0x1c; JC
        return bytes(out), 1 if b >= threshold else 0
    return bytes(out), 1 if b == 0 else 0


def make_image(code_word, gate_a, gate_b, a_val, b_val):
    """One guarded allocation: the record with its fields planted, then two
    pattern-filled output-slot regions.  a and b go to the pair the word selects
    (+0xa0/+0xa4 for 0x20b, else +0x90/+0x94); the other pair holds distinct
    decoys (a ^ 0x5a5a5a5a, b ^ 0x5a5a5a5a) so a wrong-offset read shows."""
    rec = bytearray(PAD * REC_LEN)
    struct.pack_into("<H", rec, 0x00, code_word & 0xFFFF)
    struct.pack_into("<I", rec, 0x5C, gate_a & 0xFFFFFFFF)
    struct.pack_into("<I", rec, 0x6C, gate_b & 0xFFFFFFFF)
    live, other = ((0xA0, 0x90) if code_word & 0xFFFF == CODE_B else (0x90, 0xA0))
    struct.pack_into("<I", rec, live, a_val & 0xFFFFFFFF)
    struct.pack_into("<I", rec, live + 4, b_val & 0xFFFFFFFF)
    struct.pack_into("<I", rec, other, (a_val ^ 0x5A5A5A5A) & 0xFFFFFFFF)
    struct.pack_into("<I", rec, other + 4, (b_val ^ 0x5A5A5A5A) & 0xFFFFFFFF)
    img = bytearray(PAD * GUARD) + bytes(rec) + PAD * GUARD
    img += b"\xef" * SLOT                                   # outA slot, pattern-filled
    img += b"\xcd" * SLOT                                   # outB slot, pattern-filled
    return bytes(img)


def fixed_cases():
    """(word, gate at +0x5c, gate at +0x6c, a, b): unmatched words, the gate
    boundary at 6 on both sides of it, the b boundary at 0x1c, a/b zero
    combinations, and a case only the swapped-gate mutant would continue past."""
    return [
        (0x9999, 7, 7, 3, 40),            # unmatched: no writes, pointer bits kept in EAX
        (CODE_A, 6, 100, 7, 30),          # gate exactly 6 stops, keeping the initial stores
        (CODE_B, 5, 6, 9, 0x1C),          # kind 2 gate exactly 6 stops (gate_a 5 is a decoy)
        (CODE_A, 8, 8, 9, 0x1B),          # a != 0 with b just under the bound: zero
        (CODE_A, 8, 8, 9, 0x1C),          # a != 0 with b at the inclusive bound: one
        (CODE_B, 5, 7, 9, 0x1B),          # kind 2: b just under the bound: zero
        (CODE_B, 5, 7, 9, 0x1C),          # kind 2: b at the inclusive bound: one
        (CODE_B, 5, 7, 9, 0x1D),          # kind 2: b above the bound: one
        (CODE_B, 5, 7, 0, 0),             # kind 2: a == 0 and b == 0: one
        (CODE_B, 5, 7, 0, 5),             # kind 2: a == 0 with b nonzero: zero
        (CODE_B, 5, 7, 9, 0),             # kind 2: a != 0 with b == 0: zero
        (CODE_A, 7, 7, 0, 0),             # a == 0 and b == 0: one
        (CODE_A, 9, 9, 0, 5),             # a == 0 with b nonzero: zero
        (CODE_A, 6, 100, 1, 20),          # only the swapped-gate mutant would continue here
    ]


def random_cases(rng, n):
    cases = []
    for _ in range(n):
        if rng.randrange(2):
            word = rng.choice([CODE_A, CODE_B])
        else:
            word = rng.randint(0, 0xFFFF)

        def gate():
            return rng.choice([rng.randint(0, 9), rng.randint(50, 300)])

        a_val = rng.choice([0, 1, rng.randint(0, 0xFFFFFF)])
        b_val = rng.choice([0, 1, 0x1B, 0x1C, 0x1D, rng.randint(0, 0xFFFFFF)])
        cases.append((word, gate(), gate(), a_val, b_val))
    return cases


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

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    def run_case(case):
        code_word, gate_a, gate_b, a_val, b_val = case
        image = make_image(code_word, gate_a, gate_b, a_val, b_val)
        buf = machine.alloc(len(image))
        machine.mu.mem_write(buf, image)
        rec_ptr = buf + GUARD
        outa = buf + 2 * GUARD + REC_LEN
        outb = outa + SLOT
        eax = machine.call(ADDR, regs={"EAX": rec_ptr, "ESI": outa}, edx=outb,
                           limit=10_000)
        return image, rec_ptr, eax, bytearray(machine.read(buf, len(image)))

    def check_one(case, mutation):
        image, rec_ptr, got, after = run_case(case)
        want_img, want_ret = model(image, rec_ptr, mutation)
        problems = []
        if bytes(after) != want_img:
            index = next(i for i, (g, w) in enumerate(zip(bytes(after), want_img)) if g != w)
            problems.append(f"memory differs at index {index} "
                            f"(want={want_img[index]:#x}, got={bytes(after)[index]:#x})")
        if got != want_ret:
            problems.append(f"EAX={got & 0xFFFFFFFF:x} want={want_ret:x}")
        return problems

    for number, case in enumerate(cases):
        problems = check_one(case, None)
        if problems:
            raise SystemExit(f"case {number} {case}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases of FUN_004047d0 (record_code_gate)")

    if args.mutation_check:
        for mutation in ("gate_off_by_one", "b_bound_off_one", "gate_offset_swapped",
                         "no_init_stores", "unmatched_returns_zero"):
            caught = None
            for number, case in enumerate(cases):
                problems = check_one(case, mutation)
                if problems:
                    caught = (number, case, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, case, problem = caught
            print(f"caught {mutation}: case {number} {case} {problem}")


if __name__ == "__main__":
    main()