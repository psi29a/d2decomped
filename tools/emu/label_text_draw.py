# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00502360 (label_text_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python label_text_draw.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00502360

FUN_00502360 is the label drawing helper frontend-menu-table.md describes at
0x500d7e and 0x500d94. It takes ECX a wide text, EDX an x coordinate and four
stack words (y, colour, centre, mode; RET 0x10). When centre is nonzero it
measures the text with FUN_00501840 (text_width_widest_line) and adds 8 to that
width; when centre is zero it stages 0. It then calls FUN_00501c30 with EAX the
colour, ECX the x coordinate, EDX the text and the four stack words reordered
(y, the staged width, centre, mode), and returns whatever FUN_00501c30 answers.

Both callees are hooked, so the staged words are observed rather than run: the
width the helper computes, the registers it sets up and the four words it
pushes. The 58-byte body is compared byte for byte before any case runs.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x502360
NAME = "label_text_draw"
WIDTH_CALL = 0x501840                    # FUN_00501840 text_width_widest_line
DRAW_CALL = 0x501C30                     # FUN_00501c30, the label renderer
CENTRE_WORD = 0x10                       # the third stack word: nonzero measures the text
WIDTH_BUMP = 8                           # what is added to a measured width
STOCK = ("558bec538b5d105633c085db578bfa8bf1740a8bc6e8c6f4ffff83c008"
         "8b4d148b55085153508b450c528bcf8bd6e89df8ffff5f5e5b5dc21000")


class CaseFailure(Exception):
    pass


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


class Rig:
    """One emulator; each case calls FUN_00502360 with both callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        stock_bytes(self.machine)
        self.events = []
        self.answer = 0
        self.width = 0
        self.machine.hook(WIDTH_CALL, self._width, 0)
        self.machine.hook(DRAW_CALL, self._draw, 4)

    def _width(self, machine):
        self.events.append(("width", machine.mu.reg_read(UC_X86_REG_EAX)))
        return self.width

    def _draw(self, machine):
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        self.events.append(("draw", machine.mu.reg_read(UC_X86_REG_EAX),
                            machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX),
                            machine.r32(sp + 4), machine.r32(sp + 8),
                            machine.r32(sp + 12), machine.r32(sp + 16)))
        return self.answer

    def run(self, case):
        """(text, x, y, colour, centre, mode, width, answer): one call."""
        (text, x, y, colour, centre, mode, width, answer) = case
        machine = self.machine
        self.width = width
        self.answer = answer
        self.events = []
        machine.call(ADDR, y, colour, centre, mode, ecx=text, edx=x, limit=200)
        return {"eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "events": list(self.events)}


def model(case, mutation=None):
    """What FUN_00502360 should stage and leave behind, from the disassembly."""
    (text, x, y, colour, centre, mode, width, answer) = case
    if mutation == "centre_word_ignored":
        centre = 1
    elif mutation == "centre_word_inverted":
        centre = 0 if centre else 1
    events = []
    if centre:
        measured = 0 if mutation == "measurement_dropped" else width
        bump = 0 if mutation == "bump_dropped" else WIDTH_BUMP
        events.append(("width", text))
        # ADD EAX,8 wraps: the staged width is a dword sum.
        staged = (measured + bump) & 0xFFFFFFFF
    else:
        staged = 0
    # The helper sets EAX to the colour, ECX to the x coordinate and EDX to the
    # text, then pushes y, the staged width, the centre word and the draw mode.
    eax, ecx, edx = colour, x, text
    if mutation == "registers_swapped":
        eax, ecx = ecx, eax
    elif mutation == "x_is_the_text":
        ecx = text
    stack = (y, staged, centre, mode)
    if mutation == "stack_words_reordered":
        stack = (y, centre, staged, mode)
    events.append(("draw", eax, ecx, edx, *stack))
    return {"eax": answer,
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "events": events}


def fixed_cases():
    """(text, x, y, colour, centre, mode, width, answer): both arms of the test."""
    return [(0x600000, 0x20, 0x40, 0, 1, 4, 0x55, 0),
            (0x600000, 0x30, 0x50, 0, 0, 4, 0x77, 0),
            (0, 0, 0, 0, 1, 0, 0, 0),
            (0x600000, 0xFFFFFFF0, 1, 0xFFFFFFFF, 1, 2, 0xFFFFFFFF, 7),
            (0x600004, 0x100, 0x200, 3, 0, 6, 0x11, 0xFFFFFFFF)]


def random_case(rng):
    return (rng.choice([0, 0x600000, 0x600004, rng.getrandbits(32)]),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0, 1, 2, 0xFFFFFFFF]), rng.choice([0, 2, 4, 6]),
            rng.getrandbits(32), rng.choice([0, 1, 0xFFFFFFFF]))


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
        want = model(case, mutation)
        got = rig.run(case)
        for key in ("eax", "esp", "events"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


MUTATIONS = ("centre_word_ignored", "centre_word_inverted", "measurement_dropped",
             "bump_dropped", "registers_swapped", "x_is_the_text",
             "stack_words_reordered")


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