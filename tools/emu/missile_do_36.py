# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005b0a40 (missile do 36) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python missile_do_36.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005b0a40

FUN_005b0a40 is table slot 36 of the pSrvDoFunc base 0x73c768 (data ref at
0x73c7f8). It takes ECX the game and EDX the holder, saves both in EDI and ESI, and
ends with a tail jmp into FUN_005ae1f0 that answers for the function. There is no row
lookup and no null test: two getter calls happen on entry unconditionally -
FUN_0064a380(holder), the srvdata word +0x10 reader, then FUN_0064a730(holder), the
target-x reader at srvdata +0x28.

The body runs only when the target x is zero and the first getter's answer is at most
100 (signed): d2d_missile_set_data_28(holder, 1) records the word, FUN_00620bb0 (unit
room) fetches the holder's room, FUN_005444b0(game, 0x24) searches the game's list for
a kind-36 entry, and when that search answers non-zero FUN_0058e920 fires at the
holder. Whatever the search answer, d2d room flag helper FUN_0061aed0(room, 1) marks
the holder's room afterwards; both paths merge into the tail jmp.

The stack balances exactly: ten dwords are pushed on the body path and each hooked
callee pops what was staged for it, which is what lets the tail jmp land back at the
caller's return address. The oracle hooks all eight callees plus the tail step and
checks every tuple against the model below; mutants cover both gate edges, the search
gate, the always-run room flag, the recorded word and the tail registers.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5B0A40
GET_WORD_10 = 0x64A380
TARGET_X = 0x64A730
SET_D28 = 0x64A710
ROOM_GET = 0x620BB0
SEARCH = 0x5444B0
FX_SPAWN = 0x58E920
ROOM_FLAG = 0x61AED0
TAIL_STEP = 0x5AE1F0
CALL_LIMIT = 600


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.gets = []
        self.xs = []
        self.d28 = []
        self.rooms = []
        self.searches = []
        self.fx = []
        self.flags = []
        self.tail_calls = []
        self.v10 = 7
        self.tx = 0
        self.room = 0x900
        self.found = 1
        self.tail_answer = 4

    def install(self):
        m = self.machine

        def on_get(e):
            self.gets.append(_u32(e.arg(0)))
            return _s32(self.v10) & 0xFFFFFFFF

        def on_x(e):
            self.xs.append(_u32(e.arg(0)))
            return _s32(self.tx) & 0xFFFFFFFF

        def on_d28(e):
            self.d28.append((_u32(e.arg(0)), _s32(e.arg(1))))
            return 6

        def on_room(e):
            self.rooms.append(_u32(e.arg(0)))
            return _s32(self.room) & 0xFFFFFFFF

        def on_search(e):
            self.searches.append((_u32(e.arg(0)), _s32(e.arg(1))))
            return _s32(self.found) & 0xFFFFFFFF

        def on_fx(e):
            self.fx.append((_u32(e.arg(0)),
                            _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return 8

        def on_flag(e):
            self.flags.append((_s32(e.arg(0)), _s32(e.arg(1))))
            return 0

        def on_tail(e):
            self.tail_calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return _s32(self.tail_answer) & 0xFFFFFFFF

        m.hook(GET_WORD_10, on_get, 1)
        m.hook(TARGET_X, on_x, 1)
        m.hook(SET_D28, on_d28, 2)
        m.hook(ROOM_GET, on_room, 1)
        m.hook(SEARCH, on_search, 2)
        m.hook(FX_SPAWN, on_fx, 1)
        m.hook(ROOM_FLAG, on_flag, 2)
        m.hook(TAIL_STEP, on_tail, 0)

    def run(self, game, holder):
        for lst in (self.gets, self.xs, self.d28, self.rooms, self.searches,
                    self.fx, self.flags, self.tail_calls):
            lst.clear()
        return _u32(self.machine.call(FUNC, ecx=game, edx=holder, limit=CALL_LIMIT))


def expected(cfg, claim=None):
    """All call tuples plus the returned dword."""
    game, holder = cfg["game"], cfg["holder"]
    gate_x = cfg["tx"] != 0 and claim != "tx_gate_ignored"
    gate_v = _s32(cfg["v10"]) > 0x64 and claim != "limit_includes_101"
    if claim == "tail_registers_swapped":
        tail = [(holder, game)]
    else:
        tail = [(game, holder)]
    if gate_x or gate_v:
        return [holder], [holder], [], [], [], [], [], tail, _u32(cfg["tail_answer"])

    d28_value = 2 if claim == "d28_word_wrong" else 1
    fx = [(holder, cfg["room"] & 0xFFFFFFFF)] if cfg["found"] or claim == "zero_search_still_spawns" else []
    flags = ([(cfg["room"], 1)] if cfg["found"] or claim != "flag_inside_search_gate"
             else [])
    return ([holder], [holder], [(holder, d28_value)], [(holder)],
            [(game, 0x24)], fx, flags, tail, _u32(cfg["tail_answer"]))


def verify(machine, rig, cfg, claim=None):
    (want_gets, want_xs, want_d28, want_rooms, want_searches, want_fx, want_flags,
     want_tail, want_ret) = expected(cfg, claim)
    rig.v10 = cfg["v10"]
    rig.tx = cfg["tx"]
    rig.room = cfg["room"]
    rig.found = cfg["found"]
    rig.tail_answer = cfg["tail_answer"]
    got = rig.run(cfg["game"], cfg["holder"])
    checks = (("gets", rig.gets, want_gets), ("xs", rig.xs, want_xs),
              ("d28", rig.d28, want_d28), ("rooms", rig.rooms, want_rooms),
              ("searches", rig.searches, want_searches), ("fx", rig.fx, want_fx),
              ("flags", rig.flags, want_flags), ("tail", rig.tail_calls, want_tail))
    for name, got_l, want_l in checks:
        if list(got_l) != want_l:
            raise CaseFailure(f"{name} calls {got_l} want {want_l}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    game = machine.alloc(8)
    holder = machine.alloc(8)
    return dict(game=game, holder=holder,
                v10=rng.choice([rng.randrange(-50, 160), 0x64, 0x65, -1]),
                tx=rng.choice([0, rng.randrange(1, 40), -3]),
                room=_u32(machine.alloc(8)),
                found=rng.choice([0, rng.randrange(1, 9)]),
                tail_answer=rng.randrange(-6, 40))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (v10={cfg['v10']}, tx={cfg['tx']}, "
                             f"found={cfg['found']}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005b0a40 missile_do_36")

    if args.mutation_check:
        claims = ("tx_gate_ignored", "limit_includes_101", "zero_search_still_spawns",
                  "flag_inside_search_gate", "d28_word_wrong", "tail_registers_swapped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                if claim == "tx_gate_ignored":
                    cfg["tx"] = 5
                elif claim == "limit_includes_101":
                    cfg["v10"] = 0x65
                elif claim in ("zero_search_still_spawns", "flag_inside_search_gate"):
                    cfg["found"] = 0
                elif claim == "d28_word_wrong":
                    pass
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005b0a40.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()