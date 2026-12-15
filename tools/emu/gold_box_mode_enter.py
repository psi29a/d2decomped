# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004898a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python gold_box_mode_enter.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004898a0

`FUN_004898a0` (`0x4898a0..0x4898cb`, 43 bytes) takes no stack argument and
`ret`s plainly.  Its four call sites in the gold-box opener `FUN_00454150`
(0x454200, 0x454215, 0x45422a, 0x45423f) each set `ECX` to the mode 1..4 first,
and no instruction reads it:

    CMP dword [0x7bcbf0], 0xd      ; the UI state, 0xc the stash, 0xd its cousin
    MOV EDX, 1
    MOV [0x7bce2c], EDX            ; the flag is 1 whatever the state was
    JNZ 0x4898be                   ; the compare above is still live
    MOV [0x7bcbf0], 0xc            ; only a 0xd folds back to the stash
    PUSH 0x0
    MOV ECX, 5
    CALL FUN_00455f20              ; RET 0x4: the UI switch, kind 5, one dword 0
    RET

So the mode is dropped, the flag `0x7bce2c` is set to 1 on both branches, the
state folds only from 0xd, and the switch runs on both branches with the
constant kind 5.  The callee is hooked, so its body, the globals it touches and
the answer it gives stay out of a case; the answer is what comes back in EAX.

The two globals are the observables, together with the dwords just past them
(`0x7bcbf4`, `0x7bce30`), which keep their value, the hook event (the kind in
ECX and the stack dword), the returned EAX, EIP and the ESP after the `ret`.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4898A0
UI_SWITCH = 0x455F20            # RET 0x4: kind in ECX, one stack dword
UI_CHAT = 0x5                   # MOV ECX,0x5 at 0x4898c0
STATE = 0x7BCBF0                # the UI state the compare reads and the fold writes
STATE_NEXT = 0x7BCBF4           # the dword after it: a sentinel
FLAG = 0x7BCE2C                 # the flag set to 1
FLAG_NEXT = 0x7BCE30            # the dword after it: a sentinel
STASH = 0xC                     # MOV [0x7bcbf0],0xc at 0x4898b4
COUSIN = 0xD                    # CMP ...,0xd at 0x4898a0
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4         # no stack argument: only the return address
CALL_LIMIT = 100000
KEYS = ("events", "state", "flag", "returned", "esp", "state_next", "flag_next")


class Rig:
    """One emulator with the UI switch hooked; each case re-rolls the state, the
    flag, the sentinels and the answer the switch gives."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.events = []
        self.answer = 0
        self.state_sentinel = 0
        self.flag_sentinel = 0
        self.machine.hook(UI_SWITCH, self.ui_switch, 1)

    def ui_switch(self, machine):
        self.events.append(("switch", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.arg(0)))
        return self.answer

    def run(self, mode, state, flag, answer):
        """Call FUN_004898a0 with ECX the mode; return what it did."""
        machine = self.machine
        self.events = []
        self.answer = answer
        machine.w32(STATE, state)
        machine.w32(FLAG, flag)
        self.state_sentinel = self.rng.randrange(1, 1 << 32)
        self.flag_sentinel = self.rng.randrange(1, 1 << 32)
        machine.w32(STATE_NEXT, self.state_sentinel)
        machine.w32(FLAG_NEXT, self.flag_sentinel)
        machine.call(FUNC, ecx=mode, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "events": tuple(self.events),
            "state": machine.r32(STATE),
            "flag": machine.r32(FLAG),
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "state_next": machine.r32(STATE_NEXT),
            "flag_next": machine.r32(FLAG_NEXT),
        }


def fixed_cases():
    """(the mode in ECX, the state, the flag, the switch's answer): the four
    modes the gold-box opener passes, both sides of the 0xd compare, and the
    flag's own previous value."""
    return [
        (1, COUSIN, 0, 0x11111111),
        (2, COUSIN, 0, 0x22222222),
        (3, COUSIN, 0, 0x33333333),
        (4, COUSIN, 0, 0x44444444),
        (1, STASH, 0, 0x55555555),
        (2, STASH, 1, 0x66666666),
        (0, COUSIN, 1, 0x77777777),
        (0xFFFFFFFF, 0, 0, 0x88888888),
        (7, 0xE, 0xFFFFFFFF, 0x99999999),
        (5, 0x1, 0x00000002, 0xAAAAAAAA),
        (4, COUSIN, 0xFFFFFFFF, 0),
        (3, STASH, 0, 0),
    ]


def random_case(rng):
    state = rng.choice([COUSIN, STASH, 0, 1, 0xE, rng.randrange(0, 1 << 32)])
    mode = rng.choice([1, 2, 3, 4, 0, rng.randrange(0, 1 << 32)])
    flag = rng.choice([0, 1, rng.randrange(0, 1 << 32)])
    answer = rng.choice([0, rng.randrange(1, 1 << 32)])
    return (mode, state, flag, answer)


def model(case, mutation=None):
    """What FUN_004898a0 should do, from the disassembly only."""
    mode, state, flag, answer = case
    result = {"events": (("switch", UI_CHAT, 0),), "flag": 1, "state": state,
              "returned": answer, "esp": ENTRY_ESP + 4,
              "state_next": None, "flag_next": None}
    if mutation == "test_inverted":
        result["state"] = state if state == COUSIN else STASH
    elif mutation == "state_not_folded":
        result["state"] = state                       # bug: the fold is dropped
    elif mutation == "state_folded_to_zero":
        result["state"] = 0 if state == COUSIN else state
    else:
        result["state"] = STASH if state == COUSIN else state
    if mutation == "flag_not_set":
        result["flag"] = flag                         # bug: the store is dropped
    elif mutation == "flag_is_the_mode":
        result["flag"] = mode                         # bug: ECX, not the constant
    if mutation == "no_switch":
        result["events"] = ()                         # bug: the call is dropped
    elif mutation == "ui_kind_is_zero":
        result["events"] = (("switch", 0, 0),)
    elif mutation == "ui_kind_is_the_mode":
        result["events"] = (("switch", mode, 0),)     # bug: the mode is forwarded
    elif mutation == "ui_flag_is_one":
        result["events"] = (("switch", UI_CHAT, 1),)
    if mutation == "answer_dropped":
        result["returned"] = 0                        # bug: the answer is dropped
    elif mutation == "cleanup_0x4":
        result["esp"] = ENTRY_ESP + 8                 # bug: the dword stays
    return result


MUTATIONS = (
    "test_inverted", "state_not_folded", "state_folded_to_zero", "flag_not_set",
    "flag_is_the_mode", "no_switch", "ui_kind_is_zero", "ui_kind_is_the_mode",
    "ui_flag_is_one", "answer_dropped", "cleanup_0x4",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in KEYS:
            if want[key] is None:
                want[key] = (rig.state_sentinel if key == "state_next"
                             else rig.flag_sentinel)
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"(gold_box_mode_enter)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()