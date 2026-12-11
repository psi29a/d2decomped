# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065fae0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python stat_98_add_guarded.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065fae0

`FUN_0065fae0` (`0x65fae0..0x65fb48`, `DumpBytes 0x65fae0 0x65fb46 0x10`,
2026-12-09):

    0065fae0  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0065fae3  MOV ECX,[EBP+0x8]                  ; 8b 4d 08   arg0
    0065fae6  TEST ECX,ECX                       ; 85 c9
    0065fae8  MOV EAX,EDX                        ; 8b c2     the incoming EDX, kept
    0065faea  JZ 0x0065faf1                      ; 74 05
    0065faec  CMP dword [ECX],0x4                ; 83 39 04  arg0's first word
    0065faef  JZ 0x0065faf7                      ; 74 05
    0065faf1  XOR EAX,EAX; POP EBP; RET 0x24     ; 33 c0 5d c2 24 00   the shared tail
    0065faf7  CMP dword [EBP+0xc],0x0            ; 83 7d 0c 00   arg1
    0065fafb  JZ 0x0065faf1                      ; 74 f4
    0065fafd  MOV EDX,[0x744304]                 ; 8b 15 04 43 74 00   the datatables
    0065fb03  CMP dword [EDX+0xbd4],0x98         ; 81 ba d4 0b 00 00 98 00 00 00
    0065fb0d  JLE 0x0065faf1                     ; 7e e2     signed
    0065fb0f  MOV EDX,[EDX+0xbcc]                ; 8b 92 cc 0b 00 00  the ItemStatCost base
    0065fb15  ADD EDX,0xc060                     ; 81 c2 60 c0 00 00  0x98 rows of 0x144
    0065fb1b  JZ 0x0065faf1                      ; 74 d4
    0065fb1d  MOV EDX,[EBP+0x20]                 ; 8b 55 20     arg6
    0065fb20  PUSH EBX                           ; 53
    0065fb21  MOV EBX,[EBP+0x24]                 ; 8b 5d 24     arg7
    0065fb24  PUSH EDX                           ; 52             p1 = arg6
    0065fb25  PUSH ECX                           ; 51             p0 = arg0
    0065fb26  CALL 0x0065cbf0                    ; e8 c5 d0 ff ff   stat_param_check, RET 0x8
    0065fb2b  TEST EAX,EAX                       ; 85 c0
    0065fb2d  POP EBX                            ; 5b
    0065fb2e  JZ 0x0065faf1                      ; 74 c1
    0065fb30  PUSH 0x0                           ; 6a 00
    0065fb32  PUSH 0x1                           ; 6a 01
    0065fb34  PUSH 0x98                          ; 68 98 00 00 00
    0065fb39  PUSH EAX                           ; 50             the check's answer
    0065fb3a  CALL 0x00627030                    ; e8 f1 74 fc ff   the stat-list add, RET 0x10
    0065fb3f  MOV EAX,0x1                        ; b8 01 00 00 00
    0065fb44  POP EBP; RET 0x24                  ; 5d c2 24 00

Nine stack words and `RET 0x24`. `ECX` holds `arg0` from the entry on. The
guard chain answers 0 through the shared tail: a null `arg0`, an `arg0` whose
first word is not 4, a null `arg1`, an ItemStatCost row count (`[0x744304]
+0xbd4`, stats.md "ItemStatCost") that is not signedly above 0x98, an
ItemStatCost base (`+0xbcc`) whose row for stat 0x98 — `+0xc060`, that is
0x98 rows of 0x144 — lands on 0, and a `stat_param_check` that answers 0.
`EDX` walks the ladder the guards leave: the incoming `EDX` on the first three,
the datatables pointer on the fourth, the row address on the fifth and `arg6`
on the last two. Past the chain `arg6` goes out as p1 and `arg0` as p0 with
`arg7` in `EBX` and the incoming `EDX` still in `EAX`, and a non-zero answer is
pushed with the constants 0x98, 1 and 0 onto the stat-list add of drops.md;
the function then answers 1. `EBX` is the incoming register on either tail,
`POP EBX` restoring it before the second call.

XrefsTo (2026-12-09) gives no reference to this address.

