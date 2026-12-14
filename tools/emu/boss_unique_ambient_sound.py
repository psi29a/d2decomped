# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cb950 (boss_unique_ambient_sound) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python boss_unique_ambient_sound.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cb950

FUN_004cb950 (`0x4cb950..0x4cb9b1`, 97 bytes, plain `RET`, no stack args) takes
the unit in EAX, the same implicit convention its caller FUN_004cbde0 (case
0x11) uses; collision.md's batch-8 section describes it as "play the boss
unique's ambient sound, throttled to once every 4+ ticks globally". The body:

1. `FUN_004ca320` (snd-unit type, unit in ESI) must answer exactly 1 or the
   call returns at once. With a fake unit it runs for real: type is `[unit]`,
   the conversion only fires for type 0, and the mode helper `FUN_00621190`
   is pure pointer arithmetic on the block.
2. `FUN_004ca410(unit)` answers a row record; a null answer returns. The chain
   behind it reaches several other game getters, so the hook hands back a
   controlled row page (or 0) instead of running it.
3. A tick read through `FUN_0044db00` minus the global at `0x7c88bc` must be
   at least 4 unsigned; below that the call returns without touching anything
   else. The hook answers a per-case sequence, so the three separate reads are
   individually observable: one for the gate, one pushed to the setter and one
   stamped over the global afterwards.
4. On the pass path: `FUN_004e40a0(3, 0, 0)` (hooked, distinct answer per case)
   gives a category base; `[row+0x78]` goes to ECX, base + 6 is pushed and
   `FUN_004b9a00(ecx, unit, base+6)` queues the sound (hooked, records all
   three inputs); then `FUN_004cab60(unit, second tick)` sets the unit's sound
   time (hooked) and a third tick overwrites `0x7c88bc`.

## The oracle

The fixed list covers each gate on its own edge: type 7, a null unit, a null
row, deltas of 1 and 3 below the threshold, delta exactly 4 (the inclusive
edge), and a wrap-around pair whose signed difference is negative while the
unsigned one is above 4. Random cases draw type 1 most of the time with the
other shapes as a minority. Verify runs the real function, records every hook
input and checks the queue call's three operands, the setter pair, the stamped
global against the third tick, and that the row page stays untouched; the
model computes its expectations from the case inputs before the call.

`--mutation-check` flips one expectation at a time, checked against the fixed
list first so `--count 1` reaches it: `type_gate_dropped`, `row_gate_inverted`,
`throttle_off_by_one`, `throttle_signed`, `category_drop_six`,
`row_field_at_7c`, `tick_order_swapped`, `setter_dropped`.

The d2d side keeps the string choice as `rules::boss_sound` (uniques.cpp) with
the row lookup in fight/setup.cpp; not compared here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CB950
TYPE_GETTER = 0x4CA320      # snd-unit type, runs for real (unit in ESI)
ROW_GETTER = 0x4CA410       # row record getter; hooked with a controlled page or 0
TICK = 0x44DB00             # global tick reader at 0x7a0498; hooked, per-read sequence
CATEGORY = 0x4E40A0         # category base for the sound id; hooked, distinct answer
QUEUE = 0x4B9A00            # queues (row field, unit, id): hooked, records inputs
SET_TIME = 0x4CAB60         # sets the unit's sound time: hooked, records the pair
THROTTLE_GLOBAL = 0x7C88BC  # last-run tick stamp
ROW_WORD_OFF = 0x78         # the queue's ECX comes from row + 0x78
ROW_OTHER_OFF = 0x7C        # a second controlled dword so row_field_at_7c diverges
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Budget(SystemExit):
    """The guest ran out of instruction budget before its return stub."""


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.script = {}                # what the hooks must answer for this case
        self.row_calls = []             # EAX values handed to ROW_GETTER
        self.ticks = []                 # every tick read, in order
        self.queues = []                # (ecx, edx, arg) triples of QUEUE calls
        self.setters = []               # (eax unit, arg) pairs of SET_TIME calls
        self.categories = []            # (ecx, edx, arg0, arg1) of CATEGORY calls

    def install(self):
        m = self.machine

        def row_getter(e):
            self.row_calls.append(_u32(e.mu.reg_read(UC_X86_REG_EAX)))
            return _u32(self.script.get("row", 0))

        def tick(e):
            value = _u32(self.script["ticks"].pop(0))
            self.ticks.append(value)
            return value

        def category(e):
            self.categories.append((_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                    _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                                    _u32(e.arg(0)), _u32(e.arg(1))))
            self.cat = _u32(self.script["cat"])
            return _u32(self.script["cat"])

        def queue(e):
            self.queues.append((_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                                _u32(e.arg(0))))
            return 1

        def set_time(e):
            self.setters.append((_u32(e.mu.reg_read(UC_X86_REG_EAX)), _u32(e.arg(0))))
            return 1

        m.hook(ROW_GETTER, row_getter, 0)
        m.hook(TICK, tick, 0)
        m.hook(CATEGORY, category, 2)
        m.hook(QUEUE, queue, 1)
        m.hook(SET_TIME, set_time, 1)


