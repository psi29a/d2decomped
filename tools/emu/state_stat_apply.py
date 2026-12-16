# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004d9d70 (state_stat_apply) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python state_stat_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d9d70

FUN_004d9d70 (`0x4d9d70..0x4d9e54`, fastcall ECX the unit, EDX a stat list the
caller may hand down, `RET 0x10` with the state, the stat, the value and the
param) writes one ItemStatCost stat into a unit's state stat list and returns
that list.

1. A null unit answers 0 without another call.
2. A local starts at 0, or at 4 when the stat is 0xac (alignment).
3. A list handed down in EDX is used as it stands. Otherwise the state's list
   is looked up with `FUN_006256b0(unit, state)`, and a list that comes back
   feeds the local through `FUN_00625d00(list, stat, param)`. With none, a new
   list comes from `FUN_006251f0(0, 0, 0, unit+0, unit+0xc)`, its state word
   is set by `FUN_006252d0(list, state)` and it is hung on the unit by
   `FUN_00626e10(unit, list, 1)`.
4. `FUN_00627150(list, stat, value, param)` (`stat_list_set`) writes the stat.
5. The alignment stat goes to `FUN_00463c00` with the unit in ECX, the local
   as its old byte in DL and the value pushed (collision.md). Every other
   stat with a negative id leaves here.
6. The tail bounds the stat by the count at `[[0x744304]+0xbd4]`, takes the
   row at `[[0x744304]+0xbcc] + stat*0x144` and, when that row's +5 byte
   tests against the mask at `0x6ce26c`, calls `FUN_00623f50` with the unit,
   the tag `.\\UNIT\\PlrSkills.cpp` (0x6db944) and line 0x5d2. The alignment
   stat reaches this tail as well.

Callers `FUN_0045ee20` (packet 0xa8) and `FUN_0045efa0` (packet 0xaa), both
naming this function in net-packets.md "States"; they hand EDX 0, so the
lookup and the create both run from the network.

## The oracle

