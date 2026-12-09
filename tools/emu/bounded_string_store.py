# SPDX-License-Identifier: GPL-3.0-or-later
"""The bounded string store of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python bounded_string_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051e3b0

`FUN_0051e3b0` (22 bytes, 0x51e3b0..0x51e3c5) takes no argument of its own: it
pushes three words, calls the bounded string copy with the source in `ECX` and
answers 1.

    0051e3b0  PUSH 0x104                    ; the size, the last argument
    0051e3b5  PUSH ECX                      ; the source string
    0051e3b6  PUSH 0x881e60                 ; the destination, the first argument
    0051e3bb  CALL 0x004135d0
    0051e3c0  MOV EAX,0x1                   ; the answer, whatever the copy gave
    0051e3c5  RET

`FUN_004135d0` is the bounded string copy the sender family uses: it reads
`[EBP+8]` as the destination and `[EBP+0xc]` as the source and ends in
`RET 0xc` at `0x4135f5`, so it cleans the three words
(bnclient.md line 185 describes the same call with a size of 0x100).
`XrefsTo 0x51e3b0` on 2026-12-09 lists two calls: `FUN_00521220` at `0x521291`,
the 0x50 AUTH_INFO reply handler (battlenet.md lines 81 and 92), and a site
inside `FUN_00520e50` at `0x520f96`. `XrefsTo 0x881e60` lists this push and one
use in `FUN_0051e6d0`, which pushes the same address to a callback and which
`FUN_0051a9c0` (the 0x06 STARTVERSIONING sender) and `FUN_00521dc0` (the 0x51
AUTH_CHECK sender) call. What the stored string holds is not established from
the image, so the oracle claims the three pushed words, the answer 1 and the
registers, and the copy itself stays hooked.

The callee is hooked, so the observables of a case are the call the hook saw
(address, the answer the stub gives, the `ESP` delta from the entry, the
destination, the source and the size), the six registers besides those, the
0x20 bytes at `0x881e60` (untouched, the copy being hooked), the three source
buffers and a scratch buffer that stay put, the 0x40 bytes below and at the entry
`ESP` (the three pushed words and the `CALL` return word), and the `ESP` the
`RET` leaves.

The 12 fixed cases walk twelve register sets with their own seeds; the random
cases draw any registers and seed. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only: d2d
has no counterpart of this store (not compared).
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

FUNC = 0x51E3B0
NAME = "bounded_string_store"
CALL_COPY = 0x4135D0                  # FUN_004135d0, the bounded string copy
DESTINATION = 0x881E60                # the global the copy writes
SIZE = 0x104                          # the bound the block pushes
RETURN_SITE = FUNC + 0x10             # the instruction after the CALL
COPY_ANSWER = 0x5A5A5A5A              # the word the hooked copy answers with
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("68040100005168601e8800e81052efffb801000000c3")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SPAN = 0x20                           # the bytes at DESTINATION the case reads back
OBJECT = 0x40                         # one source buffer
OBJECTS = 3
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # the return word only: the block takes no argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index, source):
    """The registers the case brings in, apart from the source in ECX."""
    return {"eax": (source ^ 0x5A5A5A5A ^ index) & MASK,
            "ebx": 0x0C000000 + index, "edx": 0x60000000 + index,
            "esi": (source ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve register sets, each with its own seed."""
    return [(0, registers_of(index, 0), index + 5) for index in range(12)]


def random_case(rng):
    """A random register set and seed."""
    index = rng.getrandbits(8)
    return (index, registers_of(index, 0), rng.getrandbits(8))


def resolve(rig, raw):
    """Point the case at one of the source buffers, in ECX."""
    (index, registers, seed) = raw
    return (rig.object_of(seed), dict(registers), seed)


def events_of(source, mutation=None):
    """The call the hook should see."""
    record = (CALL_COPY, COPY_ANSWER, -16, DESTINATION, source, SIZE)
    if mutation == "event_not_recorded":
        return ()
    if mutation == "event_esp_delta_off_by_four":
        record = (CALL_COPY, COPY_ANSWER, -20, DESTINATION, source, SIZE)
    elif mutation == "event_esp_delta_zero":
        record = (CALL_COPY, COPY_ANSWER, 0, DESTINATION, source, SIZE)
    elif mutation == "event_size_off_by_one":
        record = (CALL_COPY, COPY_ANSWER, -16, DESTINATION, source, SIZE - 1)
    elif mutation == "event_size_is_0x100":
        record = (CALL_COPY, COPY_ANSWER, -16, DESTINATION, source, 0x100)
    elif mutation == "event_destination_is_zero":
        record = (CALL_COPY, COPY_ANSWER, -16, 0, source, SIZE)
    elif mutation == "event_source_missing":
        record = (CALL_COPY, COPY_ANSWER, -16, DESTINATION, 0, SIZE)
    elif mutation == "event_words_swapped":
        record = (CALL_COPY, COPY_ANSWER, -16, source, DESTINATION, SIZE)
    return (record,)


