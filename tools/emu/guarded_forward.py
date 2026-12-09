# SPDX-License-Identifier: GPL-3.0-or-later
"""The guarded forward of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python guarded_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051df90

`FUN_0051df90` (35 bytes, 0x51df90..0x51dfb2) is a thiscall with two stack
arguments and `RET 0x8`. It answers 0 when `ECX` is null and otherwise forwards
two words to `FUN_00522ae0` and answers 1:

    0051df90  PUSH EBP
    0051df91  MOV EBP,ESP
    0051df93  TEST ECX,ECX
    0051df95  JNZ 0x0051df9d
    0051df97  XOR EAX,EAX              ; the null answer
    0051df99  POP EBP
    0051df9a  RET 0x8
    0051df9d  MOV EAX,dword ptr [EBP + 0xc]   ; the second argument
    0051dfa0  PUSH EAX
    0051dfa1  PUSH EDX                   ; the incoming EDX
    0051dfa2  MOV EDX,dword ptr [EBP + 0x8]   ; the first argument
    0051dfa5  CALL 0x00522ae0
    0051dfaa  MOV EAX,0x1               ; the answer, whatever the callee gave
    0051dfaf  POP EBP
    0051dfb0  RET 0x8

There is no `ADD ESP` after the `CALL` and the function ends in `RET 0x8`, so the
callee cleans the two words it is given; `FUN_00522ae0` does, `RET 0x8` at
`0x522ba7`. At the hooked entry of the callee `ECX` still holds the object,
`EDX` holds the first argument, `[ESP + 4]` is the incoming `EDX` and
`[ESP + 8]` the second argument, in that push order. `XrefsTo 0x51df90` on
2026-12-09 lists no reference, code or data, and neither this function nor
`FUN_00522ae0` has a names.tsv row, so the oracle claims the null branch, the two
forwarded words, the registers and the answer 1, and nothing about what the words
carry.

The callee is hooked, so the observables of a case are the calls the hook saw
(address, answer it was told to give, `ESP` delta from the entry, `ECX`, `EDX`
and the two stack words), the three registers besides those, the object buffers
that stay put, the 0x40 bytes below and at the entry `ESP` (the pushed `EBP`,
the two argument words and the pushed pair), a heap buffer and the `ESP` the
`RET 0x8` leaves.

The fixed cases walk twelve combinations of the null object, the two arguments,
the incoming `EDX` and the callee answer; the random cases draw any dwords.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught. Checks game.exe only: d2d has no counterpart of this forward
(not compared).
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

FUNC = 0x51DF90
NAME = "guarded_forward"
CALL_TARGET = 0x522AE0                # FUN_00522ae0, the callee the forward reaches
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec85c9750633c05dc208008b450c50528b5508e8364b0000b8010000005dc20800")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 0x20
OBJECTS = 3
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 12              # the return word and the two stack arguments
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ARGUMENTS = (0x00000000, 0x00000001, 0xFFFFFFFF, 0x80000000, 0x7FFFFFFF,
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


def registers_of(index, first, second, incoming_edx):
    """The registers the case brings in, apart from the object in ECX."""
    return {"eax": (first ^ 0x5A5A5A5A ^ index) & MASK,
            "ebx": (second ^ 0x0B0B0B0B) & MASK,
            "edx": incoming_edx,
            "esi": (incoming_edx ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve combinations of the null object, the arguments and the answer."""
    cases = []
    for index in range(len(ARGUMENTS)):
        first = ARGUMENTS[index]
        second = ARGUMENTS[(index + 5) % len(ARGUMENTS)]
        incoming_edx = ARGUMENTS[(index + 7) % len(ARGUMENTS)]
        answer = ANSWERS[index]
        null = index % 4 == 3         # three of the twelve bring a null object
        cases.append((null, first, second, incoming_edx, answer,
                      registers_of(index, first, second, incoming_edx), index + 5))
    return cases


def random_case(rng):
    """A random object choice, arguments, incoming EDX and answer."""
    null = rng.randrange(4) == 3
    first = rng.getrandbits(32)
    second = rng.getrandbits(32)
    incoming_edx = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    return (null, first, second, incoming_edx, answer,
            registers_of(rng.getrandbits(8), first, second, incoming_edx),
            rng.getrandbits(8))


def resolve(rig, raw):
    """Point a non-null case at one of the object buffers, in ECX."""
    (null, first, second, incoming_edx, answer, registers, seed) = raw
    this = 0 if null else rig.object_of(seed)
    return (this, first, second, incoming_edx, answer, dict(registers), seed)


