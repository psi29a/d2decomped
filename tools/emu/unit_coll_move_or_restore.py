# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0064ef10 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_coll_move_or_restore.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0064ef10

`FUN_0064ef10` (`0x64ef10..0x64ef92`, 130 bytes, `DumpBytes 0x64ef10 0x64ef93 0x10`,
2026-12-09):

    0064ef10  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0064ef13  PUSH ECX; PUSH EBX                 ; 51 53
    0064ef15  MOV EBX,[EBP+0x18]                 ; 8b 5d 18   arg4, the pattern
    0064ef18  PUSH ESI; PUSH EDI                 ; 56 57
    0064ef1a  MOV EDI,ECX                        ; 8b f9      the unit, kept in EDI
    0064ef1c  TEST EDI,EDI                       ; 85 ff
    0064ef1e  MOV [EBP-0x4],EDX                  ; 89 55 fc   keeps EDX over the saved ECX
    0064ef21  JZ 0x0064ef33                      ; 74 10      no unit, no clear
    0064ef23  MOV EAX,[EBP+0x1c]                 ; 8b 45 1c   arg5, the bits
    0064ef26  MOV ECX,[EBP+0x8]                  ; 8b 4d 08   arg0
    0064ef29  PUSH EAX; PUSH EBX; PUSH ECX       ; 50 53 51
    0064ef2c  PUSH EDX; PUSH EDI                 ; 52 57      EDX then the unit
    0064ef2e  CALL 0x0064ec10                    ; e8 dd fc ff ff   the pattern clear, RET 0x14
    0064ef33  MOV EDX,[EBP+0x20]                 ; 8b 55 20   arg6, the mask
    0064ef36  MOV EAX,[EBP+0x14]                 ; 8b 45 14   arg3
    0064ef39  MOV ECX,[EBP+0x10]                 ; 8b 4d 10   arg2
    0064ef3c  PUSH EDX                           ; 52
    0064ef3d  MOV EDX,[EBP+0xc]                  ; 8b 55 0c   arg1
    0064ef40  PUSH EBX; PUSH EAX; PUSH ECX       ; 53 50 51
    0064ef43  PUSH EDX                           ; 52
    0064ef44  CALL 0x0064d910                    ; e8 c7 e9 ff ff   unit_blocked_at, RET 0x14
    0064ef49  MOV ESI,EAX                        ; 8b f0      the answer, kept in ESI
    0064ef4b  TEST ESI,ESI                       ; 85 f6
    0064ef4d  JNZ 0x0064ef70                     ; 75 21      blocked goes to the other arm
    0064ef4f  MOV EAX,[EBP+0x1c]                 ; 8b 45 1c   arg5
    0064ef52  MOV ECX,[EBP+0x14]                 ; 8b 4d 14   arg3
    0064ef55  MOV EDX,[EBP+0x10]                 ; 8b 55 10   arg2
    0064ef58  PUSH EAX                           ; 50
    0064ef59  MOV EAX,[EBP+0xc]                  ; 8b 45 0c   arg1
    0064ef5c  PUSH EBX; PUSH ECX; PUSH EDX       ; 53 51 52
    0064ef5f  PUSH EAX                           ; 50
    0064ef60  CALL 0x0064ea90                    ; e8 2b fb ff ff   grid_set_pattern_bits, RET 0x14
    0064ef65  POP EDI; MOV EAX,ESI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x1c
    0064ef70  TEST EDI,EDI                       ; 85 ff      the other arm, still needs a unit
    0064ef72  JZ 0x0064ef87                      ; 74 13
    0064ef74  MOV ECX,[EBP+0x1c]                 ; 8b 4d 1c   arg5
    0064ef77  MOV EDX,[EBP+0x8]                  ; 8b 55 08   arg0
    0064ef7a  MOV EAX,[EBP-0x4]                  ; 8b 45 fc   the kept EDX
    0064ef7d  PUSH ECX; PUSH EBX; PUSH EDX       ; 51 53 52
    0064ef80  PUSH EAX; PUSH EDI                 ; 50 57      EDX then the unit
    0064ef82  CALL 0x0064ea90                    ; e8 09 fb ff ff   grid_set_pattern_bits, RET 0x14
    0064ef87  POP EDI; MOV EAX,ESI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x1c

