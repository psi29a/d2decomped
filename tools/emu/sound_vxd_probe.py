# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00513a20 (sound_vxd_probe) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_vxd_probe.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00513a20

FUN_00513a20 is reached indirectly only: FUN_00514530 pushes this address
before the dispatcher at 0x6b134a and reads DAT_0x881788 / DAT_0x88178c
afterwards (sound.md). A byte scan of the image finds no other reference.

It reads three stack arguments: a gate int in [ebp+8], then a product string
in [ebp+0xc], then a VXD name in [ebp+0x10]. The callee removes 16 bytes
(`ret 0x10`, four dwords of argument area); [ebp+0x14] is never read.
When the gate is zero, or DAT_0x881780 is already nonzero, it returns 1 at
once and touches nothing. Otherwise it runs five fixed-length byte
comparisons with CMPSB.REPE (a match means every compared byte equals; no
NUL is involved) in this order:

- "EMU10K1.VXD" plus its NUL (12 bytes) against the VXD name: match sets
  DAT_0x881788 = 1.
- "es197x.vxd" plus its NUL (11) against the VXD name: match sets
  DAT_0x88178c = 1.
- "Crystal SoundFusion(tm)" plus its NUL (24 bytes) against the product
  string: match sets DAT_0x88178c = 1.
- "YDSXG.VXD" plus its NUL (10) against the VXD name: match zeroes
  DAT_0x72f830.
- "RIPTIDE.VXD" plus its NUL (12) against the VXD name: match zeroes
  DAT_0x72f830.

Each comparison is a fixed-length byte compare that includes the terminating
NUL, so a truncated name does not match; bytes past the compared length are
ignored. Then it sets DAT_0x881780 = 1 and returns 1. A comparison that did
not match leaves its global alone; nothing is ever cleared except the two
zero writes above.

The oracle preloads sentinel values into every global it can touch, passes
input strings of its own making (exact names, one-byte-wrong variants, case
flips and trailing garbage), and requires: EIP at RET_MAGIC; a return of 1;
the four globals exactly as an input-only model says; the two input buffers
unmodified. `--mutation-check` plants one defect at a time in the
expectations and requires each of them to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x513A20
LATCH = 0x881780           # probe-again latch; nonzero means "already ran"
FLAG_788 = 0x881788        # set to 1 on an EMU10K1.VXD match
FLAG_78C = 0x88178C        # set to 1 by the es197x.vxd or Crystal matches
UNKNOWN_72F830 = 0x72F830  # zeroed by a YDSXG.VXD or RIPTIDE.VXD match

SENTINELS = {LATCH: 0, FLAG_788: 0xA5A51234, FLAG_78C: 0x55667788,
             UNKNOWN_72F830: 0xF0F0DEAD}

EMUL = b"EMU10K1.VXD\x00"  # the five fixed comparison strings below; each
ES197X = b"es197x.vxd\x00"    # carries its NUL because CMPSB compares it too
CRYSTAL = b"Crystal SoundFusion(tm)\x00"
YDSXG = b"YDSXG.VXD\x00"
RIPTIDE = b"RIPTIDE.VXD\x00"
BUFSZ = 32                 # input buffers: longest comparison is 24 bytes


def near_miss(exact, alphabet):
    """Flip one byte of an exact name to a different alphabet byte."""
    i = random.randrange(len(exact))
    bad = alphabet[(exact[i] + random.randint(1, len(alphabet) - 1)) % len(alphabet)]
    return exact[:i] + bytes([bad]) + exact[i + 1:]


