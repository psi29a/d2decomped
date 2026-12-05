# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0064eed0 (grid_stamp_pair_relay) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python grid_stamp_pair_relay.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0064eed0

FUN_0064eed0 is a five-slot relay (ret 0x18) called only by FUN_00650aa0
(unnamed). Disasm: with ECX != 0 it calls grid_clear_shape_bits (0x64eba0,
traced) forwarding (ECX, EDX, s1, s5, s6); then it always calls
grid_set_shape_bits (0x64ea00, traced) with the last five stack slots in
order. The return value is the set call's EAX with its low word zeroed
(XOR AX,AX after the call). Sole caller FUN_00650aa0 measured 2026-12-05.
The oracle hooks both callees so the forwarded registers and slots are
observed directly and the set return value is fully controlled.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x64EED0
CLEAR = 0x64EBA0
SET = 0x64EA00

MASK32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def make_state():
    state = {"clear": [], "set": [], "set_ret": 0x1234ABCD}

    def clear_stub(e):
        regs = (e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX))
        state["clear"].append((regs, [e.arg(i) & MASK32 for i in range(5)]))
        return 0x11111111

    def set_stub(e):
        state["set"].append([e.arg(i) & MASK32 for i in range(5)])
        return state["set_ret"]

    return state, clear_stub, set_stub


def check_one(machine, state, ecx, edx, slots):
    """Call once and verify the recorded forwarding; returns the function's result."""
    s = [v & MASK32 for v in slots]                   # compare in unsigned space on both sides
    state["clear"].clear()
    state["set"].clear()

    got_ret = machine.call(ADDR, *s, ecx=ecx & MASK32, edx=edx & MASK32) & MASK32

    want_set = [[s[1], s[2], s[3], s[4], s[5]]]       # the last five slots, in order
    if state["set"] != want_set:
        raise CaseFailure(f"set args {state['set']}, model says {want_set}")

    want_clear = []
    if ecx & MASK32 != 0:                             # ECX and EDX go as arguments too
        want_clear = [[ecx & MASK32, edx & MASK32, s[0], s[4], s[5]]]
    got_clear = [args for _, args in state["clear"]]
    if got_clear != want_clear:
        raise CaseFailure(f"clear calls {got_clear}, model says {want_clear}")

    want_ret = state["set_ret"] & 0xFFFF0000          # XOR AX,AX keeps the high word only
    if got_ret != (want_ret & MASK32):
        raise CaseFailure(f"returned {got_ret:#x}, model says {want_ret:#x}")
    return got_ret


def mutated_check(machine, state, name, ecx, edx, slots):
    """One bent-expectation run against the real function; a description when caught."""
    s = [v & MASK32 for v in slots]
    state["clear"].clear()
    state["set"].clear()
    got_ret = machine.call(ADDR, *s, ecx=ecx & MASK32, edx=edx & MASK32) & MASK32

    if name == "guard_ignored":                       # clear would run even for null ECX
        want_clear_len = 1
    else:
        want_clear_len = 1 if (ecx & MASK32) != 0 else 0
    got_len = len(state["clear"])
    if got_len != want_clear_len:
        return f"clear ran {got_len} time(s), bent model says {want_clear_len}"

    if name == "slot_order_swapped":                  # s1 and s2 swapped for set
        want_set = [[s[1], s[0], s[2], s[3], s[4]]]
    else:
        want_set = [[s[1], s[2], s[3], s[4], s[5]]]
    if state["set"] != want_set:
        return f"set args {state['set']}, bent model says {want_set}"

    if name == "low_word_kept":                       # EAX's low word would survive the relay
        want_ret = state["set_ret"] & MASK32
        if got_ret != (want_ret & MASK32):
            return f"returned {got_ret:#x}, bent model keeps {want_ret:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    state, clear_stub, set_stub = make_state()
    machine.hook(CLEAR, clear_stub, 5)
    machine.hook(SET, set_stub, 5)

    fixed = [
        (0x2000, 7, [1, 2, 3, 4, 5, 6]),              # guard passes
        (0, 7, [1, 2, 3, 4, 5, 6]),                   # null ECX: clear skipped
    ]
    for ecx, edx, slots in fixed:
        check_one(machine, state, ecx, edx, slots)
    print("fixed scenarios ok")

    rng = random.Random(args.seed)
    cases = list(range(len(fixed)))
    while len(cases) < args.count:
        ecx = rng.choice([0, rng.randrange(1, 0x8000000)])
        edx = rng.randrange(-(1 << 31), 1 << 31)
        slots = [rng.getrandbits(32) - (1 << 32) if rng.random() < 0.5 else rng.getrandbits(32) for _ in range(6)]
        check_one(machine, state, ecx, edx, slots)
        cases.append(len(cases))
    print("random scenarios ok")

    if args.mutation_check:
        # inputs chosen so each bent expectation diverges from the real behaviour
        mutants = [
            ("guard_ignored", 0, 7, [1, 2, 3, 4, 5, 6]),          # real code skips clear
            ("slot_order_swapped", 0x2000, 7, [1, 2, 3, 4, 5, 6]),
        ]
        state["set_ret"] = 0x1234ABCD                            # low word nonzero -> mask visible
        mutants.append(("low_word_kept", 0x2000, 7, [1, 2, 3, 4, 5, 6]))
        for name, ecx, edx, slots in mutants:
            note = mutated_check(machine, state, name, ecx, edx, slots)
            if not note:
                raise CaseFailure(f"mutant {name} was not caught")
            print(f"mutant {name}: caught — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()