# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005242f0 (inverse_mod_65537) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inverse_mod_65537.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005242f0

FUN_005242f0 is a thiscall with no stack argument and a plain `ret`. Inputs x <= 1
pass through unchanged; otherwise it divides 65537 by x and walks the Euclidean
remainders of that value, accumulating products of quotients into two running
totals (EBX from the quotient times EDI, then EDI again from the next division).
Two exits exist: a remainder equal to 1 during the walk returns the accumulated
total raw, unmasked; driving the chain to a remainder of 1 through the second
division returns (remainder - sum) masked with 0xffff. Over hundreds of sampled
inputs both results agree with the modular inverse of x modulo 65537, and there
is no check against x = 65537 itself, which would divide by zero.

The six call sites are all in FUN_005243e0 (XrefsTo six entries, measured
2026-12-05), a reader that walks 16-bit fields of a buffer and negates them
before the call; that function has no name of its own in names.tsv and is cited
by address.

The oracle runs the real code against an independent Python translation with no
hooked callees (the function calls nothing). Fixed fixtures cover the guard and
the masked exit; measured over inputs below 4000 the raw path totals stay inside
16 bits, so masking cannot separate them. `--mutation-check` plants one defect
in the model per run and every mutant must be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5242F0

CONSTANT = 0x10001          # MOV EAX,0x10001; the inverse is taken mod this


class CaseFailure(Exception):
    pass


def py_translate(x, mutation=None):
    """Independent model. Mutation names describe defects planted here."""
    if x <= 1:
        return 1 if mutation == "guard_always_one" else x

    q0, r0 = divmod(CONSTANT, x)

    if r0 == 1:
        return (r0 - q0) & 0xFFFF          # MOV EAX,EDX; SUB EAX,EDI; AND EAX,0xffff

    total = 1
    sum_ = 0 if mutation == "sum_seed_zero" else q0     # EDI starts at the first quotient
    S = r0                                               # ESI
    d = x                                                # ECX at the loop head
    while True:
        q, r = divmod(d, S)
        total += q if mutation == "quotients_not_accumulated" else q * sum_
        d = r                                            # MOV ECX,EDX
        if r == 1:
            return sum_ if mutation == "raw_exit_uses_sum" else total

        q2, rem = divmod(S, r)                           # second division inside the body
        S = rem                                          # MOV ESI,EDX
        sum_ += q2 * total                               # uses the just-updated total
        if S == 1:
            masked = (rem - sum_) & 0xFFFF
            return masked if mutation != "final_exit_unmasked" else rem - sum_


MUTATIONS = [
    "guard_always_one",
    "sum_seed_zero",
    "raw_exit_uses_sum",
    "final_exit_unmasked",
    "quotients_not_accumulated",
]


def search_fixtures():
    """Pick fixed inputs: the guard values plus an input whose Euclidean walk
    ends on the masked exit, which is where final_exit_unmasked diverges."""
    for candidate in range(2, 70000):
        try:
            if _classify(candidate)[0] == "walk":
                return candidate
        except ZeroDivisionError:
            continue               # inputs where the walk divides by zero too
    raise SystemExit("no masked-exit fixture found")


def _classify(x):
    """Return (exit kind, value) without mutations; kinds: early, walk."""
    q0, r0 = divmod(CONSTANT, x)
    if r0 == 1:
        return "early", (r0 - q0) & 0xFFFF
    total = 1
    sum_ = q0
    S = r0
    d = x
    while True:
        q, r = divmod(d, S)
        total += q * sum_
        d = r
        if r == 1:
            return "walk_raw", total
        q2, rem = divmod(S, r)
        S = rem
        sum_ += q2 * total
        if S == 1:
            return "walk", (rem - sum_) & 0xFFFF


def run_case(machine, x):
    want = py_translate(x)

    eax = call_real(machine, x)

    if eax != (want & 0xFFFFFFFF):
        raise CaseFailure(f"EAX = {eax:#x}, want {want & 0xFFFFFFFF:#x} for x={x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=50)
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

    masked_exit = search_fixtures()
    specs = [0, 1, 2, 3, masked_exit]

    rng = random.Random(args.seed)
    while len(specs) < args.count:
        x = rng.randrange(2, 70000)
        if x != masked_exit and x % CONSTANT:      # x = 65537 faults in the model, not here
            specs.append(x)

    machine = emu.Emu(str(exe))

    failures = 0
    for case_index, x in enumerate(specs):
        try:
            run_case(machine, x)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {case_index} (x={x}): FAIL: {e}")
            break
    if failures:
        raise SystemExit(f"{failures} case(s) failed")
    print(f"{len(specs)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for case_index, x in enumerate(specs):
                try:
                    mutant_expected = py_translate(x, mutation=mutation)
                except ZeroDivisionError:
                    continue               # the planted defect faults on this input
                try:
                    eax_real = call_real(machine, x)
                except RuntimeError:
                    continue               # e.g. the untested x = 65537 division fault
                if eax_real != (mutant_expected & 0xFFFFFFFF):
                    caught_at = case_index
                    break
            if caught_at is None:
                print(f"mutant {mutation}: NOT CAUGHT")
                uncaught.append(mutation)
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


def call_real(machine, x):
    """The function is pure — no memory writes — so it can be called again."""
    eax = machine.call(ADDR, ecx=x & 0xFFFFFFFF, limit=20_000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    want_esp = emu.STACK + emu.STACK_SIZE - 0x1000
    if esp != want_esp:
        raise CaseFailure(f"stack dirty after return: {esp:#x}, want {want_esp:#x}")
    return eax & 0xFFFFFFFF


if __name__ == "__main__":
    main()