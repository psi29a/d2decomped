# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_005205f0 of game.exe 1.14d, the two Battle.net words a caller's record
takes, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_word_882000_get.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_005205f0

`FUN_005205f0` is 64 bytes. `Disasm 0x5205f0 0x520630` on 2026-12-10:

    005205f0  PUSH ESI
    005205f1  PUSH 0x882004
    005205f6  MOV ESI,ECX
    005205f8  CALL dword ptr [0x006cc218]
    005205fe  MOV EAX,dword ptr [0x0088201c]
    00520603  MOV dword ptr [ESI],EAX
    00520605  MOV ECX,dword ptr [0x00882000]
    0052060b  MOV dword ptr [ESI + 0x4],ECX
    0052060e  CMP dword ptr [0x0088201c],0x1b
    00520615  JNZ 0x0052061e
    00520617  MOV dword ptr [ESI + 0x4],0x881f80
    0052061e  PUSH 0x882004
    00520623  CALL dword ptr [0x006cc214]
    00520629  MOV EAX,0x1
    0052062e  POP ESI
    0052062f  RET

Fastcall, `ECX` an output record of two dwords. Under the critical section at
`0x882004` (`EnterCriticalSection` slot `0x6cc218`, `LeaveCriticalSection`
slot `0x6cc214`, both taking the section as their one word) it stores
`DAT_0088201c` in the first and `DAT_00882000` in the second, then replaces the
second with the fixed address `0x881f80` when `DAT_0088201c` is 0x1b. It
answers 1.

`bnet_word_882000_set` (`FUN_00520550`) writes `DAT_00882000` under the same
section and `bnet_set_first_once` (`FUN_005204a0`) writes `DAT_0088201c`, so
this is the read side of that pair. `XrefsTo 0x5205f0` on 2026-12-10 lists four
unconditional calls: 0x51ca39 in `FUN_0051ca30` (`bnet_dword_taken_test`) and
0x51ce92, 0x51cf9f and 0x51d046 in `FUN_0051ca90`.

The oracle takes the two import slots over and seeds both globals. The
observables of a case: the seven registers, the ESP, the answer, the 0x20 bytes
of the output record, the 0x20 bytes under and above the entry ESP, the two
globals and a 0x20-byte guard. `--mutation-check` plants one defect at a time
in the model: a word it would store from the wrong place (`first_is_zero`,
`second_is_zero`, `second_is_the_first`, `override_never`,
`override_always`, `override_value_is_wrong`), writes it would claim
(`record_window_rewritten`, `first_global_cleared`, `second_global_cleared`,
`below_written`, `above_written`, `guard_written`, `return_word_written`), lock
calls it would get wrong (`enter_call_missing`, `leave_call_missing`,
`enter_record_is_plus_four`, `leave_record_is_zero`, `argument_missing`), an
answer it would get wrong (`answer_is_zero`, `answer_is_the_first_global`) and
registers or ESP it would clobber (`esi_is_not_restored`, `ecx_is_the_first`,
`ecx_is_cleared`, `edx_is_cleared`, `ebp_is_the_frame`, `call_return_missing`,
`esp_is_the_entry`, `esp_is_above_the_return`).

`d2d` has no counterpart of this read (not compared): d2d has no Battle.net
client.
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
FUNC = 0x005205F0
NAME = "bnet_word_882000_get"
STOCK = ("5668042088008bf1ff1518c26c00a11c20880089068b0d00208800894e04"
         "833d1c2088001b7507c74604801f88006804208800ff1514c26c00"
         "b8010000005ec3")
