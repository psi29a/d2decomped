# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00574cc0 (pet_reposition) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pet_reposition.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00574cc0

FUN_00574cc0 (`0x574cc0..0x574d90`, 208 bytes, `ret 0xc`) takes the pet in
ECX and a room in EAX, with the game, x and y on the stack. Its one caller is
`pet_list_each_live` (`FUN_00574d90`, player-frontier.md), which walks a
PetType row's list and passes the room of the unit the walk follows; that unit
is the player, so the room is the room the player is in. The control flow, byte
for byte:

1. `FUN_00620bb0(pet)` (unit_roomtype) answers the pet's room, kept in EBX.
2. A null room in EAX skips the next step. Otherwise
   `FUN_0061a1b0(room)` -> `FUN_006427f0` give the room's act, and when that
   act differs from the byte at `pet+0x18`, `FUN_00650be0(pet+0x2c, pet, 0, 0,
   0)` takes the pet off its path.
3. `FUN_00650be0(pet+0x2c, pet, room, x, y)` places the pet, with the room in
   EAX as it came in (a null room included).
4. When that room differs from the pet's room, `FUN_00620fa0(pet, 1)` sets the
   path flag and `FUN_00554670(game, pet, the pet's room)` runs.
5. `FUN_00620bb0(pet)` again, through `FUN_0061a1b0` and `FUN_006427f0`, gives
   the act of the room the pet is in now: the byte at `pet+0x18` and the act
   pointer at `game+0xbc + act*4` into `pet+0x1c` (act1-end.md:698).
6. `FUN_0064c040(pet)` links the pet into its room's list, `pet+0xc8` takes
   bit 0x10000, `FUN_0064c040(pet)` runs a second time and `FUN_00573780`
   queues the pet's event 2 (objects.md:279).
7. `FUN_0063ea40(pet)` answers 1 for a type-1 pet whose `+0x10` is 0 or 0xc;
   with 0 and a path at `pet+0x2c`, `FUN_00648c30(path, 0x100)` restamps it.

## The oracle

The room, level and act lookups are hooked and answer from a script, so the
case decides which room the pet was in, which room it is in and which act each
gives; `FUN_0063ea40` runs for real off the pet's own type and mode words. The
fixed list pins each gate: a room change with a differing act, an unchanged
room with an equal act, a null room with and without a pet room, a null path,
each of the three class outcomes, a tail act that differs from the incoming
one, zero x and y and a pre-set `+0xc8`. Random cases vary the rooms, the
acts, the path, the two words and the flags. The model computes the call log
and the three written fields before the call; the log and the memory are
compared after it.

`--mutation-check` flips one expectation per defect, checked against the fixed
list first so `--count 1` reaches it.

