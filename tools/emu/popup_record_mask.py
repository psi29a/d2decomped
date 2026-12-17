# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's popup record mask FUN_004fa420 (ret 8, two stack arguments).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u popup_record_mask.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004fa420

FUN_004fa420 (`popup_record_mask`) takes a popup record and a flag and edits the dword
at `record + 8`: with a nonzero flag it ORs in the mask at `DAT_006ce274`, and with a
zero flag it ANDs with the mask at `DAT_006ce2f4` (measured 2026-12-14 over
`0x4fa420..0x4fa443`). frontend-mainmenus.md:33 calls it the control's `+8` bit 3 and
chatdlg.md:320 lists it as the call that sets that bit on four entries at once.

The two masks are startup globals, so the oracle writes its own values into them for
each case and checks the field against the mask it planted. It also checks the rest of
the record block and both globals, so a stray write shows up.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4FA420
MASK_ON = 0x6CE274
MASK_OFF = 0x6CE2F4
FIELD = 8
BLOCK = 0x20


class CaseFailure(Exception):
    pass


MASK32 = 0xFFFFFFFF


class Case:
    """One record: the field's starting value, the flag and the two masks."""

    def __init__(self, field=0, flag=0, on=8, off=0xFFFFFFF7):
        self.field = field
        self.flag = flag
        self.on = on
        self.off = off


class Scene:
    def __init__(self, machine, case):
        self.record = machine.alloc(BLOCK)
        machine.mu.mem_write(self.record, bytes([0xC3]) * BLOCK)
        machine.w32(self.record + FIELD, case.field)
        machine.w32(MASK_ON, case.on)
        machine.w32(MASK_OFF, case.off)
        self.before = machine.read(self.record, BLOCK)
        self.masks = (machine.r32(MASK_ON), machine.r32(MASK_OFF))


def model(case, claim=None):
    """The field value the real call should leave."""
    enabled = case.flag != 0
    if claim == "zero_flag_enables":                 # a zero flag would take the OR path
        enabled = True
    elif claim == "flag_tested_as_byte":             # the low byte of the flag would decide
        enabled = (case.flag & 0xFF) != 0
    on, off = case.on, case.off
    if claim == "masks_swapped":
        on, off = off, on
    if claim == "or_on_the_disable_path" and not enabled:
        return (case.field | off) & MASK32
    if claim == "and_on_the_enable_path" and enabled:
        return (case.field & on) & MASK32
    if claim == "field_cleared":
        return 0
    if claim == "mask_constant":                     # bit 3 alone instead of the globals
        return (case.field | 8) & MASK32 if enabled else (case.field & ~(8) & MASK32)
    return (case.field | on) & MASK32 if enabled else (case.field & off) & MASK32


def describe(scene, case):
    return (f"record {scene.record:#x} field {case.field:#x} flag {case.flag:#x} "
            f"masks {case.on:#x}/{case.off:#x}")


def verify(machine, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    scene = Scene(machine, case)
    machine.call(ADDR, scene.record, case.flag)
    got = machine.r32(scene.record + FIELD)
    want = model(case, claim)
    if got != want:
        raise CaseFailure(f"{describe(scene, case)}: real {got:#x}, model wants {want:#x}")
    after = machine.read(scene.record, BLOCK)
    touched = [i for i in range(BLOCK) if after[i] != scene.before[i]]
    wrong = [i for i in touched if not (FIELD <= i < FIELD + 4)]
    if wrong:
        raise CaseFailure(f"{describe(scene, case)}: bytes {wrong} moved outside +{FIELD:#x}")
    if (machine.r32(MASK_ON), machine.r32(MASK_OFF)) != scene.masks:
        raise CaseFailure(f"{describe(scene, case)}: a mask global moved")
    return got


FIXED = (
    Case(field=0, flag=1),                                     # the field starts empty
    Case(field=0, flag=0),
    Case(field=8, flag=1),                                      # the bit is already set
    Case(field=8, flag=0),
    Case(field=0xFF, flag=0),                                   # the mask clears one bit of many
    Case(field=0xFF, flag=1),
    Case(field=0x12345678, flag=1, on=0x80000001),              # a mask with two bits
    Case(field=0x12345678, flag=0, off=0x7FFFFFFF),
    Case(field=0xFFFFFFFF, flag=0, off=0),                      # the field goes to zero
    Case(field=0x55555555, flag=2),                             # any nonzero flag
    Case(field=0x55555555, flag=0x100),                         # a flag whose low byte is zero
    Case(field=0xA5A5A5A5, flag=0, on=0, off=MASK32),           # both masks neutral
)

CLAIMS = (
    "zero_flag_enables",
    "flag_tested_as_byte",
    "masks_swapped",
    "or_on_the_disable_path",
    "and_on_the_enable_path",
    "field_cleared",
    "mask_constant",
)


def build(machine, seed, rng):
    """A random record field, flag and pair of masks."""
    return Case(rng.getrandbits(32),
                rng.choice((0, 0, 1, 2, 0x100, 0x80000000, rng.getrandbits(32))),
                rng.getrandbits(32), rng.getrandbits(32))


def main():
    parser = argparse.ArgumentParser(description="the popup record mask")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))

    made = 0
    for case in FIXED:
        try:
            verify(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        case = build(machine, args.seed + made, rng)
        try:
            verify(machine, case)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004fa420 popup_record_mask")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            note = ""
            for probe in range(40):
                case = FIXED[probe % len(FIXED)]
                try:
                    verify(machine, case, claim)
                except CaseFailure as err:
                    caught = True
                    note = str(err)
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004fa420.{claim} — {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()