# SPDX-License-Identifier: GPL-3.0-or-later
"""The guarded flag setter of game.exe 1.14d, against a model from its
disassembly.

Run: cd tools/emu && .venv/bin/python guarded_flag_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc680

`FUN_006bc680` (21 bytes, 0x6bc680..0x6bc695) takes one stack word and calls
`FUN_006bc2c0` with it in `ESI` when the word is not null:

    006bc680  PUSH EBP
    006bc681  MOV EBP,ESP
    006bc683  PUSH ESI
    006bc684  MOV ESI,dword ptr [EBP + 0x8]   ; the stack argument
    006bc687  TEST ESI,ESI
    006bc689  JZ 0x006bc690
    006bc68b  CALL 0x006bc2c0
    006bc690  POP ESI
    006bc691  POP EBP
    006bc692  RET 0x4

The `JZ` jumps over the `CALL`, so the null word reaches the `POP ESI` directly.
`CALL 0x006bc2c0` passes no word: the callee reads its argument from `ESI`, and
it ends in a bare `RET` at `0x6bc305`, so the wrapper keeps its own `RET 0x4` and
leaves `ESP` four bytes above where the argument sat. The callee does not answer
anything the wrapper reads: no `MOV EAX` follows the `CALL`, so `EAX` keeps
whatever the callee left. `XrefsTo 0x6bc680` on 2026-12-09 lists one
`UNCONDITIONAL_CALL`, at `0x44a0e7` in `FUN_0044a070`, and
`build/gaps/functions.tsv` row `006bc680` reads 21 bytes and module `SRC`.

The callee is worth one paragraph because the wrapper forwards to it and the
oracle hooks it. `FUN_006bc2c0` (70 bytes, 0x6bc2c0..0x6bc306) reloads `[ESI +
0x110]`, answers when that or `[EAX + 0x24]` is null, otherwise enters the
critical section at `[EAX + 0xc]` through the import word `0x6cc218`, stores 1
at `[ESI + 0x124]`, reloads `[ESI + 0x110]`, stores 1 at `[EAX + 0x2c]` and
leaves the same section through `0x6cc214`. The two words are the
`EnterCriticalSection` and `LeaveCriticalSection` slots that
`tools/emu/sprite_cache_small.py` already names. This oracle claims the guard,
the forwarded `ESI`, the registers and the stack; what the two flags mean stays
open.

The callee is hooked, so the observables of a case are the calls the hook saw
(address, the answer it was told to give, the `ESP` delta from the entry, `ESI`
and the four registers the wrapper does not touch), the registers the wrapper
leaves, the object buffers that stay put, the 0x40 bytes below and at the entry
`ESP` (the pushed `EBP`, the pushed `ESI` and the `CALL` return word), a heap
buffer and the `ESP` the `RET 0x4` leaves.

The fixed cases walk twelve combinations of the null word, the incoming `ESI`
and the callee answer; the random cases draw any dwords. `--mutation-check`
plants one defect at a time in the model and requires each of them to be caught.
Checks game.exe only: d2d has no counterpart of this wrapper (not compared).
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

FUNC = 0x006BC680
NAME = "guarded_flag_set"
CALL_TARGET = 0x006BC2C0              # FUN_006bc2c0, the callee the wrapper reaches
RETURN_WORD = FUNC + 0x10             # the instruction after the CALL, 0x6bc690
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec568b750885f67405e830fcffff5e5dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
OBJECT = 0x20
OBJECTS = 2
SCRATCH = 0x80
CALL_LIMIT = 100_000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8               # the return word and the one stack argument
ESP_AFTER_RET = ENTRY_ESP + 8         # RET 0x4 pops the argument word
EVENT_DELTA = -12                     # PUSH EBP, PUSH ESI, then the CALL word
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


def registers_of(index, word, incoming_edx):
    """The registers the case brings in, apart from the stack argument."""
    return {"eax": (word ^ 0x5A5A5A5A ^ index) & MASK,
            "ebx": (incoming_edx ^ 0x0B0B0B0B) & MASK,
            "ecx": 0,
            "edx": incoming_edx,
            "esi": (incoming_edx ^ 0x3C3C3C3C ^ index) & MASK,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twelve combinations of the null word, the incoming ESI and the answer."""
    cases = []
    for index in range(len(WORDS)):
        word = WORDS[index]
        incoming_edx = WORDS[(index + 7) % len(WORDS)]
        answer = ANSWERS[index]
        null = index % 4 == 3         # three of the twelve bring a null word
        cases.append((null, word, incoming_edx, answer,
                      registers_of(index, word, incoming_edx), index + 5))
    return cases


def random_case(rng):
    """A random word, incoming ESI and answer."""
    null = rng.randrange(4) == 3
    word = rng.getrandbits(32)
    incoming_edx = rng.getrandbits(32)
    answer = rng.getrandbits(32)
    return (null, word, incoming_edx, answer,
            registers_of(rng.getrandbits(8), word, incoming_edx),
            rng.getrandbits(8))


def resolve(rig, raw):
    """Point a non-null case at one of the object buffers; the word it picks is
    the word the call pushes."""
    (null, _word, incoming_edx, answer, registers, seed) = raw
    value = 0 if null else rig.object_of(seed)
    return (value, incoming_edx, answer, dict(registers), seed)


