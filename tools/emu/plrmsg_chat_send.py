# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0054a290 (plrmsg_chat_send) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python plrmsg_chat_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0054a290

FUN_0054a290 (0x0054a290..0x0054a419, 394 bytes) is fastcall(game, player) plus
two stack args (pkt, pkt_len; ret 8). Returns 3 when pkt_len is outside
[4, 0x113]. Measures pkt+3 via FUN_00413750; returns 0 if <= 0, copies up to
0x100 bytes via FUN_004135d0 and returns 2 if len >= 0x100. Copies up to 0x10
bytes from pkt+len+4, rejects strings where str_find_char (FUN_00413490) finds
0xff (returns 0), frees any existing [player+0xa4] via FUN_006611a0, allocates
a chat record via FUN_00661110, sets byte [pkt+2] via FUN_00661230, attaches it
to [player+0xa4], calls FUN_0064c040(player), sets bit 0x100 in [player+0xc4],
picks max_u32([game+0xa8]+1, FUN_006611d0(msg_obj)), schedules event 6 via
FUN_005417d0, and returns 0.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x0054A290
STRLEN_FN = 0x00413750
STRCPY_FN = 0x004135D0
FIND_CHAR_FN = 0x00413490
FREE_MSG_FN = 0x006611A0
NEW_MSG_FN = 0x00661110
SET_BYTE_FN = 0x00661230
NOTIFY_PLR_FN = 0x0064C040
GET_FRAME_FN = 0x006611D0
SCHED_EVT_FN = 0x005417D0
LIMIT = 15000


