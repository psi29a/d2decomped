# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00568640 (trade_cancel_both_inner) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python trade_cancel_both_inner.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00568640

FUN_00568640 is fastcall (ECX=game, EDX=player; plain RET). It reads the
player's trade partner id via FUN_00554100 (type must be 0), resolves the
partner unit via FUN_00552f60, clears the player's trade link (FUN_00554190),
and checks that the partner's own FUN_00554100 names the player (type 0, id ==
[player+0xc] or -1 if player is null). When matched, both players get
[player_data+0x50] = 9, event 0xd scheduled for [game+0xa8]+1 via FUN_005417d0,
trade_restore (0 for player, 1 for partner), trade_backup_free for both,
scmd_0x77(dl=0xc) to partner's client (line 0xc2f), and FUN_00554190(partner).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x568640
GET_PARTNER = 0x554100
FIND_UNIT = 0x552F60
CLEAR_LINK = 0x554190
PLAYER_DATA = 0x6221A0
SCHED_EVENT = 0x5417D0
TRADE_RESTORE = 0x5678F0
BACKUP_FREE = 0x566BF0
PLAYER_CLIENT = 0x5531C0
SCMD_77 = 0x53CAB0
LIMIT = 3000


class Rig:
    def __init__(self, machine, case, player, partner, pd1, pd2):
        self.reset(case, player, partner, pd1, pd2)
        machine.hook(GET_PARTNER, self.on_get_partner, 3)
        machine.hook(FIND_UNIT, self.on_find, 1)
        machine.hook(CLEAR_LINK, self.on_clear, 1)
        machine.hook(PLAYER_DATA, self.on_pd, 1)
        machine.hook(SCHED_EVENT, self.on_sched, 4)
        machine.hook(TRADE_RESTORE, self.on_restore, 1)
        machine.hook(BACKUP_FREE, self.on_free, 0)
        machine.hook(PLAYER_CLIENT, self.on_cli, 1)
        machine.hook(SCMD_77, self.on_scmd, 0)

    def reset(self, case, player, partner, pd1, pd2):
        self.case = case
        self.player = player
        self.partner = partner
        self.pd1 = pd1
        self.pd2 = pd2
        self.log = []

    def on_get_partner(self, e):
        u, pt, pid = e.arg(0), e.arg(1), e.arg(2)
        self.log.append(("gp", u))
        if u == self.player:
            e.w32(pt, self.case["p1_type"])
            e.w32(pid, self.case["p1_pid"])
            return self.case["p1_ok"]
        e.w32(pt, self.case["p2_type"])
        e.w32(pid, self.case["p2_pid"])
        return self.case["p2_ok"]

    def on_find(self, e):
        self.log.append(("find", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return self.partner

    def on_clear(self, e):
        self.log.append(("clear", e.arg(0)))
        return 0

    def on_pd(self, e):
        u = e.arg(0)
        self.log.append(("pd", u))
        return self.pd1 if u == self.player else self.pd2

    def on_sched(self, e):
        self.log.append(("ev", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_restore(self, e):
        self.log.append(("restore", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def on_free(self, e):
        self.log.append(("free", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_cli(self, e):
        self.log.append(("cli", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return self.case["cli"]

    def on_scmd(self, e):
        self.log.append(("scmd", e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX) & 0xFF))
        return 0


def predict(case, game, player, partner):
    log = [("gp", player)]
    if case["p1_ok"] == 0 or case["p1_type"] != 0:
        return log, (0, 0)
    log.append(("find", game, 0, case["p1_pid"]))
    if partner == 0:
        return log, (0, 0)
    log.append(("clear", player))
    log.append(("gp", partner))
    if case["p2_ok"] == 0 or case["p2_type"] != 0:
        return log, (0, 0)
    my_id = case["my_id"] if player != 0 else 0xFFFFFFFF
    if case["p2_pid"] != my_id:
        return log, (0, 0)
    nf = (case["frame"] + 1) & 0xFFFFFFFF
    log.extend([
        ("pd", player),
        ("ev", game, player, 0xD, nf, 0, 0),
        ("restore", game, player, 0),
        ("restore", game, partner, 1),
        ("free", game, player),
        ("free", game, partner),
        ("cli", partner, 0xC2F),
        ("scmd", case["cli"], 0xC),
        ("clear", partner),
        ("pd", partner),
        ("ev", game, partner, 0xD, nf, 0, 0),
    ])
    return log, (9, 9)


MUTATIONS = {
    "id_mismatch_not_gated": "cancels trade even when partner points to a different id",
    "restore_flags_swapped": "passes 1 for player and 0 for partner to trade_restore",
    "frame_no_plus_1": "schedules event 0xd at [game+0xa8] instead of +1",
    "scmd_wrong_code": "sends 0xd instead of 0xc to scmd_0x77",
    "pd_state_8": "writes state 8 instead of 9 into player_data+0x50",
}


def mutated_predict(name, case, game, player, partner):
    log = [("gp", player)]
    if case["p1_ok"] == 0 or case["p1_type"] != 0:
        return log, (0, 0)
    log.append(("find", game, 0, case["p1_pid"]))
    if partner == 0:
        return log, (0, 0)
    log.append(("clear", player))
    log.append(("gp", partner))
    if case["p2_ok"] == 0 or case["p2_type"] != 0:
        return log, (0, 0)
    my_id = case["my_id"] if player != 0 else 0xFFFFFFFF
    if case["p2_pid"] != my_id and name != "id_mismatch_not_gated":
        return log, (0, 0)
    nf = case["frame"] if name == "frame_no_plus_1" else ((case["frame"] + 1) & 0xFFFFFFFF)
    r1, r2 = (1, 0) if name == "restore_flags_swapped" else (0, 1)
    sc = 0xD if name == "scmd_wrong_code" else 0xC
    st = (8, 8) if name == "pd_state_8" else (9, 9)
    log.extend([
        ("pd", player),
        ("ev", game, player, 0xD, nf, 0, 0),
        ("restore", game, player, r1),
        ("restore", game, partner, r2),
        ("free", game, player),
        ("free", game, partner),
        ("cli", partner, 0xC2F),
        ("scmd", case["cli"], sc),
        ("clear", partner),
        ("pd", partner),
        ("ev", game, partner, 0xD, nf, 0, 0),
    ])
    return log, st


FIXED_CASES = [
    {"p1_ok": 1, "p1_type": 0, "p1_pid": 22, "has_partner": True, "p2_ok": 1, "p2_type": 0, "p2_pid": 11, "my_id": 11, "frame": 100, "cli": 0x7000},
    {"p1_ok": 0, "p1_type": 0, "p1_pid": 22, "has_partner": True, "p2_ok": 1, "p2_type": 0, "p2_pid": 11, "my_id": 11, "frame": 100, "cli": 0x7000},
    {"p1_ok": 1, "p1_type": 1, "p1_pid": 22, "has_partner": True, "p2_ok": 1, "p2_type": 0, "p2_pid": 11, "my_id": 11, "frame": 100, "cli": 0x7000},
    {"p1_ok": 1, "p1_type": 0, "p1_pid": 22, "has_partner": False, "p2_ok": 1, "p2_type": 0, "p2_pid": 11, "my_id": 11, "frame": 100, "cli": 0x7000},
    {"p1_ok": 1, "p1_type": 0, "p1_pid": 22, "has_partner": True, "p2_ok": 1, "p2_type": 0, "p2_pid": 99, "my_id": 11, "frame": 100, "cli": 0x7000},
]


def make_case(rng):
    my_id = rng.randrange(1, 500)
    return {
        "p1_ok": rng.choice([0, 1, 1]),
        "p1_type": rng.choice([0, 0, 1]),
        "p1_pid": rng.randrange(1, 500),
        "has_partner": rng.choice([True, True, False]),
        "p2_ok": rng.choice([0, 1, 1]),
        "p2_type": rng.choice([0, 0, 1]),
        "p2_pid": rng.choice([my_id, my_id, my_id + 1]),
        "my_id": my_id,
        "frame": rng.randrange(0, 100000),
        "cli": rng.randrange(0x1000, 0x20000, 4),
    }


def run_case(machine, case):
    game = machine.alloc(0xB0)
    machine.w32(game + 0xA8, case["frame"])
    player = machine.alloc(0x20)
    machine.w32(player + 0xC, case["my_id"])
    partner = machine.alloc(0x20) if case["has_partner"] else 0
    pd1 = machine.alloc(0x60)
    pd2 = machine.alloc(0x60)
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case, player, partner, pd1, pd2)
        machine._oracle_rig = rig
    else:
        rig.reset(case, player, partner, pd1, pd2)
    machine.call(FUNC, ecx=game, edx=player, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return game, player, partner, (rig.log, (machine.r32(pd1 + 0x50), machine.r32(pd2 + 0x50)))


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x568640)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        game, player, partner, got = run_case(machine, case)
        want = predict(case, game, player, partner)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                game, player, partner, got = run_case(machine, case)
                if got != mutated_predict(name, case, game, player, partner):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
