# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00402C60 (crash_module_line), a module's DBG-MODULE line.

    cd tools/emu && .venv/bin/python crash_module_line.py --exe <game.exe> --mutation-check

# gaps-runs: 00402c60

ESI the module record (0x228 bytes) and EDI the output buffer of 0x400
(crash-report.md: FUN_00402ee0 writes one line per module with it). The
buffer's first byte is zeroed, then a " %8x" of the dword at +0x224 goes to
a frame local when that dword is set (an unsigned test skips only zero),
the GUID "{%08x-%04x-%04x-%02x...}" is built from +0x20c, the words at
+0x210/+0x212 and the bytes +0x214..+0x21b into a second local, and the
line "DBG-MODULE<%p %08x \"%s\" \"%s\" %u %s %u %u%s>" is formatted with
the base, the dword at +4, the strings at +8 and +0x108, +0x208, the GUID
local, +0x21c, +0x220 and the " %8x" local. Each __snprintf_s call (EDI
the buffer for the line; the two locals for the parts) is made through
0x6824cb with -1 as its count. Checked against game.exe only; d2d has no
crash reports of its own beyond Sentry's.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "info_sn_called_when_zero",
    "leading_nul_skipped",
    "guid_order_swapped",
    "guid_bytes_shifted",
    "module_name_ptr_wrong",
    "timestamp_field_wrong",
    "age_field_wrong",
    "info_size_wrong",
    "module_capacity_wrong",
    "frame_slot_swapped",
    "u_fields_swapped",
    "tail_order_swapped",
)

FUNC = 0x402C60                 # ESI the record, EDI the buffer; plain RET
NAME = "crash_module_line"
SNPRINTF = 0x6824CB             # __snprintf_s(buf, size, -1, fmt, ...), plain RET
FORMAT_INFO = 0x6FFBAC          # " %8x"
FORMAT_GUID = 0x6FFBB4          # "{%08x-%04x-%04x-%02x%02x%02x%02x%02x%02x%02x%02x}"
FORMAT_LINE = 0x6FFBE8          # "DBG-MODULE<%p %08x \"%s\" \"%s\" %u %s %u %u%s>"
INFO_AT = 0x224                 # the dword behind " %8x" when set
LINE_CAPACITY = 0x400
INFO_CAPACITY = 0x10
GUID_CAPACITY = 0x28


def base():
    """The stack top machine.call starts at; the plain RET restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One run: a module record's fields and the output buffer."""

    def __init__(self, base_value=0x10000000, size_word=0x005F0000,
                 field_208=0x2A, field_21c=0x3C, field_220=0x4D, age=0x1234ABCD,
                 guid_dword=0xDEADBEEF, guid_word_a=0xBEEF, guid_word_b=0xDA0D):
        self.base_value = base_value & 0xFFFFFFFF
        self.size_word = size_word & 0xFFFFFFFF
        self.field_208 = field_208 & 0xFFFFFFFF
        self.field_21c = field_21c & 0xFFFFFFFF
        self.field_220 = field_220 & 0xFFFFFFFF
        self.age = age & 0xFFFFFFFF
        self.guid_dword = guid_dword & 0xFFFFFFFF
        self.guid_word_a = guid_word_a & 0xFFFF
        self.guid_word_b = guid_word_b & 0xFFFF
        # the eight bytes of the GUID's tail, all distinct
        self.guid_tail = [1, 2, 3, 4, 5, 6, 7, 8]

    def plant(self, machine):
        """The record with every field set and a junk-filled buffer."""
        self.rec_ptr = machine.alloc(0x228)
        machine.mu.mem_write(self.rec_ptr, bytes(0x228))
        machine.w32(self.rec_ptr + 0x0, self.base_value)
        machine.w32(self.rec_ptr + 0x4, self.size_word)
        machine.mu.mem_write(self.rec_ptr + 0x8, b"game.exe\0")
        machine.mu.mem_write(self.rec_ptr + 0x108, b"ModuleText\0")
        machine.w32(self.rec_ptr + 0x20C, self.guid_dword)
        machine.mu.mem_write(self.rec_ptr + 0x210, self.guid_word_a.to_bytes(2, "little"))
        machine.mu.mem_write(self.rec_ptr + 0x212, self.guid_word_b.to_bytes(2, "little"))
        for index, value in enumerate(self.guid_tail):
            machine.mu.mem_write(self.rec_ptr + 0x214 + index, bytes([value]))
        machine.w32(self.rec_ptr + 0x208, self.field_208)
        machine.w32(self.rec_ptr + 0x21C, self.field_21c)
        machine.w32(self.rec_ptr + 0x220, self.field_220)
        machine.w32(self.rec_ptr + INFO_AT, self.age)
        self.buf_ptr = machine.alloc(0x410)
        machine.mu.mem_write(self.buf_ptr, b"\x41" * 0x410)