class Rig:
    def __init__(self, machine):
        self.case = None
        self.events = []
        machine.hook(STRLEN_FN, self._on_strlen, 1)
        machine.hook(STRCPY_FN, self._on_strcpy, 3)
        machine.hook(FIND_CHAR_FN, self._on_find_char, 2)
        machine.hook(FREE_MSG_FN, self._on_free_msg, 2)
        machine.hook(NEW_MSG_FN, self._on_new_msg, 3)
        machine.hook(SET_BYTE_FN, self._on_set_byte, 2)
        machine.hook(NOTIFY_PLR_FN, self._on_notify, 1)
        machine.hook(GET_FRAME_FN, self._on_get_frame, 1)
        machine.hook(SCHED_EVT_FN, self._on_sched, 4)

    def reset(self, case):
        self.case = case
        self.events = []

    def _on_strlen(self, e):
        return self.case["msg_len"] & 0xFFFFFFFF

    def _on_strcpy(self, e):
        self.events.append(("strcpy", e.arg(2)))
        return e.arg(0)

    def _on_find_char(self, e):
        self.events.append(("find_char", e.arg(1)))
        return self.case["bad_char"]

    def _on_free_msg(self, e):
        self.events.append(("free_msg", e.arg(0), e.arg(1)))
        return 0

    def _on_new_msg(self, e):
        self.events.append(("new_msg", e.arg(0), e.arg(2)))
        return self.case["new_msg_ptr"]

    def _on_set_byte(self, e):
        self.events.append(("set_byte", e.arg(0), e.arg(1)))
        return 0

    def _on_notify(self, e):
        self.events.append(("notify", e.arg(0)))
        return 0

    def _on_get_frame(self, e):
        self.events.append(("get_frame", e.arg(0)))
        return self.case["obj_frame"]

    def _on_sched(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("sched", ecx, edx, e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0


def run_case(machine, rig, case):
    rig.reset(case)
    game = machine.alloc(0x100)
    machine.w32(game + 0x1C, 0x7001)
    machine.w32(game + 0xA8, case["game_frame"])
    player = machine.alloc(0x100) if case["has_player"] else 0
    if player:
        machine.w32(player + 0xA4, case["old_msg"])
        machine.w32(player + 0xC4, case["old_flags"])
    pkt = machine.alloc(0x140)
    machine.mu.mem_write(pkt + 2, bytes([case["pkt_b2"]]))
    eax = machine.call(
        FUNC,
        pkt, case["pkt_len"],
        ecx=game,
        edx=player,
        limit=LIMIT,
        require_return=True,
    )
    return {
        "ret": eax,
        "events": rig.events,
        "plr_msg": machine.r32(player + 0xA4) if player else None,
        "plr_flags": machine.r32(player + 0xC4) if player else None,
        "game": game,
        "player": player,
    }


def predict(case, game, player):
    if ((case["pkt_len"] - 4) & 0xFFFFFFFF) > 0x10F:
        return 3, [], (case["old_msg"] if player else None), (case["old_flags"] if player else None)
    if case["msg_len"] <= 0:
        return 0, [], (case["old_msg"] if player else None), (case["old_flags"] if player else None)
    events = [("strcpy", 0x100)]
    if case["msg_len"] >= 0x100:
        return 2, events, (case["old_msg"] if player else None), (case["old_flags"] if player else None)
    events.append(("strcpy", 0x10))
    events.append(("find_char", 0xFFFFFFFF))
    if case["bad_char"] != 0:
        return 0, events, (case["old_msg"] if player else None), (case["old_flags"] if player else None)
    plr_msg = case["old_msg"] if player else None
    plr_flags = case["old_flags"] if player else None
    if player and case["old_msg"] != 0:
        events.append(("free_msg", 0x7001, case["old_msg"]))
        plr_msg = 0
    events.append(("new_msg", 0x7001, case["game_frame"]))
    if case["new_msg_ptr"] == 0:
        return 0, events, plr_msg, plr_flags
    events.append(("set_byte", case["new_msg_ptr"], case["pkt_b2"]))
    if player:
        plr_msg = case["new_msg_ptr"]
    events.append(("notify", player))
    if player:
        plr_flags |= 0x100
    min_frame = (case["game_frame"] + 1) & 0xFFFFFFFF
    events.append(("get_frame", case["new_msg_ptr"]))
    if min_frame > case["obj_frame"]:
        chosen = min_frame
    else:
        events.append(("get_frame", case["new_msg_ptr"]))
        chosen = case["obj_frame"]
    events.append(("sched", game, player, 6, chosen, 0, 0))
    return 0, events, plr_msg, plr_flags


def mutated_predict(name, case, game, player):
    ret, events, plr_msg, plr_flags = predict(case, game, player)
    if name == "allow_len_3" and case["pkt_len"] == 3:
        return 0, [], plr_msg, plr_flags
    if name == "allow_msg_256" and case["pkt_len"] == 20 and case["msg_len"] == 0x100:
        return 0, events, plr_msg, plr_flags
    if name == "skip_free_old" and player and case["old_msg"] != 0 and any(ev[0] == "free_msg" for ev in events):
        return ret, [ev for ev in events if ev[0] != "free_msg"], plr_msg, plr_flags
    if name == "skip_flag_or" and player and case["new_msg_ptr"] != 0 and ret == 0 and any(ev[0] == "sched" for ev in events):
        return ret, events, plr_msg, case["old_flags"]
    if name == "always_game_frame" and any(ev[0] == "sched" for ev in events):
        evs = [
            ("sched", ev[1], ev[2], ev[3], (case["game_frame"] + 1) & 0xFFFFFFFF, ev[5], ev[6]) if ev[0] == "sched" else ev
            for ev in events
        ]
        return ret, evs, plr_msg, plr_flags
    if name == "ignore_bad_char" and case["bad_char"] != 0 and 4 <= case["pkt_len"] <= 0x113 and 0 < case["msg_len"] < 0x100:
        return ret, events + [("new_msg", 0x7001, case["game_frame"])], plr_msg, plr_flags
    return ret, events, plr_msg, plr_flags


MUTATIONS = {
    "allow_len_3": "accepts pkt_len == 3 instead of returning 3",
    "allow_msg_256": "accepts msg_len == 0x100 instead of returning 2",
    "skip_free_old": "does not free existing [player+0xa4]",
    "skip_flag_or": "does not set 0x100 bit in [player+0xc4]",
    "always_game_frame": "uses game_frame+1 even when obj_frame >= game_frame+1",
    "ignore_bad_char": "proceeds even when str_find_char finds 0xff",
}

FIXED_CASES = [
    {"pkt_len": 3, "msg_len": 5, "bad_char": 0, "has_player": True, "old_msg": 0, "old_flags": 0, "pkt_b2": 1,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 50},
    {"pkt_len": 0x114, "msg_len": 5, "bad_char": 0, "has_player": True, "old_msg": 0, "old_flags": 0, "pkt_b2": 1,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 50},
    {"pkt_len": 20, "msg_len": 0x100, "bad_char": 0, "has_player": True, "old_msg": 0, "old_flags": 0, "pkt_b2": 1,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 50},
    {"pkt_len": 20, "msg_len": 10, "bad_char": 1, "has_player": True, "old_msg": 0, "old_flags": 0, "pkt_b2": 1,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 50},
    {"pkt_len": 20, "msg_len": 10, "bad_char": 0, "has_player": True, "old_msg": 0x8888, "old_flags": 0x10, "pkt_b2": 7,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 50},
    {"pkt_len": 20, "msg_len": 10, "bad_char": 0, "has_player": True, "old_msg": 0, "old_flags": 0, "pkt_b2": 3,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 250},
    {"pkt_len": 20, "msg_len": 10, "bad_char": 0, "has_player": False, "old_msg": 0, "old_flags": 0, "pkt_b2": 9,
     "game_frame": 100, "new_msg_ptr": 0x9000, "obj_frame": 101},
]


def make_case(rng):
    return {
        "pkt_len": rng.choice([0, 3, 4, 20, 0x113, 0x114]),
        "msg_len": rng.choice([-1, 0, 1, 15, 0xFF, 0x100]),
        "bad_char": rng.choice([0, 0, 1]),
        "has_player": rng.choice([True, True, False]),
        "old_msg": rng.choice([0, 0x8000]),
        "old_flags": rng.choice([0, 0x10, 0x100]),
        "pkt_b2": rng.randint(0, 255),
        "game_frame": rng.choice([0, 100, 500]),
        "new_msg_ptr": rng.choice([0, 0x9000, 0x9000]),
        "obj_frame": rng.choice([50, 101, 200, 600]),
    }


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=479)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    rig = Rig(machine)
    actuals = []
    fails = []
    for idx, case in enumerate(cases):
        got = run_case(machine, rig, case)
        actual = (got["ret"], got["events"], got["plr_msg"], got["plr_flags"])
        exp = predict(case, got["game"], got["player"])
        actuals.append((case, got["game"], got["player"], actual))
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, c, g, p) != a for c, g, p, a in actuals):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: plrmsg_chat_send ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
