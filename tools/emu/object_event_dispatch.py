# SPDX-License-Identifier: GPL-3.0-or-later
"""The object-event dispatcher: one event code in, a short list of helper calls out.

Run: uv run python object_event_dispatch.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 005449e0

`FUN_005449e0` (0x5449e0..0x544d9c) is the object-event dispatcher the quest
docs cite ("Object event N for class C"). It takes no stack arguments: ECX =
the context whose object list sits at +0x10f4, EDX = the event, whose +4 word
is the code (-1 when the event pointer is null). It calls unit_roomtype on the
event first (one stack argument), then dispatches: a compare chain for codes
below 0xbd/0x16f, two more compares in (0xbd, 0x170), and a byte-mapped jump
table over 0x173..0x1dc. Most arms walk the context's object list (type dword
at +0, next pointer at +0xf4) for one type value and call one helper on the
match; three table codes call helpers directly with ECX = context, EDX =
event. The 0x83 arm is the only one that can make two calls: an optional
FUN_00624690 (the event's +0x10 word == 1) then a level-id compare (0x4c ->
FUN_005b23c0 with (0x12d,1,-1,0), 0x6c -> FUN_005b5750).

The oracle runs the function with all twenty callees hooked. Each hook
records target, ECX, EDX and any stack arguments; unit_roomtype/room_level_id/
level_act_index answer from the case so every arm can run. Checks: the
recorded event list equals a transcription of the dispatch, including the
register state each call site leaves behind (the 0x83 arm loads ECX with the
event before its helpers; walk arms leave it on the matched object). Ten
planted deviations are caught by --mutation-check.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5449E0
UNIT_ROOM = 0x620BB0           # head call: unit_roomtype(event), result kept in EBX
ROOM_LEVEL_ID = 0x61A1B0       # (room) -> level id, one stack argument
LEVEL_ACT_INDEX = 0x6427F0     # (level id) -> act byte, one stack argument
QUEST_HELPER = 0x5B23C0        # called with (0x12d, 1, -1, 0), four stack arguments
INNER_CALL = 0x624690          # called with (event, 2) in the 0x83 arm

# target: stack dwords the call pushes, i.e. what the stub pops after returning.
NSTACK = {UNIT_ROOM: 1, ROOM_LEVEL_ID: 1, LEVEL_ACT_INDEX: 1, QUEST_HELPER: 4, INNER_CALL: 2}
CALLEES = [UNIT_ROOM, INNER_CALL, ROOM_LEVEL_ID, QUEST_HELPER, 0x593290, LEVEL_ACT_INDEX,
           0x59B710, 0x5942C0, 0x588CA0, 0x58A730, 0x5BCAC0, 0x594630, 0x5B85E0,
           0x5B6710, 0x58C0E0, 0x589540, 0x58B940, 0x58A500, 0x5956C0, 0x5B5750]

# The jump table over 0x173..0x1dc (byte map at 0x544dbc, dwords at 0x544da0).
TABLE_MAP = {0x173: ("walk", 5, 0x5956C0), 0x178: ("walk", 0x18, 0x5B6710),
             0x1cb: ("direct", 0x58B940), 0x1cc: ("direct", 0x58A500),
             0x1cd: ("direct", 0x589540), 0x1da: ("walk", 0x23, 0x58C0E0),
             0x1db: ("walk", 0x23, 0x58C0E0), 0x1dc: ("walk", 0x23, 0x58C0E0)}


class CaseFailure(Exception):
    pass


class Case:
    def __init__(self, code, flag, types, level_id, act, room_result):
        self.code = code
        self.flag = flag
        self.types = types              # the object list's type words, in order
        self.level_id = level_id
        self.act = act
        self.room_result = room_result  # what unit_roomtype answers


def make_case(rng):
    pool = [0x4, 0xb, 0x10, 0x14, 0x18, 0x20, 0x21, 0x23, 5]
    types = [rng.choice(pool) if rng.random() < 0.6 else rng.randrange(0x30) for _ in range(rng.randrange(4))]
    code = rng.choice([rng.randrange(-2, 0x1DD), rng.randrange(-2, 0x1DD), *TABLE_MAP,
                       0x1a, 0x7a, 0x83, 0xbd, 0x16f, 0x10c, 0x155])
    return Case(code, rng.randrange(2), types, rng.randrange(0x200), rng.randrange(2),
                rng.randrange(1, 0xFFFF) if rng.random() < 0.9 else 0)


class Rig:
    """Runs the real dispatcher with every callee hooked; records what it hands over."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.events = []
        self.case = None
        for addr in CALLEES:
            self.machine.hook(addr, lambda e, t=addr: self.on_call(e, t), NSTACK.get(addr, 0))
        # One fixture per rig: the guest heap never reclaims, so a per-case alloc
        # exhausts it long before a large --count finishes.
        self.p1 = self.machine.alloc(0x1100)
        self.p2 = self.machine.alloc(0x20)
        self.objs = [self.machine.alloc(0xF8) for _ in range(4)]   # make_case builds at most three
        self.head = self.machine.alloc(8)

    def on_call(self, e, target):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        args = tuple(e.arg(i) for i in range(NSTACK.get(target, 0)))
        self.events.append(("call", target, ecx, edx, args))
        if target == UNIT_ROOM:
            return self.case.room_result
        if target == ROOM_LEVEL_ID:
            return self.case.level_id
        if target == LEVEL_ACT_INDEX:
            return self.case.act & 0xFF
        return 0

    def plant(self, case):
        m = self.machine
        p1, p2, head = self.p1, self.p2, self.head
        obj_addrs = self.objs[:len(case.types)]
        m.w32(head, obj_addrs[0] if obj_addrs else 0)   # an empty list clears the stale first entry
        for i, (obj, t) in enumerate(zip(obj_addrs, case.types)):
            m.w32(obj, t)                                        # the type word the walks compare
            m.w32(obj + 0xF4, obj_addrs[i + 1] if i + 1 < len(obj_addrs) else 0)
        m.w32(p1 + 0x10F4, head)
        m.w32(p2 + 4, case.code & 0xFFFFFFFF)
        m.w32(p2 + 0x10, case.flag)
        return p1, p2, obj_addrs

    def run(self, case):
        self.case = case
        self.events.clear()
        p1, p2, obj_addrs = self.plant(case)
        eax = self.machine.call(FUNC, ecx=p1, edx=p2, limit=200_000)
        return eax, self.events, (p1, p2, obj_addrs)


