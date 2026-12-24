# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041c160 (the single-INT3 break stub) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python int3_breakpoint_stub.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041c160

FUN_0041c160 is one byte, `cc`: an INT3 between FUN_0041c140's closing RET at 0x41c15e and
the next function entry at 0x41c170 (Ghidra labels it __break10; game-calls.tsv
records its single caller as a call from FUN_0041caf0). XrefsTo (2026-12-22) confirms that one
call site, 0x41cf3a: the error reporter described in source-error-detail.md pumps MessageBoxA
through the IAT slot [0x6cc464] and switches on its result; when the result is 2 (IDCANCEL) it
calls this stub before pushing 1 and calling FUN_0041c360. The byte after the INT3, at
0x41c161, is a `c3`, so under unicorn with an interrupt hook the call traps once and then
returns to its caller. The oracle counts UC_HOOK_INTR events, traces which code addresses run,
and compares against a one-line model: exactly one trap, the two bytes [0x41c160, 0x41c162),
and every incoming register back out unchanged while a scratch block stays intact.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn import UC_HOOK_CODE, UC_HOOK_INTR
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_ESI)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41C160               # the single INT3; 0x41C161 holds its trailing RET

REG_NAMES = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}


class CaseFailure(Exception):
    pass


def model(incoming, mode=None):
    """The observable contract: one breakpoint trap, every register passed through. `mode` plants a bug."""
    traps = 2 if mode == "two_traps" else 1        # mutant that expects a second break
    eax = (incoming["eax"] ^ 1) if mode == "flip_eax" else incoming["eax"]
    return {"traps": traps, "registers": {**incoming, "eax": eax}}


def check(machine, state, incoming, scratch, want_bytes, mode=None):
    want = model(incoming, mode)
    problems = []
    if state["traps"] != want["traps"]:
        problems.append(f"saw {state['traps']} breakpoint trap(s), expected {want['traps']}")
    if state["codes"] != [ADDR, ADDR + 1]:
        problems.append(f"ran {[hex(a) for a in state['codes']]} in the stub, expected "
                        f"[{ADDR:#x}, {ADDR + 1:#x}]")
    for name, reg in REG_NAMES.items():
        got = machine.mu.reg_read(reg) & 0xFFFFFFFF
        want_value = want["registers"][name] & 0xFFFFFFFF
        if got != want_value:
            problems.append(f"{name} came back {got:#x}, expected {want_value:#x}")
    if machine.read(scratch, len(want_bytes)) != want_bytes:
        problems.append("scratch words changed")
    if problems:
        raise CaseFailure("registers [" + ", ".join(f"{k}={v & 0xFFFFFFFF:#x}"
                          for k, v in incoming.items()) + "]: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261222)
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
    state = {"traps": 0, "codes": []}

    def intr_hook(_mu, vector, *_):                # the INT3 raises vector 3 on x86
        state["traps"] += 1
        assert vector == 3, f"interrupt vector {vector}, expected the breakpoint vector 3"

    machine.mu.hook_add(UC_HOOK_INTR, intr_hook)
    machine.mu.hook_add(UC_HOOK_CODE,
                        lambda _mu, addr, size, *_: state["codes"].append(addr),
                        begin=ADDR, end=ADDR + 1)

    scratch = machine.alloc(8)
    want_bytes = bytes((0x5A | (i * 0x37)) & 0xFF for i in range(8))
    machine.mu.mem_write(scratch, want_bytes)

    fixed = [
        {"eax": 0xDEADBEEF, "ebx": 0x12345678, "ecx": 0x9ABCDEF0,
         "edx": 0x13579BDF, "esi": 0x2468ACE1, "edi": 0xFEDCBA98},
        {"eax": 0, "ebx": 0, "ecx": 0, "edx": 0, "esi": 0, "edi": 0},
        {"eax": 0x80000000, "ebx": 0xFFFFFFFF, "ecx": 0x7FFFFFFF,
         "edx": 1, "esi": 0xFFFFFFFE, "edi": 0xFFFF0000},
    ]

    def run_case(incoming, mode=None):
        # every case starts from a clean observation window
        machine.mu.mem_write(scratch, want_bytes)
        state["traps"] = 0
        state["codes"].clear()
        machine.call(ADDR, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi", "edi")})
        check(machine, state, incoming, scratch, want_bytes, mode)

    for incoming in fixed:
        run_case(incoming)

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        incoming = {name: rng.getrandbits(32) for name in REG_NAMES}
        if rng.random() < 0.25:
            edge = rng.choice(list(incoming))
            incoming[edge] = rng.choice((0, 1, 0x80000000, 0xFFFFFFFF))
        run_case(incoming)
    print("all scenarios ok")

    if args.mutation_check:
        mutants = [
            ("expects a second breakpoint trap", "two_traps"),
            ("expects eax with its low bit flipped", "flip_eax"),
        ]
        for name, mode in mutants:
            try:
                run_case(fixed[0], mode=mode)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()