# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's bounded string length FUN_00568d80 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python strnlen_or_minus1.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00568d80

    00568d80  MOV EAX,ECX                    ; the text
    00568d82  LEA ECX,[EAX + EDX*0x1]        ; its end, one past the last byte it looks at
    00568d85  CMP EAX,ECX                    ; unsigned: no window when the text is not below it
    00568d87  PUSH ESI
    00568d88  MOV ESI,EAX
    00568d8a  JNC 0x00568da5                 ; a zero size, or an end below the text: -1
    00568d90  CMP byte ptr [EAX],0x0         ; the loop reads before it compares
    00568d93  JZ 0x00568da1                  ; a NUL: was it inside the window?
    00568d95  ADD EAX,0x1
    00568d98  CMP EAX,ECX
    00568d9a  JC 0x00568d90                  ; and goes on while it is below the end
    00568d9c  OR EAX,0xffffffff              ; every byte of the window was not a NUL: -1
    00568d9f  POP ESI
    00568da0  RET
    00568da1  CMP EAX,ECX
    00568da3  JC 0x00568daa                  ; inside: that byte's offset is the answer
    00568da5  OR EAX,0xffffffff
    00568da8  POP ESI
    00568da9  RET
    00568daa  SUB EAX,ESI                    ; the offset of the NUL from the text
    00568dac  POP ESI
    00568dad  RET

(`Disasm 00568D80..00568E60`, 128 bytes, read on 2026-12-21; this function ends at the `RET` of
0x568dad and 0x568db0 starts the next one.) Fastcall ECX a text and EDX a size. The window is
`[text, text + size)`, so it reads `size` bytes and nothing else; the answer is the offset of the
first NUL in that window, or 0xffffffff when there is none. A size of zero gives -1 rather than
0, because the first comparison sends an empty window there, and so does a size whose sum wraps
below the text. ESI is the only register it saves; ECX still holds the end at the return.

names.tsv:2601 and player-frontier.md:154 name this `strnlen_or_minus1`;
`XrefsTo 00568d80` puts its one caller at 0x568f98 in `FUN_00568f20`, which passes a 16-byte
buffer and then takes the answer as signed (`CMP EAX,0x1` / `JL`).

A case lays out a block whose bytes are given, calls with ECX its start and EDX the size, and
differs from it in no way: nothing is written. The observables are EAX at the end, ECX (the end
this function computes), EDX, EBX/ESI/EDI/EBP back at what came in, ESP, EIP == emu.RET_MAGIC
and every byte of the block. `--mutation-check` plants one defect at a time in the model:
`empty_window_answers_zero`, `empty_string_answers_minus_one`,
`reads_one_byte_past_the_window`, `window_closed_early`, `size_ignored`,
`size_taken_as_an_end_address`, `answer_is_the_pointer`, `esi_not_restored` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x568D80
BLOCK_SIZE = 0x40
FILLER = 0xAA                    # the bytes after a case's own, never a NUL
HUGE_SIZE = 0xFFFFFFF0           # a sum that wraps below the text

MASK32 = 0xFFFFFFFF
MINUS_ONE = 0xFFFFFFFF
# Registers a caller leaves behind. Only ESI is this function's own, and it gives it back.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x568D80A         # not the text's address, so a missing pop shows
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


class Case:
    """One block's bytes from its start and the size handed over."""

    def __init__(self, body=b"", size=8):
        self.body = bytes(body)
        self.size = size & MASK32

    def __repr__(self):
        return f"{self.body!r}, size={self.size:#x}"


def block_of(case):
    """The whole block a case lays out: its bytes, then filler that is never a NUL."""
    return case.body + bytes((FILLER,) * (BLOCK_SIZE - len(case.body)))


