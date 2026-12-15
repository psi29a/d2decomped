# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_004c52e0 (unit_target_point) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_target_point.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c52e0

FUN_004c52e0 (fastcall ECX the unit, EDX the x-out pointer, one stack word the
y-out pointer, `RET 4`, always answers 1) resolves the target pair its callers
ask for — collision.md's default-offset site and skills-frontier.md's "target
point" family among them. In order:

* `unit_target_checked` (FUN_004648f0, names.tsv) runs first with the unit;
* no target: the unit's own path word at `[unit+0x2c]` is pushed to
  FUN_00648a00 then FUN_00648a10, one call each, and their two answers become
  the pair;
* a target whose type word is 2, 4 or 5 reads the static pair from its path at
  `+0xc` and `+0x10`, with no getter calls; any other type goes through
  `path_get_x` / `path_get_y` (names.tsv) on `[target+0x2c]`, and a target
  without a path yields zeros without any call;
* whichever pair ends up stored, a zero in either word sends FUN_004c51e0 the
  very same three arguments (its answer is ignored).

## The oracle

The unit, its target and both paths are scratch blocks; every callee is hooked
with a stub that records its arguments — including the pointer values
themselves — and answers controlled numbers, so branch order, getter inputs,
the stored pair and the reset call are all checked against a per-case model
built from the same allocations.

`--mutation-check` flips one formula per defect: `reset_never`,
`static_types_extra_3`, `static_offset_swap`, `dyn_pair_swapped` and
`own_path_word_dropped`.

