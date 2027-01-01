# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00487cc0 (inv_tab_last_used) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inv_tab_last_used.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00487cc0

FUN_00487cc0 takes no arguments. It records DAT_007bcc40 as the index of the
first tab slot set among the DAT_00722160 tab slots (the slot array at
DAT_007bc9e4, 0x14 bytes a tab, the first dword the slot id; the scan runs
from slot 0 and stops at the first non-zero id, -1 when none is set), then
runs as inv_mode_normal: the first four slot ids are cleared, the panel mode
DAT_007bcbf0 becomes 1, and the client's cursor item is re-set. The
client_player FUN_00463dd0 runs for real and its player's +0x60 field goes
through the cursor getter FUN_0063c1e0 (a stdcall with RET 4); its answer
becomes ECX of the cursor setter FUN_00468070 (a stdcall with RET 0), which
the function tail-jumps to, passing the incoming ESI through unchanged. The
return value is the setter's EAX.

The oracle writes the tab count and slot ids, the player pointer and the two
sentinels, hooks the cursor getter and setter to log their arguments and
answer, calls the function and compares DAT_007bcc40, the panel mode, the
four slot ids, the getter log, the setter log and the return value.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x487cc0               # inv_tab_last_used itself
CURSOR_GET = 0x63c1e0         # the cursor getter, a stdcall with RET 4
CURSOR_SET = 0x468070         # the client cursor setter, a stdcall with RET 0 (tail-called)
TAB_COUNT = 0x722160          # how many tab slots the scan covers
TAB_SLOTS = 0x7bc9e4          # the tab slot array, 0x14 bytes a tab
SLOT_STRIDE = 0x14
TAB_RESULT = 0x7bcc40         # the found slot index, -1 when none
PANEL_MODE = 0x7bcbf0         # the panel mode, set to 1
PLAYER_PTR = 0x7a6a70         # client_player's global
PLAYER_BLOCK = 0x80           # covers +0x60, the cursor record field
RECORD_BLOCK = 0x30
SET_ANSWER = 0x1234           # the hooked setter's EAX, the function's return value
LIMIT = 2000


class Rig:
    """The cursor getter and setter hooks and their logs, installed once per
    emulator."""

    def __init__(self, machine):
        self.get_log = []
        self.set_log = []
        self.cursor_item = 0
        machine.hook(CURSOR_GET, self.on_get, 1)
        machine.hook(CURSOR_SET, self.on_set, 0)

    def reset(self, cursor_item):
        """Aim the getter at this case's cursor item and clear both logs."""
        self.get_log = []
        self.set_log = []
        self.cursor_item = cursor_item

    def on_get(self, e):
        sp = e.mu.reg_read(UC_X86_REG_ESP)
        self.get_log.append(e.r32(sp + 4))
        return self.cursor_item

    def on_set(self, e):
        self.set_log.append([e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_ESI)])
        return SET_ANSWER


def build_case(machine, case):
    """Write the tab count and slot ids, the sentinels and the fake player."""
    machine.w32(TAB_COUNT, case["tab_count"])
    for i in range(max(case["tab_count"], 4)):
        v = case["slots"][i] if i < len(case["slots"]) else 0
        machine.w32(TAB_SLOTS + i * SLOT_STRIDE, v)
    machine.w32(TAB_RESULT, 0x77777777)     # a sentinel the function must replace
    machine.w32(PANEL_MODE, 0xB)            # a sentinel mode the function must clear to 1
    player = machine.alloc(PLAYER_BLOCK)
    record = machine.alloc(RECORD_BLOCK) if case["want_record"] else 0
    machine.w32(player + 0x60, record)
    machine.w32(PLAYER_PTR, player)
    case["player"] = player
    case["record"] = record


def predict(case):
    """The expected (tab result, mode, slot ids, getter log, setter log, return), from inputs only."""
    want_tab = -1
    for i, slot in enumerate(case["slots"][:case["tab_count"]]):
        if slot != 0:
            want_tab = i
            break
    get_log = [case["record"]]
    set_log = [[case["cursor_item"], case["esi_in"]]]
    return want_tab, 1, [0, 0, 0, 0], get_log, set_log, SET_ANSWER


def mutated_predict(name, case):
    """What a bent model would produce; each bend must diverge somewhere."""
    want_tab, want_mode, want_slots, get_log, set_log, want_ret = predict(case)
    if name == "tab_last_not_first":
        found = [i for i, s in enumerate(case["slots"][:case["tab_count"]]) if s != 0]
        want_tab = found[-1] if found else -1
    elif name == "tab_result_zero_when_none":
        if want_tab == -1:
            want_tab = 0
    elif name == "tab_scan_one_short":
        found = [i for i, s in enumerate(case["slots"][:case["tab_count"] - 1]) if s != 0]
        want_tab = found[0] if found else -1
    elif name == "slots_not_cleared":
        want_slots = [case["slots"][i] if i < len(case["slots"]) else 0 for i in range(4)]
    elif name == "mode_not_set":
        want_mode = 0xB
    elif name == "cursor_arg_wrong":
        get_log = [case["player"]]
    elif name == "cursor_item_dropped":
        set_log = [[0, case["esi_in"]]]
    elif name == "esi_not_preserved":
        set_log = [[case["cursor_item"], 0]]
    elif name == "returns_one":
        want_ret = 1
    return want_tab, want_mode, want_slots, get_log, set_log, want_ret


