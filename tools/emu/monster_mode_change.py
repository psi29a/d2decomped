# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00554340 (monster_mode_change) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python monster_mode_change.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00554340

FUN_00554340 (`0x554340..0x5543a3`, 101 bytes, `ret 4`) takes the unit in ESI
and the two mode values in EDI (pushed first) and EBX (pushed last). Its sole
caller FUN_005543b0 sets all three up before forwarding its own first stack
word. The control flow, byte for byte:

1. Null unit, a type other than 1 at `[unit]`, or a null `[unit+0x80]`: exit.
2. Stack word zero skips one call only: with it nonzero, FUN_00547dd0
   (monster_mode_count, frontier-ring.md) runs with ECX = `[unit+0x80]+0xf0`,
   EDX = unit and the two modes on the stack (EBX first, EDI second). The
   answer is unused; a zero stack word still falls through to step 3.
3. Modes equal: exit. Otherwise FUN_00620bb0(unit) answers the room (hooked);
   a null room ends the call too.
4. With a room, mode 2 in EDI goes to FUN_00619ee0(room); when that test fails
   and only then, mode 2 in EBX goes to FUN_00619f20(room). Equal modes are
   already gone by step 3, so at most one of the two fires.
5. FUN_0063ea40(unit) (pure: 1 for a type-1 unit whose `[unit+0x10]` is 0 or
   0xc, runs for real here) answers zero -> FUN_00649ca0(unit) re-patterns the
   footprint (collision.md); nonzero leaves it.

## The oracle

The fixed list pins each gate: null unit, type 7, a null +0x80 pointer, equal
modes with the stack word set, a zero stack word on an otherwise full path,
a null room on a differing-modes path, the old-mode-at-2 path, the new-mode-only
at-2 path, and both outcomes of the class test. Random cases vary the modes,
the flag, the class word and the two optional pointers; the model computes each
expectation from the case
inputs before the call; the hook log is compared afterwards.

`--mutation-check` flips one expectation per defect, checked against the fixed
list first so `--count 1` reaches it: `type_gate_dropped`, `p80_gate_inverted`,
`flag_gate_always`, `equal_modes_check_dropped`, `room_gate_inverted`,
`notify_choice_swapped`, `both_notify_when_two`, `repattern_gate_inverted`.

d2d has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x554340
MODE_COUNT = 0x547DD0      # monster_mode_count; hooked, records (ecx, edx, arg0=EBX, arg1=EDI)
ROOM_GETTER = 0x620BB0     # room of the unit; hooked with a controlled answer
NOTIFY_FROM_OLD = 0x619EE0 # mode 2 in EDI: FUN_00619ee0(room); hooked
NOTIFY_FROM_NEW = 0x619F20 # mode 2 in EBX only; hooked
CLASS_TEST = 0x63EA40      # pure predicate on [unit+0x10]; runs for real, no hook
RE_PATTERN = 0x649CA0      # re-patterns the unit's footprint; hooked
CLASS_BLOCKING_WORDS = (0, 0xC)   # [unit+0x10] values for which FUN_0063ea40 answers 1
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.script = {}                # what the hooks must answer for this case
        self.counts = []                # (ecx, edx, arg0, arg1) of MODE_COUNT calls
        self.rooms = []                 # arguments handed to ROOM_GETTER
        self.from_old = []              # values pushed to NOTIFY_FROM_OLD
        self.from_new = []              # values pushed to NOTIFY_FROM_NEW
        self.repatterns = []            # units handed to RE_PATTERN

    def install(self):
        m = self.machine

        def count(e):
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.counts.append((ecx, edx, _u32(e.arg(0)), _u32(e.arg(1))))
            return 1

        def room(e):
            self.rooms.append(_u32(e.arg(0)))
            return _u32(self.script["room"])

        def notify_old(e):
            self.from_old.append(_u32(e.arg(0)))
            return 1

        def notify_new(e):
            self.from_new.append(_u32(e.arg(0)))
            return 1

        m.hook(MODE_COUNT, count, 2)
        m.hook(ROOM_GETTER, room, 1)
        m.hook(NOTIFY_FROM_OLD, notify_old, 1)
        m.hook(NOTIFY_FROM_NEW, notify_new, 1)
        m.hook(RE_PATTERN, lambda e: (self.repatterns.append(_u32(e.arg(0))) or 1), 1)


