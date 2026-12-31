# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c0090 (npc_talk_close) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python npc_talk_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004c0090

FUN_004c0090 (0x004c0090..0x004c00fa, 107 bytes) takes no argument. It
clears DAT_007c5474, takes the cursor item FUN_0063c1e0(player +0x60) of
the client player FUN_00463dd0 (null when there is no player) in ESI and
calls FUN_004bfa70. Then it unregisters the 8 handlers at 0x727950 from the
window FUN_004f59a0(8) through FUN_00451e10. When DAT_007c5484 is non-null
it destroys that box with FUN_004b8020 and clears DAT_007c5484. It sets UI
0xe to 1 through FUN_00455f20(0xe, 1, 0) and ends with a tail jump to
FUN_00467430(0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LIMIT = 2000
SEED = 653
NAME = "npc_talk_close"

FUNC = 0x004C0090
CLIENT_PLAYER = 0x00463DD0
CURSOR_ITEM = 0x0063C1E0
PLACE_SLOT = 0x004BFA70
WINDOW_HANDLE = 0x004F59A0
HANDLERS_SET = 0x00451E10
BOX_DESTROY = 0x004B8020
UI_SET = 0x00455F20
RECT_CLEAR = 0x00467430
STATE = 0x007C5474
BOX = 0x007C5484


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.case = None
        self.calls = []
        self.player = machine.alloc(0x80)
        self.inventory = machine.alloc(0x20)
        self.cursor = machine.alloc(0x20)
        self.box = machine.alloc(0x20)
        machine.hook(CLIENT_PLAYER, self._player, 0)
        machine.hook(CURSOR_ITEM, self._cursor, 1)
        machine.hook(PLACE_SLOT, self._place, 0)
        machine.hook(WINDOW_HANDLE, self._window, 0)
        machine.hook(HANDLERS_SET, self._handlers, 1)
        machine.hook(BOX_DESTROY, self._destroy, 0)
        machine.hook(UI_SET, self._ui, 1)
        machine.hook(RECT_CLEAR, self._rect, 0)

    def _player(self, engine):
        self.calls.append(("player",))
        return 0 if self.case["null_player"] else self.player

    def _cursor(self, engine):
        self.calls.append(("cursor", engine.arg(0) == self.inventory))
        return 0 if self.case["null_cursor"] else self.cursor

    def _place(self, engine):
        esi = engine.mu.reg_read(UC_X86_REG_ESI)
        self.calls.append(("place", esi == self.cursor, esi == 0, self.machine.r32(STATE)))
        return 0

    def _window(self, engine):
        self.calls.append(("window", engine.arg(0)))
        return 0x777

    def _handlers(self, engine):
        self.calls.append(("handlers", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0)))
        return 0

    def _destroy(self, engine):
        self.calls.append(("destroy", engine.mu.reg_read(UC_X86_REG_ECX) == self.box))
        return 0

    def _ui(self, engine):
        self.calls.append(("ui", engine.mu.reg_read(UC_X86_REG_ECX), engine.mu.reg_read(UC_X86_REG_EDX),
                           engine.arg(0)))
        return 0

    def _rect(self, engine):
        self.calls.append(("rect", engine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


RIG = None


def setup(machine):
    global RIG
    RIG = Rig(machine)
    machine.w32(RIG.player + 0x60, RIG.inventory)


def run_case(machine, case):
    rig = RIG
    rig.case = case
    rig.calls = []
    machine.w32(STATE, case["state"])
    machine.w32(BOX, rig.box if case["box"] else 0)
    machine.call(FUNC, limit=LIMIT, require_return=True)
    return machine.r32(STATE), machine.r32(BOX), rig.calls


def model(case, handlers=8, ui=0xE):
    calls = [("player",)]
    if case["null_player"]:
        cursor = False
    else:
        calls.append(("cursor", True))
        cursor = not case["null_cursor"]
    calls.append(("place", cursor, not cursor, 0))
    calls.append(("window", handlers))
    calls.append(("handlers", 0x777, 0x727950, handlers))
    box = case["box"]
    if box:
        calls.append(("destroy", True))
        box = False
    calls.append(("ui", ui, 1, 0))
    calls.append(("rect", 0))
    return 0, 0, calls


def predict(case):
    return model(case)


def mutated_predict(name, case):
    if name == "handlers_7":
        return model(case, handlers=7)
    if name == "ui_d":
        return model(case, ui=0xD)
    if name == "state_kept":
        state, box, calls = model(case)
        calls = [call if call[0] != "place" else ("place", call[1], call[2], case["state"]) for call in calls]
        return case["state"], box, calls
    if name == "box_kept":
        state, box, calls = model(case)
        if case["box"]:
            box = RIG.box
        return state, box, calls
    if name == "box_nonzero":
        state, box, calls = model(case)
        return state, 1, calls
    raise ValueError(name)


MUTATIONS = {
    "handlers_7": "7 handlers unregistered instead of 8",
    "ui_d": "UI 0xd set instead of 0xe",
    "state_kept": "DAT_007c5474 not cleared",
    "box_kept": "DAT_007c5484 not cleared after the box is destroyed",
    "box_nonzero": "DAT_007c5484 set to an unexpected nonzero value",
}

FIXED_CASES = [
    {"null_player": False, "null_cursor": False, "state": 1, "box": True},
    {"null_player": False, "null_cursor": True, "state": 2, "box": False},
    {"null_player": True, "null_cursor": False, "state": 1, "box": True},
    {"null_player": True, "null_cursor": True, "state": 0, "box": False},
    {"null_player": False, "null_cursor": False, "state": 5, "box": False},
]


def make_case(rng):
    return {"null_player": rng.random() < 0.25, "null_cursor": rng.random() < 0.4,
            "state": rng.choice([0, 1, 2, 3]), "box": rng.random() < 0.5}


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.environ.get("D2_GAME_EXE", ""))
    ap.add_argument("--count", type=int, default=30)
    ap.add_argument("--seed", type=int, default=SEED)
    ap.add_argument("--mutation-check", action="store_true")
    args = ap.parse_args()
    if not args.exe or not Path(args.exe).is_file():
        raise SystemExit("pass --exe /path/to/Game.exe")
    if sha256(args.exe) != GAME_SHA256:
        raise SystemExit("unexpected Game.exe sha256")

    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    machine = emu.Emu(args.exe)
    setup(machine)
    results = []
    fails = []
    for idx, case in enumerate(cases):
        try:
            actual = run_case(machine, case)
        except RuntimeError as err:
            fails.append(f"case {idx}: {err}")
            results.append(None)
            continue
        results.append(actual)
        exp = predict(case)
        if actual != exp:
            fails.append(f"case {idx}: got {actual!r} != exp {exp!r}")

    if args.mutation_check and not fails:
        for mname, desc in MUTATIONS.items():
            if not any(mutated_predict(mname, case) != actual
                       for case, actual in zip(cases, results, strict=True)):
                fails.append(f"mutant escaped: {mname} ({desc})")

    if fails:
        for line in fails:
            print("FAIL:", line)
        raise SystemExit(1)
    print(f"PASS: {NAME} ({len(cases)} cases, {len(MUTATIONS)} mutants)")


if __name__ == "__main__":
    main()
