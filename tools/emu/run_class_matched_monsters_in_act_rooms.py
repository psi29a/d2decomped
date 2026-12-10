# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00573c00 (run a buffered AI action on the class-matched monsters of one act's rooms) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python run_class_matched_monsters_in_act_rooms.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00573c00

`FUN_00573c00` (region 0x573c00..0x573cb0, 176 bytes) takes the game in ECX, a monster class id in EDX and two more
dwords on the stack (`ret 8`): a second class id at `[ebp+8]` and a level id at `[ebp+0xc]`. It answers nothing. The
walk it performs:

    act = d2d_level_act_index(level id)            ; real code, read-only: thresholds {40,75,103,109,1024} at 0x6eb2f4
    entry = game[0xbc + act*4]                     ; a null slot ends the whole call with no events at all
    room = FUN_0061a180(entry)                     ; the act's first room, then each room's +0x7c
    while room != 0:
        if level id == 0 or d2d_room_level_id(room) == level id:   ; the id-0 case skips the comparison entirely
            unit = room[+0x74], then each unit's +0xe8
            while unit != 0:
                if [unit] == 1 and ([unit+4] == EDX or [unit+4] == [ebp+8]):
                    if FUN_005541b0(unit) == 0 and FUN_006259b0(unit) == 0:   ; both gates must return 0
                        FUN_005a7e60(unit, <the align result>, &local)        ; the align result is always 0 here
                        FUN_005a7c20(game, &local, 1)                         ; and that pair runs the action

The six callees besides `d2d_level_act_index` (hooked with per-case values: room chains, room level ids, the mode and
alignment results) are scripted so this oracle checks which rooms and units get visited, in which order, and what each
gate lets through. `FUN_0061a180` is the act's first-room getter every room walk uses (blocking_top20.py, objgroups.py);
`d2d_room_level_id` and `d2d_level_act_index` are d2d-verified names; `FUN_005541b0`, `FUN_006259b0`, `FUN_005a7e60`
and `FUN_005a7c20` carry no names.tsv row yet and are cited by address. XrefsTo found no reference and a scan of the
initialized data sections for absolute dwords found none (measured 2026-12-09): an orphan.

The two buffer calls share one stack slot: `FUN_005a7e60` fills a local command record at `[ebp-0x28]` and
`FUN_005a7c20(game, record, 1)` runs it, the same pair act1-end.md documents for the idle and skill helpers. What this
function is for in the game cannot be inferred from its code alone (no callers, no data references); the doc keeps to
the mechanics.

