# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b6fa0 (a3q0_hratli_greet_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python a3q0_hratli_greet_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005b6fa0

FUN_005b6fa0 takes the NPC class id in EDX and three stack arguments
(a0, quest_bits, a2; RET 0xc). When EDX == 0xfd (Hratli) it calls
FUN_0065c310(quest_bits, 0x10, 0) and returns AL=1 iff that bit is 0;
otherwise it returns AL=0.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B6FA0
QUEST_BIT = 0x65C310
HRATLI_ID = 0xFD
QUEST_ID = 0x10
LIMIT = 1000


class Rig:
    def __init__(self, machine, bit_val):
        self.reset(bit_val)
        machine.hook(QUEST_BIT, self.on_bit, 3)

    def reset(self, bit_val):
        self.bit_val = bit_val
        self.log = []

    def on_bit(self, e):
        self.log.append((e.arg(0), e.arg(1), e.arg(2)))
        return self.bit_val


def predict(case):
    if case["npc"] != HRATLI_ID:
        return 0, []
    return (1 if case["bit"] == 0 else 0), [(case["qbits"], QUEST_ID, 0)]


MUTATIONS = {
    "wrong_npc": "matches 0xfe instead of 0xfd",
    "wrong_quest": "checks quest 0x11 instead of 0x10",
    "bit_inverted": "returns 1 when bit 0 is set instead of clear",
    "always_zero": "always returns 0",
    "wrong_bit_index": "checks bit 1 instead of bit 0",
}


def mutated_predict(name, case):
    npc = 0xFE if name == "wrong_npc" else HRATLI_ID
    if case["npc"] != npc:
        return 0, []
    qid = 0x11 if name == "wrong_quest" else QUEST_ID
    bidx = 1 if name == "wrong_bit_index" else 0
    if name == "always_zero":
        ret = 0
    elif name == "bit_inverted":
        ret = 1 if case["bit"] != 0 else 0
    else:
        ret = 1 if case["bit"] == 0 else 0
    return ret, [(case["qbits"], qid, bidx)]


FIXED_CASES = [
    {"npc": HRATLI_ID, "qbits": 0x1000, "bit": 0},
    {"npc": HRATLI_ID, "qbits": 0x1000, "bit": 1},
    {"npc": 0xFE, "qbits": 0x1000, "bit": 0},
    {"npc": 0, "qbits": 0x2000, "bit": 0},
]


def make_case(rng):
    return {
        "npc": rng.choice([HRATLI_ID, HRATLI_ID, 0xFC, 0xFE, 0, rng.randrange(0, 500)]),
        "qbits": rng.randrange(0x1000, 0x20000, 4),
        "bit": rng.choice([0, 1]),
    }


def run_case(machine, case):
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["bit"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["bit"])
    ret = machine.call(FUNC, 0x1111, case["qbits"], 0x3333, edx=case["npc"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return ret & 0xFF, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x5B6FA0)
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
