# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0043fbd0 (chatdlg_close_release_tabs) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_close_release_tabs.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0043fbd0

FUN_0043fbd0 takes no arguments and answers nothing (68 bytes,
0x43fbd0..0x43fc14). chatdlg.md:337 lists it as `chatdlg_close_all` plus the
tab buttons raised; measured body, five steps:

1. `FUN_0043f8c0` (`chatdlg_close_all`, no argument) is called first.
2. The four tab buttons (chatdlg-panel-build.md:35..38) go to `FUN_005009a0`
   (ECX the control, EDX 0 — the raised form; chatdlg.md:172..174 and the
   `DAT_0077b074`, `DAT_0077b070`, `DAT_0077b078`, `DAT_0077b07c` order of
   FUN_004411e0's line match), in that push order, not address order:
   `DAT_0077b074` first.
3. `DAT_0077bbe4` (the screen state; 3 while the game list is asked for,
   chatdlg.md) := 0.
4. RET.

Sole caller `FUN_00447700` (`0x447717`); out-of-scope.tsv:181 tags the row
Battle.net, in this list regardless.

## The oracle

`FUN_0043f8c0` (plain RET) and `FUN_005009a0` (plain RET) are hooked at nstack
0; the second records ECX and EDX at call time. Each case writes the four slot
words and the screen state into the emulator's own copy of .bss, calls the
function and compares the event log, the screen state and EIP, ESP and EAX
against a model written from the disassembly. The 68-byte body is compared
byte for byte before any case runs. Mutants `close_all_skipped`,
`close_all_last`, `tab_order_sorted`, `first_button_skipped`,
`last_button_skipped`, `first_button_is_fifth`, `pressed_flag_one` and
`state_not_cleared` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EDX,
                               UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x43FBD0
NAME = "chatdlg_close_release_tabs"
CLOSE_ALL = 0x43F8C0         # chatdlg_close_all, plain RET, no argument
RAISE = 0x5009A0             # FUN_005009a0: ECX the control, EDX its state, plain RET
TAB_FIRST = 0x77B070         # DAT_0077b070..DAT_0077b07c, the first four tab buttons
STATE = 0x77BBE4             # DAT_0077bbe4, the screen state, zeroed at the end
PUSH_ORDER = (TAB_FIRST + 4, TAB_FIRST, TAB_FIRST + 8, TAB_FIRST + 0xC)
LIMIT = 1000                 # five hooked calls and no loop
STOCK = ("e8ebfcffff" "8b0d74b07700" "33d2" "e8be0d0c00"
         "8b0d70b07700" "33d2" "e8b10d0c00"
         "8b0d78b07700" "33d2" "e8a40d0c00"
         "8b0d7cb07700" "33d2" "e8970d0c00"
         "c705e4bb770000000000" "c3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case fills the four slots and the state, then calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.machine.hook(CLOSE_ALL, lambda e: self._close_all(e), 0)
        self.machine.hook(RAISE, lambda e: self._raise(e), 0)

    def _close_all(self, machine):
        """FUN_0043f8c0: no argument; the hook answers 0, a plain RET's register."""
        self.events.append(("close_all",))
        return 0

    def _raise(self, machine):
        """FUN_005009a0: records the control and the state word at call time."""
        self.events.append(("raise", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def run(self, case):
        """(seed, tabs, state): fill the globals, then call."""
        (seed, tabs, state) = case
        machine = self.machine
        for index, slot in enumerate(PUSH_ORDER):
            machine.w32(slot, tabs[index])
        machine.w32(TAB_FIRST + 0x10, 0)   # DAT_0077b080, the fifth tab button
        machine.w32(STATE, state)
        self.events = []
        machine.call(ADDR, limit=LIMIT)
        return {"events": list(self.events),
                "state": machine.r32(STATE),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eax": machine.mu.reg_read(UC_X86_REG_EAX)}


def model(rig, case, mutation=None):
    """What FUN_0043fbd0 should leave behind, from the disassembly and the case."""
    (seed, tabs, state) = case
    order = PUSH_ORDER
    if mutation == "tab_order_sorted":
        order = tuple(sorted(PUSH_ORDER))
    if mutation == "first_button_skipped":
        order = order[1:]
    if mutation == "last_button_skipped":
        order = order[:-1]
    if mutation == "first_button_is_fifth":
        order = (TAB_FIRST + 0x10,) + order[1:]

    events = []
    close_first = mutation not in ("close_all_last", "close_all_skipped")
    if close_first:
        events.append(("close_all",))
    for slot in order:
        control = tabs[PUSH_ORDER.index(slot)] if slot in PUSH_ORDER else 0
        flag = 1 if mutation == "pressed_flag_one" else 0
        events.append(("raise", control, flag))
    if not close_first:
        events.append(("close_all",))

    return {"events": events,
            "state": state if mutation == "state_not_cleared" else 0,
            "eip": emu.RET_MAGIC,
            # The five calls are balanced; the function's RET leaves ESP as found.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            # The last hooked callee answers 0 and nothing touches EAX after it.
            "eax": 0}


def fixed_cases():
    """(seed, tabs, state): distinct tab words so slot order is observable."""
    return [(0x11, (0x700004, 0x700000, 0x700008, 0x70000C), 3),
            (0x22, (0, 0, 0, 0), 0),
            (0x33, tuple(0x330001 + i for i in range(4)), 5),
            (0x44, (0x440004, 0, 0x440008, 0), 1),
            # Equal words still catch order faults: the fifth slot's word differs.
            (0x55, (0x770010,) * 4, 2)]


def random_case(rng):
    tabs = tuple(rng.choice((0, rng.getrandbits(32))) for _ in range(4))
    state = rng.choice((0, 1, 3, rng.getrandbits(32)))
    return (rng.getrandbits(8), tabs, state)


def describe(key, got, want):
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("events", "state", "eip", "esp", "eax"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("close_all_skipped", "close_all_last", "tab_order_sorted",
             "first_button_skipped", "last_button_skipped",
             "first_button_is_fifth", "pressed_flag_one", "state_not_cleared")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()