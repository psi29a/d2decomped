#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0049c6c0: Send waypoint close packet (0x49) once if player has a room.

    cd tools/emu && .venv/bin/python waypoint_panel_close_send.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 0049c6c0
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0049C6C0
CLIENT_PLAYER = 0x00463DD0
UNIT_ROOM = 0x00620BB0
SEND_9B = 0x004786A0
G_WP_ID = 0x007BF07D
G_CLOSED = 0x007BF085
CALL_LIMIT = 20000

CLAIMS = (
    "skip_closed_guard",
    "skip_player_null_check",
    "skip_room_null_check",
    "wrong_cmd_byte",
    "wrong_dest_level_arg",
    "skip_set_closed_flag",
)


def model(closed_in, wp_id, player1, player2, room, defect=None):
    events = []
    closed = closed_in & 0xFF
    if closed != 0 and defect != "skip_closed_guard":
        return (closed, tuple(events))
    events.append(("client_player",))
    if player1 == 0 and defect != "skip_player_null_check":
        return (closed, tuple(events))
    events.append(("client_player",))
    events.append(("unit_room", player2))
    if room == 0 and defect != "skip_room_null_check":
        return (closed, tuple(events))
    cmd = 0x4A if defect == "wrong_cmd_byte" else 0x49
    dest = 1 if defect == "wrong_dest_level_arg" else 0
    events.append(("send_9b", cmd, wp_id, dest))
    if defect != "skip_set_closed_flag":
        closed = 1
    return (closed, tuple(events))


def fixed_cases():
    return [
        (1, 0x11223344, 0x100, 0x100, 0x200),
        (0, 0x11223344, 0x000, 0x100, 0x200),
        (0, 0x11223344, 0x100, 0x100, 0x000),
        (0, 0x11223344, 0x100, 0x101, 0x200),
        (0, 0xDEADBEEF, 0x555, 0x555, 0x999),
        (2, 0xCAFEBABE, 0x100, 0x100, 0x200),
    ]


def gen_cases(count, seed):
    rng = random.Random(seed)
    cases = list(fixed_cases())
    for _ in range(count):
        closed_in = rng.choice((0, 0, 1, 2))
        wp_id = rng.getrandbits(32)
        p1 = rng.choice((0, rng.getrandbits(32) | 1))
        p2 = p1 if rng.random() < 0.7 else rng.getrandbits(32)
        room = rng.choice((0, rng.getrandbits(32) | 1))
        cases.append((closed_in, wp_id, p1, p2, room))
    return cases


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=40)
    ap.add_argument("--seed", type=int, default=0x49C6C0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()

    sha = hashlib.sha256(Path(args.exe).read_bytes()).hexdigest()
    assert sha == GAME_SHA256, f"unexpected game.exe sha256: {sha}"

    machine = emu.Emu(args.exe)
    state = {"events": [], "players": [], "room": 0}

    def on_player(e):
        state["events"].append(("client_player",))
        return state["players"].pop(0)

    def on_room(e):
        state["events"].append(("unit_room", e.arg(0)))
        return state["room"]

    def on_send(e):
        cl = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        state["events"].append(("send_9b", cl, edx, e.arg(0)))
        return 0

    machine.hook(CLIENT_PLAYER, on_player, 0)
    machine.hook(UNIT_ROOM, on_room, 1)
    machine.hook(SEND_9B, on_send, 1)

    cases = gen_cases(args.count, args.seed)
    actuals = []
    for closed_in, wp_id, p1, p2, room in cases:
        machine.mu.mem_write(G_CLOSED, bytes([closed_in & 0xFF]))
        machine.w32(G_WP_ID, wp_id)
        state["events"].clear()
        state["players"] = [p1, p2]
        state["room"] = room
        machine.call(FUNC, limit=CALL_LIMIT)
        closed_out = machine.mu.mem_read(G_CLOSED, 1)[0]
        actuals.append((closed_out, tuple(state["events"])))

    for idx, (c, act) in enumerate(zip(cases, actuals, strict=True)):
        exp = model(*c)
        assert act == exp, f"case {idx} mismatch: actual={act} expected={exp}"

    if args.mutation_check:
        for defect in CLAIMS:
            caught = any(
                act != model(*c, defect=defect)
                for c, act in zip(cases, actuals, strict=True)
            )
            assert caught, f"mutation not caught: {defect}"

    print(
        f"OK: {len(cases)} cases, {len(CLAIMS)} mutations"
        if args.mutation_check
        else f"OK: {len(cases)} cases"
    )


if __name__ == "__main__":
    main()
