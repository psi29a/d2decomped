# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0054a5d0 (srv_chat_packet_handle) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python srv_chat_packet_handle.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0054a5d0

FUN_0054a5d0 is fastcall (ECX=game, EDX=player) with (pkt, pkt_len) on the
stack (RET 8). It parses a C->S chat/whisper packet: 3 header bytes, a NUL-
terminated message (< 0x100 bytes and len+4 < pkt_len, else returns 2), and a
NUL-terminated target name (1..15 chars selects whisper mode, else broadcast).
Messages containing 0xff (or >= 0xff chars) return 0 early. Otherwise it
broadcasts/whispers via client_list_each (FUN_0052ded0) with callback
0x54a510 (whisper) or 0x54a470 (broadcast). For whispers it checks
DAT_008846e0 (squelched -> S->C 0x5a subcode 0xd) and DAT_008846e4 (not found
-> S->C 0x5a subcode 4; delivered -> S->C 0x26 echo subcode 6), returning 0.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x54A5D0
PLAYER_CLIENT = 0x5531C0
CLIENT_NAME = 0x538830
UNIT_STAT = 0x625480
CLIENT_EACH = 0x52DED0
SCMD_5A = 0x53C850
SCMD_26 = 0x53C750
CB_WHISPER = 0x54A510
CB_BCAST = 0x54A470
DAT_SQUELCH = 0x8846E0
DAT_DELIVERED = 0x8846E4
LIMIT = 15000


class Rig:
    def __init__(self, machine, case, name_ptr):
        self.reset(case, name_ptr)
        machine.hook(PLAYER_CLIENT, self.on_cli, 1)
        machine.hook(CLIENT_NAME, self.on_name, 0)
        machine.hook(UNIT_STAT, self.on_stat, 3)
        machine.hook(CLIENT_EACH, self.on_each, 1)
        machine.hook(SCMD_5A, self.on_5a, 0)
        machine.hook(SCMD_26, self.on_26, 0)

    def reset(self, case, name_ptr):
        self.case = case
        self.name_ptr = name_ptr
        self.log = []

    def on_cli(self, e):
        self.log.append(("cli", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return self.case["cli"]

    def on_name(self, e):
        self.log.append(("name", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.name_ptr

    def on_stat(self, e):
        self.log.append(("stat", e.arg(0), e.arg(1), e.arg(2)))
        return self.case["lvl"]

    def on_each(self, e):
        game = e.mu.reg_read(UC_X86_REG_ECX)
        cb = e.mu.reg_read(UC_X86_REG_EDX)
        ctx = e.arg(0)
        pkt26 = e.r32(ctx)
        sender_id = e.r32(ctx + 8)
        pkt_type = e.mu.mem_read(pkt26 + 1, 1)[0]
        self.log.append(("each", game, cb, pkt_type, sender_id))
        e.w32(DAT_SQUELCH, self.case["squelch"])
        e.w32(DAT_DELIVERED, self.case["delivered"])
        return 0

    def on_5a(self, e):
        cli = e.mu.reg_read(UC_X86_REG_ECX)
        pkt = e.mu.reg_read(UC_X86_REG_EDX)
        op, sub = e.mu.mem_read(pkt, 2)
        tgt = e.cstr(pkt + 8).encode("latin1")
        self.log.append(("5a", cli, op, sub, tgt))
        return 0

    def on_26(self, e):
        cli = e.mu.reg_read(UC_X86_REG_ECX)
        pkt = e.mu.reg_read(UC_X86_REG_EDX)
        op, sub = e.mu.mem_read(pkt, 2)
        tgt = e.cstr(pkt + 0xA).encode("latin1")
        msg = e.cstr(pkt + 0x1A).encode("latin1")
        self.log.append(("26", cli, op, sub, tgt, msg))
        return 0


def predict(case, player):
    msg = case["msg"]
    tgt = case["tgt"]
    if len(msg) >= 0x100 or len(msg) + 4 >= case["pkt_len"]:
        return 2, []
    log = [
        ("cli", player, 0x9E7),
        ("name", case["cli"]),
        ("stat", player, 0xC, 0),
    ]
    if len(msg) >= 0xFF or bytes([0xFF]) in msg:
        return 0, log
    is_whisper = 1 <= len(tgt) <= 15
    cb = CB_WHISPER if is_whisper else CB_BCAST
    ptype = 2 if is_whisper else 1
    sid = case["pid"] if (player != 0 and case["utype"] == 0) else 0xFFFFFFFF
    log.append(("each", case["game"], cb, ptype, sid))
    if is_whisper:
        if case["squelch"] != 0:
            log.append(("cli", player, 0xA2C))
            log.append(("5a", case["cli"], 0x5A, 0xD, tgt))
        elif case["delivered"] == 0:
            log.append(("cli", player, 0xA38))
            log.append(("5a", case["cli"], 0x5A, 4, tgt))
        else:
            log.append(("cli", player, 0xA46))
            log.append(("26", case["cli"], 0x26, 6, tgt, msg))
    return 0, log


MUTATIONS = {
    "len_gate_gt_only": "rejects packet only when len+4 > pkt_len instead of >=",
    "ff_not_rejected": "allows 0xff bytes in chat message",
    "cb_swapped": "swaps whisper and broadcast callbacks",
    "squelch_subcode_4": "sends subcode 4 instead of 0xd when squelched",
    "echo_skipped": "omits S->C 0x26 echo when whisper is delivered",
}


def mutated_predict(name, case, player):
    msg = case["msg"]
    tgt = case["tgt"]
    bad_len = (len(msg) + 4 > case["pkt_len"]) if name == "len_gate_gt_only" else (len(msg) + 4 >= case["pkt_len"])
    if len(msg) >= 0x100 or bad_len:
        return 2, []
    log = [
        ("cli", player, 0x9E7),
        ("name", case["cli"]),
        ("stat", player, 0xC, 0),
    ]
    if len(msg) >= 0xFF or (bytes([0xFF]) in msg and name != "ff_not_rejected"):
        return 0, log
    is_whisper = 1 <= len(tgt) <= 15
    cb = (CB_BCAST if is_whisper else CB_WHISPER) if name == "cb_swapped" else (CB_WHISPER if is_whisper else CB_BCAST)
    ptype = 2 if is_whisper else 1
    sid = case["pid"] if (player != 0 and case["utype"] == 0) else 0xFFFFFFFF
    log.append(("each", case["game"], cb, ptype, sid))
    if is_whisper:
        if case["squelch"] != 0:
            log.append(("cli", player, 0xA2C))
            log.append(("5a", case["cli"], 0x5A, 4 if name == "squelch_subcode_4" else 0xD, tgt))
        elif case["delivered"] == 0:
            log.append(("cli", player, 0xA38))
            log.append(("5a", case["cli"], 0x5A, 4, tgt))
        elif name != "echo_skipped":
            log.append(("cli", player, 0xA46))
            log.append(("26", case["cli"], 0x26, 6, tgt, msg))
    return 0, log


FIXED_CASES = [
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"hello", "tgt": b"", "pkt_len": 16, "squelch": 0, "delivered": 0},
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"hi", "tgt": b"bob", "pkt_len": 16, "squelch": 1, "delivered": 0},
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"hi", "tgt": b"bob", "pkt_len": 16, "squelch": 0, "delivered": 0},
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"hi", "tgt": b"bob", "pkt_len": 16, "squelch": 0, "delivered": 1},
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"bad" + bytes([0xFF]) + b"msg", "tgt": b"", "pkt_len": 20, "squelch": 0, "delivered": 0},
    {"game": 0x1000, "cli": 0x2000, "utype": 0, "pid": 42, "lvl": 50, "msg": b"abcd", "tgt": b"", "pkt_len": 8, "squelch": 0, "delivered": 0},
]


