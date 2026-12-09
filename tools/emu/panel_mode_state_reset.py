# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00488910 (panel-mode message clears the stored UI, cursor and mouse state) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python panel_mode_state_reset.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00488910

`FUN_00488910` (0x488910..0x4889d0) takes one stack argument, a message record, and returns with
`ret 4`. Two tests decide whether anything happens: `DAT_007bcbf0`, the panel-mode global that
item-names.md and char-panel.md describe as holding NPC and store panel modes, must be one of 1, 2, 3,
4 or 9; and `ui_flag_get` (names.tsv, index in ECX) called with index 5 must return zero. When both
hold:

    DAT_007bcbe0 = 0
    item = FUN_0063c1e0(client_player()[0x60])   ; tag-checked getter: [obj] == 0x1020304 -> [obj + 0x20]
    FUN_00468070(item)                           ; stores it in the cursor item slot (client-frontier.md)
    record[0x18] = 1; record[0x1c] = 0
    FUN_00420290(record)                         ; marks the message handled and hands it on
    DAT_007bce9c = 0
    value = FUN_004b3ed0() | -1                  ; menu.md: shuts UI 0xc then 8
    DAT_00721e3c..DAT_00721e50 = value           ; six dwords, always -1 because of the OR
    DAT_007bca4c = DAT_007bcbd8 = DAT_007bcbe4 = DAT_007bcbe8 = 0
    DAT_007bcbf4 = DAT_007bcbf8 = 0

The `or eax,-1` at 0x488983 makes those six dwords -1 whatever the callee returns, so one fixed case
hands `FUN_004b3ed0` a nonzero value to pin that down. The cursor item slot is not read here: the
observation is the pointer passed to `FUN_00468070`, which client-frontier.md documents as storing ECX
at `DAT_007a6abc`.

Fixed cases cover panel modes 0 through 9 and 0xe, both results of the flag test, a fake inventory
object whose tag matches so the getter returns a sentinel pointer and one whose does not; four planted
bugs are checked — the gate widened to include mode 5, the flag test inverted, the six dwords cleared to
0 instead of -1, and the handled flag left untouched. Each is caught at --count 1 as well as on the
default run.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x488910

PANEL_MODE = 0x7BCBF0            # the panel-mode global (item-names.md: NPC/store panels)
FLAG_INDEX = 5                   # ECX passed to ui_flag_get before the body runs
UI_FLAG_GET = 0x453A90           # names.tsv ui_flag_get: [0x7a27c0 + index * 4]
CLIENT_PLAYER = 0x463DD0        # names.tsv client_player: returns [0x7a6a70]
ITEM_GETTER = 0x63C1E0           # tag-checked getter: [obj] == TAG -> [obj + 0x20], else 0
CURSOR_STORE = 0x468070          # stores its ECX in the cursor item slot (client-frontier.md)
NOTIFY = 0x420290                # receives the record pointer
UI_SHUT = 0x4B3ED0               # menu.md: shuts UI 0xc then 8

TAG = 0x1020304                  # the value FUN_0063c1e0 compares against [obj]
ITEM_FIELD = 0x20                # and returns from [obj + 0x20]
PLAYER_ITEM_OFFSET = 0x60        # client_player()[0x60] is what reaches the getter

