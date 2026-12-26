# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_00405610 (switch_trim_argument), the switch value trimmer.

    cd tools/emu && .venv/bin/python switch_trim_argument.py --exe <game.exe> --mutation-check

# gaps-runs: 00405610

EDI a NUL-terminated string, rewritten in place: the characters of
" \\t\\n:" are skipped from the front, then everything up to the next one of
them is kept and the rest cut, so "  x  y  " trims to "x". The copy goes
through a stack buffer at EBP-0x104 with the set bytes just below it; an
empty input takes the `jle` past both loops. The result is NUL-terminated
and the security cookie (DAT_00749de0 ^ EBP) is checked through
FUN_00681a48 on every path. The same set is is_crash_delim_char's
(crash-report.md: FUN_004055d0 and "Beside it"); the only caller is the
switch parser FUN_00405710 (game-calls.tsv, switches.md). d2d ports the
rule as trim_argument (components/switches/switches.cpp).

The callee stands in for the cookie check and records its argument. Checks
game.exe only: d2d runs this rule on its own strings.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "space_not_a_delim",
    "tab_not_a_delim",
    "newline_not_a_delim",
    "colon_not_a_delim",
    "front_skip_narrower",
    "front_not_skipped",
    "cut_at_end_not_next",
    "no_terminator",
    "cookie_not_checked",
    "cookie_value_wrong",
    "esi_clobbered",
    "edi_clobbered",
)

FUNC = 0x405610
NAME = "switch_trim_argument"
COOKIE_CHECK = 0x681A48            # __security_check_cookie: the saved cookie is compared with it
COOKIE_GLOBAL = 0x749DE0           # DAT_00749de0, xored with EBP for the frame's copy
DELIMS = b" \t\n:"                 # the set at EBP-0x108: space, tab, newline, colon
SENTINEL_SI = 0xE51E51E5           # ESI is pushed and restored; EDI travels as the argument
TAIL = bytes([0xAA] * 8)           # planted past the string's NUL: nothing may write there

SPACE_CLAIMS = {"space_not_a_delim": 0x20, "tab_not_a_delim": 0x09,
                "newline_not_a_delim": 0x0A, "colon_not_a_delim": 0x3A}


class Fatal(Exception):
    """Raised when a hooked callee ends emulation for real (never expected here)."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


def base():
    """The stack top machine.call starts at; this function takes no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class Rig:
    """The cookie check recorded; every path reaches it, so it anchors the run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)

    def on_cookie(self, machine):
        self.events.append(("cookie", machine.mu.reg_read(UC_X86_REG_ECX)))
        return 0


class Case:
    """One run: the planted string and its neighbours."""

    def __init__(self, text="alpha"):
        self.text = text.encode("latin-1")
        self.address = None         # where arm() plants it
        self.dat = 0                # DAT_00749de0 before the run

    def plant(self, machine):
        """The string, its NUL and the sentinel tail; returns the region length."""
        self.address = machine.alloc(len(self.text) + 1 + len(TAIL))
        machine.mu.mem_write(self.address, self.text + b"\0" + TAIL)
        self.dat = machine.r32(COOKIE_GLOBAL)
        return len(self.text)


def model(text, mutation):
    """The bytes the real function must leave behind, under one bent expectation."""
    delims = bytearray(DELIMS)
    for claim, byte in SPACE_CLAIMS.items():
        if mutation == claim:
            delims.remove(byte)
    front = bytes(delims)
    if mutation == "front_not_skipped":
        front = b""
    elif mutation == "front_skip_narrower":
        front = b" "
    index = 0
    while index < len(text) and text[index:index + 1] in front:
        index += 1
    out = bytearray()
    stop = mutation != "cut_at_end_not_next"
    while index < len(text):
        character = text[index:index + 1]
        if stop and character in bytes(delims):
            break
        out.extend(character)
        index += 1
    return bytes(out)


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    want_events = []
    if claim != "cookie_not_checked":
        cookie = case.dat ^ 1 if claim == "cookie_value_wrong" else case.dat
        want_events.append(("cookie", cookie))
    expected = model(case.text, claim)
    before = case.text + b"\0" + TAIL
    if claim == "no_terminator":
        after = expected + before[len(expected):]
    else:
        after = expected + b"\0" + before[len(expected) + 1:]
    fatal_value = None
    try:
        machine.call(FUNC, regs={"esi": SENTINEL_SI, "edi": case.address}, limit=200000)
    except Fatal as err:
        fatal_value = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want_events:
        diffs.append(f"the calls were {rig.events}, the model wants {want_events}")
    if fatal_value is not None:
        diffs.append(f"the run ended with exit({fatal_value:#x}), the model wants a plain return")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != base():
        diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    for name, register in (("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI)):
        expect = 0 if claim == f"{name.lower()}_clobbered" \
            else (SENTINEL_SI if name == "ESI" else case.address)
        got = mu.reg_read(register)
        if got != expect:
            diffs.append(f"{name} left at {got:#x}, the model wants {expect:#x}")
    region = machine.read(case.address, len(before))
    if region != after:
        written = len(expected) + (0 if claim == "no_terminator" else 1)
        diffs.append(f"the string became {region!r}, the model wants {after!r} "
                     f"(first difference at byte "
                     f"{next((i for i, (a, b) in enumerate(zip(region, after)) if a != b), -1)}, "
                     f"{written} written)")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case("alpha"),                              # no delimiter: the string survives untouched
        Case("  x  y  "),                           # front skipped, cut at the next space: "x"
        Case("a b"),                                # a space cuts: "a"
        Case("a\tb"),                               # a tab cuts: "a"
        Case("a\nb"),                               # a newline cuts: "a"
        Case("a:b"),                                # a colon cuts: "a"
        Case("\t:x"),                               # every front character skipped: "x"
        Case(" \t"),                                # all delimiters: the empty string
        Case(""),                                   # an empty input takes the jle past both loops
    ]


def random_cases(rng, count):
    """Strings over the delimiter alphabet and their own."""
    alphabet = ["a", "b", "x", " ", "\t", "\n", ":", "-", "9"]
    cases = []
    for _ in range(count):
        text = "".join(rng.choice(alphabet) for _ in range(rng.randrange(0, 13)))
        cases.append(Case(text))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return f"text {case.text!r}"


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