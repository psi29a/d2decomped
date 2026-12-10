# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x51ca30 bnet dword gate test of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python bnet_dword_taken_test.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051ca30

`FUN_0051ca30` (60 bytes, 0x51ca30..0x51ca6b) takes no stack word and leaves
with a bare `RET`, so it is fastcall with nothing in the registers. It runs
three callees: `FUN_005205f0`, which fills a two-dword record, `FUN_00520ae0`
(`bnet_flag_get`, the six bytes `MOV EAX,[0x882528]; RET`) and the import at
`[0x6cc3a0]` (kernel32 `InterlockedCompareExchange`, the same one
`bnet_dword_gated_call` at `FUN_0051c9b0` pushes, src-bnet-dword-store.md). It
answers 1 only when the flag is clear, the record's first dword is 0 and the
buffer at `0x881bf0` already holds something.

    0051ca30  PUSH EBP
    0051ca31  MOV EBP,ESP
    0051ca33  SUB ESP,0x8                  ; the two-dword record
    0051ca36  LEA ECX,[EBP - 0x8]
    0051ca39  CALL 0x005205f0              ; fills the record
    0051ca3e  CALL 0x00520ae0              ; bnet_flag_get, EAX = [0x882528]
    0051ca43  TEST EAX,EAX
    0051ca45  JNZ 0x0051ca66               ; the flag is set
    0051ca47  CMP dword ptr [EBP - 0x8],EAX
    0051ca4a  JNZ 0x0051ca66               ; the record's first word is set
    0051ca4c  PUSH EAX                     ; the exchange, 0
    0051ca4d  PUSH EAX                     ; the comparand, 0
    0051ca4e  PUSH 0x881bf0                ; the buffer
    0051ca53  CALL dword ptr [0x006cc3a0]  ; InterlockedCompareExchange
    0051ca59  TEST EAX,EAX
    0051ca5b  JZ 0x0051ca66                ; the buffer was empty
    0051ca5d  MOV EAX,0x1
    0051ca62  MOV ESP,EBP
    0051ca64  POP EBP
    0051ca65  RET
    0051ca66  XOR EAX,EAX
    0051ca68  MOV ESP,EBP
    0051ca6a  POP EBP
    0051ca6b  RET

Both `PUSH EAX` words are 0, because `EAX` still holds the zero the flag test
just accepted, so the import compares the buffer against 0 and exchanges 0 for
it: it answers the dword it found and writes nothing when that dword is not 0.
`XrefsTo 0x51ca30` on 2026-12-10 lists one data reference, `0x72fb08`.

The record filler is replaced and the import's stub handler swapped, so a run
claims the record address, the two words the filler leaves and the import's
three words. `FUN_00520ae0` runs for real, so the flag is a global the run
seeds. The observables are those calls, the six registers, `ESP`, the 0x20
bytes below and at the entry `ESP` and the eight bytes of the buffer.
`--mutation-check` plants one defect at a time in the model and requires each
of them to be caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x51CA30
NAME = "bnet_dword_taken_test"
RECORD_FILLER = 0x005205F0                # fills the two-dword record
FLAG_GET = 0x00520AE0                     # bnet_flag_get, runs for real
SLOT = 0x006CC3A0                         # the IAT entry for the import below
ICEX = "InterlockedCompareExchange"
ICEX_STUB = emu.STUB + 16 * 160           # the stub that entry holds
BUFFER = 0x00881BF0                       # the dword the import is pointed at
FLAG = 0x00882528                         # the dword bnet_flag_get reads
BUFFER_SIZE = 8
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "83ec08"            # SUB ESP,0x8
                      "8d4df8"            # LEA ECX,[EBP-0x8]
                      "e8b23b0000"        # CALL FUN_005205f0
                      "e89d400000"        # CALL FUN_00520ae0
                      "85c0"              # TEST EAX,EAX
                      "751f"              # JNZ 0x51ca66
                      "3945f8"            # CMP dword ptr [EBP-0x8],EAX
                      "751a"              # JNZ 0x51ca66
                      "50"                # PUSH EAX
                      "50"                # PUSH EAX
                      "68f01b8800"        # PUSH 0x881bf0
                      "ff15a0c36c00"      # CALL dword ptr [0x6cc3a0]
                      "85c0"              # TEST EAX,EAX
                      "7409"              # JZ 0x51ca66
                      "b801000000"        # MOV EAX,0x1
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c3"                # RET
                      "33c0"              # XOR EAX,EAX
                      "8be5"              # MOV ESP,EBP
                      "5d"                # POP EBP
                      "c3")               # RET
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                   # no stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops it
SAVED_EBP = 28                            # ENTRY_ESP - 0x4
RECORD_TWO = 24                           # [EBP - 0x4], the record's second word
RECORD_ONE = 20                           # [EBP - 0x8], the record's first word
FLAG_WORD = 16                            # ENTRY_ESP - 0x10, the flag call's return
WORD_ONE = 16                             # the first PUSH EAX, on the import path
WORD_TWO = 12                             # the second PUSH EAX
WORD_TARGET = 8                           # PUSH 0x881bf0
ICEX_WORD = 4                             # ENTRY_ESP - 0x1c, the import's return
RECORD_OFFSET = 12                        # LEA ECX,[EBP - 0x8] from ENTRY_ESP
FLAG_RETURN = 0x0051CA43                  # the word the CALL FUN_00520ae0 pushes
ICEX_RETURN = 0x0051CA59                  # the word the CALL [0x6cc3a0] pushes
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A buffer with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the entry sees; it reads none of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """Six shapes: a taken buffer, a set flag, a set record word, an empty
    buffer, a second record word and a buffer holding 1."""
    return [(1, 0, 0, 0, 0x11111111, 0x22222222),
            (2, 1, 0, 0, 0x33333333, 0x44444444),
            (3, 0, 1, 0, 0x55555555, 0x66666666),
            (4, 0, 0, 0, 0x77777777, 0),
            (5, 0, 0, 0x88888888, 0x99999999, 0xAAAAAAAA),
            (6, 0, 0, 0, 0xBBBBBBBB, 1)]