ENTER_IMPORT = 0x6CC218                 # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214                 # the LeaveCriticalSection slot
LOCK_WORD = 0x882004                    # the section both calls take
FIRST_GLOBAL = 0x88201C                 # the record's first word
SECOND_GLOBAL = 0x882000                # the record's second word
OVERRIDE = 0x00881F80                   # the fixed address the 0x1b case uses
FIRST_VALUE = 0x1B                      # the value that selects the override
SEED_WORD = 0x5A5A5A5A
RECORD_SIZE = 0x20
WINDOW = 0x20
GUARD_SIZE = 0x20
GUARD = emu.HEAP + 0x40000              # a buffer the entry must not touch
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                 # no stack word: the bare RET pops it alone
ESP_AFTER_RET = ENTRY_ESP + 4
WIN_BASE = ENTRY_ESP - 12
WIN_SIZE = 12
LEAVE_RETURN = 0x520629                 # the address the leave CALL pushed
WIN_CALL_RETURN = 0x00                  # WIN_BASE + 0, the leave CALL's word
WIN_ARGUMENT = 0x04                     # WIN_BASE + 4, the second PUSH
WIN_SAVED_ESI = 0x08                    # WIN_BASE + 8, the PUSH ESI
ABOVE_SIZE = 4
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}
ENTRY_REGISTERS = ("ebx", "esi", "edi", "ebp")   # what regs supplies

