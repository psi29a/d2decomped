# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e0690 (a thiscall that stores ECX into one global) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python set_72ae24.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e0690

`FUN_004e0690` (`0x4e0690..0x4e0696`, seven bytes) is a thiscall that stores ECX into `DAT_0x72ae24`:

    DAT_0x72ae24 = ECX            ; mov dword ptr [ds:0x72ae24],ecx
    ret                         ; no frame at all, so EBP stays as the caller left it

It takes no argument on the stack and reads nothing else, so EAX comes back holding whatever the caller had in it. Its
three call sites sit in `FUN_0047cef0` (at 0x47cf17, 0x47cf28 and 0x47cf3c), where the word at `[esi+0x124]` picks between
storing 1, storing 0 and storing that word plus one; `FUN_0049d570` runs after them with ECX = 1 or 0.

```sh
cd tools/emu
.venv/bin/python set_72ae24.py --exe /path/to/game.exe --mutation-check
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
FUNC = 0x4E0690

TARGET = 0x72AE24             # the dword this function writes
NEIGHBOURS = 8                # dwords on each side, so a store landing elsewhere is visible
PRIOR = 0x1357_9BDF           # what the target holds before the call; distinct from every stored value


def span_before(seed):
    """The watched memory as words: a pattern with no zero dword, and the target's own word at PRIOR."""
    words = [(((i * 11 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(2 * NEIGHBOURS + 1)]
    words[NEIGHBOURS] = PRIOR
    return words


def span_after(case, mutation=None):
    """What it should hold afterwards, with one planted defect applied to where or what is stored."""
    words = list(span_before(case[2]))
    slot = NEIGHBOURS
    value = case[0] & 0xFFFFFFFF
    if mutation == "store_dropped":                       # the store never happens
        return words
    if mutation == "stores_edx_instead_of_ecx":           # takes the other register's value
        value = case[1] & 0xFFFFFFFF
    elif mutation == "stored_one_dword_later":            # lands on the dword after the target
        slot += 1
    elif mutation == "value_plus_one_stored":
        value = (case[0] + 1) & 0xFFFFFFFF
    words[slot] = value
    return words


def want(case, mutation=None):
    """(EAX, ESP where the function returns), from the case alone."""
    eax = {"eax_set_from_ecx": case[0] & 0xFFFFFFFF,
           "return_value_is_one": 1}.get(mutation, 0)      # emu.call clears EAX; the real function leaves it
    return eax, emu.STACK + emu.STACK_SIZE - 0x1000        # a bare `ret` pops only the caller's frame word


MUTATIONS = ("store_dropped", "stores_edx_instead_of_ecx", "stored_one_dword_later", "value_plus_one_stored",
             "eax_set_from_ecx", "return_value_is_one")


def cases(count, seed):
    """Zero and the values beside it, a high bit set, ECX equal to EDX as well as apart."""
    rng = random.Random(seed)
    fixed = [(0, 0, 1), (0, 1, 2), (1, 0, 3), (1, 1, 4), (-1, -1, 5), (0x8000_0000, 1, 6),
             (0xFFFF_FFFF, 0x7FFF_FFFF, 7), (2, 3, 8), (3, 2, 9)]
    extra = [(rng.choice([0, 1, 2, -1, rng.getrandbits(32)]),
              rng.choice([0, 1, 2, -1, rng.getrandbits(32)]), rng.getrandbits(8))
             for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    for number, case in enumerate(cases_to_run):
        machine = emu.Emu(str(exe))
        start = TARGET - 4 * NEIGHBOURS                  # the span starts at the target's leading guard
        before = span_before(case[2])
        for index, word in enumerate(before):
            machine.w32(start + 4 * index, word)
        machine.call(FUNC, ecx=case[0] & 0xFFFFFFFF, edx=case[1] & 0xFFFFFFFF, limit=100)   # EAX is read from the register below
        want_eax, want_esp = want(case, mutation)
        problems = []
        after = [machine.r32(start + 4 * index) for index in range(len(before))]
        if after != span_after(case, mutation):
            for index, expected in enumerate(span_after(case, mutation)):
                if after[index] != expected:
                    problems.append(f"[{start + 4 * index:#x}]=0x{after[index]:08x} want=0x{expected:08x}")
                    break
        got_eax = machine.mu.reg_read(U.UC_X86_REG_EAX) & 0xFFFFFFFF
        if got_eax != want_eax:
            problems.append(f"eax=0x{got_eax:08x} want=0x{want_eax:08x}")
        got_esp = machine.mu.reg_read(U.UC_X86_REG_ESP)
        if got_esp != want_esp:
            problems.append(f"esp=0x{got_esp:08x} want=0x{want_esp:08x}")
        if machine.mu.reg_read(U.UC_X86_REG_EBP) != 0:     # no frame in this function, so EBP stays cleared
            problems.append(f"ebp=0x{machine.mu.reg_read(U.UC_X86_REG_EBP):08x} want=00000000")
        if problems:
            return (f"case {number} ecx={case[0] & 0xFFFFFFFF:#010x} edx={case[1] & 0xFFFFFFFF:#010x}: "
                    + "; ".join(problems[:3]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=16)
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} set_72ae24")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()