d2d has no counterpart of this pair resolver (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C52E0            # the pair resolver; fastcall ECX unit, EDX x-out, stack y-out, RET 4
CHECKED = 0x4648F0         # unit_target_checked: ECX the unit, no stack words (names.tsv)
TARGET_PATH_X = 0x6488C0   # path_get_x on a target's path; one pushed word (names.tsv)
TARGET_PATH_Y = 0x648900   # path_get_y (ditto)
OWN_PATH_X = 0x648A00      # unnamed: x of the unit's own path at [unit+0x2c]; one pushed word
OWN_PATH_Y = 0x648A10      # unnamed: y (ditto)
RESET = 0x4C51E0           # unnamed fallback; receives the same three arguments, answer ignored
STATIC_TYPES = (2, 4, 5)   # a target of these types reads its path's words directly

EV_CHECKED = "unit_target_checked"
EV_TARGET_X = "path_get_x"
EV_TARGET_Y = "path_get_y"
EV_OWN_X = f"FUN_{OWN_PATH_X:08x}"     # no names.tsv name for the two getters below yet
EV_OWN_Y = f"FUN_{OWN_PATH_Y:08x}"
EV_RESET = f"FUN_{RESET:08x}"

CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_004c52e0 on game.exe against a rigged unit, target and output pair."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []          # one record per callee of this case, in call order
        self.target_addr = 0      # what unit_target_checked answers for this case
        self.dyn_x = 0            # what every dynamic getter answers for this case
        self.dyn_y = 0

    def install(self):
        m = self.machine

        def checked(e):
            self.events.append((EV_CHECKED, _u32(e.mu.reg_read(UC_X86_REG_ECX))))
            return self.target_addr

        def getter(label, which):
            def handler(e):
                self.events.append((label, _u32(e.arg(0))))
                return self.dyn_x if which == "x" else self.dyn_y
            return handler

        def reset(e):
            self.events.append((EV_RESET, _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return 0x5EED        # a sentinel the wrapper must not forward (it answers 1)

        m.hook(CHECKED, checked, 0)
        m.hook(TARGET_PATH_X, getter(EV_TARGET_X, "x"), 1)
        m.hook(TARGET_PATH_Y, getter(EV_TARGET_Y, "y"), 1)
        m.hook(OWN_PATH_X, getter(EV_OWN_X, "x"), 1)
        m.hook(OWN_PATH_Y, getter(EV_OWN_Y, "y"), 1)
        m.hook(RESET, reset, 1)

    def run_case(self, case):
        """Write the blocks, call the function; hand back events plus both stored words."""
        m = self.machine
        self.events.clear()
        self.dyn_x, self.dyn_y = _u32(case["dyn_x"]), _u32(case["dyn_y"])
        unit = m.alloc(0x40)                      # zero-filled; only its path is read
        target = 0 if case["target_null"] else m.alloc(0x40)
        self.target_addr = target
        t_path = 0
        if target:
            target_view = m.view("unit", target)
            target_view.type = _u32(case["t_type"])
            t_path = 0 if case["t_path_zero"] else m.alloc(0x40)
            target_view.path = _u32(t_path)
            if t_path and case["t_type"] in STATIC_TYPES:
                path_view = m.view("static_path", t_path)
                path_view.x = _u32(case["t_static_x"])
                path_view.y = _u32(case["t_static_y"])
        m.view("unit", unit).path = _u32(case["own_word"])
        x_out = m.alloc(8)                        # both output slots start zeroed;
        y_out = m.alloc(8)                        # only word +0 of each is written
        ret = m.call(FUNC, _u32(y_out), ecx=unit, edx=x_out, limit=CALL_LIMIT)
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        stored = (_u32(m.r32(x_out)), _u32(m.r32(y_out)))
        ctx = {"unit": unit, "target": target, "t_path": t_path, "x_out": x_out, "y_out": y_out}
        return _u32(ret), list(self.events), stored, ctx


def model(case, ctx, mutation=None):
    """The (events, stored pair) a correct run produces; pointers come from ctx."""
    events = [(EV_CHECKED, _u32(ctx["unit"]))]
    if not ctx["target"]:                         # no target: the unit's own path word feeds both getters
        word = 0 if mutation == "own_path_word_dropped" else _u32(case["own_word"])
        events += [(EV_OWN_X, word), (EV_OWN_Y, word)]
        x, y = case["dyn_x"], case["dyn_y"]
    elif case["t_type"] in STATIC_TYPES or (mutation == "static_types_extra_3" and case["t_type"] == 3):
        # types 2/4/5 read the pair straight from the path (type 3 under the mutation)
        if mutation == "static_offset_swap":
            x, y = _u32(case["t_static_y"]), _u32(case["t_static_x"])
        else:
            x, y = case["t_static_x"], case["t_static_y"]
    elif not ctx["t_path"]:                       # a pathless target gives zeros without any getter call
        x, y = 0, 0
    else:                                         # any other type goes through the getters on [target+0x2c]
        path = _u32(ctx["t_path"])
        events += [(EV_TARGET_X, path), (EV_TARGET_Y, path)]
        if mutation == "dyn_pair_swapped":
            x, y = case["dyn_y"], case["dyn_x"]
        else:
            x, y = case["dyn_x"], case["dyn_y"]
    out_x, out_y = _u32(x), _u32(y)
    if (out_x == 0 or out_y == 0) and mutation != "reset_never":
        events.append((EV_RESET, _u32(ctx["unit"]), _u32(ctx["x_out"]), _u32(ctx["y_out"])))
    return events, (out_x, out_y)


FIXED_CASES = [
    {"target_null": True, "t_type": 2, "t_path_zero": False, "t_static_x": 1, "t_static_y": 2,
     "own_word": 0x50, "dyn_x": 0x7A, "dyn_y": 0x9B},   # no target: own path word feeds both getters
    {"target_null": False, "t_type": 2, "t_path_zero": False, "t_static_x": 0x1234, "t_static_y": 0x5678,
     "own_word": 0x51, "dyn_x": 0xAA, "dyn_y": 0xBB},   # static pair for type 2, distinct from the dyn values
    {"target_null": False, "t_type": 5, "t_path_zero": False, "t_static_x": 7, "t_static_y": 7,
     "own_word": 0x52, "dyn_x": 0xCC, "dyn_y": 0xDD},   # static pair for type 5
    {"target_null": False, "t_type": 1, "t_path_zero": True, "t_static_x": 1, "t_static_y": 2,
     "own_word": 0x53, "dyn_x": 0xEE, "dyn_y": 0xFF},   # pathless target: zeros, reset fires
    {"target_null": False, "t_type": 3, "t_path_zero": False, "t_static_x": 0x21, "t_static_y": 0x22,
     "own_word": 0x54, "dyn_x": 0x44, "dyn_y": 0x66},   # type 3 stays dynamic; the memory pair differs
    {"target_null": False, "t_type": 6, "t_path_zero": False, "t_static_x": 9, "t_static_y": 10,
     "own_word": 0x55, "dyn_x": 0, "dyn_y": 8},         # a dynamic zero in x resets too
    {"target_null": False, "t_type": 4, "t_path_zero": False, "t_static_x": 0x33, "t_static_y": 0,
     "own_word": 0x56, "dyn_x": 0x12, "dyn_y": 0x13},   # a static zero in y resets too
    {"target_null": False, "t_type": 1, "t_path_zero": False, "t_static_x": 0x44, "t_static_y": 0x55,
     "own_word": 0, "dyn_x": 0x66, "dyn_y": 0},         # a dynamic zero in y resets too
]


def make_case(rng):
    t_type = rng.randrange(7)
    return {
        "target_null": rng.randrange(3) == 0,
        "t_type": t_type,
        # a static read would dereference null for types 2/4/5, so their paths stay real
        "t_path_zero": (rng.randrange(2) == 0) and t_type not in STATIC_TYPES,
        "t_static_x": rng.randrange(0x1000),
        "t_static_y": rng.randrange(0x1000),
        "own_word": rng.choice((rng.randrange(1, 0x100), 0)),
        "dyn_x": rng.randrange(0x200),
        "dyn_y": rng.randrange(0x200),
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES)) + 20
    for number in range(total):
        case = FIXED_CASES[number] if number < len(FIXED_CASES) else make_case(rng)
        ret, events, stored, ctx = rig.run_case(case)
        want_events, want_xy = model(case, ctx, mutation)
        problems = []
        if ret != 1:
            problems.append(f"returned {ret} instead of 1")
        if len(events) != len(want_events):
            problems.append(f"made {len(events)} callee calls, expected {len(want_events)}")
        for index, (got, want) in enumerate(zip(events, want_events, strict=False)):
            if got != want:
                problems.append(f"call {index}: game.exe made {got}, model expected {want}")
        if stored != want_xy:
            problems.append(f"stored pair {stored} != expected {want_xy}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "reset_never",           # a zero word in the pair would not send FUN_004c51e0 the fallback call
    "static_types_extra_3",  # type 3 would join the static types instead of the dynamic ones
    "static_offset_swap",    # the static pair would read +0x10 into x and +0xc into y
    "dyn_pair_swapped",      # the dynamic getters' answers would reach x and y swapped
    "own_path_word_dropped",  # the null-target branch would call its getters with zero instead of [unit+0x2c]
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES)) + 20} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()