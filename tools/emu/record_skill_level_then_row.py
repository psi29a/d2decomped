# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0064b760 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python record_skill_level_then_row.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0064b760

`FUN_0064b760` (`0x64b760..0x64b7b6`, 87 bytes, `DumpBytes 0x64b760 0x64b7b7 0x57`,
2026-12-09):

    0064b760  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0064b763  PUSH ECX; PUSH EBX; PUSH ESI        ; 51 53 56
    0064b766  MOV ESI,[EBP+0xc]                   ; 8b 75 0c   the second stack word
    0064b769  TEST ESI,ESI                        ; 85 f6
    0064b76b  MOV [EBP-0x4],EDX                   ; 89 55 fc   keeps EDX over the pushed ECX
    0064b76e  MOV EBX,ECX                         ; 8b d9      keeps ECX
    0064b770  JNZ 0x0064b77c
    0064b772  POP ESI; XOR EAX,EAX; POP EBX; MOV ESP,EBP; POP EBP; RET 0x8
    0064b77c  MOV ECX,[ESI+0x4]                   ; 8b 4e 04   the record below the holder
    0064b77f  PUSH EDI; XOR EDI,EDI               ; 57 33 ff
    0064b782  TEST ECX,ECX; JZ 0x0064b79f         ; 85 c9 74 19
    0064b786  MOV EDX,EBX                         ; 8b d3
    0064b788  CALL 0x006439f0                     ; e8 63 82 ff ff   a bare RET, no stack words
    0064b78d  TEST EAX,EAX; JZ 0x0064b79f         ; 85 c0 74 0e
    0064b791  PUSH 0x1; PUSH EAX                  ; 6a 01 50
    0064b794  MOV EAX,[ESI+0x4]; PUSH EAX         ; 8b 46 04 50
    0064b798  CALL 0x006442a0                     ; e8 03 8b ff ff   skill_level, RET 0xc
    0064b79d  MOV EDI,EAX                         ; 8b f8
    0064b79f  MOV ECX,[EBP-0x4]                   ; 8b 4d fc   the kept EDX
    0064b7a2  MOV EDX,[ESI+0x4]                   ; 8b 56 04   the record again
    0064b7a5  PUSH EDI; PUSH EBX; PUSH ECX; PUSH EDX
    0064b7a9  CALL 0x00646460                     ; e8 b2 ac ff ff   RET 0x10
    0064b7ae  POP EDI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x8

Two stack words and `RET 0x8`: the callee cleans them. `ECX` is kept in `EBX`,
`EDX` is kept in the frame slot at `[EBP-0x4]` (over the `PUSH ECX` the prologue
left there) and `[EBP+0x8]` is read by nothing. `[EBP+0xc]` is a holder whose `+4`
is a record. A null holder answers 0 at once, with `EDI` never pushed. Otherwise
the record goes to `FUN_006439f0` (a thunk on `FUN_00643810`, bare `RET`) with
`EBX`, and when that answers non-zero `skill_level` (`FUN_006442a0`, names.tsv:2682)
runs on the record with the entry, the entry and 1, and its answer becomes `EDI`.
`FUN_00646460` then runs with `ECX` the kept `EDX`, `EDX` the record and the four
words record, kept `EDX`, `EBX` and `EDI`; that call is made on both the record
arms, so `EDI` is 0 when the record is null or the thunk answered 0. The function
answers whatever `FUN_00646460` answered, and 0 on the null-holder arm.

XrefsTo (2026-12-09) lists no call site for `FUN_0064b760`.

All three callees are hooked, so the oracle checks this function's own control flow
and argument shuffle and leaves the callees' bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of the three calls with the registers and stack words each carried, the
0x14 bytes the frame leaves under the entry ESP, where the saved `EBP` comes back
at - 4, the kept `EDX` at - 8, the saved `EBX` at - 0xc, the saved `ESI` at - 0x10
and, on the holder arm, the saved `EDI` at - 0x14, the 12 bytes at and above the
entry ESP (`RET_MAGIC` and the two stack words), `EAX`, `EBX`, `ECX`, `EDX`,
`ESI`, `EDI`, `EBP`, the ESP the `RET 0x8` leaves and `EIP == emu.RET_MAGIC`. The
fixed cases take a null holder, a null record, a thunk that answers 0, a full run
and a run whose level is 0, so a call made on the wrong arm, a stack word taken
from another source and a level dropped from the last call all differ.

