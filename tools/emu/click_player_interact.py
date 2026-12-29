# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004619e0 (click_player_interact) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python click_player_interact.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004619e0

FUN_004619e0 takes a click context in ESI ([ESI+4]=target, [ESI+8]=player,
[ESI+0x18]=ctx_mode) and an action parameter in EDI, with plain RET.
It checks distance via FUN_00641530(player, target); when <= 2 (unsigned) and
FUN_00622b50(player, target, 0x804) returns 0, it calls FUN_00481030 with
ECX=0x13, EDX=target, stack=(0, EDI, 0) and returns. Otherwise it calls
FUN_00481030 with ECX=[ESI+0x18], EDX=target, stack=(0, EDI, 0), and when
target is non-null, [target]==0, and [target+0x14]!=0, writes (1, 0x13, 0, EDI)
into player_data at +0x150..+0x15c.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4619E0
DIST_FN = 0x641530
LOS_FN = 0x622B50
ACTION_FN = 0x481030
LIMIT = 1500


class Rig:
    def __init__(self, machine, dist, los):
        self.reset(dist, los)
        machine.hook(DIST_FN, self.on_dist, 2)
        machine.hook(LOS_FN, self.on_los, 3)
        machine.hook(ACTION_FN, self.on_action, 3)

    def reset(self, dist, los):
        self.dist = dist
        self.los = los
        self.log = []

    def on_dist(self, e):
        self.log.append(("dist", e.arg(0), e.arg(1)))
        return self.dist & 0xFFFFFFFF

    def on_los(self, e):
        self.log.append(("los", e.arg(0), e.arg(1), e.arg(2)))
        return self.los & 0xFFFFFFFF

    def on_action(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("act", ecx, edx, e.arg(0), e.arg(1), e.arg(2)))
        return 0


def predict(case, target, player):
    log = [("dist", player, target)]
    if (case["dist"] & 0xFFFFFFFF) <= 2:
        log.append(("los", player, target, 0x804))
        if case["los"] == 0:
            log.append(("act", 0x13, target, 0, case["edi"], 0))
            return log, (0, 0, 0, 0)
    log.append(("act", case["ctx_mode"], target, 0, case["edi"], 0))
    pd = (0, 0, 0, 0)
    if target != 0 and case["t_type"] == 0 and case["has_pd"]:
        pd = (1, 0x13, 0, case["edi"])
    return log, pd


MUTATIONS = {
    "dist_strict_lt_2": "distance 2 takes the far path instead of close",
    "los_inverted": "nonzero LOS result takes the close path",
    "close_uses_ctx_mode": "close path passes ctx_mode instead of 0x13",
    "far_skips_pd": "far path omits the player_data +0x150..+0x15c writes",
    "type_gate_ignored": "player_data is written even when target type != 0",
}


def mutated_predict(name, case, target, player):
    log = [("dist", player, target)]
    d = case["dist"] & 0xFFFFFFFF
    close_dist = d < 2 if name == "dist_strict_lt_2" else d <= 2
    if close_dist:
        log.append(("los", player, target, 0x804))
        los_ok = (case["los"] != 0) if name == "los_inverted" else (case["los"] == 0)
        if los_ok:
            mode = case["ctx_mode"] if name == "close_uses_ctx_mode" else 0x13
            log.append(("act", mode, target, 0, case["edi"], 0))
            return log, (0, 0, 0, 0)
    log.append(("act", case["ctx_mode"], target, 0, case["edi"], 0))
    pd = (0, 0, 0, 0)
    type_ok = True if name == "type_gate_ignored" else (case["t_type"] == 0)
    if name != "far_skips_pd" and target != 0 and type_ok and case["has_pd"]:
        pd = (1, 0x13, 0, case["edi"])
    return log, pd


FIXED_CASES = [
    {"dist": 2, "los": 0, "ctx_mode": 0x44, "edi": 0x77, "null_target": False, "t_type": 0, "has_pd": True},
    {"dist": 1, "los": 1, "ctx_mode": 0x44, "edi": 0x88, "null_target": False, "t_type": 0, "has_pd": True},
    {"dist": 3, "los": 0, "ctx_mode": 0x55, "edi": 0x99, "null_target": False, "t_type": 0, "has_pd": True},
    {"dist": 3, "los": 0, "ctx_mode": 0x55, "edi": 0xAA, "null_target": False, "t_type": 1, "has_pd": True},
    {"dist": 3, "los": 0, "ctx_mode": 0x55, "edi": 0xBB, "null_target": False, "t_type": 0, "has_pd": False},
    {"dist": 3, "los": 0, "ctx_mode": 0x55, "edi": 0xCC, "null_target": True, "t_type": 0, "has_pd": False},
]


def make_case(rng):
    return {
        "dist": rng.choice([0, 1, 2, 3, 10, 0xFFFFFFFF]),
        "los": rng.choice([0, 0, 1, 0x804]),
        "ctx_mode": rng.choice([0x13, 0x20, 0x44, rng.randrange(1 << 16)]),
        "edi": rng.randrange(1 << 32),
        "null_target": rng.choice([False, False, False, True]),
        "t_type": rng.choice([0, 0, 1, 2]),
        "has_pd": rng.choice([True, True, False]),
    }


def run_case(machine, case):
    ctx = machine.alloc(0x20)
    player = 0x11000
    target = 0
    pd_ptr = 0
    if not case["null_target"]:
        target = machine.alloc(0x20)
        machine.w32(target + 0, case["t_type"])
        if case["has_pd"]:
            pd_ptr = machine.alloc(0x180)
            machine.w32(target + 0x14, pd_ptr)
    machine.w32(ctx + 4, target)
    machine.w32(ctx + 8, player)
    machine.w32(ctx + 0x18, case["ctx_mode"])

    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["dist"], case["los"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["dist"], case["los"])
    machine.call(FUNC, regs={"esi": ctx, "edi": case["edi"]}, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    pd_vals = (0, 0, 0, 0)
    if pd_ptr:
        pd_vals = tuple(machine.r32(pd_ptr + 0x150 + 4 * i) for i in range(4))
    return target, player, (rig.log, pd_vals)


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x4619E0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        target, player, got = run_case(machine, case)
        want = predict(case, target, player)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                target, player, got = run_case(machine, case)
                if got != mutated_predict(name, case, target, player):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
