# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0064ee20 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python clear_test_then_restamp_pattern.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0064ee20

`FUN_0064ee20` (`0x64ee20..0x64ee6c`, 77 bytes, `DumpBytes 0x64ee20 0x64ee6d 0x10`,
2026-12-09):

    0064ee20  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0064ee23  MOV EAX,[EBP+0x18]                 ; 8b 45 18   arg4
    0064ee26  PUSH EBX; PUSH ESI; PUSH EDI       ; 53 56 57
    0064ee2c  PUSH EAX                           ; 50         arg4 kept below
    0064ee2d  MOV ESI,ECX                        ; 8b f1      keeps ECX
    0064ee2f  MOV ECX,[EBP+0x8]                  ; 8b 4d 08   arg0
    0064ee32  PUSH EBX                           ; 53         arg3
    0064ee33  PUSH ECX                           ; 51         arg0
    0064ee34  MOV EDI,EDX                        ; 8b fa      keeps EDX
    0064ee36  PUSH EDI; PUSH ESI                 ; 57 56      EDX then ECX
    0064ee38  CALL 0x0064ec10                    ; e8 d3 fd ff ff   the pattern clear, RET 0x14
    0064ee3d  MOV EDX,[EBP+0x1c]                 ; 8b 55 1c   arg5
    0064ee40  MOV EAX,[EBP+0x10]                 ; 8b 45 10   arg2
    0064ee43  MOV ECX,[EBP+0xc]                  ; 8b 4d 0c   arg1
    0064ee46  PUSH EDX; PUSH EBX; PUSH EAX       ; 52 53 50
    0064ee49  PUSH ECX; PUSH ESI                 ; 51 56
    0064ee4b  CALL 0x0064d910                    ; e8 c0 ea ff ff   unit_blocked_at, RET 0x14
    0064ee50  MOV EDX,[EBP+0x18]                 ; 8b 55 18   arg4
    0064ee53  PUSH EDX; PUSH EBX                 ; 52 53
    0064ee55  MOV [EBP+0x14],EAX                 ; 89 45 14   arg3's word now holds the blocked answer
    0064ee58  MOV EAX,[EBP+0x8]                  ; 8b 45 08   arg0
    0064ee5b  PUSH EAX; PUSH EDI; PUSH ESI       ; 50 57 56
    0064ee5e  CALL 0x0064ea90                    ; e8 2d fc ff ff   grid_set_pattern_bits, RET 0x14
    0064ee63  MOV EAX,[EBP+0x14]                 ; 8b 45 14   the blocked answer comes back
    0064ee66  POP EDI; POP ESI; POP EBX; POP EBP ; 5f 5e 5b 5d
    0064ee6a  RET 0x18                           ; c2 18 00   six stack words, the caller cleans them

Six stack words and `RET 0x18`. `ECX` is kept in `ESI`, `EDX` in `EDI` and `arg3`
in `EBX`, so the three calls can reuse them. `FUN_0064ec10` is the pattern clear
of collision.md "The stamp family" and `FUN_0064ea90` the set by unit pattern;
`FUN_0064d910` is `unit_blocked_at` (names.tsv:2771). Read as the callee sees it,
the room is the first word of all three calls, the kept `ECX`. The clear and the
set carry the same five words: the room, the kept `EDX` as x, `arg0` as y, `arg3`
as the pattern and `arg4` as the bits. The blocked test takes a different subtile:
the room, then `arg1`, `arg2`, `arg3` and `arg5`. In registers the clear runs with
`ECX` the `arg0` and `EDX` the kept `EDX`; the other two run with `ECX` the `arg1`,
which +0x43 loads and nothing reloads, and `EDX` the `arg5` and then the `arg4`.
Between the blocked test and the set, `[EBP+0x14]` (`arg3`'s own word above the
entry ESP) is overwritten with the blocked test's answer and read back at +0x63,
so the function answers the blocked test and drops whatever the set answered.

XrefsTo (2026-12-09) lists no call site for `FUN_0064ee20`.

