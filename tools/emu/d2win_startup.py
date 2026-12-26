# SPDX-License-Identifier: GPL-3.0-or-later
r"""d2win_startup against game.exe (FUN_004f8f10).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u d2win_startup.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004f8f10

FUN_004f8f10 (d2win_startup) starts D2Win on two stack words and `RET 8`. The
only call site is 0x405d42 inside FUN_00405c30, which derives the first word
from byte [ESI+8] (a 0/1 flag) and the second from dword [ESI] (2 when
nonzero, else 0 - video-drivers.md: start-up asks for resolution index 2 with
the expansion). Inside (disassembly 0x4f8f10..0x4f8faf):

- [0x7d55dc] gets 1, then renderer_open_window FUN_004f5610 takes both words
  ("CreateWindowExA by mode and windowed flag", names.tsv). An answer of 0
  returns at once: the answer is the final EAX and nothing but [0x7d55dc] was
  set. Any other answer runs on.
- Otherwise the gfx cache pass FUN_005ffd40(0, 0x800000, 0x7d000, 0) runs
  (renderer-mode-apply.md), window_handle_get FUN_004f59a0 gives the HWND at
  [0x7c8cbc] which lands in [0x7d55ac], twelve D2Win globals go to 0 - among
  them [0x7d55bc] the first control (d2win-messages.md "The control list") and
  [0x7d55a0] which only this function writes, with 0 (d2win-cursor-draw.md) -
  and the two words land in [0x7d55b4] and [0x7d55b8], DAT_007d55b8 being the
  mode global (renderer-mode-apply.md). The function returns 1.

The three callees are hooked with their measured shapes (`RET 8`, `ret 0x10`
and a plain RET, nstack 2, 4 and 0). Game.exe's own code never dereferences
the arguments here, so the observables are the call trace, every tracked
global read back after the call (each preset with a sentinel first), the
final EAX, ESP and EIP, and the kept EBX/ESI/EDI sentinels. Ten mutants -
`open_window_skipped`, `window_args_swapped`, `zero_answer_full_init`,
`gfx_limit_wrong`, `handle_store_skipped`, `word1_store_skipped`,
`word_stores_swapped`, `init_flag_skipped`, `first_control_not_zeroed` and
`final_answer_wrong` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe only:
d2d has no counterpart of this start-up yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4F8F10                  # d2win_startup: two stack words, RET 8
OPEN_WINDOW = 0x4F5610           # renderer_open_window: both words as arguments, ret 8
GFX_PASS = 0x5FFD40              # the gfx cache pass, ret 0x10 (renderer-mode-apply.md)
HANDLE_GET = 0x4F59A0            # window_handle_get: no args, returns [0x7c8cbc]

DC_INIT = 0x7D55DC               # set to 1 before the window call, on both exits
HWND_SLOT = 0x7D55AC             # the handle from window_handle_get lands here
WORD1_SLOT = 0x7D55B4            # the first stack word goes here
MODE_SLOT = 0x7D55B8             # DAT_007d55b8: the mode global (renderer-mode-apply.md)
FIRST_CONTROL = 0x7D55BC         # d2win-messages.md: the first control of the walks
CURSOR_SOURCE = 0x7D55A0         # d2win-cursor-draw.md: only this function writes it, with 0

# The twelve stores to zero, in the order they appear after the handle store.
ZEROED_SLOTS = (0x7D55B0, 0x7D55BC, 0x7D55C0, 0x7D55C4, 0x7D55CC, 0x7D55D0,
                0x7D55C8, 0x7D55D8, 0x7D55D4, 0x7D55E8, CURSOR_SOURCE, 0x7D55EC)
TRACKED = (DC_INIT, HWND_SLOT, WORD1_SLOT, MODE_SLOT) + ZEROED_SLOTS

GFX_ARGS = (0, 0x800000, 0x7D000, 0)   # renderer-mode-apply.md "The graphics pass"
SENTINEL = 0x5A5A5A5A            # preset over every tracked global before each call
EBX_KEEP = 0xEB3EB3EB            # this function saves and restores them; they must come back
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED

MASK = 0xFFFFFFFF
CALL_LIMIT = 2000                # the function itself has no loops; slack for three hook stubs

# call() leaves the return word below the two stack words, so RET 8 must end
# with ESP twelve bytes above it: the answer popped and both arguments gone.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 - 8


class CaseFailure(Exception):
    pass


class Rig:
    """Hooks every callee; each hook records its arguments."""

    def __init__(self, machine):
        self.events = []
        self.answer = 0          # the window answer and handle of the case in flight
        self.handle = 0
        machine.hook(OPEN_WINDOW, self.open_window, 2)
        machine.hook(GFX_PASS, self.gfx_pass, 4)
        machine.hook(HANDLE_GET, self.handle_get, 0)

    def open_window(self, machine):
        self.events.append(("open_window", machine.arg(0), machine.arg(1)))
        return self.answer

    def gfx_pass(self, machine):
        self.events.append(("gfx_pass", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return 0                 # nothing reads its EAX: window_handle_get's overwrites it

    def handle_get(self, machine):
        self.events.append(("handle_get",))
        return self.handle


def parse(case, mutation=None):
    """The events, the final EAX and every tracked global after one call; a
    claim plants a fault in this model."""
    w1 = case["word1"] & MASK
    w2 = case["word2"] & MASK
    window = case["window"] & MASK
    handle = case["handle"] & MASK
    events = []
    pair = (w2, w1) if mutation == "window_args_swapped" else (w1, w2)
    if mutation != "open_window_skipped":
        events.append(("open_window", *pair))
    want = {slot: SENTINEL for slot in TRACKED}
    if mutation != "init_flag_skipped":
        want[DC_INIT] = 1
    eax = window                              # the early exit answers with it, unmodified
    if window or mutation == "zero_answer_full_init":
        gfx_args = list(GFX_ARGS)
        if mutation == "gfx_limit_wrong":
            gfx_args[1] = 0x700000
        events.append(("gfx_pass", *gfx_args))
        events.append(("handle_get",))
        want[HWND_SLOT] = SENTINEL if mutation == "handle_store_skipped" else handle
        for slot in ZEROED_SLOTS:
            want[slot] = 0
        if mutation == "first_control_not_zeroed":
            want[FIRST_CONTROL] = SENTINEL
        want[WORD1_SLOT], want[MODE_SLOT] = w1, w2
        if mutation == "word_stores_swapped":
            want[WORD1_SLOT], want[MODE_SLOT] = w2, w1
        elif mutation == "word1_store_skipped":
            want[WORD1_SLOT] = SENTINEL
        eax = 1                               # LEA EAX,[ESI+1] with ESI zeroed
        if mutation == "final_answer_wrong":
            eax = window
    return events, eax & MASK, want


def fixed_cases():
    """Both exits and both kinds of full init: distinct words for the swap
    mutants, a window answer that is not 1 so a wrong success answer shows."""
    return [
        {"word1": 0x515, "word2": 0x717, "window": 0, "handle": 0x1234},
        {"word1": 1, "word2": 0xFFEE00, "window": 0, "handle": 0xBEEF0000},
        {"word1": 3, "word2": 2, "window": 0x1234ABCD, "handle": 0xDEAD0001},
        {"word1": 7, "word2": 7, "window": 5, "handle": SENTINEL ^ 0xAB},
    ]


def random_case(rng):
    pool = [0, 1, 2, 0x7FFFFFFF, 0x80000000, rng.getrandbits(32)]
    return {
        "word1": rng.choice(pool),
        "word2": rng.choice(pool),
        "window": rng.choice([0, 0, 0x5A0001, 1, rng.getrandbits(32)]),
        "handle": rng.choice([rng.getrandbits(24) | 0x01000000, rng.getrandbits(32)]),
    }


def describe(case):
    return (f"words=({case['word1'] & MASK:#x},{case['word2'] & MASK:#x}) "
            f"window={case['window'] & MASK:#x} handle={case['handle'] & MASK:#x}")


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    for slot in TRACKED:
        machine.w32(slot, SENTINEL)
    rig.events = []
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_slots = parse(case, mutation)
    rig.answer = case["window"] & MASK
    rig.handle = case["handle"] & MASK
    eax = machine.call(FUNC, case["word1"], case["word2"],
                       regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP},
                       limit=CALL_LIMIT)
    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    for slot in TRACKED:
        got = machine.r32(slot)
        if got != want_slots[slot]:
            raise CaseFailure(f"{label}: [{slot:#x}] is {got:#x},"
                              f" model says {want_slots[slot]:#x}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != ENTRY_SP + 4 + 8:
        raise CaseFailure(f"{label}: ESP {sp:#x}, RET 8 wants {ENTRY_SP + 12:#x}")
    for reg, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP),
                      (UC_X86_REG_EDI, EDI_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")


CLAIMS = (
    "open_window_skipped",
    "window_args_swapped",
    "zero_answer_full_init",
    "gfx_limit_wrong",
    "handle_store_skipped",
    "word1_store_skipped",
    "word_stores_swapped",
    "init_flag_skipped",
    "first_control_not_zeroed",
    "final_answer_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the D2Win start-up")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} d2win_startup")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()