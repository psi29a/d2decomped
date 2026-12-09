# SPDX-License-Identifier: GPL-3.0-or-later
"""The nibble rounds over four dwords of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python nibble_round_mix.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00522980

`FUN_00522980` (346 bytes, 0x522980..0x522ada, no callees) takes one stack word,
a pointer to four dwords, and ends in `RET 0x4` at `0x522ada`. It runs thirty
rounds over those four dwords; in round `n`, from `0x1d` down to 0, it seeds a
running byte with one nibble of the state, walks that byte through a chain of
substitutions read out of the state, and writes the result back into the nibble
it seeded from. The tables sit at `0x6dff20`, thirty blocks of sixteen bytes,
the block of a round at `0x6dff20 + 0x1d0 - n * 0x10`.

    00522980  PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x14 ; PUSH EBX
    00522987  MOV EBX,[EBP + 0x8]                 ; the four dwords
    0052298b  MOV ESI,0x1d                        ; the first round
    00522994  MOV EDI,0x1d0                       ; the first table block
    00522ada  RET 0x4

`XrefsTo 0x522980` on 2026-12-09 lists one call, `FUN_00522ae0` at `0x522b57`;
[src-guarded-forward.md](src-guarded-forward.md) line 44 lists this function
among the calls of that callee. What the rounds compute is not claimed here: the
model below is the transcription of the two loops, of the write-back and of the
frame the entry leaves.

No callee runs. The observables of a case are the four dwords after the call,
the 0x40 bytes around the buffer, the 0x40 bytes below and at the entry `ESP`
(the saved `EBP`, the five locals and the three saved registers), the seven
registers and a heap buffer the function must not touch. `EBX`, `ESI`, `EDI` and
`EBP` come back as they went in, the pushes at the entry restore them; `EAX`
answers with the word the last round wrote, `ECX` with the bit offset of that
round (0) and `EDX` with that word and its low nibble cleared.

The fixed cases walk eight state patterns, each with its own registers and seed;
the random cases draw four random dwords. `--mutation-check` plants one defect at
a time in the model and requires each of them to be caught. Checks game.exe
only: d2d has no counterpart of these rounds (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x522980
NAME = "nibble_round_mix"
TABLE = 0x6DFF20                        # the thirty blocks of sixteen bytes
TABLE_SIZE = 0x1E0                      # 30 * 0x10
ROUNDS = 0x1D                           # the first round index, the last is 0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec83ec14538b5d0856be1d000000"
                      "578975f4bfd0010000")
STOCK_AT = FUNC
TAIL_AT = FUNC + 0x140
TAIL = bytes.fromhex("0bc283ef108904b38b75f48975f40f89"
                     "ccfeffff5f5e5b8be55dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SPAN = 0x40                             # the bytes around the buffer the case reads back
HEAD = 0x10                             # the state sits this far into the span
BUFFER = 0x10                           # the four dwords the function is given
SCRATCH = 0x80
CALL_LIMIT = 1_000_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                 # the return word and the one stack argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
STATES = ((0, 0, 0, 0),
          (MASK, MASK, MASK, MASK),
          (0x12345678, 0x9ABCDEF0, 0x0FEDCBA9, 0x87654321),
          (0x0000000F, 0x000000F0, 0x00000F00, 0x0000F000),
          (0x80000000, 0x40000000, 0x20000000, 0x10000000),
          (0xDEADBEEF, 0xDEADBEEF, 0xDEADBEEF, 0xDEADBEEF),
          (0x00000001, 0x00000002, 0x00000004, 0x00000008),
          (0xFFFFFFFF, 0x00000000, 0xFFFFFFFF, 0x00000000))


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, words):
    """Seven registers, apart from the buffer address the case hands over."""
    return {"eax": (words[0] ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": 0x20000000 + index,
            "edx": 0x60000000 + index, "esi": (words[3] ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Eight state patterns, each with its own registers and seed."""
    return [(words, incoming_of(index, words), index + 5)
            for index, words in enumerate(STATES)]


def random_case(rng):
    """Four random dwords and random registers."""
    words = tuple(rng.getrandbits(32) for _ in range(4))
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    return (words, incoming, rng.getrandbits(8))


def resolve(rig, raw):
    """Attach the buffer and the table the rounds read, which the model must
    not invent."""
    (words, incoming, seed) = raw
    return (words, rig.table, rig.state, dict(incoming), seed)


def chain(words, table, block, running, counter, keep):
    """One pass of the chain: each step reads a nibble of the state, looks the
    running byte up twice and keeps it, and stops on `keep`."""
    while True:
        spot = 3 - (counter >> 3)
        place = (counter & 7) * 4
        nibble = (words[spot] & (0xF << place)) >> place
        first = table[block + running]
        running = table[block + (nibble ^ first)]
        counter -= 1
        if not keep(counter):
            break
    return running


