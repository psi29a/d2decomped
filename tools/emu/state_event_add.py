# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c7c40 (state_event_add) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_event_add.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c7c40

FUN_004c7c40 is stdcall with five stack arguments (RET 0x14). It uses the third
argument as an unsigned index into the two-entry table at DAT_00727db4. When the
index is above 1 or the table entry is 0 it returns 0 without calling anything;
otherwise it forwards to unit_event_add (FUN_004dc110) with the looked-up entry
in place of the index and returns its result.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C7C40
UNIT_EVENT_ADD = 0x4DC110
EVENT_TABLE = 0x727DB4
LIMIT = 1000


class Rig:
    def __init__(self, machine, answer):
        self.reset(answer)
        machine.hook(UNIT_EVENT_ADD, self.on_event_add, 5)

    def reset(self, answer):
        self.log = []
        self.answer = answer

    def on_event_add(self, e):
        self.log.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3), e.arg(4)))
        return self.answer


def predict(case):
    idx = case["idx"]
    if idx > 1:
        return 0, []
    ev = case["table"][idx]
    if ev == 0:
        return 0, []
    return case["answer"] & 0xFFFFFFFF, [(case["a0"], case["a1"], ev, case["a3"], case["a4"])]


MUTATIONS = {
    "index_gate_allows_2": "table index 2 is accepted instead of returning 0",
    "zero_entry_not_gated": "a zero table entry still calls unit_event_add",
    "table_entries_swapped": "indices 0 and 1 read the opposite table slot",
    "skip_returns_one": "rejected calls return 1 instead of 0",
    "tail_args_swapped": "the last two arguments are swapped in the forwarded call",
}


def mutated_predict(name, case):
    idx = case["idx"]
    table = list(case["table"])
    if name == "table_entries_swapped":
        table[0], table[1] = table[1], table[0]
    limit = 2 if name == "index_gate_allows_2" else 1
    if idx > limit:
        return (1 if name == "skip_returns_one" else 0), []
    ev = table[idx] if idx < len(table) else 0x55
    if ev == 0 and name != "zero_entry_not_gated":
        return (1 if name == "skip_returns_one" else 0), []
    a3, a4 = case["a3"], case["a4"]
    if name == "tail_args_swapped":
        a3, a4 = a4, a3
    return case["answer"] & 0xFFFFFFFF, [(case["a0"], case["a1"], ev, a3, a4)]


FIXED_CASES = [
    {"a0": 0x101, "a1": 0x202, "idx": 0, "a3": 0x303, "a4": 0x404, "table": [0x11, 0x22, 0x33], "answer": 0x99},
    {"a0": 0x101, "a1": 0x202, "idx": 1, "a3": 0x303, "a4": 0x404, "table": [0x11, 0x22, 0x33], "answer": 0x77},
    {"a0": 0x101, "a1": 0x202, "idx": 2, "a3": 0x303, "a4": 0x404, "table": [0x11, 0x22, 0x33], "answer": 0x88},
    {"a0": 0x101, "a1": 0x202, "idx": 0, "a3": 0x303, "a4": 0x404, "table": [0, 0x22, 0x33], "answer": 0x66},
    {"a0": 0x101, "a1": 0x202, "idx": 0xFFFFFFFF, "a3": 0x303, "a4": 0x404, "table": [0x11, 0x22, 0x33], "answer": 0x55},
]


def make_case(rng):
    return {
        "a0": rng.randrange(1 << 32),
        "a1": rng.randrange(1 << 32),
        "idx": rng.choice([0, 1, 2, 3, 0xFFFFFFFF]),
        "a3": rng.randrange(1 << 32),
        "a4": rng.randrange(1 << 32),
        "table": [rng.choice([0, 0x11, rng.randrange(1, 0x1000)]), rng.choice([0, 0x22, rng.randrange(1, 0x1000)]), 0x33],
        "answer": rng.randrange(1 << 32),
    }


def run_case(machine, case):
    for i, val in enumerate(case["table"]):
        machine.w32(EVENT_TABLE + 4 * i, val)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["answer"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["answer"])
    ret = machine.call(FUNC, case["a0"], case["a1"], case["idx"], case["a3"], case["a4"], limit=LIMIT)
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
    ap.add_argument("--seed", type=int, default=0x4C7C40)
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
