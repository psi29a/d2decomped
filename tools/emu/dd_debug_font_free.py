# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005125b0 (dd_debug_font_free) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python dd_debug_font_free.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005125b0

FUN_005125b0 releases the debug font block. DAT_0x8815ac holds a
0x3000-byte block allocated at 0x5124e0 (debug allocator FUN_0040b380,
".\\Src\\ddDebugFont.cpp" line 0x3a) and read by the debug-font glyph walk
at 0x512627. When DAT_0x8815ac is nonzero: debug free ECX=DAT_0x8815ac,
EDX=0x6de1d0 (".\\Src\\ddDebugFont.cpp"), stack line 0x5d, flag 0; then
DAT_0x8815ac = 0. When it is zero: nothing happens and the global stays
zero. Plain `ret`, return value unused. Only caller FUN_00511b80 (the
DirectDraw driver slot +0x08 shutdown) at 0x511c0b (XrefsTo, measured
2026-12-04).

The oracle sets DAT_0x8815ac to a fake block with sentinel bytes and
preloads a sentinel around the global, hooks FUN_0040b3c0 to record the
debug-free arguments, and requires: EIP at RET_MAGIC, the recorded calls
and DAT_0x8815ac exactly as an input-only model says, plus the sentinel
block and neighbouring globals unmodified. `--mutation-check` plants one
defect at a time in the expectations and requires each of them to be
caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5125B0
GLOBAL_PTR = 0x8815AC          # the block pointer, stored zero by the function
DEBUG_FREE = 0x40B3C0          # FUN_0040b3c0(ptr ECX, file EDX, line, flag)
FILE_ADDR = 0x6DE1D0           # ".\Src\ddDebugFont.cpp"
LINE = 0x5D                    # the line passed on the stack
GUARD = 32                     # sentinel bytes around the fake block and the global


def initial_bytes(seed):
    """Deterministic filler for the fake block."""
    return bytes((seed * 7 + i) % 256 for i in range(0x40))


def model(gate, mutation):
    """Expectations from the inputs only: gate is DAT_0x8815ac before the call.

    Returns (frees, new_global): frees is the list of recorded debug-free
    argument tuples; new_global is the expected final value of DAT_0x8815ac.
    """
    frees = [(gate, FILE_ADDR, LINE, 0)] if gate != 0 else []
    new_global = 0
    if mutation == "free_when_null":
        # bug: frees even when the gate is zero
        frees = [(gate or 1, FILE_ADDR, LINE, 0)]
    elif mutation == "never_frees":
        frees = []
    elif mutation == "wrong_line":
        frees = [(gate, FILE_ADDR, LINE + 1, 0)] if gate != 0 else []
    elif mutation == "no_clear":
        new_global = gate
    return frees, new_global


def fixed_gates():
    # Zero and nonzero gates on both sides of the sign bit, plus all-one.
    return [0, 1, 2, 0x80000000, 0xFFFFFFFF]


def random_gates(rng, n):
    gates = []
    for _ in range(n):
        if rng.random() < 0.5:
            gates.append(0)                     # reach the no-write branch
        else:
            gates.append(rng.randint(1, 0x7FFFFFFE))
    return gates


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    def run_case(ptr_value, seed):
        machine = emu.Emu(str(exe))
        frees = []
        guard = b"\xab" * GUARD
        payload = initial_bytes(seed)
        block = machine.alloc(GUARD + len(payload) + GUARD)   # opaque stand-in block
        machine.mu.mem_write(block, guard + payload + guard)

        def debug_free(current):
            frees.append((current.mu.reg_read(emu.UC_X86_REG_ECX),
                          current.mu.reg_read(emu.UC_X86_REG_EDX),
                          current.arg(0), current.arg(1)))
            return 1

        # snapshot the global and its two neighbouring dwords before the call
        pre = machine.read(GLOBAL_PTR - 4, 12)
        machine.w32(GLOBAL_PTR, ptr_value)
        machine.hook(DEBUG_FREE, debug_free, 2)
        machine.call(ADDR, limit=10_000)
        post = machine.read(GLOBAL_PTR - 4, 12)
        got = {
            "eip": machine.mu.reg_read(emu.UC_X86_REG_EIP),
            "frees": frees,
            "window_pre": pre,
            "window_post": post,
            "block": machine.read(block, GUARD + len(payload) + GUARD),
        }
        return got

    failures = 0

    def check(ptr_value, seed, mutation):
        nonlocal failures
        got = run_case(ptr_value, seed)
        want_frees, want_global = model(ptr_value, mutation)
        expected_block = (b"\xab" * GUARD + initial_bytes(seed)
                          + b"\xab" * GUARD)
        pre = got["window_pre"]
        # window layout: [left dword][global][right dword]; only the middle
        # one may change, to want_global; both neighbours stay as they were.
        want_post = (pre[0:4] + want_global.to_bytes(4, "little") + pre[8:12])
        problems = []
        if got["eip"] != emu.RET_MAGIC:
            problems.append(f"EIP {got['eip']:#x} != RET_MAGIC")
        if len(got["frees"]) != len(want_frees):
            problems.append(f"frees got={got['frees']} want={want_frees}")
        else:
            for index, (g, w) in enumerate(zip(got["frees"], want_frees)):
                if g != w:
                    problems.append(f"free[{index}] got={g} want={w}")
        if got["window_post"] != want_post:
            problems.append(
                f"window got={got['window_post'].hex()} want={want_post.hex()}")
        if got["block"] != expected_block:
            problems.append("block memory changed (debug free must not write it)")
        return problems

    fixed = [(value, seed) for value in fixed_gates()
             for seed in (0, 1)]                       # each gate twice
    rng = random.Random(args.seed)
    cases = list(fixed) + [
        (random_gates(rng, 1)[0], rng.randrange(1 << 30))
        for _ in range(max(0, args.count - len(fixed)))
    ]
    for number, (gate, seed) in enumerate(cases):
        problems = check(gate, seed, None)
        if problems:
            failures += 1
            print(f"case {number} gate={gate:#x}: " + "; ".join(problems))
    if failures:
        raise SystemExit(f"FAIL: {failures} of {len(cases)} cases")
    print(f"ok: {len(cases)} cases of FUN_005125b0 (dd_debug_font_free)")

    if args.mutation_check:
        for mutation in ("free_when_null", "never_frees", "wrong_line", "no_clear"):
            caught = False
            for number, (gate, seed) in enumerate(cases):
                problems = check(gate, seed, mutation)
                if problems:
                    print(f"caught {mutation}: case {number} gate={gate:#x}: {problems[0]}")
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")


if __name__ == "__main__":
    main()