def rounds_of(state, table, mutation=None):
    """The transcription: thirty rounds, each seeding a byte from one nibble of
    the state, chaining it through the other nibbles and writing it back."""
    words = list(state)
    block = 0x1D0
    top = ROUNDS
    bottom = 0
    if mutation == "rounds_are_29":
        bottom = 1
    elif mutation == "rounds_are_31":
        top = ROUNDS + 1
    step = 0x10
    if mutation == "block_step_is_0x11":
        step = 0x11
    for n in range(top, bottom - 1, -1):
        index = 3 - (n >> 3)
        shift = (n & 7) * 4
        mask = 0xF << shift
        running = (words[index] & mask) >> shift
        if n < ROUNDS:
            if mutation == "chain_bound_is_ge":
                keep = lambda counter: counter >= n          # noqa: E731
            else:
                keep = lambda counter: counter > n           # noqa: E731
            running = chain(words, table, block, running, ROUNDS, keep)
        if mutation == "second_pass_skipped":
            pass
        else:
            if mutation == "second_bound_is_gt":
                keep = lambda counter: counter > 0           # noqa: E731
            else:
                keep = lambda counter: counter >= 0          # noqa: E731
            if n - 1 >= 0:
                running = chain(words, table, block, running, n - 1, keep)
        value = table[block + running]
        if mutation == "write_without_the_last_read":
            value = running
        elif mutation == "write_mask_kept":
            value = (value << shift) | (words[index] & mask)
        words[index] = ((value << shift) | (words[index] & ~mask)) & MASK
        block -= step
    return words


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the four dwords come back through the rounds, the frame the entry
    leaves and the registers the entry pushes come back too."""
    (words, table, state, incoming, seed) = case
    after = rounds_of(words, table, mutation)
    kept = dict(incoming)
    last_word = 3                       # the word the last round writes
    kept["eax"] = after[last_word]
    kept["ecx"] = 0                     # the bit offset of the last round
    kept["edx"] = after[last_word] & ~0xF   # the old word with the new nibble cleared

    span = bytearray(pattern(SPAN, seed))
    span[HEAD:HEAD + BUFFER] = struct.pack("<4I", *[word & MASK for word in after])
    if mutation == "state_written_past":
        span[HEAD + BUFFER:HEAD + BUFFER + 4] = dword(0)
    elif mutation == "state_before_written":
        span[HEAD - 4:HEAD] = dword(MASK)

    for name in ("ebx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0
    if mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "edx_is_zero":
        kept["edx"] = 0

    below = bytearray(pattern(WINDOW, seed))
    below[0x3C:0x40] = dword(incoming["ebp"])     # the PUSH EBP at the entry
    below[0x38:0x3C] = dword(MASK)                # [EBP - 0x4], the counter
    below[0x34:0x38] = dword(0)                   # [EBP - 0x8], the bit offset
    below[0x30:0x34] = dword(MASK)                # [EBP - 0xC], the round counter
    below[0x2C:0x30] = dword(3)                   # [EBP - 0x10], the last word index
    below[0x28:0x2C] = dword(0)                   # [EBP - 0x14], the word shift
    below[0x24:0x28] = dword(incoming["ebx"])     # the PUSH EBX
    below[0x20:0x24] = dword(incoming["esi"])     # the PUSH ESI
    below[0x1C:0x20] = dword(incoming["edi"])     # the PUSH EDI
    if mutation == "below_local_written":
        below[0x2C:0x30] = dword(0)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)             # the return word the CALL left
    above[4:8] = dword(state)                     # the argument the case pushes
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8                 # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"span": bytes(span), "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp, "words": after}
    result.update(kept)
    return result


OBSERVABLES = ("words", "span", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("rounds_are_29", "rounds_are_31", "block_step_is_0x11",
             "chain_bound_is_ge", "second_pass_skipped", "second_bound_is_gt",
             "write_without_the_last_read", "write_mask_kept",
             "state_written_past", "state_before_written", "below_local_written",
             "above_caller_written", "heap_written", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "eax_is_incoming",
             "edx_is_zero", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("span", "below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the four dwords, the registers and the
    sentinels around the buffer."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(STOCK_AT, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(STOCK)} bytes the oracle rebuilds")
        if bytes(machine.read(TAIL_AT, len(TAIL))) != TAIL:
            raise SystemExit(f"FUN_{FUNC:08x} does not end with the bytes the oracle rebuilds")
        self.table = bytes(machine.read(TABLE, TABLE_SIZE))
        block = machine.alloc(SPAN)
        self.span = block
        self.state = block + HEAD

    def run(self, case):
        """(words, table, state, incoming, seed): put the four dwords in the
        buffer, call the function and return what it did and left behind."""
        (words, table, state, incoming, seed) = case
        machine = self.machine
        mu = machine.mu
        mu.mem_write(self.span, pattern(SPAN, seed))
        mu.mem_write(state, struct.pack("<4I", *[word & MASK for word in words]))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, state, limit=CALL_LIMIT, regs=dict(incoming))
        result = {"words": list(struct.unpack("<4I", bytes(mu.mem_read(state, BUFFER)))),
                  "span": bytes(mu.mem_read(self.span, SPAN)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rig.scratch = rig.machine.alloc(SCRATCH)
    rng = random.Random(seed)
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case[0]!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()