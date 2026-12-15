# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004dd6e0 (unit_grid_add_object) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_grid_add_object.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004dd6e0

FUN_004dd6e0 (`0x4dd6e0..0x4dd7bf`, 208 bytes, `ret 4`) takes EAX the unit,
EBX the grid and one stack word, a cell. The grid carries a used count at
+0xea64 and 3000 entries of 0x14 bytes from +4, so the count sits right after
the array. The call takes the count, adds one to it, and when the old count
was under 3000 writes an entry in that slot:

| entry | value |
|---|---|
| +0x00 | 2, the entry kind |
| +0x04 | the spot x × 8 |
| +0x08 | the spot y × 8 |
| +0x0c | the unit |
| +0x10 | the cell's chain link (0 when the entry ends the chain) |

The count still goes up when it was 3000 or more: that path skips the entry,
the grid flag and the cell. The spot comes from the unit's path, on the gate
`FUN_005b2f70` uses too: a type at `[unit]` of 2, 4 or 5 reads the static path
(x at `path+0xc`, y at `path+0x10`, no null check), the other types call
`path_get_x` / `path_get_y` on `unit+0x2c` and a null path gives 0 for both.
Then `DAT_006ce274` (8) is OR'd into the grid's first dword and the entry is
appended to the cell's chain at `cell+0x10`, walking to the tail. The answer
is the old chain tail, the count on the skipped path and 0 on an empty chain.

At a count of 3000 - 1 the entry is the last of the array (grid + 0xea50 to
grid + 0xea63, x at grid + 0xea54), and the count at grid + 0xea64, just past
the array, becomes 3000 with the insertion.

The one caller `FUN_004dd7c0` (the grid fill) adds a kind 0 entry for a unit
and, when its flags_ex bit 0x80 is set (an object drawn, lighting.md), this
one as well. `FUN_004dd600` (`unit_grid_add_unit_b`) is this body with the
kind word 0; the two differ in that word and in the shape of the tail walk
(unnamed-frontier.md).

## The oracle

The two spot getters are hooked and answer from a script. The grid, the unit
and the cell are planted, the call runs, and the model computes the counter,
the grid flag, the five entry dwords, the chain and the answer before the call
and compares after it. The model writes its dwords in the program's order, so
the last free slot and the count just past the array come out as the engine
leaves them.

`--mutation-check` flips one expectation per defect, checked against the fixed
list first so `--count 1` reaches it.

