# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00433460 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python message_box_cancel.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00433460

`message_box_cancel` raises the character palette's single-text box with
its CANCEL button (0x433460..0x4334cc, ECX text, EDX callback, plain
`ret`; frontend-mainmenus.md "Message boxes"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH EBX ; PUSH ESI ; PUSH EDI
    [EBP-4] = text, EDI = callback
    CALL 0x42f3f0                    ; frees the popup controls, empties the list
    ECX 0xf7 ; CALL 0x42f3a0         ; the box record (the palette's 264x176)
    (box, 1) to 0x4fa470             ; the modal setter
    (box, 1) to 0x4fa420             ; the +8 bit 3 setter
    ECX 0xfa ; CALL 0x42f3a0 ; (cancel, 1) to 0x4fa420    ; the CANCEL button
    ECX 0xf9 ; CALL 0x42f3a0 ; (text, 1) to 0x4fa420      ; the Font24 control
    0x4330a0 with (text-record, colour 0, EDX text, EBX low byte zeroed)
    [DAT_007795bc] = callback; RET

The five callees are hooked (0, 0, 2, 2 and 2 stack words): the popup
record builder answers a fresh record per call (0x510000 + 4 x the call
number), the setters and the text writer answer 0 and record what they
were handed (the text writer records the two stack words, EDX and EBX).
The fixtures seed DAT_007795bc per case and enter with a chosen EBX: the
function zeroes its low byte before the text write and restores it after,
so cases with the high bits or the low byte set show both halves of that.
The observables are the ordered call log and the callback global.

The fixed cases vary the text and callback pointers over 0 and one value
each, the seeded global over 0 and 0xffffffff, and EBX over a zero, a
non-zero low byte with clear high bits, non-zero high bits with a clear
low byte, and both halves set. Every mutant is caught by a fixed case,
so `--count 1` proves the same as the full run.

`d2d` has its own message boxes (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x433460                  # message_box_cancel
FREE_POPUPS = 0x42F3F0           # frees the popup controls, empties the list
POPUP_RECORD = 0x42F3A0          # (ECX an index): a popup-list record
SET_MODAL = 0x4FA470             # (control, flag): the modal control
SET_ENABLED = 0x4FA420           # (control, on): the +8 bit 3 setter
TEXT_WRITE = 0x4330A0            # (control, colour, EDX text, EBX): writes a text
CALLBACK_GLOBAL = 0x7795BC       # DAT_007795bc, the box callback
BOX_ID, CANCEL_ID, TEXT_ID = 0xF7, 0xFA, 0xF9
RECORD_BASE = 0x510000           # a fresh record per builder call
CALL_LIMIT = 100000


class Rig:
    """One emulator; each case seeds the callback global, and the hooks
    record what they were handed."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.made = 0
        m = self.machine
        m.hook(FREE_POPUPS, self.on_free, 0)
        m.hook(POPUP_RECORD, self.on_record, 0)
        m.hook(SET_MODAL, self.on_modal, 2)
        m.hook(SET_ENABLED, self.on_enable, 2)
        m.hook(TEXT_WRITE, self.on_text, 2)

    def on_free(self, e):
        self.calls.append(("free_popups",))
        return 0

    def on_record(self, e):
        self.calls.append(("popup_record", e.mu.reg_read(UC_X86_REG_ECX)))
        record = RECORD_BASE + 4 * self.made
        self.made += 1
        return record

    def on_modal(self, e):
        self.calls.append(("set_modal", e.arg(0), e.arg(1)))
        return 0

    def on_enable(self, e):
        self.calls.append(("set_enabled", e.arg(0), e.arg(1)))
        return 0

    def on_text(self, e):
        self.calls.append(("text_write", e.arg(0), e.arg(1),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.mu.reg_read(UC_X86_REG_EBX)))
        return 0

    def setup(self, spec):
        """A spec: the text pointer, the callback, the entering EBX and the
        seeded global."""
        self.machine.w32(CALLBACK_GLOBAL, spec["global_seed"])
        self.calls = []
        self.made = 0
        return spec

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        m = self.machine
        m.call(FUNC, ecx=case["text"], edx=case["callback"],
               regs={"ebx": case["ebx_in"]}, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")

    def observe(self, case):
        return {"calls": list(self.calls),
                "state": (self.machine.r32(CALLBACK_GLOBAL),)}


def case(text=0x400002, callback=0x42F3F0, ebx_in=0, global_seed=0xDEAD0001):
    return {"text": text, "callback": callback, "ebx_in": ebx_in,
            "global_seed": global_seed}


def fixed_cases():
    """The baseline (the name-taken caller's own callback value); then EBX
    over a low byte only, high bits only and both halves; the text and the
    callback swapped over each other's values; null text, callback and seed;
    and the callback and its seed both 0xffffffff."""
    return [
        case(),                                              # baseline
        case(ebx_in=0x0000FF77),                             # low byte only
        case(ebx_in=0xDEAD0000),                             # high bits only
        case(ebx_in=0xFFEEDDCC),                             # both halves
        case(text=0x42F3F0, callback=0x400002),              # swapped roles
        case(text=0, callback=0, global_seed=0),             # nulls everywhere
        case(callback=0xFFFFFFFF, global_seed=0xFFFFFFFF),   # ones match seed
        case(text=0xFFFFFFFF, ebx_in=0x01010101, global_seed=1),  # mixed
    ]


def random_case(rng):
    """The text, the callback, the entering EBX and the seeded global
    anywhere in 32 bits; EBX often with a low byte set."""
    ebx_in = rng.getrandbits(32)
    if rng.random() < 0.5:
        ebx_in &= 0xFFFFFF00
    return case(text=rng.getrandbits(32), callback=rng.getrandbits(32),
                ebx_in=ebx_in, global_seed=rng.getrandbits(32))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    counter = [0]

    def rec():
        record = RECORD_BASE + 4 * counter[0]
        counter[0] += 1
        return record

    def add(label, *args):
        calls.append((label,) + args)

    text, callback = case["text"], case["callback"]
    ebx = case["ebx_in"] & 0xFFFFFF00           # the function zeroes BL
    if mutation == "ebx_low_byte_kept":
        ebx = case["ebx_in"]
    elif mutation == "ebx_zeroed_entirely":
        ebx = 0
    if mutation != "free_popups_dropped":
        add("free_popups")
    box = rec()
    add("popup_record", 0xF8 if mutation == "box_id_wrong" else BOX_ID)
    if mutation != "modal_call_dropped":
        add("set_modal", box, 0 if mutation == "modal_flag_zero" else 1)
    if mutation != "box_enable_dropped":
        add("set_enabled", box, 1)
    cancel = rec()
    add("popup_record", 0xFB if mutation == "cancel_id_wrong" else CANCEL_ID)
    if mutation != "cancel_enable_dropped":
        add("set_enabled", cancel, 1)
    text_control = rec()
    add("popup_record", 0xF0 if mutation == "text_id_wrong" else TEXT_ID)
    if mutation != "text_enable_dropped":
        add("set_enabled", text_control, 1)
    add("text_write",
        cancel if mutation == "text_goes_to_cancel_record" else text_control,
        1 if mutation == "text_colour_one" else 0,
        callback if mutation == "text_is_the_callback" else text,
        ebx)
    state = (case["global_seed"] if mutation == "callback_store_dropped"
             else text if mutation == "global_gets_the_text" else callback)
    return {"calls": calls, "state": (state,)}


MUTATIONS = ("free_popups_dropped", "box_id_wrong", "cancel_id_wrong",
             "text_id_wrong", "modal_flag_zero", "modal_call_dropped",
             "box_enable_dropped", "cancel_enable_dropped",
             "text_enable_dropped", "text_colour_one",
             "text_is_the_callback", "text_goes_to_cancel_record",
             "ebx_low_byte_kept", "ebx_zeroed_entirely",
             "callback_store_dropped", "global_gets_the_text")

OBSERVABLES = ("calls", "state")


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
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} message_box_cancel")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()