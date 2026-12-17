# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005095d0 (glide_tex_filter_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python glide_tex_filter_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_005095d0

FUN_005095d0 (`0x5095d0..0x50963c`, 109 bytes, ECX a new filter state, plain
`RET`) is the texture-filter setter of glCore.cpp (video-drivers.md:341: "four
setters keep the last state and skip the call when it hasn't changed"). The row at
video-drivers.md:343 describes it: state 1 issues `grTexFilterMode(0, 0, 0)`,
state 2 `(0, 1, 1)`, and the same for TMU 1 when the card has two or more.

    MOV EAX,[0x87efe0]                ; the cached state DAT_0087efe0
    TEST EAX,EAX ; PUSH ESI ; MOV ESI,ECX
    JZ 0x5095e0                       ; unset (0): runs whatever the state is
    CMP ESI,EAX ; JZ 0x50963b         ; unchanged: nothing runs, nothing stores
    MOV EAX,ESI ; SUB EAX,1 ; JZ one  ; state 1 -> grTexFilterMode(0,0,0)
    SUB EAX,1 ; JNZ store             ; state 2 -> grTexFilterMode(arg-2, 1, 1),
                                      ; the pushed EAX is arg minus two (zero here);
                                      ; anything else only stores
    one:  PUSH 0 x3; CALL [0x87eafc]  ; the grTexFilterMode pointer, three words
          CMP [0x87efb4],1 ; JLE store ; the TMU count from grGet(0x13), signed:
          PUSH 0; PUSH 0; PUSH 1; CALL [ptr]   ; the same for TMU 1: (1, 0, 0)
    two:  ... second call pushes 1, 1, 1 -> (1, 1, 1)
    store: MOV [0x87efe0],ESI         ; POP ESI; RET — no stack word

Both exits restore the caller's ESI; the state word stores on each path that runs
past the unchanged check. The final EAX is the cached value on the unchanged skip,
the last `grTexFilterMode` answer on a call path (nothing reloads it) and
arg − 2 on the store-only paths — the register the compare chain left behind.

## The oracle

The filter pointer at 0x87eafc gets a fake Glide slot (the pattern
tools/emu/glide_unit_cel_draw.py uses), the state word, the TMU count and two
distinct answers per case are scripted, and the call runs with ECX the new state.
The hook logs each grTexFilterMode's three words and answers them in order; the
model computes the log, EAX, the state word left behind and the TMU word untouched.
Six fixed cases cover the unchanged skip, both states with two TMUs, a single-TMU
card, an unknown state stored, a zero state stored and a negative TMU count;
random padding brings the total to 60. Six planted defects — the unchanged check
lost, a zero state treated as unchanged, the second call unconditional, the store
dropped, state 2's first word taken as arg − 1 and EAX answering the first call
instead of the last — each diverge on a fixed case. No counterpart in d2d: glCore's
Glide layer is not ported.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5095D0
FILTER_PTR = 0x87EAFC       # the grTexFilterMode pointer (video-drivers.md:305)
STATE_WORD = 0x87EFE0       # DAT_0087efe0, the cached filter state
TMU_WORD = 0x87EFB4         # DAT_0087efb4, the TMU count from grGet(0x13)
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
MASK = 0xFFFFFFFF
ESI_IN = 0x5A5AA5B1         # an ESI value to send and get back

MUTATIONS = ("equal_skip_lost", "zero_state_special", "second_call_unconditional",
             "store_dropped", "state_two_first_word_wrong", "eax_first_call")

mutation = None


class CaseFailure(Exception):
    pass


def fixed_cases():
    """The unchanged skip, both real states, single-TMU, two store-only cases."""
    return [
        # the cached state equals the new one: nothing runs, nothing stores
        {"cur": 1, "arg": 1, "tmu": 2},
        # a set card, state 2: (0, 1, 1) then (1, 1, 1); EAX is the second answer
        {"cur": 0, "arg": 2, "tmu": 3},
        # single-TMU card, state 1: one call only
        {"cur": 0, "arg": 1, "tmu": 1},
        # an unknown state over a set one: stored, no call, EAX = arg - 2
        {"cur": 4, "arg": 5, "tmu": 2},
        # a change of real state on a two-TMU card: (0,0,0) then (1,0,0)
        {"cur": 2, "arg": 1, "tmu": 2},
        # the unset word with state zero: stored, no call, EAX = 0 - 2 wrapped
        {"cur": 0, "arg": 0, "tmu": 4},
    ]


def random_case(rnd):
    """Random cached and new states; counts from one to many TMUs and negatives."""
    cur = rnd.choice([0, 1, 2, rnd.randrange(3, 8)])
    arg = rnd.choice([0, 1, 2, rnd.randrange(0, 8)])
    tmu = rnd.choice([rnd.randrange(0, 4), 0x7FFFFFFF, rnd.randrange(MASK - 3, MASK + 1)])
    return {"cur": cur, "arg": arg, "tmu": tmu}


def answers_for(rnd):
    """Two distinct 32-bit answers; EAX takes the last one a call path uses."""
    first = rnd.getrandbits(32) | 1
    second = (first ^ 0x5A5AA5A5) | 1
    return {"filters": [first, second]}


def signed(v):
    return v - 0x100000000 if v >= 0x80000000 else v


def model(case, answers):
    """The grTexFilterMode log, the final EAX and the state word left behind."""
    cur, arg, tmu = case["cur"], case["arg"], case["tmu"]
    unchanged = cur != 0 and arg == cur
    if mutation == "equal_skip_lost":
        unchanged = False
    elif mutation == "zero_state_special":
        unchanged = cur == 0 or arg == cur
    log = []
    if not unchanged:
        first_calls = []
        if arg == 1:
            first_calls.append((0, 0, 0))
        elif arg == 2:
            first_word = (arg - 1) & MASK if mutation == "state_two_first_word_wrong" \
                else (arg - 2) & MASK
            first_calls.append((first_word, 1, 1))
        second = signed(tmu) > 1 or mutation == "second_call_unconditional"
        for words in first_calls:
            log.append(("filter", *words))
        if first_calls and second:
            log.append(("filter", *((1, 1, 1) if arg == 2 else (1, 0, 0))))
    # the word stores on each path past the unchanged check; the store-dropped
    # defect predicts the store-only paths leave it alone
    word = cur
    if not unchanged:
        word = arg
        if mutation == "store_dropped" and arg not in (1, 2):
            word = cur
    if log:
        eax = answers["filters"][0] if mutation == "eax_first_call" \
            else answers["filters"][len(log) - 1]
    elif unchanged or (mutation == "zero_state_special" and cur == 0):
        eax = cur                     # the skip returns the word it loaded
    else:
        eax = (arg - 2) & MASK        # the compare chain's leftover register
    return log, eax, word


class Rig:
    """One emulator with the fake grTexFilterMode slot; cases re-script their words."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.answers = {"filters": [1, 2]}
        address = emu.STUB + 16 * (len(machine.slots) + 1)
        if address >= emu.RET_MAGIC:
            raise SystemExit("no stub slot left for the fake glide pointer")
        machine.slots[address] = ("fake_grTexFilterMode",
                                  lambda e: (self.filter_mode(e), 3))
        self.address = address
        machine.w32(FILTER_PTR, address)

    def filter_mode(self, machine):
        self.log.append(("filter", machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.answers["filters"][len(self.log) - 1]


def check_one(machine, state, case):
    """Run one case and compare the log, EAX, both words, ESI and ESP."""
    rig = state["rig"]
    rnd = state["rnd"]
    answers = answers_for(rnd)
    machine.w32(STATE_WORD, case["cur"])
    machine.w32(TMU_WORD, case["tmu"])
    rig.log = []
    rig.answers = answers
    expected_log, expected_eax, expected_word = model(case, answers)
    machine.call(FUNC, ecx=case["arg"], limit=CALL_LIMIT, regs={"ESI": ESI_IN})
    if tuple(rig.log) != tuple(expected_log):
        raise CaseFailure(f"case {case!r}: log {rig.log}, expected {expected_log}")
    mu = machine.mu
    eax = mu.reg_read(UC_X86_REG_EAX)
    if eax != expected_eax:
        raise CaseFailure(f"case {case!r}: EAX {eax:#x}, expected {expected_eax:#x}")
    word = machine.r32(STATE_WORD)
    if word != expected_word:
        raise CaseFailure(f"case {case!r}: state word {word:#x}, expected {expected_word:#x}")
    tmu = machine.r32(TMU_WORD)
    if tmu != case["tmu"]:
        raise CaseFailure(f"case {case!r}: TMU word changed to {tmu:#x}")
    esi = mu.reg_read(UC_X86_REG_ESI)
    if esi != ESI_IN:
        raise CaseFailure(f"case {case!r}: ESI came back as {esi:#x}, expected {ESI_IN:#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(20261217)}
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(state["rnd"]))
    for case in cases:
        check_one(machine, state, case)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_005095d0 glide_tex_filter_state")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()