# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x430c80 credits tail of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python credits_tail_add.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00430C80

`FUN_00430c80` (0x430c80..0x430cc6, plain `RET`, no arguments), measured at the disassembly:

    ESI = 0x32                                    ; fifty
    loop: ECX = [0x779964] / EDX = 0x6cc837       ; the centre box and the empty string
          CALL textlist_add_narrow                ; FUN_004fcf80, fastcall on registers, plain RET
          ESI -= 1 / JNZ loop
    ECX = [0x779964] / EDX = 0x6d41dc             ; "The End"
    CALL textlist_add_narrow
    ECX = [0x779964] / CALL textbox_top_row_58_get   ; FUN_004fb950: validates and answers [+0x58]
    [0x77996c] = EAX                              ; and that answer lands in the global
    POP ESI / RET

frontend-mainmenus.md line 92 reads it ("adds 50 blank lines and `The End` (0x6d41dc) to the centre box.
It keeps the centre's line count in DAT_0077996c, which LAB_004341f0 reads"); caller `FUN_00431050`. d2d
cites no line.

## The oracle

Both callees are hooked: the narrow-text adder logs its box and string pointer, the top-row getter logs
its box and answers a planted value that becomes the stored global. The box pointer at 0x779964 is planted
and a sentinel in 0x77996c shows what the body stores; what is observed is the ordered event log and the
global's final word. Named cases vary the planted top row; random builds vary it too. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x430C80
ADD_NARROW = 0x4FCF80                     # textlist_add_narrow: fastcall, plain RET
TOP_ROW = 0x4FB950                        # textbox_top_row_58_get: plain RET, answers [+0x58]
BOX_GLOBAL = 0x779964                     # the centre box pointer, read each iteration
STORE_GLOBAL = 0x77996C                   # DAT_0077996c, written with the getter's answer
EMPTY_STR = 0x6CC837                      # the empty string every blank line adds
END_STR = 0x6D41DC                        # "The End"
BLANKS = 50                               # ESI = 0x32
SENTINEL = 0x5A5ABCDA                     # planted in the store global, to show the write
CALL_LIMIT = 20000
NAME = "credits_tail_add"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose events, global or answer are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def model(spec, claim=None):
    """The events and the stored global as the disassembly says."""
    box = spec["box"]
    empty = 0x6CC83B if claim == "empty_string_wrong" else EMPTY_STR
    end = 0x6D41E0 if claim == "end_string_wrong" else END_STR

    blanks = 49 if claim == "blank_count_forty_nine" else BLANKS
    events = [("add", wrap(box), wrap(empty))] * blanks
    end_event = ("add", wrap(box), wrap(end))
    this = box + 4 if claim == "getter_this_is_wrong" else box
    top = ("top_row", wrap(this))

    if claim == "end_before_blanks":
        events = [end_event] + events
    else:
        events.append(end_event)
    events.append(top)

    if claim == "top_row_not_stored":
        stored = SENTINEL
    elif claim == "store_value_zero":
        stored = 0
    else:
        stored = spec["top_row"]
    return events, wrap(stored)


class Rig:

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        box = {"top_row": 0}

        def on_add(e):
            """the narrow-text adder: its box and string pointer logged."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.events.append(("add", wrap(ecx), wrap(edx)))
            return 0

        def on_top_row(e):
            """the top-row getter: its box logged; the planted answer returned."""
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            self.events.append(("top_row", wrap(ecx)))
            return box["top_row"]

        machine.hook(ADD_NARROW, on_add, 0)     # fastcall on registers; plain RET
        machine.hook(TOP_ROW, on_top_row, 0)
        self.box = box

    def place(self, spec):
        """Plant the centre box pointer and a sentinel in the store global."""
        machine = self.machine
        box = machine.alloc(0x80)
        machine.w32(BOX_GLOBAL, box)
        machine.w32(STORE_GLOBAL, SENTINEL)
        spec["box"] = box

    def run(self, spec):
        """Call the body and read the store global back."""
        self.box["top_row"] = spec["top_row"] & 0xFFFFFFFF
        self.events = []
        self.machine.call(FUNC, limit=CALL_LIMIT)
        stored = int.from_bytes(self.machine.mu.mem_read(STORE_GLOBAL, 4), "little")
        return self.events, wrap(stored)


def prepare(spec):
    """The shared fields; place() resolves the box."""
    spec.setdefault("top_row", 0)
    spec.setdefault("box", 0)
    return spec


def build(rig, seed):
    """A case with a random planted top row; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    spec = prepare({"top_row": rng.choice((0, 1, -1, rng.getrandbits(32)))})
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("fifty blank lines and The End, then the getter's answer is stored", {"top_row": -3}),
    ("a positive top row is stored the same way", {"top_row": 7}),
)


CLAIMS = ("blank_count_forty_nine", "end_before_blanks", "empty_string_wrong", "end_string_wrong",
          "top_row_not_stored", "store_value_zero", "getter_this_is_wrong")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got == wanted:
        return
    names = ("the event log", "the store global")
    for index, name in enumerate(names):
        if got[index] != wanted[index]:
            raise CaseFailure(f"{name} differs: got {got[index]!r:.400}, want {wanted[index]!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()