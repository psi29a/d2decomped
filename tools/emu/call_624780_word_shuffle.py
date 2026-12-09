# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_006248b0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python call_624780_word_shuffle.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006248b0

`FUN_006248b0` (`0x6248b0..0x6248dc`, 45 bytes, `DumpBytes 0x6248b0 0x6248dd 0x2d`,
2026-12-09):

    006248b0  PUSH EBP                       ; 55
    006248b1  MOV EBP,ESP                    ; 8b ec
    006248b3  MOV EAX,[EBP+0x20]             ; 8b 45 20
    006248b6  MOV ECX,[EBP+0x18]             ; 8b 4d 18
    006248b9  MOV EDX,[EBP+0x14]             ; 8b 55 14
    006248bc  PUSH EBX                       ; 53
    006248bd  MOV EBX,[EBP+0x1c]             ; 8b 5d 1c
    006248c0  PUSH EAX                       ; 50
    006248c1  MOV EAX,[EBP+0x10]             ; 8b 45 10
    006248c4  PUSH ECX                       ; 51
    006248c5  MOV ECX,[EBP+0xc]              ; 8b 4d 0c
    006248c8  PUSH EDX                       ; 52
    006248c9  MOV EDX,[EBP+0x8]              ; 8b 55 08
    006248cc  PUSH EAX                       ; 50
    006248cd  PUSH ECX                       ; 51
    006248ce  MOV ECX,[EBP+0x24]             ; 8b 4d 24
    006248d1  PUSH EDX                       ; 52
    006248d2  LEA EDX,[EBP+0x28]             ; 8d 55 28
    006248d5  CALL 0x00624780                ; e8 a6 fe ff ff
    006248da  POP EBX                        ; 5b
    006248db  POP EBP                        ; 5d
    006248dc  RET                            ; c3

Nine stack words arrive and a bare `RET` gives them back, so the caller cleans
them. Six of the nine are pushed for the call, in the order `[EBP+0x20]`,
`[EBP+0x18]`, `[EBP+0x14]`, `[EBP+0x10]`, `[EBP+0xc]`, `[EBP+0x8]`, which reads
back as words 0, 1, 2, 3, 4 and 6 of the incoming list; word 5 stays in `EBX`,
which the frame saves and `POP EBX` restores, word 7 moves into `ECX`, and word 8
is passed by address through `LEA EDX,[EBP+0x28]`, the slot of the ninth word.
`FUN_00624780` takes the six words and ends on `RET 0x18` at `0x6248a9`, the one
`RET` in `0x624780..0x6248b0`, so the callee cleans the six and the hook takes 6
stack words; collision.md:772 reads that callee as the log line `FUN_006248e0`
runs inside the critical section `0x96ca30`. The answer of the call is what this
function gives back in `EAX`.

XrefsTo (2026-12-09) lists no call site for `FUN_006248b0`.