def model(gate, latch_pre, desc, vxd, mutation):
    """Expected (globals, ret) from the inputs only.

    Returns a dict mapping each watched global to its value after the call
    and the expected return. SENTINELS entries mean nothing writes them.
    """
    if mutation == "gate_ignored":
        early = latch_pre != 0                     # bug: gate argument ignored
    elif mutation == "latch_check_skipped":
        early = gate == 0                          # bug: only the gate matters
    else:
        early = gate == 0 or latch_pre != 0

    expected = dict(SENTINELS)
    if early:
        expected[LATCH] = latch_pre           # untouched when the probe exits early
        return expected, 1

    match_emu = vxd[:len(EMUL)] == EMUL
    match_es = vxd[:len(ES197X)] == ES197X
    if mutation == "es_case_insensitive":
        match_es = vxd[:len(ES197X)].lower() == ES197X.lower()   # bug: case-insensitive
    match_crystal = desc[:len(CRYSTAL)] == CRYSTAL
    if mutation == "crystal_ignored":
        match_crystal = False                      # bug: the Crystal block never runs

    stored = 0 if mutation == "one_value_stores_zero" else 1
    if match_emu:
        expected[FLAG_788] = stored
    if match_es or match_crystal:
        expected[FLAG_78C] = stored
    zero_unknown = vxd[:len(YDSXG)] == YDSXG or vxd[:len(RIPTIDE)] == RIPTIDE
    if mutation == "unknown_never_zeroed":
        zero_unknown = False                       # bug: the two zero writes never happen
    if zero_unknown:
        expected[UNKNOWN_72F830] = 0

    if mutation == "no_match_clears_flags" and not any((match_emu, match_es, match_crystal)):
        expected[FLAG_788] = 0                     # bug: globals cleared when nothing matched
        expected[FLAG_78C] = 0

    expected[LATCH] = 1
    return expected, 1


ALPHABET = bytes(range(0x20, 0x7F))


def build_inputs(rng):
    """Random-but-covering inputs: names exact, near-miss or filler."""
    gate = 0 if rng.random() < 0.5 else rng.randint(1, 0x7FFFFFFF)
    latch = rng.choice((0, 0, rng.randint(1, 0xFFFFFFFF)))
    style = rng.random()
    if style < 0.2:
        vxd = near_miss_or_exact(rng, EMUL)[:BUFSZ]
    elif style < 0.4:
        vxd = (near_miss_or_exact(rng, ES197X) + b"\xff" * 3)[:BUFSZ]
    elif style < 0.55:
        vxd = (near_miss_or_exact(rng, YDSXG) + b"\xcc\xdd\xee\xff")[:BUFSZ]
    elif style < 0.7:
        vxd = near_miss_or_exact(rng, RIPTIDE)[:BUFSZ]
    else:
        vxd = bytes(rng.choice(ALPHABET) for _ in range(BUFSZ))
    desc_style = rng.random()
    if desc_style < 0.35:
        desc = near_miss_or_exact(rng, CRYSTAL)[:BUFSZ]
    elif desc_style < 0.6:
        desc = near_miss(CRYSTAL, ALPHABET)[:BUFSZ]
    else:
        desc = bytes(rng.choice(ALPHABET) for _ in range(BUFSZ))
    return gate, latch, desc[:BUFSZ], vxd[:BUFSZ]

def near_miss_or_exact(rng, exact):
    style = rng.random()
    if style < 0.45:
        return bytes(exact)
    if style < 0.7:
        return near_miss(exact, ALPHABET)
    return bytes(rng.choice(ALPHABET) for _ in range(len(exact)))


def fixed_cases():
    cases = []
    # early exits: zero gate even with everything set; latch already set.
    cases.append((0, SENTINELS[FLAG_78C], CRYSTAL + b"\xff" * 8, EMUL + b"XXXX"))
    cases.append((3, 1, CRYSTAL, EMUL))
    # each single comparison matches exactly.
    cases.append((1, 0, b"", EMUL + b"\xff\xff"))          # trailing garbage ignored
    cases.append((1, 0, CRYSTAL + b"\xaa" * 8, b""))       # product string, longer
    cases.append((1, 0, b"", ES197X + b"\x00\x00"))
    cases.append((1, 0, b"", YDSXG + b"\xcc\xdd\xee\xff"))
    cases.append((1, 0, b"", RIPTIDE))
    # near-misses on both sides of every bound: last byte and first byte.
    for name in (EMUL, ES197X, YDSXG, RIPTIDE):
        miss = bytearray(name); miss[-1] ^= 0x01
        cases.append((1, 0, b"", bytes(miss)))
        miss2 = bytearray(name); miss2[0] ^= 0x01
        cases.append((1, 0, b"", bytes(miss2)))
    miss_c = bytearray(CRYSTAL); miss_c[-1] ^= 0x04
    cases.append((1, 0, bytes(miss_c), b""))
    # case flips must not match the exact comparisons.
    cases.append((1, 0, b"", ES197X.upper()))
    cases.append((1, 0, CRYSTAL.swapcase(), b""))
    # nothing matches: every global keeps its sentinel.
    cases.append((1, 0, near_miss(CRYSTAL, ALPHABET), near_miss(EMUL, ALPHABET)))
    return [(g, l, d, v) for g, l, d, v in cases]