def make_case(rng):
    msg = rng.choice([b"a", b"hello world", b"gg", b"x" + bytes([0xFF]) + b"y", b"test123"])
    tgt = rng.choice([b"", b"", b"alice", b"bob", b"hero1"])
    pkt_len = rng.choice([len(msg) + 4, len(msg) + len(tgt) + 8])
    return {
        "game": rng.randrange(0x1000, 0x20000, 4),
        "cli": rng.randrange(0x1000, 0x20000, 4),
        "utype": rng.choice([0, 0, 1]),
        "pid": rng.randrange(1, 500),
        "lvl": rng.randrange(1, 99),
        "msg": msg,
        "tgt": tgt,
        "pkt_len": pkt_len,
        "squelch": rng.choice([0, 0, 1]),
        "delivered": rng.choice([0, 1]),
    }


def run_case(machine, case):
    player = machine.alloc(0x20)
    machine.w32(player + 0, case["utype"])
    machine.w32(player + 0xC, case["pid"])
    raw = bytes([0x15, 0x01, 0x02]) + case["msg"] + bytes(1) + case["tgt"] + bytes(1) + bytes(1) * 16
    pkt = machine.put(raw)
    name_ptr = machine.put(b"Hero" + bytes(1))
    rig = getattr(machine, "_oracle_rig", None)
    if rig is None:
        rig = Rig(machine, case, name_ptr)
        machine._oracle_rig = rig
    else:
        rig.reset(case, name_ptr)
    ret = machine.call(FUNC, pkt, case["pkt_len"], ecx=case["game"], edx=player, limit=LIMIT)
    eip = machine.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise SystemExit(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
    return player, (ret, rig.log)


def check_exe(path):
    digest = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", required=True)
    ap.add_argument("--count", type=int, default=64)
    ap.add_argument("--seed", type=int, default=0x54A5D0)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    check_exe(args.exe)

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES) + [make_case(rng) for _ in range(args.count)]
    machine = emu.Emu(args.exe)

    for i, case in enumerate(cases):
        player, got = run_case(machine, case)
        want = predict(case, player)
        if got != want:
            raise SystemExit(f"case {i} mismatch: got={got} want={want} case={case}")

    if args.mutation_check:
        for name, desc in MUTATIONS.items():
            killed = False
            for case in cases:
                player, got = run_case(machine, case)
                if got != mutated_predict(name, case, player):
                    killed = True
                    break
            if not killed:
                raise SystemExit(f"mutation survived: {name} ({desc})")
        print(f"PASS: {len(cases)} cases, {len(MUTATIONS)}/{len(MUTATIONS)} mutations killed")
    else:
        print(f"PASS: {len(cases)} cases")


if __name__ == "__main__":
    main()
