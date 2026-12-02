# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig 4255e0 forwarder on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_4255e0_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425700

A small `SOURCE` stdcall in the SBig neighbourhood (source-frontier.md):
  * FUN_00425700: forwards to the core `FUN_004255e0` (285 bytes, `RET 0x10`; among
    others it calls `FUN_00425350`, `FUN_00423dc0` and `FUN_004212f0`). It
    takes four stack arguments (a, b, c, d) (`RET 0x10`; EAX is the core's
    return) and calls the core with EAX = a, pushing the pool `a + 0x14`, then
    d, c, b, so the core sees b, c, d, a + 0x14 from the top of the stack. The
    core is a real big-number routine, so this oracle hooks it as a no-op and
    checks only the forwarding: the core is reached with (a, b, c, d) —
    EAX = a, stack[0] = b, stack[1] = c, stack[2] = d, stack[3] = a + 0x14 (pool) —
    the core's return (a random value per case) is propagated, and the stack is
    clean. `--mutation-check` plants defects in the model and requires each to be
    caught. Checks game.exe only: d2d has no SRP or Warden big numbers
    (source-frontier.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x425700
CORE = 0x4255E0
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected core args and return of FUN_00425700.
    The mutation is a planted defect in the model. The forwarder returns the
    core's EAX unchanged, so the expected return is the hooked core's."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, a, b, c, d, hook_ret):
        m = self.mutation
        pool = (a + 0x14) & M32
        if m == "pool_plus_one":
            pool = (pool + 1) & M32
        elif m == "pool_zero":
            pool = 0
        elif m == "pool_a":
            pool = a
        elif m == "pool_b":
            pool = b
        elif m == "pool_c":
            pool = c
        elif m == "pool_d":
            pool = d
        eax = a
        if m == "eax_b_swap":
            eax = b
        elif m == "eax_c_swap":
            eax = c
        elif m == "eax_d_swap":
            eax = d
        stack0 = b
        if m == "stack0_a_swap":
            stack0 = a
        elif m == "stack0_c_swap":
            stack0 = c
        elif m == "stack0_d_swap":
            stack0 = d
        elif m == "stack0_pool_swap":
            stack0 = pool
        stack1 = c
        if m == "stack1_a_swap":
            stack1 = a
        elif m == "stack1_b_swap":
            stack1 = b
        elif m == "stack1_d_swap":
            stack1 = d
        elif m == "stack1_pool_swap":
            stack1 = pool
        stack2 = d
        if m == "stack2_a_swap":
            stack2 = a
        elif m == "stack2_b_swap":
            stack2 = b
        elif m == "stack2_c_swap":
            stack2 = c
        elif m == "stack2_pool_swap":
            stack2 = pool
        stack3 = pool
        if m == "stack3_a_swap":
            stack3 = a
        elif m == "stack3_b_swap":
            stack3 = b
        elif m == "stack3_c_swap":
            stack3 = c
        elif m == "stack3_d_swap":
            stack3 = d
        ret = hook_ret
        if m == "ret_plus_one":
            ret = (hook_ret + 1) & M32
        elif m == "ret_zero":
            ret = 0
        return (eax, stack0, stack1, stack2, stack3, ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.hook_ret = 0
        self.core_args = None
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # Core FUN_004255e0: EAX = a, four stack args (pool, d, b, c), RET 0x10.
        self.machine.hook(CORE, self._on_core, 4)

    def _on_core(self, e):
        self.core_args = (
            e.mu.reg_read(UC_X86_REG_EAX),
            e.arg(0),
            e.arg(1),
            e.arg(2),
            e.arg(3),
        )
        return self.hook_ret

    def run(self, a, b, c, d):
        machine = self.machine
        self.core_args = None
        result = machine.call(FORWARD, a, b, c, d, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[FORWARD]
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_forward(self, a, b, c, d):
        ret = self.run(a, b, c, d)
        if self.core_args is None:
            raise SystemExit(f"FUN_{FORWARD:08x} did not call its core {hex(CORE)}")
        return ret, self.core_args


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        a, b, c, d = word(rng), word(rng), word(rng), word(rng)
        hook_ret = rig.hook_ret = rng.randint(0, M32)
        ret, got_args = rig.run_forward(a, b, c, d)
        want_eax, want_stack0, want_stack1, want_stack2, want_stack3, want_ret = model.run(a, b, c, d, hook_ret)
        if (ret, got_args) != (want_ret, (want_eax, want_stack0, want_stack1, want_stack2, want_stack3)):
            return (f"case {number} FUN_{FORWARD:08x} a={a:08x} b={b:08x} c={c:08x} d={d:08x}: "
                    f"ret {ret:08x} != {want_ret:08x}, core args {got_args} != "
                    f"({want_eax:08x}, {want_stack0:08x}, {want_stack1:08x}, {want_stack2:08x}, {want_stack3:08x})")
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
    print(f"ok: {args.count} cases of the SBig 4255e0 forwarder")
    if args.mutation_check:
        for mutation in ("pool_plus_one", "pool_zero", "pool_a", "pool_b",
                        "pool_c", "pool_d", "eax_b_swap", "eax_c_swap",
                        "eax_d_swap", "stack0_a_swap", "stack0_c_swap",
                        "stack0_d_swap", "stack0_pool_swap", "stack1_a_swap",
                        "stack1_b_swap", "stack1_d_swap", "stack1_pool_swap",
                        "stack2_a_swap", "stack2_b_swap", "stack2_c_swap",
                        "stack2_pool_swap", "stack3_a_swap", "stack3_b_swap",
                        "stack3_c_swap", "stack3_d_swap", "ret_plus_one",
                        "ret_zero"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
