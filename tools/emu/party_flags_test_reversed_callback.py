# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00535b50 of game.exe 1.14d, a callback that sets the first dword of its
record when the party flags test with the record's second dword as the other
unit is nonzero, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python party_flags_test_reversed_callback.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00535b50

`FUN_00535b50` is 34 bytes. `DumpBytes 0x535b50 0x535b74 34` on 2026-12-10:

    00535b50: 55 8b ec 56 8b 75 08 8b ca 8b 56 04 6a 08 e8 9d 57 02 00 85 c0 74
    00535b66: 06 c7 06 01 00 00 00 5e 5d c2 04 00 cc cc

    00535b50  PUSH EBP
    00535b51  MOV EBP,ESP
    00535b53  PUSH ESI
    00535b54  MOV ESI,dword ptr [EBP + 0x8]     ; the record
    00535b57  MOV ECX,EDX
    00535b59  MOV EDX,dword ptr [ESI + 0x4]
    00535b5c  PUSH 0x8
    00535b5e  CALL 0x0055b300                   ; player_relation_flags_test
    00535b63  TEST EAX,EAX
    00535b65  JZ 0x00535b6d
    00535b67  MOV dword ptr [ESI],0x1
    00535b6d  POP ESI
    00535b6e  POP EBP
    00535b6f  RET 0x4

So a function of one stack word that its `RET 0x4` removes — the record is the
callee's to pop — and the same callee as
`FUN_00535af0` (`party_flags_test_callback`): `player_relation_flags_test`
(party.md: `self ECX, other EDX, mask stack`, returning `node->flags & mask` or
0; mask 8 is the hostile bit). The two callbacks differ in which side of the
test each one puts where. Here `ECX` is the `EDX` this one was entered with and
`EDX` is the record's second dword, so the incoming unit is the `self` and the
record holds the `other`; `FUN_00535af0` loads `ECX` from the record instead.
`ECX` and `EDX` are both loaded before the call and neither is put back, so the
callee is entered with, and returns with, those two values. On a nonzero answer
the record's first dword becomes 1.

It is reached as a callback: `XrefsTo 0x535b50` on 2026-12-10 lists one data
reference, `00535ba4` inside `FUN_00535b80`, where `MOV EDX,0x535b50` loads its
address before `CALL 0x005538d0`. That function checks two of its own arguments
are nonzero and that the second one's first dword is 0, then builds a two-dword
record whose first dword is 0 and whose second is that second argument, and
passes a pointer to it as the stack word.

The oracle hooks `FUN_0055b300` and picks its answer per case, so both the zero
and the nonzero path run. What the test itself computes is out of scope here
(party.md and tools/emu/player_relations.py cover it).

