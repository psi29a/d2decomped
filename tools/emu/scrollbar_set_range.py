# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's scrollbar_set_range FUN_00507f20 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python scrollbar_set_range.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00507f20

    00507f20  CMP dword ptr [ECX],0x5        ; a kind-5 control and no other
    00507f23  JZ 0x00507f41
    00507f25  PUSH 0x56                      ; line 0x56
    00507f27  CALL 0x00408090                ; the file name for that line
    00507f2c  PUSH EAX
    00507f2d  PUSH 0x6cc837                  ; the source file's own name
    00507f32  CALL 0x00408a60                ; which cleans nothing: the code adds 0xc itself
    00507f37  ADD ESP,0xc
    00507f3a  PUSH -0x1
    00507f3c  CALL 0x00681e09                ; the fatal exit; it does not come back here
    00507f41  XOR EAX,EAX
    00507f43  TEST EDX,EDX
    00507f45  SETLE AL                       ; AL = 1 when the value reads 0 or below
    00507f48  SUB EAX,0x1                    ; so EAX is 0 for that case and -1 otherwise
    00507f4b  AND EAX,EDX                    ; which leaves the value when it is above 0, else 0
    00507f4d  MOV dword ptr [ECX + 0x48],EAX
    00507f50  MOV EAX,0x1
    00507f55  RET

(`Disasm 00507F20..00507FA0`, 128 bytes, read on 2026-12-21; the entry ends at the bare `RET` of
0x507f55 and FUN_00507f60 starts at 0x507f60.) A thiscall with ECX the control, EDX the value and no
stack words: a kind word other than 5 takes the assert path at line 0x56 and ends in `FUN_00681e09(-1)`,
and otherwise `+0x48` takes the value when it reads above 0 and 0 when it reads 0 or below, with the
answer 1. There is no null test, so ECX is read as it comes. The neighbour at `0x507f60` (`scrollbar_set_pos`,
src-frontier.md:175) takes `+0x4c` capped by this field.

`XrefsTo 00507f20` lists three sites. `FUN_004fc9b0` (0x4fcbfe) and `FUN_004fcc40` (0x4fcd22) each take
the text list's own scrollbar child at `+0x90` into ECX and pass `[list+0x54] − FUN_004fbab0(list)` in
EDX — a count difference, which is why the field clamps at 0 (textlist-set-scroll-range.md:27);
`FUN_004fc5e0` (`textlist_set_scroll_range`) tail-jumps here at 0x4fc615 with EDX unchanged. names.tsv:1836
and src-frontier.md:174 name this `scrollbar_set_range`; the oracle in textlist-set-scroll-range.py hooks
it rather than runs it, so its own bytes are covered here.