Seven stack words and `RET 0x1c`. The unit is the incoming `ECX`, kept in `EDI`;
the incoming `EDX` is kept in the frame slot at `[EBP-0x4]` over the `PUSH ECX`
the prologue left there; `arg4` is kept in `EBX`. Read as the callees see it, the
unit's own subtile is (the unit, the kept `EDX` as x, `arg0` as y) and the target
subtile is (`arg1`, `arg2`, `arg3`), with `arg4` the pattern, `arg5` the bits of
the stamps and `arg6` the mask of the test. `FUN_0064ec10` is the pattern clear of
collision.md "The stamp family" and `FUN_0064ea90` the set by unit pattern;
`FUN_0064d910` is `unit_blocked_at` (names.tsv:2771).

So a unit's pattern is first lifted off its own subtile, the target subtile is
tested with `unit_blocked_at`, and the answer is kept in `ESI`. When the target is
free the pattern is stamped there with `arg5` as the bits; when the target is
blocked the pattern goes back on the unit's own subtile, the same five words the
clear took, and only when there is a unit — with no unit and a blocked target
nothing is stamped. The function answers the test (`EAX` is `ESI` on both tails).

XrefsTo (2026-12-09) gives one call site, `FUN_00650ca0` at `0x650cfe`, an
unconditional call.

