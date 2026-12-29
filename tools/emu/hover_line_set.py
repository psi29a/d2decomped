# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's hover label setter FUN_00452520 (hover_line_set)
against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python hover_line_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00452520

    00452520  TEST ECX,ECX                   ; fastcall: ECX the text, EDX the colour
    00452522  PUSH ESI
    00452523  MOV ESI,EDX                    ; the colour, kept for after the copy
    00452525  JNZ 0x00452530
    00452527  MOV word ptr [0x007a2d30],CX   ; no text: one zero unit, and nothing else
    0045252e  POP ESI
    0045252f  RET
    00452530  MOV EDX,ECX                    ; the text becomes wide_copy's source
    00452532  MOV ECX,0x7a2d30               ; its destination is the hover line
    00452537  CALL 0x005267e0                ; wide_copy (button_font_label_set.py)
    0045253c  MOV dword ptr [0x007a2f30],ESI ; the colour, after the copy
    00452542  POP ESI
    00452543  RET

(`Disasm 00452520..00452570`, 36 bytes, read on 2026-12-21.) Two things the
notes in this repo did not say: the no-text path stores a single zero unit and
leaves DAT_007a2f30 alone, and the answer is wide_copy's, which leaves its
destination in EAX (`Disasm 005267e0..00526800`: `MOV EAX,ECX` then a unit copy
loop that writes the terminating zero and returns with a plain `RET`). So EAX at
the `RET` is DAT_007A2D30 with a text and whatever came in without one.

`XrefsTo 00452520` gives two sites, both in the hover text `FUN_00454ad0`:
0x454e5d passes a stack buffer that is always set, and 0x454e8b passes what
`FUN_00524a30` answered for the string id (`Disasm 00454e30..00454ea0`, the
second one taking EDX from [EBP-4] at 0x454e86). That second call is why the
no-text path exists: an unresolved id hands it a null pointer. names.tsv names
it `hover_line_set` and ui-module-frontier.md:43 says d2d draws both hover lines
in `scene.font_tiny`; unnamed-frontier.md:76 has no counterpart to compare.

A case lays out its own text as UTF-16 units with a terminating zero, fills the
line buffer and the dwords around it with patterns so any write shows, sets the
colour slot to an old value and calls with sentinels in EAX/EBX/ESI/EDI. wide_copy
runs for real, so the copied units and their terminator are read back from memory
rather than predicted from a hook. The observables are EAX at the `RET`, ESP
there, EBX/ESI/EDI, the line window, the four dwords below it and the colour slot
with its neighbours. `--mutation-check` plants one defect at a time in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ESI, UC_X86_REG_EDI,
                               UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x452520
LINE = 0x7A2D30                        # the hover label's line, wide units
COLOUR = 0x7A2F30                      # DAT_007a2f30, written with EDX after the copy
WIDE_COPY = 0x5267E0                   # runs for real: dst ECX, src EDX, plain RET
LINE_WINDOW = 0x40                     # units of line observed; a case's text stays inside it
NEIGHBOURS_BELOW = 4                   # the dwords at LINE-0x10 .. LINE-0x4
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
OLD_COLOUR = 0xA5A5A5A5
EAX_IN, EBX_IN, ESI_IN, EDI_IN = 0x11223344, 0x22334455, 0x33445566, 0x44556677
EDX_SENTINEL = 0xD2D2BEEF              # a colour value, kept off the heap's addresses
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


LINE_FILL = fill(LINE_WINDOW, 0x5C)
BELOW_FILL = fill(4 * NEIGHBOURS_BELOW, 0x93)
COLOUR_FILL = fill(12, 0xC7)           # the colour slot's four neighbours plus itself


class Case:
    """One call: `words` is the text as UTF-16 units, or None for a null pointer;
    `colour` is what EDX carries."""

    def __init__(self, words=(), colour=EDX_SENTINEL):
        self.words = words
        self.colour = colour

    def __repr__(self):
        if self.words is None:
            return "null"
        units = "".join(chr(word) if 0x20 < word < 0x7F else f"\\u{word:04x}" for word in self.words)
        return f"text={units!r}, colour={self.colour:#x}"


