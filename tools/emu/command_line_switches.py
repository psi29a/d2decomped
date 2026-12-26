# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004058A0 (command_line_switches), the command-line switch pass.

    cd tools/emu && .venv/bin/python command_line_switches.py --exe <game.exe> --mutation-check

# gaps-runs: 004058a0

Fastcall ECX the NUL-terminated command line, one stack word the settings
block base (RET 4): switches.md "The application mode" above it. The scan
walks the line; a `-` at position i hands the text after it to
FUN_00405710 (0x405710), which matches a token and leaves the argument in a
stack buffer, and the character right after a processed dash is never
examined. A matched index picks a record of the real table at DAT_00705091
(stride 0x5c): its first byte is the kind and the dword at +3 the field's
offset into the settings block — kind 0 stores 1, kind 1 stores `atol`
(0x681ebb) of the argument, kind 2 copies it NUL-terminated; anything else
writes nothing. Checked against game.exe only; d2d parses its own switches.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "first_switch_only",
    "last_dash_missed",
    "no_match_consumes",
    "scan_starts_at_one",
    "token_text_includes_dash",
    "bool_not_one",
    "bool_reads_atol",
    "int_sign_lost",
    "string_copy_missing_terminator",
    "string_target_offset_wrong",
    "record_stride_wrong",
    "config_base_ignored",
)

FUNC = 0x4058A0
NAME = "command_line_switches"
TOKEN_LOOKUP = 0x405710          # (argument buffer), RET 4: index or -1, argument left behind
ATOL = 0x681EBB                  # cdecl on the stack buffer; the caller pops it
COOKIE_CHECK = 0x681A48          # the stack cookie verifier, plain RET
KIND_TABLE = 0x705091            # DAT_00705091: 0x5c-byte records, kind byte at +0
FIELD_OFF_AT = 3                 # ... and the field offset dword sits at +3 within one
RECORD_STRIDE = 0x5C             # ... with this stride (the offset table reads it as idx * 0x17 dwords)
BLOCK_SIZE = 0x400               # the settings block the oracle plants
SENTINEL = 0xC3                  # what an untouched field still holds


def base():
    """The stack top machine.call starts at; the function's RET 4 restores it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def parse_atol(text):
    """What the CRT thunk answers for a buffer: an optional sign then digits."""
    value = 0
    index = 0
    sign = 1
    if index < len(text) and text[index] in "+-":
        sign = -1 if text[index] == "-" else 1
        index += 1
    while index < len(text) and "0" <= text[index] <= "9":
        value = value * 10 + (ord(text[index]) - 0x30)
        index += 1
    return sign * value


def dword_bytes(value):
    """A Python int as four little-endian bytes."""
    value &= 0xFFFFFFFF
    return bytes([value & 0xFF, (value >> 8) & 0xFF, (value >> 16) & 0xFF,
                  (value >> 24) & 0xFF])


class Fatal(Exception):
    pass


class Case:
    """One run: a command line and what the token lookup answers for each dash."""

    def __init__(self, line="-windowed", answers=((0, None),)):
        self.line = line
        self.answers = list(answers)      # (index, argument or None) per token call
        self.base_ptr = 0                 # planted by arm()
        self.line_ptr = 0

    def plant(self, machine):
        """The command line and a fresh settings block; sets the registers in play."""
        self.line_ptr = machine.alloc(len(self.line) + 1)
        machine.mu.mem_write(self.line_ptr, self.line.encode() + b"\0")
        self.base_ptr = machine.alloc(BLOCK_SIZE)
        machine.mu.mem_write(self.base_ptr, bytes([SENTINEL]) * BLOCK_SIZE)


class Rig:
    """The token lookup and the CRT thunks recorded and answered from the case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = Case()
        self.queue = []               # a fresh copy per run; the pristine list stays whole
        machine.hook(TOKEN_LOOKUP, self.on_token, 1)
        machine.hook(ATOL, self.on_atol, 0)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)

    def arm(self, case):
        self.case = case
        self.queue = list(case.answers)

    def on_token(self, machine):
        text = machine.cstr(machine.mu.reg_read(UC_X86_REG_EDX))
        answer = self.queue.pop(0) if self.queue else (-1, None)
        index, argument = answer
        self.events.append(("token", text))
        if argument is not None:
            machine.mu.mem_write(machine.arg(0), argument.encode() + b"\0")
        return index

    def on_atol(self, machine):
        text = machine.cstr(machine.arg(0))
        value = parse_atol(text)
        self.events.append(("atol", value))
        return value

    def on_cookie(self, machine):
        return 0