class Model:
    """The dispatch transcribed from the disassembly, with mutation hooks."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case, p1, p2, obj_addrs):
        head_arg = case.room_result if self.m == "head_arg_wrong" else p2
        ev = [("call", UNIT_ROOM, p1, p2, (head_arg,))]

        def walk(want, target):
            for i, t in enumerate(case.types):
                if t == want:
                    return ("call", target, obj_addrs[i], p2, ())
            return None

        def add(c):
            if c is not None:
                ev.append(c)

        code = case.code
        if code == 0x1A:
            if self.m != "cain_arm_missing":
                add(("call", 0x593290, p1, p2, ()))
            return ev
        if code == 0x7A:
            want = 0xC if self.m == "walk_type_wrong_7a" else 0xB
            c = walk(want, 0x59B710)
            if c is not None and self.m == "walk_edx_zeroed":
                c = (c[0], c[1], c[2], 0, c[4])
            add(c)
            return ev
        if code == 0x83:
            if case.room_result != 0 or self.m == "null_room_guard_dropped":
                flag_hit = case.flag == 1 if self.m != "inner_flag_neq" else case.flag != 1
                if p2 != 0 and flag_hit:
                    add(("call", INNER_CALL, p2, p2, (p2, 2)))
                out = [("call", ROOM_LEVEL_ID, p2, p2, (case.room_result,))]
                lid = case.level_id
                if lid == 0x4C and self.m != "levelid_4c_arm_dropped":
                    last = 1 if self.m == "fiveb23c0_args_wrong" else 0
                    out.append(("call", QUEST_HELPER, p1, p2, (0x12D, 1, 0xFFFFFFFF, last)))
                elif lid == 0x6C:
                    out.append(("call", 0x5B5750, p1, p2, ()))
                return ev + out
            return ev
        if code == 0xBD:
            out = [("call", ROOM_LEVEL_ID, p1, p2, (case.room_result,)),
                   ("call", LEVEL_ACT_INDEX, p1, p2, (case.level_id,))]
            act_zero = case.act == 0
            if self.m == "act_branch_swapped_bd":
                act_zero = not act_zero
            lid = case.level_id
            if act_zero:
                hit = walk(4, 0x5942C0)
            elif lid == 0x6D or lid >= 0x71:
                hit = walk(0x21, 0x58A730)
            else:
                hit = walk(0x20, 0x588CA0)
            if hit is not None:                  # the two queries run before the walk
                out.append(hit)
            return ev + out
        if code == 0x16F:
            add(walk(0x10, 0x5B85E0))
            return ev
        if 0xBD < code <= 0x16F:
            if code == 0x10C:
                add(walk(4, 0x594630))
            elif code == 0x155:
                add(walk(0x14, 0x5BCAC0))
            return ev
        if code > 0x16F:
            key = code
            if self.m == "table_gap_172_mapped" and code in (0x170, 0x171, 0x172):
                key = 0x178
            entry = TABLE_MAP.get(key)
            if entry is not None:
                kind = entry[0]
                if kind == "walk":
                    add(walk(entry[1], entry[2]))
                else:
                    add(("call", entry[1], p1, p2, ()))
            return ev
        return ev


def check_case(rig, case, mutation=None):
    _, events, (p1, p2, obj_addrs) = rig.run(case)
    eip = rig.mu.reg_read(UC_X86_REG_EIP)
    if eip != emu.RET_MAGIC:
        raise CaseFailure(f"dispatcher stopped at {eip:08x} instead of returning")
    want = Model(mutation).expected(case, p1, p2, obj_addrs)
    if tuple(tuple(e) for e in events) != tuple(want):
        raise CaseFailure(f"got\n  {events}\nexpected\n  {want}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261212)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    # Random draws rarely reach the two 0x83 sub-arms, so they get fixed witnesses.
    fixed = [Case(0x83, 1, [], 0x6C, 0, 1), Case(0x83, 0, [], 0x4C, 0, 1)]
    made = 0
    for case in fixed[:args.count]:
        check_case(rig, case)
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        check_case(rig, make_case(rng))
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} object_event_dispatch")

    if args.mutation_check:
        mutants = [
            ("drops the Cain-rescue arm entirely", "cain_arm_missing"),
            ("walks a different type in the 0x7a arm", "walk_type_wrong_7a"),
            ("swaps the act==0 branch of the 0xbd arm", "act_branch_swapped_bd"),
            ("drops the 0x4c level-id arm of the 0x83 case", "levelid_4c_arm_dropped"),
            ("forgets the null check on unit_roomtype's result", "null_room_guard_dropped"),
            ("inverts the event +0x10 == 1 test in the 0x83 arm", "inner_flag_neq"),
            ("records the wrong argument for the head call", "head_arg_wrong"),
            ("zeroes EDX on a walk-arm call", "walk_edx_zeroed"),
            ("gives FUN_005b23c0 the wrong last argument", "fiveb23c0_args_wrong"),
            ("maps codes 0x170..0x172 into the jump table", "table_gap_172_mapped"),
        ]
        shapes = {
            "cain_arm_missing": lambda: Case(0x1A, 0, [], 0, 0, 1),
            "walk_type_wrong_7a": lambda: Case(0x7A, 0, [0xB], 0, 0, 1),
            "act_branch_swapped_bd": lambda: Case(0xBD, 0, [4], 5, 0, 1),
            "levelid_4c_arm_dropped": lambda: Case(0x83, 0, [], 0x4C, 0, 1),
            "null_room_guard_dropped": lambda: Case(0x83, 1, [], 0x4C, 0, 0),
            "inner_flag_neq": lambda: Case(0x83, 1, [], 0x6C, 0, 1),
            "head_arg_wrong": lambda: Case(0x1A, 0, [], 0, 0, 7),
            "walk_edx_zeroed": lambda: Case(0x7A, 0, [0xB], 0, 0, 1),
            "fiveb23c0_args_wrong": lambda: Case(0x83, 0, [], 0x4C, 0, 1),
            "table_gap_172_mapped": lambda: Case(0x172, 0, [0x18], 0, 0, 1),
        }
        for name, mutation in mutants:
            case = shapes[mutation]()
            check_case(rig, case)                 # the witness must pass before any mutation
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {str(err).splitlines()[1][:60]}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()
