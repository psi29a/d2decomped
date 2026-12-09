# SPDX-License-Identifier: GPL-3.0-or-later
"""The clearing block over 0x8826a0 of game.exe 1.14d, against a model from
its disassembly.

Run: cd tools/emu && .venv/bin/python buffer_8826a0_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005224f0

`FUN_005224f0` (13 bytes, 0x5224f0..0x5224fc, one callee) pushes two words and
calls the clearing callee, then returns:

    005224f0  PUSH 0x20                     ; the count, the last argument
    005224f2  PUSH 0x8826a0                 ; the destination, the first argument
    005224f7  CALL 0x0041d300              ; the two-dword clearing callee
    005224fc  RET

The callee takes its two words on the stack and cleans them (`RET 8`,
[source-module.md](../../research/re/source-module.md) line 51), so this block
takes no argument of its own and the answer is whatever the callee leaves in
`EAX`: nothing reloads it between the `CALL` and the `RET`.

`XrefsTo 0x5224f0` on 2026-12-09 lists four call sites, at `0x5218bc`,
`0x521a05`, `0x521a31` and `0x521a82`, which Ghidra leaves without a function of
their own. `XrefsTo 0x8826a0` lists this push and four more uses, in
`FUN_005220b0`, `FUN_00522310`, `FUN_005223a0` and `FUN_005223f0`. What the
buffer holds is not established from the image, so the oracle claims the two
words the block hands the callee and nothing about the buffer.

No stack argument and no register input: the observables of a case are the call
the hook saw (address, answer, `ESP` delta from the entry, the two words), the
0x20 bytes at `0x8826a0`, which the hooked callee leaves alone, the 0x40 bytes
below and at the entry `ESP` (the two pushes and the `CALL` return word), the
seven registers after the return and a heap buffer the block must not touch.

The fixed cases walk twelve register sets, each with its own seed; the random
cases draw any registers. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only: d2d has no
counterpart of this block (not compared).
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

FUNC = 0x5224F0
NAME = "buffer_8826a0_clear"
CALL_CLEAR = 0x41D300                  # FUN_0041d300, the two-dword clearing callee
DESTINATION = 0x8826a0                 # the global the block hands over
COUNT = 0x20                           # the bound the block pushes
RETURN_SITE = FUNC + 0xC               # the instruction after the CALL
CLEAR_ANSWER = 0x5A5A5A5A              # the word the hooked callee answers with
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("6a2068a0268800e804aeefffc3")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SPAN = COUNT + 8                       # the bytes around DESTINATION the case reads back
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                # the return word only: the block takes no argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index):
    """The registers the case brings in; the block reads none of them."""
    return {"eax": (0x5A5A5A5A ^ (index << 3)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": 0x20000000 + index,
            "edx": 0x60000000 + index, "esi": (0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve register sets, each with its own seed."""
    return [(index, registers_of(index), index + 5) for index in range(12)]


def random_case(rng):
    """A random register set and seed."""
    index = rng.getrandbits(8)
    return (index, registers_of(index), rng.getrandbits(8))


def events_of(mutation=None):
    """The call the hook should see: the two words at the entry."""
    record = (CALL_CLEAR, CLEAR_ANSWER, -12, DESTINATION, COUNT)
    if mutation == "event_not_recorded":
        return ()
    if mutation == "event_esp_delta_off_by_four":
        record = (CALL_CLEAR, CLEAR_ANSWER, -16, DESTINATION, COUNT)
    elif mutation == "event_esp_delta_zero":
        record = (CALL_CLEAR, CLEAR_ANSWER, 0, DESTINATION, COUNT)
    elif mutation == "event_count_off_by_one":
        record = (CALL_CLEAR, CLEAR_ANSWER, -12, DESTINATION, COUNT - 1)
    elif mutation == "event_count_is_0x21":
        record = (CALL_CLEAR, CLEAR_ANSWER, -12, DESTINATION, COUNT + 1)
    elif mutation == "event_count_is_zero":
        record = (CALL_CLEAR, CLEAR_ANSWER, -12, DESTINATION, 0)
    elif mutation == "event_destination_is_zero":
        record = (CALL_CLEAR, CLEAR_ANSWER, -12, 0, COUNT)
    elif mutation == "event_words_swapped":
        record = (CALL_CLEAR, CLEAR_ANSWER, -12, COUNT, DESTINATION)
    return (record,)


