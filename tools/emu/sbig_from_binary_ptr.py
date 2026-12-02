# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig from-binary pointer forwarder on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_from_binary_ptr.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426050

A small `SOURCE` function (`RET 8`, a pointer in `ecx`) in the SBig neighbourhood (source-frontier.md):
  * FUN_00426050: forwards to the binary importer `FUN_00423850` (SBigFromBinary)
    taking the first operand through a pointer. It reads (a0, a1) from the
    stack and a pointer p in `ecx`, loads `*p`, and calls the core with
    (*p, a0, a1). It leaves the core's EAX unchanged and cleans its two stack
    args (`RET 8`). The
    core is a real big-number routine (reads bytes into the number), so this
    oracle hooks it as a no-op and checks only the forwarding: the core is
    reached with (*ecx, a0, a1), the return (random per case) is propagated, and
    the stack is clean. `--mutation-check` plants defects in the model and
    requires each to be caught. Checks game.exe only: d2d has no SRP or Warden
    big numbers (source-frontier.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x426050
CORE = 0x423850
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected core args and return of FUN_00426050.
    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, a0, a1, handle, ret):
        """handle is the value at the pointer in ecx (*ecx). The core is reached
        with (handle, a0, a1) top-down; the return is propagated unchanged."""
        m = self.mutation
        args = (handle, a0, a1)
        if m == "args_inverted":
            args = (a1, a0, handle)
        elif m == "handle_a0_swap":
            args = (a0, a1, handle)
        elif m == "handle_zero":
            args = (0, a0, a1)
        ret_out = ret
        if m == "ret_plus_one":
            ret_out = (ret + 1) & M32
        elif m == "ret_zero":
            ret_out = 0
        return (args, ret_out)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # The handle lives at this slot; ecx points to it so the forwarder
        # dereferences it into the core's first argument.
        self.handle_slot = self.machine.alloc(4)
        # Core FUN_00423850 (SBigFromBinary): three stack args, RET 0xc.
        self.machine.hook(CORE, self._on_core, 3)

    def _on_core(self, e):
        self.core_args = (e.arg(0), e.arg(1), e.arg(2))
        return self.core_ret

    def run(self, a0, a1, handle, ret):
        machine = self.machine
        self.core_args = None
        self.core_ret = ret
        self.handle_slot_value = handle
        machine.w32(self.handle_slot, handle)
        result = machine.call(FORWARD, a0, a1, ecx=self.handle_slot, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_forward(self, a0, a1, handle, ret):
        ret = self.run(a0, a1, handle, ret)
        if self.core_args is None:
            raise SystemExit(f"FUN_{FORWARD:08x} did not call its core {hex(CORE)}")
        return ret, self.core_args


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        a0, a1, handle = word(rng), word(rng), word(rng)
        ret = word(rng)
        got_ret, got_args = rig.run_forward(a0, a1, handle, ret)
        want_args, want_ret = model.run(a0, a1, handle, ret)
        if (got_ret, got_args) != (want_ret, want_args):
            return (f"case {number} FUN_{FORWARD:08x} a0={a0:08x} a1={a1:08x} "
                    f"handle={handle:08x} ret={ret:08x}: "
                    f"ret {got_ret:08x} != {want_ret:08x}, args {got_args} != {want_args}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the SBig from-binary pointer forwarder")
    if args.mutation_check:
        for mutation in ("args_inverted", "handle_a0_swap", "handle_zero",
                        "ret_plus_one", "ret_zero"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
