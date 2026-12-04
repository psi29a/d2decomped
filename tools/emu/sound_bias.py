# SPDX-License-Identifier: GPL-3.0-or-later
"""Check FUN_004dfc20's Positional Bias step against d2d's rules::bias_scaled.

Run from tools/emu after setting D2_MPQ_DIR:
    uv run python sound_bias.py --mutation-check

The block 0x4dfd39..0x4dfe06 runs natively on a sample slot (EBX: +0 the
sample handle, +4 its kind: 1 a stereo slot, 0 a 2D one, 2 / 6 a 3D one,
FUN_004dfaa0) and a 0..255 volume in EDI. The sound-on flag (0x7c8c78) is
written; the mixer getter (FUN_00514c90, "Sound Mixer") and the bias getter
(FUN_00514d20, "Positional Bias") are hooked. The model is sound_mix.hpp's
bias_scaled with a 3D mixer on (1 or 2) and the sound on, the slot 3D when its
kind has bit 2.
"""
import argparse
import itertools

from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_ESP

import emu

START, END = 0x4DFD39, 0x4DFE06
SOUND_ON = 0x7C8C78
MIXER, BIAS = 0x514C90, 0x514D20


def trunc_div(numerator, denominator):
    """C's integer division: toward zero."""
    quotient = abs(numerator) // abs(denominator)
    return quotient if (numerator >= 0) == (denominator > 0) else -quotient


def bias_scaled(volume, bias, slot_3d, mutation=None):
    """sound_mix.hpp's bias_scaled, with the mutants the check must catch."""
    if bias == 50:
        return volume
    step = trunc_div(bias * 2 - 100, 3)
    if mutation == "floor":
        step = (bias * 2 - 100) // 3
    if step > 0:
        volume = trunc_div((255 - trunc_div(step * 255, 50)) * volume, 255)
    if (slot_3d or mutation == "every_slot") and step < 0:
        volume = trunc_div((trunc_div(step * 255, 50) + 255) * volume, 255)
    return volume


class Block:
    """The bias block over one slot, its getters hooked."""

    def __init__(self):
        """Lay out a slot and a frame, hook the two getters."""
        self.machine = machine = emu.Emu()
        self.slot = machine.alloc(0x20)
        self.frame = machine.alloc(0x40)
        self.case = {}
        machine.hook(MIXER, lambda current: self.case["mixer"], 0)
        machine.hook(BIAS, lambda current: self.case["bias"], 0)

    def run(self, case):
        """The volume the block leaves in EDI."""
        self.case = case
        machine = self.machine
        machine.w32(SOUND_ON, int(case["on"]))
        machine.w32(self.slot, 0x1234)                 # the sample handle: there
        machine.w32(self.slot + 4, case["kind"])
        machine.mu.reg_write(UC_X86_REG_EBX, self.slot)
        machine.mu.reg_write(UC_X86_REG_EDI, case["volume"])
        machine.mu.reg_write(UC_X86_REG_EBP, self.frame + 0x20)
        machine.mu.reg_write(UC_X86_REG_ESP, emu.STACK + emu.STACK_SIZE - 0x1000)
        machine.mu.emu_start(START, END)
        return machine.mu.reg_read(UC_X86_REG_EDI)


def check(block, mutation=None):
    """Every mixer / sound-on / kind / bias / volume case; the cases that differ."""
    differ = []
    for mixer, on, kind, bias, volume in itertools.product((0, 1, 2), (False, True), (0, 1, 2, 6), range(0, 101, 4),
                                                           (0, 77, 200, 255)):
        got = block.run({"mixer": mixer, "on": on, "kind": kind, "bias": bias, "volume": volume})
        want = bias_scaled(volume, bias, kind & 2 != 0, mutation) if on and mixer in (1, 2) else volume
        if got != want:
            differ.append((mixer, on, kind, bias, volume, got, want))
    return differ


def main():
    """Run the cases, then (--mutation-check) require each mutant to be caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    block = Block()
    differ = check(block)
    if differ:
        raise SystemExit(f"FAIL: {len(differ)} cases differ, first {differ[0]}")
    print("ok: 2496 FUN_004dfc20 bias cases match bias_scaled")
    if args.mutation_check:
        for mutation in ("floor", "every_slot"):
            caught = check(block, mutation)
            if not caught:
                raise SystemExit(f"mutation {mutation}: NOT caught")
            print(f"mutation {mutation}: caught ({len(caught)} differ)")


if __name__ == "__main__":
    main()