def build(machine, seed, **overrides):
    """One unit with its fields; overrides set every controllable bit."""
    rng = random.Random(seed)
    cfg = {"unit": _u32(machine.alloc(0x100)), "type_byte": 1,
           "p80_present": True, "flag": 1, "room_present": True, "null_unit": False,
           "class_word": rng.choice((5, 6, 0xB, 0, 0xC)),
           "old": rng.choice((1, 3, 7, 2)), "new": rng.choice((0, 4, 9, 5))}
    cfg.update(overrides)

    unit = 0 if cfg["null_unit"] else cfg["unit"]
    p80 = 0
    room = 0
    if unit:
        machine.w32(unit, _u32(cfg["type_byte"]))
        machine.w32(unit + 0x10, _u32(cfg["class_word"]))
        if cfg["p80_present"]:
            p80 = _u32(machine.alloc(0x20))
        if cfg["room_present"]:
            room = _u32(machine.alloc(0x20))
        machine.w32(unit + 0x80, p80)

    return dict(cfg, unit=_u32(unit), p80=p80, room=room)


def verify(machine, rig, cfg, claim=None):
    for name in ("counts", "rooms", "from_old", "from_new", "repatterns"):
        getattr(rig, name).clear()

    unit = cfg["unit"]
    type_ok = bool(unit) and machine.r32(unit) == 1
    if claim == "type_gate_dropped" and unit:
        type_ok = True                          # bug: the type check is skipped
    p80_ok = type_ok and cfg["p80"] != 0
    if claim == "p80_gate_inverted" and type_ok and not cfg["p80"]:
        p80_ok = True                            # bug: a null +0x80 passes

    counter_ok = type_ok and p80_ok and (cfg["flag"] != 0 or claim == "flag_gate_always")
    modes_differ = _u32(cfg["old"]) != _u32(cfg["new"])
    if claim == "equal_modes_check_dropped":
        modes_differ = True                      # bug: the mode comparison is dropped

    rig.script = {"room": cfg["room"]}
    machine.call(FUNC, _u32(cfg["flag"]),
                 regs={"esi": unit, "edi": _u32(cfg["old"]), "ebx": _u32(cfg["new"])},
                 limit=CALL_LIMIT)

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    # ECX is [unit+0x80]+0xf0; with a passed null pointer the bug model uses 0xf0.
    p80_arg = _u32(cfg["p80"]) if cfg["p80"] or claim == "p80_gate_inverted" else 0
    want_count = ([(p80_arg + 0xF0, unit, _u32(cfg["new"]), _u32(cfg["old"]))]
                  if counter_ok and unit else [])
    require("counter calls", rig.counts, want_count)

    proceed = type_ok and p80_ok and modes_differ   # the flag no longer reaches this point
    require("room reads", rig.rooms, [unit] if proceed else [])
    if not proceed:
        return

    room_ok = cfg["room"] != 0 or claim == "room_gate_inverted"
    if not room_ok:
        return                                      # a null room ends the call for real too

    old_is_two = _u32(cfg["old"]) == 2
    new_is_two = _u32(cfg["new"]) == 2
    if claim == "notify_choice_swapped":
        old_is_two, new_is_two = new_is_two, old_is_two   # bug: the two tests swap
    want_old = [cfg["room"]] if old_is_two else []
    require("from-old notifies", rig.from_old, want_old)

    if claim == "both_notify_when_two":
        want_new = [cfg["room"]] if old_is_two or new_is_two else []  # bug: both fire on any 2
    elif not old_is_two and new_is_two:
        want_new = [cfg["room"]]
    else:
        want_new = []
    require("from-new notifies", rig.from_new, want_new)

    class_blocks = _u32(cfg["class_word"]) not in CLASS_BLOCKING_WORDS \
        or claim == "repattern_gate_inverted"      # bug: the class answer is ignored
    require("re-patterns", rig.repatterns, [unit] if class_blocks else [])


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (unit {cfg['unit']}): {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one gate
FIXED = (
    ("null_unit", {"null_unit": True}),
    ("type_other", {"type_byte": 7, "old": 3, "new": 4}),
    ("p80_null", {"p80_present": False, "old": 3, "new": 4}),
    ("equal_modes", {"old": 2, "new": 2}),
    ("flag_zero_full_path", {"flag": 0, "old": 5, "new": 6}),
    ("null_room", {"room_present": False, "old": 3, "new": 4, "class_word": 5}),
    ("old_two", {"old": 2, "new": 5, "class_word": 5}),
    ("new_two_only", {"old": 3, "new": 2, "class_word": 0xC}),
    ("class_skip", {"old": 1, "new": 4, "class_word": 0xC}),
    ("repattern_run", {"old": 1, "new": 4, "class_word": 5}),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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
        cfg = build(machine, 9_000_101 + index * 101, **over)
        fixed.append((name, cfg))

    made = 0
    for _name, cfg in fixed:
        run_case(machine, rig, cfg, None)
        made += 1
    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00554340 monster_mode_change")

    if args.mutation_check:
        claims = ("type_gate_dropped", "p80_gate_inverted", "flag_gate_always",
                  "equal_modes_check_dropped", "room_gate_inverted", "notify_choice_swapped",
                  "both_notify_when_two", "repattern_gate_inverted")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(fixed):
                    cfg = dict(fixed[probe][1])
                else:
                    cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00554340.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()