# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d4d0 (constructs two SBig handles in adjacent slots) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sbig_pair_ctor.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d4d0

FUN_0041d4d0 is a thiscall constructor over two dword slots: with the slot pair in ECX it
calls SBigNew (FUN_00423950, named) twice — first with the pointer itself, then with the
pointer plus 4 — and returns the original pointer in EAX. SBigNew writes a fresh object
pointer into the address it is handed, so after one run *V and *(V+4) hold the two handles.
Both call sites found (FUN_0041d590 twice, FUN_0041d6d0 once, all unnamed) pass stack locals;
those objects are later consumed by FUN_00426070 and FUN_004260a0. The MSVC exception-frame
bookkeeping around the two calls is compiler noise with no observable effect.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D4D0
SBIG_NEW = 0x423950          # SBigNew: writes its allocated object pointer into *stack arg


class CaseFailure(Exception):
    pass


def model(v, mode=None):
    """The observable contract for slot V: (argument sequence, expected marker map, return)."""
    if mode == "swapped":
        seq = [v + 4, v]
    elif mode == "duplicate_first":
        seq = [v, v]
    elif mode == "single_call":
        seq = [v]
    else:
        seq = [v, v + 4]
    return seq


def check(machine, seen, counter, v, prefill, mode=None):
    for slot in (v, v + 4):
        if prefill:
            machine.w32(slot, 0xA5A5A5A5)

    want_seq = model(v, mode)
    seen.clear()
    counter[0] = 0

    got_ret = machine.call(ADDR, regs={"ECX": v})

    problems = []
    if got_ret != (v & 0xFFFFFFFF):
        problems.append(f"eax {got_ret:#x} != slot {v:#x}")
    if seen != want_seq:
        problems.append(f"SBigNew called with {[hex(a) for a in seen]}, expected {[hex(a) for a in want_seq]}")
    if mode != "duplicate_first":      # per-call markers only meaningful without address overlaps
        for i, slot in enumerate(seen):
            got = machine.r32(slot)
            want_marker = 0x21000000 + i + 1
            if got != want_marker:
                problems.append(f"*{slot:#x} is {got:#x}, expected marker {want_marker:#x}")

    if problems:
        raise CaseFailure(f"slots at {v:#x}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261208)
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
    seen, counter = [], [0]

    def new_stub(e):                  # SBigNew stand-in: record the arg, mark *arg uniquely
        counter[0] += 1
        marker = 0x21000000 + counter[0]
        out = e.arg(0)
        seen.append(out)
        e.w32(out, marker)
        return marker

    machine.hook(SBIG_NEW, new_stub, 1)

    def run(v, prefill=False, mode=None):
        check(machine, seen, counter, v, prefill, mode)

    fixed = [machine.alloc(8), machine.alloc(16)]       # distinct slot pairs, one pre-dirtied
    for i, v in enumerate(fixed):
        run(v, prefill=(i == 0))

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        run(machine.alloc(8), prefill=rng.random() < 0.3)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("constructs slot V+4 before slot V", "swapped", fixed[0]),
            ("constructs slot V twice", "duplicate_first", fixed[1]),
            ("constructs only the first slot", "single_call", fixed[0]),
        ]
        for name, mode, v in mutants:
            try:
                run(v, mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught at {v:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()