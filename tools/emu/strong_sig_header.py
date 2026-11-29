# SPDX-License-Identifier: GPL-3.0-or-later
"""The SSignature.cpp strong-signature header check on game.exe 1.14d, against a model.

Run: uv run python strong_sig_header.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_0041d340

A small `SOURCE` routine in the SSignature.cpp strong-signature cluster (the
cited neighbours FUN_0041d3b0 / FUN_0041d410 / FUN_0041d420 / FUN_0041d6d0
live in storm-file.md). It is a pure (no-callee) check:

  *ESI = EDX - ECX - 4   (u32 wrap, written before any test)
  if EDX < ECX + 4 (unsigned) or [a0 + *ESI] != 0x5349474e ("NGIS"):
      return 0
  return 1

where a0 is the first stack argument (the buffer base). The NGIS header
constant is StormLib's `MPQ_STRONG_SIGNATURE_ID`. 46 bytes, stdcall `RET 4`.
Only in-image caller: FUN_0041d590 (source-ssignature.md).

`--mutation-check` plants defects in the model and requires each to fail.
Checks game.exe only: d2d has no strong-signature verification (no counterpart).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41D340
M32 = 0xFFFFFFFF
NGIS = 0x5349474E
BUF_SIZE = 0x1000
SEED = 0x41D340
COUNT = 1000
MUTATIONS = ("offset_plus_one", "offset_minus_one", "wrong_magic", "magic_ignored",
             "range_off_by_one", "range_ignored", "range_inverted")
mutation = None


class Model:
    """The header check as read from the disassembly (source-ssignature.md).

    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, edx, ecx, ngis):
        """Return (eax, esi) for the given EDX/ECX and whether the buffer holds
        the NGIS header at the (real) offset."""
        m = self.mutation
        rhs = (ecx + 5) & M32 if m == "range_off_by_one" else (ecx + 4) & M32
        if m == "range_ignored":
            rhs = 0                      # the range gate never fires
        elif m == "range_inverted":
            if edx >= rhs:               # the gate fires on the in-range side
                return 0, (edx - ecx - 4) & M32
            rhs = 0
        if edx < rhs:
            return 0, (edx - ecx - 4) & M32
        offset = (edx - ecx - 4) & M32
        if m == "offset_plus_one":
            offset = (edx - ecx - 3) & M32
        elif m == "offset_minus_one":
            offset = (edx - ecx - 5) & M32
        magic_ok = ngis
        if m == "wrong_magic":
            magic_ok = not ngis
        elif m == "magic_ignored":
            magic_ok = True
        return (1 if magic_ok else 0, offset)


class Rig:
    """One stock-code runner with the buffer laid out for each case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.buf = self.machine.alloc(BUF_SIZE)
        self.out = self.machine.alloc(4)

    def run(self, edx, ecx, ngis):
        """Run one case. The offset (edx - ecx - 4, u32) is guaranteed < BUF_SIZE
        by the caller when the read is taken, so buf + offset is mapped."""
        machine = self.machine
        offset = (edx - ecx - 4) & M32
        rhs = (ecx + 4) & M32
        if edx >= rhs:
            value = NGIS if ngis else 0xDEADBEEF
            machine.w32(self.buf + offset, value)
        result = machine.call(ADDR, self.buf, ecx=ecx, edx=edx,
                              regs={"esi": self.out}, limit=200_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{ADDR:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        # RET 0x4 pops the return address plus its single stack arg, so ESP
        # returns to base (the caller's pre-call frame).
        expected = self.base
        if esp != expected:
            raise SystemExit(
                f"FUN_{ADDR:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result, machine.r32(self.out)


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    # Off-by-one witnesses first: the exact boundary (edx == ecx + 4, offset 0)
    # and a boundary-adjacent in-range case, plus a clean out-of-range witness.
    cases = [
        (4, 0, True),      # edx == ecx + 4, offset 0, magic (boundary, in range)
        (4, 0, False),     # edx == ecx + 4, offset 0, no magic (boundary, in range)
        (5, 0, True),      # offset 1, magic
        (0, 4, False),     # edx < ecx + 4 (out of range)
        (3, 0, True),      # edx == ecx + 3: one short of the gate, header flag set
        (0, 0, True),      # edx == ecx == 0
        (0x1003, 0x1000, True),   # one short, nonzero ecx
        (0x1004, 0x1000, True),   # exactly at the gate, nonzero ecx
    ]
    # off is the byte offset of the header within the buffer; it must leave room
    # for the whole dword, so off < BUF_SIZE - 4.
    for _ in range(count):
        off = rng.randrange(BUF_SIZE - 4)
        ecx = rng.randrange(0x10000)
        edx = (ecx + 4 + off) & M32
        ngis = rng.random() < 0.5
        cases.append((edx, ecx, ngis))
    # Out-of-range cases (edx < ecx + 4): the gate must return 0 and still store
    # EDX - ECX - 4 at *ESI, whatever the buffer holds (the header flag is random,
    # so a gate that never fires or fires the wrong way is caught).
    for _ in range(count // 4):
        ecx = rng.randrange(0x10000)
        edx = rng.randrange(ecx + 4)
        cases.append((edx, ecx, rng.random() < 0.5))
    for number, (edx, ecx, ngis) in enumerate(cases):
        got_ret, got_esi = rig.run(edx, ecx, ngis)
        want_ret, want_esi = model.run(edx, ecx, ngis)
        if (got_ret, got_esi) != (want_ret, want_esi):
            return (f"case {number} FUN_{ADDR:08x} edx={edx:08x} ecx={ecx:08x} "
                    f"ngis={ngis}: game.exe ({got_ret:#x}, {got_esi:#x}) != "
                    f"model ({want_ret:#x}, {want_esi:#x})")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=SEED)
    parser.add_argument("--count", type=int, default=COUNT)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} in-range random cases plus the edge and out-of-range cases "
          "of the strong-signature header check")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            caught = compare(rig, args.seed, args.count, mutation)
            mutation = None
            if caught is None:
                raise SystemExit(f"mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