d2d keeps its own unit grid (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DD6E0
SPOT_X = 0x6488C0          # path_get_x; hooked
SPOT_Y = 0x648900          # path_get_y; hooked
GRID_COUNT = 0xEA64        # the used count, right after the array
GRID_ARRAY = 0x4           # the first entry
GRID_FLAG = 0x0            # the dword DAT_006CE274 is OR'd into
FLAG_DAT = 0x6CE274        # the grid's "something was added" flag, 8 in 1.14d
ENTRY_SIZE = 0x14          # the stride of the entries
ENTRY_KIND = 2             # the kind word this function writes
ENTRY_LIMIT = 0xBB8        # 3000 entries
GRID_SIZE = 0x12000        # the grid buffer, with room for a planted stride
CELL_LINK = 0x10           # the chain link, on a cell and on an entry
STATIC_TYPES = (2, 4, 5)   # [unit] values whose spot comes from the static path words
STATIC_X = 0xC             # path + 0xc: the static x
STATIC_Y = 0x10            # path + 0x10: the static y
PATH_FIELD = 0x2C          # unit + 0x2c: the path
CHAIN_LIMIT = 8            # how far the observed chain is walked
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.spot_x = 0                 # what SPOT_X answers
        self.spot_y = 0                 # what SPOT_Y answers
        self.log = []                   # (kind, argument) in call order

    def install(self):
        m = self.machine

        def spot_x(e):
            self.log.append(("getx", _u32(e.arg(0))))
            return _u32(self.spot_x)

        def spot_y(e):
            self.log.append(("gety", _u32(e.arg(0))))
            return _u32(self.spot_y)

        m.hook(SPOT_X, spot_x, 1)
        m.hook(SPOT_Y, spot_y, 1)


def build(machine, seed, **overrides):
    """A grid, a unit with a path, a cell and its chain."""
    rng = random.Random(seed)
    unit_type = rng.choice((0, 1, 2, 3, 4, 5, 6, 7))
    cfg = {"unit_type": unit_type, "has_path": rng.random() < 0.75,
           "count": rng.choice((0, 1, 2, 7, 0x12C, 0xBB7)),
           "flags": rng.choice((0, 8, 0x30)), "chain": rng.choice((0, 1, 2, 3)),
           "flag_dat": machine.r32(FLAG_DAT),
           "static_x": rng.choice((0x14, 0x28)), "static_y": rng.choice((0x28, 0x64)),
           "spot_x": rng.choice((0x1E, 0x32)), "spot_y": rng.choice((0x3C, 0x0A))}
    cfg.update(overrides)
    if cfg["unit_type"] in STATIC_TYPES:
        cfg["has_path"] = True          # the static branch reads the path without a null check

    grid = _u32(machine.alloc(GRID_SIZE))
    unit = _u32(machine.alloc(0x100))
    path = _u32(machine.alloc(0x40)) if cfg["has_path"] else 0
    cell = _u32(machine.alloc(0x20))
    machine.w32(grid + GRID_COUNT, _u32(cfg["count"]))
    machine.w32(grid + GRID_FLAG, _u32(cfg["flags"]))
    unit_view = machine.view("unit", unit)
    unit_view.type = _u32(cfg["unit_type"])
    unit_view.path = path
    if path:
        machine.w32(path + STATIC_X, _u32(cfg["static_x"]))
        machine.w32(path + STATIC_Y, _u32(cfg["static_y"]))

    nodes = []
    for _ in range(cfg["chain"]):
        node = _u32(machine.alloc(0x20))
        machine.w32(node + CELL_LINK, 0)
        link_at = cell if not nodes else nodes[-1]
        machine.w32(link_at + CELL_LINK, node)
        nodes.append(node)
    head = nodes[0] if nodes else 0
    return dict(cfg, grid=grid, unit=unit, path=path, cell=cell, nodes=tuple(nodes), head=head)


def slot(cfg, claim):
    """Where the entry lands: the slot for the old count, with a planted stride or base."""
    stride = ENTRY_SIZE + 4 if claim == "entry_stride_wrong" else ENTRY_SIZE
    base = GRID_ARRAY + 4 if claim == "entry_base_wrong" else GRID_ARRAY
    return _u32(cfg["grid"]) + base + _u32(cfg["count"]) * stride


def spot_value(cfg, static_value, dynamic_value, gate, null_call,
               offset_wrong, getter_dropped, unit_arg):
    """One spot word: which source runs, what it gives and what it is called with."""
    unit_type = _u32(cfg["unit_type"])
    static = unit_type in STATIC_TYPES
    if gate == "dropped":
        static = False
    elif gate == "inverted":
        static = not static
    elif gate == "type_two_dynamic" and unit_type == 2:
        static = False
    elif gate == "type_five_dynamic" and unit_type == 5:
        static = False
    if static:
        return (dynamic_value if offset_wrong else static_value), False
    if not _u32(cfg["path"]) and not null_call:
        return 0, False                     # a null path gives 0 without a call
    if getter_dropped:
        return 0, False
    return dynamic_value, _u32(cfg["unit"]) if unit_arg else _u32(cfg["path"])


def expected(cfg, claim):
    """The call log, the planted dwords, the chain and the answer, one defect planted."""
    log = []
    grid = _u32(cfg["grid"])
    cell = _u32(cfg["cell"])
    unit = _u32(cfg["unit"])
    nodes = list(cfg["nodes"])
    old = _u32(cfg["count"])
    mem = {grid + GRID_COUNT: old, grid + GRID_FLAG: _u32(cfg["flags"])}

    limit = ENTRY_LIMIT + 1 if claim == "bound_one_high" else ENTRY_LIMIT
    if claim != "counter_not_incremented":
        mem[grid + GRID_COUNT] = _u32(old + 1)
    if old >= limit:
        answer = 0 if claim == "retval_dropped" else old
        return log, mem, tuple(nodes), answer

    entry = slot(cfg, claim)
    mem[entry + (8 if claim == "entry_kind_offset_wrong" else 0)] = (
        0 if claim == "entry_kind_zero" else
        1 if claim == "entry_kind_one" else ENTRY_KIND)
    mem[entry + 0xC] = 0 if claim == "entry_unit_zero" else unit
    mem[entry + CELL_LINK] = entry if claim == "entry_link_self" else 0

    gate_x = ("dropped" if claim == "x_static_gate_dropped" else
              "inverted" if claim == "x_static_gate_inverted" else
              "type_two_dynamic" if claim == "x_type_two_dynamic" else
              "type_five_dynamic" if claim == "x_type_five_dynamic" else None)
    gate_y = ("dropped" if claim == "y_static_gate_dropped" else
              "inverted" if claim == "y_static_gate_inverted" else None)
    x_value, x_called = spot_value(cfg, _u32(cfg["static_x"]), _u32(cfg["spot_x"]), gate_x,
                                   claim == "x_null_path_getter", claim == "x_static_offset_wrong",
                                   claim == "x_dynamic_getter_dropped", claim == "x_getter_unit_arg")
    if x_called:
        log.append(("getx", _u32(cfg["unit"]) if claim == "x_getter_unit_arg" else _u32(cfg["path"])))
    y_value, y_called = spot_value(cfg, _u32(cfg["static_y"]), _u32(cfg["spot_y"]), gate_y,
                                   claim == "y_null_path_getter", claim == "y_static_offset_wrong",
                                   claim == "y_dynamic_getter_dropped", claim == "y_getter_unit_arg")
    if y_called:
        log.append(("gety", _u32(cfg["unit"]) if claim == "y_getter_unit_arg" else _u32(cfg["path"])))

    if claim == "x_y_swapped":
        x_word, y_word = _u32(y_value << 3), _u32(x_value << 3)
    else:
        x_word = _u32(x_value << (4 if claim == "x_scale_wide" else 2 if claim == "x_scale_wrong" else 3))
        y_word = _u32(y_value << (2 if claim == "y_scale_wrong" else 3))
    mem[entry + 0x4] = x_word
    mem[entry + 0x8] = y_word

    flag = 0x10 if claim == "flag_or_value_wrong" else _u32(cfg["flag_dat"])
    if claim != "flag_or_dropped":
        target = grid + 4 if claim == "flag_or_at_wrong_offset" else grid + GRID_FLAG
        mem[target] = _u32(mem.get(target, 0) | flag)

    if claim == "cell_append_at_head":                  # bug: the entry goes in front
        mem[entry + CELL_LINK] = _u32(cfg["head"])
        mem[cell + CELL_LINK] = entry
        chain = [entry] + nodes
    elif claim == "cell_walk_stops_early" and len(nodes) > 1:
        mem[nodes[0] + CELL_LINK] = entry               # bug: the walk stops at the first node
        chain = [nodes[0], entry] + nodes[1:]
    elif nodes:
        link_at = nodes[-1] + CELL_LINK
        mem[link_at] = 0 if claim == "cell_tail_link_zeroed" else entry
        chain = nodes if claim == "cell_tail_link_zeroed" else nodes + [entry]
    else:
        link_at = cell + (0x14 if claim == "cell_head_ignored" else CELL_LINK)
        mem[link_at] = 0 if claim == "cell_tail_link_zeroed" else entry
        chain = [] if claim in ("cell_tail_link_zeroed", "cell_head_ignored") else [entry]

    answer = nodes[-1] if nodes else 0
    if claim == "retval_is_entry":
        answer = entry
    elif claim == "retval_dropped":
        answer = 0
    return log, mem, tuple(chain), answer


def in_grid(cfg, entry):
    """Whether the slot lies inside the planted grid buffer (a wrapped count does not)."""
    return entry + ENTRY_SIZE <= _u32(cfg["grid"]) + GRID_SIZE


def observe(machine, cfg, entry):
    """What the grid and the cell hold after the call."""
    grid = _u32(cfg["grid"])
    walked = []
    node = machine.r32(_u32(cfg["cell"]) + CELL_LINK)
    while node and len(walked) < CHAIN_LIMIT:
        walked.append(node)
        node = machine.r32(_u32(node) + CELL_LINK)
    return (("count", machine.r32(grid + GRID_COUNT)),
            ("flags", machine.r32(grid + GRID_FLAG)),
            ("entry", tuple(machine.r32(entry + 4 * i) for i in range(5))
             if in_grid(cfg, entry) else ()),
            ("chain", tuple(walked)))


def want_snapshot(mem, cfg, entry, chain):
    grid = _u32(cfg["grid"])
    return (("count", mem.get(grid + GRID_COUNT, 0)),
            ("flags", mem.get(grid + GRID_FLAG, 0)),
            ("entry", tuple(mem.get(entry + 4 * i, 0) for i in range(5))
             if in_grid(cfg, entry) else ()),
            ("chain", tuple(chain)))


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.spot_x = _u32(cfg["spot_x"])
    rig.spot_y = _u32(cfg["spot_y"])

    got = machine.call(FUNC, _u32(cfg["cell"]),
                       regs={"eax": _u32(cfg["unit"]), "ebx": _u32(cfg["grid"])},
                       limit=CALL_LIMIT)

    want_log, mem, want_chain, want_answer = expected(cfg, claim)
    entry = slot(cfg, claim)

    def require(label, got_value, want_value):
        if got_value != want_value:
            raise CaseFailure(f"{label}: got {got_value} want {want_value}")

    require("call log", rig.log, want_log)
    require("grid state", observe(machine, cfg, entry),
            want_snapshot(mem, cfg, entry, want_chain))
    require("answer", _u32(got), want_answer)


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("first_slot", {"count": 0, "chain": 0, "unit_type": 0}),
    ("second_slot", {"count": 1, "chain": 1, "unit_type": 3}),
    ("type_two_static", {"count": 2, "unit_type": 2}),
    ("type_four_static", {"count": 3, "unit_type": 4}),
    ("type_five_static", {"count": 4, "unit_type": 5}),
    ("null_path", {"count": 5, "unit_type": 1, "has_path": False}),
    ("null_path_static_type", {"count": 6, "unit_type": 6, "has_path": False}),
    ("long_chain", {"count": 8, "chain": 3, "unit_type": 7}),
    ("last_free_slot", {"count": 0xBB7, "chain": 1}),
    ("limit_reached", {"count": 0xBB8, "chain": 2}),
    ("limit_passed", {"count": 0xBB9}),
    ("count_wrapped", {"count": 0xFFFFFFFF, "chain": 1}),
    ("flag_already_set", {"count": 9, "flags": 0x38, "chain": 1}),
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

    made = 0
    for index, (_name, over) in enumerate(FIXED):
        cfg = build(machine, 404_606 + index * 97, **over)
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
    print(f"ok: {made} cases for FUN_004dd6e0 unit_grid_add_object")

    if args.mutation_check:
        claims = ("counter_not_incremented", "bound_one_high", "entry_kind_zero",
                  "entry_kind_one", "entry_kind_offset_wrong", "entry_unit_zero",
                  "entry_link_self", "entry_stride_wrong", "entry_base_wrong",
                  "x_scale_wrong", "x_scale_wide", "y_scale_wrong", "x_y_swapped",
                  "x_static_gate_dropped", "x_static_gate_inverted",
                  "y_static_gate_dropped", "y_static_gate_inverted",
                  "x_static_offset_wrong", "y_static_offset_wrong",
                  "x_null_path_getter", "y_null_path_getter",
                  "x_dynamic_getter_dropped", "y_dynamic_getter_dropped",
                  "x_getter_unit_arg", "y_getter_unit_arg", "x_type_two_dynamic",
                  "x_type_five_dynamic", "flag_or_dropped", "flag_or_value_wrong",
                  "flag_or_at_wrong_offset", "cell_append_at_head",
                  "cell_walk_stops_early", "cell_head_ignored", "cell_tail_link_zeroed",
                  "retval_is_entry", "retval_dropped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 404_606 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {404_606 + probe * 97})"
                    else:
                        label = f"seed {args.seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 404_606 + probe * 97, **FIXED[probe][1])
                else:
                    cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004dd6e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()