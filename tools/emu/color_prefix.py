# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify color_prefix (FUN_00447940) against game.exe.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u color_prefix.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00447940

FUN_00447940 puts the chat colour code in front of a wide text, as its
sibling FUN_00447870 does behind one (comcallback.md:111; the caller is
FUN_00447b00, which colours a name part with it). The disassembly is
0x447940..0x447a04: fastcall ECX the buffer holding the text, EDX the colour,
a plain RET answering wide_copy's answer (the destination).

It zeroes a 0x400-byte buffer on its own frame, copies TBL string 0xf9a -
the `ÿc` prefix of comcallback.md:118 - in with FUN_005267e0 (wide_copy),
formats the colour with wsprintfA ("%d" at 0x6d57bc, the import emu wires to
its Python formatter) and decodes it into a three-word slot with FUN_00526320
at a capacity of 2 - utf8_to_units drops the capacity by one first
(0x52634c), so only the FIRST character of the number survives. The prefix
goes through `FUN_00526700` (wcs_cat); a text whose first unit is zero skips
everything, else FUN_00526800 (wide_length) at 0x1f4 or more runs the assert
trio with line 0xb9b and exits -1 (the stubbed exit falls back in), and the
text is appended; last, wide_copy puts the result over the caller's buffer.

The helpers run as stock code; the TBL resolver stands in for its planted
`ÿc` text (this machine has no MPQ folder), wsprintfA through Emu, and the
assert trio hooks. Observables: the final buffer's units up to their NUL with
the untouched 0xcccc tail behind them, EAX, kept EBX/ESI/EDI plus ESP. Ten
mutants - `tbl_id_wrong`, `code_text_wrong`, `number_missing`,
`number_full_string`, `digit_of_color_plus_one`, `text_dropped`,
`order_swapped`, `copyback_skipped`, `limit_off_by_one` and
`final_eax_zeroed` - each diverge on a fixed case (the self-check proves it)
and are caught at the default count and at `--count 1`. Checks game.exe
only.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ECX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x447940                 # color_prefix: fastcall ECX buffer, EDX colour

TEXT_FOR_ID = 0x524A30          # the TBL text of a string id; stands in
RETADDR_OF = 0x408090           # the assert trio's first helper
APP_ERROR = 0x408A60            # the trio's diagnostic
EXIT_PROCESS = 0x681E09         # the trio's exit, one stack word

COLOR_ID = 0xF9A                # string.tbl: the "ÿc" colour prefix
CODE_UNITS = [0xFF, 0x63]       # ÿ c, one unit each
LIMIT = 0x1F4                   # wide_length at or above this is fatal
CAP_WORD = 2                    # utf8_to_units' capacity: first char only
LINE_NO = 0xB9B                 # the assert's line (comcallback.md:111)
EXIT_CODE = 0xFFFFFFFF          # the -1 the exit takes

FILL_UNIT = 0xCCCC              # what surrounds the text before a call
WINDOW_UNITS = 640              # more units than any case's text is long

# No stack arguments: machine.call leaves the return word at BASE - 4 and a
# plain RET ends four bytes above it.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4
EXIT_ESP = ENTRY_SP + 4

ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
EBX_KEEP = 0xEB3EB3EB

CALL_LIMIT = 100000


class CaseFailure(Exception):
    pass


def cstr_bytes(machine, addr):
    """Emu.cstr decodes latin-1; the model compares bytes."""
    return machine.cstr(addr).encode("latin-1")


def signed(value):
    word = value & 0xFFFFFFFF
    return word - 0x1_0000_0000 if word >= 0x8000_0000 else word


def model(case, defect=None):
    """The events and the final units; a claim bends one prediction."""
    events = []
    tbl_id = 0xF9B if defect == "tbl_id_wrong" else COLOR_ID
    events.append(("tbl", tbl_id))

    code = list(CODE_UNITS)
    if defect == "code_text_wrong":
        code = [CODE_UNITS[0]]

    digits = f"{signed(case['color']):d}"
    num_units = [ord(digits[0])]                    # the capacity keeps one
    if defect == "number_missing":
        num_units = []
    elif defect == "number_full_string":
        num_units = [ord(c) for c in digits]
    elif defect == "digit_of_color_plus_one":
        other = f"{signed(case['color'] + 1):d}"
        num_units = [ord(other[0])]

    text = list(case["text_units"])
    prefix = code + num_units
    joined = prefix + text
    if defect == "text_dropped":
        joined = prefix
    elif defect == "order_swapped":
        joined = text + prefix
    if defect == "copyback_skipped":
        joined = text                               # the input, unchanged

    if text and (len(text) > LIMIT if defect == "limit_off_by_one"
                 else len(text) >= LIMIT):
        events.append(("assert", b"", LINE_NO))
        events.append(("exit", EXIT_CODE))

    want_eax = 0 if defect == "final_eax_zeroed" else case["buf"]
    return events, want_eax, joined


