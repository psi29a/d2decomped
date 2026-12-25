# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x450810 capacity growth step of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python capacity_growth_step.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00450810

`FUN_00450810` (0x450810..0x450846, thiscall on ECX with one stack word n, `RET 0x4`), measured at the
disassembly:

    CMP n,8 / JNC ge                     ; unsigned: a request of 8 or more takes the step branch
    t = (n-1) & n ; loop clearing the lowest set bit   ; for 0..7 this leaves the top power of two
    CMP result,1 ; below it -> EAX = 1                 ; so 0 answers 1 and odd n round down
    RET                                   ; answer: the step or the power of two
    ge: [ECX+0xc] = 8 / EAX = 8 / RET    ; from 8 up the step is 8, stored back into arr + 0xc

net-join.md line 575 reads it ("the growth step, 8 (stored at +0xc) from 8 up, else the highest power of
two in n (1 for 0)", the same code as bnclient.md's FUN_0051d2f0); callers `FUN_00450e70` and
`FUN_00450ed0`. d2d cites no line.

## The oracle

Nothing is hooked — the body writes one dword of game.exe-side memory, so each case plants a pattern-filled
block as arr, calls once with a planted n and reads the block and the answer back. Named cases cover zero,
an odd request below eight, the threshold itself, a non-power above it and the top bit set; random builds
vary n across all those shapes. `--mutation-check` plants one defect at a time in the model and requires
each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x450810
ARR_SIZE = 0x20                         # one dword at +0xc, the rest must survive
STEP_OFF = 0xC                          # [ECX+0xc] = 8 on the step branch
PATTERN = 0xA5
CALL_LIMIT = 20000
NAME = "capacity_growth_step"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose block or answer is not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def top_power(n):
    """The highest power of two not above n, one for zero — the loop's answer below eight."""
    value = 1
    while value * 2 <= n:
        value *= 2
    return value


def model(spec, claim=None):
    """The block bytes and the answer as the disassembly says."""
    n = spec["n"] & 0xFFFFFFFF
    if claim == "threshold_nine":
        takes_step = n > 8
    elif claim == "floor_pow2_for_high":
        takes_step = False
    elif claim == "signed_compare":
        takes_step = n >= 8 and n < 0x80000000   # the top-bit request would fall into the loop
    else:
        takes_step = n >= 8

    block = bytearray(PATTERN for _ in range(ARR_SIZE))
    if takes_step:
        if claim != "step_not_stored":
            off = 0x8 if claim == "store_offset_wrong" else STEP_OFF
            value = 0x15 if claim == "store_value_wrong" else 8
            block[off:off + 4] = value.to_bytes(4, "little")
        answer = 8
    elif claim == "zero_answer_zero" and n == 0:
        answer = 0
    else:
        answer = top_power(n)
    return bytes(block), wrap(answer)


class Rig:

    def __init__(self, machine):
        self.machine = machine

    def run(self, spec):
        """Plant the block, call once and read both back."""
        machine = self.machine
        arr = machine.alloc(ARR_SIZE)
        machine.mu.mem_write(arr, bytes([PATTERN] * ARR_SIZE))
        answer = machine.call(FUNC, spec["n"], ecx=arr, limit=CALL_LIMIT)
        return bytes(machine.mu.mem_read(arr, ARR_SIZE)), wrap(answer)


def prepare(spec):
    """The shared field."""
    spec.setdefault("n", 0)
    return spec


def build(rig, seed):
    """A case with a random n; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"n": rng.choice((rng.randrange(0, 8), 8, rng.getrandbits(4) + 9,
                                     rng.getrandbits(31), rng.getrandbits(32)))})
    model(spec)
    return spec


NAMED_CASES = (
    ("a zero request answers one and stores nothing", {"n": 0}),
    ("an odd request below eight answers its top power", {"n": 3}),
    ("the threshold itself takes the step and stores it", {"n": 8}),
    ("a non-power above eight still answers eight", {"n": 25}),
    ("the top bit set still counts as large", {"n": 2 ** 31}),
)


CLAIMS = ("step_not_stored", "store_offset_wrong", "store_value_wrong", "zero_answer_zero",
          "threshold_nine", "signed_compare", "floor_pow2_for_high")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the block", "the answer")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()