def events_of(case, mutation=None):
    """The calls the hook should see, empty on the null branch. Each record is
    the callee, the answer, the ESP delta, ESI and the six registers the wrapper
    leaves alone before the CALL, EBP being the frame."""
    (value, _edx, answer, registers, _seed) = case
    if value == 0:
        if mutation == "event_null_branch_calls":
            return ((CALL_TARGET, answer, EVENT_DELTA, 0, registers["eax"],
                     registers["ebx"], registers["ecx"], registers["edx"],
                     registers["edi"], ENTRY_ESP - 4),)
        return ()
    if mutation == "event_not_recorded":
        return ()
    record = [CALL_TARGET, answer, EVENT_DELTA, value, registers["eax"],
              registers["ebx"], registers["ecx"], registers["edx"],
              registers["edi"], ENTRY_ESP - 4]
    if mutation == "event_esi_is_zero":
        record[3] = 0
    elif mutation == "event_esi_is_incoming":
        record[3] = registers["esi"]
    elif mutation == "event_esp_delta_zero":
        record[2] = 0
    elif mutation == "event_esp_delta_off_by_four":
        record[2] = EVENT_DELTA - 4
    elif mutation == "event_answer_is_zero":
        record[1] = 0
    elif mutation == "event_ebp_is_incoming":
        record[9] = registers["ebp"]
    return (tuple(record),)


def model(case, mutation=None):
    (value, incoming_edx, answer, registers, seed) = case
    kept = dict(registers)
    incoming_esi = registers["esi"]
    if value != 0:
        kept["eax"] = 0 if mutation == "eax_is_zero" else answer
        if mutation == "eax_is_argument":
            kept["eax"] = value
        if mutation == "eax_is_incoming":
            kept["eax"] = registers["eax"]
    if mutation == "ebp_not_restored":
        kept["ebp"] = 0
    elif mutation == "ebp_is_frame":
        kept["ebp"] = ENTRY_ESP - 4
    elif mutation == "esi_clobbered":
        kept["esi"] = 0
    elif mutation == "ebx_clobbered":
        kept["ebx"] = 0
    elif mutation == "ecx_clobbered":
        kept["ecx"] = registers["eax"]      # the case brings ECX in as 0
    elif mutation == "edx_clobbered":
        kept["edx"] = 0
    elif mutation == "edi_clobbered":
        kept["edi"] = 0

    objects = b"".join(pattern(OBJECT, (seed + 3 + index) & 0x7F)
                       for index in range(OBJECTS))
    if mutation == "object_written":
        objects = objects[:8] + dword(value) + objects[12:]

    below = bytearray(pattern(WINDOW, seed))
    below[WINDOW - 4:WINDOW] = dword(registers["ebp"])       # the PUSH EBP word
    below[WINDOW - 8:WINDOW - 4] = dword(incoming_esi)       # the PUSH ESI word
    if value != 0:
        below[WINDOW - 12:WINDOW - 8] = dword(RETURN_WORD)   # the CALL return word
    if mutation == "below_ebp_not_pushed":
        below[WINDOW - 4:WINDOW] = pattern(WINDOW, seed)[WINDOW - 4:WINDOW]
    elif mutation == "below_esi_not_pushed":
        below[WINDOW - 8:WINDOW - 4] = pattern(WINDOW, seed)[WINDOW - 8:WINDOW - 4]
    elif mutation == "below_return_missing":
        below[WINDOW - 12:WINDOW - 8] = pattern(WINDOW, seed)[WINDOW - 12:WINDOW - 8]
    elif mutation == "below_order_swapped":
        below[WINDOW - 8:WINDOW - 4] = dword(registers["ebp"])
        below[WINDOW - 4:WINDOW] = dword(incoming_esi)
    elif mutation == "below_null_branch_pushes":
        below[WINDOW - 12:WINDOW - 4] = dword(RETURN_WORD)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(value)
    if mutation == "above_argument_missing":
        above[4:8] = dword(0)
    elif mutation == "above_caller_written":
        above[8:12] = dword(value)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events_of(case, mutation),
              "objects": objects, "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "objects", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_null_branch_calls", "event_esi_is_zero",
             "event_esi_is_incoming", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_answer_is_zero",
             "eax_is_zero", "eax_is_argument", "eax_is_incoming",
             "ebp_not_restored", "ebp_is_frame", "esi_clobbered",
             "ebx_clobbered", "ecx_clobbered", "edx_clobbered", "edi_clobbered",
             "object_written", "below_ebp_not_pushed", "below_esi_not_pushed",
             "below_return_missing", "below_order_swapped",
             "event_ebp_is_incoming", "below_null_branch_pushes",
             "above_argument_missing",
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
    """One emulator; each case re-rolls the word, the registers and the
    sentinels around them."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALL_TARGET, lambda _emu_obj: self.on_call(), 0)
        self.objects = [machine.alloc(OBJECT) for _ in range(OBJECTS)]
        self.scratch = machine.alloc(SCRATCH)

    def object_of(self, index):
        """The address of the object buffer a case forwards."""
        return self.objects[index % OBJECTS]

    def on_call(self):
        """FUN_006bc2c0: record the entry and answer the word the case chose."""
        mu = self.machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        (_value, _edx, answer, _registers, _seed) = self.current
        self.events += ((CALL_TARGET, answer, esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EDI), mu.reg_read(UC_X86_REG_EBP)),)
        return answer

    def run(self, case):
        """Set the state, call the function with the one argument on the stack,
        and return what it did and left behind."""
        (value, incoming_edx, answer, registers, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.current = case
        for index, address in enumerate(self.objects):
            mu.mem_write(address, pattern(OBJECT, (seed + 3 + index) & 0x7F))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, value, limit=CALL_LIMIT, regs=dict(registers))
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()