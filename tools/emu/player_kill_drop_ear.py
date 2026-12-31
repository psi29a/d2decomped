# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0055a200 (player_kill_drop_ear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python player_kill_drop_ear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0055a200

FUN_0055a200 is fastcall (ECX=game, EDX=victim; plain RET). If victim is null
or [victim] != 0 (not a player) it returns. Otherwise it looks up item code
"ear " (0x20726165) via item_row_by_code (FUN_00633640), gets the victim's
position (unit_pos, FUN_00620870) and room (unit_room, FUN_00620bb0), finds a
drop spot via FUN_00555da0, reads player level via unit_stat_value (stat 0xc,
layer 0), creates the ear via item_make_drop (FUN_00559ce0), and places it on
the ground via item_place_on_ground (FUN_00558aa0).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x55A200
ITEM_ROW = 0x633640
UNIT_POS = 0x620870
UNIT_ROOM = 0x620BB0
FIND_SPOT = 0x555DA0
UNIT_STAT = 0x625480
MAKE_DROP = 0x559CE0
PLACE_GROUND = 0x558AA0
EAR_CODE = 0x20726165
LIMIT = 2000


class Rig:
    def __init__(self, machine, case):
        self.reset(case)
        machine.hook(ITEM_ROW, self.on_row, 2)
        machine.hook(UNIT_POS, self.on_pos, 2)
        machine.hook(UNIT_ROOM, self.on_room, 1)
        machine.hook(FIND_SPOT, self.on_spot, 3)
        machine.hook(UNIT_STAT, self.on_stat, 3)
        machine.hook(MAKE_DROP, self.on_make, 9)
        machine.hook(PLACE_GROUND, self.on_place, 4)

    def reset(self, case):
        self.case = case
        self.log = []

    def on_row(self, e):
        code, out_id = e.arg(0), e.arg(1)
        self.log.append(("row", code))
        e.w32(out_id, self.case["ear_id"])
        return self.case["row_ok"]

    def on_pos(self, e):
        u, out_p = e.arg(0), e.arg(1)
        self.log.append(("pos", u))
        e.w32(out_p + 0, self.case["px"])
        e.w32(out_p + 4, self.case["py"])
        return 0

    def on_room(self, e):
        self.log.append(("room", e.arg(0)))
        return self.case["room"]

    def on_spot(self, e):
        room = e.mu.reg_read(UC_X86_REG_ECX)
        pos_ptr = e.mu.reg_read(UC_X86_REG_EDX)
        out_p, a1, a2 = e.arg(0), e.arg(1), e.arg(2)
        self.log.append(("spot", room, e.r32(pos_ptr), e.r32(pos_ptr + 4), a1, a2))
        e.w32(out_p + 0, self.case["dx"])
        e.w32(out_p + 4, self.case["dy"])
        return self.case["drop_room"]

    def on_stat(self, e):
        self.log.append(("stat", e.arg(0), e.arg(1), e.arg(2)))
        return self.case["lvl"]

    def on_make(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) for i in range(9))
        self.log.append(("make", ecx, edx) + args)
        return self.case["ear_unit"]

    def on_place(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("place", ecx, edx, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0


def predict(case, victim):
    if victim == 0 or case["utype"] != 0:
        return []
    log = [("row", EAR_CODE)]
    if case["row_ok"] == 0:
        return log
    log.append(("pos", victim))
    log.append(("room", victim))
    log.append(("spot", case["room"], case["px"], case["py"], 1, 1))
    if case["drop_room"] == 0:
        return log
    log.append(("stat", victim, 0xC, 0))
    log.append(("make", victim, case["ear_id"], case["game"], 4, 2, 1, 1, case["lvl"], 0, 0, 0))
    if case["ear_unit"] != 0:
        log.append(("place", case["game"], 0, case["ear_unit"], case["drop_room"], case["dx"], case["dy"]))
    return log


MUTATIONS = {
    "non_player_not_gated": "non-player units still look up the ear item row",
    "wrong_ear_code": "looks up wrong fourcc instead of 0x20726165",
    "null_drop_room_makes": "creates ear even when FUN_00555da0 returns 0",
    "wrong_lvl_stat": "reads stat 0xd instead of 0xc for level",
    "place_xy_swapped": "swaps drop x and y in item_place_on_ground",
}


def mutated_predict(name, case, victim):
    if victim == 0 or (case["utype"] != 0 and name != "non_player_not_gated"):
        return []
    code = 0x20726166 if name == "wrong_ear_code" else EAR_CODE
    log = [("row", code)]
    if case["row_ok"] == 0:
        return log
    log.append(("pos", victim))
    log.append(("room", victim))
    log.append(("spot", case["room"], case["px"], case["py"], 1, 1))
    if case["drop_room"] == 0 and name != "null_drop_room_makes":
        return log
    sid = 0xD if name == "wrong_lvl_stat" else 0xC
    log.append(("stat", victim, sid, 0))
    log.append(("make", victim, case["ear_id"], case["game"], 4, 2, 1, 1, case["lvl"], 0, 0, 0))
    if case["ear_unit"] != 0:
        dx, dy = (case["dy"], case["dx"]) if name == "place_xy_swapped" else (case["dx"], case["dy"])
        log.append(("place", case["game"], 0, case["ear_unit"], case["drop_room"], dx, dy))
    return log


FIXED_CASES = [
    {"null": True, "utype": 0, "game": 0x1000, "row_ok": 1, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0x3000, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0x4000},
    {"null": False, "utype": 1, "game": 0x1000, "row_ok": 1, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0x3000, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0x4000},
    {"null": False, "utype": 0, "game": 0x1000, "row_ok": 0, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0x3000, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0x4000},
    {"null": False, "utype": 0, "game": 0x1000, "row_ok": 1, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0x4000},
    {"null": False, "utype": 0, "game": 0x1000, "row_ok": 1, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0x3000, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0},
    {"null": False, "utype": 0, "game": 0x1000, "row_ok": 1, "ear_id": 500, "px": 10, "py": 20, "room": 0x2000, "drop_room": 0x3000, "dx": 11, "dy": 22, "lvl": 45, "ear_unit": 0x4000},
]


def make_case(rng):
    return {
        "null": rng.choice([False, False, False, True]),
        "utype": rng.choice([0, 0, 1, 2]),
        "game": rng.randrange(0x1000, 0x20000, 4),
        "row_ok": rng.choice([0, 1, 1]),
        "ear_id": rng.randrange(1, 1000),
        "px": rng.randrange(1, 10000),
        "py": rng.randrange(1, 10000),
        "room": rng.randrange(0x1000, 0x20000, 4),
        "drop_room": rng.choice([0, 0x3000, rng.randrange(0x1000, 0x20000, 4)]),
        "dx": rng.randrange(1, 10000),
        "dy": rng.randrange(1, 10000),
        "lvl": rng.randrange(1, 100),
        "ear_unit": rng.choice([0, 0x4000, rng.randrange(0x1000, 0x20000, 4)]),
    }


def run_case(machine, case):
    victim = 0
    if not case["null"]:
        victim = machine.alloc(0x10)
        machine.w32(victim + 0, case["utype"])
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case)
        machine._oracle_rig = rig
    else:
        rig.reset(case)
    machine.call(FUNC, ecx=case["game"], edx=victim, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return victim, rig.log


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x55A200)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        victim, got = run_case(machine, case)
        want = predict(case, victim)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                victim, got = run_case(machine, case)
                if got != mutated_predict(name, case, victim):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
