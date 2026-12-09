# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00581410 (object event 11: player_moved through a first argument, then both rooms flagged) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python object_event_player_moved_and_room_flags.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00581410

`FUN_00581410` (region 0x581410..0x58148e, 122 bytes) is a fastcall with no stack argument of its own (plain `ret`).
Its first argument travels in ECX and the second in EDX; nothing else on entry. The walk it performs:

    roomB = d2d_unit_room(second)               ; cdecl one word, ret 4; EDI carries the second across the call
    level = d2d_room_level_id(roomB)            ; stdcall one word, ret 4
    mode  = 0x7d if level == 0x6f, 0x7e if level == 0x70, else 0x7f   ; cmp/sub/jnz chain, no table
    obj   = d2d_gamedata_player_moved(first, second, mode, level)      ; thiscall in ECX, three words, ret 0xc
    if obj != 0:                                 ; the real code ORs AL with 3 and stores that byte
        byte = low(d2d_object_data_5(obj)) | 3   ; into a frame local, then pushes the full dword
        d2d_object_set_data_5(obj, byte)         ; which reads only the low byte (Units.cpp 0xfef)
    FUN_0061aed0(d2d_unit_room(second), 0)       ; the tail recomputes roomB; on=0 sets a bit
    FUN_0061aed0(d2d_unit_room(obj), 0)          ; ESI holds obj here whatever it was: on the null path that is NULL,

`FUN_0061aed0(room, on)` (ret 8) is the only caller of `d2d_room_flag_400000` (unnamed-frontier.md:319): with `on`
zero it ORs bit 0x400000 into `[room+0x10]+0x28`. Both tail calls pass zero, so both set the bit. The null path
reaches `d2d_unit_room(0)`, which in real code asserts at line 0x896 — this oracle hooks that call and records the
NULL argument instead (its answer here is a fixed sentinel); `d2d_gamedata_player_moved` returns NULL only on paths
this function cannot take, since its mode word is one of those three bytes and none is zero (the decompile of
0x56cf40 read 2026-12-09).

The reach: XrefsTo finds one reference only — a data pointer at 0x6e19dc (.rdata, dword dumped 2026-12-09), entry
index 11 of the object event table at 0x6e19b0 that `d2d_events_run_class3` runs through the guarded dispatch
`FUN_00586ad0` (game-frontier.md:68). The neighbouring entries are described in act1-end.md:800 and objects.md
(events 0, 1, 4, 7, 8); three null dwords end the table and quest-source-path strings (a5q1.cpp, a5q2.cpp) follow,
whose relation to the table is not established. No creation site for event id 11 was found by scanning the full
decompile dump for `FUN_005417d0` calls whose first argument is 11 (2026-12-09); what feeds this handler stays open.

The six callees are hooked with per-case values, so this oracle checks the mapping in real code (the mode byte),
which object each unit_room and flag call receives, the data-byte OR of 3 done by the real instruction stream,
the null-object skip, and that no memory outside the hooks is touched.