The two callees are hooked, so the oracle checks this function's own control
flow and argument shuffle and leaves their bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of each call made with the registers and the stack words it carried, the
0x20 bytes the frame leaves under the entry ESP — the return word the last
`CALL` pushed at index 0x08 on the add arm and at 0x0c on the check arm, the
words that call carried above it, the saved `EBX` at 0x18 and the saved `EBP`
at 0x1c — the 40 bytes at and above the entry ESP (`RET_MAGIC` and the nine
stack words, which nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`,
`EBP`, the ESP the `RET 0x24` leaves and `EIP == emu.RET_MAGIC`.
The fixed cases take a null `arg0`, a wrong type word, a null `arg1`, a count
of 0x98 and of -1, a base whose row lands on 0 and a check that answers 0, so
each guard and the signed compare all differ.
`--mutation-check` plants one defect at a time in the model: the guards
(`null_arg0_continues`, `type_word_compare_is_zero`, `null_arg1_continues`,
`row_count_guard_skipped`, `row_count_compare_unsigned`,
`isc_table_is_not_bcc`, `row_offset_guard_skipped`,
`check_zero_result_continues`), the words of the check
(`check_p0_is_arg1`, `check_p1_is_arg5`, `check_edx_is_incoming`,
`check_eax_is_incoming`, `check_ebx_is_arg6`), the words of the add
(`add_p0_is_arg0`, `add_stat_is_not_98`, `add_value_is_not_one`,
`add_layer_is_not_zero`), the answer and the registers (`answer_is_zero`,
`answer_is_arg0`, `ecx_is_incoming`, `edx_is_incoming_on_the_add_arm`,
`esi_not_kept`, `edi_not_kept`, `esp_off_by_four`) and the frame words
(`pushes_omit_return_word`, `saved_ebx_word_missing`, `saved_ebp_word_missing`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65FAE0
NAME = "stat_98_add_guarded"
CHECK_CALL = 0x65CBF0                  # stat_param_check, RET 0x8, two words
ADD_CALL = 0x627030                    # the stat-list add of drops.md, RET 0x10, four words
STAT = 0x98                            # the stat the guard chain asks for
TYPE_WORD = 4                          # the word arg0 must carry
ROW_BYTES = 0xC060                     # 0x98 rows of 0x144, the stat's row offset
TABLES = 0x744304                      # game.exe's datatables pointer
I_COUNT = 0xBD4                        # the ItemStatCost row count, read signed
I_TABLE = 0xBCC                        # the ItemStatCost table base
I_ALT = 0xBD0                          # a word the rig keeps distinct from the base
STOCK = ((FUNC, "558bec8b4d0885c98bc27405", "head"),
         (FUNC + 0x0C, "833904", "type compare"),
         (FUNC + 0x11, "33c05dc22400", "shared tail"),
         (FUNC + 0x17, "837d0c00", "arg1 test"),
         (FUNC + 0x1D, "8b1504437400", "datatables load"),
         (FUNC + 0x23, "81bad40b000098000000", "count compare"),
         (FUNC + 0x2D, "7ee2", "count branch"),
         (FUNC + 0x2F, "8b92cc0b0000", "ItemStatCost load"),
         (FUNC + 0x35, "81c260c00000", "row offset add"),
         (FUNC + 0x3B, "74d48b5520", "row branch and arg6"),
         (FUNC + 0x40, "538b5d245251", "the check's pushes"),
         (FUNC + 0x46, "e8c5d0ffff", "check call"),
         (FUNC + 0x4B, "85c05b74c1", "check answer test"),
         (FUNC + 0x50, "6a006a01689800000050", "the add's pushes"),
         (FUNC + 0x5A, "e8f174fcff", "add call"),
         (FUNC + 0x5F, "b801000000", "answer one"),
         (FUNC + 0x64, "5dc22400", "add tail"))
ARGC = 9
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x20                          # the entry ESP - 0x20 up to the saved EBP
I_ADD_RET = 0x08                       # the return word the stat-list add pushes
I_CHK_RET = 0x0C                       # the return word the check pushes
I_SAVED_EBX = 0x18
I_SAVED_EBP = 0x1C
RET_CHECK = FUNC + 0x4B                # the word the stat_param_check call pushes
RET_ADD = FUNC + 0x5F                  # the word the stat-list add call pushes
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)    # emu.call pushes RET_MAGIC and the nine words
ESP_AFTER_RET = SP_INIT                 # RET 0x24 pops the return word and the nine words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
HOLDER = 0x21000000                    # the arg0 block, fixed inside the mapped heap
BLOCK = 0x21001000                     # the fake datatables block
SENTINEL = 0x2A2A2A2A                  # what the rig leaves at I_ALT
GUARD_EXITS = ("null", "type", "arg1", "count", "row")   # exits before PUSH EBX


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
    """(arg0 .. arg8, the word at arg0, the row count, the ItemStatCost base,
    seed): a null arg0 with nothing else set, a null arg0 whose other words
    would reach the check, the add arm, a wrong type word, a null arg1, a count
    of 0x98, a count of -1, a base whose row lands on 0 and a check that answers
    0. Enumerated before the random cases."""
    good = (HOLDER, 0x22222222, 0x33333333, 0x44444444, 5, 6, 0x55555555,
            0x66666666, 0x77777777)
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            (0, HOLDER, 0x33333333, 4, 5, 6, 7, 8, 9, TYPE_WORD, 0x100,
             HOLDER + 0x8000, 7),
            good + (TYPE_WORD, 0x100, HOLDER + 0x8000, 1),
            good[:8] + (good[8], TYPE_WORD + 1, 0x100, HOLDER + 0x8000, 2),
            (HOLDER, 0, 0x33333333, 4, 5, 6, 7, 8, 9, TYPE_WORD, 0x100,
             HOLDER + 0x8000, 3),
            good[:8] + (9, TYPE_WORD, STAT, HOLDER + 0x8000, 4),
            good[:8] + (9, TYPE_WORD, -1, HOLDER + 0x8000, 5),
            good[:8] + (9, TYPE_WORD, 0x100, (-ROW_BYTES) & M32, 6),
            (HOLDER, 0x22222222, 0, 4, 5, 6, 7, 8, 9, TYPE_WORD, 0x100,
             HOLDER + 0x8000, 7))


def random_case(rng):
    """Nine words from the small domain or from anywhere in the dword range, an
    arg0 that is the holder block or null with a type word, a row count around
    the 0x98 the compare uses, a base whose row lands on 0 once in six and the
    value the check answers."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    count = rng.choice((STAT - 1, STAT, STAT + 1, -1, 0, 0x80000000, word()))
    base = rng.choice((HOLDER + 0x8000, (-ROW_BYTES) & M32, word()))
    return (HOLDER if rng.randrange(6) else 0, word(), word(), word(), word(),
            word(), word(), word(), word(),
            rng.choice((TYPE_WORD, TYPE_WORD + 1, 0, word())), count, base,
            rng.getrandbits(8))


def run_of(case, mutation=None):
    """(the exit the case takes, the calls it makes, the frame words they leave
    and where, ECX / EDX / EAX at the exit), read off the guard chain."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, kind, count, base,
     seed) = case
    incoming = incoming_of(seed)
    signed = count - 0x100000000 if count & 0x80000000 else count   # the compare is signed
    typed = kind == (0 if mutation == "type_word_compare_is_zero" else TYPE_WORD)
    if arg0 == 0 and mutation != "null_arg0_continues":
        return ("null", (), None, 0, arg0, incoming["edx"], 0)
    if not typed:
        return ("type", (), None, 0, arg0, incoming["edx"], 0)
    if arg1 == 0 and mutation != "null_arg1_continues":
        return ("arg1", (), None, 0, arg0, incoming["edx"], 0)
    if mutation == "row_count_compare_unsigned":
        at_or_below = (count & M32) <= STAT
    else:
        at_or_below = signed <= STAT
    if at_or_below and mutation != "row_count_guard_skipped":
        return ("count", (), None, 0, arg0, BLOCK, 0)
    slot = SENTINEL if mutation == "isc_table_is_not_bcc" else base
    row = (slot + ROW_BYTES) & M32
    if row == 0 and mutation != "row_offset_guard_skipped":
        return ("row", (), None, 0, arg0, row, 0)
    check_p0 = arg1 if mutation == "check_p0_is_arg1" else arg0
    check_p1 = arg5 if mutation == "check_p1_is_arg5" else arg6
    check_edx = incoming["edx"] if mutation == "check_edx_is_incoming" else arg6
    check_eax = incoming["eax"] if mutation == "check_eax_is_incoming" else incoming["edx"]
    check_ebx = arg6 if mutation == "check_ebx_is_arg6" else arg7
    check = ("check", arg0, check_edx, check_eax, check_ebx,
             check_p0, check_p1)
    calls = (check,)
    if arg2 and mutation != "check_zero_result_continues":
        stat = 0x97 if mutation == "add_stat_is_not_98" else STAT
        value = 2 if mutation == "add_value_is_not_one" else 1
        layer = 1 if mutation == "add_layer_is_not_zero" else 0
        first = arg0 if mutation == "add_p0_is_arg0" else arg2
        words = (first, stat, value, layer)
        calls += (("add", arg0, arg6, arg2) + words,)
        return ("add", calls, (RET_ADD,) + words, I_ADD_RET, arg0, arg6, 1)
    return ("check", calls, (RET_CHECK, arg0, arg6), I_CHK_RET, arg0, arg6, 0)


def frame_image(seed, incoming, pushed, base, saved_ebx=True, saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the saved
    registers first, then the words the last `CALL` and its pushes left, which
    overwrite the slots they land on."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebx:
        data[I_SAVED_EBX:I_SAVED_EBX + 4] = dword(incoming["ebx"])
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    for index, word in enumerate(pushed or ()):
        data[base + 4 * index:base + 4 * index + 4] = dword(word)
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, kind, count, base,
     seed) = case
    incoming = incoming_of(seed)
    exit_name, calls, pushed, at, ecx, edx, eax = run_of(case, mutation)
    if mutation == "pushes_omit_return_word" and pushed:
        pushed = pushed[1:]
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_is_arg0":
        eax = arg0
    if mutation == "ecx_is_incoming":
        ecx = incoming["ecx"]
    if exit_name == "add" and mutation == "edx_is_incoming_on_the_add_arm":
        edx = incoming["edx"]
    framed = exit_name not in GUARD_EXITS
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, pushed if framed else (), at,
                            saved_ebx=framed and mutation != "saved_ebx_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing"),
        "above": above_image((arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8)),
        "eax": eax & M32,
        "ebx": incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("null_arg0_continues", "type_word_compare_is_zero",
             "null_arg1_continues", "row_count_guard_skipped",
             "row_count_compare_unsigned", "isc_table_is_not_bcc",
             "row_offset_guard_skipped", "check_zero_result_continues",
             "check_p0_is_arg1", "check_p1_is_arg5", "check_edx_is_incoming",
             "check_eax_is_incoming", "check_ebx_is_arg6",
             "add_p0_is_arg0", "add_stat_is_not_98", "add_value_is_not_one",
             "add_layer_is_not_zero",
             "answer_is_zero", "answer_is_arg0", "ecx_is_incoming",
             "edx_is_incoming_on_the_add_arm", "esi_not_kept", "edi_not_kept",
             "esp_off_by_four", "pushes_omit_return_word",
             "saved_ebx_word_missing", "saved_ebp_word_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return (f"call {i}: got={left!r} want={right!r} "
                        f"(count {len(got)}/{len(want)})")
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[12]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the two callees hooked and a fake datatables block
    behind game.exe's own pointer; each case refills the arg0 word, the two
    table words and the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.answer = 0
        machine.hook(CHECK_CALL, self.on_check, 2)
        machine.hook(ADD_CALL, self.on_add, 4)

    def on_check(self, machine):
        """Record the registers and the two words the check call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(2))
        self.seen += (("check", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX),
                       mu.reg_read(UC_X86_REG_EBX)) + words,)
        return self.answer

    def on_add(self, machine):
        """Record the registers and the four words the stat-list add carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(4))
        self.seen += (("add", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX))
                      + words,)
        return 0

    def run(self, case):
        """(arg0 .. arg8, the word at arg0, the row count, the ItemStatCost
        base, seed): call the function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, kind, count, base,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.answer = arg2
        if arg0:
            mu.mem_write(HOLDER, dword(kind))
        machine.w32(TABLES, BLOCK)
        machine.w32(BLOCK + I_COUNT, count)
        machine.w32(BLOCK + I_TABLE, base)
        machine.w32(BLOCK + I_ALT, SENTINEL)
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8,
                     regs={name: incoming[name] for name in ("eax", "ebx", "ecx",
                                                              "edx", "esi", "edi",
                                                              "ebp")},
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