The observables of a case: the hook event (the six words the call carried, in the
order the callee sees them, with `ECX` and `EDX`), the 0x30-byte stack region
under the entry ESP, which after the call holds the return address the `CALL`
left, the six pushed words, the saved `EBX` and the saved `EBP`, the 40 bytes at
and above the entry ESP (`RET_MAGIC` and the nine argument words, which nothing
writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the bare `RET`
leaves and `EIP == emu.RET_MAGIC`. The fixed cases give the nine words nine
different values and then repeat that list with words 0, 5, 7 and 8 set to 0 and
to 1, so a pushed word taken from the wrong slot, a word left in `EBX` instead of
pushed, a register argument lost and an address passed as a value all differ.

`--mutation-check` plants one defect at a time in the model: the call
(`call_not_made`, `push_order_reversed`, `first_push_is_word_five`,
`answer_is_zero`), the register arguments (`word_seven_lost`,
`word_seven_is_word_six`, `ninth_passed_as_value`, `ninth_address_off_by_four`),
the registers and ESP (`ebx_not_restored`, `esi_not_kept`, `edi_is_zero`,
`ebp_not_restored`, `esp_off_by_four`), the stack words (`saved_ebp_word_missing`,
`saved_ebx_word_missing`, `call_return_word_missing`, `argument_word_clobbered`,
`pushed_word_clobbered`).

`d2d` has no counterpart of this wrapper (not compared).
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

FUNC = 0x6248B0
NAME = "call_624780_word_shuffle"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALLEE = 0x624780                          # the log line, RET 0x18 at 0x6248a9
CALLEE_STACK = 6
STOCK_AT, STOCK = FUNC, "558bec8b45208b4d188b5514"
CALL_AT, CALL_BYTES = FUNC + 0x22, "8d5528e8a6feffff"
TAIL_AT, TAIL = FUNC + 0x2A, "5b5dc3"
RETURN_ADDRESS = FUNC + 0x2A               # the word the CALL at 0x6248d5 leaves
ARGC = 9
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x30                              # the stack region under the entry ESP
PUSH_ORDER = (6, 4, 3, 2, 1, 0)            # the words the six PUSH take, first pushed first
PUSH_SLOTS = (0x24, 0x20, 0x1C, 0x18, 0x14, 0x10)   # where those pushes land in the window
RETWORD = 0x0C                             # where the CALL leaves its return word
SAVED_EBX, SAVED_EBP = 0x28, 0x2C          # the two register saves in the window
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the arguments
NINTH_SLOT = ENTRY_ESP + 4 + 4 * 8        # what LEA EDX,[EBP+0x28] points at
ESP_AFTER_RET = ENTRY_ESP + 4             # the bare RET pops the return word only
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(words, answer, seed): nine different words, then the same list with the
    word that stays in EBX, the register word and the by-address word on 0 and on
    1, so a slot taken from the wrong place differs."""
    base = [0x11111111, 0x22222222, 0x33333333, 0x44444444, 0x55555555,
            0x66666666, 0x77777777, 0x88888888, 0x99999999]
    rows = [(list(base), 0x5A5A5A5A, 0)]
    for index in (0, 5, 7, 8):
        low = list(base)
        low[index] = 0
        rows.append((low, 0x5B5B5B5B + index, index + 1))
        high = list(base)
        high[index] = 1
        rows.append((high, 0x5C5C5C5C + index, index + 5))
    return rows


def random_case(rng):
    """Nine random words, one of them repeated twice now and then so a swapped
    slot shows as a duplicate."""
    words = [rng.getrandbits(32) for _ in range(ARGC)]
    if rng.randrange(4) == 0:
        words[rng.randrange(ARGC)] = words[rng.randrange(ARGC)]
    return (words, 0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


class Rig:
    """One emulator with the log line hooked; each case refills the stack region
    under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (CALL_AT, CALL_BYTES, "call"),
                                (TAIL_AT, TAIL, "tail")):
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.answer = 0
        machine.hook(CALLEE, self.on_callee, CALLEE_STACK)

    def on_callee(self, machine):
        """Record the six words and the two registers the call carried."""
        self.seen += (("call", machine.arg(0), machine.arg(1), machine.arg(2),
                       machine.arg(3), machine.arg(4), machine.arg(5),
                       machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX)),)
        return self.answer

    def run(self, case):
        """(words, answer, seed): call the function and read back what it did and
        left behind."""
        (words, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen, self.answer = (), answer
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, *words, ecx=incoming["ecx"], edx=incoming["edx"],
                     regs={name: incoming[name] for name in ("eax", "ebx", "esi",
                                                              "edi", "ebp")},
                     limit=CALL_LIMIT)
        result = {"calls": self.seen,
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def pushed_order(mutation=None):
    """The incoming word indices the six PUSH instructions take, first pushed
    first, which is the order they land at descending addresses."""
    if mutation == "push_order_reversed":
        return (0, 1, 2, 3, 4, 6)
    if mutation == "first_push_is_word_five":
        return (5, 4, 3, 2, 1, 0)
    return PUSH_ORDER


def carried_words(words, mutation=None):
    """The six words the callee sees, lowest address first: the pushes come back
    off the stack in the reverse of the order they went on."""
    return tuple(words[index] for index in reversed(pushed_order(mutation)))


def frame_image(seed, words, incoming, called, mutation=None):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the saved EBP and the saved EBX the frame writes, the six pushed words and,
    on the called path, the return address the CALL leaves."""
    data = bytearray(pattern(WINDOW, seed))
    if called:
        if mutation != "call_return_word_missing":
            data[RETWORD:RETWORD + 4] = dword(RETURN_ADDRESS)
        for slot, index in zip(PUSH_SLOTS, pushed_order(mutation)):
            data[slot:slot + 4] = dword(words[index])
        if mutation == "pushed_word_clobbered":
            data[PUSH_SLOTS[0]:PUSH_SLOTS[0] + 4] = dword(0)
    if mutation != "saved_ebp_word_missing":
        data[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_ebx_word_missing":
        data[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
    return bytes(data)


def above_image(words, clobber=None):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine argument words, which the function reads and leaves."""
    data = dword(emu.RET_MAGIC)
    for index, value in enumerate(words):
        data += dword(0 if clobber == index else value)
    return data


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the answer of the callee is an input of the model, never read back from the
    hook."""
    (words, answer, seed) = case
    incoming = incoming_of(seed)
    called = mutation != "call_not_made"
    calls = ()
    seventh, ninth = words[7], NINTH_SLOT
    if mutation == "word_seven_lost":
        seventh = incoming["ecx"]
    elif mutation == "word_seven_is_word_six":
        seventh = words[6]
    if mutation == "ninth_passed_as_value":
        ninth = words[8]
    elif mutation == "ninth_address_off_by_four":
        ninth = NINTH_SLOT - 4
    if called:
        calls = (("call",) + carried_words(words, mutation) + (seventh, ninth),)
    eax = answer if called else incoming["eax"]
    if mutation == "answer_is_zero":
        eax = 0
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp += 4
    return {
        "calls": calls,
        "frame": frame_image(seed, words, incoming, called, mutation),
        "above": above_image(words, clobber=0 if mutation == "argument_word_clobbered" else None),
        "eax": eax,
        "ebx": 0 if mutation == "ebx_not_restored" else incoming["ebx"],
        "ecx": seventh,
        "edx": ninth,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_is_zero" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": esp,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("call_not_made", "push_order_reversed", "first_push_is_word_five",
             "answer_is_zero", "word_seven_lost", "word_seven_is_word_six",
             "ninth_passed_as_value", "ninth_address_off_by_four",
             "ebx_not_restored", "esi_not_kept", "edi_is_zero", "ebp_not_restored",
             "esp_off_by_four", "saved_ebp_word_missing", "saved_ebx_word_missing",
             "call_return_word_missing", "argument_word_clobbered",
             "pushed_word_clobbered")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[2]:02x} {key}: "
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