`--mutation-check` plants one defect at a time in the model: the arms
(`null_holder_still_calls`, `entry_call_without_a_record`,
`level_call_without_an_entry`), the last call's words (`row_gets_the_skill_id_as_ecx`,
`row_edx_is_the_unused`, `row_drops_the_level`, `level_stack_is_the_record`,
`level_flag_is_zero`), the answer (`answer_is_zero`, `answer_is_the_level`), the
registers and ESP (`ebx_not_kept`, `esi_not_kept`, `edi_not_kept`,
`ebp_not_restored`, `esp_off_by_four`) and the words (`kept_edx_not_stored`,
`saved_edi_word_missing`, `saved_ebp_word_missing`, `argument_word_clobbered`).

`d2d` has no counterpart of this sequence (not compared).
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
FUNC = 0x64B760
NAME = "record_skill_level_then_row"
ENTRY_CALL = 0x6439F0                # a thunk on FUN_00643810, bare RET, no stack words
LEVEL_CALL = 0x6442A0                # skill_level, three stack words
ROW_CALL = 0x646460                  # four stack words, RET 0x10
STOCK = ((FUNC, "558bec5153568b750c85f68955fc8bd9750a", "head"),
         (FUNC + 0x12, "5e33c05b8be55dc20800", "null tail"),
         (FUNC + 0x1C, "8b4e04", "record load"),
         (FUNC + 0x28, "e86382ffff", "entry call"),
         (FUNC + 0x38, "e8038bffff", "level call"),
         (FUNC + 0x49, "e8b2acffff", "row call"),
         (FUNC + 0x4E, "5f5e5b8be55dc20800", "tail"))
ARGC = 2
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x14                        # stops above the four words the last call pushes
I_SAVED_EDI = 0x00
I_SAVED_ESI = 0x04
I_SAVED_EBX = 0x08
I_KEPT_EDX = 0x0C
I_SAVED_EBP = 0x10
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the two words
ESP_AFTER_RET = SP_INIT                   # RET 0x8 pops the return word and both words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 3, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
RECORDS = (0, 1, 0x2A, 0x1000, 0x7FFFFFF0)
HOLDER = 0x21000000                  # the holder block, fixed inside the mapped heap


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


def fixed_cases():
    """(skill id, kept EDX, unused word, null holder, record, entry, level, row
    answer, seed): a null holder, a null record, a thunk that answers 0, a full
    run, a run whose level is 0 and a run whose record is null while the holder is
    not. Enumerated before the random cases."""
    return ((0x11111111, 0x22222222, 0x01010101, True, 0, 0, 0, 0, 0),
            (0x33333333, 0x44444444, 0x02020202, False, 0, 0, 0, 0, 1),
            (0x55555555, 0x66666666, 0x03030303, False, 1, 0, 0, 0, 2),
            (0x77777777, 0x88888888, 0x04040404, False, 1, 1, 1, 1, 3),
            (0x99999999, 0xAAAAAAAA, 0x05050505, False, 1, 1, 0, 1, 4),
            (0xBBBBBBBB, 0xCCCCCCCC, 0x06060606, False, 0, 1, 1, 1, 5),
            (0, 0, 0x07070707, False, 1, 1, 1, 0x7FFFFFFF, 6))


def random_case(rng):
    """A skill id and a kept word from the small domain or from anywhere in the
    dword range, a holder that is null once in six, a record from a short list and
    the three answers from the same list."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), word(), rng.getrandbits(32), rng.randrange(6) == 0,
            rng.choice(RECORDS), rng.choice(RECORDS), rng.choice(RECORDS),
            rng.choice(RECORDS), rng.getrandbits(8))


def frame_image(seed, incoming, kept_edx, holder, saved_edi=True,
                saved_ebp=True, kept=True):
    """The stack under the entry ESP as the call should leave it: the pattern with
    the saved `EBP`, the kept `EDX`, the saved `EBX` and `ESI` the prologue pushed
    and, on the holder arm, the saved `EDI`."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    if kept:
        data[I_KEPT_EDX:I_KEPT_EDX + 4] = dword(kept_edx)
    data[I_SAVED_EBX:I_SAVED_EBX + 4] = dword(incoming["ebx"])
    data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    if holder and saved_edi:
        data[I_SAVED_EDI:I_SAVED_EDI + 4] = dword(incoming["edi"])
    return bytes(data)


