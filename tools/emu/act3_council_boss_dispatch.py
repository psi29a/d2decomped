# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00545b50 (act3_council_boss_dispatch) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python act3_council_boss_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00545b50

FUN_00545b50 is fastcall (ECX=game, EDX=unit; plain RET via tail-jump). It
queries unit_room (FUN_00620bb0) then room_level_id (FUN_0061a1b0). When the
signed level id is < 0x6c it tail-jumps to FUN_005bb550(ECX=game, EDX=unit);
otherwise it tail-jumps to LAB_0058cfd0(ECX=game, EDX=unit).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x545B50
UNIT_ROOM = 0x620BB0
ROOM_LEVEL = 0x61A1B0
LOW_FN = 0x5BB550
HIGH_FN = 0x58CFD0
LIMIT = 1000


def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(UNIT_ROOM, self.on_room, 1)
        machine.hook(ROOM_LEVEL, self.on_level, 1)
        machine.hook(LOW_FN, self.on_low, 0)
        machine.hook(HIGH_FN, self.on_high, 0)

    def reset(self, case):
        self.case = case
        self.log = []

    def on_room(self, e):
        self.log.append(("room", e.arg(0)))
        return self.case["room"]

    def on_level(self, e):
        self.log.append(("level", e.arg(0)))
        return self.case["level"] & 0xFFFFFFFF

    def on_low(self, e):
        self.log.append(("low", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["ret"]

    def on_high(self, e):
        self.log.append(("high", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["ret"]


def predict(case):
    tag = "low" if s32(case["level"]) < 0x6C else "high"
    return case["ret"], [("room", case["unit"]), ("level", case["room"]), (tag, case["game"], case["unit"])]


MUTATIONS = {
    "le_instead_of_lt": "level 0x6c dispatches to low instead of high",
    "targets_swapped": "swaps FUN_005bb550 and LAB_0058cfd0",
    "args_swapped": "swaps ECX and EDX in the tail call",
    "unsigned_cmp": "compares level unsigned so negative levels take high",
    "ret_zero": "returns 0 instead of the tail callee result",
}


def mutated_predict(name, case):
    lvl = case["level"]
    if name == "le_instead_of_lt":
        is_low = s32(lvl) <= 0x6C
    elif name == "unsigned_cmp":
        is_low = (lvl & 0xFFFFFFFF) < 0x6C
    else:
        is_low = s32(lvl) < 0x6C
    if name == "targets_swapped":
        is_low = not is_low
    tag = "low" if is_low else "high"
    a, b = (case["unit"], case["game"]) if name == "args_swapped" else (case["game"], case["unit"])
    ret = 0 if name == "ret_zero" else case["ret"]
    return ret, [("room", case["unit"]), ("level", case["room"]), (tag, a, b)]


FIXED_CASES = [
    {"game": 0x1000, "unit": 0x2000, "room": 0x3000, "level": 0x6B, "ret": 11},
    {"game": 0x1000, "unit": 0x2000, "room": 0x3000, "level": 0x6C, "ret": 22},
    {"game": 0x1000, "unit": 0x2000, "room": 0x3000, "level": -1, "ret": 33},
    {"game": 0x1000, "unit": 0x2000, "room": 0x3000, "level": 0x80, "ret": 44},
]


def make_case(rng):
    return {
        "game": rng.randrange(0x1000, 0x20000, 4),
        "unit": rng.randrange(0x1000, 0x20000, 4),
        "room": rng.randrange(0x1000, 0x20000, 4),
        "level": rng.choice([-5, -1, 0, 0x6B, 0x6C, 0x6D, rng.randint(0, 140)]),
        "ret": rng.randrange(1, 0x10000),
    }


def run_case(machine, case):
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    ret = machine.call(FUNC, ecx=case["game"], edx=case["unit"], limit=LIMIT)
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
    ap.add_argument("--seed", type=int, default=0x545B50)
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
