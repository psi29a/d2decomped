# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00555d00 (the bounded slot getter of a stride-8 buffer) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python counted_pair_slot.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00555d00

`FUN_00555d00` (`0x555d00..0x555d14`, 21 bytes) takes the index in EAX, the buffer base in ECX and one dword on the
stack (`ret 4`). It compares the index against that count as signed values: over it the answer is 0; at or under it
the answer is `base + index * 8`, a pointer to the eight-byte entry at that index, computed by LEA so the product
truncates mod 2^32:

    cmp eax,[ebp+8] / jle in_range        ; signed compare
    xor eax,eax                 ; the index was past the count
    ret 4
in_range:
    lea eax,[ecx+rax*8]         ; base + index * 8, low 32 bits
    ret 4

It writes no memory. XrefsTo found no reference and a scan of the initialized data sections for absolute dwords found
no pointer to it (measured 2026-12-09); the neighbour FUN_00555cd0 (`counted_pair_push`, traced earlier on this branch)
fills stride-8 buffers the same way, which is the family this getter reads from, but with no caller nothing proves what
the entries hold.

```sh
cd tools/emu
.venv/bin/python counted_pair_slot.py --exe /path/to/game.exe --mutation-check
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
FUNC = 0x555D00

WATCH_BYTES = 32                     # the buffer, watched for writes; nothing here should touch memory


def pattern(seed):
    """The buffer: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


def run_case(exe, case):
    (base_word, index, count, seed) = case
    machine = emu.Emu(exe)
    buffer_at = machine.alloc(WATCH_BYTES)
    machine.mu.mem_write(buffer_at, pattern(seed))
    eax = machine.call(FUNC, count & 0xFFFFFFFF, ecx=base_word & 0xFFFFFFFF, regs={"EAX": index & 0xFFFFFFFF}, limit=100)
    return {"eax": eax & 0xFFFFFFFF, "buffer": bytes(machine.mu.mem_read(buffer_at, WATCH_BYTES)),
            "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP)}


def as_signed(word):
    """The signed value of a 32-bit word, computed without a binary parse."""
    return word - 0x1_0000_0000 if word & 0x8000_0000 else word


def want(eax_word, index, count, mutation=None):
    """What EAX should hold: base + index*8 (low 32 bits) while the signed index is at or under the count."""
    if mutation == "unbounded":                                     # a model with no bound at all
        return (eax_word + (index & 0xFFFF_FFFF) * 8) & 0xFFFF_FFFF
    in_range = as_signed(index & 0xFFFF_FFFF) <= as_signed(count & 0xFFFF_FFFF)
    if mutation == "unsigned_bound" and (as_signed(index & 0xFFFF_FFFF) < 0) != (as_signed(count & 0xFFFF_FFFF) < 0):
        in_range = not in_range                                      # a model that compares as unsigned
    if mutation == "off_by_one" and index == count:
        in_range = False                                             # a model that lets one entry past the count
    if not in_range:
        return 0
    if mutation == "stride_four":                                   # a model with a four-byte stride
        return (eax_word + (index & 0xFFFF_FFFF) * 4) & 0xFFFF_FFFF
    if mutation == "base_dropped":                                  # a model that forgets the base
        return ((index & 0xFFFF_FFFF) * 8) & 0xFFFF_FFFF
    return (eax_word + (index & 0xFFFF_FFFF) * 8) & 0xFFFF_FFFF


MUTATIONS = ("unbounded", "unsigned_bound", "off_by_one", "stride_four", "base_dropped")


def cases(count, seed):
    """Indices at the bound and around it, both signs of large values, and a count of zero."""
    rng = random.Random(seed)
    fixed = [(0x7000_1000, 3, 4, 1), (0x7000_1000, 4, 4, 2), (0x7000_1000, 5, 4, 3),
             (0x7000_1000, 0x8000_0000, 3, 4), (0x7000_1000, 3, 0x8000_0000, 5),
             (0x7000_1000, 0x7FFF_FFFF, 0x7FFF_FFFE, 6), (0x7000_1000, 0xFFFF_FFFF, 0xFFFF_FFFE, 7)]
    extra = [(rng.choice([0x7000_1000, 0x3000_2000]), rng.getrandbits(32), rng.choice([0, 1, 4, rng.getrandbits(31)]),
              rng.getrandbits(6)) for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000               # ret 4 over the frame and its argument
    for number, case in enumerate(cases_to_run):
        (base_word, index, count, seed) = case
        got = run_case(exe, case)
        problems = []
        want_eax = want(base_word & 0xFFFFFFFF, index, count, mutation)
        if got["eax"] != want_eax:
            problems.append(f"eax=0x{got['eax']:08x} want=0x{want_eax:08x}")
        if got["buffer"] != pattern(seed):                           # this function writes no memory
            problems.append("the buffer changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                          # the caller's EBP, restored by pop ebp
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if problems:
            return f"case {number} base={base_word:#x} index={index & 0xFFFFFFFF:#x} count={count & 0xFFFFFFFF:#x}: " + "; ".join(problems[:2])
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} counted_pair_slot")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()