def above_image(unused, holder, clobber=False):
    """The words at and above the entry ESP: the return address the caller pushed
    and the two stack words, which nothing writes."""
    if clobber:
        return dword(emu.RET_MAGIC) + dword(unused) + dword(0)
    return dword(emu.RET_MAGIC) + dword(unused) + dword(holder)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (skill_id, kept_edx, unused, holder_null, record, entry, level, row_answer,
     seed) = case
    incoming = incoming_of(seed)
    calls = []
    edi = 0
    if not holder_null:
        if record and mutation != "entry_call_without_a_record":
            calls.append(("entry", record, skill_id))
        if record and entry and mutation != "level_call_without_an_entry":
            stack = (record, entry, 1)
            if mutation == "level_stack_is_the_record":
                stack = (record, record, 1)
            elif mutation == "level_flag_is_zero":
                stack = (record, entry, 0)
            calls.append(("level", record, skill_id) + stack)
            edi = level
        row = (record, kept_edx, skill_id, edi)
        if mutation == "row_drops_the_level":
            row = (record, kept_edx, skill_id, 0)
        ecx = kept_edx
        edx = record
        if mutation == "row_gets_the_skill_id_as_ecx":
            ecx = skill_id
        elif mutation == "row_edx_is_the_unused":
            edx = unused
        calls.append(("row", ecx, edx) + row)
    elif mutation == "null_holder_still_calls":
        calls.append(("row", kept_edx, record, record, kept_edx, skill_id, 0))
    calls = tuple(calls)
    if not holder_null:
        eax = row_answer
        if mutation == "answer_is_zero":
            eax = 0
        elif mutation == "answer_is_the_level":
            eax = edi
        ecx = kept_edx
        edx = record
    else:
        eax = 0
        ecx = skill_id
        edx = kept_edx
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, kept_edx, not holder_null,
                             saved_edi=mutation != "saved_edi_word_missing",
                             saved_ebp=mutation != "saved_ebp_word_missing",
                             kept=mutation != "kept_edx_not_stored"),
        "above": above_image(unused, 0 if holder_null else HOLDER,
                             clobber=mutation == "argument_word_clobbered"),
        "eax": eax & M32,
        "ebx": 0 if mutation == "ebx_not_kept" else incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("null_holder_still_calls", "entry_call_without_a_record",
             "level_call_without_an_entry", "row_gets_the_skill_id_as_ecx",
             "row_edx_is_the_unused", "row_drops_the_level",
             "level_stack_is_the_record", "level_flag_is_zero", "answer_is_zero",
             "answer_is_the_level", "ebx_not_kept", "esi_not_kept", "edi_not_kept",
             "ebp_not_restored", "esp_off_by_four", "kept_edx_not_stored",
             "saved_edi_word_missing", "saved_ebp_word_missing",
             "argument_word_clobbered")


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[8]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the three callees hooked; each case refills the holder and
    the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.entry = 0
        self.level = 0
        self.row = 0
        machine.hook(ENTRY_CALL, self.on_entry, 0)
        machine.hook(LEVEL_CALL, self.on_level, 3)
        machine.hook(ROW_CALL, self.on_row, 4)

    def on_entry(self, machine):
        """Record the record and the kept word the thunk call carried."""
        mu = machine.mu
        self.seen += (("entry", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)),)
        return self.entry

    def on_level(self, machine):
        """Record the registers and the three words the skill_level call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(3))
        self.seen += (("level", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.level

    def on_row(self, machine):
        """Record the registers and the four words the last call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(4))
        self.seen += (("row", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.row

    def run(self, case):
        """(skill id, kept EDX, unused word, null holder, record, entry, level,
        row answer, seed): fill the holder, call the function and read back what
        it did and left behind."""
        (skill_id, kept_edx, unused, holder_null, record, entry, level, row_answer,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.entry, self.level, self.row = entry, level, row_answer
        machine.w32(HOLDER + 4, record)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, unused, 0 if holder_null else HOLDER,
                     ecx=skill_id, edx=kept_edx,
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()