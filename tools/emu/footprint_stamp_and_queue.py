# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00550140 (footprint stamp and queue) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python footprint_stamp_and_queue.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00550140

FUN_00550140 takes ECX a unit-adjacent record pointer (no stack arguments) and does
three things in order. It resolves the room level id through FUN_0061a1b0
(room_level_id, one pushed dword), turns that into an activity index with FUN_006427f0
(level_act_index), and reads a five-entry state table via FUN_0061ab70 — which takes
its argument as a byte — handing over (saved ECX & ~0xff) | act&0xff. A flag above
0xff signed sends the function down the log-and-exit path; cases stay under that bound
and the fatal branch is documented instead of run. With a passing flag it stores the
flag's low byte at [[record]+0x14]+4, then, when the record's +0x10 dword equals 1,
stamps the unit's footprint through unit_stamp_footprint (FUN_00620A70) and queues an
event through FUN_005417D0 — the QueueEvent helper act1-end.md and combat.md already
name — with ECX the record's first dword, EDX the unit record and one computed frame
parameter in (([+0xdc]>>8) + [[record]]+0xa8 + 1). The mode gate covers both the stamp
and the queue; a gated-out exit leaves the mode word it just loaded in EAX (its own
callers examine it — zero xrefs, measured 2026-12-10), and a queued run rides the
queue helper's answer out.

The oracle hooks the five callees with their real stack cleanups (1, 1, 1, 4 and 4
dwords) and checks each call tuple in order, the stored byte read back from memory and
the returned dword. Mutants `no_store`, `gate_inverted`, `queue_frame_minus_one` and
`return_zero` plant a dropped store, an inverted mode gate, a frame parameter without
its +1 and a zeroed return; each is caught at the default count and at --count 1. A
null unit record would fault before any later check (the store dereferences it
unconditionally), so cases carry one.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x550140
ROOM_LEVEL_ID = 0x61A1B0
LEVEL_ACT_INDEX = 0x6427F0
STATE_TABLE = 0x61AB70
STAMP = 0x620A70
QUEUE = 0x5417D0
CALL_LIMIT = 800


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
        self.calls = []                # ("level"|"act"|"state"|"stamp"|"queue", tuple)
        self.answers = {}

    def install(self):
        m = self.machine

        def on_level(e):
            self.calls.append(("level", (_u32(e.arg(0)),)))
            return _u32(self.answers["level_id"])

        def on_act(e):
            self.calls.append(("act", (_u32(e.arg(0)),)))
            return _s32(self.answers["act"])

        def on_state(e):
            self.calls.append(("state", (_u32(e.arg(0)),)))
            return _s32(self.answers["flag"])

        def on_stamp(e):
            self.calls.append(("stamp", tuple(_u32(e.arg(i)) for i in range(4))))
            return 1

        def on_queue(e):
            self.calls.append(("queue", (_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                         _u32(m.mu.reg_read(UC_X86_REG_EDX)),
                                         tuple(_u32(e.arg(i)) for i in range(4)))))
            return _s32(self.answers["queue_ret"])

        m.hook(ROOM_LEVEL_ID, on_level, 1)
        m.hook(LEVEL_ACT_INDEX, on_act, 1)
        m.hook(STATE_TABLE, on_state, 1)
        m.hook(STAMP, on_stamp, 4)
        m.hook(QUEUE, on_queue, 4)


