# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's control_enabled, FUN_004f9710.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u control_enabled.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004f9710

FUN_004f9710 (`control_enabled`) is a thiscall with no stack arguments and a
plain `RET` (45 bytes, 0x4f9710..0x4f973c; frontend-mainmenus.md "A control's
+8 bit 0"): ECX the control. A null control takes the abort trio of
runtime-support.md "The internal-error path" — `FUN_00408090` with the source
line 0x33f pushed, `FUN_00408a60` with that result and the empty string at
0x6cc837, `ADD ESP,0xc`, then `FUN_00681e09(-1)` — and EAX comes back whatever
the exit hook answers. Past that it reads the dword at `[ECX+8]`, ANDs it with
the mask table at 0x6ce268 (the dwords 1, 2, 4, 8, 0x10, 0x20, 0x40, 0x80, so
bit 0 of the control's flags) and returns it. The answer is therefore the flag
word itself when bit 0 is set and 0 when it is not.

Seven callers ask a control with it (XrefsTo, measured 2026-12-19): the four
account handlers `FUN_004361b0`, `FUN_004369f0`, `FUN_00437730` and
`FUN_004378d0`, then `FUN_00441240` (0x44124f, the chat dialog's OK button),
`FUN_004439f0` (0x4439ff) and `FUN_004456d0` (0x4456df, the create-game
panel's create button, create_game_activate.md).

The oracle hooks the three abort callees and builds a control block per case.
Observables: the three call records of the abort arm, EAX on both arms, ESP
after the return and the control block left untouched. The mutants invert the
null test, read the wrong field offset, mask with a neighbour of the table,
return the flag word unmasked, skip the abort and return the raw field, or
hand the diagnostic the wrong string. Checks game.exe only: d2d has no
counterpart of this accessor yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4F9710
ASSERT_CALLER = 0x408090                # FUN_00408090: hands back its call site
DIAGNOSTIC = 0x408A60                   # FUN_00408a60: the internal-error report
EXIT = 0x681E09                         # FUN_00681e09: exit(-1)
LINE = 0x33F                            # the source line the null arm pushes
EMPTY_STRING = 0x6CC837                 # DAT_006cc837, a single NUL byte
MASK_TABLE = 0x6CE268                   # the dwords 1, 2, 4 .. 0x80
FLAGS_OFFSET = 0x8                      # the control's flag word
BLOCK_SIZE = 0x20                       # the control block the oracle builds
CALLER_RETURN = 0xF00DBEEF              # what the caller-address hook answers
EXIT_RETURN = 0xF00DCAFE                # what the exit hook answers
KEEP = 0xA5A5A5A5                       # the preset of the block's other words
NULL_BLOCK = emu.HEAP + 0x200           # a mapped block: the null arm's JNZ is not taken,
                                        # so [ECX+8] is read from it and EAX never used
MASK = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


class Aborted(Exception):
    """The exit(-1) the null arm ends on: game.exe does not come back from it."""


class Rig:
    """Hooks the abort trio; records what the null arm hands it."""

    def __init__(self, machine):
        self.calls = []
        machine.hook(ASSERT_CALLER, self.assert_caller, 0)
        machine.hook(DIAGNOSTIC, self.diagnostic, 0)
        machine.hook(EXIT, self.exit, 1)

    def assert_caller(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return CALLER_RETURN

    def diagnostic(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def exit(self, machine):
        self.calls.append(("exit", machine.arg(0)))
        raise Aborted(machine.arg(0))


def model(flags, mutation=None):
    """(abort calls, EAX or None when the run ends on the exit) from the flag word."""
    null = flags is None
    if mutation == "null_test_inverted":
        null = not null
    if null:
        calls = [("assert", LINE), ("report", EMPTY_STRING, CALLER_RETURN, LINE),
                 ("exit", (-1) & MASK)]
        if mutation == "report_string_wrong":
            calls[1] = ("report", 0, CALLER_RETURN, LINE)
        return calls, None
    mask = 1
    field = 0 if flags is None else flags
    if mutation == "field_offset_wrong":
        field ^= 0x55555555              # the model reads +4, where verify planted a flip
    if mutation == "mask_neighbour":
        mask = 2                         # bit 1 of the table instead of bit 0
    value = field & mask
    if mutation == "mask_dropped":
        value = field
    return [], value


def fixed_cases():
    """(flag word): bit 0 set and clear, the high bit, and the two edges."""
    return [0x00000001, 0x00000000, 0x80000000, 0x80000001, 0xFFFFFFFE,
            0x0000FFFE, 0x5A5A5A5A]


def random_case(rng):
    flags = rng.choice([0, 1, 2, 0x80, 0x7F, 0xFF, 0x80000000, 0x80000001,
                        rng.getrandbits(32)])
    return flags & MASK


def build_control(machine, flags):
    """A control block whose +8 word is `flags`; the rest is preset."""
    block = machine.alloc(BLOCK_SIZE)
    machine.mu.mem_write(block, bytes().join(
        KEEP.to_bytes(4, "little") for _ in range(BLOCK_SIZE // 4)))
    machine.w32(block + FLAGS_OFFSET, flags)
    return block


def describe(flags):
    return "null" if flags is None else f"flags={flags & MASK:#x}"


def verify(machine, rig, flags, entry_sp, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    rig.calls = []
    block = None
    if flags is None:
        ecx = 0
    else:
        block = build_control(machine, flags)
        if mutation == "field_offset_wrong":
            # the model would read +4; plant a different word there so the read shows
            machine.w32(block + 0x4, (flags ^ 0x55555555) & MASK)
        ecx = block
    want = model(flags, mutation)
    try:
        eax = machine.call(ADDR, ecx=ecx, limit=200)
        ended = None
    except Aborted as stop:
        eax, ended = None, stop.args[0]
    if rig.calls != want[0]:
        raise CaseFailure(f"{describe(flags)}: abort calls {rig.calls}, model says {want[0]}")
    if want[1] is None:
        if ended != (-1) & MASK:
            raise CaseFailure(f"{describe(flags)}: the run ended on {ended}, "
                              f"the model says exit(-1)")
        return None
    if ended is not None:
        raise CaseFailure(f"{describe(flags)}: the run ended on exit({ended:#x}), "
                          f"the model returns")
    if eax != want[1]:
        raise CaseFailure(f"{describe(flags)}: EAX {eax:#x}, model says {want[1]:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(flags)}: the call did not return")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != entry_sp + 4:
        raise CaseFailure(f"{describe(flags)}: ESP {sp:#x}, the plain RET wants {entry_sp + 4:#x}")
    if block is not None and mutation != "field_offset_wrong":
        if machine.r32(block + FLAGS_OFFSET) != flags & MASK:
            raise CaseFailure(f"{describe(flags)}: the control's flag word changed")
    return eax


CLAIMS = (
    "null_test_inverted",
    "mask_neighbour",
    "mask_dropped",
    "field_offset_wrong",
    "report_string_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the control's enabled bit")
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4       # the return word, no argument
    cases = [None] + fixed_cases()
    cases += [random_case(rng) for _ in range(max(0, args.count - len(cases)))]

    for number, flags in enumerate(cases):
        try:
            verify(machine, rig, flags, entry_sp)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(flags)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} control_enabled")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, flags in enumerate(cases):
                try:
                    verify(machine, rig, flags, entry_sp, claim)
                except CaseFailure as err:
                    found = (number, describe(flags), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{ADDR:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()