d2d has no counterpart of this function yet (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x574CC0
ROOM_GETTER = 0x620BB0     # unit_roomtype: the unit's room; hooked, answers from a script
LEVEL_GETTER = 0x61A1B0    # room_level_id; hooked
ACT_GETTER = 0x6427F0      # level_act_index; hooked
MOVE_PATH = 0x650BE0       # move a unit's path to a room and a spot; hooked
FLAG2 = 0x620FA0           # unit_set_path_flag2; hooked
ROOM_CHANGED = 0x554670    # a unit changed room; hooked (game ECX, unit EDX)
LINK = 0x64C040            # link a unit into its room's list once; hooked
EVENT2 = 0x573780          # queue the unit's event 2; hooked (game ECX, unit EDX)
RESTAMP = 0x648C30         # path_restamp_bits; hooked
CLASS_TEST = 0x63EA40      # pure predicate on the pet's own words; runs for real
CLASS_BLOCKING_WORDS = (0, 0xC)   # [pet+0x10] values that answer 1 with [pet] == 1
ACT_SLOTS = 0xBC           # game + 0xbc + act * 4: the five act pointers
ACT_SLOT_BEFORE = 0xB8     # the dword ahead of the array; a wrong offset reads it
RESTAMP_BITS = 0x100
PET_FLAG_BIT = 0x10000
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.rooms = []                # the answers ROOM_GETTER still owes, in order
        self.levels = {}               # room -> level id
        self.acts = {}                 # level id -> act
        self.log = []                  # (kind, ...) of the hooked calls, in order

    def install(self):
        m = self.machine

        def room(e):
            self.log.append(("room", _u32(e.arg(0))))
            return _u32(self.rooms.pop(0)) if self.rooms else 0

        def level(e):
            r = _u32(e.arg(0))
            self.log.append(("level", r))
            return _u32(self.levels.get(r, 0))

        def act(e):
            lv = _u32(e.arg(0))
            self.log.append(("act", lv))
            return _u32(self.acts.get(lv, 0))

        def move(e):
            self.log.append(("move", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                             _u32(e.arg(3)), _u32(e.arg(4))))
            return 1

        def flag2(e):
            self.log.append(("flag2", _u32(e.arg(0)), _u32(e.arg(1))))
            return 1

        def changed(e):
            self.log.append(("room_changed", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return 1

        def link(e):
            pet = _u32(e.arg(0))
            self.log.append(("link", pet, _u32(e.r32(pet + 0xC8))))
            return 1

        def event2(e):
            self.log.append(("event2", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX))))
            return 1

        def restamp(e):
            self.log.append(("restamp", _u32(e.arg(0)), _u32(e.arg(1))))
            return 1

        m.hook(ROOM_GETTER, room, 1)
        m.hook(LEVEL_GETTER, level, 1)
        m.hook(ACT_GETTER, act, 1)
        m.hook(MOVE_PATH, move, 5)
        m.hook(FLAG2, flag2, 2)
        m.hook(ROOM_CHANGED, changed, 1)
        m.hook(LINK, link, 1)
        m.hook(EVENT2, event2, 0)
        m.hook(RESTAMP, restamp, 2)


def build(machine, seed, **overrides):
    """A pet, a path, a game with its five act pointers and up to three rooms."""
    rng = random.Random(seed)
    cfg = {"has_path": True, "has_room_in": True, "has_room_before": True,
           "room_change": True, "tail_act_differs": True, "x": rng.choice((0x14, 0x28, 0x64)),
           "y": rng.choice((0x28, 0x64, 0)), "pet_type": rng.choice((1, 7, 2)),
           "pet_mode": rng.choice((0, 0xC, 1, 5, 0xB)),
           "pet_act_old": rng.choice((0, 1, 2, 3)), "flags_ex_old": rng.choice((0, 0x8000_0000, 0x40))}
    cfg.update(overrides)

    pet = _u32(machine.alloc(0x100))
    game = _u32(machine.alloc(0x100))
    path = _u32(machine.alloc(0x40)) if cfg["has_path"] else 0
    rooms = [_u32(machine.alloc(0x20)) for _ in range(3)]
    room_in = rooms[1] if cfg["has_room_in"] else 0
    room_before = rooms[0] if cfg["has_room_before"] else 0
    room_after = rooms[2] if cfg["tail_act_differs"] else room_before

    act_in = rng.choice((0, 1, 2, 3, 4))
    tail_act = rng.choice((0, 4, 2)) if cfg["tail_act_differs"] else act_in
    for i, ptr in enumerate((0x21_0000, 0x22_0000, 0x23_0000, 0x24_0000, 0x25_0000)):
        machine.w32(game + ACT_SLOTS + i * 4, ptr)
    machine.w32(game + ACT_SLOT_BEFORE, 0x20_0000)     # sentinel, not part of the array
    pet_view = machine.view("unit", pet)
    pet_view.type = _u32(cfg["pet_type"])
    pet_view.mode = _u32(cfg["pet_mode"])
    pet_view.path = path
    pet_view.flags_ex = _u32(cfg["flags_ex_old"])
    machine.w32(pet + 0x18, _u32(cfg["pet_act_old"]))

    levels = {}
    if room_before:
        levels[room_before] = 0x101
    if room_in:
        levels[room_in] = 0x202
    if room_after:
        levels[room_after] = 0x303
    acts = {0x101: 1, 0x202: act_in, 0x303: tail_act}
    if not cfg["room_change"]:
        room_in = room_before
        levels = {}
        if room_before:
            levels[room_before] = 0x101
        if room_after:
            levels[room_after] = 0x303
        acts = {0x101: 1, 0x303: tail_act}

    return dict(cfg, pet=pet, game=game, path=path, room_in=room_in,
                room_before=room_before, room_after=room_after,
                levels=levels, acts=acts,
                slot_before=0x20_0000,
                slots=(0x21_0000, 0x22_0000, 0x23_0000, 0x24_0000, 0x25_0000))


def expected(cfg, claim):
    """The call log and the three written fields, with one defect planted."""
    log = []
    pet = _u32(cfg["pet"])
    path = _u32(cfg["path"])
    game = _u32(cfg["game"])
    room_in = _u32(cfg["room_in"])
    room_before = _u32(cfg["room_before"])
    room_after = room_before if claim == "second_room_lookup_dropped" else _u32(cfg["room_after"])

    if claim != "first_room_lookup_dropped":
        log.append(("room", pet))

    level_in = _u32(cfg["levels"].get(room_in, 0))
    act_in = _u32(cfg["acts"].get(level_in, 0))
    if room_in or claim == "null_room_gate_inverted":
        if claim != "compare_lookups_dropped":
            log.append(("level", room_in))
            log.append(("act", level_in))
        differs = _u32(cfg["pet_act_old"]) != act_in
        if claim == "act_compare_dropped":
            differs = True                          # bug: the stored act is ignored
        elif claim == "act_compare_inverted":
            differs = not differs                   # bug: the test is inverted
        if differs and claim != "detach_dropped":
            log.append(("move", 0 if claim == "detach_path_zero" else path, pet,
                        room_in if claim == "detach_room_not_cleared" else 0, 0, 0))

    if claim != "placement_dropped":
        x, y = _u32(cfg["x"]), _u32(cfg["y"])
        if claim == "placement_xy_swapped":
            x, y = y, x                             # bug: the two spots swap
        elif claim == "placement_x_zero":
            x = 0                                   # bug: x is dropped
        elif claim == "placement_y_zero":
            y = 0                                   # bug: y is dropped
        log.append(("move", 0 if claim == "placement_path_zero" else path,
                    0 if claim == "placement_unit_zero" else pet,
                    room_before if claim == "placement_room_old" else room_in, x, y))

    changed = room_in != room_before
    if claim == "room_change_forced":
        changed = True                              # bug: the room compare is dropped
    elif claim == "room_change_inverted":
        changed = not changed                       # bug: the room compare is inverted
    tail = []
    if changed:
        if claim != "flag2_dropped":
            tail.append(("flag2", pet, 0 if claim == "flag2_value_zero" else 1))
        if claim != "room_changed_dropped":
            old = room_in if claim == "room_changed_old_wrong" else room_before
            owner, unit = (pet, game) if claim == "room_changed_args_swapped" else (game, pet)
            tail.append(("room_changed", owner, unit, old))
    if claim == "notify_before_flag2":
        tail.reverse()                              # bug: the two calls swap
    log.extend(tail)

    if claim != "second_room_lookup_dropped":
        log.append(("room", pet))
    level_after = _u32(cfg["levels"].get(room_after, 0))
    act_after = _u32(cfg["acts"].get(level_after, 0))
    if claim != "tail_lookups_dropped":
        log.append(("level", room_after))
        log.append(("act", level_after))

    flags_old = _u32(cfg["flags_ex_old"])
    flags = flags_old
    if claim == "flag_bit_wrong":
        flags |= 0x8000
    elif claim != "flag_bit_dropped":
        flags |= PET_FLAG_BIT
    link_events = [("link", pet, flags_old), ("link", pet, flags)]
    if claim == "link_first_dropped":
        link_events = link_events[1:]
    elif claim == "link_second_dropped":
        link_events = link_events[:1]
    log.extend(link_events)
    if claim != "event2_dropped":
        swapped = claim == "event2_args_swapped"
        log.append(("event2", pet if swapped else game, game if swapped else pet))

    class_blocks = _u32(cfg["pet_type"]) == 1 and _u32(cfg["pet_mode"]) in CLASS_BLOCKING_WORDS
    if claim == "restamp_gate_inverted":
        class_blocks = not class_blocks             # bug: the class answer is ignored
    elif claim == "restamp_gate_dropped":
        class_blocks = False                        # bug: a blocking pet is restamped too
    has_path = path != 0 or claim == "restamp_path_gate_dropped"
    if not class_blocks and has_path and claim != "restamp_dropped":
        log.append(("restamp", path, 0x200 if claim == "restamp_bits_wrong" else RESTAMP_BITS))

    act_byte = _u32(cfg["pet_act_old"]) if claim == "act_byte_not_stored" else act_after
    if claim == "act_pointer_not_stored":
        act_ptr = 0                                 # bug: the act pointer is dropped
    elif claim == "act_pointer_offset_wrong":
        act_ptr = _u32(cfg["slot_before"])           # bug: the array is read one word early
    else:
        act_ptr = _u32(cfg["slots"][act_after % 5])
    return log, act_byte, act_ptr, flags


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.rooms = [_u32(cfg["room_before"]), _u32(cfg["room_after"])]
    rig.levels = cfg["levels"]
    rig.acts = cfg["acts"]

    machine.w32(_u32(cfg["pet"]) + 0x18, _u32(cfg["pet_act_old"]))
    machine.w32(_u32(cfg["pet"]) + 0x1C, 0)
    machine.view("unit", _u32(cfg["pet"])).flags_ex = _u32(cfg["flags_ex_old"])
    machine.call(FUNC, _u32(cfg["game"]), _u32(cfg["x"]), _u32(cfg["y"]),
                 ecx=_u32(cfg["pet"]), regs={"eax": _u32(cfg["room_in"])},
                 limit=CALL_LIMIT)

    want_log, want_act, want_ptr, want_flags = expected(cfg, claim)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    pet = _u32(cfg["pet"])
    pet_view = machine.view("unit", pet)
    require("call log", rig.log, want_log)
    require("act byte", machine.read(pet + 0x18, 1)[0], want_act & 0xFF)
    require("act pointer", machine.r32(pet + 0x1C), want_ptr)
    require("flags_ex", pet_view.flags_ex, want_flags)


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one gate
FIXED = (
    ("room_change_and_detach", {"has_path": True, "room_change": True, "tail_act_differs": True}),
    ("same_room_equal_act", {"has_path": True, "room_change": False, "tail_act_differs": False,
                             "pet_type": 1, "pet_mode": 0xC}),
    ("null_room", {"has_room_in": False, "pet_act_old": 1, "pet_type": 7, "pet_mode": 1}),
    ("null_room_no_pet_room", {"has_room_in": False, "has_room_before": False,
                               "room_change": False, "pet_type": 1, "pet_mode": 0}),
    ("null_path", {"has_path": False, "pet_type": 7, "pet_mode": 3}),
    ("equal_act_room_change", {"tail_act_differs": True}),
    ("class_block_mode_zero", {"pet_type": 1, "pet_mode": 0}),
    ("class_mode_other", {"pet_type": 1, "pet_mode": 5}),
    ("tail_act_differs", {"room_change": False, "tail_act_differs": True}),
    ("zero_spot", {"x": 0, "y": 0}),
    ("flags_pre_set", {"flags_ex_old": 0x8000_0000}),
    ("null_path_detach", {"has_path": False, "room_change": True}),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 9_001_101 + index * 101, **over)
        fixed.append((name, cfg))

    made = 0
    for _name, cfg in fixed:
        run_case(machine, rig, cfg, None)
        made += 1
    seed = args.seed
    while made < args.count:
        choice = random.Random(seed + made)
        cfg = build(machine, seed + made,
                    has_path=choice.random() < 0.75,
                    has_room_in=choice.random() < 0.75,
                    has_room_before=choice.random() < 0.85,
                    room_change=choice.random() < 0.5,
                    tail_act_differs=choice.random() < 0.5)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00574cc0 pet_reposition")

    if args.mutation_check:
        claims = ("first_room_lookup_dropped", "null_room_gate_inverted",
                  "compare_lookups_dropped", "act_compare_dropped", "act_compare_inverted",
                  "detach_dropped", "detach_room_not_cleared", "detach_path_zero",
                  "placement_dropped", "placement_room_old", "placement_xy_swapped",
                  "placement_x_zero", "placement_y_zero", "placement_path_zero",
                  "placement_unit_zero", "room_change_forced", "room_change_inverted",
                  "flag2_dropped", "flag2_value_zero", "notify_before_flag2",
                  "room_changed_dropped", "room_changed_old_wrong", "room_changed_args_swapped",
                  "second_room_lookup_dropped", "tail_lookups_dropped", "act_byte_not_stored",
                  "act_pointer_offset_wrong", "act_pointer_not_stored", "link_first_dropped",
                  "link_second_dropped", "flag_bit_wrong", "flag_bit_dropped", "event2_dropped",
                  "event2_args_swapped", "restamp_gate_inverted", "restamp_gate_dropped",
                  "restamp_path_gate_dropped", "restamp_bits_wrong", "restamp_dropped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(fixed):
                    cfg = dict(fixed[probe][1])
                else:
                    choice = random.Random(args.seed + 9000 + probe)
                    cfg = build(machine, args.seed + 9000 + probe,
                                has_path=choice.random() < 0.75,
                                has_room_in=choice.random() < 0.75,
                                has_room_before=choice.random() < 0.85,
                                room_change=choice.random() < 0.5,
                                tail_act_differs=choice.random() < 0.5)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00574cc0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()