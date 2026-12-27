#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00447870: append the chat colour code ("ÿc" plus a number) to a wide text.

# gaps-runs: 00447870

    cd tools/emu && .venv/bin/python chat_append_colour_code.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x447870 0x447940`, 2026-12-24) is: a fastcall that
takes **ECX** the wide text and **EDX** the colour, no stack argument, plain
RET. It zeroes a 0x400-byte frame buffer at `[EBP-0x40C]` with `STOSD.REP`,
resolves string id 0xf9a through `FUN_00524a30` (the TBL text, here the "ÿc"
prefix of comcallback.md:110), copies it into the buffer with wide_copy
(`FUN_005267e0`), formats the colour as "%d" (the string at 0x6d57bc) with
wsprintfA into `[EBP-0xC]`, decodes those bytes with utf8_to_units
(`FUN_00526320`, the size word on the stack is 2 and a NUL always takes one
slot, so only the first character of the number survives — a probe of the
decoder shows "-1" with size 2 gives "-", i.e. colours above ÿc9 lose their
digits) into the three zeroed words at `[EBP-8]`, and joins the two with
wcs_cat (`FUN_00526700`). Then `CMP word ptr [ESI], DI` picks a path:
a text whose first unit is zero takes wide_copy over it (an empty text becomes
the code, comcallback.md:110), any other text goes through wide_length
(`FUN_00526800`) and fatals when its length reaches 500 units (the assert pair
of line 0xb7d then exit(-1)), otherwise the code is appended. The two paths
write identical bytes for an empty text, so that branch itself is not
independently observable; what it decides is visible only through a text whose
first unit is zero and whose tail matters. Both ends restore EBX/ESI/EDI and
return the destination in EAX. Its one call site is `FUN_00447b00` at 0x447b00
(game-calls.tsv), which colours the name part and the chat line with it
(comcallback.md:113). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x447870 0x447940 /tmp/d.txt

The text resolver and the assert trio are recorded stand-ins; wide_copy,
wcs_cat, wide_length and utf8_to_units run as stock game code, while wsprintfA
is routed by Emu to its Python formatter stand-in, so the digits in the buffer
do not independently verify the native formatter's output. What the stand-ins
copy is the source text into the buffer, so the final contents say whether the
pieces landed in order (the order is the claim). The string id resolves to a
planted text: the TBL tables load from `data\\local\\lng` at run time and this
machine has no MPQ folder, so the "ÿc" behind 0xf9a stays unread here;
comcallback.md:110 names it.

Checks game.exe only: no d2d counterpart can be claimed yet — the function is
unnamed in names.tsv, so this doc names it `chat_append_colour_code` after the
reading comcallback.md gives it (the colour code appended to a chat text).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "id_wrong",
    "code_prefix_missing",
    "copy_clears_whole_buffer",
    "format_unsigned",
    "truncation_ignored",
    "code_before_text",
    "length_check_always_fatal",
    "threshold_off_by_one",
    "assert_line_wrong",
    "exit_code_zero",
    "eax_wrong",
    "ebx_clobbered",
    "edi_clobbered",
    "esp_not_restored",
)

FUNC = 0x447870
NAME = "chat_append_colour_code"
TEXT_FOR_ID = 0x524A30            # the TBL text of a string id (tbl-strings.md)
COLOUR_ID = 0xF9A                 # string.tbl: the "ÿc" code prefix
CODE_TEXT = "ÿc"                  # what comcallback.md:110 says id 0xf9a holds
ASSERT_CALLER = 0x408090          # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60           # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09           # ends emulation for real via Fatal below
ASSERT_LINE = 0xB7D               # comcallback.cpp line 2941, per the push at 0x447907
ERROR_FILE = 0x6CC837             # the empty string the report reads (same as H370)
ASSERT_ANSWER = 0x1A1A1A1A        # what the assert hook hands back to the report

FATAL_LENGTH = 500                # CMP EAX,0x1f4: wide_length >= 500 fatals
DECODE_SIZE_WORD = 2              # the size word PUSHed before utf8_to_units; it always
                                  # leaves room for a NUL, so one character survives (probe
                                  # of FUN_00526320, 2026-12-24: "-1" with size 2 gives "-")
DECODED_UNITS = DECODE_SIZE_WORD - 1
TEXT_BYTES = 0x600                # the caller's text allocation (300 units + slack)
TEXT_UNITS = TEXT_BYTES // 2
TAIL_START = 8                    # the garbage tail lives beyond any possible code
CALL_LIMIT = 200000


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


def units_of(text):
    """One 16-bit unit per character, the way the planted text and the digits read."""
    return [ord(char) for char in text]


class Rig:
    """The resolver's planted texts and the recorded stand-in calls."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.code_addr = machine.alloc(8)
        data = (CODE_TEXT.encode("utf-16-le") + b"\0\0").ljust(8, b"\0")
        machine.mu.mem_write(self.code_addr, data)
        machine.hook(TEXT_FOR_ID, self.on_text, 0)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_text(self, machine):
        index = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        self.events.append(("text_for_id", index))
        return self.code_addr                  # only 0xf9a is ever asked for

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                   # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One call: the colour and the text it must gain a code, plus a garbage tail."""

    def __init__(self, machine, colour=7, text="", tail=()):
        self.colour = colour
        self.text_units = units_of(text)
        self.tail = tuple(tail)
        self.dest = machine.alloc(TEXT_BYTES)
        self.preimage = [0] * TEXT_UNITS       # text, its NUL, zeros, then the tail
        spot = max(len(self.text_units) + 1, TAIL_START)
        for offset, unit in enumerate(self.tail):
            self.preimage[spot + offset] = unit & 0xFFFF
        for index, unit in enumerate(self.text_units):
            self.preimage[index] = unit

    def arm(self, machine):
        """Write the preimage so a failed run still leaves something comparable."""
        machine.mu.mem_write(self.dest, pack_units(self.preimage))

    @property
    def length(self):
        """wide_length stops at the first zero unit: the text's own length."""
        return len(self.text_units)


def pack_units(units):
    """The little-endian u16 image of a unit list, padded to the allocation."""
    body = bytes().join(unit.to_bytes(2, "little") for unit in units)
    return body.ljust(TEXT_BYTES, b"\0")


def entry_stack():
    """The ESP machine.call starts FUN_00447870 at: no stack argument."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def plan(case, mutation=None):
    """The events, the final buffer, EAX/ESP and the fatal flag a real run must show.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    colour_id = COLOUR_ID + (1 if mutation == "id_wrong" else 0)
    events = [("text_for_id", colour_id)]
    digits = f"{case.colour:d}"[:DECODED_UNITS]      # the size word keeps one character
    if mutation == "truncation_ignored":
        digits = f"{case.colour:d}"
    if mutation == "format_unsigned":
        digits = f"{case.colour & 0xFFFFFFFF:d}"[:DECODED_UNITS]
    suffix = units_of(CODE_TEXT) + units_of(digits)
    if mutation == "code_prefix_missing":
        suffix = units_of(digits)

    empty = case.length == 0                  # a text whose first unit is zero
    too_long = False
    if not empty:
        if mutation == "length_check_always_fatal":
            too_long = True
        elif mutation == "threshold_off_by_one":
            too_long = case.length > FATAL_LENGTH
        else:
            too_long = case.length >= FATAL_LENGTH

    expected = list(case.preimage)
    eax = case.dest                           # both ends return the destination
    esp = entry_stack() + 4                   # no stack argument, plain RET
    if too_long:
        line = ASSERT_LINE + (1 if mutation == "assert_line_wrong" else 0)
        events += [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER),
                   ("exit", 0 if mutation == "exit_code_zero" else -1)]
        return events, pack_units(expected), eax, esp, True

    if empty:
        written = suffix + [0]                # wide_copy stops at the code's own NUL
        if mutation == "copy_clears_whole_buffer":
            expected = [0] * TEXT_UNITS       # the model zeroes the whole allocation
            written = suffix + [0]
        for index, unit in enumerate(written):
            expected[index] = unit
    else:
        at = case.length                      # wcs_cat appends past the text's NUL
        if mutation == "code_before_text":
            head = list(case.text_units)      # the model puts the code first
            for index, unit in enumerate(suffix + [0]):
                expected[index] = unit
            for offset, unit in enumerate(head):
                expected[len(suffix) + 1 + offset] = unit
        else:
            for index, unit in enumerate(suffix):
                expected[at + index] = unit
            expected[at + len(suffix)] = 0    # the appended terminator
    if mutation == "eax_wrong":
        eax = 0
    if mutation == "esp_not_restored":
        esp += 4
    return events, pack_units(expected), eax, esp, False


SENTINELS = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED}


def expected_registers(case, mutation=None):
    """The kept registers at the RET: the prologue saves EBX/ESI/EDI before it
    copies EDX into EBX, so all three come back exactly as they arrived."""
    ebx = 0 if mutation == "ebx_clobbered" else SENTINELS["ebx"]
    edi = 0 if mutation == "edi_clobbered" else SENTINELS["edi"]
    return {"ebx": ebx, "esi": SENTINELS["esi"], "edi": edi}


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, str)
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.arm(machine)
    want = plan(case, claim)
    try:
        machine.call(FUNC, ecx=case.dest, edx=case.colour,
                     regs=dict(SENTINELS), limit=CALL_LIMIT)
        fatal = None
    except Fatal as err:
        fatal = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    left = bytes(mu.mem_read(case.dest, TEXT_BYTES))
    if left != want[1]:
        first = next((i for i in range(TEXT_BYTES) if left[i] != want[1][i]), 0)
        diffs.append(f"the buffer differs at byte {first}: "
                     f"{left[first:first + 8].hex()} versus {want[1][first:first + 8].hex()}")
    if fatal is not None:
        if not want[4] or fatal != -1:
            diffs.append(f"the run ended exit({fatal:#x}), the model wants a "
                         f"{'non-fatal' if not want[4] else 'different'} return")
    else:
        if want[4]:
            diffs.append("the model expected a fatal run but the function returned")
        if mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(emu.UC_X86_REG_EIP):#x}")
        if mu.reg_read(UC_X86_REG_EAX) != want[2] & 0xFFFFFFFF:
            diffs.append(f"EAX left at {mu.reg_read(UC_X86_REG_EAX):#x}, "
                         f"the model wants {want[2] & 0xFFFFFFFF:#x}")
        sp = mu.reg_read(UC_X86_REG_ESP)
        if sp != want[3]:
            diffs.append(f"ESP left at {sp:#x}, the model wants {want[3]:#x}")
        registers = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}
        for name, value in expected_registers(case, claim).items():
            got = mu.reg_read(registers[name])
            if got != value & 0xFFFFFFFF:
                diffs.append(f"{name.upper()} left at {got:#x}, the model wants {value:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, colour=7),                                    # the empty text gains the code
        Case(machine, colour=0, tail=(0x1234,)),                    # a zero colour
        Case(machine, colour=-1, text="Player said hi"),            # a negative keeps only "-"
        Case(machine, colour=4, text="AB", tail=(0x5678,)),         # the plain append
        Case(machine, colour=-2147483648),                          # an 11-digit number cut to one digit
        Case(machine, colour=99, text="x" * 30),                    # a two-digit colour
        Case(machine, colour=3, text="y" * FATAL_LENGTH),           # exactly 500 units: fatal
        Case(machine, colour=3, text="z" * (FATAL_LENGTH - 1)),     # 499 units: still appends
        Case(machine, colour=12, tail=(0xFFFE, 0xFFFF)),            # high garbage survives the copy
    ]


def random_cases(rng, machine, count):
    """Colours, texts and tails of their own."""
    words = ("", "hi", "Player one", "a b c", "x" * 24, "yy" * 250, "z" * 497)
    cases = []
    for _ in range(count):
        if rng.randrange(4) == 0:
            colour = rng.randrange(-2147483648, 2147483648)
        else:
            colour = rng.randrange(-9, 100)
        text = rng.choice(words)
        tail = () if rng.randrange(2) else tuple(rng.randrange(1, 0x10000) for _ in range(2))
        cases.append(Case(machine, colour=colour, text=text, tail=tail))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    shown = case.text_units if len(case.text_units) <= 12 else (
        list(case.text_units[:6]) + ["..."] + [case.text_units[-3:]])
    return f"colour {case.colour}, text units {shown}, tail {list(case.tail)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()