class Rig:
    """One emulator; each case writes its own block and calls FUN_00568d80."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, case):
        machine = self.machine
        block = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(block, block_of(case))
        returned = machine.call(FUNC, ecx=block, edx=case.size, limit=1000,
                                regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                      "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "block": block,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "block_after": bytes(machine.read(block, BLOCK_SIZE)),
        }


# Removing its own word and returning leaves the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def first_nul(block, start, stop):
    """The offset of the first NUL in [start, stop) of a block, or None when there is none."""
    for offset in range(start, min(stop, len(block))):
        if block[offset] == 0:
            return offset
    return None


def answer_for(case, block, last, absolute=False):
    """The offset of the first NUL in [0, last) of a block, or -1 when there is none. With
    `absolute` the size is read as an end address instead of a length, so the window is empty for
    any text above it."""
    if absolute:
        last = case.size
    found = first_nul(block, 0, last)
    return MINUS_ONE if found is None else found


def model(case, got, mutation=None):
    """What it does: read the bytes of [text, text + size) and answer the offset of the first NUL
    in them, or -1 when there is none — including for an empty window. ESI comes back as it went
    in, ECX holds the end and nothing is written."""
    block = got["block_after"]
    end = (got["block"] + case.size) & MASK32
    if mutation == "size_ignored":                   # strnlen: no window at all
        answer = answer_for(case, block, len(block))
    elif mutation == "size_taken_as_an_end_address":  # the size read as an end address
        answer = answer_for(case, block, case.size, absolute=True)
    elif end <= got["block"]:                        # no window: a zero size or a wrapped sum
        answer = 0 if mutation == "empty_window_answers_zero" else MINUS_ONE
    else:
        last = case.size
        if mutation == "reads_one_byte_past_the_window":     # one byte more than asked
            last += 1
        elif mutation == "window_closed_early":              # one byte too few
            last -= 1
        answer = answer_for(case, block, min(last, len(block)))
        if mutation == "empty_string_answers_minus_one" and answer == 0:
            answer = MINUS_ONE                        # a first NUL taken for no window
        if mutation == "answer_is_the_pointer" and answer != MINUS_ONE:
            answer = (got["block"] + answer) & MASK32  # the NUL's address, not its offset

    return {
        "eax": answer,
        # The end this function computes with LEA, whether or not it looks at anything
        "ecx": end,
        "edx": case.size,
        "ebx": INCOMING_EBX,
        "esi": (got["block"] if mutation == "esi_not_restored" else INCOMING_ESI),
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "block_after": block,
    }


MUTATIONS = (
    "empty_window_answers_zero", "empty_string_answers_minus_one",
    "reads_one_byte_past_the_window", "window_closed_early", "size_ignored",
    "size_taken_as_an_end_address", "answer_is_the_pointer", "esi_not_restored",
    "ret_leaves_a_word",
)

KEYS = ("eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block_after")


def fixed_cases():
    """A NUL first, a NUL just past the window and just inside it, none in the window at all, an
    end read as an address and a size whose sum wraps below the text."""
    return (
        Case(b"\x00abc", 8),                      # the NUL is the first byte: 0
        Case(b"abcdefg\x00", 8),                  # the NUL is the window's last byte: 7
        Case(b"ABCDEFGH\x00", 8),                 # the NUL sits one past it: -1
        Case(b"abc\x00defgh", 3),                 # none inside those three bytes: -1
        Case(b"ab\x00cdefg", 8),                  # 2, and a size read as an address gives -1
        Case(b"xyz\x00rest", HUGE_SIZE),          # the sum wraps below the text: -1
        Case(b"", 0),                             # no window at all: -1
        Case(b"\x00", 0),                         # still no window: -1, not 0
    )


def random_case(rng):
    body = bytearray(rng.choice((0, FILLER, rng.randrange(0x100))) for _ in range(
        rng.randrange(0, 12)))
    if body and rng.random() < 0.6:
        body[rng.randrange(len(body))] = 0          # a NUL somewhere inside
    size = rng.choice((0, 1, rng.randrange(0, len(body) + 3), HUGE_SIZE)) \
        if body else rng.choice((0, HUGE_SIZE, rng.randrange(0, 12)))
    return Case(bytes(body), size)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} strnlen_or_minus1")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()