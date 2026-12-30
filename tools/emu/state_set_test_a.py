# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0063a360 (state_set_test_a) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_set_test_a.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0063a360

FUN_0063a360 is stdcall with one stack argument (RET 4). It loads the pointer
at [DAT_00744304] + 0xe4 into EBX and the stack argument into EAX, then calls
state_words_intersect (FUN_0063a130) and returns its result.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x63A360
INTERSECT = 0x63A130
DAT_TABLES = 0x744304
LIMIT = 1000


class Rig:
    def __init__(self, machine, answer):
        self.reset(answer)
        machine.hook(INTERSECT, self.on_intersect, 0)

    def reset(self, answer):
        self.answer = answer
        self.log = []

    def on_intersect(self, e):
        self.log.append((e.mu.reg_read(UC_X86_REG_EAX), e.mu.reg_read(UC_X86_REG_EBX)))
        return self.answer & 0xFFFFFFFF


def predict(case):
    return case["answer"] & 0xFFFFFFFF, [(case["arg"], case["mask_ptr"])]


MUTATIONS = {
    "args_swapped": "passes mask_ptr in EAX and arg in EBX",
    "wrong_offset": "reads [table+0xe0] instead of [table+0xe4]",
    "returns_zero": "always returns 0 instead of intersect result",
    "returns_inverted": "inverts the return value",
    "skips_call": "does not call state_words_intersect",
}


def mutated_predict(name, case):
    ans = case["answer"] & 0xFFFFFFFF
    if name == "args_swapped":
        return ans, [(case["mask_ptr"], case["arg"])]
    if name == "wrong_offset":
        return ans, [(case["arg"], case["decoy_ptr"])]
    if name == "returns_zero":
        return 0, [(case["arg"], case["mask_ptr"])]
    if name == "returns_inverted":
        return (0 if ans else 1), [(case["arg"], case["mask_ptr"])]
    return ans, []


FIXED_CASES = [
    {"arg": 0x1111, "mask_ptr": 0x2222, "decoy_ptr": 0x3333, "answer": 1},
    {"arg": 0x4444, "mask_ptr": 0x5555, "decoy_ptr": 0x6666, "answer": 0},
]


def make_case(rng):
    return {
        "arg": rng.randrange(0x1000, 0x20000, 4),
        "mask_ptr": rng.randrange(0x1000, 0x20000, 4),
        "decoy_ptr": rng.randrange(0x1000, 0x20000, 4),
        "answer": rng.choice([0, 1]),
    }


def run_case(machine, case):
    tbl = machine.alloc(0x100)
    machine.w32(tbl + 0xE0, case["decoy_ptr"])
    machine.w32(tbl + 0xE4, case["mask_ptr"])
    machine.w32(DAT_TABLES, tbl)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["answer"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["answer"])
    ret = machine.call(FUNC, case["arg"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return ret, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x63A360)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        got = run_case(machine, case)
        want = predict(case)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                if run_case(machine, case) != mutated_predict(name, case):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
