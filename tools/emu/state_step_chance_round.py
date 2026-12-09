# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00586680 (one LCG state step at the record's +0xc, and a twenty-in-a-hundred roll into the chest round) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python state_step_chance_round.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00586680

`FUN_00586680` (region 0x586680..0x5866c0, 64 bytes) is a fastcall over one record in ECX and answers nothing of
its own except the round's value or zero. The walk it performs:

    state = qword at [[ecx + 0xc]]                 ; the low word at +0, the high word at +4 (a u64 seed block)
    product = state_lo * 0x6AC690C5               ; the same LCG multiplier as the object-seed walks
    new_low  = (product & 0xFFFF_FFFF) + state_hi ; a 32-bit add with the carry into...
    new_high = (product >> 32) + that carry       ; stored back: high to +4 first, then the low to +0
    if (new_low % 100) <= 20:                     ; magic 0x51EB851F, product-high >> 5, times 100, subtracted off
        tail-jump FUN_00585b90 with ECX = the record and EDX = 0   ; the chest treasure round (objects.md:370)
    else:
        return 0                                  ; the state stays advanced either way

The `% 100` uses the reciprocal of 100 rather than a division; the model computes `new_low % 100` directly and the
oracle checks both words of the state block after the run, so an addend or a store that goes missing shows.

Same record shape as `FUN_005869f0`, the trapped-soul operate function (objects.md:410ff): it reads its seed block
from param +0xc too and runs one LCG step whose low word gates on `% 100 < 90` before calling the same round. This
function gates at 20 or less instead, sets no mode and queues nothing, and XrefsTo plus an absolute-dword scan of
the initialized sections found no reference (measured 2026-12-09): a strict orphan, so what would have called
it is unknown; the engine is hooked here with per-case values.

```sh
cd tools/emu
.venv/bin/python state_step_chance_round.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x586680

MULT = 0x6AC6_90C5              # the LCG multiplier, read at 0x586688
ROUND = 0x585B90                # the chest treasure round: fastcall (record in ECX, a flag word in EDX), plain ret


def lcg_step(state_lo, state_hi):
    """What the real instruction stream computes on the seed block: the new low and high words."""
    product = state_lo * MULT
    new_low = (product & 0xFFFF_FFFF) + state_hi
    carry = 1 if new_low > 0xFFFF_FFFF else 0
    new_low &= 0xFFFF_FFFF
    new_high = ((product >> 32) + carry) & 0xFFFF_FFFF
    return new_low, new_high


def initial_state(low_residue, hi, rng):
    """A seed block whose stepped low word lands on the wanted residue mod 100 (brute force over the multiplier)."""
    lo = 0
    while True:
        new_low, _new_high = lcg_step(lo, hi)
        if new_low % 100 == low_residue:
            return lo, hi
        lo = (lo + rng.randrange(1, 97)) & 0xFFFF_FFFF


class Rig:
    """One emulator per case; the round records its two registers and answers a fixed value."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.rec = self.machine.alloc(16)               # the record: only +0xc is read
        self.state = self.machine.alloc(8)              # the seed block it points at
        self.events = []
        self.round_value = 0
        self.machine.hook(ROUND, self.on_round, 0)

    def on_round(self, e):
        ecx = e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFF_FFFF
        edx = e.mu.reg_read(U.UC_X86_REG_EDX) & 0xFFFF_FFFF
        self.events.append(("round", ecx, edx))
        return self.round_value & 0xFFFF_FFFF

    def run(self, case):
        (seed_lo, seed_hi, round_value, _tag) = case
        machine = self.machine
        machine.mu.mem_write(self.rec, b"\xF1\xF2\xF3\xF4" * 3 + (self.state & 0xFFFF_FFFF).to_bytes(4, "little")
                             + b"\xA5\xA6\xA7\xA8")      # the record: junk, then the seed pointer at +0xc
        machine.w32(self.state, seed_lo & 0xFFFF_FFFF)
        machine.w32(self.state + 4, seed_hi & 0xFFFF_FFFF)
        self.events = []
        self.round_value = round_value
        eax = machine.call(FUNC, ecx=self.rec, limit=200)
        return {"events": tuple(self.events), "eax": eax & 0xFFFF_FFFF,
                "state": (machine.r32(self.state), machine.r32(self.state + 4)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP)}


def expected(case, mutation=None):
    """The event log, the answer and both state words after the run, from what the disassembly says."""
    (seed_lo, seed_hi, round_value, _tag) = case
    new_low, new_high = lcg_step(seed_lo & 0xFFFF_FFFF, seed_hi & 0xFFFF_FFFF)
    residue = new_low % 100
    if mutation == "mod_thirty_five":                   # a model that gates on the mod-35 residue instead
        residue = new_low % 35
    passes = residue <= 20
    if mutation == "gate_threshold_21":                # a model that lets one more value through
        passes = residue <= 21
    if mutation == "gate_inverted":                    # a model that runs the round past the gate
        passes = not (residue <= 20)
    if mutation == "round_call_dropped":                # a model where the round is skipped
        events, eax = [], 0
    else:
        events = [("round", None, 0)] if passes else []  # the record address fills in below; see check()
        eax = round_value if passes else 0
    state = (new_low, new_high)
    if mutation == "addend_dropped":                   # a model that forgets the high word in the step
        product = (seed_lo & 0xFFFF_FFFF) * MULT
        state = (product & 0xFFFF_FFFF, (product >> 32) & 0xFFFF_FFFF)
    elif mutation == "high_word_not_stored":           # a model that leaves +4 alone
        state = (new_low, seed_hi & 0xFFFF_FFFF)
    return (events, eax, state)


MUTATIONS = ("gate_inverted", "gate_threshold_21", "mod_thirty_five", "addend_dropped", "high_word_not_stored",
             "round_call_dropped")


def cases(count, seed):
    """Residues on both sides of the gate and at its edge, a wrap carry in the step, then random seeds."""
    rng = random.Random(seed)
    fixed = []
    for residue in (0, 19, 20, 21, 40, 55, 99):         # 20 is the last pass, 21 the first fail; 55 splits mod 35 vs 100
        hi = rng.getrandbits(32) & 0xFFFF_FFFF
        lo, _hi = initial_state(residue, hi, rng)
        fixed.append((lo, hi, 0x1234_5678, len(fixed)))
    # a step whose low add carries into the high word: pick a seed near 2**32 with a large high
    carry_lo, carry_hi = 0xFFFF_FF00, 0x0000_00FF
    new_low, new_high = lcg_step(carry_lo, carry_hi)
    fixed.append((carry_lo, carry_hi, 0xABCD_EF01, len(fixed)))
    extra = [(rng.getrandbits(32), rng.getrandbits(32), rng.choice([0, 1, 0xDEAD_BEEF]), rng.getrandbits(6))
             for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000   # a fastcall with plain ret and no stack words
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        events_want, eax_want, state_want = expected(case, mutation)
        events_want = tuple((("round", rig.rec, 0) if e[0] == "round" else e) for e in events_want)
        problems = []
        if got["events"] != events_want:
            for index in range(max(len(got["events"]), len(events_want))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = events_want[index] if index < len(events_want) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["eax"] != eax_want:
            problems.append(f"eax=0x{got['eax']:08x} want=0x{eax_want:08x}")
        if got["state"] != state_want:
            problems.append(f"state: got={tuple(hex(v) for v in got['state'])} "
                            f"want={tuple(hex(v) for v in state_want)}")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if problems:
            return (f"case {number} seed={case[0]:#x}+{case[1]:#x}: " + "; ".join(problems[:2]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} state_step_chance_round")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()