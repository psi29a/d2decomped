# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00461ac0 (skill_target_in_range) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_target_in_range.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00461ac0

FUN_00461ac0 is fastcall (ECX=skill, EDX=target) with two output pointers on
the stack (out_range, out_dist; RET 8). When client_player (FUN_00463dd0),
skill, target, or skill_record (FUN_00644140) is null it returns 0 without
writing the outputs. Otherwise it computes skill_level (FUN_006442a0) with
flag 1, calls skill_calc_at (FUN_00646ca0) with [rec+0x64], sign-extended
int16 [rec+0], and the level, writes that range to *out_range, calls
FUN_006416d0(player, target), writes that distance to *out_dist, and returns 1
iff signed dist <= signed range.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x461AC0
CLIENT_PLAYER = 0x463DD0
SKILL_RECORD = 0x644140
SKILL_LEVEL = 0x6442A0
SKILL_CALC_AT = 0x646CA0
DIST_FN = 0x6416D0
LIMIT = 1500


def s32(x):
    x &= 0xFFFFFFFF
    return x - 0x100000000 if x & 0x80000000 else x


def s16(x):
    x &= 0xFFFF
    return x - 0x10000 if x & 0x8000 else x


class Rig:
    def __init__(self, machine, player, rec_ptr, lvl, rng_val, dist_val):
        self.reset(player, rec_ptr, lvl, rng_val, dist_val)
        machine.hook(CLIENT_PLAYER, self.on_player, 0)
        machine.hook(SKILL_RECORD, self.on_rec, 0)
        machine.hook(SKILL_LEVEL, self.on_lvl, 3)
        machine.hook(SKILL_CALC_AT, self.on_calc, 4)
        machine.hook(DIST_FN, self.on_dist, 2)

    def reset(self, player, rec_ptr, lvl, rng_val, dist_val):
        self.player = player
        self.rec_ptr = rec_ptr
        self.lvl = lvl
        self.rng_val = rng_val
        self.dist_val = dist_val
        self.log = []

    def on_player(self, e):
        self.log.append(("player",))
        return self.player

    def on_rec(self, e):
        self.log.append(("rec", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.rec_ptr

    def on_lvl(self, e):
        self.log.append(("lvl", e.arg(0), e.arg(1), e.arg(2)))
        return self.lvl & 0xFFFFFFFF

    def on_calc(self, e):
        self.log.append(("calc", e.arg(0), e.arg(1), s32(e.arg(2)), e.arg(3)))
        return self.rng_val & 0xFFFFFFFF

    def on_dist(self, e):
        self.log.append(("dist", e.arg(0), e.arg(1)))
        return self.dist_val & 0xFFFFFFFF


def predict(case, rec_ptr):
    log = [("player",)]
    if case["player"] == 0 or case["skill"] == 0 or case["target"] == 0:
        return 0, log, (0xDEADBEEF, 0xCAFEBABE)
    log.append(("rec", case["skill"]))
    if rec_ptr == 0:
        return 0, log, (0xDEADBEEF, 0xCAFEBABE)
    log.append(("lvl", case["player"], case["skill"], 1))
    log.append(("calc", case["player"], case["calc_id"], s16(case["skill_id"]), case["lvl"] & 0xFFFFFFFF))
    log.append(("dist", case["player"], case["target"]))
    ret = 1 if s32(case["dist"]) <= s32(case["range"]) else 0
    return ret, log, (case["range"] & 0xFFFFFFFF, case["dist"] & 0xFFFFFFFF)


MUTATIONS = {
    "strict_lt": "uses dist < range instead of dist <= range",
    "unsigned_cmp": "compares dist and range unsigned instead of signed",
    "skill_id_zero_ext": "zero-extends skill_id word instead of sign-extending",
    "outputs_swapped": "writes dist to out_range and range to out_dist",
    "null_target_not_gated": "calls skill_record even when target is null",
}


def mutated_predict(name, case, rec_ptr):
    log = [("player",)]
    if case["player"] == 0 or case["skill"] == 0 or (case["target"] == 0 and name != "null_target_not_gated"):
        return 0, log, (0xDEADBEEF, 0xCAFEBABE)
    log.append(("rec", case["skill"]))
    if rec_ptr == 0:
        return 0, log, (0xDEADBEEF, 0xCAFEBABE)
    log.append(("lvl", case["player"], case["skill"], 1))
    sid = (case["skill_id"] & 0xFFFF) if name == "skill_id_zero_ext" else s16(case["skill_id"])
    log.append(("calc", case["player"], case["calc_id"], sid, case["lvl"] & 0xFFFFFFFF))
    log.append(("dist", case["player"], case["target"]))
    if name == "strict_lt":
        ret = 1 if s32(case["dist"]) < s32(case["range"]) else 0
    elif name == "unsigned_cmp":
        ret = 1 if (case["dist"] & 0xFFFFFFFF) <= (case["range"] & 0xFFFFFFFF) else 0
    else:
        ret = 1 if s32(case["dist"]) <= s32(case["range"]) else 0
    outs = (case["dist"] & 0xFFFFFFFF, case["range"] & 0xFFFFFFFF) if name == "outputs_swapped" else (case["range"] & 0xFFFFFFFF, case["dist"] & 0xFFFFFFFF)
    return ret, log, outs


FIXED_CASES = [
    {"player": 0x1000, "skill": 0x2000, "target": 0x3000, "has_rec": True, "skill_id": 0x8001, "calc_id": 0x42, "lvl": 5, "range": 10, "dist": 10},
    {"player": 0x1000, "skill": 0x2000, "target": 0x3000, "has_rec": True, "skill_id": 12, "calc_id": 0x42, "lvl": 5, "range": 10, "dist": -1},
    {"player": 0x1000, "skill": 0x2000, "target": 0x3000, "has_rec": True, "skill_id": 12, "calc_id": 0x42, "lvl": 5, "range": 5, "dist": 12},
    {"player": 0x1000, "skill": 0x2000, "target": 0, "has_rec": True, "skill_id": 1, "calc_id": 1, "lvl": 1, "range": 5, "dist": 1},
    {"player": 0x1000, "skill": 0x2000, "target": 0x3000, "has_rec": False, "skill_id": 1, "calc_id": 1, "lvl": 1, "range": 5, "dist": 1},
    {"player": 0, "skill": 0x2000, "target": 0x3000, "has_rec": True, "skill_id": 1, "calc_id": 1, "lvl": 1, "range": 5, "dist": 1},
]


def make_case(rng):
    return {
        "player": rng.choice([0, 0x1000, 0x1100]),
        "skill": rng.choice([0, 0x2000, 0x2100]),
        "target": rng.choice([0, 0x3000, 0x3100]),
        "has_rec": rng.choice([True, True, False]),
        "skill_id": rng.choice([0, 1, 0x7FFF, 0x8000, 0xFFFF, rng.randrange(1 << 16)]),
        "calc_id": rng.randrange(1 << 16),
        "lvl": rng.randint(0, 40),
        "range": rng.choice([-5, 0, 5, 10, rng.randint(-20, 50)]),
        "dist": rng.choice([-5, 0, 5, 10, rng.randint(-20, 50)]),
    }


def run_case(machine, case):
    rec_ptr = 0
    if case["has_rec"]:
        rec_ptr = machine.alloc(0x70)
        machine.w32(rec_ptr + 0, case["skill_id"] & 0xFFFF)
        machine.w32(rec_ptr + 0x64, case["calc_id"])
    out_r = machine.alloc(8)
    out_d = out_r + 4
    machine.w32(out_r, 0xDEADBEEF)
    machine.w32(out_d, 0xCAFEBABE)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["player"], rec_ptr, case["lvl"], case["range"], case["dist"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["player"], rec_ptr, case["lvl"], case["range"], case["dist"])
    ret = machine.call(FUNC, out_r, out_d, ecx=case["skill"], edx=case["target"], limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return rec_ptr, (ret, rig.log, (machine.r32(out_r), machine.r32(out_d)))


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x461AC0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        rec_ptr, got = run_case(machine, case)
        want = predict(case, rec_ptr)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                rec_ptr, got = run_case(machine, case)
                if got != mutated_predict(name, case, rec_ptr):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
