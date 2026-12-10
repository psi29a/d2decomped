# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006bc120 of game.exe 1.14d, a null-guarded forward to the sub-object at
+0x170, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python member_170_call_guarded.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc120

`FUN_006bc120` is 36 bytes. `DumpBytes 0x6bc120 0x6bc144 36` on 2026-12-10:

    006bc120: 55 8b ec 8b 45 08 85 c0 75 04 5d c2 0c 00 8b 4d 10 8b 55 0c 51 8d
    006bc130: 88 70 01 00 00 e8 50 5f 00 00 5d c2 0c 00

    006bc120  PUSH EBP
    006bc121  MOV EBP,ESP
    006bc123  MOV EAX,dword ptr [EBP + 0x8]
    006bc126  TEST EAX,EAX
    006bc128  JNZ 0x006bc12e
    006bc12a  POP EBP
    006bc12b  RET 0xc
    006bc12e  MOV ECX,dword ptr [EBP + 0x10]
    006bc131  MOV EDX,dword ptr [EBP + 0xc]
    006bc134  PUSH ECX
    006bc135  LEA ECX,[EAX + 0x170]
    006bc13b  CALL 0x006c2090
    006bc140  POP EBP
    006bc141  RET 0xc

So a cdecl function of three stack words. On a null first word it returns at
once; otherwise `EDX` takes the second word, the third word is pushed, `ECX`
becomes the first word plus `0x170` and `FUN_006c2090` runs. The callee ends
with `RET 0x4` (`Disasm 0x6c20f0 0x6c2110` on 2026-12-10), so it pops the word
pushed here; the gap map places it in `Src/D2QSQueue.cpp`, where it takes the
critical section at its own `+0x4` and works the list at its `+0x1c`. The result
of the call is what this function returns, and `RET 0xc` leaves `ESP` 12 bytes
above the entry `ESP` on either path.

`XrefsTo 0x6bc120` on 2026-12-10 lists one call, `00449b93` in `FUN_00449b70`,
which reads the pointer at `0x798fb4`, returns on a null one and otherwise
pushes `0x400`, a pointer to a `0x400`-byte local and that pointer.

The oracle hooks `FUN_006c2090` and picks its answer per case. Observables: the
hooked call, the registers at the return, a 0x20 byte guard window that nothing
may write, and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the null test
(`null_test_removed`, `null_test_inverted`), the operands
(`object_offset_wrong`, `edx_is_arg1`, `edx_is_arg3`, `stack_word_is_arg2`), the
event (`event_not_recorded`, `event_esp_delta_zero`, `event_return_site_zero`),
the answer (`eax_is_zero`), the registers (`ecx_is_incoming`, `esi_clobbered`,
`edi_clobbered`, `ebx_clobbered`, `ebp_not_restored`), the memory
(`guard_window_written`, `below_written`, `above_written`, `saved_ebp_missing`)
and an `ESP` off by four or by eight.

