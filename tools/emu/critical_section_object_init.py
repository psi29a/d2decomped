# SPDX-License-Identifier: GPL-3.0-or-later
"""The critical-section object init of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python critical_section_object_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006c1f60

`FUN_006c1f60` (21 bytes, 0x6c1f60..0x6c1f75) is a thiscall that takes the
object in `ECX`, zeroes three dwords of it and initializes the critical section
at `+4`:

    006c1f60  XOR EAX,EAX
    006c1f62  MOV dword ptr [ECX + 0x1c],EAX
    006c1f65  MOV dword ptr [ECX + 0x20],EAX
    006c1f68  MOV dword ptr [ECX],EAX
    006c1f6a  ADD ECX,0x4
    006c1f6d  PUSH ECX
    006c1f6e  CALL dword ptr [0x006cc210]
    006c1f74  RET

`0x006cc210` is the `InitializeCriticalSection` slot of the PE import directory
(`tools/emu/critical_section_object_init.py` reads it with `pefile`, the same way
`tools/emu/emu.py` fills `Emu.slots`). The slot sits between the
`DeleteCriticalSection` slot `0x006cc1fc` and the `LeaveCriticalSection` slot
`0x006cc214` that `tools/emu/sprite_cache_small.py` names, and
`w_InitializeCriticalSection` in `emu.py` returns `(0, 1)`: the callee takes the
one word and pops it, which is why the wrapper has no `ADD ESP` and ends in a
bare `RET`. `build/gaps/functions.tsv` row `006c1f60` reads 21 bytes with no
module, and `XrefsTo 0x6c1f60` on 2026-12-09 lists one `UNCONDITIONAL_CALL`, at
`0x6bc759` in `FUN_006bc6a0`, a 218 byte function `game-functions.tsv` places in
`Src/D2QSSocket.cpp`.

The oracle answers the import with a sentinel and records what it was entered
with, so the observables of a case are the calls the handler saw (the pointer it
was given, the `ESP` delta from the entry, `ECX` and `EAX`), the registers the
function leaves, the object buffer, the 0x40 bytes below and at the entry `ESP`
(the pushed pointer and the `CALL` return word), a heap buffer and the `ESP` the
`RET` leaves.

The fixed cases walk twelve combinations of the incoming registers and the
import answer; the random cases draw any dwords. `--mutation-check` plants one
defect at a time in the model and requires each of them to be caught. Checks
game.exe only: d2d has no counterpart of this init (not compared).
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

FUNC = 0x006C1F60
NAME = "critical_section_object_init"
INIT_CS_IMPORT = 0x006CC210           # the InitializeCriticalSection slot
RETURN_WORD = FUNC + 0x14             # the instruction after the CALL, 0x6c1f74
ZEROED = (0x00, 0x1C, 0x20)           # the three dwords the XOR fills
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("33c089411c894120890183c10451ff1510c26c00c3")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 0x40
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4               # the return word, no stack argument
ESP_AFTER_RET = ENTRY_ESP + 4         # the import pops its word, the RET the return word
EVENT_DELTA = -8                      # PUSH ECX, then the CALL word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
WORDS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
         0x00400000, 0x12345678, 0x55555555, 0x00000002, 0x0C0C0C0C,
         0x6B6B6B6B, 0x33333333)
ANSWERS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x00000007, 0x7FFFFFFF,
           0x80000000, 0x00000408, 0x12345678, 0xDEADBEEF, 0x00000055,
           0x6B6B6B6B, 0x0F0F0F0F)


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def registers_of(index, word):
    """The registers the case brings in, apart from the object in ECX."""
    return {"eax": (word ^ 0x5A5A5A5A ^ index) & MASK,
            "ebx": (word ^ 0x0B0B0B0B) & MASK,
            "edx": (word ^ 0x2B2B2B2B ^ index) & MASK,
            "esi": (word ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve combinations of the incoming registers and the import answer."""
    return [(registers_of(index, WORDS[index]), ANSWERS[index], index + 5)
            for index in range(len(WORDS))]


def random_case(rng):
    """A random register set and import answer."""
    word = rng.getrandbits(32)
    return (registers_of(rng.getrandbits(8), word), rng.getrandbits(32),
            rng.getrandbits(8))


def resolve(rig, raw):
    """Point the case at one of the object buffers, in ECX."""
    (registers, answer, seed) = raw
    return (rig.object_of(seed), answer, dict(registers), seed)