def random_case(rng):
    """A flag, a record pair and a buffer, each often zero."""
    flag = rng.choice((0, 0, 0, rng.getrandbits(32)))
    record_one = rng.choice((0, 0, 0, rng.getrandbits(32)))
    record_two = rng.choice((0, rng.getrandbits(32)))
    buffer = rng.choice((0, 0, 1, rng.getrandbits(32)))
    return (rng.getrandbits(24), flag, record_one, record_two, 0, buffer)


def model(case, mutation=None):
    """What the entry should leave: the calls, the registers, ESP, the two stack
    windows and the buffer."""
    (seed, flag, record_one, record_two, _spare, buffer) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)

    read_flag = flag
    if mutation == "flag_read_is_plus_4":
        read_flag = 0
    read_one = record_one
    if mutation == "record_test_reads_plus_4":
        read_one = record_two

    stopped = read_flag != 0 or read_one != 0
    if mutation == "flag_test_dropped":
        stopped = read_one != 0
    elif mutation == "record_test_dropped":
        stopped = read_flag != 0
    ran_ice = not stopped
    hit = buffer != 0
    if mutation == "buffer_test_inverted":
        hit = not hit

    calls = []
    if mutation != "record_call_skipped":
        at = ENTRY_ESP - RECORD_OFFSET
        if mutation == "record_pointer_is_the_second_word":
            at = ENTRY_ESP - RECORD_OFFSET + 4
        calls.append(("filler", (at,)))
    if ran_ice and mutation != "ice_not_called":
        target = BUFFER + 4 if mutation == "ice_target_is_not_the_buffer" else BUFFER
        exchange = 1 if mutation == "ice_exchange_is_one" else 0
        comparand = 1 if mutation == "ice_comparand_is_one" else 0
        calls.append(("ice", (target, exchange, comparand)))

    answer = 0
    if ran_ice and hit:
        answer = 1
        if mutation == "answer_is_zero":
            answer = 0
        elif mutation == "answer_is_the_flag":
            answer = flag
        elif mutation == "answer_is_the_buffer":
            answer = buffer
        elif mutation == "answer_is_the_record":
            answer = record_one
    else:
        if mutation == "answer_is_one":
            answer = 1

    registers["eax"] = answer
    registers["ecx"] = ENTRY_ESP - RECORD_OFFSET
    if mutation == "ecx_clobbered":
        registers["ecx"] = 0
    for name in ("ebx", "edx", "esi", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = ENTRY_ESP - 4

    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "flag_word_missing":
        below[FLAG_WORD:FLAG_WORD + 4] = dword(FLAG_RETURN)
    if mutation != "record_call_skipped":
        if mutation != "record_one_word_missing":
            below[RECORD_ONE:RECORD_ONE + 4] = dword(record_one)
        if mutation != "record_two_word_missing":
            below[RECORD_TWO:RECORD_TWO + 4] = dword(record_two)
    if ran_ice:
        one = 0
        if mutation == "word_one_missing":
            one = None
        if one is not None:
            below[WORD_ONE:WORD_ONE + 4] = dword(one)
        two = 0
        if mutation != "word_two_missing":
            below[WORD_TWO:WORD_TWO + 4] = dword(two)
        target = BUFFER + 4 if mutation == "word_target_is_not_the_buffer" else BUFFER
        if mutation != "word_target_missing":
            below[WORD_TARGET:WORD_TARGET + 4] = dword(target)
        word = ICEX_RETURN + 5 if mutation == "call_word_is_five_off" else ICEX_RETURN
        below[ICEX_WORD:ICEX_WORD + 4] = dword(word)
    if mutation == "below_written":
        below[0:4] = dword(0)

    above = bytearray(pattern(STACK_WINDOW, seed))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_written":
        above[0:4] = dword(0)

    block = bytearray(pattern(BUFFER_SIZE, seed))
    block[0:4] = dword(buffer)
    if mutation == "buffer_written":
        block[0:4] = dword(0)

    esp = ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET
    return {"calls": tuple(calls),
            "registers": dict((n, registers[n]) for n in REGISTERS),
            "esp": esp, "below": bytes(below), "above": bytes(above),
            "buffer": bytes(block)}


MUTATIONS = ("flag_test_dropped", "record_test_dropped",
             "record_test_reads_plus_4", "flag_read_is_plus_4",
             "buffer_test_inverted", "record_call_skipped",
             "record_pointer_is_the_second_word", "ice_not_called",
             "ice_target_is_not_the_buffer", "ice_exchange_is_one",
             "ice_comparand_is_one", "answer_is_zero", "answer_is_one",
             "answer_is_the_flag", "answer_is_the_buffer",
             "answer_is_the_record", "ebx_clobbered", "ecx_clobbered",
             "edx_clobbered", "esi_clobbered", "edi_clobbered",
             "ebp_not_restored", "saved_ebp_missing", "flag_word_missing",
             "record_one_word_missing", "record_two_word_missing",
             "word_one_missing", "word_two_missing", "word_target_missing",
             "word_target_is_not_the_buffer", "call_word_is_five_off",
             "esp_off_by_four", "below_written", "above_written",
             "buffer_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if key == "calls":
        return f"got={got!r} want={want!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    for index in range(min(len(got), len(want))):
        if got[index] != want[index]:
            return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                    f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
    return f"length got={len(got)} want={len(want)}"


class Rig:
    """One emulator with the record filler hooked and the import's handler
    swapped; the flag getter runs for real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        if machine.r32(SLOT) != ICEX_STUB:
            raise SystemExit(f"the entry at 0x{SLOT:08x} does not hold the stub "
                             f"0x{ICEX_STUB:08x}")
        for slot, (name, _) in list(machine.slots.items()):
            if name == ICEX:
                machine.slots[slot] = (name, self.on_compare_exchange)
        machine.hook(RECORD_FILLER, self.on_filler, 0)
        self.calls = []
        self.record_one = 0
        self.record_two = 0

    def on_filler(self, current):
        """FUN_005205f0: the record address and the two words it leaves."""
        at = current.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("filler", (at,)))
        current.w32(at, self.record_one)
        current.w32(at + 4, self.record_two)
        return 1

    def on_compare_exchange(self, machine):
        """The import stand-in: the exchange on the word the caller names, then
        the record of how it is entered with."""
        target = machine.arg(0)
        old = machine.r32(target)
        if old == machine.arg(2):
            machine.w32(target, machine.arg(1))
        self.calls.append(("ice", (target, machine.arg(1), machine.arg(2))))
        return old, 3

    def run(self, case):
        """(the seed, the flag, the two record words, a spare, the buffer)."""
        machine = self.machine
        mu = machine.mu
        (seed, flag, record_one, record_two, _spare, buffer) = case
        registers = dict(incoming_of(seed))
        mu.mem_write(FLAG, dword(flag))
        mu.mem_write(FLAG + 4, dword(0))
        mu.mem_write(BUFFER, pattern(BUFFER_SIZE, seed))
        machine.w32(BUFFER, buffer)
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        self.calls = []
        self.record_one = record_one
        self.record_two = record_two
        machine.call(FUNC, limit=CALL_LIMIT, regs=registers)
        return {"calls": tuple(self.calls),
                "registers": dict(
                    (name, mu.reg_read(getattr(x86_const,
                                               "UC_X86_REG_" + name.upper())))
                    for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "buffer": bytes(mu.mem_read(BUFFER, BUFFER_SIZE))}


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} "
                        f"flag=0x{case[1]:08x} record=0x{case[2]:08x}/"
                        f"0x{case[3]:08x} buffer=0x{case[5]:08x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if not message:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
            print(f"caught FUN_{FUNC:08x}.{name}: {message}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()