# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x6bc0b0 record send count check of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python record_send_count_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bc0b0

`FUN_006bc0b0` (101 bytes, 0x6bc0b0..0x6bc114) takes three stack words and ends
on `RET 0xc` from both of its exits.

    006bc0b0  PUSH EBP
    006bc0b1  MOV EBP,ESP
    006bc0b3  PUSH EBX
    006bc0b4  MOV EBX,dword ptr [EBP + 0x8]        ; the object
    006bc0b7  TEST EBX,EBX
    006bc0b9  JZ 0x006bc10e
    006bc0bb  MOV ECX,dword ptr [EBX + 0x110]      ; the record
    006bc0c1  TEST ECX,ECX
    006bc0c3  JZ 0x006bc10e
    006bc0c5  CMP dword ptr [ECX],0x0              ; the record's first dword
    006bc0c8  JZ 0x006bc10e
    006bc0ca  PUSH ESI
    006bc0cb  PUSH EDI
    006bc0cc  XOR ESI,ESI
    006bc0ce  CALL 0x0040ddd0                      ; takes the lock
    006bc0d3  MOV EDX,dword ptr [EBP + 0xc]        ; the bytes
    006bc0d6  TEST EDX,EDX
    006bc0d8  MOV DI,word ptr [EBP + 0x10]         ; the size word, only its low half
    006bc0dc  JZ 0x006bc0f4
    006bc0de  TEST DI,DI
    006bc0e1  JZ 0x006bc0f4
    006bc0e3  MOV ECX,dword ptr [EBX + 0x110]
    006bc0e9  MOVZX EAX,DI                         ; MOVZX EAX,DI
    006bc0ec  PUSH EAX                             ; PUSH EAX, the count
    006bc0ed  CALL 0x0040dd80                      ; ret 4, send
    006bc0f2  MOV ESI,EAX
    006bc0f4  MOV ECX,dword ptr [EBX + 0x110]
    006bc0fa  CALL 0x0040dde0                      ; leaves the lock
    006bc0ff  XOR EAX,EAX
    006bc101  CMP DI,SI                            ; CMP DI,SI
    006bc104  POP EDI
    006bc105  POP ESI
    006bc106  SETZ AL                              ; SETZ AL
    006bc109  POP EBX
    006bc10a  POP EBP
    006bc10b  RET 0xc                              ; RET 0xc
    006bc10e  XOR EAX,EAX
    006bc110  POP EBX
    006bc111  POP EBP
    006bc112  RET 0xc                              ; RET 0xc

`FUN_0040ddd0` and `FUN_0040dde0` take and leave the socket lock and
`FUN_0040dd80` is the `send`, safesock.md:59 and :63; the `PUSH EAX` before the
middle call and the missing `ADD ESP` after it give that one a single stack
word, and the two lock calls none. `MOV DI,word ptr [EBP + 0x10]` reads only the
low half of the third stack word and `MOVZX EAX,DI` zero-extends it into the
count, so a third word whose high half is set still sends its low word.
`XrefsTo 0x6bc0b0` on 2026-12-10 lists one call,
`0044a0fe -> 006bc0b0 [UNCONDITIONAL_CALL] in FUN_0044a070`.

