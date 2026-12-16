# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00548f80 (unit_walk_to_checked) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_walk_to_checked.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00548f80

FUN_00548f80 (`0x548f80..0x549072`, `ret 0x4`) resolves an id and a type into
a unit, checks two things about it, and moves the caller's unit to it.
`click_check` (net-packets.md:1312 calls it the range check) reaches it with
the game in ECX, the type in EDX, the id in EAX, the range on the stack and
the unit the command is for in EDI, which the packet handlers carry through
from their own EDX.

1. `FUN_00552f60(game, type, id)` (collision.md:780) finds the unit. A miss
   answers 1.
2. An asked type of 4 asks `inv_contains_item(player, unit, 0)`
   (names.tsv: the unit's own inventory); an answer answers 0.
3. The act of the command's unit and of the found one, each through
   `unit_room`, `room_level_id` and `level_act_index`, must agree or the
   answer is 2.
4. The found unit's own type word (+0) picks the position: 2, 4 and 5 read
   the record at +0x2c's +0xc and +0x10, the others read its path through
   `path_get_x` and `path_get_y`, 0 when there is no path.
5. `FUN_00548ef0(player, range, x, y)` runs the move and its answer passes
   through.

## The oracle

The find, the inventory check, the three room steps, the two path getters and
the move are hooked and logged with every argument. The game, the player, the
found record and its coordinate record are planted, the answers keyed by their
argument, the call runs, and the model computes the log and the answer.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: the client's walk commands are not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x548F80
FIND = 0x552F60                # FUN_00552f60(game, type, id): the unit, 0 on a miss
INVENTORY = 0x557FF0           # inv_contains_item(unit, item, inventory or the unit's)
UNIT_ROOM = 0x620BB0           # unit_room
ROOM_LEVEL = 0x61A1B0          # room_level_id
LEVEL_ACT = 0x6427F0           # level_act_index
PATH_X = 0x6488C0              # path_get_x
PATH_Y = 0x648900              # path_get_y
MOVE = 0x548EF0                # FUN_00548ef0(player, range, x, y), untraced
UNIT_TYPE = 0x0                # the found unit's own type word
UNIT_STEP = 0x2C               # its coordinate record or path
STEP_X = 0xC                   # the fixed x
STEP_Y = 0x10                  # the fixed y
INVENTORY_KIND = 4             # the asked type whose target sits in an inventory
FIXED_KINDS = (2, 4, 5)        # the type words that read the step's fields
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.answers = {}                # each hook's answer, keyed by its argument

    def install(self):
        m = self.machine

        def find(e):
            self.log.append(("find", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return _u32(self.answers["find"])

        def inventory(e):
            self.log.append(("inventory", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return _u32(self.answers["inventory"])

        def keyed(name):
            def run(e):
                argument = _u32(e.arg(0))
                self.log.append((name, argument))
                return _u32(self.answers[name][argument])
            return run

        def move(e):
            self.log.append(("move", _u32(e.mu.reg_read(UC_X86_REG_EAX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EBX)), _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(self.answers["move"])

        m.hook(FIND, find, 1)
        m.hook(INVENTORY, inventory, 1)
        m.hook(UNIT_ROOM, keyed("room"), 1)
        m.hook(ROOM_LEVEL, keyed("level"), 1)
        m.hook(LEVEL_ACT, keyed("act"), 1)
        m.hook(PATH_X, keyed("path_x"), 1)
        m.hook(PATH_Y, keyed("path_y"), 1)
        m.hook(MOVE, move, 2)


def build(machine, seed, **overrides):
    """A game, the unit the command is for, and the unit found with its step."""
    rng = random.Random(seed)
    cfg = {"game": _u32(machine.alloc(0x20)), "player": _u32(machine.alloc(0x20)),
           "kind": rng.choice((0, 1, 2, 4, 5)), "target": rng.choice((7, 0x21)),
           "span": rng.choice((0xA, 0x32)), "found_kind": rng.choice((0, 1, 2, 3, 4, 5, 6)),
           "x": rng.choice((0, 12, -40)), "y": rng.choice((0, 8, -16)),
           "inventory": rng.random() < 0.3, "act": rng.choice((0, 1, 2)),
           "answer": rng.choice((0, 1, 3))}
    cfg.update(overrides)

    record = _u32(machine.alloc(0x40))
    record_view = machine.view("unit", record)
    record_view.type = _u32(cfg["found_kind"])
    player_room = _u32(machine.alloc(0x10))
    found_room = _u32(machine.alloc(0x10))
    player_level = _u32(machine.alloc(0x10))
    found_level = _u32(machine.alloc(0x10))
    step = _u32(machine.alloc(0x20))
    record_view.path = 0 if cfg.get("no_path") else step
    machine.w32(step + STEP_X, _u32(cfg["x"]))
    machine.w32(step + STEP_Y, _u32(cfg["y"]))
    return dict(cfg, record=record, player_room=player_room, found_room=found_room,
                player_level=player_level, found_level=found_level, step=step)


def arm(rig, cfg):
    """Scripted answers for this case, keyed by the argument each hook sees."""
    rig.answers = {
        "find": _u32(cfg["record"]) if not cfg.get("miss") else 0,
        "inventory": 1 if cfg["inventory"] else 0,
        "room": {_u32(cfg["player"]): _u32(cfg["player_room"]),
                 _u32(cfg["record"]): _u32(cfg["found_room"])},
        "level": {_u32(cfg["player_room"]): _u32(cfg["player_level"]),
                  _u32(cfg["found_room"]): _u32(cfg["found_level"])},
        "act": {_u32(cfg["player_level"]): _u32(cfg["act"]),
                _u32(cfg["found_level"]): _u32(cfg.get("found_act", cfg["act"]))},
        "path_x": {_u32(cfg["step"]): _u32(cfg["x"])},
        "path_y": {_u32(cfg["step"]): _u32(cfg["y"])},
        "move": _u32(cfg["answer"]),
    }


def expected(machine, cfg, claim):
    """The call log and the answer."""
    log = []
    log.append(("find", _u32(cfg["game"]), _u32(cfg["kind"]), _u32(cfg["target"])))
    found = 0 if cfg.get("miss") else _u32(cfg["record"])
    if not found:
        return log, 0 if claim == "miss_returns_zero" else 1

    kind = _u32(cfg["kind"])
    asked = 5 if claim == "inventory_kind_wrong" else INVENTORY_KIND
    if kind == asked and claim != "inventory_check_dropped":
        log.append(("inventory", _u32(cfg["player"]), found, 0))
        held = 0 if claim == "inventory_answer_ignored" else (1 if cfg["inventory"] else 0)
        if held:
            return log, 0

    chains = {"player": (("room", _u32(cfg["player"])), ("level", _u32(cfg["player_room"])),
                         ("act", _u32(cfg["player_level"]))),
              "found": (("room", found), ("level", _u32(cfg["found_room"])),
                        ("act", _u32(cfg["found_level"])))}
    for side in (("found", "player") if claim == "act_calls_swapped" else ("player", "found")):
        log.extend(chains[side])
    left = _u32(cfg["act"])
    right = _u32(cfg.get("found_act", cfg["act"]))
    if left != right and claim != "act_check_dropped":
        return log, 2

    unit_kind = _signed(_u32(machine.view("unit", found).type))
    fixed = unit_kind in FIXED_KINDS
    if claim == "kind_branch_swapped":
        fixed = not fixed
    elif claim == "kind_branch_loose":
        fixed = True
    step = _u32(machine.view("unit", found).path)
    if fixed:
        field = STEP_Y if claim == "x_field_wrong" else STEP_X
        other = STEP_X if claim == "y_field_wrong" else STEP_Y
        x = _u32(machine.r32(step + field))
        y = _u32(machine.r32(step + other))
    else:
        if step:
            log.append(("path_x", step))
            log.append(("path_y", step))
            x, y = _u32(cfg["x"]), _u32(cfg["y"])
        else:
            if claim != "path_null_call":
                x = y = 0
            else:
                log.append(("path_x", 0))
                log.append(("path_y", 0))
                x = y = 0
        if claim == "path_calls_swapped":
            log[-2], log[-1] = log[-1], log[-2]

    if claim == "move_skipped":
        return log, 0
    subject = 0 if claim == "move_subject_dropped" else _u32(cfg["player"])
    span = 0 if claim == "move_range_dropped" else _u32(cfg["span"])
    if claim == "move_args_swapped":
        x, y = y, x
    log.append(("move", subject, span, x, y))
    return log, 0 if claim == "move_status_dropped" else _u32(cfg["answer"])


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    want_log, want_ret = expected(machine, cfg, claim)
    ret = _u32(machine.call(FUNC, _u32(cfg["span"]), ecx=_u32(cfg["game"]),
                            edx=_u32(cfg["kind"]),
                            regs={"eax": _u32(cfg["target"]), "edi": _u32(cfg["player"])},
                            limit=CALL_LIMIT))
    if ret != want_ret:
        raise CaseFailure(f"return: got {ret} want {want_ret}")
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    return False


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("found_none", {"miss": True}),
    ("item_in_inventory", {"kind": 4, "inventory": True}),
    ("item_kind_other", {"kind": 5, "inventory": True}),
    ("act_mismatch", {"found_act": 2}),
    ("walk_player", {"found_kind": 0}),
    ("walk_monster", {"found_kind": 1}),
    ("walk_object", {"found_kind": 2}),
    ("walk_missile", {"kind": 3, "found_kind": 3}),
    ("walk_item", {"found_kind": 4}),
    ("walk_high", {"found_kind": 6}),
    ("walk_no_path", {"found_kind": 1, "no_path": True}),
    ("move_answer", {"answer": 3, "found_kind": 2}),
)

CLAIMS = ("miss_returns_zero", "inventory_check_dropped", "inventory_kind_wrong",
          "inventory_answer_ignored", "act_check_dropped", "act_calls_swapped",
          "x_field_wrong", "y_field_wrong", "kind_branch_swapped", "kind_branch_loose",
          "path_null_call", "path_calls_swapped", "move_skipped", "move_subject_dropped",
          "move_range_dropped", "move_args_swapped", "move_status_dropped")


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
        cfg = build(machine, 812_667 + index * 57, **over)
        arm(rig, cfg)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(rig, cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00548f80 unit_walk_to_checked")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                cfg = dict(fixed[probe][1]) if probe < len(fixed) else build(machine, seed + 5000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00548f80.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()