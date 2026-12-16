# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's wide append, FUN_00526700.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u wide_concat.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 00526700

FUN_00526700 (`wide_concat`, the name chatdlg-panel-build.md:105 gives it) is
fastcall: ECX the destination buffer of 16-bit units, EDX the source. It walks
the destination to its terminator — starting at unit 0 when that first unit is
already 0, else from unit 1 while the units stay nonzero — then copies the
source unit by unit, terminator included, and leaves the destination pointer in
EAX. `FUN_005267e0` (`wide_copy`, names.tsv) is the same shape without the walk.

The oracle fills a destination buffer with text of its own and a source buffer
with the units to append, runs the entry, and checks the whole destination
block, that the source is untouched, the pointer EAX carries, ESI across the
`PUSH`/`POP` and the return landing on the magic address.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP,
                               UC_X86_REG_ESI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x526700
UNITS = 16
BYTES = UNITS * 2
FILL = 0x5A5A                        # the units the buffer holds past its text
ESI_IN = 0x33445566


class CaseFailure(Exception):
    pass


class Case:
    """One append: the destination's text units and the source's units."""

    def __init__(self, dst, src):
        self.dst = tuple(dst)
        self.src = tuple(src)


def block(words):
    return bytes().join(word.to_bytes(2, "little") for word in words)


def buffer(text):
    """The destination buffer's units: the text, its terminator, then filler."""
    return list(text) + [0] + [FILL] * (UNITS - len(text) - 1)


class Scene:
    """Two buffers of UNITS units, the rest of each zeroed."""

    def __init__(self, machine, case):
        self.machine = machine
        self.dst = machine.alloc(BYTES)
        self.src = machine.alloc(BYTES)
        machine.mu.mem_write(self.dst, block(buffer(case.dst)))
        machine.mu.mem_write(self.src, block(list(case.src) + [0] * (UNITS - len(case.src))))

    def image(self):
        return self.machine.read(self.dst, BYTES), self.machine.read(self.src, BYTES)


def model(case, claim=None):
    """The destination's units after the append.

    Computed from the case alone, never from what the run recorded.
    """
    out = buffer(case.dst) + [0] * 4               # a tail a mutant may reach
    if out[0] == 0:
        index = 0
    else:
        index = 1
        if claim != "scan_stops_at_first":
            while out[index] != 0:
                index += 1
    if claim == "scan_starts_at_zero":
        index = 0
    if claim == "copy_index_off_by_one":
        index += 1
    source = list(case.src) + [0]        # the source buffer's own terminator ends the copy
    if claim == "source_offset_wrong":
        source = source[1:]
    for offset, word in enumerate(source):
        if word == 0 and claim == "terminator_not_written":
            break
        out[index + offset] = word
        if word == 0:
            break
    return out[:UNITS]


CLAIMS = (
    "scan_starts_at_zero",
    "scan_stops_at_first",
    "copy_index_off_by_one",
    "terminator_not_written",
    "source_offset_wrong",
    "returns_source",
)


def fixed_cases():
    """(name, Case): each announced boundary."""
    return [
        # an empty destination takes the append at unit 0
        ("empty_dst", Case([], [0x61, 0x62])),
        # two units of text: the walk passes both
        ("two_units", Case([0x61, 0x62], [0x63, 0x64])),
        # a single unit of text
        ("one_unit", Case([0x61], [0x62, 0x63])),
        # an empty source only rewrites the terminator
        ("empty_src", Case([0x61, 0x62], [])),
        # a unit outside ASCII stays a unit
        ("high_unit", Case([0x61, 0x62], [0x4E00, 0x0063])),
        # the walk stops on the first zero it meets
        ("long_dst", Case([0x61 + i for i in range(8)], [0x62])),
        # the append fills the buffer up to its last unit
        ("full_buffer", Case([0x61 + i for i in range(UNITS - 2)], [])),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        held = rng.randrange(0, UNITS - 2)              # text units already in the buffer
        room = UNITS - held - 2                         # units left for the source and its NUL
        dst = [rng.randrange(1, 0x10000) for _ in range(held)]
        src = [rng.choice((rng.randrange(1, 0x10000), rng.randrange(0x4E00, 0x9FA6)))
               for _ in range(rng.randrange(0, room + 1))]
        cases.append(("random", Case(dst, src)))
    return cases


def describe(case):
    return (f"dst=[{', '.join(f'{w:#x}' for w in case.dst[:6])}] "
            f"src=[{', '.join(f'{w:#x}' for w in case.src[:6])}]")


def verify(machine, scene, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    dst_before, src_before = scene.image()
    machine.call(ADDR, ecx=scene.dst, edx=scene.src, regs={"esi": ESI_IN}, limit=2000)
    dst_after, src_after = scene.image()
    want = model(case, claim)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{describe(case)}: the call did not return")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"{describe(case)}: the call left ESP at {esp:#x}")
    want_bytes = block(want)
    if dst_after != want_bytes:
        raise CaseFailure(f"{describe(case)}: the destination is {dst_after[:16].hex(' ')}, "
                          f"model wants {want_bytes[:16].hex(' ')}")
    if src_after != src_before:
        raise CaseFailure(f"{describe(case)}: the source moved")
    want_eax = scene.src if claim == "returns_source" else scene.dst
    if machine.mu.reg_read(UC_X86_REG_EAX) != want_eax:
        raise CaseFailure(f"{describe(case)}: EAX {machine.mu.reg_read(UC_X86_REG_EAX):#x}, "
                          f"model wants {want_eax:#x}")
    if machine.mu.reg_read(UC_X86_REG_ESI) != ESI_IN:
        raise CaseFailure(f"{describe(case)}: ESI came back "
                          f"{machine.mu.reg_read(UC_X86_REG_ESI):#x}")
    return dst_after


def main():
    parser = argparse.ArgumentParser(description="the wide append")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases()
    extra = max(0, args.count - len(cases))
    cases += random_cases(rng, extra)

    for number, (name, case) in enumerate(cases):
        scene = Scene(machine, case)
        try:
            verify(machine, scene, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_00526700 wcs_cat")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                scene = Scene(machine, case)
                try:
                    verify(machine, scene, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_00526700.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()