The oracle builds a sentinel-filled control block between two guard bands, writes the case's kind word
over its first dword and calls with that block in ECX and the value in EDX. The assert triad is hooked
so a failure ends the call instead of running on. Observables: whether it ended at the fatal exit and
the log that got there (the line pushed, the string and file name handed to `FUN_00408a60`, the exit
number), every byte of the region after the call, EAX and EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP. d2d has no
kind-5 scrollbar object, so there is nothing to compare it against (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x507F20                     # scrollbar_set_range: thiscall, no stack words of its own
KIND_OFF = 0x0                      # the control's kind word; 5 is a scrollbar
RANGE_OFF = 0x48                    # the field this function stores, clamped at 0
POS_OFF = 0x4C                      # the position field its neighbour caps with this one
BLOCK_SIZE = 0x80                   # covers +0x4c with slack
GUARD = 96                          # a band either side, to catch writes outside the block
SCROLLBAR_KIND = 5
LINE = 0x56                         # the line pushed when the kind word is not 5
SOURCE_NAME = 0x6CC837              # the string FUN_00408a60 is handed
ASSERT_CALLER = 0x408090            # line number in, file name out; cleans nothing
ASSERT_MESSAGE = 0x408A60
FATAL_EXIT = 0x681E09
FILE_NAME_ANSWER = 0xCAFE5EED       # what a hooked FUN_00408090 hands back
ANSWER = 1                          # what the store path returns

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7ED              # what a defect claims these registers hold at the end
# Registers a caller leaves behind. This function saves nothing and writes no register but EAX.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_ESI = 0x507F20A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0x7FFE0000


def mask(value):
    return value & MASK32


def signed(value):
    """A word read as the count it is: `SETLE` after the `TEST` is the signed test."""
    return value - 0x1_0000_0000 if value & 0x8000_0000 else value


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line that got there."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


class Case:
    """A control kind word and the value EDX carries."""

    def __init__(self, kind=SCROLLBAR_KIND, value=1):
        self.kind = mask(kind)
        self.value = mask(value)

    def __repr__(self):
        return f"kind={self.kind:#x} value={signed(self.value):#x}"


class Rig:
    """One emulator; the assert triad is hooked so a failure ends the call instead of running on."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = ()
        machine = self.machine
        # These three clean nothing: the code adds 0xc itself and the exit never returns.
        machine.hook(ASSERT_CALLER, lambda current: self.on_line(current), 0)
        machine.hook(ASSERT_MESSAGE, lambda current: self.on_message(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_exit(current), 0)

    def on_line(self, machine):
        self.events += (("line", machine.arg(0)),)
        return FILE_NAME_ANSWER

    def on_message(self, machine):
        self.events += (("message", machine.arg(0), machine.arg(1), machine.arg(2)),)
        return 0

    def on_exit(self, machine):
        self.events += (("exit", machine.arg(0)),)
        raise Fatal(self.events[-3][1] if len(self.events) >= 3 else -1)

    def run(self, case):
        """Fill a control block and call with it in ECX; return what the region and the log hold."""
        machine = self.machine
        region_size = GUARD * 2 + BLOCK_SIZE
        region = machine.alloc(region_size)
        data = bytearray(block_bytes(case))
        machine.mu.mem_write(region, bytes(data))

        self.events = ()
        got = {"control": region + GUARD, "events": (), "stopped": False}
        try:
            eax = machine.call(FUNC, ecx=region + GUARD, edx=case.value, limit=CALL_LIMIT,
                               regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI, "edi": INCOMING_EDI,
                                     "ebp": INCOMING_EBP})
        except Fatal as stop:
            got["stopped"] = True
            got["line"] = stop.line
        else:
            read = machine.mu.reg_read
            got.update({
                "eax": eax,
                "ecx": read(UC_X86_REG_ECX),
                "edx": read(UC_X86_REG_EDX),
                "ebx": read(UC_X86_REG_EBX),
                "esi": read(UC_X86_REG_ESI),
                "edi": read(UC_X86_REG_EDI),
                "ebp": read(UC_X86_REG_EBP),
                "esp": read(UC_X86_REG_ESP),
                "eip": read(UC_X86_REG_EIP),
            })
        got["events"] = self.events
        got["after"] = bytes(machine.read(region, region_size))
        return got


# No stack words of its own and none it takes back: the stack ends where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000
RET_MAGIC_EIP = emu.RET_MAGIC


def block_bytes(case):
    """The sentinel-filled region with the case's kind word written in."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(GUARD * 2 + BLOCK_SIZE))
    position = GUARD + KIND_OFF
    data[position: position + 4] = case.kind.to_bytes(4, "little")
    return bytes(data)


def stops(case, mutation=None):
    """Whether the call ends at the fatal exit: a kind word that is not 5."""
    if case.kind == SCROLLBAR_KIND:
        return False
    return mutation not in ("kind_test_dropped", "kind_checked_against_four")


def assert_log(line):
    """What one failing path leaves behind: its line, the string and file name, the exit number."""
    return (("line", line), ("message", SOURCE_NAME, FILE_NAME_ANSWER, line), ("exit", MASK32))


def outcome(case, got, mutation=None):
    """What it does: the assert path at line 0x56 with no byte changed, or the clamped value in
    `+0x48`, an answer of 1 and the registers a caller left behind."""
    if stops(case, mutation):
        line = 0x55 if mutation == "kind_line_wrong" else LINE
        return {"stopped": True, "line": line, "after": block_bytes(case),
                "events": () if mutation == "events_missing" else assert_log(line)}

    data = bytearray(block_bytes(case))
    offset = GUARD + POS_OFF if mutation == "offset_wrong" else GUARD + RANGE_OFF
    if case.value & 0x8000_0000 or case.value == 0:      # reads 0 or below, so the field takes 0
        stored = case.value if mutation == "value_stored_unclamped" else 0
    else:
        stored = case.value
    if mutation == "field_always_zero":
        stored = 0
    data[offset: offset + 4] = stored.to_bytes(4, "little")

    return {"stopped": False, "events": (), "after": bytes(data),
            "eax": 0 if mutation == "answer_zero" else ANSWER,
            "ecx": CLOBBERED if mutation == "ecx_clobbered" else got["control"],
            "edx": CLOBBERED if mutation == "edx_clobbered" else case.value,
            "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
            "esi": CLOBBERED if mutation == "esi_clobbered" else INCOMING_ESI,
            "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
            "ebp": CLOBBERED if mutation == "ebp_clobbered" else INCOMING_EBP,
            "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
            "eip": RET_MAGIC_EIP}


MUTATIONS = (
    "kind_test_dropped", "kind_checked_against_four", "kind_line_wrong", "events_missing",
    "value_stored_unclamped", "field_always_zero", "offset_wrong", "answer_zero", "ecx_clobbered",
    "edx_clobbered", "ebx_clobbered", "esi_clobbered", "edi_clobbered", "ebp_clobbered",
    "stack_imbalanced",
)

OK_KEYS = ("stopped", "events", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")
FATAL_KEYS = ("stopped", "line", "events", "after")


def model(case, got, mutation=None):
    """The expected observables for that kind and value."""
    want = outcome(case, got, mutation)
    keys = OK_KEYS if not want["stopped"] else FATAL_KEYS
    return {key: want[key] for key in keys}


def differs(got, want):
    """A one-line report of the first observable that is not what the model expects."""
    for key, expected in want.items():
        found = got.get(key)
        if isinstance(expected, bytes):
            length = min(len(found or b""), len(expected))
            position = next((offset for offset in range(length) if found[offset] != expected[offset]), -1)
            if position < 0 and len(found or b"") != len(expected):
                position = length
            if position >= 0:
                return f"{key} differs at byte {position:#x}"
        elif found != expected:
            return f"{key}: got={found!r} want={expected!r}"
    return None


def fixed_cases():
    """Values above 0, zero and below it in three shapes, then two kinds that are not 5."""
    return (
        Case(SCROLLBAR_KIND, 1),                        # what the callers' difference can be
        Case(SCROLLBAR_KIND, 0x280),                    # a list wider than its visible rows
        Case(SCROLLBAR_KIND, 0),
        Case(SCROLLBAR_KIND, MASK32),                   # -1, a list shorter than it looks
        Case(SCROLLBAR_KIND, 0x80000000),               # and the most negative word there is
        Case(4, 3),                                     # a text list's own kind
        Case(6, MASK32),
    )


def random_case(rng):
    """Mostly scrollbar controls with a random value; the rest draw a kind that is nearly always not
    5."""
    if rng.random() < 0.75:
        kind = SCROLLBAR_KIND
    else:
        kind = rng.choice((0, 1, 2, 3, 4, 6, 7, 8, 9, rng.getrandbits(32)))

    def value():
        return rng.choice((0, 1, MASK32, 0x80000000, rng.getrandbits(32)))

    return Case(kind, value())


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        difference = differs(got, model(case, got, mutation))
        if difference:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} {difference}"
    return None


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} scrollbar_set_range")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()