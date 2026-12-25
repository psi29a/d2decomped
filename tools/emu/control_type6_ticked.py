# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's control_type6_ticked FUN_00500960 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python control_type6_ticked.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00500960

    00500960  CMP dword ptr [ECX],0x6        ; a type-6 control and no other
    00500963  JZ 0x00500981
    00500965  PUSH 0x65                      ; line 0x65
    00500967  CALL 0x00408090                ; the file name for that line
    0050096c  PUSH EAX
    0050096d  PUSH 0x6cc837                  ; the source file's own name
    00500972  CALL 0x00408a60                ; which cleans nothing: the code adds 0xc itself
    00500977  ADD ESP,0xc
    0050097a  PUSH -0x1
    0050097c  CALL 0x00681e09                ; the fatal exit; it does not come back here
    00500981  CMP dword ptr [ECX + 0x44],0x0
    00500985  JZ 0x00500993                  ; either word clear answers 0
    00500987  CMP dword ptr [ECX + 0x48],0x0
    0050098b  JZ 0x00500993
    0050098d  MOV EAX,0x1
    00500992  RET
    00500993  XOR EAX,EAX
    00500995  RET

(`Disasm 00500960..005009E0`, 128 bytes, read on 2026-12-21; the entry ends at the second bare `RET`
of 0x400+0x500995 and FUN_005009a0 starts at 0x5009a0.) A thiscall with ECX the control, no stack words
and EDX never read. A kind word other than 6 takes the assert path at line 0x65 and ends in
`FUN_00681e09(-1)`; otherwise the answer is 1 when both dwords at `+0x44` and `+0x48` are nonzero and 0
when either is clear. Nothing is written and nothing is saved: EBP, ESI and EDI come out as they went
in, and so does ECX.

The neighbour at `0x5009a0` sets both of those words from EDX under the same kind check (its line 0x72),
which is what makes them a pair rather than two fields. `XrefsTo 00500960` lists five sites in four
functions — `FUN_00443630` (0x44373c), `FUN_004451c0` (0x4451c6), `FUN_00445550` (0x445556) and
`FUN_004456d0` twice (0x445771, 0x44599f) — each asking about the level-difference button
`DAT_00798c40`, as chatdlg.md:371 and create_game_activate.md:41 describe it. names.tsv gains its row
here; nothing named this before 2026-12-21.

The oracle builds a sentinel-filled control block between two guard bands, writes the case's kind word
over its first dword and its two words at `+0x44` and `+0x48`, then calls with that block in ECX. The
assert triad is hooked so a failure ends the call instead of running on. Observables: whether it ended
at the fatal exit and the log that got there (the line pushed, the string and file name handed to
`FUN_00408a60`, the exit number), every byte of the region after the call, EAX and
EBX/ECX/EDX/ESI/EDI/EBP/ESP/EIP. d2d has no type-6 control object, so there is nothing to compare it
against (not compared).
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
FUNC = 0x500960                     # control_type6_ticked: thiscall, no stack words of its own
KIND_OFF = 0x0                      # the control's kind word; 6 is the type these buttons are
FIRST_WORD_OFF = 0x44               # one of the two dwords the answer reads
SECOND_WORD_OFF = 0x48              # and the other; FUN_005009a0 sets both from EDX
BLOCK_SIZE = 0x80                   # covers +0x48 with slack
GUARD = 96                          # a band either side, to catch writes outside the block
TYPE_SIX = 6
LINE = 0x65                         # the line pushed when the kind word is not 6
SOURCE_NAME = 0x6CC837              # the string FUN_00408a60 is handed
ASSERT_CALLER = 0x408090            # line number in, file name out; cleans nothing
ASSERT_MESSAGE = 0x408A60
FATAL_EXIT = 0x681E09
FILE_NAME_ANSWER = 0xCAFE5EED       # what a hooked FUN_00408090 hands back

MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
CLOBBERED = 0xC1ABE7ED              # what a defect claims these registers hold at the end
# Registers a caller leaves behind. This function saves nothing and reads no register but ECX.
INCOMING_EAX = 0x5A10C0DE
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xBEEFBAAD
INCOMING_ESI = 0x500960A
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0x7FFE0000


