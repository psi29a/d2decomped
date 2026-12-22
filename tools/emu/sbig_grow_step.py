# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004210a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sbig_grow_step.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004210a0

`FUN_004210a0` (`0x4210a0..0x4210d9`, 57 bytes) is `sbig_grow_step` of
source-frontier.md: `ECX` a big-number object and one stack dword the count it
has to hold (`ret 0x4`):

    EAX = [EBP+8]                       ; the count
    EAX >= 0x40  ->  [ECX+0xc] = 0x40;  EAX = 0x40;  ret 0x4
    else:                          ; the highest power of two not above the count
        ECX = EAX - 1;  ECX = ECX AND EAX;  zero -> EAX is already it
        else: EAX = ECX;  repeat until EAX AND (EAX-1) is zero
        EAX < 1  ->  EAX = 1            ; the count 0 answers 1
        ret 0x4

The step is only kept in the object on the clamped path: below 0x40 the dword at
`+0xc` is left alone, which is why the callers test `+0xc` first and call this
only when it is still 0 (0x421ac7 in `FUN_00421ab0`). No callee runs, so the
observables of a case are the returned `EAX`, the dword at `+0xc` afterwards,
the whole object block, the ESP after the `ret` and EIP.
`--mutation-check` plants one defect at a time in the model and requires each of
them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4210A0
CLAMP = 0x40                   # the count at or above this is clamped
SLOT = 0xC                     # the object's step, kept only on the clamped path
SLOT_DECOY = 0x8
BLOCK = 0x20
PATTERN = 0x1122_3344
MASK = 0xFFFF_FFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ESP_AFTER_RET = SP_INIT         # ret 0x4 gives the count back
KEYS = ("returned", "slot", "block", "esp")


def _u32(value):
    return value & MASK


def _block(value, at=SLOT):
    """The object block as the run leaves it: the pattern, with one dword overwritten."""
    out = bytearray(struct.pack("<IIII", PATTERN, PATTERN, PATTERN, PATTERN) * (BLOCK // 16))
    struct.pack_into("<I", out, at, _u32(value))
    return bytes(out)


class Rig:
    """One emulator; each case scripts the count."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.object = self.machine.alloc(BLOCK)

    def run(self, count):
        """Call FUN_004210a0 with the case's count; return what it did."""
        machine = self.machine
        machine.mu.mem_write(self.object, _block(PATTERN))
        machine.call(FUNC, count, ecx=self.object, limit=CALL_LIMIT)
        mu = machine.mu
        return {"returned": mu.reg_read(UC_X86_REG_EAX),
                "slot": machine.r32(self.object + SLOT),
                "block": bytes(machine.read(self.object, BLOCK)),
                "esp": mu.reg_read(UC_X86_REG_ESP), "eip": mu.reg_read(UC_X86_REG_EIP)}


def fixed_cases():
    """The zero count, the powers of two around the clamp and the odd counts."""
    return [0, 1, 2, 3, 4, 5, 6, 7, 0x1F, 0x20, 0x21, 0x3E, 0x3F, 0x40, 0x41,
            0x7F, 0x80, 0x100, 0xFFFF_FFFF, 0x8000_0000]


def random_case(rng):
    return rng.choice([0, 1, 2, 3, 0x1F, 0x3F, 0x40, 0x41, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)])


def model(count, mutation=None):
    """What FUN_004210a0 should do, from the disassembly only."""
    count = _u32(count)
    limit = 0x41 if mutation == "clamp_is_above" else (0x20 if mutation == "clamp_is_0x20" else CLAMP)
    if count >= limit:
        if mutation == "slot_offset_0x8":
            slot, block = CLAMP, _block(CLAMP, SLOT_DECOY)
        elif mutation == "slot_kept":
            slot, block = PATTERN, _block(PATTERN)
        else:
            slot, block = CLAMP, _block(CLAMP)
        returned = count if mutation == "clamp_returns_count" else CLAMP
        return {"returned": _u32(returned), "slot": _u32(slot), "block": block,
                "esp": ESP_AFTER_RET + 4 if mutation == "cleanup_off_by_four" else ESP_AFTER_RET,
                "eip": emu.RET_MAGIC}
    slot = PATTERN                     # below the clamp the step is left alone
    if count == 0:
        returned = 0 if mutation == "zero_returns_zero" else 1
    elif mutation == "lowest_bit":
        returned = count & -count
    elif mutation == "rounds_up":
        returned = 1 << count.bit_length()
    else:
        returned = 1 << (count.bit_length() - 1)
    if mutation == "small_keeps_step":
        return {"returned": _u32(returned), "slot": _u32(returned), "block": _block(returned),
                "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}
    return {"returned": _u32(returned), "slot": _u32(slot), "block": _block(slot),
            "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}


MUTATIONS = (
    "clamp_is_above", "clamp_is_0x20", "clamp_returns_count", "slot_kept", "slot_offset_0x8",
    "zero_returns_zero", "lowest_bit", "rounds_up", "small_keeps_step", "cleanup_off_by_four",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={(case,)!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (sbig_grow_step)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()