# SPDX-License-Identifier: GPL-3.0-or-later
"""The file-map wrapper of game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python file_map_wrapper.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00516c80

`FUN_00516c80` (25 bytes, 0x516c80..0x516c98) takes one 32-bit word on the
stack and passes it, with the incoming ECX and the incoming EDX behind a
pointer, to `FUN_00516ac0` — the helper win32.tsv:85 lists with CreateFileA,
CreateFileMappingA and MapViewOfFile — and answers with the callee's EAX:

    00516c80  PUSH EBP                        ; 55
    00516c81  MOV EBP,ESP                     ; 8b ec
    00516c83  PUSH ECX                        ; 51
    00516c84  MOV EAX,[EBP + 0x8]             ; 8b 45 08      x, the stack argument
    00516c87  MOV [EBP - 0x4],EDX             ; 89 55 fc      the incoming EDX in a slot
    00516c8a  PUSH EAX                        ; 50            the argument word
    00516c8b  LEA EDX,[EBP - 0x4]             ; 8d 55 fc      EDX = &slot
    00516c8e  CALL 0x00516ac0                 ; e8 2d fe ff ff
    00516c93  MOV ESP,EBP                     ; 8b e5
    00516c95  POP EBP                         ; 5d
    00516c96  RET 0x4                         ; c2 04 00

The argument reaches the callee twice: in `EAX` and as the stack word the
`PUSH EAX` leaves at `[ESP + 4]` of the callee's frame. The incoming `EDX`
lands in the slot `[EBP - 0x4]` and the callee receives the slot's address,
so it can read and update the word through the pointer; nothing reads the
slot back after the call and `MOV ESP, EBP` drops the frame whatever the
callee left on the stack. The `PUSH ECX` has no register effect: the word it pushes
is the one the `EDX` store overwrites, and with the `PUSH EAX` it places the
callee's frame 16 bytes below the entry `ESP`. The callee's EAX answer passes
through untouched; `PUSH EBP` / `POP EBP` keep `EBP`; the `LEA` of `0x516c8b`
overwrites the incoming `EDX` with the slot pointer and nothing restores it,
so `EDX` leaves holding the slot pointer (the callee may clobber it, EDX
being volatile across the `CALL`); the other four registers keep the values
they went in with; the `RET 0x4` leaves `ESP` 8 bytes above the entry `ESP`.
`XrefsTo 0x516c80` on 2026-12-09 lists no reference.

The callee's own body is not run: the oracle hooks it (names.tsv has no row
for 00516ac0 yet). The hook reads the call site (the return word at `[ESP]`),
the stack word at `[ESP + 4]`, the word the `EDX` pointer names and the seven
registers read with `reg_read`, records them as one event, writes the
case's slot word through the pointer when the case carries one, and returns
the case's answer, which the stub puts in `EAX` and returns on. It writes no
register of its own, so the seven the case reads after the return are the
seven the function left: the answer in `EAX`, the slot pointer in `EDX` and
the incoming values in the other five.

The observables of a case: the hook event (the callee, the return address,
the `ESP` at the call, the stack word, the slot word and the seven
registers), the seven registers after the return, `ESP`, `EIP ==
emu.RET_MAGIC`, the 0x40 bytes below and at the entry `ESP` (the frame the
wrapper built — the return word, the argument, the slot and the saved `EBP`
— plus the slot write when the case carries one, and the caller's words
above), and a heap buffer the wrapper must not touch.

The fixed cases walk twenty word values (0, -1, 1, the word edges, the float
patterns 1.0, 2.0 and the smallest positive normal, +-inf, a quiet NaN, a
signalling NaN and mixed byte patterns), each with its own answer, its own
seed and registers that keep `EAX` apart from both; seven of them carry a
slot word the hooked callee writes through the pointer. The random cases
draw any dword and carry a slot word now and then.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x516C80
NAME = "file_map_wrapper"
CALLEE = 0x516AC0                    # the file-map helper, win32.tsv:85
SITE = 0x516C93                      # the word the CALL of 0x516c8e pushes
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec518b45088955fc508d55fce82dfeffff8be55dc20400")
MASK = 0xFFFFFFFF
WINDOW = 0x40
SCRATCH = 0x80
CALL_LIMIT = 200000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8              # the return word plus the one argument
SLOT = ENTRY_ESP - 8                 # the [EBP - 0x4] slot the EDX store writes
FRAME = ENTRY_ESP - 16               # the ESP the CALL leaves at the callee
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
WORDS = (0x00000000, 0xFFFFFFFF, 0x00000001, 0x80000000, 0x7FFFFFFF,
         0x3F800000, 0x40000000, 0x00800000, 0x7F800000, 0xFF800000,
         0x7FC00000, 0x7FA00000, 0x80000001, 0x00000002, 0x55555555,
         0xAAAAAAAA, 0x0F0F0F0F, 0xF0F0F0F0, 0x12345678, 0xDEADBEEF)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(index, word, answer):
    """The registers the case hands the function: an EAX apart from both the
    argument and the answer, one distinct value per register."""
    return {"eax": (word ^ 0x5A5A5A5A ^ (index << 3) ^ (answer >> 5)) & MASK,
            "ebx": 0x0C000000 + index, "ecx": 0x20000000 + index,
            "edx": 0x60000000 + index, "esi": 0x40000000 + index,
            "edi": 0x10000000 + index, "ebp": 0x7FFE0000 + index}


def fixed_cases():
    """Twenty words from the boundary patterns, each with its own answer, its
    own seed and registers; every third case carries a slot word."""
    cases = []
    for index, word in enumerate(WORDS):
        answer = (0x3F000000 + 0x10101 * index) & MASK
        incoming = incoming_of(index, word, answer)
        slot_write = (0x11111111 + 0x010101 * index) & MASK if index % 3 == 0 else None
        cases.append((word, answer, incoming, slot_write, index + 5))
    return cases


def random_case(rng):
    """A random word and answer, a slot word now and then, and random
    registers."""
    word = rng.choice(WORDS) if rng.randrange(4) == 0 else rng.getrandbits(32)
    answer = rng.getrandbits(32)
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    incoming["eax"] = (answer ^ rng.getrandbits(32) ^ word) & MASK
    slot_write = rng.getrandbits(32) if rng.randrange(3) == 0 else None
    return (word, answer, incoming, slot_write, rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs
    only: the answer and the slot word are inputs of the model, never values
    read back from the hook."""
    (word, answer, incoming, slot_write, seed) = case
    event = [CALLEE, SITE, FRAME - ENTRY_ESP, word, incoming["edx"],
             incoming["ecx"], SLOT, word, incoming["ebx"], incoming["esi"],
             incoming["edi"], ENTRY_ESP - 4]
    if mutation == "event_site_off_by_one":
        event[1] = SITE + 1
    elif mutation == "event_esp_delta_zero":
        event[2] = 0
    elif mutation == "event_esp_delta_off_by_four":
        event[2] = FRAME - ENTRY_ESP + 4
    elif mutation == "event_argument_is_zero":
        event[3] = 0
    elif mutation == "event_ecx_is_zero":
        event[5] = 0
    elif mutation == "event_ebp_is_incoming":
        event[11] = incoming["ebp"]
    elif mutation == "event_eax_is_incoming":
        event[7] = incoming["eax"]
    elif mutation == "event_edx_off_by_four":
        event[6] = ENTRY_ESP - 4
        event[4] = incoming["ebp"]
    elif mutation == "event_edx_off_by_four_up":
        event[6] = ENTRY_ESP - 12
        event[4] = word
    elif mutation == "event_slot_word_is_ecx":
        event[4] = incoming["ecx"]
    events = () if mutation == "event_not_recorded" else (tuple(event),)

    kept = dict(incoming)
    kept["eax"] = answer
    kept["edx"] = SLOT               # the LEA overwrites it and nothing restores it
    if mutation == "edx_is_incoming":
        kept["edx"] = incoming["edx"]
    elif mutation == "eax_is_incoming":
        kept["eax"] = incoming["eax"]
    elif mutation == "eax_is_zero":
        kept["eax"] = 0
    elif mutation == "eax_is_argument":
        kept["eax"] = word
    elif mutation == "ecx_not_kept":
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

    below = bytearray(pattern(WINDOW, seed))
    base = WINDOW - 16
    below[base:base + 4] = dword(SITE)          # the word the CALL pushed
    below[base + 4:base + 8] = dword(word)      # the PUSH EAX word
    slot_value = incoming["edx"]
    if slot_write is not None and mutation != "slot_write_lost":
        slot_value = slot_write
    if mutation == "ecx_slot_keeps_ecx":
        slot_value = incoming["ecx"]
    below[base + 8:base + 12] = dword(slot_value)   # the PUSH ECX word, overwritten
    below[base + 12:base + 16] = dword(incoming["ebp"])
    clean = pattern(WINDOW, seed)
    if mutation == "saved_ebp_missing":
        below[base + 12:base + 16] = clean[base + 12:base + 16]
    elif mutation == "argument_word_missing":
        below[base + 4:base + 8] = clean[base + 4:base + 8]
    elif mutation == "site_word_missing":
        below[base:base + 4] = clean[base:base + 4]
    elif mutation == "below_written":
        below[base + 12:base + 16] = dword(answer)

    above = bytearray(pattern(WINDOW, (seed + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    above[4:8] = dword(word)
    if mutation == "above_caller_written":
        above[8:12] = dword(answer)

    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]

    esp = ENTRY_ESP + 8        # the RET 0x4 pops the return word and the argument
    if mutation == "esp_off_by_four":
        esp -= 4
    elif mutation == "esp_off_by_eight":
        esp -= 8

    result = {"events": events, "below": bytes(below), "above": bytes(above),
              "scratch": scratch, "esp": esp}
    result.update(kept)
    return result


OBSERVABLES = ("events", "below", "above", "scratch", "esp") + REGISTERS

MUTATIONS = ("event_not_recorded", "event_site_off_by_one", "event_esp_delta_zero",
             "event_esp_delta_off_by_four", "event_argument_is_zero",
             "event_ecx_is_zero", "event_ebp_is_incoming", "event_eax_is_incoming",
             "event_edx_off_by_four", "event_edx_off_by_four_up",
             "event_slot_word_is_ecx", "edx_is_incoming", "eax_is_incoming",
             "eax_is_zero",
             "eax_is_argument", "ecx_not_kept", "edx_not_kept", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept", "saved_ebp_missing",
             "ecx_slot_keeps_ecx", "slot_write_lost", "argument_word_missing",
             "site_word_missing", "below_written", "above_caller_written",
             "heap_written", "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "scratch"):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with the callee hooked; each case re-rolls the answer, the
    word, the frame and the sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        self.current = None
        self.events = ()
        machine.hook(CALLEE, lambda emu_obj: self.on_call(emu_obj), 0)
        self.scratch = machine.alloc(SCRATCH)

    def on_call(self, machine):
        """The hooked callee: record the call site, the stack word, the slot
        word and the registers, write the case's slot word through the
        pointer, and answer with the case's answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        site = machine.r32(esp)
        stack_word = machine.r32(esp + 4)
        slot = mu.reg_read(UC_X86_REG_EDX)
        slot_word = machine.r32(slot)
        self.events += ((CALLEE, site, esp - ENTRY_ESP, stack_word, slot_word,
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        (_, answer, _, slot_write, _) = self.current
        if slot_write is not None:
            machine.w32(slot, slot_write)
        return answer        # the hook leaves the registers alone

    def run(self, case):
        """(word, answer, incoming, slot_write, seed): set the state, call the
        function with its argument word, and return what it did and left
        behind."""
        machine = self.machine
        mu = machine.mu
        (_, _, _, _, seed) = case
        self.events = ()
        self.current = case
        machine.mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        machine.mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        (word, _, incoming, _, _) = case
        machine.call(FUNC, word, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events,
                  "below": bytes(machine.read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(machine.read(ENTRY_ESP, WINDOW)),
                  "scratch": bytes(machine.read(self.scratch, SCRATCH)),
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
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ENTRY_ESP + 8:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ENTRY_ESP + 8:08x}")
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