The list lookup, the new list, the state word, the attach, the stat getter and
setter, the allegiance byte and the rate refresh are hooked and logged with
every argument. The unit, the handed-down list, the ItemStatCost table and its
count, the rows and both globals are planted, the call runs, and the model
computes the log and the returned list.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: its state stat lists are replayed from the packet
(net-packets.md "States").
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4D9D70
LIST_FIND = 0x6256B0         # FUN_006256b0: the state's stat list on the unit
LIST_NEW = 0x6251F0          # FUN_006251f0: a new stat list
LIST_SET_STATE = 0x6252D0    # FUN_006252d0: the list's state word
LIST_ATTACH = 0x626E10       # FUN_00626e10: hang the list on its unit
STAT_GET = 0x625D00          # FUN_00625d00: one stat of a list
STAT_SET = 0x627150          # FUN_00627150 stat_list_set: write one stat
ALLEGIANCE = 0x463C00        # FUN_00463c00: the allegiance byte (collision.md)
RATE = 0x623F50              # FUN_00623f50: the rate refresh, tagged file and line
TABLES = 0x744304            # the game data table pointer
ISC_COUNT = 0xBD4            # its ItemStatCost row count
ISC_BASE = 0xBCC             # its ItemStatCost row base
SEND_MASK = 0x6CE26C         # the send-bit mask byte
SEND_ROW = 0x5               # the row byte the mask tests
OTHER_ROW = 0x4              # the row byte the packet readers test
ROW_SIZE = 0x144             # bytes per ItemStatCost row
ALIGN_STAT = 0xAC            # stat 172, alignment
ALIGN_OLD = 4                # the local's value before the getter runs
UNIT_TYPE = 0x0              # unit +0, its type
UNIT_ID = 0xC                # unit +0xc, its id
RATE_FILE = 0x6DB944         # .\UNIT\PlrSkills.cpp
RATE_FILE_TEXT = ".\\UNIT\\PlrSkills.cpp"
RATE_LINE = 0x5D2
ATTACH_FLAG = 1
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
        self.find_result = 0             # what the list lookup answers
        self.new_result = 0              # what the new list answers
        self.get_result = 0              # what the stat getter answers

    def install(self):
        m = self.machine

        def list_find(e):
            self.log.append(("list_find", _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(self.find_result)

        def list_new(e):
            self.log.append(("list_new", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                             _u32(e.arg(3)), _u32(e.arg(4))))
            return _u32(self.new_result)

        def list_set_state(e):
            self.log.append(("list_set_state", _u32(e.arg(0)), _u32(e.arg(1))))
            return 0

        def list_attach(e):
            self.log.append(("list_attach", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        def stat_get(e):
            self.log.append(("stat_get", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _u32(self.get_result)

        def stat_set(e):
            self.log.append(("stat_set", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                             _u32(e.arg(3))))
            return 0

        def allegiance(e):
            self.log.append(("allegiance", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return 0

        def rate(e):
            self.log.append(("rate", _u32(e.arg(0)), e.cstr(_u32(e.arg(1))), _u32(e.arg(2))))
            return 0

        m.hook(LIST_FIND, list_find, 2)
        m.hook(LIST_NEW, list_new, 5)
        m.hook(LIST_SET_STATE, list_set_state, 2)
        m.hook(LIST_ATTACH, list_attach, 3)
        m.hook(STAT_GET, stat_get, 3)
        m.hook(STAT_SET, stat_set, 4)
        m.hook(ALLEGIANCE, allegiance, 1)
        m.hook(RATE, rate, 3)


def build(machine, seed, **overrides):
    """A unit, an optional handed-down list and an ItemStatCost table with rows."""
    rng = random.Random(seed)
    cfg = {"has_unit": rng.random() < 0.95, "unit_type": rng.choice((0, 1, 4, 5)),
           "unit_id": rng.choice((0x61, 0x1234, 0)), "has_passed": rng.random() < 0.3,
           "has_found": rng.random() < 0.5, "state": rng.choice((0x69, 0x1f, 0xff)),
           "stat": rng.choice((0, 1, 0x20, 0x59, ALIGN_STAT, 0x161, 0x1ff)),
           "value": rng.choice((0, 1, 2, 0x7f, 0xffff)), "param": rng.choice((0, 1, 7)),
           "get_result": rng.choice((0, 2, 4, 9)), "isc_count": rng.choice((1, 4, 0x200)),
           "has_base": rng.random() < 0.9, "send_mask": rng.choice((0, 1, 0x20, 0xff)),
           "row_flag": rng.choice((0, 1, 0x20, 0x80)), "row_other": rng.choice((0, 2, 0x40))}
    cfg.update(overrides)
    if not cfg["has_base"]:
        cfg["stat"] = 0           # a null row base only stays readable at stat 0

    unit = _u32(machine.alloc(0x40)) if cfg["has_unit"] else 0
    if unit:
        machine.w32(unit + UNIT_TYPE, _u32(cfg["unit_type"]))
        machine.w32(unit + UNIT_ID, _u32(cfg["unit_id"]))
    passed = _u32(machine.alloc(0x40)) if cfg["has_passed"] else 0
    found = _u32(machine.alloc(0x40)) if (cfg["has_found"] and not passed) else 0
    new = _u32(machine.alloc(0x40))

    count = max(_u32(cfg["isc_count"]), 1)
    rows = _u32(machine.alloc(ROW_SIZE * (count + 1)))
    base = rows if cfg["has_base"] else 0
    for row in range(count + 1):
        machine.mu.mem_write(rows + ROW_SIZE * row + SEND_ROW, bytes([_u32(cfg["row_flag"]) & 0xFF]))
        machine.mu.mem_write(rows + ROW_SIZE * row + OTHER_ROW, bytes([_u32(cfg["row_other"]) & 0xFF]))
    table = _u32(machine.alloc(ISC_COUNT + 4))
    machine.w32(table + ISC_COUNT, _u32(cfg["isc_count"]))
    machine.w32(table + ISC_BASE, base)

    return dict(cfg, unit=unit, passed=passed, found=found, new=new, rows=rows, table=table)


def tail_runs(cfg, claim):
    """True when the rate refresh is reached: the id bounds, the row and the mask."""
    stat = _signed(cfg["stat"])
    if stat == ALIGN_STAT and claim == "align_tail_skipped":
        return False
    if stat < 0 and claim != "negative_stat_tail":
        return False
    limit = _signed(_u32(cfg["isc_count"]))
    if claim == "count_inclusive":
        limit += 1
    if stat >= limit:
        return False
    if not cfg["has_base"]:
        return claim == "null_base_rate"   # the row pointer is null, so the read is skipped
    if claim == "mask_ignored":
        return True
    if claim == "mask_always_off":
        return False
    flag = _u32(cfg["row_other"]) if claim == "mask_field_wrong" else _u32(cfg["row_flag"])
    return bool(flag & (_u32(cfg["send_mask"]) & 0xFF))


def expected(cfg, claim):
    """The call log and the returned list, one defect planted."""
    if not cfg["has_unit"]:
        return [], 0
    unit = _u32(cfg["unit"])
    stat = _u32(cfg["stat"])
    state = _u32(cfg["state"])
    value = _u32(cfg["value"])
    param = _u32(cfg["param"])
    log = []

    if stat == ALIGN_STAT:
        local = {"align_default_dropped": 0, "align_default_wrong": 8}.get(claim, ALIGN_OLD)
    else:
        local = 0

    handed = 0 if claim == "passed_list_ignored" else _u32(cfg["passed"])
    found = 0 if (claim == "find_result_ignored" or not cfg["has_found"]) else _u32(cfg["found"])
    getter = 0 if claim == "stat_get_param_dropped" else param

    if handed:
        lst = handed
    else:
        log.append(("list_find", unit, state))
        if found:
            lst = found
            log.append(("stat_get", lst, stat, getter))
        elif claim == "create_skipped":
            lst = 0
        else:
            lst = _u32(cfg["new"])
            if claim == "new_args_dropped":
                log.append(("list_new", 0, 0, 0, 0, 0))
            elif claim == "new_args_swapped":
                log.append(("list_new", 0, 0, 0, _u32(cfg["unit_id"]), _u32(cfg["unit_type"])))
            else:
                log.append(("list_new", 0, 0, 0, _u32(cfg["unit_type"]), _u32(cfg["unit_id"])))
            state_arg = 0 if claim == "state_word_arg_dropped" else state
            flag = 0 if claim == "attach_flag_dropped" else ATTACH_FLAG
            if claim == "create_order_swapped":
                log.append(("list_attach", unit, lst, flag))
                log.append(("list_set_state", lst, state_arg))
            else:
                log.append(("list_set_state", lst, state_arg))
                log.append(("list_attach", unit, lst, flag))

    if found and claim != "local_not_updated":
        local = _u32(cfg["get_result"])

    if claim == "stat_set_args_swapped":
        log.append(("stat_set", lst, value, stat, param))
    else:
        log.append(("stat_set", lst, stat, value, param))

    if stat == ALIGN_STAT and claim != "align_path_skipped":
        old = _u32(cfg["value"]) if claim == "align_old_is_value" else local
        this = 0 if claim == "align_this_wrong" else unit
        pushed = 0 if claim == "align_new_dropped" else value
        log.append(("allegiance", this, _u32((value & 0xFFFFFF00) | (old & 0xFF)), pushed))

    if tail_runs(cfg, claim):
        if claim == "rate_skipped":
            pass
        elif claim == "rate_line_wrong":
            log.append(("rate", unit, RATE_FILE_TEXT, RATE_LINE + 1))
        elif claim == "rate_file_wrong":
            log.append(("rate", unit, "rate", RATE_LINE))
        else:
            log.append(("rate", unit, RATE_FILE_TEXT, RATE_LINE))

    return log, 0 if claim == "return_zero" else lst


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    want_log, want_ret = expected(cfg, claim)
    ret = _u32(machine.call(FUNC, _u32(cfg["state"]), _u32(cfg["stat"]), _u32(cfg["value"]),
                            _u32(cfg["param"]), ecx=_u32(cfg["unit"]), edx=_u32(cfg["passed"]),
                            limit=CALL_LIMIT))
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    if ret != want_ret:
        raise CaseFailure(f"return: got {ret:08x} want {want_ret:08x}")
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
    ("null_unit", {"has_unit": False}),
    ("created", {"has_passed": False, "has_found": False, "stat": 0x20, "value": 2,
                 "unit_id": 0x61, "unit_type": 4, "has_base": True, "send_mask": 0xFF,
                 "row_flag": 0x20}),
    ("found_list", {"has_passed": False, "has_found": True, "stat": 0x59, "param": 7,
                    "has_base": True, "send_mask": 0xFF, "row_flag": 0x20}),
    ("handed_list", {"has_passed": True, "stat": 0x161, "has_base": True}),
    ("align_created", {"has_passed": False, "has_found": False, "stat": ALIGN_STAT, "value": 2,
                       "isc_count": 0x200, "has_base": True, "send_mask": 0xFF, "row_flag": 0x20}),
    ("align_found", {"has_passed": False, "has_found": True, "stat": ALIGN_STAT, "value": 2,
                     "get_result": 9, "has_base": True, "send_mask": 0xFF, "row_flag": 0x20}),
    ("align_handed", {"has_passed": True, "stat": ALIGN_STAT, "value": 2, "get_result": 9}),
    ("negative_stat", {"has_passed": True, "stat": -1, "isc_count": 4, "has_base": True,
                       "send_mask": 0xFF, "row_flag": 0x20}),
    ("stat_past_count", {"has_passed": True, "stat": 4, "isc_count": 4, "has_base": True,
                         "send_mask": 0xFF, "row_flag": 0x20}),
    ("null_base", {"has_passed": True, "stat": 0, "has_base": False, "send_mask": 0xFF,
                   "row_flag": 0x20}),
    ("mask_off", {"has_passed": True, "stat": 0x20, "has_base": True, "send_mask": 0,
                  "row_flag": 0x20}),
    ("other_field_only", {"has_passed": True, "stat": 0x20, "has_base": True, "send_mask": 0xFF,
                          "row_flag": 0, "row_other": 2}),
    ("zero_stat", {"has_passed": True, "stat": 0, "isc_count": 1}),
)

CLAIMS = ("align_default_dropped", "align_default_wrong", "align_path_skipped",
          "align_old_is_value", "align_new_dropped", "align_this_wrong",
          "align_tail_skipped", "negative_stat_tail", "count_inclusive", "null_base_rate",
          "mask_field_wrong", "mask_ignored", "mask_always_off", "rate_skipped",
          "rate_line_wrong", "rate_file_wrong", "find_result_ignored", "passed_list_ignored",
          "create_skipped", "create_order_swapped", "state_word_arg_dropped",
          "attach_flag_dropped", "new_args_dropped", "new_args_swapped",
          "stat_get_param_dropped", "stat_set_args_swapped", "local_not_updated",
          "return_zero")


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

    def arm(cfg):
        machine.w32(TABLES, _u32(cfg["table"]))
        machine.mu.mem_write(SEND_MASK, bytes([_u32(cfg["send_mask"]) & 0xFF]))
        rig.find_result = cfg["found"]
        rig.new_result = cfg["new"]
        rig.get_result = _u32(cfg["get_result"])

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 499_701 + index * 89, **over)
        arm(cfg)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004d9d70 state_stat_apply")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, 499_701 + probe * 89, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                arm(cfg)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {499_701 + probe * 89})"
                    else:
                        label = f"seed {seed + 7000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, 499_701 + probe * 89, **FIXED[probe][1])
                else:
                    cfg = build(machine, seed + 7000 + probe)
                arm(cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004d9d70.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()