The three callees are hooked, so the oracle checks this function's own control flow
and argument shuffle and leaves the callees' bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of the three calls with the registers and the five stack words each carried,
the 0x24 bytes the frame leaves under the entry ESP, where the five words the last
call pushed sit at - 0x24 (the kept `ECX`), - 0x20 (`EDX`), - 0x1c (`arg0`),
- 0x18 (`arg3`) and - 0x14 (`arg4`) and the four words the prologue pushed and the
tail pops come back at - 0x10 (`EDI`), - 0xc (`ESI`), - 0x8 (`EBX`) and - 0x4
(`EBP`), the 28 bytes at and above the entry ESP (`RET_MAGIC` and
the six stack words, with `arg3`'s word replaced by the blocked answer), `EAX`,
`EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x18` leaves and
`EIP == emu.RET_MAGIC`. The fixed cases vary the six words, the pattern (0 makes
the clear and the set do nothing) and the three answers, so a call made with the
wrong word and an answer taken from the clear or the set all differ.

`--mutation-check` plants one defect at a time in the model: the three calls
(`clear_call_skipped`, `blocked_call_skipped`, `restamp_call_skipped`), the words
each call carries (`clear_gets_arg1_as_ecx`, `clear_edx_is_arg0`,
`clear_drops_arg4`, `clear_y_word_is_zero`, `blocked_ecx_is_arg0`,
`blocked_edx_is_arg2`, `blocked_drops_arg5`, `restamp_ecx_is_arg2`,
`restamp_edx_is_arg0`, `restamp_drops_arg3`, `restamp_word_arg1_not_arg0`), the
answer (`answer_is_zero`, `answer_is_the_clear`, `answer_is_the_restamp`,
`stored_answer_not_written`), the registers and ESP (`ecx_is_arg0`, `edx_is_arg5`,
`ebx_not_restored`, `esi_not_restored`, `edi_not_restored`, `ebp_not_restored`,
`esp_off_by_four`) and the saved words (`saved_edi_word_missing`,
`saved_ebp_word_missing`).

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
FUNC = 0x64EE20
NAME = "clear_test_then_restamp_pattern"
CLEAR_CALL = 0x64EC10                 # the pattern clear of collision.md, RET 0x14
BLOCKED_CALL = 0x64D910               # unit_blocked_at, five stack words
RESTAMP_CALL = 0x64EA90               # grid_set_pattern_bits, five stack words
STOCK = ((FUNC, "558bec8b4518538b5d145657508bf18b4d08", "head"),
         (FUNC + 0x18, "e8d3fdffff", "clear call"),
         (FUNC + 0x2B, "e8c0eaffff", "blocked call"),
         (FUNC + 0x35, "894514", "answer store"),
         (FUNC + 0x3E, "e82dfcffff", "restamp call"),
         (FUNC + 0x43, "8b45145f5e5b5dc21800", "tail"))
ARGC = 6
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x24                        # EBP-0x20 up to and including the saved EBP
I_INCOMING_ECX = 0x00
I_INCOMING_EDX = 0x04
I_ARG0 = 0x08
I_ARG3 = 0x0C
I_ARG4 = 0x10
I_SAVED_EDI = 0x14
I_SAVED_ESI = 0x18
I_SAVED_EBX = 0x1C
I_SAVED_EBP = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the six words
ESP_AFTER_RET = SP_INIT                   # RET 0x18 pops the return word and the six words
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


def fixed_cases():
    """(arg0 .. arg5, clear answer, blocked answer, restamp answer, seed): zeros,
    six distinct words, a blocked answer of 0, one of 1, a null y, a pattern of 0
    and wide dwords. Enumerated before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            (0x11111111, 0x22222222, 0x33333333, 1, 0x1000, 2, 0, 1, 0, 1),
            (0x44444444, 0x55555555, 0x66666666, 2, 0x2000, 3, 1, 0, 1, 2),
            (0x77777777, 0x88888888, 0x99999999, 5, 0, 0, 2, 0x7FFFFFFF, 2, 3),
            (0, 0xAAAAAAAA, 0xBBBBBBBB, 3, 0x1000, 1, 2, 1, 2, 4),
            (0xCCCCCCCC, 0xDDDDDDDD, 0, 0, 0x2000, 3, 1, 1, 1, 5),
            (M32, 0x80000000, 1, 4, M32, 0x80000000, M32, M32, 0, 6))


def random_case(rng):
    """Six words from the small domain or from anywhere in the dword range and the
    three answers from a short list."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), word(), word(), word(), word(), word(), rng.choice(ANSWERS),
            rng.choice(ANSWERS), rng.choice(ANSWERS), rng.getrandbits(8))