MUTATIONS = {
    "tab_last_not_first": "the model takes the last set tab slot instead of the first",
    "tab_result_zero_when_none": "no set slot still records 0 instead of -1",
    "tab_scan_one_short": "the scan stops one slot short of the tab count",
    "slots_not_cleared": "the four slot ids keep their values instead of being cleared",
    "mode_not_set": "the panel mode keeps its old value instead of 1",
    "cursor_arg_wrong": "the cursor getter receives the player block instead of its +0x60 field",
    "cursor_item_dropped": "the cursor setter receives 0 instead of the getter's answer",
    "esi_not_preserved": "the incoming ESI is lost instead of reaching the cursor setter",
    "returns_one": "the function returns 1 as inv_mode_normal does instead of passing the setter's EAX",
}


def make_case(rng):
    tab_count = rng.randrange(0, 7)
    return {
        "tab_count": tab_count,
        "slots": [rng.choice([0, 0, rng.randrange(1, 0x100)]) for _ in range(tab_count)],
        "want_record": rng.random() < 0.75,
        "cursor_item": rng.choice([0, rng.randrange(1 << 32)]),
        "esi_in": rng.choice([0, rng.randrange(1 << 32)]),
    }


FIXED_CASES = [
    # two slots set: the first wins; a record and a non-zero ESI go through
    {"tab_count": 4, "slots": [5, 0, 7, 0], "want_record": True, "cursor_item": 0x100, "esi_in": 0x22},
    # no slot set: -1, a null record and a zero cursor item
    {"tab_count": 3, "slots": [0, 0, 0], "want_record": True, "cursor_item": 0, "esi_in": 0},
    # no tabs scanned, a null record
    {"tab_count": 0, "slots": [], "want_record": False, "cursor_item": 0x90, "esi_in": 0x33},
    # the set slot is the last one scanned
    {"tab_count": 5, "slots": [0, 0, 0, 0, 9], "want_record": True, "cursor_item": 0x70, "esi_in": 0x44},
    # the set slot is the second one, among the cleared four
    {"tab_count": 4, "slots": [0, 3, 0, 0], "want_record": True, "cursor_item": 0x100, "esi_in": 0x55},
]


def check_case(machine, rig, case):
    build_case(machine, case)
    want_tab, want_mode, want_slots, want_get, want_set, want_ret = predict(case)
    rig.reset(case["cursor_item"])
    got_ret = machine.call(FUNC, regs={"esi": case["esi_in"]}, limit=LIMIT)
    got_tab = machine.r32(TAB_RESULT)
    got_mode = machine.r32(PANEL_MODE)
    got_slots = [machine.r32(TAB_SLOTS + i * SLOT_STRIDE) for i in range(4)]
    if got_tab != (want_tab & 0xFFFFFFFF):
        raise SystemExit(f"case {case}: tab result {got_tab:#x}, the model says {want_tab & 0xFFFFFFFF:#x}")
    if got_mode != want_mode:
        raise SystemExit(f"case {case}: panel mode {got_mode:#x}, the model says {want_mode:#x}")
    if got_slots != want_slots:
        raise SystemExit(f"case {case}: slot ids {got_slots}, the model says {want_slots}")
    if rig.get_log != want_get:
        raise SystemExit(f"case {case}: getter log {rig.get_log}, the model says {want_get}")
    if rig.set_log != want_set:
        raise SystemExit(f"case {case}: setter log {rig.set_log}, the model says {want_set}")
    if got_ret != want_ret:
        raise SystemExit(f"case {case}: return {got_ret:#x}, the model says {want_ret:#x}")


def mutated_check(machine, rig, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    build_case(machine, case)
    bent_tab, bent_mode, bent_slots, bent_get, bent_set, bent_ret = mutated_predict(name, case)
    rig.reset(case["cursor_item"])
    got_ret = machine.call(FUNC, regs={"esi": case["esi_in"]}, limit=LIMIT)
    got_tab = machine.r32(TAB_RESULT)
    got_mode = machine.r32(PANEL_MODE)
    got_slots = [machine.r32(TAB_SLOTS + i * SLOT_STRIDE) for i in range(4)]
    if got_tab != (bent_tab & 0xFFFFFFFF):
        return f"the real tab result is {got_tab:#x}, the bent model says {bent_tab & 0xFFFFFFFF:#x}"
    if got_mode != bent_mode:
        return f"the real panel mode is {got_mode:#x}, the bent model says {bent_mode:#x}"
    if got_slots != bent_slots:
        return f"the real slot ids are {got_slots}, the bent model says {bent_slots}"
    if rig.get_log != bent_get:
        return f"the real getter log is {rig.get_log}, the bent model says {bent_get}"
    if rig.set_log != bent_set:
        return f"the real setter log is {rig.set_log}, the bent model says {bent_set}"
    if got_ret != bent_ret:
        return f"the real return is {got_ret:#x}, the bent model says {bent_ret:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} inv_tab_last_used")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, rig, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()