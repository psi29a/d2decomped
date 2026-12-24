# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's inclusive seed roll FUN_004cc790 against a model written
from its disassembly.

Run: cd tools/emu && ./.venv/bin/python seed_range_roll.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004cc790

    004cc790  PUSH EBP
    004cc791  MOV EBP,ESP
    004cc793  PUSH ESI
    004cc794  MOV ESI,EDX                    ; the low end, kept for both paths
    004cc796  MOV EDX,dword ptr [EBP + 0x8]  ; the stack word, the high end
    004cc799  CMP ESI,EDX
    004cc79b  JL 0x004cc7a4                  ; low >= high: answer it, no draw
    004cc79d  MOV EAX,ESI
    004cc79f  POP ESI
    004cc7a0  POP EBP
    004cc7a1  RET 0x4
    004cc7a4  SUB EDX,ESI                    ; the span, in dwords
    004cc7a6  ADD EDX,0x1                    ; so the range closes on its high end
    004cc7a9  CALL 0x0045c3e0                ; seed_rand_below(ECX the seed, EDX the span)
    004cc7ae  ADD EAX,ESI
    004cc7b0  POP ESI
    004cc7b1  POP EBP
    004cc7b2  RET 0x4

(`Disasm 004CC790..004CC7D0`, 37 bytes, read on 2026-12-21.) Fastcall: ECX is the
seed block, forwarded to `FUN_0045c3e0` (`seed_rand_below`, names.tsv:650) without
this function touching it, EDX the low end and one stack word the high end. Two
things worth recording. The compare is signed, so a negative low end rolls against
a positive one. And the span is a dword subtraction plus one: the whole signed range
(low 0x80000000, high 0x7FFFFFFF) asks for n = 0, which `seed_rand_below` answers
with 0 rather than a draw.

collision.md:3990 has it as "an inclusive roll on the unit's own seed" behind a
signed gate in `FUN_004cf300`, and monsters.md:777 for the tentacle heads'
PartyMin..Max; neither says what happens when the two ends meet or cross.

A case builds a seed block filled with a pattern, calls with its low end in EDX,
its high end on the stack and a chosen draw, and `FUN_0045c3e0` is intercepted at
its entry to record the seed pointer and the span it was handed. The observables are
the call seen, EAX at this function's `RET`, ECX/ESI there, EDX after the call,
EDI/EBP, ESP and EIP == emu.RET_MAGIC. `--mutation-check` plants one defect at a
time in the model.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CC790
SEED_ROLL = 0x45C3E0                 # seed_rand_below(ECX the seed block, EDX n), no stack words
BLOCK_SIZE = 0x20                    # what a unit's seed at +0x20 holds here
CALL_LIMIT = 1000

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes a block holds before its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


BLOCK_FILL = fill(BLOCK_SIZE, 0x6B)
EBX_IN, ESI_IN, EDI_IN = 0xE4B2C3D4, 0xA1B2C3D4, 0xF5E6D7C8


def as_signed(value):
    """A dword read as the signed compare this function does."""
    value &= MASK32
    return value - (1 << 32) if value >> 31 else value


class Case:
    """One roll: the two ends and what the draw helper answers."""

    def __init__(self, low=0, high=0, draw=0):
        self.low = low & MASK32
        self.high = high & MASK32
        self.draw = draw & MASK32

    def __repr__(self):
        return (f"low={as_signed(self.low):#x}, high={as_signed(self.high):#x}, "
                f"draw={as_signed(self.draw):#x}")