def random_cases(rng, n):
    out = []
    for _ in range(n):
        out.append(build_inputs(rng))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    def run_case(gate, latch_pre, desc, vxd):
        machine = emu.Emu(str(exe))
        # sentinels on every global the function can write or read
        for addr, value in SENTINELS.items():
            machine.w32(addr, value)
        machine.w32(LATCH, latch_pre & 0xFFFFFFFF)
        dbuf = machine.alloc(BUFSZ)
        vbuf = machine.alloc(BUFSZ)
        filler = bytes((i * 7 + 5) % 256 for i in range(BUFSZ))
        initial_desc = desc[:BUFSZ] + filler[:BUFSZ - len(desc[:BUFSZ])]
        initial_vxd = vxd[:BUFSZ] + filler[:BUFSZ - len(vxd[:BUFSZ])]
        machine.mu.mem_write(dbuf, initial_desc)
        machine.mu.mem_write(vbuf, initial_vxd)

        ret = machine.call(ADDR, gate & 0xFFFFFFFF, dbuf, vbuf, limit=100_000)
        got = {
            "ret": ret,
            "eip": machine.mu.reg_read(emu.UC_X86_REG_EIP),
            "globals": {addr: machine.r32(addr) for addr in SENTINELS},
            "desc": machine.read(dbuf, BUFSZ),
            "vxd": machine.read(vbuf, BUFSZ),
        }
        return got, initial_desc, initial_vxd

    failures = 0

    def check(gate, latch_pre, desc, vxd, mutation):
        got, dinit, vinit = run_case(gate, latch_pre, desc, vxd)
        want_globals, want_ret = model(gate & 0xFFFFFFFF, latch_pre & 0xFFFFFFFF,
                                       desc[:BUFSZ], vxd[:BUFSZ], mutation)
        problems = []
        if got["eip"] != emu.RET_MAGIC:
            problems.append(f"EIP {got['eip']:#x} != RET_MAGIC")
        if got["ret"] != want_ret:
            problems.append(f"ret got={got['ret']:#x} want={want_ret:#x}")
        for addr, want in sorted(want_globals.items()):
            value = want & 0xFFFFFFFF
            if got["globals"][addr] != value:
                problems.append(
                    f"[{addr:#x}] got={got['globals'][addr]:#x} want={value:#x}")
        if got["desc"] != dinit or got["vxd"] != vinit:
            problems.append("an input buffer was modified")
        return problems

    random.seed(args.seed)               # near_miss draws from the global RNG
    fixed = fixed_cases()
    rng = random.Random(args.seed + 1)
    cases = fixed + random_cases(rng, max(0, args.count - len(fixed)))
    for number, (gate, latch_pre, desc, vxd) in enumerate(cases):
        problems = check(gate, latch_pre, desc, vxd, None)
        if problems:
            failures += 1
            print(f"case {number}: " + "; ".join(problems))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_00513a20 (sound_vxd_probe)")

    if args.mutation_check:
        for mutation in ("gate_ignored", "latch_check_skipped", "es_case_insensitive",
                         "crystal_ignored", "one_value_stores_zero",
                         "unknown_never_zeroed", "no_match_clears_flags"):
            caught = False
            for number, (gate, latch_pre, desc, vxd) in enumerate(cases):
                problems = check(gate, latch_pre, desc, vxd, mutation)
                if problems:
                    print(f"caught {mutation}: case {number}: {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()