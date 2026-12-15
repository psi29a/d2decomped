# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cb2c0 (unit_sound_stop_own) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_sound_stop_own.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cb2c0

The tracing agent chose the name; unit-sounds.md already cites this function as
"Dying stops its own playing sounds" and as the MonSounds mode DD (0xc) handler.

FUN_004cb2c0 takes one stack pointer X at [EBP+8], RET 0x4, and returns nothing
worth checking. It first asks GetSndUnitType (FUN_004ca320, the unit in ESI);
the gate needs type 1. Then d2d_uniques_boss_sound(X) gives a MonSounds row R;
a null R ends the function. A null X instead hits the assert triple at line
0xc2c (FUN_00408090 hands back its call site, FUN_00408a60 reports, FUN_00681e09
exits). The main path walks X's playing-sounds queue: head at [X+0x78], nodes of
{item at +0, next at +4}. Per entry the item goes through the DAT_007c5458 list
search FUN_004b9ca0, and sound_group_first_row (FUN_00481890) gives that group's
first row. When it equals any field of R among +0x4, +0x1c, +0x34, +0x68, +0x44,
+0x48, +0x4c, +0x50, +0x70, +0x74 and +0x78, the entry stops through
FUN_004ba790(item in ECX, X in EDX, 1 on the stack).