class Rig:
    """The three snprintf calls recorded; frame pointers stored relative to EBP."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(SNPRINTF, self.on_snprintf, 0)

    def on_snprintf(self, machine):
        fmt = machine.arg(3)
        ebp = machine.mu.reg_read(UC_X86_REG_EBP)
        buf, size = machine.arg(0), machine.arg(1)
        if fmt == FORMAT_INFO:
            self.events.append(("info_sn", (buf - ebp) & 0xFFFFFFFF, size, fmt, machine.arg(4)))
        elif fmt == FORMAT_GUID:
            args = tuple(machine.arg(i) for i in range(4, 15))
            self.events.append(("guid_sn", (buf - ebp) & 0xFFFFFFFF, size, fmt) + args)
        else:
            head = tuple(machine.arg(i) for i in range(4, 9))
            args = tuple(machine.arg(i) for i in range(9, 13))
            self.events.append(("module_sn", buf, size, fmt) + head
                               + ((args[0] - ebp) & 0xFFFFFFFF,)
                               + args[1:3]
                               + ((args[3] - ebp) & 0xFFFFFFFF,))
        return 0


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim."""
    events = []
    with_info = case.age != 0 or mutation == "info_sn_called_when_zero"
    if with_info:
        info_value = case.field_220 if mutation == "age_field_wrong" else case.age
        info_size = 0xF if mutation == "info_size_wrong" else INFO_CAPACITY
        events.append(("info_sn", -0x14 & 0xFFFFFFFF, info_size, FORMAT_INFO, info_value))

    tail_bytes = (case.guid_tail[1:] + [case.field_21c & 0xFF]) \
        if mutation == "guid_bytes_shifted" else list(case.guid_tail)
    first, second = case.guid_dword, case.guid_word_a
    if mutation == "guid_order_swapped":
        first, second = second, first
    guid_event = ("guid_sn", -0x3C & 0xFFFFFFFF, GUID_CAPACITY, FORMAT_GUID,
                  first, second, case.guid_word_b) + tuple(tail_bytes)

    head = (case.base_value, case.size_word, case.rec_ptr + 8, case.rec_ptr + 0x108,
            case.field_208)
    if mutation == "module_name_ptr_wrong":
        head = (case.base_value, case.size_word, case.rec_ptr + 0x108, case.rec_ptr + 0x108,
                case.field_208)
    if mutation == "timestamp_field_wrong":
        head = (head[0], case.field_21c) + head[2:]

    line_event = ("module_sn", case.buf_ptr, LINE_CAPACITY, FORMAT_LINE) + head \
        + (-0x3C & 0xFFFFFFFF, case.field_21c, case.field_220, -0x14 & 0xFFFFFFFF)
    if mutation == "frame_slot_swapped":
        line_event = ("module_sn", case.buf_ptr, LINE_CAPACITY, FORMAT_LINE) + head \
            + (-0x14 & 0xFFFFFFFF, case.field_21c, case.field_220, -0x3C & 0xFFFFFFFF)
    if mutation == "module_capacity_wrong":
        line_event = ("module_sn", case.buf_ptr, 0x3FF, FORMAT_LINE) + line_event[4:]
    if mutation == "u_fields_swapped":
        slot = list(line_event)
        slot[10], slot[11] = slot[11], slot[10]
        line_event = tuple(slot)

    if mutation == "tail_order_swapped":
        return events + [line_event, guid_event]
    return events + [guid_event, line_event]


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join([event[0]] + [word(v) for v in event[1:]]) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    want_events = plan(case, claim)
    machine.call(FUNC, regs={"esi": case.rec_ptr, "edi": case.buf_ptr}, limit=200000)
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    first_byte = mu.mem_read(case.buf_ptr, 1)[0]
    want_first = 0x41 if claim == "leading_nul_skipped" else 0
    if first_byte != want_first:
        diffs.append(f"[edi] holds {first_byte:#x}, the model wants {want_first:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(),                                        # every field set, the happy line
        Case(age=0),                                   # no " %8x" part at all
        Case(age=1),                                   # the smallest nonzero dword
        Case(field_208=0, field_21c=0, field_220=0),   # zero format fields still print
    ]


def random_cases(rng, count):
    """Records of their own."""
    cases = []
    for _ in range(count):
        cases.append(Case(
            base_value=rng.getrandbits(32), size_word=rng.getrandbits(32),
            field_208=rng.choice([0, rng.getrandbits(32)]),
            field_21c=rng.choice([0, rng.getrandbits(32)]),
            field_220=rng.choice([0, rng.getrandbits(32)]),
            age=rng.choice([0, 0, rng.getrandbits(32)]),
            guid_dword=rng.getrandbits(32),
            guid_word_a=rng.getrandbits(16), guid_word_b=rng.getrandbits(16)))
        cases[-1].guid_tail = [rng.getrandbits(8) for _ in range(8)]
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"base {case.base_value:#x}, size {case.size_word:#x}, age {case.age:#x}, "
            f"21c {case.field_21c:#x}, 220 {case.field_220:#x}")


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

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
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