def build(machine, seed, force=None):
    """One unit/row/tick combination; the row word sits at its own controlled page."""
    rng = random.Random(seed)
    if force is None:
        force = "pass" if rng.random() >= 0.2 else rng.choice(("type_other", "null_unit", "null_row", "under", "wrap"))
    shape = force

    unit = _u32(machine.alloc(0x60))
    type_byte = {"type_other": 7, "null_unit": -1}.get(shape, 1)
    if shape == "null_unit":
        unit = 0
    else:
        machine.w32(unit, _u32(type_byte))

    row = 0
    row_word, other_word = rng.randrange(1, 1 << 32), rng.randrange(1, 1 << 32)
    while other_word == row_word:                  # the two controlled dwords must differ
        other_word = rng.randrange(1, 1 << 32)
    if shape != "null_row" and unit:
        row = _u32(machine.alloc(0x90))
        machine.w32(row + ROW_WORD_OFF, row_word)
        machine.w32(row + ROW_OTHER_OFF, other_word)

    base_tick = rng.randrange(1 << 32)
    if shape == "under":                                   # unsigned delta below 4
        last = _u32(base_tick - rng.randrange(1, 4))
    elif shape == "wrap":                                  # signed-negative, unsigned-above-4 pair
        last = 0x8000_0004
        base_tick = 0x10
    else:
        last = _u32(base_tick - rng.choice((4, 5, 100))) if shape != "null_row" else rng.randrange(1 << 32)

    ticks = [base_tick, _u32(base_tick + rng.randrange(1, 1000)), _u32(base_tick + rng.randrange(1, 1000))]
    while len(set(ticks)) < 2:                             # the setter arg and the stamp must differ
        ticks = [base_tick, _u32(base_tick + 1), _u32(base_tick + 7)]

    machine.w32(THROTTLE_GLOBAL, last)
    cfg = {"unit": unit, "type_byte": type_byte, "row": row, "row_word": row_word,
           "other_word": other_word, "last": last, "ticks": ticks,
           "cat": _u32(rng.randrange(1 << 32)), "shape": shape}
    return cfg