The emu stub writes `EAX`, `ESP` and `EIP`, and `POP EDI`, `POP ESI`,
`POP EBX` and `POP EBP` put those four back, so `ECX` holds the record the last
`MOV ECX,dword ptr [EBX + 0x110]` loaded and `EDX` the second stack word. The
observables are the ordered calls, the seven registers, `ESP` and the 0x20 bytes
below the entry `ESP`. `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x6BC0B0
NAME = "record_send_count_check"
LOCK = 0x40DDD0                             # takes the lock, no stack word
SEND = 0x40DD80                             # ret 4: the record, the bytes, the count
UNLOCK = 0x40DDE0                           # leaves the lock, no stack word
FIELD = 0x110                               # the record hangs off the object
SEND_RETURN = 0x6BC0F2                      # the address the send CALL left
UNLOCK_RETURN = 0x6BC0FF                    # the address the unlock CALL left
OBJECT = emu.HEAP + 0x30000                 # the object the first word names
RECORD = emu.HEAP + 0x31000                 # the record at object + 0x110
BYTES = emu.HEAP + 0x32000                  # the bytes the second word names
SAVED_EBP = 0x1C                            # ENTRY_ESP - 0x4, in the window
SAVED_EBX = 0x18                            # ENTRY_ESP - 0x8, in the window
SAVED_ESI = 0x14                            # ENTRY_ESP - 0xc, in the window
SAVED_EDI = 0x10                            # ENTRY_ESP - 0x10, in the window
LOCK_RETURN_WORD = 0x0C                     # ENTRY_ESP - 0x14, in the window
SEND_RETURN_WORD = 0x08                     # ENTRY_ESP - 0x18, in the window
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 16                    # machine.call reserves 4 words
FRAME_EBP = ENTRY_ESP - 4                   # PUSH EBP; MOV EBP,ESP
ESP_AFTER_RET = ENTRY_ESP + 16              # RET 0xc over the three words
CALL_LIMIT = 40000
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("55"                                    # PUSH EBP
                      "8bec"                                  # MOV EBP,ESP
                      "53"                                    # PUSH EBX
                      "8b5d08"                                # MOV EBX,[EBP+0x8]
                      "85db"                                  # TEST EBX,EBX
                      "7453"                                  # JZ 0x6bc10e
                      "8b8b10010000"                          # MOV ECX,[EBX+0x110]
                      "85c9"                                  # TEST ECX,ECX
                      "7449"                                  # JZ 0x6bc10e
                      "833900"                                # CMP [ECX],0x0
                      "7444"                                  # JZ 0x6bc10e
                      "56"                                    # PUSH ESI
                      "57"                                    # PUSH EDI
                      "33f6"                                  # XOR ESI,ESI
                      "e8fd1cd5ff"                            # CALL 0x40ddd0
                      "8b550c"                                # MOV EDX,[EBP+0xc]
                      "85d2"                                  # TEST EDX,EDX
                      "668b7d10"                              # MOV DI,[EBP+0x10]
                      "7416"                                  # JZ 0x6bc0f4
                      "6685ff"                                # TEST DI,DI
                      "7411"                                  # JZ 0x6bc0f4
                      "8b8b10010000"                          # MOV ECX,[EBX+0x110]
                      "0fb7c7"                                # MOVZX EAX,DI
                      "50"                                    # PUSH EAX
                      "e88e1cd5ff"                            # CALL 0x40dd80
                      "8bf0"                                  # MOV ESI,EAX
                      "8b8b10010000"                          # MOV ECX,[EBX+0x110]
                      "e8e11cd5ff"                            # CALL 0x40dde0
                      "33c0"                                  # XOR EAX,EAX
                      "663bfe"                                # CMP DI,SI
                      "5f"                                    # POP EDI
                      "5e"                                    # POP ESI
                      "0f94c0"                                # SETZ AL
                      "5b"                                    # POP EBX
                      "5d"                                    # POP EBP
                      "c20c00"                                # RET 0xc
                      "33c0"                                  # XOR EAX,EAX
                      "5b"                                    # POP EBX
                      "5d"                                    # POP EBP
                      "c20c00")                                # RET 0xc
MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return (value & MASK).to_bytes(4, "little")


def incoming_of(case):
    """The registers the entry sees; the three words ride on the stack."""
    (seed, _, _, _, _, _, _) = case
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": 0x3C000000 + low, "edx": 0x4D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x2A2A0000 + low}


def size_word_of(case):
    """The low half of the third stack word, the only half read."""
    return case[5] & 0xFFFF


def early_reason_of(case, mutation):
    """Which of the three guards answers 0 without touching the lock."""
    (_, object_word, record, handle, _, _, _) = case
    if not object_word and mutation != "object_check_missing":
        return "object"
    if not record and mutation != "record_check_missing":
        return "record"
    if not handle and mutation != "handle_check_missing":
        return "handle"
    return None


def sends_of(case, mutation):
    """Whether the send runs: the bytes and the size word must both be nonzero."""
    (_, _, _, _, bytes_word, _, _) = case
    if mutation == "send_guard_ignores_bytes":
        return True
    if mutation == "send_guard_ignores_size":
        return True
    return bool(bytes_word) and bool(size_word_of(case))


def asked_of(case, mutation):
    """What the comparison counts: the size word, or the whole word when the
    low half is planted away."""
    if mutation == "size_is_not_the_low_word":
        return case[5]
    return size_word_of(case)


def below_of(case, mutation):
    """The 0x20 bytes below the entry ESP: the saved registers and the return
    address the unlock and the send left."""
    (seed, _, _, _, _, _, _) = case
    incoming = incoming_of(case)
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebx_missing":
        below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if early_reason_of(case, mutation):
        return bytes(below)
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    if mutation != "saved_esi_missing":
        below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
    if mutation != "unlock_return_missing":
        below[LOCK_RETURN_WORD:LOCK_RETURN_WORD + 4] = dword(UNLOCK_RETURN)
    if sends_of(case, mutation) and mutation != "send_return_missing":
        below[SEND_RETURN_WORD:SEND_RETURN_WORD + 4] = dword(SEND_RETURN)
    return bytes(below)


def model(case, mutation=None):
    """What the entry should leave."""
    (_, object_word, record, _, bytes_word, size, sent) = case
    incoming = incoming_of(case)
    registers = dict(incoming)
    calls = []
    reason = early_reason_of(case, mutation)
    if reason:
        registers["eax"] = 0
        if mutation == "early_answer_is_not_zero":
            registers["eax"] = incoming["eax"]
        registers["ecx"] = {"object": incoming["ecx"], "record": 0,
                            "handle": record}[reason]
        return {"calls": (), "registers": registers, "esp": ESP_AFTER_RET,
                "below": below_of(case, mutation)}
    if mutation != "lock_call_missing":
        calls.append(("lock", (record,)))
    sends = sends_of(case, mutation)
    if sends:
        count = case[5] if mutation == "send_count_is_not_the_size_word" \
            else size_word_of(case)
        if mutation != "send_call_missing":
            calls.append(("send", (record, bytes_word, count)))
    if mutation != "unlock_call_missing":
        calls.append(("unlock", (object_word
                                 if mutation == "unlock_record_is_not_the_record"
                                 else record,)))
    if mutation == "size_is_not_the_low_word":     # the bug compares the whole word
        answer = 1 if case[5] == (sent if sends else 0) else 0
    else:
        answer = 1 if (asked_of(case, mutation) & 0xFFFF) == \
            ((sent & 0xFFFF) if sends else 0) else 0
    if mutation == "answer_is_not_the_comparison":
        answer = 0
    registers["eax"] = answer
    if mutation == "eax_is_not_zero_extended":
        registers["eax"] |= 0xFFFFFF00
    registers["ecx"] = record
    registers["edx"] = bytes_word
    if mutation == "ecx_is_the_object":
        registers["ecx"] = object_word
    if mutation == "edx_is_the_size":
        registers["edx"] = size
    esp = ENTRY_ESP if mutation == "esp_is_not_after_ret" else ESP_AFTER_RET
    return {"calls": tuple(calls), "registers": registers, "esp": esp,
            "below": below_of(case, mutation)}


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the lock, the send and the unlock hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.case = None
        machine.hook(LOCK, self.on_lock, 0)
        machine.hook(SEND, self.on_send, 1)
        machine.hook(UNLOCK, self.on_unlock, 0)

    def on_lock(self, current):
        """The lock: ECX the record."""
        self.calls.append(("lock", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def on_send(self, current):
        """The send: ECX the record, EDX the bytes, the count on the stack."""
        self.calls.append(("send", (current.mu.reg_read(UC_X86_REG_ECX),
                                    current.mu.reg_read(UC_X86_REG_EDX),
                                    current.arg(0))))
        return self.case[6]

    def on_unlock(self, current):
        """The unlock: ECX the record."""
        self.calls.append(("unlock", (current.mu.reg_read(UC_X86_REG_ECX),)))
        return 0

    def run(self, case):
        """(the seed, the object, the record, the handle, the bytes, the third
        word, the send answer)."""
        machine = self.machine
        mu = machine.mu
        self.calls = []
        self.case = case
        (_, object_word, record, handle, bytes_word, size, _) = case
        if object_word:
            mu.mem_write(object_word + FIELD, dword(record))
        if record:
            mu.mem_write(record, dword(handle))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, case[0]))
        incoming = incoming_of(case)
        machine.call(FUNC, object_word, bytes_word, size, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        return {"calls": tuple(self.calls),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": mu.reg_read(UC_X86_REG_ESP),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW))}


REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}

MUTATIONS = ("object_check_missing", "record_check_missing",
             "handle_check_missing", "early_answer_is_not_zero",
             "lock_call_missing", "unlock_call_missing", "send_call_missing",
             "send_guard_ignores_bytes", "send_guard_ignores_size",
             "send_count_is_not_the_size_word", "size_is_not_the_low_word",
             "answer_is_not_the_comparison", "eax_is_not_zero_extended",
             "ecx_is_the_object", "edx_is_the_size",
             "unlock_record_is_not_the_record",
             "esp_is_not_after_ret", "saved_edi_missing", "saved_esi_missing",
             "saved_ebx_missing", "saved_ebp_missing",
             "unlock_return_missing", "send_return_missing")


def fixed_cases():
    """The shapes: a send that matches, one that does not, the three guards,
    null bytes, a zero size, a size whose high half is set and one whose low
    half matches with the high half set."""
    return [(11, OBJECT, RECORD, 0x7B00, BYTES, 0x20, 0x20),
            (12, OBJECT, RECORD, 0x7B00, BYTES, 0x20, 0x10),
            (13, 0, RECORD, 0x7B00, BYTES, 0x20, 0x20),
            (14, OBJECT, 0, 0x7B00, BYTES, 0x20, 0x20),
            (15, OBJECT, RECORD, 0, BYTES, 0x20, 0x20),
            (16, OBJECT, RECORD, 0x7B00, 0, 0x20, 0x20),
            (17, OBJECT, RECORD, 0x7B00, BYTES, 0, 0x20),
            (18, OBJECT, RECORD, 0x7B00, BYTES, 0x00010000, 0x20),
            (19, OBJECT, RECORD, 0x7B00, BYTES, 0x00020010, 0x10),
            (20, OBJECT, RECORD, 0x7B00, BYTES, 0xFFFF, 0xFFFFFFFF)]


def random_case(rng):
    """The seed, the object, the record, the handle, the bytes, the third word
    and the send answer."""
    object_word = rng.choice((OBJECT, OBJECT, OBJECT, 0))
    record = rng.choice((RECORD, RECORD, 0))
    handle = rng.choice((0x7B00, 0x7B00, 0))
    bytes_word = rng.choice((BYTES, BYTES, 0))
    size = rng.choice((0x20, 0x10, 0, 0x00010000, 0xFFFF, 0x00020010))
    sent = rng.choice((0x20, 0x10, 0, 0x1F, 0xFFFF, 0x2010, 0xFFFFFFFF, 0x1FFFF))
    return (rng.getrandbits(24), object_word, record, handle, bytes_word, size,
            sent)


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
                return (f"case {number} FUN_{FUNC:08x} object=0x{case[1]:08x} "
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
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    raise SystemExit(main())