def expected(machine, cfg, claim=None):
    rec = _u32(cfg["rec"])
    flag_byte = _s32(cfg["flag"]) & 0xFF               # the store writes the flag's low byte
    want_store = flag_byte if claim != "no_store" else _u32(machine.r32(cfg["store_at"])) & 0xFF
    # 61ab70 reads its argument as a byte; T292 hands it (saved ECX & ~0xff) | act&0xff
    state_index = _u32((_u32(cfg["s"]) & 0xFFFFFF00) | (_u32(cfg["act"]) & 0xFF))
    mode_ok = _u32(machine.r32(rec + 0x10)) == 1
    gate = bool(rec) and (mode_ok if claim != "gate_inverted" else not mode_ok)
    calls = [("level", (_u32(cfg["room"]),)),
             ("act", (_u32(cfg["level_id"]),)),
             ("state", (state_index,))]
    # the gate check leaves its own loaded mode word in EAX when it exits early
    ret = _u32(machine.r32(rec + 0x10)) if rec else 0
    if gate and cfg["flag"] <= 0xFF:
        calls.append(("stamp", (rec, _u32(cfg["room"]), _u32(cfg["x"]), _u32(cfg["bits"]))))
        frame = _u32(_u32(machine.r32(cfg["rec_q"] + 0xDC) >> 8) + _u32(cfg["a_val"]) + 1
                     - (1 if claim == "queue_frame_minus_one" else 0))
        calls.append(("queue", (_u32(cfg["block"]), rec, (1, frame, 0, 0))))
        ret = _u32(cfg["queue_ret"])
    if claim == "return_zero":
        ret = 0
    return calls, want_store, ret


def verify(machine, rig, cfg, claim=None):
    want_calls, want_store, want_ret = expected(machine, cfg, claim)
    rig.calls.clear()
    rig.answers.update(level_id=cfg["level_id"], act=_s32(cfg["act"]), flag=_s32(cfg["flag"]),
                       queue_ret=_u32(cfg["queue_ret"]))
    got = machine.call(FUNC, ecx=cfg["s"], limit=CALL_LIMIT)
    if list(rig.calls) != want_calls:
        raise CaseFailure(f"calls {list(rig.calls)} want {want_calls}")
    stored = _s32(machine.r32(cfg["store_at"])) & 0xFF
    if stored != want_store:
        raise CaseFailure(f"stored byte 0x{stored:02x} want {'none' if want_store is None else f'0x{want_store:02x}'}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    rec = _u32(machine.alloc(0x28))                     # s[4]: the unit record
    store = _u32(machine.alloc(8))
    machine.w32(rec + 0x10, rng.choice((0, 1, 1)))      # the mode gate
    machine.w32(rec + 0x14, store)                      # [[record]+0x14]+4 receives the byte
    machine.mu.mem_write(store + 4, b"\xa5")            # known poison: a dropped store must leave it
    block = _u32(machine.alloc(0xB0))                   # s[0]: frame-parameter source
    rec_q = _u32(machine.alloc(0xE8))                   # s[0x10]: queue record (+0xdc read)
    machine.w32(block + 0xA8, rng.randrange(-4, 60))
    machine.w32(rec_q + 0xDC, rng.randrange(0, 0x10000) << 8 | rng.randrange(0, 256))
    s = _u32(machine.alloc(0x40))
    room = rng.randrange(1, 99)
    machine.w32(s, block)
    machine.w32(s + 4, rec)
    machine.w32(s + 8, room)                            # the word level_id receives
    machine.w32(s + 0x10, rec_q)
    x = rng.randrange(-9, 9000)                         # stamp x and bits words below
    bits = rng.randrange(0, 0xFFFF)
    machine.w32(s + 0x14, _u32(x))
    machine.w32(s + 0x18, _u32(bits))
    return dict(rec=rec, store_at=store + 4, block=block, rec_q=rec_q, s=s,
                room=room, level_id=rng.randrange(-3, 80),
                act=rng.choice((rng.randrange(-70, 700), rng.randrange(0, 256))),
                flag=rng.randrange(-64, 256), x=x, bits=bits,
                a_val=_s32(machine.r32(block + 0xA8)),
                queue_ret=rng.choice((0, 1, 0x2A)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261231)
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
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00550140 footprint_stamp_and_queue")

    if args.mutation_check:
        claims = ("no_store", "gate_inverted", "queue_frame_minus_one", "return_zero")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00550140.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()