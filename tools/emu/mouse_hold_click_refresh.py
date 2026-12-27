# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0044C060 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mouse_hold_click_refresh.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0044C060

`mouse_hold_click_refresh` (the gap map's 132 bytes at 0x44c060, last instruction
the bare RET at 0x44c0e3; no arguments):

    [0x70f234] := 0x10                 ; the left button state word (collision.md's
                                       ; "mouse-button state words", both up)
    [0x7a0650] := 0                    ; press taken, cleared here after FUN_0044bf40
    [0x7a066c] := 0                    ; hold started, cleared here (collision.md:976-977)
    [0x7a0658] := 0                    ; the word set_dword_7a0658 raises to 1
    CALL clear_7a6a98 (0x466ff0)       ; DAT_007a6a98 = 0, runs as game.exe code
    [0x7a061c] == 0 -> RET             ; the game-frame gate; everything below is skipped
    player := client_player() (0x463dd0); null -> RET
    [player+0] != 0 -> RET             ; only a zero word passes
    EAX := ([0x7a065c] != 0 ? 8 : 0) | ([0x7a0660] != 0 ? 8 : 0) | ([0x7a0664] != 0 ? 4 : 0)
                                       ; the run key or the run toggle (controls.md:1033)
                                       ; and Stand Still; the disassembly sets EAX=8 for
                                       ; the key then ORs the same bit for the toggle
    PUSH EAX                           ; the flag word, first pushed (deepest)
    CALL 0x468740                      ; cursor y (DAT_0x7a6aac), runs as game.exe code
    PUSH EAX                           ; y, last pushed
    CALL 0x468730                      ; cursor x (DAT_0x7a6ab0), runs as game.exe code
    EDX := EAX; ECX := 2               ; clickType 2, INPUT_HandleLeftClickWithPet
                                       ; (click_map.py's base-flags table)
    CALL FUN_00462d00                  ; the click dispatcher; every exit is RET 0x8,
                                       ; so it pops both pushed words

Its one caller per XrefsTo on 2026-12-24 is an unconditional call from
FUN_0044C5E0 at 0x44c657. The cleared words are the press/hold table of
collision.md:976-977 ("FUN_0044c060 clears"), and 0x70f234 = 0x10 is the
both-buttons-up word of FUN_0044DA40 (mouse_buttons_reset).

Hook rationale: client_player walks the unit list, so it answers a scripted
player; FUN_00462D00 is the 445-byte click dispatcher that click_map.py oracles
separately, hooked here to record its registers and stack words instead of
running. The two cursor accessors are one instruction each returning
DAT_0x7a6ab0 / DAT_0x7a6aac (help-menu-button-release.md:54) and clear_7a6a98 is
the plain setter names.tsv:833 describes with no callee in game-calls.tsv, so
both run as real code; their effects are observable (the click event carries
the values they return, DAT_007a6a98 is read after the call). Each case plants
junk in every observable word first, sets the gate, the toggles and the cursor,
and allocates a player with its [+0] word scripted; the observables are the
event log plus the final words at all touched addresses. Fixed cases cover the
gate closed, a player whose word is nonzero, the flags 8 from the run key, 12
from toggle plus Stand Still and zero with every toggle down, each with x != y;
random cases draw gates, players, toggles and cursor points. Every mutant is
caught by a fixed case, so `--count 1` proves the same as the full run. The
mutants: button_word_wrong, press_word_kept, hold_word_kept, send_word_kept,
gate_skipped, player_word_ignored, run_toggle_bit_lost, stand_bit_lost,
edx_reads_y_global, push_zero_flag.

Re-check: Ghidra headless `Disasm 0x44C060 0x44C0E4`, `XrefsTo 0x44C060`,
`Disasm 0x462D00 0x462EC0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP,
                               UC_X86_REG_ECX)

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C060                  # mouse_hold_click_refresh
PLAYER_GET = 0x463DD0            # client_player(), hooked here
CLICK = 0x462D00                 # the click dispatcher, hooked here (every exit RET 0x8)
CURSOR_X_GET = 0x468730          # cursor x: runs as game.exe code
CURSOR_Y_GET = 0x468740          # cursor y: runs as game.exe code
CLEAR_98 = 0x466FF0              # clear_7a6a98: runs as game.exe code

BUTTON_WORD = 0x70F234           # left button state, set to 0x10 (both up)
GATE = 0x7A061C                  # the game-frame gate
PRESS = 0x7A0650                 # press taken, cleared
PRESS_CANARY = 0x7A0654          # not written here; kept as a canary
SEND_WORD = 0x7A0658             # set_dword_7a0658's word, cleared
RUN_KEY = 0x7A065C               # the run key bit
RUN_TOGGLE = 0x7A0660            # the run toggle bit
STAND = 0x7A0664                 # Stand Still bit
HOLD_WORD = 0x7A066C             # hold started, cleared
HOLD_CANARY = 0x7A0670           # not written here; kept as a canary
CURSOR_X_GLOBAL = 0x7A6AB0       # DAT_0x7a6ab0, read by 0x468730
CURSOR_Y_GLOBAL = 0x7A6AAC       # DAT_0x7a6aac, read by 0x468740
CLEARED_98 = 0x7A6A98            # DAT_007a6a98, zeroed by clear_7a6a98

# The words planted before every call; nonzero, so a skipped clear shows.
PLANT = {BUTTON_WORD: 0x1055, PRESS: 3, PRESS_CANARY: 9, SEND_WORD: 2,
         HOLD_WORD: 1, HOLD_CANARY: 7, CLEARED_98: 4}
OBSERVED = tuple(sorted(PLANT))
CALL_LIMIT = 20000

MUTATIONS = ("button_word_wrong", "press_word_kept", "hold_word_kept",
             "send_word_kept", "gate_skipped", "player_word_ignored",
             "run_toggle_bit_lost", "stand_bit_lost", "edx_reads_y_global",
             "push_zero_flag")

OBSERVABLES = ("events", "memory")


class Rig:
    """One emulator; each case plants the words, the toggles and the cursor and
    allocates the scripted player. The accessors run as game.exe code."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.player_addr = 0
        self.machine.hook(PLAYER_GET, self.on_player_get, 0)
        self.machine.hook(CLICK, self.on_click, 2)

    def on_player_get(self, c):
        """client_player: logs the call and answers the scripted player."""
        self.events.append(("player",))
        return self.player_addr

    def on_click(self, c):
        """FUN_00462D00: logs ECX/EDX and both stack words (y deepest of the
        pushes is arg(1), the flag word arg(0)? see the disassembly order:
        flag pushed first, y second, so [ESP+4] holds y) and answers 0."""
        ecx = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        edx = c.mu.reg_read(UC_X86_REG_EDX) & MASK
        arg0 = c.arg(0) & MASK                     # the last pushed word: y
        arg1 = c.arg(1) & MASK                     # the first pushed word: the flag
        self.events.append(("click", ecx, edx, arg0, arg1))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        for address, value in PLANT.items():
            machine.w32(address, value)
        machine.w32(GATE, case.get("gate", 1) & MASK)
        machine.w32(RUN_KEY, case.get("run_key", 0) & MASK)
        machine.w32(RUN_TOGGLE, case.get("run_toggle", 0) & MASK)
        machine.w32(STAND, case.get("stand", 0) & MASK)
        machine.w32(CURSOR_X_GLOBAL, case["cursor_x"] & MASK)
        machine.w32(CURSOR_Y_GLOBAL, case["cursor_y"] & MASK)
        self.player_addr = 0
        if case.get("player_present", True):
            addr = machine.alloc(0x10)
            machine.mu.mem_write(addr, b"\x00" * 0x10)
            machine.w32(addr + 0x0, case.get("player_word", 0) & MASK)
            self.player_addr = addr

    def run(self):
        """Call FUN_0044C060 and check it returns cleanly. The function pops no
        arguments, so ESP must be back at its base."""
        machine = self.machine
        machine.call(FUNC, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")

    def memory(self):
        return {address: self.machine.r32(address) for address in OBSERVED}


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    memory = dict(PLANT)
    memory[BUTTON_WORD] = (0x11 if mutation == "button_word_wrong" else 0x10) & MASK
    if mutation != "press_word_kept":
        memory[PRESS] = 0
    if mutation != "hold_word_kept":
        memory[HOLD_WORD] = 0
    if mutation != "send_word_kept":
        memory[SEND_WORD] = 0
    memory[CLEARED_98] = 0                        # clear_7a6a98 runs as real code

    gate_open = case.get("gate", 1) & MASK != 0 or mutation == "gate_skipped"
    if not gate_open:
        return {"events": events, "memory": memory}

    events.append(("player",))                    # client_player is called
    if not case.get("player_present", True):
        return {"events": events, "memory": memory}   # a null player stops here
    word_ok = (case.get("player_word", 0) & MASK) == 0 \
        or mutation == "player_word_ignored"
    if not word_ok:
        return {"events": events, "memory": memory}

    cursor_x = case["cursor_x"] & MASK
    cursor_y = case["cursor_y"] & MASK
    flag = 0
    if (case.get("run_key", 0) & MASK) != 0:
        flag |= 8
    if (case.get("run_toggle", 0) & MASK) != 0 and mutation != "run_toggle_bit_lost":
        flag |= 8
    if (case.get("stand", 0) & MASK) != 0 and mutation != "stand_bit_lost":
        flag |= 4
    pushed = 0 if mutation == "push_zero_flag" else flag
    edx = cursor_y if mutation == "edx_reads_y_global" else cursor_x
    # the flag word was pushed first, so it is arg(1); y last, so arg(0)
    events.append(("click", 2, edx, cursor_y, pushed))
    return {"events": events, "memory": memory}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    return [
        {"gate": 1, "player_word": 0, "run_key": 1, "run_toggle": 0, "stand": 0,
         "cursor_x": 0x1111, "cursor_y": 0x2222},       # the run key lifts flag bit 3
        {"gate": 1, "player_word": 5, "run_key": 1, "run_toggle": 1, "stand": 1,
         "cursor_x": 4, "cursor_y": 5},                  # a nonzero player word stops
        {"gate": 0, "player_word": 0, "run_key": 1, "run_toggle": 1, "stand": 1,
         "cursor_x": 6, "cursor_y": 7},                  # the gate closed skips the rest
        {"gate": 1, "player_word": 0, "run_key": 0, "run_toggle": 0, "stand": 0,
         "cursor_x": 7, "cursor_y": 8},                  # every toggle down: flag 0
        {"gate": 1, "player_word": 0, "run_key": 0, "run_toggle": 1, "stand": 1,
         "cursor_x": 0x300, "cursor_y": 0x400},          # toggle plus Stand Still: 12
    ]


def random_case(rng):
    """A random gate, player, toggles and cursor point."""
    return {"gate": rng.randrange(0, 2),
            "player_present": rng.random() < 0.85,
            "player_word": rng.choice((0, rng.getrandbits(32))),
            "run_key": rng.choice((0, rng.getrandbits(32))),
            "run_toggle": rng.choice((0, rng.getrandbits(32))),
            "stand": rng.choice((0, rng.getrandbits(32))),
            "cursor_x": rng.getrandbits(32),
            "cursor_y": rng.getrandbits(32)}


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            rig.run()                               # no inputs beyond the globals
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X} {brief(case)}: {err}"
        got = {"events": list(rig.events), "memory": rig.memory()}
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} mouse_hold_click_refresh")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()