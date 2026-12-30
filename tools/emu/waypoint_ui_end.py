# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0049c700 (waypoint_ui_end) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python waypoint_ui_end.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0049c700

FUN_0049c700 takes no arguments and tail-jumps to waypoint_ui_free_sprites
(FUN_0049c650). When byte DAT_007bf085 is 0, client_player (FUN_00463dd0) is
non-null, and unit_room (FUN_00620bb0) of client_player is non-null, it calls
FUN_004786a0 with CL=0x49, EDX=DAT_007bf07d, stack=(0,) and sets DAT_007bf085
to 1. Next, if dword DAT_007bf081 is non-null, it calls FUN_00660fd0(0, handle),
clears DAT_007bf081 to 0, and tail-jumps to FUN_0049c650.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x49C700
CLIENT_PLAYER = 0x463DD0
UNIT_ROOM = 0x620BB0
SEND_CMD = 0x4786A0
FREE_OBJ = 0x660FD0
FREE_SPRITES = 0x49C650
DAT_WP_ID = 0x7BF07D
DAT_HANDLE = 0x7BF081
DAT_CLOSED = 0x7BF085
LIMIT = 1500


class Rig:
    def __init__(self, machine, player, room):
        self.reset(player, room)
        machine.hook(CLIENT_PLAYER, self.on_player, 0)
        machine.hook(UNIT_ROOM, self.on_room, 1)
        machine.hook(SEND_CMD, self.on_send, 1)
        machine.hook(FREE_OBJ, self.on_free_obj, 2)
        machine.hook(FREE_SPRITES, self.on_free_sprites, 0)

    def reset(self, player, room):
        self.player = player
        self.room = room
        self.log = []

    def on_player(self, e):
        self.log.append(("player",))
        return self.player

    def on_room(self, e):
        self.log.append(("room", e.arg(0)))
        return self.room

    def on_send(self, e):
        cl = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.log.append(("send", cl, edx, e.arg(0)))
        return 0

    def on_free_obj(self, e):
        self.log.append(("free_obj", e.arg(0), e.arg(1)))
        return 0

    def on_free_sprites(self, e):
        self.log.append(("free_sprites",))
        return 0


def predict(case):
    log = []
    closed = case["closed"]
    if closed == 0:
        log.append(("player",))
        if case["player"] != 0:
            log.append(("player",))
            log.append(("room", case["player"]))
            if case["room"] != 0:
                log.append(("send", 0x49, case["wp_id"], 0))
                closed = 1
    if case["handle"] != 0:
        log.append(("free_obj", 0, case["handle"]))
    log.append(("free_sprites",))
    return log, closed, 0


MUTATIONS = {
    "closed_gate_ignored": "sends 0x49 even when DAT_007bf085 is already nonzero",
    "null_room_still_sends": "sends 0x49 even when unit_room returns 0",
    "closed_not_set": "does not set DAT_007bf085 to 1 after sending",
    "null_handle_freed": "calls FUN_00660fd0 even when handle is 0",
    "handle_not_cleared": "leaves DAT_007bf081 uncleared",
}


def mutated_predict(name, case):
    log = []
    closed = case["closed"]
    if closed == 0 or name == "closed_gate_ignored":
        log.append(("player",))
        if case["player"] != 0:
            log.append(("player",))
            log.append(("room", case["player"]))
            if case["room"] != 0 or name == "null_room_still_sends":
                log.append(("send", 0x49, case["wp_id"], 0))
                if name != "closed_not_set":
                    closed = 1
    if case["handle"] != 0 or name == "null_handle_freed":
        log.append(("free_obj", 0, case["handle"]))
    log.append(("free_sprites",))
    end_handle = case["handle"] if name == "handle_not_cleared" else 0
    return log, closed, end_handle


FIXED_CASES = [
    {"closed": 0, "player": 0x1000, "room": 0x2000, "wp_id": 0x55, "handle": 0x3000},
    {"closed": 1, "player": 0x1000, "room": 0x2000, "wp_id": 0x55, "handle": 0x3000},
    {"closed": 0, "player": 0x1000, "room": 0, "wp_id": 0x66, "handle": 0},
    {"closed": 0, "player": 0, "room": 0x2000, "wp_id": 0x77, "handle": 0x4000},
]


def make_case(rng):
    return {
        "closed": rng.choice([0, 0, 1]),
        "player": rng.choice([0, 0x1000, rng.randrange(0x1000, 0x20000, 4)]),
        "room": rng.choice([0, 0x2000, rng.randrange(0x1000, 0x20000, 4)]),
        "wp_id": rng.randrange(1 << 32),
        "handle": rng.choice([0, 0x3000, rng.randrange(0x1000, 0x20000, 4)]),
    }


def run_case(machine, case):
    machine.w32(DAT_WP_ID, case["wp_id"])
    machine.w32(DAT_HANDLE, case["handle"])
    machine.mu.mem_write(DAT_CLOSED, bytes([case["closed"]]))
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case["player"], case["room"])
        machine._oracle_rig = rig
    else:
        rig.reset(case["player"], case["room"])
    machine.call(FUNC, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    closed = machine.mu.mem_read(DAT_CLOSED, 1)[0]
    handle = machine.r32(DAT_HANDLE)
    return rig.log, closed, handle


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x49C700)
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
