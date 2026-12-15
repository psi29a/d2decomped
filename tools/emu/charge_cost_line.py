#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_004e84f0: the cost line the SkillDesc mana row asks for.

# gaps-runs: 004e84f0

    cd tools/emu && .venv/bin/python charge_cost_line.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x4e84f0 0x4e85d0`, 2026-12-15) is: **ESI** the wide
buffer the line is built in, one stack argument an int, and no branch at all in
the body. `FUN_00524a30` (the TBL text of a string id, tbl-strings.md) runs four
times up front for 0x5300, 0x5304, 0x5305 and 0xf9b, keeping the pointers in EDI,
EBX, `[EBP-8]` and `[EBP-4]`. Eight dwords at `[EBP-0x28]` are zeroed, then
`wsprintfA` (the import at `[0x6cc468]`) writes the argument as "%d" (the string
at 0x6d57bc) into the 0x20-byte scratch at `[EBP-0x48]` and `FUN_00526320`
(utf8_to_units) decodes that scratch, at most 0x20 bytes, into the eight-dword
unit array. `FUN_00526700` (the append sibling of wide_copy) then runs six times
with ECX = ESI, taking in order the 0x5304 text, the unit array, the 0xf9b text,
the 0x5300 text, the 0x5305 text and the text of 0xf9e, the last id resolved just
before its append. The tail returns 1 and keeps ESI, EBX and EDI. Its one call
site is `FUN_004e85c0` at 0x4e85ed (XrefsTo, measured 2026-12-15), the fmt 1 mana
cost row of the SkillDesc lines (skill-tooltips.md): that row hands it the buffer
and the value when the value it was given is not zero. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x4e84f0 0x4e85d0 /tmp/d.txt

The two text helpers are recorded stand-ins; the UTF-8 decoder runs as stock
code, while wsprintfA is routed by Emu to its Python formatter stand-in, so the
digits in the buffer do not independently verify the native formatter's output. What the stand-ins copy
is the source text into the buffer, so the final contents say whether the pieces
landed in order (label-row-build.py records pointers only; here the order is the
claim). The string ids resolve to planted texts: the TBL tables load from
`data\\local\\lng` at run time and this machine has no MPQ folder, so the English
words behind 0x5300..0x5305 stay unread here. 0xf9e is the "\\n" the tooltip text
is split on (skill-tooltips.md line 18).

Checks game.exe only: no d2d counterpart can be claimed yet — the function is
unnamed in names.tsv, so this doc names it `charge_cost_line` after the reading
skill-tooltips.md gives it (the mana row asks it for a charge's cost).
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "first_lookup_dropped",
    "second_lookup_dropped",
    "lookup_order_swapped",
    "first_id_high",
    "fifth_id_wrong",
    "separator_id_wrong",
    "newline_id_wrong",
    "last_lookup_dropped",
    "last_lookup_early",
    "all_texts_same",
    "first_append_dropped",
    "number_append_dropped",
    "separator_append_dropped",
    "fifth_append_dropped",
    "last_append_dropped",
    "number_append_first",
    "append_order_rotated",
    "fifth_text_swapped",
    "fifth_append_wrong",
    "append_dst_wrong",
    "number_append_src_scratch",
    "empty_text_appended",
    "prefix_overwritten",
    "format_hex",
    "format_unsigned",
    "format_plus_sign",
    "format_padded",
    "esi_clobbered",
    "esi_dest_wrong",
    "ret_zero",
    "ret_value_echo",
    "ret_word_wrong",
    "ebx_clobbered",
    "edi_clobbered",
    "ebp_not_restored",
    "ecx_end_wrong",
    "edx_end_wrong",
)

FUNC = 0x4E84F0
NAME = "charge_cost_line"
TEXT_FOR_ID = 0x524A30            # FUN_00524a30, the TBL text of a string id
WIDE_APPEND = 0x526700            # the append sibling of wide_copy: ECX dst, EDX src
UTF8_TO_UNITS = 0x526320          # utf8_to_units in names.tsv; runs for real
FORMAT_AT = 0x6D57BC              # the "%d" the wsprintfA import is handed
WSPRINTF_SLOT = 0x6CC468          # the IAT slot; emu wires it to its own wsprintfA

ID_FIRST = 0x5300                 # expansionstring.tbl: kept in EDI
ID_SECOND = 0x5304                # expansionstring.tbl: kept in EBX, appended first
ID_FIFTH = 0x5305                 # expansionstring.tbl: kept at [EBP-8]
ID_SEP = 0xF9B                    # string.tbl: kept at [EBP-4]
ID_NEWLINE = 0xF9E                # string.tbl: resolved after the five appends
TEXTS_PLANTED = {ID_FIRST: "Aaa", ID_SECOND: "Bbb", ID_FIFTH: "Ccc",
                 ID_SEP: " ", ID_NEWLINE: "\n"}

UNIT_SLOTS = 8                    # the eight zeroed dwords at [EBP-0x28]
SCRATCH_SIZE = 0x20               # the ASCII scratch, and the decoder's limit
BUFFER_SIZE = 0x100
TEXT_SIZE = 0x40
ARG_BYTES = 4                     # the one stack argument
ENTRY_BYTES = 4 + ARG_BYTES       # the return word and the argument
SLOT_NUM = -0x28                  # the unit array the decoder fills
SLOT_FIFTH = -0x8                 # the 0x5305 text pointer
SLOT_SEP = -0x4                   # the 0xf9b text pointer
SLOT_SCRATCH = -0x48              # the ASCII the wsprintfA writes
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def units_of(text):
    """One 16-bit unit per character, the way the planted texts and wsprintfA read."""
    return [ord(char) for char in text]


class Texts:
    """One planted buffer per string id; the resolver stand-in answers with these."""

    def __init__(self, machine):
        self.addr = {tid: machine.alloc(TEXT_SIZE) for tid in TEXTS_PLANTED}
        for tid, text in TEXTS_PLANTED.items():
            data = (text.encode("utf-16-le") + b"\0\0")
            machine.mu.mem_write(self.addr[tid], data.ljust(TEXT_SIZE, b"\0"))


class Case:
    """One call: the value, what the buffer already holds and which texts are empty."""

    def __init__(self, machine, texts, value=1234, prefix="Mana: ", empties=(),
                 ebx_in=0x22222222, edi_in=0x33333333, ecx_in=0x44444444):
        self.value = value
        self.prefix = prefix
        self.empties = frozenset(empties)
        self.ebx_in = ebx_in
        self.edi_in = edi_in
        self.ecx_in = ecx_in
        self.texts = texts
        self.dest = machine.alloc(BUFFER_SIZE)

    def arm(self, machine):
        """Seed the buffer with the prefix and plant one empty text per requested id."""
        machine.mu.mem_write(self.dest, bytes(BUFFER_SIZE))     # the previous case's text
        head = units_of(self.prefix)
        if head:
            machine.mu.mem_write(self.dest, struct.pack("<%dH" % len(head), *head))
        machine.w32(self.dest + 2 * len(head), 0)               # its terminator
        for tid, text in TEXTS_PLANTED.items():             # the empties of an earlier case
            units = [] if tid in self.empties else units_of(text)
            data = struct.pack("<%dH" % len(units), *units) + b"\0\0"
            machine.mu.mem_write(self.texts.addr[tid], data.ljust(TEXT_SIZE, b"\0"))

    def text(self, tid):
        """The units the resolver answers for an id, empty for the planted empty ones."""
        return [] if tid in self.empties else units_of(TEXTS_PLANTED[tid])

    def digits(self, claim=None):
        """The text wsprintfA leaves in the scratch, and what a misreading would say."""
        word = self.value & 0xFFFFFFFF
        signed = word - 0x1_0000_0000 if word >= 0x8000_0000 else word
        if claim == "format_hex":
            return f"{word:X}"
        if claim == "format_unsigned":
            return str(word)
        if claim == "format_plus_sign" and signed >= 0:
            return f"+{signed}"
        if claim == "format_padded":
            return f"{signed:4d}"
        return f"{signed:d}"


def entry_stack():
    """The ESP machine.call starts FUN_004e84f0 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


def entry_ebp():
    """The EBP the prologue sets: the return word pushed below the entry ESP."""
    return entry_stack() - 4


def label_for(texts, addr):
    """Frame slots and planted buffers become names; anything else stays an address."""
    base = entry_ebp()
    for name, off in (("num", SLOT_NUM), ("fifth", SLOT_FIFTH), ("sep", SLOT_SEP),
                      ("scratch", SLOT_SCRATCH)):
        if addr == base + off:
            return name
    for tid, spot in texts.addr.items():
        if addr == spot:
            return f"text_{tid:04x}"
    return f"{addr & 0xFFFFFFFF:#x}"


def sources(case, claim=None):
    """The six sources the appends take, in order: a label and the units they add."""
    parts = [(f"text_{ID_SECOND:04x}", case.text(ID_SECOND)),
             ("num", units_of(case.digits(claim))),
             (f"text_{ID_SEP:04x}", case.text(ID_SEP)),
             (f"text_{ID_FIRST:04x}", case.text(ID_FIRST)),
             (f"text_{ID_FIFTH:04x}", case.text(ID_FIFTH)),
             (f"text_{ID_NEWLINE:04x}", case.text(ID_NEWLINE))]
    if claim == "number_append_first":                      # the number leads the six
        parts[0], parts[1] = parts[1], parts[0]
    elif claim == "append_order_rotated":                   # every append shifts one place
        parts = parts[1:] + parts[:1]
    if claim == "fifth_text_swapped":                       # the two expansion texts trade
        parts[3], parts[4] = parts[4], parts[3]
    if claim == "fifth_append_wrong":                       # the 0x5304 text again
        parts[4] = (f"text_{ID_SECOND:04x}", case.text(ID_SECOND))
    if claim == "number_append_src_scratch":                # the ASCII, not the units
        parts[1] = ("scratch", units_of(case.digits(claim)))
    if claim == "empty_text_appended":                      # an empty text still adds a unit
        emptied = (ID_SECOND, None, ID_SEP, ID_FIRST, ID_FIFTH, ID_NEWLINE)
        parts = [(label, [0] if tid in case.empties else added)
                 for (label, added), tid in zip(parts, emptied, strict=True)]
    drops = {"first_append_dropped": 0, "number_append_dropped": 1,
             "separator_append_dropped": 2, "fifth_append_dropped": 4,
             "last_append_dropped": 5}
    if claim in drops:
        parts.pop(drops[claim])
    return parts


def simulate(case, texts, claim=None):
    """The calls one line makes, the buffer they leave and the registers the tail sets.

    ECX and EDX hold the buffer and the last text when the function returns: the
    append stand-in answers with EAX alone, so both stay where the calls left them.
    """
    events = []
    ids = [ID_FIRST, ID_SECOND, ID_FIFTH, ID_SEP]
    if claim == "lookup_order_swapped":
        ids[0], ids[1] = ids[1], ids[0]
    if claim == "first_id_high":
        ids[0] += 0x10000
    if claim == "fifth_id_wrong":
        ids[2] += 1
    if claim == "separator_id_wrong":
        ids[3] += 1
    early = claim == "last_lookup_early"                    # resolved before the appends
    if early:
        events.append(("text_for_id", ID_NEWLINE))
    dropped = {"first_lookup_dropped": 0, "second_lookup_dropped": 1}
    for index, tid in enumerate(ids):
        if claim in dropped and dropped[claim] == index:
            continue
        events.append(("text_for_id", tid))

    parts = sources(case, claim)
    last = f"text_{ID_NEWLINE:04x}"
    for index, (label, _added) in enumerate(parts):
        # the 0xf9e text is resolved between the fifth and the sixth append (0x4e8597);
        # an id the rig has no planting for still answers the newline buffer
        if label == last and index and not early and claim != "last_lookup_dropped":
            events.append(("text_for_id", ID_NEWLINE + 1 if claim == "newline_id_wrong"
                           else ID_NEWLINE))
        if claim == "append_dst_wrong" and index == 0:
            events.append(("wide_append", "other", "scratch", label))
        else:
            events.append(("wide_append", "dest", label))
    if claim == "last_append_dropped" and not early and claim != "last_lookup_dropped":
        events.append(("text_for_id", ID_NEWLINE + 1 if claim == "newline_id_wrong"
                       else ID_NEWLINE))

    head = [] if claim == "prefix_overwritten" else units_of(case.prefix)
    for _label, added in parts:
        head += added
    head.append(0)                       # the terminator the last append writes
    buffer = struct.pack("<%dH" % len(head), *head).ljust(BUFFER_SIZE, b"\0")

    answer = 1
    if claim == "ret_zero":
        answer = 0
    elif claim == "ret_value_echo":
        answer = case.value
    ecx = 0 if claim == "ecx_end_wrong" else case.dest
    edx = texts.addr[ID_FIFTH] if claim == "edx_end_wrong" else texts.addr[ID_NEWLINE]
    ebx = texts.addr[ID_SECOND] if claim == "ebx_clobbered" else case.ebx_in
    edi = texts.addr[ID_FIRST] if claim == "edi_clobbered" else case.edi_in
    ebp = entry_ebp() if claim == "ebp_not_restored" else 0
    esi = 0 if claim == "esi_clobbered" else case.dest
    if claim == "esi_dest_wrong":
        esi = entry_ebp() + SLOT_NUM
    if claim == "all_texts_same":                           # one pointer for every id
        edx = texts.addr[ID_FIRST]
    return events, buffer, answer, ecx, edx, ebx, edi, ebp, esi


class World:
    """The rig: the text lookup and the append recorded, everything else for real."""

    def __init__(self, machine, texts):
        self.machine = machine
        self.texts = texts
        self.events = []
        self.case = None
        machine.hook(TEXT_FOR_ID, self.on_text, 0)
        machine.hook(WIDE_APPEND, self.on_append, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def reg(self, machine, constant):
        return machine.mu.reg_read(constant)

    def on_text(self, machine):
        self.events.append(("text_for_id", self.reg(machine, UC_X86_REG_ECX)))
        return self.texts.addr.get(self.reg(machine, UC_X86_REG_ECX),
                                   self.texts.addr[ID_NEWLINE])

    def on_append(self, machine):
        dest = self.reg(machine, UC_X86_REG_ECX)
        src = self.reg(machine, UC_X86_REG_EDX)
        label = label_for(self.texts, src)
        if dest == self.case.dest:
            self.events.append(("wide_append", "dest", label))
        else:
            self.events.append(("wide_append", "other", dest, label))
        self.append(machine, dest, src)
        return 0

    def append(self, machine, dest, src):
        """The real FUN_00526700: find the buffer's end, copy until a zero unit."""
        end = dest
        while machine.r16(end):
            end += 2
        while True:
            unit = machine.r16(src)
            if unit == 0:
                break
            machine.mu.mem_write(end, struct.pack("<H", unit))
            end += 2
            src += 2
        machine.mu.mem_write(end, b"\0\0")


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, str)
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, world, case, texts, claim=None):
    """One real line against the model, or against a bent model when claimed."""
    world.reset(case)
    want = simulate(case, texts, claim)
    want_events, want_buffer = want[0], want[1]
    diffs = []
    machine.call(FUNC, case.value, ecx=case.ecx_in,
                 regs={"esi": case.dest, "ebx": case.ebx_in, "edi": case.edi_in},
                 limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    left = bytes(mu.mem_read(case.dest, BUFFER_SIZE))
    if left != want_buffer:
        diffs.append(f"the buffer holds {left[:40].hex()}, the model wants {want_buffer[:40].hex()}")
    for name, register, value in (("EAX", UC_X86_REG_EAX, want[2]),
                                  ("ECX", UC_X86_REG_ECX, want[3]),
                                  ("EDX", UC_X86_REG_EDX, want[4]),
                                  ("EBX", UC_X86_REG_EBX, want[5]),
                                  ("EDI", UC_X86_REG_EDI, want[6]),
                                  ("EBP", UC_X86_REG_EBP, want[7]),
                                  ("ESI", UC_X86_REG_ESI, want[8])):
        got = mu.reg_read(register)
        if got != value & 0xFFFFFFFF:
            diffs.append(f"{name} left at {got:#x}, the model wants {value & 0xFFFFFFFF:#x}")
    sp = mu.reg_read(UC_X86_REG_ESP)
    want_sp = entry_stack() + ENTRY_BYTES + (4 if claim == "ret_word_wrong" else 0)
    if sp != want_sp:
        diffs.append(f"ESP left at {sp:#x}, the model wants {want_sp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine, texts):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, texts, value=1234),                                 # the default
        Case(machine, texts, value=0),                                    # a zero value
        Case(machine, texts, value=-1),                                   # a negative value
        Case(machine, texts, value=2147483647),                           # the largest int
        Case(machine, texts, value=-2147483648),                          # the smallest int
        Case(machine, texts, value=7, prefix=""),                         # an empty buffer
        Case(machine, texts, value=9, prefix="Charges"),                  # another prefix
        Case(machine, texts, value=11, empties=(ID_SEP,)),                # an empty separator
        Case(machine, texts, value=13, empties=(ID_FIRST, ID_FIFTH)),     # two empty texts
        Case(machine, texts, value=17, empties=(ID_NEWLINE,)),            # no trailing text
        Case(machine, texts, value=19, prefix="x" * 40),                  # a long prefix
        Case(machine, texts, value=-2147483648, prefix="Min: "),          # both at once
        Case(machine, texts, value=23, ebx_in=0x51515151, edi_in=0x62626262),
        Case(machine, texts, value=29, ecx_in=0x73737373, prefix="A"),
        Case(machine, texts, value=31, empties=(ID_SECOND, ID_SEP)),      # the first two empty
        Case(machine, texts, value=0x7FFFFFFF, prefix="  ", empties=(ID_FIFTH,)),
    ]


def random_cases(rng, machine, texts, count):
    """Values, prefixes and empty texts of their own."""
    words = ("Mana: ", "", "x", "Cost ", "a b c", "y" * 24)
    ids = (ID_FIRST, ID_SECOND, ID_FIFTH, ID_SEP, ID_NEWLINE)
    cases = []
    for _ in range(count):
        cases.append(Case(machine, texts,
                          value=rng.choice([rng.randrange(-2147483648, 2147483648),
                                            rng.randrange(0, 10), rng.randrange(1 << 31)]),
                          prefix=rng.choice(words),
                          empties=tuple(tid for tid in ids if rng.randrange(4) == 0),
                          ebx_in=rng.randrange(0, 1 << 32),
                          edi_in=rng.randrange(0, 1 << 32),
                          ecx_in=rng.randrange(0, 1 << 32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"value {case.value}, prefix {case.prefix!r}, empty "
            f"{sorted(f'{t:04x}' for t in case.empties)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--count", type=int, default=32)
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
    texts = Texts(machine)
    world = World(machine, texts)
    cases = fixed_cases(machine, texts)
    cases += random_cases(random.Random(args.seed), machine, texts,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case, texts)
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
                    verify(machine, world, case, texts, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()