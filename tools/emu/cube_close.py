# SPDX-License-Identifier: GPL-3.0-or-later
r"""The Horadric Cube's close handler, on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python cube_close.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0048a500 FUN_0048a050

FUN_0048a500 (`0x48a500..0x48a531`, 50 bytes, no arguments, plain `RET`) is the
close for UI screen 0x1a, called once from `FUN_00455ae0` at `0x455de4`
(menu.md):

- When `0x7bcbf0` (the panel state) is 0xe, it clears the state and calls
  `FUN_0048a050`.
- When `0x7bcc30` (the cube art) is non-zero, it frees it through
  `FUN_00478a00` (fastcall ECX the pointer, plain `RET`) and clears the
  slot.

FUN_0048a050 (`0x48a050..0x48a0c3`, no arguments) in turn:

- Clears `0x7bcc10`, then calls `FUN_00455f20` with ECX 0x1a, EDX 1 and
  one stack word 0.
- When `0x7bcc54` is zero, sends the C->S 0x4f packet through
  `FUN_00478600` (CL 0x4f, EDX 0x17, two stack words 0) and sets
  `0x7bcc54` to 1.
- When `0x7bcc50` is non-zero, looks the unit up with `FUN_00463990`
  (fastcall ECX `DAT_00721e54`, EDX 2); a non-zero answer makes it call
  `FUN_00480930` (fastcall ECX 2, EDX `DAT_00721e54`), and it clears
  `0x7bcc50` either way.

## The oracle

Both functions run as game.exe wrote them. Only their leaf callees are
hooked at their entry and recorded: `FUN_00455f20` (nstack 1), `FUN_00478600`
(nstack 2), `FUN_00463990` (answered from the case), `FUN_00480930` and
`FUN_00478a00`. Fixed cases cover the state gate on and off, the art slot
full and empty, the 0x4f send armed and already sent, the unit flag set and
clear, and the unit lookup succeeding and failing; random cases re-roll
all of it. `--mutation-check` plants defects in the model:
`state_gate_dropped`, `state_not_cleared`, `art_gate_dropped`,
`art_not_cleared`, `send_guard_dropped`, `send_flag_not_set`,
`clear_unconditional` and `packet_args_wrong`.

No MPQs are read. `ui_dispatch.py` only hooked `FUN_0048a500`; this oracle
runs it and `FUN_0048a050`.
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x48A500                  # the cube close
CLOSE = 0x48A050                 # the 0x1a close, run for real too
SCREEN = 0x455F20                # open/close a UI screen, RET 4
SEND = 0x478600                  # the C->S 0x4f builder, RET 8
FIND = 0x463990                  # unit lookup, fastcall
CLEAR = 0x480930                 # clear the unit's flag, fastcall
FREE = 0x478A00                  # cel release, fastcall
STATE = 0x7BCBF0                 # panel state: 0xe is the cube
ART = 0x7BCC30                   # the cube art pointer
CUBE_FLAG = 0x7BCC10             # cleared by CLOSE
SEND_ARMED = 0x7BCC54            # zero until the 0x4f packet has gone
UNIT_FLAG = 0x7BCC50             # non-zero until the unit is cleared
UNIT_ID = 0x721E54               # DAT_00721e54, the id handed to FIND/CLEAR
SENTINEL = 0x11223344


def _u32(value):
    return value & 0xFFFFFFFF


class Rig:
    """Runs FUN_0048a500 on game.exe with only its leaf callees hooked."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.find_answer = 0
        machine = self.machine
        machine.hook(SCREEN, self.on_screen, 1)
        machine.hook(SEND, self.on_send, 2)
        machine.hook(FIND, self.on_find, 0)
        machine.hook(CLEAR, self.on_clear, 0)
        machine.hook(FREE, self.on_free, 0)

    def on_screen(self, current):
        self.log.append(("screen", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(current.mu.reg_read(UC_X86_REG_EDX)), _u32(current.arg(0))))
        return 0

    def on_send(self, current):
        self.log.append(("send", current.mu.reg_read(UC_X86_REG_ECX) & 0xFF,
                         _u32(current.mu.reg_read(UC_X86_REG_EDX)),
                         (_u32(current.arg(0)), _u32(current.arg(1)))))
        return 0

    def on_find(self, current):
        self.log.append(("find", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(current.mu.reg_read(UC_X86_REG_EDX))))
        return self.find_answer

    def on_clear(self, current):
        self.log.append(("clear", _u32(current.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(current.mu.reg_read(UC_X86_REG_EDX))))
        return 0

    def on_free(self, current):
        self.log.append(("free", _u32(current.mu.reg_read(UC_X86_REG_ECX))))
        return 0


def expected(case, mutation=None):
    """What the call log and the five globals must hold afterwards."""
    state, art, send_armed, unit_flag, unit_id, find = (
        case["state"], case["art"], case["send_armed"], case["unit_flag"],
        case["unit_id"], case["find"])
    log = []
    new_state, new_art = state, art
    flag, armed, flagged = SENTINEL, send_armed, unit_flag
    if state == 0xE or mutation == "state_gate_dropped":
        if mutation != "state_not_cleared":
            new_state = 0
        flag = 0
        log.append(("screen", 0x1A, 1, 0))
        if not armed or mutation == "send_guard_dropped":
            if mutation == "packet_args_wrong":
                log.append(("send", 0x4E, 0x16, (0, 0)))
            else:
                log.append(("send", 0x4F, 0x17, (0, 0)))
            if mutation != "send_flag_not_set":
                armed = 1
        if flagged:
            log.append(("find", unit_id, 2))
            if find or mutation == "clear_unconditional":
                log.append(("clear", 2, unit_id))
            flagged = 0
    if art or mutation == "art_gate_dropped":
        log.append(("free", art))
        if mutation != "art_not_cleared":
            new_art = 0
    return log, new_state, new_art, flag, armed, flagged


def fixed_cases():
    """The gates on and off, the send armed and sent, the lookup found and not."""
    def case(state, art, armed, flagged, unit_id, find):
        return {"state": state, "art": art, "send_armed": armed,
                "unit_flag": flagged, "unit_id": unit_id, "find": find}

    return [
        case(0xE, 0x5000, 0, 0x6000, 0x42, 0xBEEF),   # everything fires, found
        case(0xE, 0, 0, 0x6000, 0x42, 0),            # lookup misses, no art
        case(0xE, 0x5000, 1, 0, 0x42, 0xBEEF),        # send already gone, no unit flag
        case(0xE, 0, 1, 0, 0x42, 0),                  # only the screen call
        case(0, 0x5000, 0, 0x6000, 0x42, 0xBEEF),     # state not the cube: art only
        case(0xD, 0, 0, 0x6000, 0x42, 0xBEEF),        # state one below: nothing
        case(0xF, 0x5000, 0, 0, 0x42, 0),             # state one above: art only
        case(0xFFFFFFFF, 0, 0, 0, 0, 0),              # state -1, all quiet
    ]


def random_case(rng):
    return {"state": rng.choice((0, 0xD, 0xE, 0xF, 0xFFFFFFFF, rng.randrange(0x100))),
            "art": rng.choice((0, 0x5000, rng.randrange(1, 0x10000))),
            "send_armed": rng.choice((0, 1, 2)),
            "unit_flag": rng.choice((0, 0x6000, rng.randrange(1, 0x10000))),
            "unit_id": rng.randrange(0x10000),
            "find": rng.choice((0, 0xBEEF, rng.randrange(1, 0x10000)))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        machine = rig.machine
        machine.w32(STATE, _u32(one["state"]))
        machine.w32(ART, one["art"])
        machine.w32(CUBE_FLAG, SENTINEL)
        machine.w32(SEND_ARMED, one["send_armed"])
        machine.w32(UNIT_FLAG, one["unit_flag"])
        machine.w32(UNIT_ID, one["unit_id"])
        rig.find_answer, rig.log = one["find"], []
        want_log, want_state, want_art, want_flag, want_armed, want_flagged = expected(one, mutation)
        machine.call(FUNC)
        if list(rig.log) != want_log:
            return f"case {number}: the calls are {list(rig.log)}, the model says {want_log}"
        got = tuple(_u32(machine.r32(addr)) for addr in (STATE, ART, CUBE_FLAG, SEND_ARMED, UNIT_FLAG))
        want = (want_state, want_art, want_flag, want_armed, want_flagged)
        if got != want:
            return f"case {number}: the globals are {got}, the model says {want}"
    return None


MUTATIONS = [
    "state_gate_dropped",        # CLOSE runs for any panel state
    "state_not_cleared",         # 0x7bcbf0 keeps 0xe after CLOSE
    "art_gate_dropped",          # the art is freed even when the slot is zero
    "art_not_cleared",           # 0x7bcc30 keeps the freed pointer
    "send_guard_dropped",        # the 0x4f packet sent on every close
    "send_flag_not_set",         # 0x7bcc54 stays zero after the send
    "clear_unconditional",       # CLEAR runs even when FIND found nothing
    "packet_args_wrong",         # opcode 0x4e, button 0x16
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} cube close cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