def verify(machine, rig, cfg, claim=None):
    rig.row_calls.clear()
    rig.ticks.clear()
    rig.queues.clear()
    rig.setters.clear()
    rig.categories.clear()

    unit, row = cfg["unit"], cfg["row"]
    type_ok = bool(unit) and _u32(cfg["type_byte"]) == 1
    delta = _u32(cfg["ticks"][0] - cfg["last"])               # the unsigned delta the code computes
    gate = type_ok and row != 0 and delta >= 4
    if claim == "type_gate_dropped" and unit and not type_ok:
        gate = True
    if claim == "row_gate_inverted" and type_ok and row == 0:
        gate = True
    if claim == "throttle_off_by_one":
        gate = type_ok and row != 0 and delta > 4
    if claim == "throttle_signed":
        s32 = delta - 0x1_0000_0000 if delta >= 0x8000_0000 else delta
        gate = type_ok and row != 0 and s32 >= 4

    rig.script = {"row": row, "ticks": list(cfg["ticks"]), "cat": cfg["cat"]}
    machine.w32(THROTTLE_GLOBAL, _u32(cfg["last"]))     # at verify time: builds may not be the last word on it
    before_page = machine.read(row, 0x90) if row else b""
    last_before = machine.r32(THROTTLE_GLOBAL)

    try:
        machine.call(FUNC, regs={"eax": unit}, limit=CALL_LIMIT)
    except RuntimeError as err:
        raise CaseFailure(f"the call faulted: {err}") from None
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise Budget("the call ran out of budget before its return stub")

    def require(label, got, want):
        if got != want:
            raise CaseFailure(f"{label}: got {got} want {want}")

    # the row getter runs whenever the type gate passed, before any tick read
    if type_ok:
        require("row-getter calls", rig.row_calls, [unit])
    else:
        require("row-getter calls", rig.row_calls, [])

    if gate:
        want_cat = _u32(cfg["cat"] - 6) if claim == "category_drop_six" else cfg["cat"]
        row_field = cfg["other_word"] if claim == "row_field_at_7c" else cfg["row_word"]
        require("category calls", rig.categories, [(3, 0, 0, 0)])
        require("queue calls", rig.queues, [(row_field, unit, _u32(want_cat + 6))])
        require("tick reads", rig.ticks, [_u32(t) for t in cfg["ticks"][:3]])
        setter_arg = cfg["ticks"][2] if claim == "tick_order_swapped" else cfg["ticks"][1]
        if claim == "setter_dropped":
            require("setter calls", rig.setters, [])
        else:
            require("setter calls", rig.setters, [(unit, _u32(setter_arg))])
    else:
        # a throttled call with a valid row still reads its first tick; nothing beyond it runs
        want_ticks = [] if not (type_ok and row != 0) else cfg["ticks"][:1]
        require("tick reads", rig.ticks, want_ticks)
        require("queue calls", rig.queues, [])
        require("setter calls", rig.setters, [])

    stamp = machine.r32(THROTTLE_GLOBAL)
    if gate:
        want_stamp = _u32(cfg["ticks"][0]) if claim == "tick_order_swapped" else _u32(cfg["ticks"][2])
        require("throttle stamp", stamp, want_stamp)
    else:
        require("throttle stamp untouched", stamp, last_before)

    page_now = machine.read(row, 0x90) if row else b""
    if before_page != page_now:
        raise CaseFailure("the row page changed")


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed (unit {cfg['unit']}, shape {cfg['shape']}): {err}") from None
    except Budget as err:
        raise SystemExit(f"case failed (unit {cfg['unit']}, shape {cfg['shape']}): {err}") from None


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

    # deterministic gate cases, then random ones filling --count
    fixed = []
    for shape, seed in (("type_other", 8_000_101), ("null_unit", 8_000_202), ("null_row", 8_000_303),
                        ("under", 8_000_404), ("pass", 8_000_505), ("wrap", 8_000_606)):
        cfg = build(machine, seed, force=shape)
        if shape == "pass":                  # the inclusive edge: delta exactly 4
            cfg["last"] = _u32(cfg["ticks"][0] - 4)
        fixed.append((shape, cfg))

    made = 0
    for _shape, cfg in fixed:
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
    print(f"ok: {made} cases for FUN_004cb950 boss_unique_ambient_sound")

    if args.mutation_check:
        claims = ("type_gate_dropped", "row_gate_inverted", "throttle_off_by_one", "throttle_signed",
                  "category_drop_six", "row_field_at_7c", "tick_order_swapped", "setter_dropped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed shapes first, then random probes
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
            print(f"caught FUN_004cb950.{claim}")
        print("mutants ok")


if __name__ == "__main__":

    main()