def mask(value):
    return value & MASK32


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line that got there."""

    def __init__(self, line):
        super().__init__(line)
        self.line = line


class Case:
    """A control kind word and the two dwords its answer reads."""

    def __init__(self, kind=TYPE_SIX, first=1, second=1):
        self.kind = mask(kind)
        self.first = mask(first)
        self.second = mask(second)

    def __repr__(self):
        return f"kind={self.kind:#x} +0x44={self.first:#x} +0x48={self.second:#x}"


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
            eax = machine.call(FUNC, ecx=region + GUARD, edx=INCOMING_EDX, limit=CALL_LIMIT,
                               regs={"eax": INCOMING_EAX, "ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                     "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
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
    """The sentinel-filled region with the case's kind word and its two dwords written in."""
    data = bytearray((0x5B + 0x1F * offset) & 0xFF for offset in range(GUARD * 2 + BLOCK_SIZE))
    for offset, word in ((KIND_OFF, case.kind), (FIRST_WORD_OFF, case.first),
                         (SECOND_WORD_OFF, case.second)):
        position = GUARD + offset
        data[position: position + 4] = word.to_bytes(4, "little")
    return bytes(data)


def answer_is_one(case, mutation=None):
    """Whether both dwords have to be clear for the answer to be 0."""
    if mutation == "kind_test_dropped" or case.kind == TYPE_SIX:
        first, second = case.first != 0, case.second != 0
    else:
        first, second = True, True               # a defect that never reaches the words
    if mutation == "first_word_ignored":
        first = case.second != 0
    if mutation == "second_word_ignored":
        second = case.first != 0
    if mutation == "answer_inverted":
        return not (first and second)
    return first and second


def stops(case, mutation=None):
    """Whether the call ends at the fatal exit: a kind word that is not 6."""
    return case.kind != TYPE_SIX and mutation != "kind_test_dropped" \
        and mutation != "kind_checked_against_two"


def assert_log(line):
    """What one failing path leaves behind: its line, the string and file name, the exit number."""
    return (("line", line), ("message", SOURCE_NAME, FILE_NAME_ANSWER, line), ("exit", MASK32))


def outcome(case, got, mutation=None):
    """What it does: the assert path at line 0x65 with no byte changed, or an answer and the
    registers a caller left behind."""
    if stops(case, mutation):
        line = 0x64 if mutation == "kind_line_wrong" else LINE
        return {"stopped": True, "line": line, "after": block_bytes(case),
                "events": () if mutation == "events_missing" else assert_log(line)}

    data = bytearray(block_bytes(case))
    if mutation == "a_word_cleared":             # and one that writes over the second dword
        position = GUARD + SECOND_WORD_OFF
        data[position: position + 4] = (0).to_bytes(4, "little")

    return {"stopped": False, "events": (), "after": bytes(data),
            "eax": 1 if answer_is_one(case, mutation) else 0,
            "ecx": case.first if mutation == "ecx_clobbered" else got["control"],
            "edx": 0 if mutation == "edx_clobbered" else INCOMING_EDX,
            "ebx": CLOBBERED if mutation == "ebx_clobbered" else INCOMING_EBX,
            "esi": CLOBBERED if mutation == "esi_clobbered" else INCOMING_ESI,
            "edi": CLOBBERED if mutation == "edi_clobbered" else INCOMING_EDI,
            "ebp": CLOBBERED if mutation == "ebp_clobbered" else INCOMING_EBP,
            "esp": ENTRY_SP + (4 if mutation == "stack_imbalanced" else 0),
            "eip": RET_MAGIC_EIP}


MUTATIONS = (
    "kind_test_dropped", "kind_checked_against_two", "kind_line_wrong", "events_missing",
    "answer_inverted", "first_word_ignored", "second_word_ignored", "a_word_cleared",
    "ebx_clobbered", "ecx_clobbered", "edx_clobbered", "esi_clobbered", "edi_clobbered",
    "ebp_clobbered", "stack_imbalanced",
)

OK_KEYS = ("stopped", "events", "after", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")
FATAL_KEYS = ("stopped", "line", "events", "after")


def model(case, got, mutation=None):
    """The expected observables for that kind and its two dwords."""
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
    """Both dwords set, each clear on its own and both clear; two large words; then three kinds that
    are not 6."""
    return (
        Case(TYPE_SIX, 1, 1),                    # a button with both words set
        Case(TYPE_SIX, 1, 0),
        Case(TYPE_SIX, 0, 1),
        Case(TYPE_SIX, 0, 0),
        Case(TYPE_SIX, MASK32, 0x80000000),      # words that read as negative
        Case(5, 1, 1),                           # a control of the neighbouring kind
        Case(2, 0x11111111, 0x22222222),
        Case(7, MASK32, 1),
    )


def random_case(rng):
    """Mostly type-6 controls with random dwords; the rest draw a kind that is nearly always not 6."""
    if rng.random() < 0.75:
        kind = TYPE_SIX
    else:
        kind = rng.choice((0, 1, 2, 3, 4, 5, 7, 8, 9, rng.getrandbits(32)))
    def word():
        return rng.choice((0, 1, MASK32, 0x80000000, rng.getrandbits(32)))

    return Case(kind, word(), word())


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} control_type6_ticked")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()