def frame_image(seed, incoming, arg0, arg3, arg4,
                saved_edi=True, saved_esi=True, saved_ebx=True, saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the five words
    the last call pushed at - 0x24 .. - 0x14 and, above them, the four words the
    prologue pushed and the tail pops again."""
    data = bytearray(pattern(WINDOW, seed))
    data[I_INCOMING_ECX:I_INCOMING_ECX + 4] = dword(incoming["ecx"])
    data[I_INCOMING_EDX:I_INCOMING_EDX + 4] = dword(incoming["edx"])
    data[I_ARG0:I_ARG0 + 4] = dword(arg0)
    data[I_ARG3:I_ARG3 + 4] = dword(arg3)
    data[I_ARG4:I_ARG4 + 4] = dword(arg4)
    if saved_edi:
        data[I_SAVED_EDI:I_SAVED_EDI + 4] = dword(incoming["edi"])
    if saved_esi:
        data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    if saved_ebx:
        data[I_SAVED_EBX:I_SAVED_EBX + 4] = dword(incoming["ebx"])
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(data)


def above_image(args, answer, clobber=False):
    """The words at and above the entry ESP: the return address the caller pushed,
    the six stack words, with arg3's word holding the blocked answer from +0x55."""
    (arg0, arg1, arg2, arg3, arg4, arg5) = args
    if clobber:
        return (dword(emu.RET_MAGIC) + dword(arg0) + dword(arg1) + dword(arg2)
                + dword(0) + dword(arg4) + dword(arg5))
    return (dword(emu.RET_MAGIC) + dword(arg0) + dword(arg1) + dword(arg2)
            + dword(answer) + dword(arg4) + dword(arg5))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, clear_answer, blocked_answer,
     restamp_answer, seed) = case
    incoming = incoming_of(seed)
    args = (arg0, arg1, arg2, arg3, arg4, arg5)
    calls = []
    if mutation != "clear_call_skipped":
        ecx = arg1 if mutation == "clear_gets_arg1_as_ecx" else arg0
        edx = arg0 if mutation == "clear_edx_is_arg0" else incoming["edx"]
        words = (incoming["ecx"], incoming["edx"], arg0, arg3, arg4)
        if mutation == "clear_drops_arg4":
            words = (incoming["ecx"], incoming["edx"], arg0, arg3, 0)
        elif mutation == "clear_y_word_is_zero":
            words = (incoming["ecx"], incoming["edx"], 0, arg3, arg4)
        calls.append(("clear", ecx, edx) + words)
    if mutation != "blocked_call_skipped":
        ecx = arg0 if mutation == "blocked_ecx_is_arg0" else arg1
        edx = arg2 if mutation == "blocked_edx_is_arg2" else arg5
        words = (incoming["ecx"], arg1, arg2, arg3, arg5)
        if mutation == "blocked_drops_arg5":
            words = (incoming["ecx"], arg1, arg2, arg3, 0)
        calls.append(("blocked", ecx, edx) + words)
    if mutation != "restamp_call_skipped":
        ecx = arg2 if mutation == "restamp_ecx_is_arg2" else arg1
        edx = arg0 if mutation == "restamp_edx_is_arg0" else arg4
        words = (incoming["ecx"], incoming["edx"], arg0, arg3, arg4)
        if mutation == "restamp_drops_arg3":
            words = (incoming["ecx"], incoming["edx"], arg0, 0, arg4)
        elif mutation == "restamp_word_arg1_not_arg0":
            words = (incoming["ecx"], incoming["edx"], arg1, arg3, arg4)
        calls.append(("restamp", ecx, edx) + words)
    calls = tuple(calls)
    stored = blocked_answer
    if mutation == "stored_answer_not_written":
        stored = arg3
    elif mutation == "answer_is_zero":
        stored = 0
    elif mutation == "answer_is_the_clear":
        stored = clear_answer
    elif mutation == "answer_is_the_restamp":
        stored = restamp_answer
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming,
                            arg1 if mutation == "restamp_word_arg1_not_arg0" else arg0,
                            arg3, arg4,
                            saved_edi=mutation != "saved_edi_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing"),
        "above": above_image(args, stored,
                            clobber=mutation == "stored_answer_not_written"),
        "eax": stored & M32,
        "ebx": 0 if mutation == "ebx_not_restored" else incoming["ebx"],
        "ecx": (arg0 if mutation == "ecx_is_arg0" else arg1) & M32,
        "edx": (arg5 if mutation == "edx_is_arg5" else arg4) & M32,
        "esi": 0x7A061C if mutation == "esi_not_restored" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_restored" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("clear_call_skipped", "blocked_call_skipped", "restamp_call_skipped",
             "clear_gets_arg1_as_ecx", "clear_edx_is_arg0", "clear_drops_arg4",
             "clear_y_word_is_zero", "blocked_ecx_is_arg0", "blocked_edx_is_arg2",
             "blocked_drops_arg5", "restamp_ecx_is_arg2", "restamp_edx_is_arg0",
             "restamp_drops_arg3", "restamp_word_arg1_not_arg0", "answer_is_zero",
             "answer_is_the_clear", "answer_is_the_restamp",
             "stored_answer_not_written", "ecx_is_arg0", "edx_is_arg5",
             "ebx_not_restored", "esi_not_restored", "edi_not_restored",
             "ebp_not_restored", "esp_off_by_four", "saved_edi_word_missing",
             "saved_ebp_word_missing")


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[9]:02x} {key}: "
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
        self.restamp = 0
        machine.hook(CLEAR_CALL, self.on_clear, 5)
        machine.hook(BLOCKED_CALL, self.on_blocked, 5)
        machine.hook(RESTAMP_CALL, self.on_restamp, 5)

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

    def on_restamp(self, machine):
        """Record the registers and the five words the pattern set carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(5))
        self.seen += (("restamp", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.restamp

    def run(self, case):
        """(arg0 .. arg5, clear answer, blocked answer, restamp answer, seed): call
        the function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, clear_answer, blocked_answer,
         restamp_answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.clear, self.blocked, self.restamp = clear_answer, blocked_answer, restamp_answer
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, arg0, arg1, arg2, arg3, arg4, arg5,
                     ecx=incoming["ecx"], edx=incoming["edx"],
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