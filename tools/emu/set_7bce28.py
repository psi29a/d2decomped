# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a6e0 (one instruction that raises DAT_007bce28) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python set_7bce28.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a6e0

`FUN_0048a6e0` (0x48a6e0..0x48a6ea) is eleven bytes and two instructions: `mov DWORD PTR ds:0x7bce28, 1` then
`ret`. It takes no argument, reads nothing else and touches one global.

```sh
cd tools/emu
.venv/bin/python set_7bce28.py --exe /path/to/game.exe --mutation-check
```

Neither a call site nor an absolute pointer to this address exists in the image (both measured 2026-12-09), so
what is checked here is only the store itself and that nothing beside it moves. Its mirror `clear_7bce28`
(`FUN_0048a6f0`) writes 0 and has three call sites in 0x4b8xxx; the word is read once, at 0x48fb3c, where a
handler picks between two hover-text positions.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48A6E0

FLAG = 0x7BCE28                 # the dword this function raises to 1
NEIGHBOURS = (0x7BCE20, 0x7BCE2C)   # words around it, watched for collateral writes
SENTINEL = 0xA5A5_BBBB          # what each watched word holds before the call


class CaseFailure(Exception):
    pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=6)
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

    machine = emu.Emu(str(exe))

    def run(mutation=None):
        for addr in (FLAG,) + NEIGHBOURS:
            machine.w32(addr, SENTINEL)
        try:
            machine.call(FUNC, limit=64)
        except emu.UcError as err:
            raise CaseFailure(f"faulted: {err}") from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("did not return")
        got_flag = machine.r32(FLAG)
        neighbours = tuple(machine.r32(addr) for addr in NEIGHBOURS)
        want_flag = 1
        if mutation == "store_zero":                      # what clear_7bce28 writes instead
            want_flag = 0
        elif mutation == "no_store":
            want_flag = SENTINEL
        elif mutation == "negative_one":
            want_flag = -1 & 0xFFFFFFFF
        got = {"flag": got_flag, "neighbours": neighbours}
        want = {"flag": want_flag, "neighbours": (SENTINEL,) * len(NEIGHBOURS)}
        problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
        if problems:
            raise CaseFailure(f"mutation {mutation or 'none'}: " + "; ".join(problems))
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} set_7bce28")

    if args.mutation_check:
        for name, mutation in (("leaves the word alone", "no_store"),
                               ("writes 0 instead of 1", "store_zero"),
                               ("writes -1 instead of 1", "negative_one")):
            try:
                run(mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()