def model(case, mutation=None):
    (source, registers, seed) = case
    kept = dict(registers)
    kept["ecx"] = source
    kept["eax"] = 1
    if mutation == "answer_is_zero":
        kept["eax"] = 0
    elif mutation == "answer_is_incoming":
        kept["eax"] = registers["eax"]
    elif mutation == "ecx_clobbered":
        kept["ecx"] = 0
    elif mutation == "edx_not_kept":
        kept["edx"] = 0
    elif mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_kept":
        kept["ebp"] = 0

    span = pattern(SPAN, seed)
    if mutation == "destination_written":
        span = span[:4] + b"\x00\x00\x00\x00" + span[8:]

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 16:WINDOW - 12] = dword(RETURN_SITE)     # the CALL return word
    below[WINDOW - 12:WINDOW - 8] = dword(DESTINATION)      # the last push, first argument
    below[WINDOW - 8:WINDOW - 4] = dword(source)
    below[WINDOW - 4:WINDOW] = dword(SIZE)
    if mutation == "below_size_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_words_swapped":
        below[WINDOW - 12:WINDOW - 4] = dword(source) + dword(DESTINATION)
    elif mutation == "below_return_missing":
        below[WINDOW - 16:WINDOW - 12] = pattern(WINDOW, seed)[WINDOW - 16:WINDOW - 12]

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)          # the return word the CALL left
    if mutation == "above_caller_written":
        above[0:4] = dword(source)

    objects = b"".join(pattern(OBJECT, (seed + 3 + index) & 0x7F) for index in range(OBJECTS))
    if mutation == "source_written":
        objects = objects[:8] + b"\x00" + objects[9:]

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 4                  # the RET pops the return word
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events_of(source, mutation), "span": bytes(span),
              "below": bytes(below), "above": bytes(above), "objects": objects,
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "span", "below", "above", "objects", "scratch", "esp") + REGISTERS

MUTATIONS = ("answer_is_zero", "answer_is_incoming", "ecx_clobbered",
             "edx_not_kept", "ebx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_kept", "event_not_recorded", "event_esp_delta_off_by_four",
             "event_esp_delta_zero", "event_size_off_by_one",
             "event_size_is_0x100", "event_destination_is_zero",
             "event_source_missing", "event_words_swapped",
             "destination_written", "below_size_missing", "below_words_swapped",
             "below_return_missing", "above_caller_written", "source_written",
             "heap_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("span", "below", "above", "objects", "scratch"):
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
    the source buffer."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.events = ()
        machine.hook(CALL_COPY, self.on_call, 3)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the source buffer a case points ECX at."""
        return self.objects[index % OBJECTS]

    def on_call(self, _emu_obj):
        """FUN_004135d0: record the three words at the entry and answer a
        fixed word, which the block drops."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((CALL_COPY, COPY_ANSWER, esp - ENTRY_ESP,
                         self.machine.r32(esp + 4), self.machine.r32(esp + 8),
                         self.machine.r32(esp + 0xC)),)
        return COPY_ANSWER

    def run(self, case):
        """(source, registers, seed): set the state, call the block with the
        source in ECX, and return what it did and left behind."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        (source, registers, seed) = case
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        mu.mem_write(DESTINATION - 8, pattern(SPAN, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, limit=CALL_LIMIT, ecx=source, regs=dict(registers))
        esp = mu.reg_read(UC_X86_REG_ESP)
        result = {"events": self.events,
                  "span": bytes(mu.mem_read(DESTINATION - 8, SPAN)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                  "objects": b"".join(bytes(mu.mem_read(a, OBJECT)) for a in self.objects),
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
    cases = [resolve(rig, raw) for raw in fixed_cases()]
    cases.extend(resolve(rig, random_case(rng))
                 for _ in range(max(0, count - len(cases))))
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
