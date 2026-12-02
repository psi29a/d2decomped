# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig pow-mod-by-pointer forwarder on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_pow_mod_by_ptr.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425fe0

A small `SOURCE` stdcall (with a pointer in `ecx`) in the SBig neighbourhood
(source-frontier.md):
  * FUN_00425fe0: forwards to `FUN_00425330` (`RET 0x10`, a 31-byte wrapper that calls
    `sbig_pow_mod`, `FUN_00425150`) taking its operands by pointer. It reads its three stack pointer arguments
    (a0, a1, a2) and the pointer in `ecx` (a4), dereferences each, and calls the
    core with (*a4, *a0, *a1, *a2) top-down (output, base, exponent,
    modulus, as source-module.md reads `FUN_00425330`). It propagates `a4` (the pointer, not its value) in EAX and cleans
    its three stack args (`RET 0xc`). The core is a real big-number routine, so
    this oracle hooks it as a no-op and checks only the forwarding: the core is
    reached with (*a4, *a0, *a1, *a2), the pointer `a4` is returned unchanged, and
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
FORWARD = 0x425FE0
CORE = 0x425330
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected core args and return of FUN_00425fe0.
    The mutation is a planted defect in the model. The forwarder returns the
    pointer a4 (not the core's EAX), so the expected return is a4."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, v0, v1, v2, v4, p4, hook_ret):
        m = self.mutation
        # Baseline: core reached with (*a4, *a0, *a1, *a2) = (v4, v0, v1, v2);
        # forwarder returns the pointer a4 = p4 (not the dereferenced value).
        arg0 = v4
        arg1 = v0
        arg2 = v1
        arg3 = v2
        if m == "arg0_a0_swap":
            arg0 = v0
        elif m == "arg0_a1_swap":
            arg0 = v1
        elif m == "arg0_a2_swap":
            arg0 = v2
        elif m == "arg0_zero":
            arg0 = 0
        if m == "arg1_a1_swap":
            arg1 = v1
        elif m == "arg1_a2_swap":
            arg1 = v2
        elif m == "arg1_a4_swap":
            arg1 = v4
        elif m == "arg1_zero":
            arg1 = 0
        if m == "arg2_a0_swap":
            arg2 = v0
        elif m == "arg2_a2_swap":
            arg2 = v2
        elif m == "arg2_a4_swap":
            arg2 = v4
        elif m == "arg2_zero":
            arg2 = 0
        if m == "arg3_a0_swap":
            arg3 = v0
        elif m == "arg3_a1_swap":
            arg3 = v1
        elif m == "arg3_a4_swap":
            arg3 = v4
        elif m == "arg3_zero":
            arg3 = 0
        ret = p4
        if m == "ret_dereferenced":
            ret = v4
        elif m == "ret_core":
            ret = hook_ret
        elif m == "ret_zero":
            ret = 0
        return (arg0, arg1, arg2, arg3, ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # Four pointer slots; the forwarder dereferences each before the call.
        self.p0 = self.machine.alloc(4)
        self.p1 = self.machine.alloc(4)
        self.p2 = self.machine.alloc(4)
        self.p4 = self.machine.alloc(4)
        # Core FUN_00425330: four stack args, RET 0x10.
        self.machine.hook(CORE, self._on_core, 4)

    def _on_core(self, e):
        self.core_args = (e.arg(0), e.arg(1), e.arg(2), e.arg(3))
        return self.core_ret

    def run(self, v0, v1, v2, v4, hook_ret):
        machine = self.machine
        self.core_args = None
        self.core_ret = hook_ret
        machine.w32(self.p0, v0)
        machine.w32(self.p1, v1)
        machine.w32(self.p2, v2)
        machine.w32(self.p4, v4)
        result = machine.call(FORWARD, self.p0, self.p1, self.p2, ecx=self.p4, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_ptr(self, v0, v1, v2, v4, hook_ret):
        ret = self.run(v0, v1, v2, v4, hook_ret)
        if self.core_args is None:
            raise SystemExit(f"FUN_{FORWARD:08x} did not call its core {hex(CORE)}")
        return ret, self.core_args


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        v0, v1, v2, v4 = word(rng), word(rng), word(rng), word(rng)
        hook_ret = rig.core_ret = rng.randint(0, M32)
        ret, got_args = rig.run_ptr(v0, v1, v2, v4, hook_ret)
        want_arg0, want_arg1, want_arg2, want_arg3, want_ret = model.run(
            v0, v1, v2, v4, rig.p4, hook_ret)
        if (ret, got_args) != (want_ret, (want_arg0, want_arg1, want_arg2, want_arg3)):
            return (f"case {number} FUN_{FORWARD:08x} v0={v0:08x} v1={v1:08x} v2={v2:08x} "
                    f"v4={v4:08x}: ret {ret:08x} != {want_ret:08x}, core args {got_args} != "
                    f"({want_arg0:08x}, {want_arg1:08x}, {want_arg2:08x}, {want_arg3:08x})")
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
    print(f"ok: {args.count} cases of the SBig pow-mod-by-pointer forwarder")
    if args.mutation_check:
        for mutation in ("arg0_a0_swap", "arg0_a1_swap", "arg0_a2_swap", "arg0_zero",
                        "arg1_a1_swap", "arg1_a2_swap", "arg1_a4_swap", "arg1_zero",
                        "arg2_a0_swap", "arg2_a2_swap", "arg2_a4_swap", "arg2_zero",
                        "arg3_a0_swap", "arg3_a1_swap", "arg3_a4_swap", "arg3_zero",
                        "ret_dereferenced", "ret_core", "ret_zero"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
