# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004f5180 (the getter for the word DAT_0x72da7c) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python video_aspect_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004f5180

`FUN_004f5180` (`0x4f5180..0x4f5186`, six bytes) is two instructions and no frame:

    mov eax,[ds:0x72da7c]
    ret

It returns that word in EAX and writes nothing. Its only caller is `FUN_004f9cc0` (Src/Src/D2WinMain.cpp), which tests
the result against zero at 0x4f9e05 and takes two different paths on the two answers. The only instruction in the binary
that touches this word besides this getter is `video_aspect_free` (`FUN_004f5280`, frontier-ring.md:237), which stores 0;
its meaning beyond that was not traced here.

```sh
cd tools/emu
.venv/bin/python video_aspect_get.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F5180

TARGET = 0x72DA7C              # the word this function returns
NEIGHBOURS = 4                 # dwords on each side, so a store or a read beside it is visible


def block(seed):
    """The watched span beforehand: a pattern with no zero dword in it."""
    return bytes((((i * 17 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range((2 * NEIGHBOURS + 1) * 4))


def want(value, edx, mutation=None):
    """What EAX should be after the call, from the case alone."""
    if mutation == "always_zero":
        return 0
    if mutation == "low_word_only":                     # only the low half of the word
        return value & 0xFFFF
    if mutation == "reads_one_dword_later":             # the neighbour after it instead of the target
        return (edx + 1) & 0xFFFFFFFF
    if mutation == "returns_edx_instead":
        return edx & 0xFFFFFFFF
    return value & 0xFFFFFFFF


MUTATIONS = ("always_zero", "low_word_only", "reads_one_dword_later", "returns_edx_instead")


def cases(count, seed):
    """Zero and one on the boundary of the test its caller makes, plus words with their high halves set."""
    fixed = [(0, 1), (1, 0), (2, 3), (-1, -2), (0x8000_0000, 1), (0x7FFF_FFFF, 0xFFFF_FFFE), (0xDEADBEEF, 0x12345678)]
    import random
    rng = random.Random(seed)
    extra = [(rng.choice([0, 1, -1, rng.getrandbits(32)]), rng.getrandbits(32)) for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    for number, (value, edx) in enumerate(cases_to_run):
        machine = emu.Emu(str(exe))
        start = TARGET - 4 * NEIGHBOURS
        fill = bytearray(block(number & 0xFF))
        fill[NEIGHBOURS * 4:NEIGHBOURS * 4 + 4] = (value & 0xFFFFFFFF).to_bytes(4, "little")
        if mutation == "reads_one_dword_later":           # give the neighbour after it its own distinct value
            fill[(NEIGHBOURS + 1) * 4:(NEIGHBOURS + 1) * 4 + 4] = ((value + 1) & 0xFFFFFFFF).to_bytes(4, "little")
        machine.mu.mem_write(start, bytes(fill))
        installed = bytes(fill)
        eax = machine.call(FUNC, ecx=0, edx=edx & 0xFFFFFFFF, regs={"EBP": 0x5A5A_5A5A}, limit=100)
        want_eax = want(value, edx, mutation)
        problems = []
        if (eax & 0xFFFFFFFF) != want_eax:
            problems.append(f"eax=0x{eax & 0xFFFFFFFF:08x} want=0x{want_eax:08x}")
        after = machine.read(start, len(installed))       # a pure getter writes nothing anywhere in the span
        if after != installed:
            for index in range(0, len(installed), 4):
                if machine.r32(start + index) != int.from_bytes(installed[index:index + 4], "little"):
                    problems.append(f"[{start + index:#x}] changed")
                    break
        if machine.mu.reg_read(U.UC_X86_REG_EBP) != 0x5A5A_5A5A:   # no frame here, so EBP comes back as given
            problems.append(f"ebp=0x{machine.mu.reg_read(U.UC_X86_REG_EBP):08x} want=0x5a5a5a5a")
        got_esp = machine.mu.reg_read(U.UC_X86_REG_ESP)
        expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000         # a bare `ret` pops only the frame word
        if got_esp != expected_esp:
            problems.append(f"esp=0x{got_esp:08x} want=0x{expected_esp:08x}")
        if problems:
            return f"case {number} word={value & 0xFFFFFFFF:#010x}: " + "; ".join(problems[:3])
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
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} video_aspect_get")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()