The three callees are hooked, so the oracle checks this function's own control flow
and argument shuffle and leaves the callees' bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of the calls made with the registers and the five stack words each carried,
the 0x28 bytes the frame leaves under the entry ESP, where the five words the last
call pushed sit at - 0x28 .. - 0x18 and the saved `EDI`, `ESI`, `EBX` and the kept
`EDX` come back at - 0x14, - 0x10, - 0xc and - 0x8, the saved `EBP` at - 0x4, the
32 bytes at and above the entry ESP (`RET_MAGIC` and the seven stack words, which
nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the
`RET 0x1c` leaves and `EIP == emu.RET_MAGIC`. The fixed cases take a null unit, a
free target, a blocked target with a unit, a blocked target with no unit, a pattern
of 0 and wide dwords, so a call made on the wrong arm and a word taken from another
argument all differ.

`--mutation-check` plants one defect at a time in the model: the arms
(`clear_called_without_a_unit`, `null_unit_still_restores`,
`blocked_call_skipped`, `restore_call_skipped`, `free_arm_set_skipped`), the words
each call carries (`clear_p2_is_arg1`, `clear_drops_arg5`, `clear_gets_arg4_as_ecx`,
`blocked_p0_is_arg0`, `blocked_drops_arg6`, `blocked_ecx_is_arg3`,
`free_set_p0_is_arg0`, `free_set_drops_arg5`, `restore_set_p2_is_arg1`,
`restore_drops_arg5`), the answer (`answer_is_zero`, `answer_is_the_clear`,
`answer_is_the_set`), the kept word and registers (`kept_edx_not_stored`,
`ecx_is_arg0`, `edx_is_arg0`, `ebx_not_restored`, `esi_not_restored`,
`edi_not_restored`, `ebp_not_restored`, `esp_off_by_four`) and the saved words
(`saved_edi_word_missing`, `saved_ebp_word_missing`).

`d2d` has no counterpart of this sequence (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64EF10
NAME = "unit_coll_move_or_restore"
CLEAR_CALL = 0x64EC10                 # the pattern clear of collision.md, RET 0x14
BLOCKED_CALL = 0x64D910               # unit_blocked_at, five stack words
SET_CALL = 0x64EA90                   # grid_set_pattern_bits, five stack words
STOCK = ((FUNC, "558bec51538b5d1856578bf985ff8955fc7410", "head"),
         (FUNC + 0x0E, "8955fc", "kept EDX store"),
         (FUNC + 0x1E, "e8ddfcffff", "clear call"),
         (FUNC + 0x34, "e8c7e9ffff", "blocked call"),
         (FUNC + 0x39, "8bf085f67521", "answer branch"),
         (FUNC + 0x50, "e82bfbffff", "free arm set call"),
         (FUNC + 0x55, "5f8bc65e5b8be55dc21c00", "free arm tail"),
         (FUNC + 0x60, "85ff7413", "restore arm test"),
         (FUNC + 0x72, "e809fbffff", "restore arm set call"),
         (FUNC + 0x77, "5f8bc65e5b8be55dc21c00", "restore arm tail"))
ARGC = 7
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x28                        # EBP-0x24 up to and including the saved EBP
I_LAST_P0 = 0x00
I_LAST_P1 = 0x04
I_LAST_P2 = 0x08
I_LAST_P3 = 0x0C
I_LAST_P4 = 0x10
I_SAVED_EDI = 0x14
I_SAVED_ESI = 0x18
I_SAVED_EBX = 0x1C
I_KEPT_EDX = 0x20
I_SAVED_EBP = 0x24
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the seven words
ESP_AFTER_RET = SP_INIT                   # RET 0x1c pops the return word and the seven words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 3, 5, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
ANSWERS = (0, 1, 2, 0x7FFFFFFF, M32)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def room_of(seed, unit_null):
    """The unit the call carries: the incoming `ECX`, or 0 on the null-unit cases."""
    return 0 if unit_null else incoming_of(seed)["ecx"]


def fixed_cases():
    """(arg0 .. arg6, null unit, clear answer, blocked answer, set answer, seed):
    zeros, a full run on a free target, a blocked target with a unit, a blocked
    target with no unit, a null unit on a free target, a pattern of 0 and wide
    dwords. Enumerated before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, False, 0, 0, 0, 0),
            (0x11111111, 0x22222222, 0x33333333, 1, 1, 0x1000, 2, False, 0, 0, 0x2000, 1),
            (0x44444444, 0x55555555, 0x66666666, 2, 2, 0x2000, 3, False, 1, 1, 0, 2),
            (0x77777777, 0x88888888, 0x99999999, 5, 5, 0, 0, False, 1, 1, 1, 3),
            (0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCC, 3, 3, 0x1000, 1, True, 1, 0, 1, 4),
            (0xDDDDDDDD, 0xEEEEEEEE, 0x0F0F0F0F, 0, 0, 0x2000, 3, True, 1, 0, 1, 5),
            (M32, 0x80000000, 1, M32, M32, M32, 0x80000000, False, M32, M32, 0, 6),
            (0xDDDDDDDD, 0xEEEEEEEE, 0x0F0F0F0F, 0, 0, 0x2000, 3, True, 1, 1, 1, 8))


def random_case(rng):
    """Seven words from the small domain or from anywhere in the dword range, a null
    unit once in four and the three answers from a short list."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), word(), word(), word(), word(), word(), word(),
            rng.randrange(4) == 0, rng.choice(ANSWERS), rng.choice(ANSWERS),
            rng.choice(ANSWERS), rng.getrandbits(8))


def last_words(seed, case, mutation=None):
    """The five words the last call pushed, which is the clear, the test or one of
    the two stamps depending on the arm the case takes."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, unit_null, _clear, blocked,
     _set_answer, _seed) = case
    room = room_of(seed, unit_null)
    if (blocked and (room or mutation == "null_unit_still_restores")
            and mutation != "restore_call_skipped"):
        words = (room, incoming_of(seed)["edx"], arg0, arg4, arg5)
        if mutation == "restore_set_p2_is_arg1":
            words = (room, incoming_of(seed)["edx"], arg1, arg4, arg5)
        elif mutation == "restore_drops_arg5":
            words = (room, incoming_of(seed)["edx"], arg0, arg4, 0)
        return words
    words = (arg1, arg2, arg3, arg4, arg6 if blocked else arg5)
    if blocked:
        if mutation == "blocked_p0_is_arg0":
            words = (arg0, arg2, arg3, arg4, arg6)
        elif mutation == "blocked_drops_arg6":
            words = (arg1, arg2, arg3, arg4, 0)
    elif mutation == "free_arm_set_skipped":
        words = (arg1, arg2, arg3, arg4, arg6)
    elif mutation == "free_set_p0_is_arg0":
        words = (arg0, arg2, arg3, arg4, arg5)
    elif mutation == "free_set_drops_arg5":
        words = (arg1, arg2, arg3, arg4, 0)
    return words


def frame_image(seed, case, mutation=None, saved_edi=True, saved_ebp=True,
                kept=True):
    """The stack under the entry ESP as the call should leave it: the five words
    the last call pushed at - 0x28 .. - 0x18 and, above them, the saved `EDI`,
    `ESI`, `EBX`, the kept `EDX` and the saved `EBP`."""
    incoming = incoming_of(seed)
    data = bytearray(pattern(WINDOW, seed))
    for index, word in zip((I_LAST_P0, I_LAST_P1, I_LAST_P2, I_LAST_P3, I_LAST_P4),
                           last_words(seed, case, mutation), strict=False):
        data[index:index + 4] = dword(word)
    if saved_edi:
        data[I_SAVED_EDI:I_SAVED_EDI + 4] = dword(incoming["edi"])
    data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    data[I_SAVED_EBX:I_SAVED_EBX + 4] = dword(incoming["ebx"])
    if kept:
        data[I_KEPT_EDX:I_KEPT_EDX + 4] = dword(incoming["edx"])
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the seven stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, unit_null, clear_answer,
     blocked_answer, set_answer, seed) = case
    incoming = incoming_of(seed)
    room = room_of(seed, unit_null)
    args = (arg0, arg1, arg2, arg3, arg4, arg5, arg6)
    calls = []
    if room or mutation == "clear_called_without_a_unit":   # the mutant also calls it on the null unit
        ecx = arg4 if mutation == "clear_gets_arg4_as_ecx" else arg0
        words = (room, incoming["edx"], arg0, arg4, arg5)
        if mutation == "clear_p2_is_arg1":
            words = (room, incoming["edx"], arg1, arg4, arg5)
        elif mutation == "clear_drops_arg5":
            words = (room, incoming["edx"], arg0, arg4, 0)
        calls.append(("clear", ecx, incoming["edx"]) + words)
    if mutation != "blocked_call_skipped":
        ecx = arg3 if mutation == "blocked_ecx_is_arg3" else arg2
        words = (arg1, arg2, arg3, arg4, arg6)
        calls.append(("blocked", ecx, arg1) + words)
    if blocked_answer:
        if room or mutation == "null_unit_still_restores":   # the mutant restores on the null unit too
            calls.append(("restore", arg5, arg0)
                         + (room, incoming["edx"], arg0, arg4, arg5))
    elif mutation != "free_arm_set_skipped":
        calls.append(("free_set", arg3, arg2)
                     + (arg1, arg2, arg3, arg4, arg5))
    calls = tuple(calls)
    answer = blocked_answer
    if mutation == "answer_is_zero":
        answer = 0
    elif mutation == "answer_is_the_clear":
        answer = clear_answer
    elif mutation == "answer_is_the_set":
        answer = set_answer
    if blocked_answer:
        restores = room or mutation == "null_unit_still_restores"
        ecx = arg5 if restores else arg2
        edx = arg0 if restores else arg1
    else:
        ecx = arg3
        edx = arg2
    return {
        "calls": calls,
        "frame": frame_image(seed, case, mutation,
                            saved_edi=mutation != "saved_edi_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing",
                            kept=mutation != "kept_edx_not_stored"),
        "above": above_image(args),
        "eax": answer & M32,
        "ebx": 0 if mutation == "ebx_not_restored" else incoming["ebx"],
        "ecx": arg0 if mutation == "ecx_is_arg0" else ecx & M32,
        "edx": arg0 if mutation == "edx_is_arg0" else edx & M32,
        "esi": 0x7A061C if mutation == "esi_not_restored" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_restored" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("clear_called_without_a_unit", "null_unit_still_restores",
             "blocked_call_skipped", "restore_call_skipped", "free_arm_set_skipped",
             "clear_p2_is_arg1", "clear_drops_arg5", "clear_gets_arg4_as_ecx",
             "blocked_p0_is_arg0", "blocked_drops_arg6", "blocked_ecx_is_arg3",
             "free_set_p0_is_arg0", "free_set_drops_arg5", "restore_set_p2_is_arg1",
             "restore_drops_arg5", "answer_is_zero", "answer_is_the_clear",
             "answer_is_the_set", "kept_edx_not_stored", "ecx_is_arg0",
             "edx_is_arg0", "ebx_not_restored", "esi_not_restored",
             "edi_not_restored", "ebp_not_restored", "esp_off_by_four",
             "saved_edi_word_missing", "saved_ebp_word_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call {i}: got={left!r} want={right!r} (count {len(got)}/{len(want)})"
        return f"count got={len(got)} want={len(want)}"
    if key in ("frame", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[11]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the three callees hooked; each case refills the stack
    region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.clear = 0
        self.blocked = 0
        self.stamped = 0
        self.restore_arm = False
        machine.hook(CLEAR_CALL, self.on_clear, 5)
        machine.hook(BLOCKED_CALL, self.on_blocked, 5)
        machine.hook(SET_CALL, self.on_set, 5)

    def on_clear(self, machine):
        """Record the registers and the five words the pattern clear call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(5))
        self.seen += (("clear", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.clear

    def on_blocked(self, machine):
        """Record the registers and the five words the blocked test carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(5))
        self.seen += (("blocked", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.blocked

    def on_set(self, machine):
        """Record the registers and the five words a pattern set carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(5))
        label = "restore" if self.restore_arm else "free_set"
        self.seen += ((label, mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.stamped

    def run(self, case):
        """(arg0 .. arg6, null unit, clear answer, blocked answer, set answer,
        seed): call the function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, unit_null, clear_answer,
         blocked_answer, set_answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.clear, self.blocked, self.stamped = clear_answer, blocked_answer, set_answer
        self.restore_arm = bool(blocked_answer)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, arg0, arg1, arg2, arg3, arg4, arg5, arg6,
                     ecx=room_of(seed, unit_null), edx=incoming["edx"],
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