class Rig:
    """One emulator; the draw is intercepted where it is called."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.draw = 0
        self.machine.hook(SEED_ROLL, self.stub_seed_roll, 0)

    def stub_seed_roll(self, machine):
        """Record the seed block and the span asked for and answer this case's draw;
        it leaves every other register as it found them."""
        read = machine.mu.reg_read
        self.events.append((read(UC_X86_REG_ECX), read(UC_X86_REG_EDX)))
        return self.draw & MASK32

    def run(self, case):
        """Call FUN_004cc790 on a seed block with `case`'s ends and report what the
        draw was handed and what this function leaves behind."""
        machine = self.machine
        seed = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(seed, bytes(BLOCK_FILL))
        self.draw = case.draw
        self.events.clear()

        returned = machine.call(FUNC, case.high, ecx=seed, edx=case.low,
                                regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN},
                                limit=CALL_LIMIT)
        read = machine.mu.reg_read
        return {
            "seed": seed,
            "calls": tuple(self.events),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "block": bytes(machine.read(seed, BLOCK_SIZE)),
        }


def model(case, got, mutation=None):
    """What FUN_004cc790 answers: its low end when the two ends meet or cross, else
    the low end plus a draw of seed_rand_below over the span that closes on the high
    end."""
    low, high = as_signed(case.low), as_signed(case.high)
    rolls = low < high
    if mutation == "unsigned_compare":                       # the ends compared unsigned
        rolls = (case.low & MASK32) < (case.high & MASK32)

    answer, draws, span = case.low, (), (case.high - case.low + 1) & MASK32
    if rolls:
        draws = ((got["seed"], span),)
        answer = (case.low + case.draw) & MASK32
        if mutation == "exclusive_range":                    # the span stops short of the high end
            span = (case.high - case.low) & MASK32
            draws = ((got["seed"], span),)
        elif mutation == "span_swapped":                     # the ends the wrong way round
            span = (case.low - case.high + 1) & MASK32
            draws = ((got["seed"], span),)
        if mutation == "no_add_of_low":                      # the draw comes back on its own
            answer = case.draw
        elif mutation == "answers_the_high_end":
            answer = case.high

    if mutation == "low_read_after_the_call":                 # the low end read back from EDX
        answer = (span + case.draw) & MASK32

    return {
        "seed": got["seed"],
        "calls": draws,
        "eax": answer,
        "ecx": got["seed"],                                   # the seed block, forwarded untouched
        "edx": span if rolls else case.high,
        "ebx": EBX_IN,                                        # nothing here clobbers it
        "esi": ESI_IN,                                        # this function keeps it by push/pop
        "edi": EDI_IN,
        "ebp": 0,
        "esp": SP_TOP - (4 if mutation == "ret_cleans_two_words" else 0),
        "eip": emu.RET_MAGIC,
        "block": bytes(BLOCK_FILL) if mutation != "seed_word_zeroed"
                 else b"\x00\x00\x00\x00" + bytes(BLOCK_FILL[4:]),
    }


MUTATIONS = (
    "unsigned_compare", "exclusive_range", "span_swapped", "no_add_of_low", "answers_the_high_end",
    "low_read_after_the_call", "seed_word_zeroed", "ret_cleans_two_words",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "block")


def fixed_cases():
    """Both ends equal, the low end above the high one, a negative low against a
    positive high, the whole signed range whose span wraps to 0, and draws at each
    end of a real span."""
    return (
        Case(low=5, high=5),                                              # the two ends meet
        Case(low=9, high=3),                                              # the low end is above
        Case(low=0x80000001, high=5, draw=2),                             # negative against positive
        Case(low=0x80000000, high=0x7FFFFFFF, draw=0),                    # a span that wraps to 0
        Case(low=-100, high=100, draw=0),                                 # the lowest of a real span
        Case(low=-100, high=100, draw=200),                               # the highest one
        Case(low=-1, high=0, draw=1),                                     # a span of two
        Case(low=0, high=MASK32 - 1, draw=0x5A5A5A5A),                    # up to 0x7FFFFFFE
    )


def random_case(rng):
    low = rng.choice((-100, -1, 0, 1, 0x7FFFFFFF, 0x80000000, rng.getrandbits(32))) & MASK32
    high = rng.choice((-100, -1, 0, 1, 0x7FFFFFFF, 0x80000000, rng.getrandbits(32))) & MASK32
    return Case(low=low, high=high, draw=rng.getrandbits(32))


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} seed_range_roll")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()