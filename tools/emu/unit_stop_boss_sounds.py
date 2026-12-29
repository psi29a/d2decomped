# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cb190 (unit_stop_boss_sounds) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_stop_boss_sounds.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004cb190

FUN_004cb190 takes a unit in ECX (plain RET). When snd_unit_type (FUN_004ca320)
returns 1 and FUN_004ca410(EAX=unit) returns a non-null boss-sound row, it
walks the unit's sound list at [unit+0x78] (node->snd at +0, node->next at +4).
For each node it resolves FUN_004b9ca0(snd) -> sound_group_first_row
(FUN_00481890); if that matches any of the four dwords [row+0x44..+0x50], it
stops the sound via FUN_004ba790(ECX=snd, EDX=unit, stack=(1,)).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CB190
SND_UNIT_TYPE = 0x4CA320
BOSS_ROW = 0x4CA410
SND_ID = 0x4B9CA0
SND_GROUP = 0x481890
SND_STOP = 0x4BA790
LIMIT = 2500


class Rig:
    def __init__(self, machine, case, row_ptr, grp_map):
        self.reset(case, row_ptr, grp_map)
        machine.hook(SND_UNIT_TYPE, self.on_type, 0)
        machine.hook(BOSS_ROW, self.on_row, 0)
        machine.hook(SND_ID, self.on_id, 0)
        machine.hook(SND_GROUP, self.on_grp, 0)
        machine.hook(SND_STOP, self.on_stop, 1)

    def reset(self, case, row_ptr, grp_map):
        self.case = case
        self.row_ptr = row_ptr
        self.grp_map = grp_map
        self.log = []

    def on_type(self, e):
        self.log.append(("type", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.case["utype"]

    def on_row(self, e):
        self.log.append(("row", e.mu.reg_read(UC_X86_REG_EAX)))
        return self.row_ptr

    def on_id(self, e):
        snd = e.mu.reg_read(UC_X86_REG_ECX)
        return snd + 1

    def on_grp(self, e):
        sid = e.mu.reg_read(UC_X86_REG_ECX)
        return self.grp_map[sid - 1]

    def on_stop(self, e):
        self.log.append(("stop", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0


def predict(case, unit, row_ptr):
    log = [("type", unit)]
    if case["utype"] != 1:
        return log
    log.append(("row", unit))
    if row_ptr == 0:
        return log
    targets = set(case["slots"])
    for snd, grp in case["nodes"]:
        if grp in targets:
            log.append(("stop", snd, unit, 1))
    return log


MUTATIONS = {
    "type_gate_ignored": "non-1 unit type still queries boss row",
    "fourth_slot_ignored": "ignores [row+0x50] when matching sound group",
    "stops_non_matching": "stops sounds whose group does not match",
    "stop_arg_zero": "passes 0 instead of 1 to FUN_004ba790",
    "stops_after_first": "exits loop after the first node",
}


def mutated_predict(name, case, unit, row_ptr):
    log = [("type", unit)]
    if case["utype"] != 1 and name != "type_gate_ignored":
        return log
    log.append(("row", unit))
    if row_ptr == 0:
        return log
    slots = case["slots"][:3] if name == "fourth_slot_ignored" else case["slots"]
    targets = set(slots)
    nodes = case["nodes"][:1] if name == "stops_after_first" else case["nodes"]
    arg = 0 if name == "stop_arg_zero" else 1
    for snd, grp in nodes:
        if grp in targets or name == "stops_non_matching":
            log.append(("stop", snd, unit, arg))
    return log


FIXED_CASES = [
    {"utype": 0, "has_row": True, "slots": [10, 20, 30, 40], "nodes": [(0x100, 10)]},
    {"utype": 1, "has_row": False, "slots": [10, 20, 30, 40], "nodes": [(0x100, 10)]},
    {"utype": 1, "has_row": True, "slots": [10, 20, 30, 40], "nodes": []},
    {"utype": 1, "has_row": True, "slots": [10, 20, 30, 40], "nodes": [(0x100, 99), (0x200, 40), (0x300, 10)]},
]


def make_case(rng):
    slots = [rng.randrange(1, 50) for _ in range(4)]
    n = rng.randint(0, 5)
    nodes = [(0x1000 + i * 0x10, rng.choice(slots + [99, 100])) for i in range(n)]
    return {
        "utype": rng.choice([0, 1, 1, 2]),
        "has_row": rng.choice([True, True, False]),
        "slots": slots,
        "nodes": nodes,
    }


def run_case(machine, case):
    unit = machine.alloc(0x80)
    row_ptr = 0
    if case["has_row"]:
        row_ptr = machine.alloc(0x60)
        for i, v in enumerate(case["slots"]):
            machine.w32(row_ptr + 0x44 + 4 * i, v)
    head = 0
    grp_map = {}
    for snd, grp in reversed(case["nodes"]):
        node = machine.alloc(8)
        machine.w32(node + 0, snd)
        machine.w32(node + 4, head)
        head = node
        grp_map[snd] = grp
    machine.w32(unit + 0x78, head)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case, row_ptr, grp_map)
        machine._oracle_rig = rig
    else:
        rig.reset(case, row_ptr, grp_map)
    machine.call(FUNC, ecx=unit, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return unit, row_ptr, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x4CB190)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        unit, row_ptr, got = run_case(machine, case)
        want = predict(case, unit, row_ptr)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                unit, row_ptr, got = run_case(machine, case)
                if got != mutated_predict(name, case, unit, row_ptr):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
