# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004879d0 (clear_hover_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python clear_hover_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004879d0

FUN_004879d0 is the type-4 leg of units.md's client unit-table removal
(unit_remove_from_table calls it on a removed node before freeing it): ECX a
node pointer, and when DAT_007bcbf4 — the hovered item char-panel.md describes
— equals that pointer, the six highlight dwords 0x721e3c..0x721e50 take -1 and
the four hover state dwords at 0x7bcbe4, 0x7bcbe8, 0x7bcbf4 and 0x7bcbf8 take
0. A different pointer leaves the ten dwords untouched; the function returns
void.

The oracle writes random initial values to all ten globals per case, calls the
function with a matching or an unrelated pointer, and compares each global's
final value against a model computed from those initials — so a gate, a write
value or a skipped dword all show up as an observed difference. Two fixed
cases walk a match and a mismatch; four planted defects diverge on one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4879D0
HOVER_ID = 0x7BCBF4                            # DAT_007bcbf4, the hovered item's pointer; also a clear target
HIGHLIGHT_BASE = 0x721E3C                      # six dwords: 0x721e3c..0x721e50, -1 when cleared
HIGHLIGHT_COUNT = 6
HOVER_OFFSETS = (0x0, 0x4, 0x10, 0x14)         # from 0x7bcbe4: 0x7bcbe4/e8/f4/f8, 0 when cleared
CLEAR_HIGHLIGHT = 0xFFFFFFFF                   # -1 as an unsigned dword
ZERO = 0


class CaseFailure(Exception):
    pass


def build_ctx(machine, spec, rng):
    """A case: random initial dwords for the ten globals, then the pointer ECX gets."""
    values = {a: rng.getrandbits(32) for a in range(HIGHLIGHT_BASE, HIGHLIGHT_BASE + 4 * HIGHLIGHT_COUNT, 4)}
    for off in HOVER_OFFSETS:
        values[0x7BCBE4 + off] = rng.getrandbits(32)
    values[HOVER_ID] = spec["hover_id"]  # last: the pointer at +0xf4 is also a clear target
    for a, v in values.items():
        machine.w32(a, v)
    ecx = spec["hover_id"] if spec["match"] else 0x12345678
    return {"values": dict(values), "ecx": ecx}


def predict(ctx, mutation):
    """What the globals look like after one call; `mutation` bends the model and
    must diverge on some fixed case."""
    match = ctx["ecx"] == HOVER_ID if mutation != "gate_inverted" else ctx["ecx"] != HOVER_ID
    final = dict(ctx["values"])
    if match:
        count = HIGHLIGHT_COUNT - 1 if mutation == "highlight_keeps_last" else HIGHLIGHT_COUNT
        value = 0 if mutation == "highlight_set_to_zero" else CLEAR_HIGHLIGHT
        for i in range(count):
            final[HIGHLIGHT_BASE + 4 * i] = value
        offsets = HOVER_OFFSETS[:2] if mutation == "hover_tail_kept" else HOVER_OFFSETS
        for off in offsets:
            final[0x7BCBE4 + off] = ZERO
    return final


def check_case(machine, ctx, mutation=None):
    want = predict(ctx, mutation)
    machine.call(ADDR, ecx=ctx["ecx"], limit=200)
    halted = machine.mu.reg_read(UC_X86_REG_EIP) == emu.RET_MAGIC
    got = {a: machine.r32(a) for a in want}
    diffs = []
    if not halted:
        diffs.append("instruction cap: the run did not return")
    for a, w in want.items():
        if got[a] != (w & 0xFFFFFFFF):
            diffs.append(f"global {a:#x}: got {got[a]:#x}, model says {w & 0xFFFFFFFF:#x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios; each bend below diverges from at least one of them.
FIXED_CASES = [
    {"match": True, "hover_id": HOVER_ID},       # the pointer is the hovered one: everything clears
    {"match": False, "hover_id": 0x7BCBEF},      # another pointer: every dword keeps its value
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("gate_inverted", "a mismatched pointer clears and a match leaves it alone"),
    ("highlight_set_to_zero", "the highlight dwords take 0 instead of -1"),
    ("highlight_keeps_last", "the last highlight dword (0x721e50) is not written"),
    ("hover_tail_kept", "the two hover dwords at +0xf4 and +0xf8 keep their values"),
]


def random_case(rng):
    match = rng.random() < 0.5
    return {"match": match, "hover_id": HOVER_ID if match else rng.getrandbits(32)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261213)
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
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, spec in enumerate(cases):
        ctx = build_ctx(machine, spec, rng)
        try:
            check_case(machine, ctx)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            ctx = build_ctx(machine, spec, rng)
            try:
                check_case(machine, ctx, mutation=name)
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