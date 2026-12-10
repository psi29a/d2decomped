# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005dcef9 (rooms near player scan) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python rooms_near_player_scan.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005dcef9

FUN_005dcef9 is the body of a unit-search entry whose recorded "caller" (the
CONDITIONAL_JUMP xref XrefsTo reported) is a fall-through from FUN_005dcee0's prologue:
EAX arrives in the register, four dwords at [EBP+8]/[EBP+0xc]/[EBP+0x10]/[EBP+0x14] are
the frame args, and EBP is the outer function's — so the oracle sets EBP itself on a
fake frame whose +4 slot holds RET_MAGIC. The two dwords it passes to FUN_00619790 (near
rooms; act5_search.py hooks it the same way) are output pointers: a room-list pointer at
[EBP-0xc] and its count at [EBP-8].

Below that count it walks each room entry twice over: the dword at +0x78 is the room's
unit count, the array pointer at +0x48 indexes its units; each unit goes through
FUN_00537860 (client-player unit, one-dword stack argument plus a zero flag — two dwords
of cleanup) and, when that answer is nonzero, through the function-pointer parameter at
[EBP+0x14] with ECX/EDX from the frame's first two dwords and the client lookup's result
plus the third dword pushed as its stack args. The first nonzero callback answer ends the
scan and rides out; running past every room returns zero.

The oracle hooks near rooms (three-dword cleanup), the client lookup (two) and a scratch
function address that no other code path executes in this process (FUN_005dd220, hooked
here so the callback slot's answer is synthetic). It simulates both loops against the
model and compares every call tuple — room iteration order, unit pointers, client answers
popped in order — plus the returned dword. Mutants `inner_bound_ge`, `client_inverted`
and `cb_result_ignored` plant an extra inner iteration, swapped truth for the client
answer and a dropped early return; each is caught at the default count and at --count 1.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5DCEF9
NEAR_ROOMS = 0x619790
CLIENT_UNIT = 0x537860
CB_SCRATCH = 0x5DD220          # hooked so no real body runs; nothing else reaches it here
SEQ_LEN = 64                   # client answers pre-generated, popped in call order
CALL_LIMIT = 4000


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
        self.rooms_calls = []
        self.client_calls = []
        self.cb_calls = []
        self.room_list = 0
        self.room_count = 0
        self.clients = []          # cfg values, popped in call order
        self.client_index = 0
        self.cb_ret = 0

    def install(self):
        m = self.machine

        def on_near_rooms(e):
            self.rooms_calls.append(_s32(e.arg(0)))
            e.w32(e.arg(1), _u32(self.room_list))
            e.w32(e.arg(2), _u32(self.room_count))
            return 0

        def on_client(e):
            self.client_calls.append(_s32(e.arg(0)))
            value = self.clients[self.client_index] if self.client_index < len(self.clients) else 0
            self.client_index += 1
            return _u32(value)

        def on_cb(e):
            self.cb_calls.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)), _u32(m.mu.reg_read(UC_X86_REG_EDX)),
                                  _s32(e.arg(0)), _s32(e.arg(1))))
            return _u32(self.cb_ret)

        m.hook(NEAR_ROOMS, on_near_rooms, 3)
        m.hook(CLIENT_UNIT, on_client, 2)
        m.hook(CB_SCRATCH, on_cb, 2)


def simulate(cfg, claim=None):
    """The game's two loops; returns (client calls, cb calls, return value).

    A claim replants one porting defect in the walk itself: `inner_bound_ge` steps one
    iteration too many per room, `client_inverted` flips the client answer's truth and
    `cb_result_ignored` drops the early return."""
    clients, cb_calls = [], []
    for i in range(len(cfg["rooms"])):
        inner = _u32(cfg["unit_counts"][i]) + (1 if claim == "inner_bound_ge" else 0)
        for j in range(inner):
            unit = cfg["units"][i][j] if j < len(cfg["units"][i]) else 0x5A5A
            value = cfg["client_seq"][len(clients)] if len(clients) < SEQ_LEN else 0
            clients.append(unit)
            hit = (value == 0) if claim == "client_inverted" else bool(value)
            if not hit:
                continue
            cb_calls.append((cfg["argA"], cfg["argB"], value, cfg["argC"]))   # the pushed client result, then [ebp+0x10]
            if cfg["cb_ret"] and claim != "cb_result_ignored":
                return clients, cb_calls, _u32(cfg["cb_ret"])
    return clients, cb_calls, 0


def expected(cfg, claim=None):
    return simulate(cfg, claim)


def verify(machine, rig, cfg, claim=None):
    want_clients, want_cb, want_ret = expected(cfg, claim)
    rig.rooms_calls.clear()
    rig.client_calls.clear()
    rig.cb_calls.clear()
    rig.room_list = _u32(cfg["room_list_ptr"]) if cfg["rooms"] else 0
    rig.room_count = len(cfg["rooms"])
    rig.clients = cfg["client_seq"]
    rig.client_index = 0
    rig.cb_ret = _s32(cfg["cb_ret"])
    frame = _u32(machine.alloc(0x40))
    machine.w32(frame + 4, emu.RET_MAGIC)
    machine.w32(frame + 8, _u32(cfg["argA"]))
    machine.w32(frame + 12, _u32(cfg["argB"]))
    machine.w32(frame + 16, _u32(cfg["argC"]))
    machine.w32(frame + 20, CB_SCRATCH)
    got = machine.call(FUNC, regs={"EBP": frame, "EAX": _u32(cfg["query"])}, limit=CALL_LIMIT)
    if rig.rooms_calls != [_s32(cfg["query"])]:
        raise CaseFailure(f"near rooms calls {rig.rooms_calls} want {[cfg['query']]}")
    if list(rig.client_calls) != want_clients:
        raise CaseFailure(f"client calls {list(rig.client_calls)} want {want_clients}")
    if list(rig.cb_calls) != want_cb:
        raise CaseFailure(f"cb calls {list(rig.cb_calls)} want {want_cb}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want 0x{_u32(want_ret):08x}")


def make_case(machine, seed):
    rng = random.Random(seed)
    rooms, unit_counts, units = [], [], []
    for _ in range(rng.randrange(0, 4)):
        room = _u32(machine.alloc(0x100))
        count = rng.randrange(0, 4)
        ptrs = [_u32(machine.alloc(8)) for _ in range(max(count, 1))]
        array = _u32(machine.alloc(4 * max(count, 1)))
        for j, ptr in enumerate(ptrs[:count]):         # the +0x48 array holds one pointer per unit
            machine.w32(array + 4 * j, ptr)
        machine.w32(room + 0x48, array)
        machine.w32(room + 0x78, _u32(count))
        rooms.append(room)
        unit_counts.append(count)
        units.append(ptrs[:count])
    room_list = _u32(machine.alloc(4 * max(len(rooms), 1)))
    for j, room in enumerate(rooms):                   # the hook's list output buffer
        machine.w32(room_list + 4 * j, room)
    return dict(rooms=rooms, unit_counts=unit_counts, units=units,
                room_list_ptr=room_list,
                query=rng.randrange(-9, 900),
                argA=_u32(machine.alloc(8)), argB=_u32(machine.alloc(8)),
                argC=rng.randrange(-5, 500), cb_ret=rng.choice((-1, 0, 1, 7)),
                client_seq=[rng.randrange(0, 0xFFFF) for _ in range(SEQ_LEN)])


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
    print(f"ok: {made} cases for FUN_005dcef9 rooms_near_player_scan")

    if args.mutation_check:
        claims = ("inner_bound_ge", "client_inverted", "cb_result_ignored")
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
            print(f"caught FUN_005dcef9.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()