Observables: the record of the hooked callee, the answer, the registers at the
return, the 0x10 bytes of the record and the stack windows under and above the
entry `ESP`. `--mutation-check` plants one defect at a time in the model: the
store (`flag_not_written`, `flag_written_when_zero`, `flag_offset_is_four`,
`flag_value_is_not_one`), the operands (`record_read_offset`, `ecx_is_record`,
`ecx_is_record_word`, `edx_is_incoming`, `edx_is_zero`), the record
(`event_not_recorded`, `event_esp_delta_zero`, `event_return_word_zero`,
`event_mask_zero`), the answer and the registers (`eax_is_zero`,
`esi_not_restored`, `ebp_not_restored`, `ebx_clobbered`, `edi_clobbered`,
`record_window_written`), the stack (`below_written`, `above_written`,
`pushed_words_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this callback (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x00535B50
NAME = "party_flags_test_reversed_callback"
CALLEE = 0x0055B300                        # player_relation_flags_test
MASK = 0x8                                  # the hostile bit (party.md)
RETURN_SITE = 0x00535B63                   # the word the CALL pushes
RECORD = emu.HEAP + 0xA000                 # the record the stack word points at
RECORD_WINDOW = 0x10
STOCK = ((FUNC, "558bec568b75088bca8b56046a08e89d57020085c07406c70601000000"
                 "5e5dc20400", "body"),
         (FUNC + 34, "cccc", "padding"))
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                    # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8              # RET 0x4
EVENT_DELTA = -16                          # two saves, the mask, the word
INITIAL = 0x33330000                       # what the record's first dword holds
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with; the record is the stack word and
    the rest one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def record_of(seed, answer):
    """The 0x10 bytes of the record as they go in."""
    block = bytearray(pattern(RECORD_WINDOW, seed))
    block[0:4] = dword(INITIAL + (seed & 0xFFFF))
    block[4:8] = dword(0x44550000 + (seed & 0xFFFF))
    return bytes(block)


def record_after(seed, answer, mutation):
    """The record after the run: the first dword 1 when the answer is nonzero."""
    block = bytearray(record_of(seed, answer))
    if answer or mutation == "flag_written_when_zero":
        at = 4 if mutation == "flag_offset_is_four" else 0
        value = 0 if mutation == "flag_value_is_not_one" else 1
        block[at:at + 4] = dword(value)
    if mutation == "flag_not_written":
        block = bytearray(record_of(seed, answer))
    if mutation == "record_window_written":
        block = bytearray(pattern(RECORD_WINDOW, seed))
    return bytes(block)


def self_of(seed, mutation):
    """What the thunk hands the callee in ECX: the EDX it came in with."""
    if mutation == "ecx_is_record":
        return RECORD
    if mutation == "ecx_is_record_word":
        return int.from_bytes(record_of(seed, 0)[4:8], "little")
    return incoming_of(seed)["edx"]


def other_of(seed, mutation):
    """What the thunk hands the callee in EDX: the record's second dword."""
    if mutation == "edx_is_zero":
        return 0
    if mutation == "edx_is_incoming":
        return incoming_of(seed)["edx"]
    at = 8 if mutation == "record_read_offset" else 4
    return int.from_bytes(record_of(seed, 0)[at:at + 4], "little")


def fixed_cases():
    """(seed, answer): five entry states, one of them a zero answer."""
    return ((0, 0), (1, MASK), (2, 1), (3, 0xFFFFFFFF), (4, 0x80000000))


def random_case(rng):
    """A seed and an answer of its own."""
    return (rng.getrandbits(24), rng.getrandbits(32))


def event_of(seed, answer, mutation):
    """The record of the hooked callee, from the case inputs alone."""
    site, delta, mask = RETURN_SITE, EVENT_DELTA, MASK
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_word_zero":
        site = 0
    if mutation == "event_mask_zero":
        mask = 0
    return (site, delta, mask, self_of(seed, mutation), other_of(seed, mutation),
            answer, RECORD, ENTRY_ESP - 4)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    test the flags with the incoming unit as self and the record's second dword
    as other, and set the record's first dword on a hit."""
    (seed, answer) = case
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    registers["eax"] = 0 if mutation == "eax_is_zero" else answer
    # MOV ECX,EDX and MOV EDX,[ESI+4] are both left in place: the callee is
    # entered with them and they survive the call.
    registers["ecx"] = self_of(seed, mutation)
    registers["edx"] = other_of(seed, mutation)
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    for name in ("ebx", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    events = ()
    if mutation != "event_not_recorded":
        events = (event_of(seed, answer, mutation),)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[16:20] = dword(RETURN_SITE)
    below[20:24] = dword(MASK)
    below[24:28] = dword(incoming["esi"])
    below[28:32] = dword(incoming["ebp"])
    if mutation == "pushed_words_missing":
        below = bytearray(pattern(STACK_WINDOW, seed))
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(RECORD)
             + pattern(STACK_WINDOW, seed)[8:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"event": events, "esp": esp, "record": record_after(seed, answer, mutation),
            "below": below, "above": above, **registers}


OBSERVABLES = ("event", "esp", "record", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("flag_not_written", "flag_written_when_zero", "flag_offset_is_four",
             "flag_value_is_not_one", "record_read_offset", "ecx_is_record",
             "ecx_is_record_word", "edx_is_incoming", "edx_is_zero",
             "event_not_recorded", "event_esp_delta_zero",
             "event_return_word_zero", "event_mask_zero", "eax_is_zero",
             "esi_not_restored", "ebp_not_restored", "ebx_clobbered",
             "edi_clobbered", "record_window_written", "below_written",
             "above_written", "pushed_words_missing", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "record"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the flags test hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_test, 1)
        self.answer = 0
        self.events = ()

    def on_test(self, machine):
        """The hooked test: record how it is entered with, then answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP, machine.r32(esp + 4),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         self.answer, mu.reg_read(UC_X86_REG_ESI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(seed, answer): run the thunk and read back what it left."""
        (seed, answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.answer = answer
        self.events = ()
        mu.mem_write(RECORD, record_of(seed, answer))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, RECORD, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"event": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "record": bytes(mu.mem_read(RECORD, RECORD_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    ran = max(args.count, fixed)              # check() always runs the fixed cases
    print(f"ok: {ran} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())