```sh
cd tools/emu
.venv/bin/python object_event_player_moved_and_room_flags.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x581410

UNIT_ROOM = 0x620BB0            # d2d_unit_room: cdecl one word (the object), ret 4, the room it lives in
ROOM_LEVEL = 0x61A1B0           # d2d_room_level_id: stdcall one word (a room), ret 4
PLAYER_MOVED = 0x56CF40         # d2d_gamedata_player_moved: thiscall ECX, three words (unit, mode, level), ret 0xc
DATA_5 = 0x6222C0               # d2d_object_data_5: cdecl one word (an object), ret 4; its low byte is the data byte
SET_5 = 0x622300                # d2d_object_set_data_5: two words (object, byte), ret 8; stores the low byte
FLAG = 0x61AED0                 # room, on: ret 8; on=0 sets bit 0x400000 at [room+0x10]+0x28

WATCH_BYTES = 16                # a block watched for writes; nothing here should touch memory

NULL_ROOM_ANSWER = 0xDEAD_BEEF  # what the hooked d2d_unit_room answers for the null path's NULL argument


def pattern(seed):
    """The watched block: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


def mode_of(level):
    """The mapping this function computes in real code: two special level ids, the default otherwise."""
    return {0x6F: 0x7D, 0x70: 0x7E}.get(level & 0xFF, 0x7F)


class Rig:
    """One emulator per case; each callee answers from the case's scripted tables and records its call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.events = []
        self.rooms = {}         # object address -> the room d2d_unit_room should answer for it
        self.level = 0
        self.obj = 0
        self.data = 0
        self.machine.hook(UNIT_ROOM, self.on_room, 1)
        self.machine.hook(ROOM_LEVEL, self.on_level, 1)
        self.machine.hook(PLAYER_MOVED, self.on_moved, 3)
        self.machine.hook(DATA_5, self.on_data, 1)
        self.machine.hook(SET_5, self.on_set, 2)
        self.machine.hook(FLAG, self.on_flag, 2)

    def on_room(self, e):
        arg = e.arg(0) & 0xFFFF_FFFF
        answer = self.rooms.get(arg, NULL_ROOM_ANSWER if arg == 0 else 0xCAFE_F00D)
        self.events.append(("room", arg))
        return answer

    def on_level(self, e):
        self.events.append(("level", e.arg(0) & 0xFFFF_FFFF))
        return self.level & 0xFF

    def on_moved(self, e):
        ecx = e.mu.reg_read(U.UC_X86_REG_ECX) & 0xFFFF_FFFF
        self.events.append(("moved", ecx, e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFF, e.arg(2) & 0xFF))
        return self.obj & 0xFFFF_FFFF

    def on_data(self, e):
        self.events.append(("data5", e.arg(0) & 0xFFFF_FFFF))
        return self.data & 0xFFFF_FFFF

    def on_set(self, e):
        # The caller wrote no byte into the pushed dword above that one, so only the low byte is a value.
        self.events.append(("set5", e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFF))
        return 0

    def on_flag(self, e):
        self.events.append(("flag", e.arg(0) & 0xFFFF_FFFF, e.arg(1) & 0xFF))
        return 0

    def run(self, case):
        (first, second, level, obj, data, room_b, room_obj, seed) = case
        machine = self.machine
        machine.mu.mem_write(self.watch, pattern(seed))
        self.events = []
        self.rooms = {second & 0xFFFF_FFFF: room_b & 0xFFFF_FFFF}
        self.level = level
        self.obj = obj
        self.data = data
        if obj:
            self.rooms[obj & 0xFFFF_FFFF] = room_obj & 0xFFFF_FFFF
        eax = machine.call(FUNC, ecx=first & 0xFFFF_FFFF, edx=second & 0xFFFF_FFFF, limit=400)   # fastcall: no stack words
        return {"events": tuple(self.events), "eax": eax & 0xFFFF_FFFF,
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP)}


def expected_events(case, mutation=None):
    """The whole event log this case should produce, from what the disassembly says."""
    (first, second, level, obj, data, room_b, room_obj) = case[:7]
    first &= 0xFFFF_FFFF
    second &= 0xFFFF_FFFF
    mode = mode_of(level)
    if mutation == "mode_first_level_dropped":                                     # a model that leaves 0x6f default
        mode = {0x70: 0x7E}.get(level & 0xFF, 0x7F)
    elif mutation == "mode_levels_swapped":                                         # a model that swaps the two picks
        mode = {0x6F: 0x7E, 0x70: 0x7D}.get(level & 0xFF, 0x7F)
    events = [("room", second), ("level", room_b), ("moved", first, second, mode, level & 0xFF)]
    if obj:
        if mutation != "null_path_data_runs":                                       # a model that also runs the accessors
            events += [("data5", obj), ("set5", obj, (data & 0xFF) | 3)]             # the real OR AL,3 on the low byte
    elif mutation == "null_path_data_runs":
        events += [("data5", 0), ("set5", 0, 3)]                                     # what a null object would give
    second_object = obj & 0xFFFF_FFFF               # ESI holds obj whatever it was, NULL included on that path
    second_room = room_obj if obj else NULL_ROOM_ANSWER   # the hooked d2d_unit_room's answer for the NULL argument
    if mutation == "tail_room_flag_both_from_b":                                    # a model that flags roomB twice
        second_room = room_b
    if mutation != "tail_unit_room_dropped":                                         # a model that skips the tail
        events += [("room", second), ("flag", room_b, 0)]
        events += [("room", second_object & 0xFFFF_FFFF), ("flag", second_room, 0)]
    if mutation == "moved_args_swapped":                                            # a model that trades unit and mode
        for index, event in enumerate(events):
            if event[0] == "moved":
                events[index] = ("moved", first, mode, second, level & 0xFF)
    if mutation == "flag_on_nonzero":                                               # a model that clears the bit instead
        events = [("flag", e[1], 1) if e[0] == "flag" else e for e in events]
    return tuple(events)


MUTATIONS = ("mode_first_level_dropped", "mode_levels_swapped", "null_path_data_runs", "tail_room_flag_both_from_b",
             "tail_unit_room_dropped", "moved_args_swapped", "flag_on_nonzero")


def cases(count, seed):
    """The two special level ids with and without an object, the default, both null-object paths, data bytes around
    the OR of 3 (carry-in, no-op, bits 0-2 already on), then random extras."""
    rng = random.Random(seed)
    fixed = [
        (0x7000_0001, 0x7000_0002, 0x6F, 0x7000_0003, 0x1234_5678, 0x7100_0B12, 0x7100_0C13, 1),
        (0x7000_0001, 0x7000_0002, 0x70, 0x7000_0003, 0x0000_00FC, 0x7100_0B12, 0x7100_0C13, 2),
        (0x7000_0001, 0x7000_0002, 0x00, 0x7000_0003, 0x0000_0000, 0x7100_0B12, 0x7100_0C13, 3),
        (0x7000_0001, 0x7000_0002, 0x6E, 0, 0x0000_AAA5, 0x7100_0B12, 0x7100_0C13, 4),   # null path
        (0x7000_0004, 0x7000_0005, 0xFF, 0, 0x0000_00A7, 0x7100_0C23, 0x7100_0D24, 5),   # null path again
        (0x7000_0001, 0x7000_0002, 0x71, 0x7000_0003, 0xAA_AAAA_AAA7, 0x7100_0B12, 0x7100_0C13, 6),
        (0x7000_0004, 0x7000_0005, 0x6F, 0x7000_0006, 0xFFFF_FF00, 0x7100_0B22, 0x7100_0C23, 7),
    ]
    extra = [(rng.getrandbits(32) | 1, rng.getrandbits(32) | 1, rng.choice([0, 1, 0x6E, 0x6F, 0x70, 0x71, 0xFE]),
              rng.choice([0, rng.getrandbits(32) | 1]), rng.getrandbits(32), rng.getrandbits(32) | 1,
              rng.getrandbits(32) | 1, rng.getrandbits(6))
             for _ in range(max(0, count - len(fixed)))]
    return fixed + extra


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000       # a fastcall with plain ret: only the return address pops
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        expected = expected_events(case, mutation)
        problems = []
        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["watch"] != pattern(case[7]):                 # this function writes no memory of its own
            problems.append("the watched block changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                  # the caller's EBP, restored by pop ebp
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if problems:
            return (f"case {number} first={case[0]:#x} second={case[1]:#x} level={case[2]:#x} obj={case[3]:#x}: "
                    + "; ".join(problems[:2]))
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=1)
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

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} object_event_player_moved_and_room_flags")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()