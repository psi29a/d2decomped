#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040e080: the dotted text of one address word, copied into a static buffer.

    cd tools/emu && .venv/bin/python address_word_to_text.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x40e080 0x40e0b0` + `DumpBytes`, 2026-12-16) is:
**ECX** a pointer to one address word. It is pushed and handed to the thunk at
0x6b013e (the delay-import slot game-functions.tsv lists as Ordinal_1260,
word to text), which answers with a NUL-terminated text pointer; the callee
pops its own argument, as host_address_string.py proves for this thunk. The
bytes from that pointer up to and including its NUL are copied, one byte at
a time, into the static buffer at 0x75d020, and EAX comes back holding that
buffer's address; the plain RET pops the caller's return word only. Re-check
with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x40e080 0x40e0b0 /tmp/d.txt

# gaps-runs: 0040e080
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "word_text_call_dropped",
    "arg_wrong",
    "copy_dropped",
    "copy_stops_early",
    "copy_overruns",
    "buffer_address_wrong",
    "ret_word_wrong",
)

FUNC = 0x40E080
NAME = "address_word_to_text"
WORD_TEXT = 0x6B013E                                 # Ordinal_1260, word to text
BUFFER = 0x75D020                                   # the static text the answer points at
BUF_SIZE = 32                                       # up to the next slot at 0x75d040
WORD_SIZE = 8                                       # the word block carries slack
TAIL = b"\xaa" * 16                                 # past a text's NUL, for copy_overruns
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


BUF_PATTERN = pattern(BUF_SIZE)


def copied(case, claim=None):
    """How many bytes the copy loop moves on the copy path, the NUL included."""
    if claim == "copy_dropped":
        return 0
    if claim == "copy_stops_early":
        return len(case.text)
    if claim == "copy_overruns":
        return len(case.text) + 2
    return len(case.text) + 1


def want_buffer(case, count, claim=None):
    """The static buffer after the call: the pattern, with `count` bytes of text over it."""
    out = bytearray(BUF_PATTERN)
    if count:
        extra = b""
        if claim == "copy_overruns":
            extra = TAIL[:1]
        out[:count] = (case.text + b"\0" + extra)[:count]
    return bytes(out)


def simulate(case, claim=None):
    """The call the thunk receives and the answer afterwards."""
    events = []
    if claim != "word_text_call_dropped":
        arg = case.word_block + 4 if claim == "arg_wrong" else case.word_block
        events.append(("word_text", arg))
    count = copied(case, claim)
    answer = case.text_block if claim == "buffer_address_wrong" else BUFFER
    return events, answer, BUFFER + count


def entry_stack():
    """The ESP machine.call starts FUN_0040e080 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: the word-to-text thunk."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(WORD_TEXT, self.on_word_text, 1)     # stdcall: the callee pops its word

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_word_text(self, machine):
        self.events.append(("word_text", machine.arg(0)))
        return self.case.text_block


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_edx = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.word_block, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    got_edx = mu.reg_read(UC_X86_REG_EDX)
    if got_edx != want_edx & 0xFFFFFFFF:
        diffs.append(f"EDX left at {got_edx:#x}, the model wants {want_edx & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    got_buf = machine.read(BUFFER, BUF_SIZE)
    want_buf = want_buffer(case, copied(case, claim), claim)
    if got_buf != want_buf:
        bad = next(i for i in range(BUF_SIZE) if got_buf[i] != want_buf[i])
        diffs.append(f"the buffer at {BUFFER:#x} differs at index {bad}: it holds "
                     f"{got_buf[bad]:#x}, the model wants {want_buf[bad]:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, text=b"10.0.0.1", address=0x0100A8C0),                  # a plain dotted quad
        Case(machine, text=b"", address=0x00000000),                           # an empty text, word 0
        Case(machine, text=b"255.255.255.255", address=0xC0A80101),            # the longest quad text
        Case(machine, text=b"ab", tail=b"cd"),                                 # bytes past an inner NUL stay uncopied
        Case(machine, text=b"\x31", address=0x7F000001),                       # a single-char text
    ]


def random_cases(rng, machine, count):
    """Words and texts of other shapes."""
    cases = []
    for _ in range(count):
        length = rng.randrange(0, 16)
        chars = bytes(rng.choice(b"0123456789.") for _ in range(length))
        cases.append(Case(machine, text=chars or b"?", address=rng.randrange(0, 1 << 32)))
    return cases[:count]


class Case:
    """One call: the word block ECX points at and the text the thunk answers."""

    def __init__(self, machine, text=b"10.0.0.1", address=0x0100A8C0, tail=b""):
        self.text = text
        self.address = address
        self.tail = tail
        self.word_block = machine.alloc(WORD_SIZE)
        self.text_block = machine.alloc(len(text) + 32)

    def arm(self, machine):
        """Seed the word block, the text and the static buffer."""
        machine.mu.mem_write(self.word_block, pattern(WORD_SIZE))
        machine.w32(self.word_block, self.address)
        machine.mu.mem_write(self.text_block, self.text + b"\0" + self.tail + TAIL)
        machine.mu.mem_write(BUFFER, BUF_PATTERN)


def describe(case):
    """One line naming the case, for a failure message."""
    return f"word {case.address:#x}, text {case.text!r}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":

    main()