def events_of(this, first, second, incoming_edx, answer, mutation=None):
    """The calls the hook should see, empty on the null branch."""
    if this == 0:
        return ()
    record = (CALL_TARGET, answer, -16, this, first, incoming_edx, second)
    if mutation == "event_not_recorded":
        return ()
    if mutation == "event_null_branch_calls":
        return ()
    if mutation == "event_esp_delta_off_by_four":
        record = (CALL_TARGET, answer, -20, this, first, incoming_edx, second)
    elif mutation == "event_esp_delta_zero":
        record = (CALL_TARGET, answer, 0, this, first, incoming_edx, second)
    elif mutation == "event_ecx_is_zero":
        record = (CALL_TARGET, answer, -16, 0, first, incoming_edx, second)
    elif mutation == "event_edx_is_incoming":
        record = (CALL_TARGET, answer, -16, this, incoming_edx, incoming_edx, second)
    elif mutation == "event_edx_is_second":
        record = (CALL_TARGET, answer, -16, this, second, incoming_edx, second)
    elif mutation == "event_words_swapped":
        record = (CALL_TARGET, answer, -16, this, first, second, incoming_edx)
    elif mutation == "event_first_word_missing":
        record = (CALL_TARGET, answer, -16, this, first, 0, second)
    elif mutation == "event_second_word_missing":
        record = (CALL_TARGET, answer, -16, this, first, incoming_edx, 0)
    return (record,)


def model(case, mutation=None):
    (this, first, second, incoming_edx, answer, registers, seed) = case
    kept = dict(registers)
    kept["ecx"] = this
    if this == 0:
        kept["eax"] = 1 if mutation == "null_answers_one" else 0
        kept["edx"] = incoming_edx
        if mutation == "edx_not_kept":
            kept["edx"] = 0
    else:
        kept["eax"] = 0 if mutation == "answer_is_zero" else 1
        if mutation == "answer_is_incoming":
            kept["eax"] = incoming_edx
        if mutation == "answer_is_callee_value":
            kept["eax"] = answer
        kept["edx"] = incoming_edx if mutation == "edx_not_set" else first
        if mutation == "edx_clobbered":
            kept["edx"] = 0
    if mutation == "ebx_not_kept":
        kept["ebx"] = 0
    elif mutation == "esi_not_kept":
        kept["esi"] = 0
    elif mutation == "edi_not_kept":
        kept["edi"] = 0
    elif mutation == "ebp_not_restored":
        kept["ebp"] = 0
    elif mutation == "eax_is_incoming":
        kept["eax"] = registers["eax"]

    objects = b"".join(pattern(OBJECT, (seed + 3 + index) & 0x7F)
                       for index in range(OBJECTS))
    if mutation == "object_written":
        objects = objects[:8] + dword(this) + objects[12:]

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(registers["ebp"])       # the PUSH EBP word
    if this != 0:
        below[WINDOW - 12:WINDOW - 8] = dword(incoming_edx)  # the PUSH EDX word
        below[WINDOW - 8:WINDOW - 4] = dword(second)         # the PUSH EAX word
        below[WINDOW - 16:WINDOW - 12] = dword(FUNC + 0x1A)  # the CALL return word
    if mutation == "below_ebp_not_pushed":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_pair_missing":
        below[WINDOW - 12:WINDOW - 8] = pattern(WINDOW, seed)[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_order_swapped":
        below[WINDOW - 12:WINDOW - 8] = dword(second)
    elif mutation == "below_return_missing":
        below[WINDOW - 16:WINDOW - 12] = pattern(WINDOW, seed)[WINDOW - 16:WINDOW - 12]
    elif mutation == "below_null_branch_pushes":
        below[WINDOW - 12:WINDOW - 4] = dword(incoming_edx) + dword(second)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(first)
    above[8:12] = dword(second)
    if mutation == "above_argument_missing":
        above[4:8] = dword(0)
    elif mutation == "above_caller_written":
        above[12:16] = dword(first)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 12               # the RET 0x8 pops the return word and two arguments
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events_of(this, first, second, incoming_edx, answer, mutation),
              "objects": objects, "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "objects", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_null_branch_calls",
             "event_esp_delta_off_by_four", "event_esp_delta_zero",
             "event_ecx_is_zero", "event_edx_is_incoming", "event_edx_is_second",
             "event_words_swapped", "event_first_word_missing",
             "event_second_word_missing", "null_answers_one", "edx_not_kept",
             "answer_is_zero", "answer_is_incoming", "answer_is_callee_value",
             "edx_not_set", "edx_clobbered", "eax_is_incoming", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_restored",
             "object_written", "below_ebp_not_pushed", "below_pair_missing",
             "below_order_swapped", "below_return_missing",
             "below_null_branch_pushes", "above_argument_missing",
             "above_caller_written", "heap_written", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("objects", "below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator; each case re-rolls the object, the words, the registers
    and the sentinels around them."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALL_TARGET, lambda _emu_obj: self.on_call(), 2)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case points ECX at."""
        return self.objects[index % OBJECTS]

    def on_call(self):
        """FUN_00522ae0: record the entry and answer the word the case chose."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        (null, first, second, incoming_edx, answer, registers, seed) = self.current
        self.events += ((CALL_TARGET, answer, esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         self.machine.r32(esp + 4), self.machine.r32(esp + 8)),)
        return answer

    def run(self, case):
        """Set the state, call the function with the object in ECX and the two
        arguments on the stack, and return what it did and left behind."""
        (this, first, second, incoming_edx, answer, registers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, first, second, ecx=this, edx=incoming_edx,
                     limit=CALL_LIMIT, regs=dict(registers))
        result = {"events": self.events,
                  "objects": b"".join(bytes(mu.mem_read(a, OBJECT)) for a in self.objects),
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
        if got["esp"] != ENTRY_ESP + 12:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 12:08x}")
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