`d2d` has no counterpart of this forward (not compared).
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

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x006BC120
NAME = "member_170_call_guarded"
CALLEE = 0x006C2090                        # Src/D2QSQueue.cpp per the gap map
OFFSET = 0x170                             # the sub-object the first word names
RETURN_SITE = 0x006BC140                   # the word the CALL pushes
GUARD = emu.HEAP + 0x20000                 # a window nothing may write
GUARD_WINDOW = 0x20
STOCK = ((FUNC, "558bec8b450885c075045dc20c008b4d108b550c518d8870010000"
                 "e8505f00005dc20c00", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                   # three stack words on entry
ESP_AFTER_RET = ENTRY_ESP + 16             # the return word, then RET 0xc
EVENT_DELTA = -12                          # EBP, the pushed word, the return word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with, one distinct value each so a
    dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def object_of(seed, null):
    """The first stack word: a heap address, or 0 on the null cases."""
    return 0 if null else emu.HEAP + 0x10000 + (seed & 0x3FF) * 0x200


def calls(null, mutation):
    """Whether the thunk reaches the call for this case."""
    if null:
        return mutation == "null_test_removed"
    return mutation != "null_test_inverted"


def fixed_cases():
    """(seed, null, answer): five entry states, two of them a null first word."""
    return ((0, True, 0), (1, False, 1), (2, True, 2), (3, False, M32),
            (4, False, 0x80000000))


def random_case(rng):
    """A seed, a null flag of its own and an answer."""
    return (rng.getrandbits(24), rng.getrandbits(4) == 0, rng.getrandbits(32))


def arguments_of(seed, null, mutation):
    """The three stack words as they go in, with the operand mutations applied to
    the two the thunk reads."""
    first = object_of(seed, null)
    second = 0x400 + (seed & 0xFF)
    third = emu.HEAP + 0x30000 + (seed & 0xFF)
    if mutation == "edx_is_arg1":
        second = first
    if mutation == "edx_is_arg3":
        second = third
    if mutation == "stack_word_is_arg2":
        third = second
    return (first, second, third)


def event_of(seed, null, answer, mutation):
    """The record of the hooked callee, from the case inputs alone."""
    site, delta = RETURN_SITE, EVENT_DELTA
    (_, second, third) = arguments_of(seed, null, mutation)
    ecx = object_of(seed, null) + OFFSET
    if mutation == "object_offset_wrong":
        ecx -= 0x10
    if mutation == "ecx_is_incoming":
        ecx = incoming_of(seed)["ecx"]
    if mutation == "event_esp_delta_zero":
        delta = 0
    if mutation == "event_return_site_zero":
        site = 0
    return (site, delta, ecx, second, third, answer)


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    forward to the sub-object at +0x170 unless the first word is null."""
    (seed, null, answer) = case
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    reached = calls(null, mutation)
    (_, second, third) = arguments_of(seed, null, mutation)
    registers["eax"] = 0 if mutation == "eax_is_zero" else (answer if reached else 0)
    # MOV EDX,[EBP+0xc] is not put back either, so the second word survives in
    # EDX, and LEA ECX,[EAX+0x170] is left in place with the hooked callee
    # leaving ECX alone.
    if reached:
        registers["edx"] = second
        if mutation != "ecx_is_incoming":
            registers["ecx"] = object_of(seed, null) + (
                OFFSET - 0x10 if mutation == "object_offset_wrong" else OFFSET)
    if mutation == "esi_clobbered":
        registers["esi"] = 0
    if mutation == "edi_clobbered":
        registers["edi"] = 0
    if mutation == "ebx_clobbered":
        registers["ebx"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    events = ()
    if reached and mutation != "event_not_recorded":
        events = (event_of(seed, null, answer, mutation),)
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[28:32] = dword(incoming["ebp"])
    if reached:
        below[24:28] = dword(third)
        below[20:24] = dword(RETURN_SITE)
    if mutation == "saved_ebp_missing":
        below[28:32] = pattern(STACK_WINDOW, seed)[28:32]
    below = bytes(below)
    above = (dword(emu.RET_MAGIC) + dword(object_of(seed, null)) + dword(second)
             + dword(third) + pattern(STACK_WINDOW, seed)[16:])
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_WINDOW, seed)
    if mutation == "guard_window_written":
        guard = pattern(GUARD_WINDOW, seed)[:16] + dword(0) + guard[20:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 12
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP + 8
    return {"events": events, "esp": esp, "guard": guard, "below": below,
            "above": above, **registers}


OBSERVABLES = ("events", "esp", "guard", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("null_test_removed", "null_test_inverted", "object_offset_wrong",
             "edx_is_arg1", "edx_is_arg3", "stack_word_is_arg2", "event_not_recorded",
             "event_esp_delta_zero", "event_return_site_zero", "eax_is_zero",
             "ecx_is_incoming", "esi_clobbered", "edi_clobbered", "ebx_clobbered",
             "ebp_not_restored", "guard_window_written", "below_written",
             "above_written", "saved_ebp_missing", "esp_off_by_four",
             "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "guard"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the callee hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(CALLEE, self.on_call, 1)
        self.answer = 0
        self.events = ()

    def on_call(self, machine):
        """The hooked callee: record how it is entered with, then answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         machine.r32(esp + 4), self.answer),)
        return self.answer

    def run(self, case):
        """(seed, null, answer): run the thunk and read back what it left."""
        (seed, null, answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        (first, second, third) = arguments_of(seed, null, None)
        self.answer = answer
        self.events = ()
        mu.mem_write(GUARD, pattern(GUARD_WINDOW, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, first, second, third, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "guard": bytes(mu.mem_read(GUARD, GUARD_WINDOW)),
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())