class Rig:
    """One emulator; every case lays out its own text and seeds the globals."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        """Seed the line, its neighbours and the colour slot, lay out the text when
        there is one, call FUN_00452520 and report what the run left behind."""
        machine = self.machine
        machine.mu.mem_write(LINE - 4 * NEIGHBOURS_BELOW, bytes(BELOW_FILL))
        machine.mu.mem_write(LINE, bytes(LINE_FILL))
        machine.mu.mem_write(COLOUR - 4, bytes(COLOUR_FILL))
        machine.w32(COLOUR, OLD_COLOUR)               # the slot holds a colour from before

        text = 0
        if case.words is not None:
            text = machine.alloc(2 * (len(case.words) + 1) + 16)
            payload = bytearray(2 * len(case.words))
            for index, word in enumerate(case.words):
                payload[2 * index:2 * index + 2] = (word & 0xFFFF).to_bytes(2, "little")
            machine.mu.mem_write(text, bytes(payload))
            machine.mu.mem_write(text + 2 * len(case.words), (0).to_bytes(2, "little"))

        returned = machine.call(FUNC, ecx=text, edx=case.colour,
                                regs={"eax": EAX_IN, "ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN},
                                limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "text": text,
            "eax": returned,
            "esp": read(UC_X86_REG_ESP),
            "caller_registers": tuple(read(register) for register in (UC_X86_REG_EBX, UC_X86_REG_ESI,
                                                                     UC_X86_REG_EDI)),
            "line": bytes(machine.read(LINE, LINE_WINDOW)),
            "below": bytes(machine.read(LINE - 4 * NEIGHBOURS_BELOW, 4 * NEIGHBOURS_BELOW)),
            "colour_slot": machine.r32(COLOUR),
            "colour_neighbours": tuple(machine.r32(COLOUR + offset) for offset in (-4, 4)),
        }


def write_text(line, words, mutation):
    """The bytes wide_copy leaves in the line for `words`: each unit little-endian up to
    the first zero unit and then that zero unit, unless a planted defect says otherwise."""
    stopped = next((index for index, word in enumerate(words) if (word & 0xFFFF) == 0),
                   len(words))
    kept = words[:stopped]
    if mutation == "copies_narrow":                      # one byte per character instead of a unit
        payload = b"".join(word.to_bytes(1, "little") for word in kept) + b"\x00"
    else:
        payload = b"".join((word & 0xFFFF).to_bytes(2, "little") for word in kept)
        if mutation != "copies_without_the_terminator":
            payload += (0).to_bytes(2, "little")         # wide_copy writes the unit it stops on
    start = 1 if mutation == "copy_starts_a_byte_up" else 0
    line[start:start + len(payload)] = payload
    del line[LINE_WINDOW:]                      # a text that fills the window shows no terminator


def model(case, got, mutation=None):
    """What FUN_00452520 does: copy the text into DAT_007a2d30 and then store the
    colour at DAT_007a2f30; with no text, one zero unit and nothing else."""
    line = bytearray(LINE_FILL)
    colour, answer = OLD_COLOUR, EAX_IN

    if case.words is None:                               # the null pointer path
        if mutation == "null_clears_the_whole_line":
            line = bytearray(len(line))
        elif mutation == "null_writes_a_dword":
            line[0:4] = (0).to_bytes(4, "little")
        else:
            line[0:2] = (0).to_bytes(2, "little")
        if mutation == "null_sets_the_colour_too":
            colour = case.colour
    elif not (case.words and mutation == "empty_text_skipped"):
        write_text(line, case.words, mutation)
        colour = OLD_COLOUR if mutation == "colour_slot_untouched" else case.colour

    if case.words is not None:
        answer = LINE                                   # wide_copy's own answer, its destination
    caller_registers = (EBX_IN, ESI_IN, EDI_IN)
    if mutation == "clobbers_the_caller_registers":     # a port that spills through them
        answer, caller_registers = 0, (0, 0, 0)
    elif mutation == "esi_keeps_the_colour" and case.words is not None:
        caller_registers = (EBX_IN, case.colour, EDI_IN)   # the push/pop left out

    return {
        "text": got["text"],
        "eax": answer,
        "esp": SP_TOP + (4 if mutation == "cleans_a_word" else 0),
        "caller_registers": caller_registers,
        "line": bytes(line),
        "below": bytes(BELOW_FILL),
        "colour_slot": colour,
        "colour_neighbours": (int.from_bytes(COLOUR_FILL[0:4], "little"),
                              int.from_bytes(COLOUR_FILL[8:12], "little")),
    }


MUTATIONS = (
    "null_clears_the_whole_line", "null_writes_a_dword", "null_sets_the_colour_too",
    "empty_text_skipped", "copies_narrow", "copies_without_the_terminator", "copy_starts_a_byte_up",
    "colour_slot_untouched", "clobbers_the_caller_registers", "esi_keeps_the_colour", "cleans_a_word",
)

KEYS = ("eax", "esp", "caller_registers", "line", "below", "colour_slot", "colour_neighbours")


def fixed_cases():
    """A null pointer, an empty text (still a call and a colour), one unit, a line
    that fills the observed window, and units above ASCII so a narrow copy shows."""
    return (
        Case(words=None),
        Case(words=()),
        Case(words=(0x68, 0x65)),                                     # "he"
        Case(words=tuple(0x41 + index for index in range(LINE_WINDOW // 2))),
        Case(words=(0x68, 0xE9, 0x4E1A, 0xD83C)),                     # a h with non-ASCII units
        Case(words=(0x6F,), colour=0x1),                              # the colour is not a pointer
        Case(words=None, colour=OLD_COLOUR),                          # an old colour, null text
        Case(words=(0x68, 0, 0x65)),                                  # a zero unit ends the copy
    )


def random_case(rng):
    length = rng.randrange(9)
    words = tuple(rng.choice((0x20, 0x41, 0xE9, 0x4E1A, rng.getrandbits(16))) for _ in range(length))
    colour = rng.choice((EDX_SENTINEL, 0, 1, 0xFFFFFFFF, rng.getrandbits(32)))
    return Case(words=None if rng.randrange(8) == 0 else words, colour=colour)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} hover_line_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()