def prepare(machine, rig, case):
    """The planted resolver text and the input buffer with its tail fill."""
    machine.mu.mem_write(rig.plant, struct.pack("<2H", *CODE_UNITS) + b"\0\0")
    units = list(case["text_units"]) + [0]
    units += [FILL_UNIT] * (WINDOW_UNITS - len(units))
    packed = struct.pack("<%dH" % WINDOW_UNITS, *units)
    machine.mu.mem_write(case["buf"], packed)


def describe(case):
    return (f"color={case['color']} text_len={len(case['text_units'])} "
            f"buf={case.get('buf', 0):#x}")


class Rig:
    """The resolver stand-in and the assert trio; records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.plant = machine.alloc(0x20)

        machine.hook(TEXT_FOR_ID, self.on_text, 0)
        machine.hook(RETADDR_OF, self.retaddr_of, 0)
        machine.hook(APP_ERROR, self.app_error, 0)
        machine.hook(EXIT_PROCESS, self.exit_process, 1)

    def reset(self, case):
        self.events = []

    def on_text(self, m):
        self.events.append(("tbl", m.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.plant

    def retaddr_of(self, m):
        return 0xCAFEBEEF

    def app_error(self, m):
        self.events.append(("assert", cstr_bytes(m, m.arg(0)),
                            m.arg(2) & 0xFFFFFFFF))
        return 0

    def exit_process(self, m):
        self.events.append(("exit", m.arg(0) & 0xFFFFFFFF))
        return 0


def fixed_cases():
    """The branch runs; the rest varies per case."""
    def units(text):
        return [ord(c) for c in text]

    base = {"color": 3, "text_units": units("hello")}
    long_text = units("aAbB") * 125                 # exactly 500 units
    shorter = long_text[:499]

    def make(**over):
        case = dict(base)
        for key, value in over.items():
            case[key] = value
        return case

    return [
        make(),                                     # a plain prefix line
        make(color=0, text_units=units("z")),       # the zero colour
        make(color=-7, text_units=units("neg")),    # a negative colour
        make(color=30, text_units=units("twodig")), # two digits, one kept
        make(color=5, text_units=[]),               # an empty text
        make(text_units=long_text),                 # 500 units: the assert
        make(text_units=shorter),                   # 499 units: no assert
    ]


def random_case(rng):
    length = rng.choice((0, rng.randrange(1, 20), rng.randrange(495, 506)))
    return {"color": rng.choice((-7, -1, 0, 9, rng.randrange(-30, 100))),
            "text_units": [rng.randrange(0x41, 0x7F)
                           for _ in range(length)]}


def build(machine, rig, case):
    """One buffer per call; stable across mutation reruns."""
    if "buf_block" not in case:
        case["buf_block"] = machine.alloc(2 * (WINDOW_UNITS + 8))
    case["buf"] = case["buf_block"]
    prepare(machine, rig, case)


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, rig, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want_events, want_eax, want_units = model(case, mutation)

    eax = machine.call(FUNC, ecx=case["buf"], edx=case["color"] & 0xFFFFFFFF,
                       limit=CALL_LIMIT,
                       regs={"esi": ESI_KEEP, "edi": EDI_KEEP, "ebx": EBX_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if eax != want_eax:
        raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want_eax:#x}")

    raw = machine.read(case["buf"], 2 * WINDOW_UNITS)
    got = [raw[i] | raw[i + 1] << 8 for i in range(0, len(raw), 2)]
    stop = got.index(0) if 0 in got else len(got)
    want_blob = want_units + [0]
    if got[:stop + 1] != want_blob:
        raise CaseFailure(f"{label}: buffer {got[:stop + 2]}, model says "
                          f"{want_blob}")
    tail = got[stop + 1:]
    if tail and tail != [FILL_UNIT] * len(tail):
        raise CaseFailure(f"{label}: bytes past the NUL were written")

    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP),
                      (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, plain RET wants {EXIT_ESP:#x}")


CLAIMS = (
    "tbl_id_wrong",
    "code_text_wrong",
    "number_missing",
    "number_full_string",
    "digit_of_color_plus_one",
    "text_dropped",
    "order_swapped",
    "copyback_skipped",
    "limit_off_by_one",
    "final_eax_zeroed",
)


def main():
    parser = argparse.ArgumentParser(description="the colour prefix line")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} color_prefix")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()