CLEARED_EARLY = (0x7BCBE0,)      # written before the getter runs
CLEARED_LATE = (                 # written after FUN_00420290
    0x7BCE9C, 0x7BCA4C, 0x7BCBD8, 0x7BCBE4, 0x7BCBE8, 0x7BCBF4, 0x7BCBF8,
)
NEGATIVE_SIX = (                 # the six dwords the OR at 0x488983 leaves at -1
    0x721E3C, 0x721E40, 0x721E44, 0x721E48, 0x721E4C, 0x721E50,
)
SENTINEL = 0xEEEE_EEEE           # what every watched dword holds before a call that clears it
REC_SIZE = 48                    # watched record size
FIELD_FLAG = 0x18                # record + 0x18 set to 1 (handled)
FIELD_CLEAR = 0x1C               # record + 0x1c cleared (result)
OPEN_MODES = (1, 2, 3, 4, 9)     # the panel modes that pass the first test
ITEM_POINTER = 0x5A001234         # a value nothing in the binary produces on its own


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one case with the callees replaced by recording stand-ins whose returns I control."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.flag_result = 0                    # what ui_flag_get hands back
        self.ui_shut_result = 0                 # what FUN_004b3ed0 hands back
        self.item_pointer = ITEM_POINTER
        self.rec = self.machine.alloc(REC_SIZE)
        self.obj = self.machine.alloc(64)       # the fake inventory object at client_player()[0x60]
        self.player = self.machine.alloc(96)    # the fake client player
        for addr, fn, nstack in ((UI_FLAG_GET, self.on_flag_get, 0), (CLIENT_PLAYER, self.on_client_player, 0),
                                 (ITEM_GETTER, self.on_item_getter, 1), (CURSOR_STORE, self.on_cursor_store, 0),
                                 (NOTIFY, self.on_notify, 1), (UI_SHUT, self.on_ui_shut, 0)):
            self.machine.hook(addr, fn, nstack)

    def on_flag_get(self, e):
        self.trace.append(("flag_get", e.mu.reg_read(UC_X86_REG_ECX)))
        return self.flag_result

    def on_client_player(self, e):
        self.trace.append(("client_player",))
        return self.player

    def on_item_getter(self, e):
        pointer = e.arg(0)
        tag = self.machine.r32(pointer) if pointer else 0
        value = self.machine.r32(pointer + ITEM_FIELD) if tag == TAG else 0
        self.trace.append(("item_get", tag == TAG))
        return value

    def on_cursor_store(self, e):
        self.trace.append(("cursor_store", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.rec))
        return 0

    def on_ui_shut(self, e):
        self.trace.append(("ui_shut",))
        return self.ui_shut_result

    def run(self, mode, flag_result, tagged, ui_shut_nonzero):
        mu = self.machine.mu
        self.trace = []
        self.flag_result = flag_result
        # the OR downstream must still leave -1 behind even when the callee returns a value
        self.ui_shut_result = 0x1234 if ui_shut_nonzero else 0

        mu.mem_write(self.rec, bytes([SENTINEL & 0xFF]) * REC_SIZE)
        for addr in CLEARED_EARLY + CLEARED_LATE:
            mu.mem_write(addr, SENTINEL.to_bytes(4, "little"))
        for addr in NEGATIVE_SIX:
            mu.mem_write(addr, SENTINEL.to_bytes(4, "little"))

        mu.mem_write(self.player + PLAYER_ITEM_OFFSET, self.obj.to_bytes(4, "little"))
        mu.mem_write(self.obj, (TAG if tagged else 0x12345678).to_bytes(4, "little"))
        mu.mem_write(self.obj + ITEM_FIELD, self.item_pointer.to_bytes(4, "little"))
        mu.mem_write(PANEL_MODE, (mode & 0xFFFFFFFF).to_bytes(4, "little"))

        try:
            self.machine.call(FUNC, self.rec, limit=200000)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        got = {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "cleared_field": self.machine.r32(self.rec + FIELD_CLEAR),
            "early": tuple(self.machine.r32(addr) for addr in CLEARED_EARLY),
            "late": tuple(self.machine.r32(addr) for addr in CLEARED_LATE),
            "negative_six": tuple(self.machine.r32(addr) for addr in NEGATIVE_SIX),
        }
        return got


def expected(case, mutation=None):
    mode, flag_result, tagged, _nonzero = case
    """What the run should look like, built from the disassembly before the call."""
    runs = mode in OPEN_MODES and flag_result == 0
    gate_modes = OPEN_MODES
    if mutation == "gate_includes_five":                       # one extra panel mode let through
        gate_modes = OPEN_MODES + (5,)
        runs = mode in gate_modes and flag_result == 0
    elif mutation == "flag_test_inverted":                     # the test's sense reversed
        runs = mode in OPEN_MODES and flag_result != 0

    trace = []
    if mode in gate_modes:
        # the panel-mode test comes first, so a mode that passes but a flag that fails still shows this call
        trace.append(("flag_get", FLAG_INDEX))

    if not runs:
        return {"trace": tuple(trace), "flag": SENTINEL, "cleared_field": SENTINEL, "early": (SENTINEL,),
                "late": (SENTINEL,) * len(CLEARED_LATE), "negative_six": (SENTINEL,) * len(NEGATIVE_SIX)}

    item = ITEM_POINTER if tagged else 0
    trace += [("client_player",), ("item_get", tagged), ("cursor_store", item),
              ("notify", 0), ("ui_shut",)]

    flag, cleared_field = 1, 0
    if mutation == "flag_write_dropped":                       # the handled write left out
        flag = SENTINEL
    negative = (0,) * len(NEGATIVE_SIX) if mutation == "sentinel_value_wrong" else (-1 & 0xFFFFFFFF,) * 6

    return {"trace": tuple(trace), "flag": flag, "cleared_field": cleared_field, "early": (0,),
            "late": (0,) * len(CLEARED_LATE), "negative_six": negative}


def check_case(rig, case, mutation=None):
    got = rig.run(*case)
    want = expected(case, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261209)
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

    rig = Rig(str(exe))

    # each panel mode the docs list, the ones outside it, both flag results and both tag outcomes
    fixed = [(mode, 0, tagged, False) for mode in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xA, 0xE) for tagged in (True, False)]
    fixed += [(1, 1, True, False), (2, 1, False, False), (9, 1, True, False)]   # flag nonzero: no body
    fixed += [(1, 0, True, True), (4, 0, False, True)]                          # callee returns a value

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice(OPEN_MODES + (0, 5, 0xE)), rng.choice((0, 0, 1)),
                     rng.choice((True, False)), rng.choice((False, True))))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} panel_mode_state_reset")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 5 through the gate", "gate_includes_five", (5, 0, True, False)),
            ("runs the body when the flag test fails", "flag_test_inverted", (1, 0, True, False)),
            ("clears the six dwords to 0 instead of -1", "sentinel_value_wrong", (1, 0, True, True)),
            ("leaves the handled flag at its sentinel", "flag_write_dropped", (2, 0, False, False)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()