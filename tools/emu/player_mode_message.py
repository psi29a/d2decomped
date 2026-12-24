# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's player mode message FUN_00463b80 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python player_mode_message.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00463b80

    00463b80  TEST ESI,ESI                   ; a unit?
    00463b82  JZ 0x00463bb4                  ; no: nothing to do
    00463b84  CMP dword ptr [ESI],0x0        ; and it must be the type that is a player
    00463b87  JNZ 0x00463bb4
    00463b89  PUSH EDI
    00463b8a  MOV EDI,dword ptr [ESI + 0x10] ; its mode
    00463b8d  PUSH ESI
    00463b8e  CALL 0x00620bb0                ; the room that unit is in (one stack word)
    00463b93  TEST EAX,EAX
    00463b95  JZ 0x00463bb3                  ; no room: nothing to do
    00463b97  MOV EAX,EDI
    00463b99  SUB EAX,0x1
    00463b9c  JZ 0x00463ba3                  ; mode 1 sends
    00463b9e  SUB EAX,0x4
    00463ba1  JNZ 0x00463bb3                 ; any mode but 5 sends nothing
    00463ba3  PUSH 0x1                       ; and the two words the sender takes
    00463ba5  PUSH 0x0
    00463ba7  MOV EDX,ESI                    ; the unit
    00463ba9  MOV ECX,0x7                    ; message 7
    00463bae  CALL 0x00461250
    00463bb3  POP EDI
    00463bb4  RET

(`Disasm 00463B80..00463C40`, 192 bytes, read on 2026-12-21; this entry ends at the `RET` of
0x463bb4 and FUN_00463bc0 starts at 0x463bc0.) ESI a unit, no stack words and a plain `ret`: unless
the unit is null or its word at +0 is not 0, it takes the mode from +0x10, asks
`FUN_00620bb0` — one stack word, the unit (`Disasm 00620BB0..00620C20`, fatal on a null argument at
line 0x896) — for that unit's room and, when there is one and the mode is 1 or 5, hands message 7 to
`FUN_00461250` with EDX the unit and the stack words 0 then 1. The exits read there are `RET 8`
(`Disasm 00461250..00461340`, `Disasm 004612E0..00461400`: 0x4612a8, 0x46132c and four past it), so
they take both words; a jump-table branch at 0x4612f5 leaves that range. This function writes
nothing and leaves EAX
whatever the last step left, which on a mode of anything but 1 or 5 is `mode − 5`.

collision.md's batch 22 entry (line 3814) reads those two modes as Neutral and TownNeutral, says
message 7 was not decoded there, and names `FUN_004654c0` as the caller; `XrefsTo 00463b80` gives
that one site, at 0x4656a4.

