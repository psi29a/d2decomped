# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004df770 (a thiscall equality test against one object field) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python object_field_four_equality.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004df770

`FUN_004df770` (`0x4df770..0x4df782`, 18 bytes with its `int3` padding after it) is a thiscall that takes one stack
dword (`ret 4`) and returns 1 or 0 in EAX:

    edx = [ECX+4]                 ; the object's field, read as a dword
    return EDX == arg             ; sete al; ECX itself is not stored anywhere

Nothing else runs: no write to the object, no write to the stack argument, and `pop ebp` puts EBP back where the caller
left it. XrefsTo found no reference to this code, with no absolute pointer either (measured 2026-12-09), so what that
field and the argument would have been in real use is unknown; the comparison is what this oracle measures.

```sh
cd tools/emu
.venv/bin/python object_field_four_equality.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DF770

FIELD_OFFSET = 4                 # the dword this function reads from its object
OBJ_BYTES = 32                   # how much of the fake object is watched
GUARD = 0x20                     # guards around it, so a store into either would show up
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000   # where ret 4 over the frame and its argument leaves ESP


def block(seed):
    """A fill with no zero word in it, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(OBJ_BYTES + 2 * GUARD))


def installed_block(seed, field_word):
    """The object a case puts in ECX: the pattern with one dword replaced by the field value."""
    fill = bytearray(block(seed))
    for index in range(GUARD + FIELD_OFFSET, GUARD + FIELD_OFFSET + 4):
        fill[index] = (field_word >> (8 * (index - GUARD - FIELD_OFFSET))) & 0xFF
    return bytes(fill)


def want(field_word, arg, mutation=None):
    """What the function should return, from the case alone."""
    if mutation == "field_read_from_object_head":       # takes the dword before the one it uses
        value = ((field_word ^ 0x5A5A_0000) & 0xFFFFFFFF)
    elif mutation == "field_read_one_offset_over":      # reads the field beside it
        value = (field_word + 1) & 0xFFFFFFFF
    else:
        value = field_word & 0xFFFFFFFF
    if mutation == "field_read_as_a_word":              # only the low half of that dword
        value &= 0xFFFF
    hit = value == (arg & 0xFFFFFFFF)
    if mutation == "comparison_inverted":
        hit = not hit
    elif mutation in ("always_one", "always_zero"):
        hit = mutation == "always_one"
    return int(hit)


MUTATIONS = ("field_read_from_object_head", "field_read_one_offset_over", "field_read_as_a_word",
             "comparison_inverted", "always_one", "always_zero")


def cases(count, seed):
    """Equal on both sides, one apart, apart in the high half only, and random pairs."""
    rng = random.Random(seed)
    fixed = [(0x0000_0000, 0), (0xFFFF_FFFF, -1), (0x8000_0000, 0x8000_0000), (0x7FFF_FFFF, 0x8000_0000),
             (0x0000_1234, 0x0000_ABCD), (0x0001_2345, 0x0001_2346), (0xABCD_EF01, 0x8765_DCBA),
             (0x0000_F0F1, 0xF0F1_0000)]
    extra = [(rng.getrandbits(32), rng.choice([0, 1, -1, rng.getrandbits(32)]))
             for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    for number, (field_word, arg) in enumerate(cases_to_run):
        machine = emu.Emu(str(exe))
        obj = machine.alloc(OBJ_BYTES + 2 * GUARD)
        installed = installed_block(number & 0xFF, field_word)
        machine.mu.mem_write(obj, installed)
        eax = machine.call(FUNC, arg & 0xFFFFFFFF, ecx=obj + GUARD, limit=1000)   # ECX sees the field at its own +4
        got_return = eax & 0xFFFFFFFF
        expected = want(field_word, arg, mutation)
        problems = []
        if got_return != expected:
            problems.append(f"eax={got_return:08x} want={expected:x}")
        after = machine.read(obj, OBJ_BYTES + 2 * GUARD)     # nothing in the object may change
        if after != installed:
            for index in range(len(installed)):
                if after[index] != installed[index]:
                    problems.append(f"object changed at +0x{index:x}")
                    break
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != SP_INIT:                                 # ret 4 over the frame and its argument
            problems.append(f"esp={esp:08x} want={SP_INIT:08x}")
        if machine.mu.reg_read(UC_X86_REG_EBP) != 0:      # emu.call clears EBP, and pop ebp restores that
            problems.append(f"ebp={machine.mu.reg_read(UC_X86_REG_EBP):08x} want=00000000")
        if problems:
            return f"case {number} field={field_word & 0xFFFFFFFF:#010x} arg={arg & 0xFFFFFFFF:#010x}: " + "; ".join(problems)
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} object_field_four_equality")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()