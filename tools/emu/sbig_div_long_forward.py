# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig long-division forwarder on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_div_long_forward.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425310

A small `SOURCE` stdcall in the SBig neighbourhood (source-frontier.md):
  * FUN_00425310: forwards to the core `FUN_00424fb0` (416 bytes, `RET 0xc`; among
    others it calls `FUN_00423dc0`, `FUN_004242c0`, `FUN_00422300` and
    `FUN_00423100`). It takes (dst, a, b) on the stack (`RET 0xc`; EAX is the core's
    return) and forwards to the core with EAX = a, stack[0] = dst,
    stack[1] = b, stack[2] = pool (dst + 0x14). The core is a real big-number
    routine, so this oracle hooks it as a no-op and checks only the forwarding:
    the core is reached with (a, dst, b, pool) — EAX = a, stack[0] = dst,
    stack[1] = b, stack[2] = dst + 0x14 — the core's return (a random value per
    case) is propagated, and the stack is clean. `--mutation-check` plants
    defects in the model and requires each to be caught. Checks game.exe only:
    d2d has no SRP or Warden big numbers (source-frontier.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x425310
CORE = 0x424FB0
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected core args and return of FUN_00425310.
    The mutation is a planted defect in the model. The forwarder returns the
    core's EAX unchanged, so the expected return is the hooked core's."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, dst, a, b, hook_ret):
        m = self.mutation
        pool = (dst + 0x14) & M32
        if m == "pool_plus_one":
            pool = (pool + 1) & M32
        elif m == "pool_zero":
            pool = 0
        elif m == "pool_a":
            pool = a
        elif m == "pool_b":
            pool = b
        eax = a
        if m == "eax_dst_swap":
            eax = dst
        elif m == "eax_b_swap":
            eax = b
        stack0 = dst
        if m == "stack0_a_swap":
            stack0 = a
        elif m == "stack0_b_swap":
            stack0 = b
        stack1 = b
        if m == "stack1_dst_swap":
            stack1 = dst
        elif m == "stack1_a_swap":
            stack1 = a
        ret = hook_ret
        if m == "ret_plus_one":
            ret = (hook_ret + 1) & M32
        elif m == "ret_zero":
            ret = 0
        return (eax, stack0, stack1, pool, ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.hook_ret = 0
        self.core_args = None
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # Core FUN_00424fb0: three stack args (dst, b, pool), EAX = a, RET 0xc.
        self.machine.hook(CORE, self._on_core, 3)

    def _on_core(self, e):
        self.core_args = (e.mu.reg_read(UC_X86_REG_EAX), e.arg(0), e.arg(1), e.arg(2))
        return self.hook_ret

    def run(self, dst, a, b):
        machine = self.machine
        self.core_args = None
        result = machine.call(FORWARD, dst, a, b, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[FORWARD]
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_div(self, dst, a, b):
        ret = self.run(dst, a, b)
        if self.core_args is None:
            raise SystemExit(f"FUN_{FORWARD:08x} did not call its core {hex(CORE)}")
        return ret, self.core_args


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        dst, a, b = word(rng), word(rng), word(rng)
        hook_ret = rig.hook_ret = rng.randint(0, M32)
        ret, got_args = rig.run_div(dst, a, b)
        want_eax, want_stack0, want_stack1, want_pool, want_ret = model.run(dst, a, b, hook_ret)
        if (ret, got_args) != (want_ret, (want_eax, want_stack0, want_stack1, want_pool)):
            return (f"case {number} FUN_{FORWARD:08x} dst={dst:08x} a={a:08x} b={b:08x}: "
                    f"ret {ret:08x} != {want_ret:08x}, core args {got_args} != "
                    f"({want_eax:08x}, {want_stack0:08x}, {want_stack1:08x}, {want_pool:08x})")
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
    print(f"ok: {args.count} cases of the SBig long-division forwarder")
    if args.mutation_check:
        for mutation in ("pool_plus_one", "pool_zero", "pool_a", "pool_b",
                        "eax_dst_swap", "eax_b_swap", "stack0_a_swap",
                        "stack0_b_swap", "stack1_dst_swap", "stack1_a_swap",
                        "ret_plus_one", "ret_zero"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