The oracle plants a unit block pattern-filled with its type word at +0 and a mode word at +0x10,
another word at +0x14 so a wrong offset shows, hooks both callees — the room getter for one stack
word, the sender for two — and reads each of their arguments and registers off. Observables: the
ordered call log with every argument, EAX at the end (the incoming value on the two early exits, the
room answer when there is none, `mode − 5` for another mode and the sender's answer past that), ECX
and EDX, EBX/ESI/EDI/EBP/ESP/EIP and every byte of the block. `--mutation-check` plants one defect at
a time in the model: `type_check_dropped`, `room_zero_goes_on`, `mode_one_rejected`,
`mode_five_rejected`, `mode_check_dropped`, `mode_read_from_the_wrong_offset`, `stack_words_swapped`,
`sender_type_wrong`, `unit_not_passed_to_the_sender`, `edi_not_restored`, `early_exit_answer_zeroed`,
`unit_flags_touched` and `stack_imbalanced`.

The unit's type is never written here, so no case has one the call changes; the block is compared
whole against the bytes planted before the call, and ESI is expected back as 0 for a null unit or
the planted unit address otherwise.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x463B80
ROOM_GETTER = 0x620BB0           # (one stack word, a unit); answers its room or 0
MESSAGE_SENDER = 0x461250        # (ECX a message, EDX a unit, two stack words); ret 8
PLAYER_TYPE = 0                  # the word at +0 that makes a unit a player
MODE_OFF = 0x10                  # the mode this function reads
OTHER_WORD_OFF = 0x14            # another word of the unit, planted beside it
TYPE_WORD_OFF = 0x0              # the word that makes a unit a player
OTHER_WORD = 0xFEEDFACE          # what is planted there, so a wrong offset reads something else
MESSAGE = 7                      # what it hands the sender
WORD_ONE = 1                     # the sender's second stack word
WORD_ZERO = 0                    # and its first
SENDING_MODES = (1, 5)           # the two modes that send
BLOCK_SIZE = 0x80

MASK32 = 0xFFFFFFFF
ROOM_ANSWER = 0xD00DF00D         # what a hooked room getter answers for one case
SENDER_ANSWER = 0x5EEDBEEF       # and what the sender answers, which is all this returns
# Registers a caller leaves behind. This function saves EDI on the path that goes on.
INCOMING_EAX = 0x1D2ADA
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x463B80A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a unit holds before the call: this function writes none of them."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """A unit's type and mode, what its room getter answers and what the sender answers."""

    def __init__(self, kind=PLAYER_TYPE, mode=1, room=ROOM_ANSWER, sender_answer=SENDER_ANSWER,
                 null_unit=False):
        self.kind = kind & MASK32
        self.mode = mode & MASK32
        self.room = room & MASK32
        self.sender_answer = sender_answer & MASK32
        self.null_unit = null_unit

    def __repr__(self):
        unit = "null" if self.null_unit else f"type {self.kind:#x}"
        return f"{unit}, mode={self.mode:#x}, room={self.room:#x}, sender={self.sender_answer:#x}"


class Rig:
    """One emulator; both callees are hooked so their arguments can be read off."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        self.room = ROOM_ANSWER
        self.sender_answer = SENDER_ANSWER
        # The unit goes on the stack for the room getter and two words for the sender.
        self.machine.hook(ROOM_GETTER, lambda current: self.on_room(current), 1)
        self.machine.hook(MESSAGE_SENDER, lambda current: self.on_send(current), 2)

    def on_room(self, machine):
        self.events += (("room", machine.arg(0)),)
        return self.room

    def on_send(self, machine):
        self.events += (("send", machine.mu.reg_read(UC_X86_REG_ECX),
                         machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)),)
        return self.sender_answer

    def run(self, case):
        """Plant the unit and call FUN_00463b80 with it."""
        machine = self.machine
        unit = machine.alloc(BLOCK_SIZE + 16)
        data = bytearray(fill(BLOCK_SIZE, 0x2A))
        for offset, word in ((TYPE_WORD_OFF, case.kind), (MODE_OFF, case.mode),
                             (OTHER_WORD_OFF, OTHER_WORD)):
            data[offset:offset + 4] = (word & MASK32).to_bytes(4, "little")
        unit_before = bytes(data)
        machine.mu.mem_write(unit, unit_before)

        self.events = ()
        self.room = case.room
        self.sender_answer = case.sender_answer
        eax = machine.call(FUNC, regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX,
                                       "esi": 0 if case.null_unit else unit,
                                       "edi": INCOMING_EDI, "ebp": INCOMING_EBP}, limit=1000)
        read = machine.mu.reg_read
        return {
            "unit": unit,
            "unit_before": unit_before,
            "events": self.events,
            "eax": eax,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "unit_after": bytes(machine.read(unit, BLOCK_SIZE)),
        }


# No stack words of its own: every path ends on a plain ret with the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def mode_word(case, mutation=None):
    """The word this function reads as the mode: +0x10 of the unit, or another one for a mutant."""
    if case.null_unit:
        return 0                                   # a null unit never gets that far in reality
    return OTHER_WORD if mutation == "mode_read_from_the_wrong_offset" else case.mode


def model(case, got, mutation=None):
    """What it does: nothing unless the unit is there and of the player type; then, with a room and a
    mode of 1 or 5, message 7 goes to the sender with the unit and the words 0 and 1. EDI comes back
    as it went in and EAX holds what the last step left."""
    mode = mode_word(case, mutation)
    asks_room = not case.null_unit and case.kind == PLAYER_TYPE
    if mutation == "type_check_dropped":               # one that skips the player test
        asks_room = not case.null_unit
    sends = (asks_room and case.room != 0 and mode in SENDING_MODES)
    if mutation == "type_check_dropped":               # one that skips the player test
        sends = asks_room and case.room != 0 and mode in SENDING_MODES
    elif mutation == "room_zero_goes_on":              # one that ignores the room answer
        sends = asks_room and mode in SENDING_MODES
    elif mutation == "mode_one_rejected":
        sends = (not case.null_unit and case.kind == PLAYER_TYPE and case.room != 0
                 and mode == 5)
    elif mutation == "mode_five_rejected":
        sends = (not case.null_unit and case.kind == PLAYER_TYPE and case.room != 0
                 and mode == 1)
    elif mutation == "mode_check_dropped":             # one that sends for every mode
        sends = not case.null_unit and case.kind == PLAYER_TYPE and case.room != 0

    events = (("room", got["unit"]),) if asks_room else ()
    if sends:
        first, second = WORD_ZERO, WORD_ONE
        message, unit = MESSAGE, (0 if case.null_unit else got["unit"])
        if mutation == "stack_words_swapped":
            first, second = WORD_ONE, WORD_ZERO
        elif mutation == "sender_type_wrong":
            message = MESSAGE - 1
        elif mutation == "unit_not_passed_to_the_sender":
            unit = 0
        events += (("send", message, unit, first, second),)

    return {
        "events": events,
        "eax": answer(case, mode, sends, mutation),
        "ecx": message_register(case, sends, mutation),
        "edx": unit_register(got, case, sends, mutation),
        "ebx": INCOMING_EBX,
        "esi": 0 if case.null_unit else got["unit"],
        "edi": INCOMING_EDI if mutation != "edi_not_restored" else (mode & MASK32),
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
        "eip": emu.RET_MAGIC,
        "unit_after": _block(got, case, mutation),
    }


def answer(case, mode, sends, mutation=None):
    """EAX on the way out: what came in on an early exit, the room answer when there is none, the
    mode minus five for another mode and the sender's answer past that."""
    if case.null_unit or case.kind != PLAYER_TYPE:
        return INCOMING_EAX if mutation != "early_exit_answer_zeroed" else 0
    if case.room == 0:
        return case.room
    if mode in SENDING_MODES:
        return case.sender_answer
    return (mode - 5) & MASK32


def message_register(case, sends, mutation=None):
    """ECX at the end is the message only on a case that sends; before that it is what came in."""
    if not sends or case.null_unit:
        return 0
    return MESSAGE - 1 if mutation == "sender_type_wrong" else MESSAGE


def unit_register(got, case, sends, mutation=None):
    if not sends:
        return 0
    return 0 if (case.null_unit or mutation == "unit_not_passed_to_the_sender") else got["unit"]


def _block(got, case, mutation=None):
    """The unit's bytes afterwards: unchanged from the planted block; a port that touches it shows."""
    data = bytearray(got["unit_before"])
    if mutation == "unit_flags_touched":               # one that writes into the unit as well
        at = OTHER_WORD_OFF
        data[at:at + 4] = ((mode_word(case) if not case.null_unit else 0) & MASK32).to_bytes(4, "little")
    return bytes(data)


MUTATIONS = (
    "type_check_dropped", "room_zero_goes_on", "mode_one_rejected", "mode_five_rejected",
    "mode_check_dropped", "mode_read_from_the_wrong_offset", "stack_words_swapped",
    "sender_type_wrong", "unit_not_passed_to_the_sender", "edi_not_restored",
    "early_exit_answer_zeroed", "unit_flags_touched", "stack_imbalanced",
)

KEYS = ("events", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip", "unit_after")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={_short(got[key])} want={_short(want[key])}")
    return None


def _short(value):
    """A value's ends, so a block difference still reads on one line."""
    if isinstance(value, (bytes, bytearray)):
        head, tail = bytes(value[:8]).hex(), bytes(value[-8:]).hex()
        return f"<{len(value)} bytes {head}...{tail}>"
    return repr(value)


def fixed_cases():
    """Both modes that send, the ones around them, no room and no unit."""
    return (
        Case(mode=1),                              # Neutral sends message 7
        Case(mode=5),                              # and so does TownNeutral
        Case(mode=0),                              # any other mode leaves EAX at mode − 5
        Case(mode=2),
        Case(mode=4),                              # the mode just below 5
        Case(mode=MASK32),                         # one read as negative
        Case(kind=1),                              # not a player: nothing happens
        Case(kind=2),
        Case(room=0, mode=1),                      # no room, so nothing is sent
        Case(room=0, kind=1),
        Case(null_unit=True, mode=1),              # no unit at all
        Case(null_unit=True, kind=3),
    )


def random_case(rng):
    return Case(
        kind=rng.choice((PLAYER_TYPE, PLAYER_TYPE, 1, 2, rng.getrandbits(32))),
        mode=rng.choice((0, 1, 2, 4, 5, 6, MASK32, rng.getrandbits(32))),
        room=rng.choice((0, ROOM_ANSWER, rng.getrandbits(32))),
        sender_answer=rng.choice((SENDER_ANSWER, 0, 1, rng.getrandbits(32))),
        null_unit=rng.random() < 0.15,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} player_mode_message")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