def plan(machine, case, mutation=None):
    """The calls and the block writes game.exe's own code produces; one bend per claim."""
    events = []
    mods = []
    answers = list(case.answers)
    line = case.line
    index = 1 if mutation == "scan_starts_at_one" else 0
    while index < len(line):
        if line[index] != "-":
            index += 1
            continue
        after = index + 1                            # the text runs past the dash
        if after >= len(line):
            if mutation == "last_dash_missed":       # a port that still looks one past it
                events.append(("token", ""))
                if answers:
                    answers.pop(0)
            index = after + 1
            continue
        text = line[after:]
        answer = answers.pop(0) if answers else (-1, None)
        events.append(("token", text))
        token_index, argument = answer
        if mutation == "token_text_includes_dash":
            events[-1] = ("token", "-" + text)
        kind_byte, field_off = 0xFF, 0
        if token_index != -1:                        # the assembly skips a missed lookup
            kind_byte = machine.read(KIND_TABLE + token_index * RECORD_STRIDE, 1)[0]
            stride = 23 if mutation == "record_stride_wrong" else RECORD_STRIDE
            field_off = machine.r32(KIND_TABLE + token_index * stride + FIELD_OFF_AT)
        target = (case.base_ptr if mutation != "config_base_ignored" else 0) + field_off
        if mutation == "string_target_offset_wrong":
            target += 1
        argument_text = argument or ""
        if kind_byte == 0:
            if mutation == "bool_reads_atol":
                events.append(("atol", parse_atol(argument_text)))
            mods.append((target, bytes([2 if mutation == "bool_not_one" else 1])))
        elif kind_byte == 1:
            events.append(("atol", parse_atol(argument_text)))
            value = parse_atol(argument_text)
            if mutation == "int_sign_lost":
                value = abs(value)
            mods.append((target, dword_bytes(value)))
        elif kind_byte == 2:
            payload = argument_text.encode()
            mods.append((target, payload + (b"\0" if mutation !=
                           "string_copy_missing_terminator" else b"")))
        if token_index == -1 and mutation == "no_match_consumes":
            break                                    # a port that gives up on a miss
        index = after + 1                            # the character past the dash is swallowed
        if mutation == "first_switch_only":
            break
    return events, mods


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
    rig.arm(case)
    case.plant(machine)
    want_events, want_mods = plan(machine, case, claim)
    machine.call(FUNC, case.base_ptr, ecx=case.line_ptr, limit=200000)
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    mu = machine.mu
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    expected_block = bytearray(bytes([SENTINEL]) * BLOCK_SIZE)
    for address, payload in want_mods:
        start = address - case.base_ptr
        if 0 <= start and start + len(payload) <= BLOCK_SIZE:
            expected_block[start:start + len(payload)] = payload
    block_now = machine.read(case.base_ptr, BLOCK_SIZE)
    diff = next((offset for offset, (old, new) in enumerate(zip(expected_block, block_now))
                 if old != new), None)
    if diff is not None:
        diffs.append(f"the settings block differs at +{diff:#x}: "
                     f"{block_now[diff]:#x}, expected {expected_block[diff]:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


class CaseFailure(Exception):
    pass


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case("-windowed", ((0, None),)),             # a bool switch stores 1
        Case("-count7", ((11, "7"),)),               # an int switch stores atol("7")
        Case("-nameab", ((14, "ab"),)),              # a string switch copies its argument
        Case("junk -nomatch -count5",                # a miss and then a match further on
             ((-1, None), (11, "5"))),
        Case("", ()),                                # an empty line: nothing at all
        Case("-x-", ((-1, None),)),                  # the dash in last position is never looked up
        Case("-count-5", ((11, "-5"), (-1, None))),  # a negative argument keeps its sign
    ]


def random_cases(rng, count):
    """Lines and answers of their own."""
    fragments = ["window", "count", "name", "x", "act", "-direct", "txt", "-", "", "ab"]
    cases = []
    for _ in range(count):
        pieces = [rng.choice(fragments) for _ in range(rng.randrange(0, 5))]
        line = rng.choice(["", " ", "-"]) .join(pieces) if rng.random() < 0.3 \
            else "".join(f"-{piece}" for piece in pieces)
        answers = []
        for _ in range(line.count("-") + 1):
            token_index = rng.choice([-1, 0, 0, 1, 2, 11, 14])
            argument = None if token_index == -1 else \
                rng.choice(["7", "-5", "ab", "", "3x", " 42"])
            answers.append((token_index, argument))
        cases.append(Case(line, answers))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"line {case.line!r}, answers {case.answers}"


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