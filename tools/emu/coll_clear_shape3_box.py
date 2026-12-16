# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0064dbc0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python coll_clear_shape3_box.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0064dbc0

`FUN_0064dbc0` (`0x64dbc0..0x64dbf2`, 51 bytes) is shape 3 of the stamp family
(collision.md; `grid_clear_shape_bits` reaches it at 0x64ebf0 with the stamp's x
in `EAX`, its y and its bits on the stack).  It takes `EAX` as the x, two stack
dwords — the y at `[EBP+8]` and the bits at `[EBP+0xc]` — and `ret 0x8`:

    SUB ESP,0x10
    EAX -= 1;  [EBP-0x10] = EAX;  EAX += 2;  [EBP-0x8]  = EAX    ; x-1 then x+1
    EAX = [EBP+8]; EAX -= 1; [EBP-0xc] = EAX; EAX += 2; [EBP-0x4] = EAX  ; y-1, y+1
    EAX = [EBP+0xc]; PUSH EAX; EDX = EBP-0x10; CALL FUN_0064cff0
    MOV ESP,EBP; POP EBP; RET 0x8

So `EDX` points at four contiguous dwords holding the 3x3 neighbourhood of
`(x, y)` as two corners — `(x-1, y-1)` then `(x+1, y+1)` — and the bits go to
`coll_cell_clear_rec` as its one stack dword.  The `+= 2` after each `-1` is what
turns the low corner into the high one, so both come from the same subtraction.

The callee is hooked, so the four dwords are read at `EDX` inside the hook and
the run keeps the bits and the answer it gives.  The observables of a case are
those four dwords, the dword the callee was handed, the returned `EAX`, EIP and
the ESP after the `ret`.  `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP, UC_X86_REG_EDX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x64DBC0
CELL_CLEAR = 0x64CFF0          # RET 0x4: coll_cell_clear_rec, the box in EDX
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 12        # two stack arguments plus the return address
ESP_AFTER_RET = SP_INIT         # RET 0x8 gives the two dwords back
KEYS = ("box", "bits", "returned", "esp")


def _u32(value):
    return value & MASK


class Rig:
    """One emulator with the cell clear hooked; each case scripts its answer."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.box = ()
        self.bits = 0
        self.answer = 0
        self.machine.hook(CELL_CLEAR, self.cell_clear, 1)

    def cell_clear(self, machine):
        address = machine.mu.reg_read(UC_X86_REG_EDX)
        self.box = tuple(machine.r32(address + step) for step in (0, 4, 8, 12))
        self.bits = machine.arg(0)
        return self.answer

    def run(self, case, answer):
        """Call FUN_0064dbc0 with the case's x, y and bits; return what it did."""
        machine = self.machine
        self.box = ()
        self.bits = 0
        self.answer = answer
        x, y, bits = case
        machine.call(FUNC, y, bits, regs={"eax": x}, limit=CALL_LIMIT)
        mu = machine.mu
        return {
            "box": self.box,
            "bits": self.bits,
            "returned": mu.reg_read(UC_X86_REG_EAX),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
        }


def fixed_cases():
    """(x, y, the bits): the corners of the wrap, the high bit and a plain spot."""
    return [
        (0, 0, 0),
        (5, 7, 3),
        (0xFFFFFFFF, 0xFFFFFFFF, 0xFFFFFFFF),   # both wraps: -1 is 0xfffffffe
        (0x8000_0000, 1, 0),                    # +1 leaves the sign bit
        (0x7FFF_FFFF, 0x7FFF_FFFF, 1),          # -1 drops into the negatives
        (1, 2, 0x10),
        (0x10, 0x20, 0x4000_0000),
        (0, 0x100, 0),
        (0x100, 0, 0),
        (0xABCD, 0x1234, 0xABCD),
    ]


def random_case(rng):
    pick = rng.choice
    return (pick([0, 1, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)]),
            pick([0, 1, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)]),
            pick([0, 1, 3, rng.getrandbits(32)]))


def model(case, answer, mutation=None):
    """What FUN_0064dbc0 should do, from the disassembly only."""
    x, y, bits = (_u32(value) for value in case)
    low_x = (x - 1) & MASK if mutation != "minus_is_zero" else x
    high_x = (x + 1) & MASK if mutation != "plus_is_two" else (x + 2) & MASK
    low_y = (y - 1) & MASK if mutation != "minus_is_zero" else y
    high_y = (y + 1) & MASK if mutation != "plus_is_two" else (y + 2) & MASK
    if mutation == "x_is_the_y":
        low_x, high_x = low_y, high_y
    if mutation == "min_max_swapped":
        box = (high_x, high_y, low_x, low_y)
    elif mutation == "pairs_interleaved":
        box = (low_x, high_x, low_y, high_y)
    else:
        box = (low_x, low_y, high_x, high_y)
    handed = 0 if mutation == "bits_not_forwarded" else bits
    if mutation == "bits_is_the_y":
        handed = y
    return {"box": box, "bits": handed,
            "returned": 0 if mutation == "answer_dropped" else _u32(answer),
            "esp": ESP_AFTER_RET + 4 if mutation == "cleanup_off_by_four"
            else ESP_AFTER_RET}


MUTATIONS = (
    "min_max_swapped", "pairs_interleaved", "plus_is_two", "minus_is_zero",
    "x_is_the_y", "bits_not_forwarded", "bits_is_the_y", "answer_dropped",
    "cleanup_off_by_four",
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
        answer = rig.rng.randrange(1, 1 << 32)
        got = rig.run(case, answer)
        want = model(case, answer, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"(coll_clear_shape3_box)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()