MUTATIONS = ("first_is_zero", "second_is_zero", "second_is_the_first",
             "override_never", "override_always", "override_value_is_wrong",
             "record_window_rewritten", "first_global_cleared",
             "second_global_cleared", "below_written", "above_written",
             "guard_written", "return_word_written", "enter_call_missing",
             "leave_call_missing", "enter_record_is_plus_four",
             "leave_record_is_zero", "argument_missing", "answer_is_zero",
             "answer_is_the_first_global", "esi_is_not_restored", "ecx_is_cleared",
             "edx_is_cleared", "ebp_is_the_frame", "call_return_missing",
             "esp_is_the_entry", "esp_is_above_the_return", "ecx_is_the_first")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees beyond ECX, which the rig supplies."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(seed, first global, second global): the override value, a value beside
    it, a zero first and a zero second."""
    return ((3, 0x0000001B, 0x00882428), (5, 0x0000001A, 0x00882428),
            (7, 0x00000000, 0x00882428), (11, 0x0000001B, 0x00000000),
            (13, 0x0000001C, 0x7FFE0000))


def random_case(rng):
    """A seed and the two globals."""
    first = FIRST_VALUE if rng.randrange(4) else rng.getrandbits(32)
    return (rng.getrandbits(16), first, rng.getrandbits(32))


def model(case, mutation, rig):
    """What the entry should do, from the disassembly and the case inputs only."""
    (seed, first, second) = case
    incoming = incoming_of(seed)
    calls = (("enter", (LOCK_WORD,)), ("leave", (LOCK_WORD,)))
    if mutation == "enter_call_missing":
        calls = (("leave", (LOCK_WORD,)),)
    elif mutation == "leave_call_missing":
        calls = (("enter", (LOCK_WORD,)),)
    elif mutation == "enter_record_is_plus_four":
        calls = (("enter", (LOCK_WORD + 4,)), ("leave", (LOCK_WORD,)))
    elif mutation == "leave_record_is_zero":
        calls = (("enter", (LOCK_WORD,)), ("leave", (0,)))
    elif mutation == "argument_missing":
        calls = (("enter", ()), ("leave", ()))

    stored_first = 0 if mutation == "first_is_zero" else first
    stored_second = second
    if mutation == "second_is_zero":
        stored_second = 0
    elif mutation == "second_is_the_first":
        stored_second = first
    overrides = first == FIRST_VALUE
    if mutation == "override_never":
        overrides = False
    elif mutation == "override_always":
        overrides = True
    if overrides:
        stored_second = OVERRIDE
        if mutation == "override_value_is_wrong":
            stored_second = OVERRIDE + 4

    answer = 1
    if mutation == "answer_is_zero":
        answer = 0
    elif mutation == "answer_is_the_first_global":
        answer = first

    registers = dict(incoming)
    registers["eax"] = answer
    registers["ecx"] = second          # MOV ECX,[0x00882000] on the way out
    if mutation == "ecx_is_the_first":
        registers["ecx"] = first
    elif mutation == "ecx_is_cleared":
        registers["ecx"] = 0
    elif mutation == "edx_is_cleared":
        registers["edx"] = 0
    elif mutation == "ebp_is_the_frame":
        registers["ebp"] = ENTRY_ESP - 4

    record = bytearray(pattern(RECORD_SIZE, seed))
    record[0:4] = dword(stored_first)
    record[4:8] = dword(stored_second)
    if mutation == "record_window_rewritten":
        record = bytearray(pattern(RECORD_SIZE, seed ^ 0x5A5A))

    window = bytearray(pattern(WIN_SIZE, seed))
    window[WIN_CALL_RETURN:WIN_CALL_RETURN + 4] = dword(LEAVE_RETURN)
    window[WIN_ARGUMENT:WIN_ARGUMENT + 4] = dword(LOCK_WORD)
    window[WIN_SAVED_ESI:WIN_SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation == "call_return_missing":
        window[WIN_CALL_RETURN:WIN_CALL_RETURN + 4] = pattern(4, seed)
    below = bytearray(pattern(WINDOW, seed))
    tail = WIN_BASE - (ENTRY_ESP - WINDOW)
    below[tail:tail + WIN_SIZE] = window
    if mutation == "below_written":
        below = bytearray(dword(0) + bytes(below)[4:])

    above = dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    elif mutation == "return_word_written":
        above = dword(0) + above[4:]
    guard = pattern(GUARD_SIZE, seed)
    if mutation == "guard_written":
        guard = bytes(GUARD_SIZE)

    globals_seen = (0 if mutation == "first_global_cleared" else first,
                    0 if mutation == "second_global_cleared" else second)
    esp = ESP_AFTER_RET
    if mutation == "esi_is_not_restored":
        registers["esi"] = 0
    if mutation == "esp_is_the_entry":
        esp = ENTRY_ESP
    elif mutation == "esp_is_above_the_return":
        esp = ENTRY_ESP + 8
    return {"calls": calls, "registers": registers, "esp": esp,
            "record": bytes(record), "globals": globals_seen,
            "below": bytes(below), "above": above, "guard": guard}


OBSERVABLES = ("calls", "registers", "esp", "record", "globals", "below",
               "above", "guard")
BYTES = ("record", "below", "above", "guard")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in BYTES:
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the two import slots taken over and
    both globals seeded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        want = bytes.fromhex(STOCK)
        if bytes(machine.read(FUNC, len(want))) != want:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])
        self.record = machine.alloc(RECORD_SIZE)

    def on_enter(self, current):
        """EnterCriticalSection: the section it is given, and 0."""
        self.calls.append(("enter", (current.arg(0),)))
        return (0, 1)

    def on_leave(self, current):
        """LeaveCriticalSection: the section it is given, and nothing."""
        self.calls.append(("leave", (current.arg(0),)))
        return (0, 1)

    def run(self, case):
        """(seed, first global, second global)."""
        (seed, first, second) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.calls = []
        machine.w32(FIRST_GLOBAL, first)
        machine.w32(SECOND_GLOBAL, second)
        mu.mem_write(self.record, pattern(RECORD_SIZE, seed))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, dword(emu.RET_MAGIC) + pattern(WINDOW, seed)[4:])
        machine.call(FUNC, limit=CALL_LIMIT, ecx=self.record,
                     edx=incoming["edx"],
                     regs=dict((name, incoming[name]) for name in ENTRY_REGISTERS))
        return {"calls": tuple(self.calls),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "record": bytes(mu.mem_read(self.record, RECORD_SIZE)),
                "globals": (machine.r32(FIRST_GLOBAL), machine.r32(SECOND_GLOBAL)),
                "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE)),
                "eip": mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{got['eip']:08x}")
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
        print(f"ok: {len(MUTATIONS)} mutations caught")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())