```sh
cd tools/emu
.venv/bin/python run_class_matched_monsters_in_act_rooms.py --exe /path/to/game.exe --mutation-check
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
FUNC = 0x573C00

FIRST_ROOM = 0x61A180           # the act's first room from an act entry (one stack word, ret 4)
ROOM_LEVEL = 0x61A1B0           # d2d_room_level_id: a room's level id (one stack word, ret 4)
MODE_GATE = 0x5541B0            # the unit's mode test, unit in ECX (fastcall)
ALIGN = 0x6259B0                # the unit's alignment value (one stack word)
BUILD = 0x5A7E60                # fills the command record: unit, mode, out pointer (three stack words)
RUN = 0x5A7C20                  # runs the record for the game: game, record, flag (three stack words)

WATCH_BYTES = 16                 # a block watched for writes; nothing here should touch memory
MASK = 0xFFFF_FFFF


def pattern(seed):
    """The watched block: words with no zero in them, so a written 0 shows anywhere."""
    return bytes((((i * 13 + (seed & 0x3F)) & 0x7E) | 0x81) for i in range(WATCH_BYTES))


class Rig:
    """One emulator per case; the callees replay a scripted act and record every call."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_BYTES)
        self.events = []
        self.build_ptrs = []
        self.run_ptrs = []
        self.case = None
        self.game_addr = 0
        self.room_addr = {}
        self.unit_addr = {}
        self.machine.hook(FIRST_ROOM, self.on_first_room, 1)
        self.machine.hook(ROOM_LEVEL, self.on_room_level, 1)
        self.machine.hook(MODE_GATE, self.on_mode_gate, 0)
        self.machine.hook(ALIGN, self.on_align, 1)
        self.machine.hook(BUILD, self.on_build, 3)
        self.machine.hook(RUN, self.on_run, 3)

    # ---- the hooks: each records what the real function asked for and replays the script ----

    def on_first_room(self, e):
        entry = e.arg(0) & MASK
        room_id = self.case["first_room"].get(entry, 0)
        self.events.append(("first_room", entry))
        return self.room_addr.get(room_id, 0)

    def on_room_level(self, e):
        room_id = self.room_id_of(e.arg(0) & MASK)
        value = self.case["room_level"].get(room_id, 0) & MASK
        self.events.append(("room_level_id", room_id, value))
        return value

    def on_mode_gate(self, e):
        unit_id = self.unit_id_of(e.mu.reg_read(U.UC_X86_REG_ECX) & MASK)
        self.events.append(("mode_gate", unit_id))
        return self.case["mode_gate"].get(unit_id, 0) & MASK

    def on_align(self, e):
        unit_id = self.unit_id_of(e.arg(0) & MASK)
        value = self.case["align"].get(unit_id, 0) & MASK
        self.events.append(("align", unit_id, value))
        return value

    def on_build(self, e):
        unit_id = self.unit_id_of(e.arg(0) & MASK)
        mode = e.arg(1) & MASK
        buf = e.arg(2) & MASK
        self.events.append(("build", unit_id, mode))
        self.build_ptrs.append(buf)
        return 0

    def on_run(self, e):
        game = e.arg(0) & MASK
        buf = e.arg(1) & MASK
        flag = e.arg(2) & MASK
        self.events.append(("run", game, flag))
        self.run_ptrs.append(buf)
        return 0

    # ---- id lookup helpers: the structures below are materialized at fixed addresses ----

    def room_id_of(self, addr):
        for room_id, known in self.room_addr.items():
            if known == addr:
                return room_id
        raise AssertionError(f"room address {addr:#x} was never allocated")

    def unit_id_of(self, addr):
        for unit_id, known in self.unit_addr.items():
            if known == addr:
                return unit_id
        raise AssertionError(f"unit address {addr:#x} was never allocated")

    # ---- materialization and the call ----

    def run(self, case):
        machine = self.machine
        self.case = case
        self.events = []
        self.build_ptrs = []
        self.run_ptrs = []
        machine.mu.mem_write(self.watch, pattern(case["seed"]))

        game_addr = machine.alloc(0x200)
        self.game_addr = game_addr
        for slot, entry in enumerate(case["entries"]):          # the five act pointers at game +0xbc
            machine.w32(game_addr + 0xBC + 4 * slot, entry & MASK)

        self.room_addr = {}                                     # every room allocated first, so the +0x7c chain can point forward
        for room_id in sorted(set(case["rooms"])):
            self.room_addr[room_id] = machine.alloc(0x90)
        for room_id in sorted(set(case["rooms"])):
            nxt = case["room_next"].get(room_id, 0)
            machine.w32(self.room_addr[room_id] + 0x7C, self.room_addr.get(nxt, 0))

        self.unit_addr = {}                                     # one allocation per unit id: type at +0, class at +4, next at +0xe8
        for unit_id in sorted(set(case["units"])):
            addr = machine.alloc(0x100)
            self.unit_addr[unit_id] = addr
            kind, cls = case["units"][unit_id]
            machine.w32(addr, kind & MASK)
            machine.w32(addr + 4, cls & MASK)

        for room_id in sorted(set(case["rooms"])):              # each room's list head and the +0xe8 chain through its units
            heads = case["unit_heads"].get(room_id, [])
            addr = self.room_addr[room_id]
            machine.w32(addr + 0x74, self.unit_addr.get(heads[0], 0) if heads else 0)
            for index in range(len(heads)):
                link = self.unit_addr.get(heads[index + 1], 0) if index + 1 < len(heads) else 0
                machine.w32(self.unit_addr[heads[index]] + 0xE8, link)

        machine.call(FUNC, case["class_b"] & MASK, case["level_id"] & MASK,
                     ecx=game_addr, edx=case["class_a"] & MASK, limit=4000)
        return {"events": tuple(self.events),
                "watch": bytes(machine.mu.mem_read(self.watch, WATCH_BYTES)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP), "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP),
                "game": game_addr & MASK,
                "buf_pairs_ok": len(self.build_ptrs) == len(self.run_ptrs) and all(b == r for b, r in zip(self.build_ptrs, self.run_ptrs, strict=False))}

def act_index(level_id, thresholds):
    """d2d_level_act_index's signed walk: i-1 for the first threshold above level_id, else 0."""
    for index in range(len(thresholds)):
        if level_id < thresholds[index]:
            return index
    return 0


def expected_events(case, mutation=None, thresholds=()):
    """The scripted act the real function performs; each mutant is a model that differs on some case."""
    events = []
    level_id = case["level_id"] & MASK
    act = act_index(level_id, thresholds)
    entry = case["entries"][act]
    if entry == 0:
        return tuple(events)
    events.append(("first_room", entry))
    room = case["first_room"].get(entry, 0)
    while room != 0:
        value = case["room_level"].get(room, 0) & MASK
        gated = level_id == 0 or value == level_id
        if mutation == "room_level_filter_dropped":               # a model that walks every room's list regardless
            gated = True
        if level_id != 0:
            events.append(("room_level_id", room, value))
        if gated:
            heads = case["unit_heads"].get(room) or [0]
            unit = heads[0]
            while unit != 0:
                kind, cls = case["units"][unit]
                type_ok = kind == 1 or mutation == "type_check_dropped"      # a model that keeps every unit regardless
                class_ok = (cls & MASK) == (case["class_a"] & MASK)
                if mutation != "second_class_dropped":                       # a model that only compares the first class id
                    class_ok = class_ok or (cls & MASK) == (case["class_b"] & MASK)
                if type_ok and class_ok:
                    events.append(("mode_gate", unit))
                    mode_value = case["mode_gate"].get(unit, 0) & MASK
                    passes = (mode_value != 0) if mutation == "mode_gate_inverted" else mode_value == 0
                    if passes:
                        align_value = case["align"].get(unit, 0) & MASK
                        events.append(("align", unit, align_value))
                        if align_value == 0 or mutation == "align_gate_dropped":   # a model that drops the align gate
                            mode_arg = (level_id if mutation == "mode_taken_from_the_level_id" else align_value)
                            events.append(("build", unit, mode_arg))
                            flag = 0 if mutation == "run_flag_zero" else 1
                            events.append(("run", case["game"], flag))
                unit = case["unit_next"].get(unit, 0)
        room = case["room_next"].get(room, 0)
    return tuple(events)


MUTATIONS = ("room_level_filter_dropped", "mode_gate_inverted", "align_gate_dropped", "type_check_dropped",
             "second_class_dropped", "mode_taken_from_the_level_id", "run_flag_zero")


def cases(count, seed):
    """A mixed act with a filtered room; the id-0 bypass; a null slot; an empty first room; class B only; the fallback."""
    rng = random.Random(seed)
    class_a, class_b, other = 11, 22, 33
    entry0, entry1 = 0x4100_0001, 0x4200_0002
    fixed = [
        # act 1 (level id 50): a matching room with every gate outcome, a non-matching room its units must not see,
        # then another matching room; the run of events pins the order and the class-B acceptance
        {"entries": [0, entry1, 0, 0, 0], "level_id": 50, "class_a": class_a, "class_b": class_b,
         "rooms": [1, 2, 3], "first_room": {entry1: 1},
         "room_next": {1: 2, 2: 3, 3: 0},
         "room_level": {1: 50, 2: 77, 3: 50},
         "unit_heads": {1: [1, 2, 3, 4, 5, 6], 2: [7], 3: [8]},
         "unit_next": {1: 2, 2: 3, 3: 4, 4: 5, 5: 6, 6: 0, 7: 0, 8: 0},
         "units": {1: (1, class_a), 2: (1, class_b), 3: (0, class_a), 4: (1, other),
                   5: (1, class_a), 6: (1, class_a), 7: (1, class_a), 8: (1, class_a)},
         "mode_gate": {5: 1},                                     # unit 5's mode test refuses it; the inverted model takes it
         "align": {6: 1},                                          # unit 6's alignment refuses it; a dropped gate would run it
         "seed": 1},
        # level id 0: no room-level comparison at all, and every room walks even with mismatching ids
        {"entries": [entry0, entry1, 0, 0, 0], "level_id": 0, "class_a": class_a, "class_b": class_b,
         "rooms": [9], "first_room": {entry0: 9}, "room_next": {9: 0},
         "room_level": {9: 999},
         "unit_heads": {9: [10]}, "unit_next": {10: 0},
         "units": {10: (1, class_b)}, "mode_gate": {}, "align": {}, "seed": 2},
        # the computed act's slot is null even though two other slots hold walks: nothing runs
        {"entries": [entry0, entry1, 0, 0, 0], "level_id": 80, "class_a": class_a, "class_b": class_b,
         "rooms": [11, 12], "first_room": {entry0: 11, entry1: 12},
         "room_next": {11: 0, 12: 0},
         "room_level": {11: 80, 12: 80},
         "unit_heads": {11: [13], 12: [14]}, "unit_next": {13: 0, 14: 0},
         "units": {13: (1, class_a), 14: (1, class_b)}, "mode_gate": {}, "align": {}, "seed": 3},
        # an empty first room, then the next one through +0x7c
        {"entries": [0, entry1, 0, 0, 0], "level_id": 50, "class_a": class_a, "class_b": class_b,
         "rooms": [15, 16], "first_room": {entry1: 15}, "room_next": {15: 16, 16: 0},
         "room_level": {15: 50, 16: 50},
         "unit_heads": {15: [], 16: [17]}, "unit_next": {17: 0},
         "units": {17: (1, class_a)}, "mode_gate": {}, "align": {}, "seed": 4},
        # the only unit matches the second class id: dropping that comparison would run nothing here
        {"entries": [entry0, 0, 0, 0, 0], "level_id": 20, "class_a": class_a, "class_b": class_b,
         "rooms": [18], "first_room": {entry0: 18}, "room_next": {18: 0},
         "room_level": {18: 20},
         "unit_heads": {18: [19]}, "unit_next": {19: 0},
         "units": {19: (1, class_b)}, "mode_gate": {}, "align": {}, "seed": 5},
        # a level id above the last threshold falls back to act 0 (the real d2d_level_act_index runs unhooked)
        {"entries": [entry0, entry1, 0, 0, 0], "level_id": 2000, "class_a": class_a, "class_b": class_b,
         "rooms": [20], "first_room": {entry0: 20}, "room_next": {20: 0},
         "room_level": {20: 2000},
         "unit_heads": {20: [21]}, "unit_next": {21: 0},
         "units": {21: (1, class_a)}, "mode_gate": {}, "align": {}, "seed": 6},
    ]
    extra = []
    bands = {0: 0, 20: 0, 50: 1, 80: 2, 105: 3, 500: 4, 2000: 0}          # act per sampled level id; the real function's fallback (>= 1024) is act 0
    for index in range(max(0, count - len(fixed))):
        rooms = rng.randint(1, 3)
        level_id = rng.choice([20, 50, 80, 105, 500, 2000, 0])
        act = bands[level_id]
        entries = [0, 0, 0, 0, 0]
        entries[act] = 0x4400_0000 + index * 8
        heads, nexts, kinds, gates, aligns, level_map = {}, {}, {}, {}, {}, {}
        room_id = 30 + index * 10
        for slot in range(rooms):
            head = []
            for _ in range(rng.randint(0, 4)):
                unit_id = 60 + index * 20 + rng.randrange(1000)
                while unit_id in kinds:
                    unit_id += 1
                kind = rng.choice([0, 1, 1, 1, 2])
                cls = rng.choice([class_a, class_b, other])
                head.append(unit_id)
                kinds[unit_id] = (kind, cls)
                gates[unit_id] = rng.choice([0, 0, 1])
                aligns[unit_id] = rng.choice([0, 0, 0, 1, 2])
            heads[room_id + slot] = head
            for position in range(len(head)):
                nexts[head[position]] = head[position + 1] if position + 1 < len(head) else 0
            level_map[room_id + slot] = level_id if rng.randrange(2) or level_id == 0 else rng.choice([7, 31, 64, 90])
        first = {entries[act]: room_id} if entries[act] else {}
        room_next = {room_id + slot: (room_id + slot + 1 if slot + 1 < rooms else 0) for slot in range(rooms)}
        extra.append({"entries": entries, "level_id": level_id, "class_a": class_a, "class_b": class_b,
                      "rooms": [room_id + slot for slot in range(rooms)], "first_room": first,
                      "room_next": room_next, "room_level": level_map, "unit_heads": heads,
                      "unit_next": nexts, "units": kinds, "mode_gate": gates, "align": aligns,
                      "seed": 100 + index})
    return fixed + extra


def check(exe, cases_to_run, thresholds, mutation=None):
    """One emulator per case; report the first difference found."""
    expected_esp = emu.STACK + emu.STACK_SIZE - 0x1000            # RET 8 unwinds exactly the words call() pushed (retaddr + the two args)
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        model_case = dict(case)
        model_case["game"] = got["game"]                          # the recorded game word must be this call's ECX
        expected = expected_events(model_case, mutation, thresholds)
        problems = []
        if got["events"] != expected:
            for index in range(max(len(got["events"]), len(expected))):
                left = got["events"][index] if index < len(got["events"]) else None
                right = expected[index] if index < len(expected) else None
                if left != right:
                    problems.append(f"events[{index}]: got={left!r} want={right!r}")
                    break
        if got["watch"] != pattern(case["seed"]):                  # this function writes no memory of its own
            problems.append("the watched block changed")
        if got["esp"] != expected_esp:
            problems.append(f"esp=0x{got['esp']:08x} want=0x{expected_esp:08x}")
        if got["ebp"] != 0:                                        # the caller's EBP, untouched by this frame
            problems.append(f"ebp=0x{got['ebp']:08x} want the caller's (0 here)")
        if not got["buf_pairs_ok"]:
            problems.append("the build and run calls did not share one command record")
        if problems:
            return f"case {number} level_id={case['level_id']}: " + "; ".join(problems[:2])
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

    probe = emu.Emu(exe)                                           # the thresholds d2d_level_act_index walks, read from .rdata
    thresholds = tuple(probe.r32(0x6EB2F4 + 4 * index) for index in range(5))
    if thresholds != (40, 75, 103, 109, 1024):                     # dumped from Game.exe on 2026-12-09; a change would move every act below
        raise SystemExit(f"the level id table at 0x6eb2f4 is {thresholds}, not the dumped one")

    sweep = cases(args.count, args.seed)
    difference = check(exe, sweep, thresholds)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep)} cases for FUN_{FUNC:08x} run_class_matched_monsters_in_act_rooms")

    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, sweep, thresholds, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} is not caught on any of the {len(sweep)} cases")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()