def events_of(object_address, registers, mutation=None):
    """The calls the handler should see. Each record is the pointer, the ESP
    delta, ECX and EAX at the import's entry."""
    if mutation == "event_not_recorded":
        return ()
    record = [object_address + 4, EVENT_DELTA, object_address + 4, 0]
    if mutation == "event_pointer_is_object":
        record[0] = object_address
    elif mutation == "event_pointer_is_zero":
        record[0] = 0
    elif mutation == "event_esp_delta_zero":
        record[1] = 0
    elif mutation == "event_esp_delta_off_by_four":
        record[1] = EVENT_DELTA - 4
    elif mutation == "event_ecx_not_incremented":
        record[2] = object_address
    elif mutation == "event_eax_is_incoming":
        record[3] = registers["eax"]
    return (tuple(record),)


def model(case, mutation=None):
    (object_address, answer, registers, seed) = case
    kept = dict(registers)
    kept["ecx"] = 0 if mutation == "ecx_is_object" else object_address + 4
    kept["eax"] = 0 if mutation == "eax_is_zero" else answer
    if mutation == "eax_is_incoming":
        kept["eax"] = registers["eax"]
    if mutation == "ebx_clobbered":
        kept["ebx"] = 0
    elif mutation == "edx_clobbered":
        kept["edx"] = 0
    elif mutation == "esi_clobbered":
        kept["esi"] = 0
    elif mutation == "edi_clobbered":
        kept["edi"] = 0
    elif mutation == "ebp_clobbered":
        kept["ebp"] = 0

    block = bytearray(pattern(OBJECT, seed))
    for offset in ZEROED:
        block[offset:offset + 4] = dword(0)
    if mutation == "object_first_word_missing":
        block[0:4] = pattern(OBJECT, seed)[0:4]
    elif mutation == "object_1c_missing":
        block[0x1C:0x20] = pattern(OBJECT, seed)[0x1C:0x20]
    elif mutation == "object_20_missing":
        block[0x20:0x24] = pattern(OBJECT, seed)[0x20:0x24]
    elif mutation == "object_extra_word_zeroed":
        block[0x24:0x28] = dword(0)
    elif mutation == "object_order_swapped":
        block[0x1C:0x20] = dword(0x51515151)

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(object_address + 4)      # the PUSH ECX word
    below[WINDOW - 8:WINDOW - 4] = dword(RETURN_WORD)         # the CALL return word
    if mutation == "below_push_missing":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_return_missing":
        below[WINDOW - 8:WINDOW - 4] = pattern(WINDOW, seed)[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_order_swapped":
        below[WINDOW - 8:WINDOW - 4] = dword(object_address + 4)
        below[WINDOW - 4:WINDOW] = dword(RETURN_WORD)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[4:8] = dword(object_address)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events_of(object_address, registers, mutation),
              "object": bytes(block), "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "object", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_pointer_is_object",
             "event_pointer_is_zero", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_ecx_not_incremented",
             "event_eax_is_incoming", "eax_is_zero", "eax_is_incoming",
             "ecx_is_object", "ebx_clobbered", "edx_clobbered", "esi_clobbered",
             "edi_clobbered", "ebp_clobbered", "object_first_word_missing",
             "object_1c_missing", "object_20_missing", "object_extra_word_zeroed",
             "object_order_swapped", "below_push_missing", "below_return_missing",
             "below_order_swapped", "above_caller_written", "heap_written",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("object", "below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the object, the registers and the
    sentinel the import answers with."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        slot = machine.r32(INIT_CS_IMPORT)
        machine.slots[slot] = ("InitializeCriticalSection", self.on_init)
        self.object = machine.alloc(OBJECT)
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points ECX at."""
        return self.object

    def on_init(self, _emu_obj):
        """InitializeCriticalSection: record the entry and answer the case's word."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        (_object_address, answer, _registers, _seed) = self.current
        self.events += ((self.machine.r32(esp + 4), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EAX)),)
        return answer, 1

    def run(self, case):
        """Set the state, call the function with the object in ECX, and return
        what it did and left behind."""
        (object_address, answer, registers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        mu.mem_write(object_address, pattern(OBJECT, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, ecx=object_address, limit=CALL_LIMIT, regs=dict(registers))
        result = {"events": self.events,
                  "object": bytes(mu.mem_read(object_address, OBJECT)),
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
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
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