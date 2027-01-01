# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004892f0 (inv_cels_free_b) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_cels_free_b.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004892f0

FUN_004892f0 takes no arguments and returns through a plain RET. It releases up to
four DC6 slots through FUN_00478a00 (the release helper, which takes the pointer
in ECX), in the order 0x7bcb04, 0x7bcc24, 0x7bcc28 and, only when is_expansion
(FUN_0044dcc0, which reads DAT_007a04f4) answers non-zero, 0x7bcc38. A zero slot
is skipped without a call, and a released slot is zeroed. With the gate clear the
gated slot keeps its value: neither released nor zeroed.

The oracle writes the four slots and DAT_007a04f4, hooks FUN_00478a00 to log the
ECX value it is handed, calls the function and reads the four slots back. The
observables are the logged pointer sequence and the slot values after the call.
The real is_expansion runs, fed through DAT_007a04f4.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4892F0                # inv_cels_free_b itself
FREE = 0x478A00                # release helper: hooked, logs the ECX pointer
EXPANSION = 0x7A04F4           # DAT_007a04f4, read by is_expansion (FUN_0044dcc0)
PTRS = (0x7BCB04, 0x7BCC24, 0x7BCC28, 0x7BCC38)   # the DC6 slots, in release order
GATED = 3                      # the slot behind the expansion gate
BLOCK = 0x10
LIMIT = 2000


class Rig:
    """The free hook and its log, installed once per emulator."""

    def __init__(self, machine):
        self.log = []
        machine.hook(FREE, self.on_free, 0)

    def reset(self):
        """Clear the log before one run."""
        self.log = []

    def on_free(self, e):
        self.log.append(e.mu.reg_read(UC_X86_REG_ECX))
        return 0


def build_case(machine, case):
    """Write the four slots and the expansion flag; record the real addresses."""
    case["ptrs"] = []
    for want in case["slots"]:
        if want:
            block = machine.alloc(BLOCK)
            machine.mu.mem_write(block, bytes(BLOCK))
            case["ptrs"].append(block)
        else:
            case["ptrs"].append(0)
    for address, pointer in zip(PTRS, case["ptrs"]):
        machine.w32(address, pointer)
    machine.w32(EXPANSION, case["exp"])


def predict(case):
    """The expected (log, slots after), from inputs only."""
    ptrs = case["ptrs"]
    log = [pointer for pointer in ptrs[:GATED] if pointer]
    if case["exp"] and ptrs[GATED]:
        log.append(ptrs[GATED])
    after = [0, 0, 0, 0 if case["exp"] else ptrs[GATED]]
    return log, after


def mutated_predict(name, case):
    """What a bent model would log; each bend must diverge somewhere."""
    ptrs = case["ptrs"]
    log = [pointer for pointer in ptrs[:GATED] if pointer]
    if case["exp"] and ptrs[GATED]:
        log.append(ptrs[GATED])
    after = [0, 0, 0, 0 if case["exp"] else ptrs[GATED]]
    if name == "null_ptr_freed":
        return list(ptrs), [0, 0, 0, 0]
    if name == "slots_not_cleared":
        return log, list(ptrs)
    if name == "expansion_gate_ignored":
        log = [pointer for pointer in ptrs[:GATED] if pointer]
        if ptrs[GATED]:
            log = log + [ptrs[GATED]]
            after = [0, 0, 0, 0]
        return log, after
    if name == "expansion_gate_inverted":
        if not case["exp"] and ptrs[GATED]:
            log = log + [ptrs[GATED]]
            after = [0, 0, 0, 0]
        elif case["exp"] and ptrs[GATED]:
            log = log[:-1]
            after = [0, 0, 0, ptrs[GATED]]
        return log, after
    if name == "free_order_swapped":
        swapped = list(ptrs[:GATED])
        swapped[0], swapped[1] = swapped[1], swapped[0]
        out = [pointer for pointer in swapped if pointer]
        if case["exp"] and ptrs[GATED]:
            out.append(ptrs[GATED])
        return out, after
    if name == "gated_zeroed_when_gate_clear":
        return log, [0, 0, 0, 0]
    raise KeyError(name)


MUTATIONS = {
    "null_ptr_freed": "zero slots are handed to the release helper anyway",
    "slots_not_cleared": "released slots keep their pointers instead of being zeroed",
    "expansion_gate_ignored": "the gated slot is released without consulting is_expansion",
    "expansion_gate_inverted": "the gated slot is released only when is_expansion is clear",
    "free_order_swapped": "the first two slots are released in the wrong order",
    "gated_zeroed_when_gate_clear": "the gated slot is zeroed even when is_expansion is clear",
}


def make_case(rng):
    return {"slots": [rng.choice([0, 0, 1, 1, 1]) for _ in range(4)],
            "exp": rng.choice([0, 1])}


FIXED_CASES = [
    {"slots": [0, 0, 0, 0], "exp": 1},
    {"slots": [1, 1, 1, 1], "exp": 1},
    {"slots": [1, 0, 1, 0], "exp": 0},
    {"slots": [0, 1, 0, 1], "exp": 0},
    {"slots": [1, 1, 0, 1], "exp": 1},
]


def slots_after(machine):
    return [machine.r32(address) for address in PTRS]


def check_case(machine, rig, case):
    build_case(machine, case)
    want_log, want_after = predict(case)
    rig.reset()
    machine.call(FUNC, limit=LIMIT, require_return=True)
    got_log = list(rig.log)
    got_after = slots_after(machine)
    if got_log != want_log or got_after != want_after:
        raise SystemExit(f"case {case}: log {got_log}, slots {got_after}; "
                         f"the model says {want_log}, {want_after}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent_log, bent_after = mutated_predict(name, case)
    rig.reset()
    machine.call(FUNC, limit=LIMIT, require_return=True)
    got_log = list(rig.log)
    got_after = slots_after(machine)
    if got_log == bent_log and got_after == bent_after:
        return None
    return (f"the real run logged {got_log} and left {got_after}, "
            f"the bent model says {bent_log}, {bent_after}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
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
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} inv_cels_free_b")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()