# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_006b5cf0 (sprite_cel_size_bucket) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sprite_cel_size_bucket.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b5cf0

FUN_006b5cf0 sizes a sprite texture record in EAX (video-drivers.md: "The
texture's size: square, 32 when both sides fit, else 128, else 256 (a larger cel
leaves it unset); s and t hold a 0..1 span"; the blitters FUN_006b6730,
FUN_006b6b40, FUN_006b6bf0, FUN_006b6c90, FUN_006b6ee0, FUN_006b7000 and
FUN_006b7090 call it right before drawing). The two dwords at +4 and +8 are the
sides; comparisons run signed, so a negative side fits each bucket. The
smallest of 32, 128 and 256 that holds both sides lands at +0x14 and +0x18, or
the fields keep their old values when neither bucket holds them; the dword at
+0x1c becomes their product either way. The four floats at +0x20, +0x24, +0x28
and +0x2c are written on that same path: 0.0, 1.0, 0.0, 1.0 — the s/t span the
document says spans 0..1 on that path. The oracle scripts a record with pattern junk in
the float slots and sentinels in the size fields, then models each step; fixed
cases cover both sides small, the equality boundaries, one side past its bucket,
a mid-range pair, an oversized pair that leaves the fields unset and a negative
side. Six planted defects — unsigned comparisons, only the first side checked,
the largest bucket winning, the product taken from the old fields, the floats
skipped on the unset path and strict instead of inclusive boundaries — each
diverge on a fixed case. Checks game.exe only: d2d has no D2Win counterpart here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B5CF0
MASK32 = 0xFFFFFFFF
SENTINEL_A, SENTINEL_B = 0x1111, 0x2222   # the size fields' values before the call
FLOAT_JUNK = 0xDEADBEEF                   # what the four float slots hold first
ZERO_F, ONE_F = 0x00000000, 0x3F800000    # 0.0f and 1.0f little-endian bits
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xF1F2F3F4, 0xFEEDFACE


class CaseFailure(Exception):
    pass


def s32(value):
    value &= MASK32
    return value - (1 << 32) if value & 0x80000000 else value


def build(machine, case):
    rec = machine.alloc(0x40)
    for off in range(0, 0x40, 4):
        machine.w32(rec + off, FLOAT_JUNK if 0x20 <= off < 0x30 else 0x5A5AF00D)
    machine.w32(rec + 4, case["side_a"])
    machine.w32(rec + 8, case["side_b"])
    machine.w32(rec + 0x14, SENTINEL_A)
    machine.w32(rec + 0x18, SENTINEL_B)
    case["_rec"] = rec
    return rec


def bucket_of(a, b, mutation=None):
    """The smallest bucket holding both sides (signed), or None."""
    if mutation == "comparisons_unsigned":
        au, bu = a & MASK32, b & MASK32
    else:
        au, bu = a, b
    order = (256, 128, 32) if mutation == "largest_bucket_wins" else (32, 128, 256)
    for bucket in order:
        limit = bucket - 1 if mutation == "boundaries_strict" else bucket
        if au <= limit and (bu <= limit or mutation == "second_side_ignored"):
            return bucket
    return None


def predict(machine, case, mutation=None):
    """The record's fields after the call; a bent defect only changes the model."""
    rec = case["_rec"]
    side_a = machine.r32(rec + 4)
    side_b = machine.r32(rec + 8)
    bucket = bucket_of(s32(side_a), s32(side_b), mutation)
    if bucket is None:
        field_a, field_b = SENTINEL_A, SENTINEL_B
    else:
        field_a = field_b = bucket
    product_a, product_b = field_a, field_b
    if mutation == "product_uses_old_fields":     # the product comes from the sentinels
        product_a, product_b = SENTINEL_A, SENTINEL_B
    floats = [ZERO_F, ONE_F, ZERO_F, ONE_F]
    if bucket is None and mutation == "uv_write_skipped_on_no_store":
        floats = [FLOAT_JUNK] * 4                 # the unset path leaves the junk in place
    return {"fields": (field_a & MASK32, field_b & MASK32),
            "product": (product_a * product_b) & MASK32,
            "floats": floats}


def run_one(machine, case):
    build(machine, case)
    mutation = case.get("mutation")
    want = predict(machine, case, mutation)       # from the record as built
    machine.call(FUNC, limit=400, regs={"eax": case["_rec"], "ebx": EBX_IN,
                                        "esi": ESI_IN, "edi": EDI_IN})
    rec = case["_rec"]
    diffs = []
    got_fields = (machine.r32(rec + 0x14), machine.r32(rec + 0x18))
    if got_fields != want["fields"]:
        diffs.append(f"the size fields hold {got_fields[0]:#x}/{got_fields[1]:#x}, "
                     f"the model says {want['fields'][0]:#x}/{want['fields'][1]:#x}")
    product = machine.r32(rec + 0x1C)
    if product != want["product"]:
        diffs.append(f"+0x1c holds {product:#x}, the model says {want['product']:#x}")
    got_floats = tuple(machine.r32(rec + off) for off in (0x20, 0x24, 0x28, 0x2C))
    if got_floats != tuple(want["floats"]):
        diffs.append(f"the floats hold {tuple(hex(f) for f in got_floats)}, "
                     f"the model says {tuple(hex(f) for f in want['floats'])}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & MASK32      # the body leaves EAX alone
    if eax != rec & MASK32:
        diffs.append(f"EAX {eax:#x} does not still hold the record")
    for name, reg, sent in (("ebx", UC_X86_REG_EBX, EBX_IN), ("esi", UC_X86_REG_ESI, ESI_IN),
                            ("edi", UC_X86_REG_EDI, EDI_IN)):
        got = machine.mu.reg_read(reg)
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("comparisons_unsigned", "the sides compare unsigned, so a negative side fits nothing"),
    ("second_side_ignored", "only the first side is checked against each bucket"),
    ("boundaries_strict", "a side equal to its bucket boundary falls to the next bucket"),
    ("largest_bucket_wins", "the 256 bucket is tried before the smaller ones"),
    ("product_uses_old_fields", "+0x1c multiplies the fields as they were before the call"),
    ("uv_write_skipped_on_no_store", "the unset path leaves the float slots alone"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "both sides small", "side_a": 8, "side_b": 16},          # bucket 32
        {"tag": "the equality boundary", "side_a": 32, "side_b": 32},    # bucket 32 inclusive
        {"tag": "second side past the first bucket", "side_a": 10, "side_b": 200},   # 128
        {"tag": "a mid-range pair", "side_a": 40, "side_b": 40},          # 128
        {"tag": "an oversized pair leaves the fields", "side_a": 300, "side_b": 400},
        {"tag": "a negative side fits each bucket", "side_a": MASK32 - 1, "side_b": 5},
    ]


def random_case(rng):
    def side():
        roll = rng.random()
        if roll < 0.1:
            return rng.choice([MASK32, MASK32 - 1, (MASK32 // 2) + rng.randrange(0, 8)])
        if roll < 0.2:
            return rng.randrange(250, 600)
        return rng.randrange(-8, 300)
    return {"tag": "random", "side_a": side(), "side_b": side()}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        try:
            run_one(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_006b5cf0 sprite_cel_size_bucket")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            try:
                run_one(machine, bent)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()