# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a2d80 (unit_damage_shift) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_damage_shift.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005a2d80

FUN_005a2d80 takes the unit in EDX and cleans two unused stack arguments
(RET 8). It reads stats 0x15 (min damage) and 0x16 (max damage) via
unit_stat_value (FUN_00625480). When max damage is <= 0 (signed), or the unit
pointer is non-null with class id [unit+4] == 0x10f, it returns early.
Otherwise it reads stats 0x17 and 0x18, adds (stat - 1) to min and max
respectively, clamps negatives to 0, fetches the flag-1 stat sublist via
unit_stat_sublist_by_flag (FUN_00625760), and writes stats 0x15 and 0x16 via
stat_list_set (FUN_00627150).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A2D80
UNIT_STAT_VALUE = 0x625480
SUBLIST_BY_FLAG = 0x625760
STAT_LIST_SET = 0x627150
SKIP_CLASS = 0x10F
LIMIT = 1500


def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


class Rig:
    def __init__(self, machine, stats, sublist_ptr):
        self.reset(stats, sublist_ptr)
        machine.hook(UNIT_STAT_VALUE, self.on_stat, 3)
        machine.hook(SUBLIST_BY_FLAG, self.on_sublist, 2)
        machine.hook(STAT_LIST_SET, self.on_set, 4)

    def reset(self, stats, sublist_ptr):
        self.stats = stats
        self.sublist_ptr = sublist_ptr
        self.reads = []
        self.sublists = []
        self.writes = []

    def on_stat(self, e):
        u, sid, layer = e.arg(0), e.arg(1), e.arg(2)
        self.reads.append((u, sid, layer))
        return self.stats.get(sid, 0) & 0xFFFFFFFF

    def on_sublist(self, e):
        self.sublists.append((e.arg(0), e.arg(1)))
        return self.sublist_ptr

    def on_set(self, e):
        self.writes.append((e.arg(0), e.arg(1), s32(e.arg(2)), e.arg(3)))
        return 0


def predict(case, unit_ptr):
    reads = [(unit_ptr, 0x15, 0), (unit_ptr, 0x16, 0)]
    mn = s32(case["s15"])
    mx = s32(case["s16"])
    if mx <= 0:
        return reads, [], []
    if unit_ptr != 0 and case["cls"] == SKIP_CLASS:
        return reads, [], []
    reads.append((unit_ptr, 0x17, 0))
    reads.append((unit_ptr, 0x18, 0))
    mn2 = s32(mn + s32(case["s17"]) - 1)
    mx2 = s32(mx + s32(case["s18"]) - 1)
    if mn2 < 0:
        mn2 = 0
    if mx2 < 0:
        mx2 = 0
    sl = case["sublist"]
    return reads, [(unit_ptr, 1)], [(sl, 0x15, mn2, 0), (sl, 0x16, mx2, 0)]


MUTATIONS = {
    "max_zero_not_gated": "max damage 0 still shifts stats",
    "skip_class_ignored": "unit class 0x10f is not skipped",
    "missing_minus_one": "shift adds secondary stat without subtracting 1",
    "negative_not_clamped": "negative shifted values are not clamped to 0",
    "write_stats_swapped": "writes 0x16 then 0x15 instead of 0x15 then 0x16",
}


def mutated_predict(name, case, unit_ptr):
    reads = [(unit_ptr, 0x15, 0), (unit_ptr, 0x16, 0)]
    mn = s32(case["s15"])
    mx = s32(case["s16"])
    if (mx < 0 if name == "max_zero_not_gated" else mx <= 0):
        return reads, [], []
    if name != "skip_class_ignored" and unit_ptr != 0 and case["cls"] == SKIP_CLASS:
        return reads, [], []
    reads.append((unit_ptr, 0x17, 0))
    reads.append((unit_ptr, 0x18, 0))
    delta = 0 if name == "missing_minus_one" else -1
    mn2 = s32(mn + s32(case["s17"]) + delta)
    mx2 = s32(mx + s32(case["s18"]) + delta)
    if name != "negative_not_clamped":
        if mn2 < 0:
            mn2 = 0
        if mx2 < 0:
            mx2 = 0
    sl = case["sublist"]
    writes = [(sl, 0x15, mn2, 0), (sl, 0x16, mx2, 0)]
    if name == "write_stats_swapped":
        writes = [(sl, 0x16, mx2, 0), (sl, 0x15, mn2, 0)]
    return reads, [(unit_ptr, 1)], writes


FIXED_CASES = [
    {"null": False, "cls": 5, "s15": 10, "s16": 20, "s17": 3, "s18": 4, "sublist": 0x12340},
    {"null": False, "cls": 5, "s15": 10, "s16": 0, "s17": 3, "s18": 4, "sublist": 0x12340},
    {"null": False, "cls": 5, "s15": 10, "s16": -5, "s17": 3, "s18": 4, "sublist": 0x12340},
    {"null": False, "cls": SKIP_CLASS, "s15": 10, "s16": 20, "s17": 3, "s18": 4, "sublist": 0x12340},
    {"null": False, "cls": 1, "s15": 2, "s16": 3, "s17": -10, "s18": -20, "sublist": 0x12344},
    {"null": True, "cls": SKIP_CLASS, "s15": 5, "s16": 8, "s17": 2, "s18": 2, "sublist": 0x12348},
]


def make_case(rng):
    return {
        "null": rng.choice([False, False, False, True]),
        "cls": rng.choice([0, 1, 5, SKIP_CLASS, 0x200]),
        "s15": rng.randint(-50, 100),
        "s16": rng.choice([-10, 0, 1, 5, rng.randint(1, 200)]),
        "s17": rng.randint(-50, 50),
        "s18": rng.randint(-50, 50),
        "sublist": rng.randrange(0x1000, 0x30000, 4),
    }


def run_case(machine, case):
    unit_ptr = 0
    if not case["null"]:
        unit_ptr = machine.alloc(0x10)
        machine.w32(unit_ptr + 4, case["cls"])
    stats = {0x15: case["s15"], 0x16: case["s16"], 0x17: case["s17"], 0x18: case["s18"]}
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, stats, case["sublist"])
        machine._oracle_rig = rig
    else:
        rig.reset(stats, case["sublist"])
    machine.call(FUNC, 0x1111, 0x2222, edx=unit_ptr, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return unit_ptr, (rig.reads, rig.sublists, rig.writes)


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x5A2D80)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        unit_ptr, got = run_case(machine, case)
        want = predict(case, unit_ptr)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                unit_ptr, got = run_case(machine, case)
                if got != mutated_predict(name, case, unit_ptr):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