Hooks: GetSndUnitType (returns a controlled type), d2d_uniques_boss_sound (a
controlled row or 0), the item list search and sound_group_first_row (case
dicts, nstack 0 each) and the stop call (nstack 1; real code cleans its stack
word). The assert triple's two front helpers are hooked to record their words;
exit raises Fatal. Fixed cases cover the main walk with a mid and a late-field
match, a closed gate, a null row, a null unit and an empty queue. --mutation-check
plants one defect at a time in the model; fixed cases must catch each mutant.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4CB2C0
GET_TYPE = 0x4CA320         # GetSndUnitType, the unit in ESI, plain RET
BOSS_SOUND = 0x4CA410       # d2d_uniques_boss_sound, the unit in EAX, plain RET
ITEM_LOOKUP = 0x4B9CA0      # DAT_007c5458 list search on [entry+8], plain RET
FIRST_ROW = 0x481890        # sound_group_first_row (names.tsv), plain RET
STOP = 0x4BA790             # stop call; ECX item, EDX unit, stack word, RET 0x4
ADDRESS_CALL = 0x408090     # hands back the address its CALL left
REPORT = 0x408A60           # the diagnostic
FATAL_EXIT = 0x681E09       # exit(-1), which the real code does not pass
QUEUE_OFF = 0x78            # the playing-sounds queue head at [X+0x78]
REPORT_FILE = 0x6CC837      # the second word of the assert triple
CALL_SITE = 0x4CB2F5        # what FUN_00408090 hands back from line 0xc2c
R_FIELDS = [0x04, 0x1C, 0x34, 0x68, 0x44, 0x48, 0x4C,
            0x50, 0x70, 0x74, 0x78]   # the row fields compared, in order


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class Rig:
    """Hooks every callee; records events and returns controlled values."""

    def __init__(self):
        self.case = {}
        self.events = []

    def hook_up(self, machine):
        machine.hook(GET_TYPE, self.on_type, 0)
        machine.hook(BOSS_SOUND, self.on_boss_sound, 0)
        machine.hook(ITEM_LOOKUP, self.on_lookup, 0)
        machine.hook(FIRST_ROW, self.on_first_row, 0)
        machine.hook(STOP, self.on_stop, 1)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        self.exit_status = None
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_type(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("type", unit))
        return self.case["unit_type"]

    def on_boss_sound(self, machine):
        unit = machine.mu.reg_read(UC_X86_REG_EAX)
        self.events.append(("boss_sound", unit))
        return self.case["r"]

    def on_lookup(self, machine):
        item = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("lookup", item))
        return self.case["search"].get(item, 0)

    def on_first_row(self, machine):
        group = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("first_row", group))
        return self.case["first_rows"].get(group, 0)

    def on_stop(self, machine):
        item = machine.mu.reg_read(UC_X86_REG_ECX)
        unit = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("stop", item, machine.arg(0), unit))
        return 0

    def on_address(self, machine):
        site = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("address", site))
        return site

    def on_report(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        self.exit_status = machine.arg(0) & 0xFFFFFFFF
        raise Fatal(machine.arg(0))


def simulate(case, mutation=None):
    """Expected (events, fatal) from the case dicts and memory alone."""
    machine = case["machine"]
    x = case["x"]
    events = [("type", x)]

    unit_type = case["unit_type"]
    gate = unit_type == 2 if mutation == "gate_constant_two" else unit_type == 1
    if not gate:
        return events, False

    r = case["r"]
    events.append(("boss_sound", x))
    if r == 0:
        return events, False
    if x == 0:
        events += [("address", CALL_SITE), ("report", REPORT_FILE, CALL_SITE)]
        return events, True

    head_off = QUEUE_OFF + 4 if mutation == "queue_head_offset_wrong" else QUEUE_OFF
    nd = machine.r32(x + head_off)
    while nd != 0:
        item = machine.r32(nd)
        next_off = 8 if mutation == "queue_next_offset_eight" else 4
        nxt = machine.r32(nd + next_off)
        key = nd if mutation == "search_key_is_node" else item
        events.append(("lookup", key))
        group = case["search"].get(key, 0)
        first_row = case["first_rows"].get(group, 0)
        events.append(("first_row", group))

        fields = R_FIELDS[:5] if mutation == "match_fields_truncated" else R_FIELDS
        matched = any(first_row == machine.r32(r + off) for off in fields)
        if mutation == "match_inverted":
            matched = not matched
        if matched:
            flag = 0 if mutation == "stop_flag_zero" else 1
            events.append(("stop", item, flag, x))
            if mutation == "stop_break_after_match":
                break
        nd = nxt
    return events, False


def layout(machine, case):
    """Rebuild every field each run: runs must not see the previous run's state."""
    x = case["x"]
    if x:
        machine.w32(x + QUEUE_OFF, case["head"])
        machine.w32(x + QUEUE_OFF + 4, 0)       # the wrong-offset sentinel stays clear
    for i, nd in enumerate(case["nodes"]):
        machine.w32(nd, case["keys"][i])
        machine.w32(nd + 4, case["nxt"][i])
        machine.w32(nd + 8, 0)                  # the next-offset mutant sentinel
    for i, off in enumerate(R_FIELDS):
        if case["r"]:
            machine.w32(case["r"] + off, case["rvals"][i])


def run_case(machine, rig, case, mutation=None):
    rig.case = case
    layout(machine, case)
    want_events, want_fatal = simulate(case, mutation)
    rig.events.clear()
    got_fatal = False
    rig.exit_status = None
    try:
        machine.call(ADDR, case["x"], limit=10_000)
    except Fatal:
        got_fatal = True
    if rig.events != want_events:
        raise CaseFailure(f"events {rig.events}, want {want_events}")
    if got_fatal != want_fatal:
        raise CaseFailure(f"fatal {got_fatal}, want {want_fatal}")
    if got_fatal and rig.exit_status != 0xFFFFFFFF:
        raise CaseFailure(f"exit status {rig.exit_status:#x}, want 0xffffffff")


# The five fixed cases. Each entry is (item_key, group); matches list pairs of
# (entry index into entries, R_FIELDS index whose value equals that entry's row).
FIXED_SPECS = [
    # name, unit_type, x_null, r, entries, matches
    ("main", 1, False, True,
     [(0x101, 11), (0x202, 22), (0x303, 33)],
     [(1, len(R_FIELDS) - 1), (2, 0)]),
    ("gate_off", 3, False, True, [(0x104, 14)], [(0, 3)]),
    ("boss_null", 1, False, False, [(0x107, 17)], []),
    ("fatal_null_unit", 1, True, True, [], []),
    ("empty_queue", 1, False, True, [], []),
]


def make_case(machine, spec):
    _, unit_type, x_null, r_on, entries, matches = spec
    case = {"machine": machine, "unit_type": unit_type, "x": 0 if x_null else None,
            "r": 0, "search": {}, "first_rows": {}, "nodes": [], "keys": [], "nxt": []}
    if not x_null:
        case["x"] = machine.alloc(0x80)
    nodes = [machine.alloc(16) for _ in entries]
    for i, (key, group) in enumerate(entries):
        case["keys"].append(key)
        case["nxt"].append(nodes[i + 1] if i + 1 < len(nodes) else 0)
        case["search"][key] = group
        case["first_rows"][group] = 200 + 37 * i          # disjoint from the R fields
    case["nodes"] = nodes
    case["head"] = nodes[0] if nodes else 0

    if r_on:
        case["r"] = machine.alloc(0x80)
        case["rvals"] = [9000 + 61 * i for i in range(len(R_FIELDS))]
        for entry_idx, field_idx in matches:
            group = case["search"][case["keys"][entry_idx]]
            case["rvals"][field_idx] = case["first_rows"][group]
    else:
        case["rvals"] = []
    return case


def random_case(machine, rng):
    x_null = rng.random() < 0.1
    n = rng.randrange(4)
    entries = [(0x1000 + 0x37 * i, 5000 + 11 * i) for i in range(n)]
    matches = []
    for i in range(n):
        if rng.random() < 0.4:
            matches.append((i, rng.randrange(len(R_FIELDS))))
    case = make_case(machine, ("random", rng.randrange(8), x_null, rng.random() < 0.85,
                               entries, matches))
    return case


MUTATIONS = [
    "gate_constant_two",         # the type gate needs 2 instead of 1
    "match_fields_truncated",    # only the first five row fields are compared
    "match_inverted",            # stop when no field equals the boss row
    "stop_flag_zero",            # the stop call pushes 0 instead of 1
    "queue_next_offset_eight",   # the walk takes [nd+8] as next
    "queue_head_offset_wrong",   # the head is read at +0x7c instead of +0x78
    "search_key_is_node",        # the lookup key is the node address, not its item
    "stop_break_after_match",    # the walk ends after the first stop
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig()
    rig.hook_up(machine)

    cases = []
    for spec in FIXED_SPECS:
        cases.append((spec[0], make_case(machine, spec)))

    rng = random.Random(args.seed)
    n_random = max(0, args.count - len(cases))
    for _ in range(n_random):
        cases.append(("random", random_case(machine, rng)))

    failures = 0
    for index, (name, case) in enumerate(cases):
        try:
            run_case(machine, rig, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index} ({name}): FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"{len(cases)} cases ok")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, (_, case) in enumerate(cases):
                try:
                    run_case(machine, rig, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            elif caught_at >= len(FIXED_SPECS):
                uncaught.append(mutation)
                print(f"mutant {mutation}: only caught at case {caught_at}, not by a fixed case")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()