def model(case, mutation=None):
    """What the block should do, from the disassembly and the case inputs only:
    one call with the two words, the answer it leaves, and nothing else moved."""
    (index, registers, seed) = case
    kept = dict(registers)
    kept["eax"] = CLEAR_ANSWER              # nothing reloads EAX after the CALL
    if mutation == "answer_is_zero":
        kept["eax"] = 0
    elif mutation == "answer_is_incoming":
        kept["eax"] = registers["eax"]
    elif mutation == "answer_is_one":
        kept["eax"] = 1

    for name in ("ebx", "ecx", "edx", "esi", "edi", "ebp"):
        if mutation == name + "_not_kept":
            kept[name] = 0

    span = pattern(SPAN, seed)
    if mutation == "destination_written":
        span = span[:8] + b"\x00\x00\x00\x00" + span[12:]

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 12:WINDOW - 8] = dword(RETURN_SITE)     # the CALL return word
    below[WINDOW - 8:WINDOW - 4] = dword(DESTINATION)      # the last push, first argument
    below[WINDOW - 4:WINDOW] = dword(COUNT)                # the first push, last argument
    if mutation == "below_count_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_words_swapped":
        below[WINDOW - 8:WINDOW] = dword(COUNT) + dword(DESTINATION)
    elif mutation == "below_return_missing":
        below[WINDOW - 12:WINDOW - 8] = pattern(WINDOW, seed)[WINDOW - 12:WINDOW - 8]

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)          # the return word the CALL left
    if mutation == "above_caller_written":
        above[0:4] = dword(DESTINATION)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 4                  # the RET pops the return word
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events_of(mutation), "span": bytes(span),
              "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "span", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_esp_delta_off_by_four",
             "event_esp_delta_zero", "event_count_off_by_one",
             "event_count_is_0x21", "event_count_is_zero",
             "event_destination_is_zero", "event_words_swapped",
             "answer_is_zero", "answer_is_incoming", "answer_is_one",
             "destination_written", "below_count_missing", "below_words_swapped",
             "below_return_missing", "above_caller_written", "heap_written",
             "ebx_not_kept", "ecx_not_kept", "edx_not_kept", "esi_not_kept",
             "edi_not_kept", "ebp_not_kept", "esp_off_by_four",
             "esp_off_by_eight")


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
    """One emulator; each case re-rolls the registers and the sentinels around
    the buffer."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.events = ()
        machine.hook(CALL_CLEAR, self.on_call, 2)
        self.scratch = machine.alloc(SCRATCH)

    def on_call(self, _emu_obj):
        """FUN_0041d300: record the two words at the entry and answer a fixed
        word, which the block drops."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((CALL_CLEAR, CLEAR_ANSWER, esp - ENTRY_ESP,
                         self.machine.r32(esp + 4), self.machine.r32(esp + 8)),)
        return CLEAR_ANSWER

    def run(self, case):
        """(index, registers, seed): call the block and return what it did and
        left behind."""
        (index, registers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        mu.mem_write(DESTINATION - 8, pattern(SPAN, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, regs=dict(registers))
        esp = mu.reg_read(UC_X86_REG_ESP)
        result = {"events": self.events,
                  "span": bytes(mu.mem_read(DESTINATION - 8, SPAN)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(mu.mem_read(self.scratch, SCRATCH)),
                  "esp": esp,
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 4:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 4:08x}")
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