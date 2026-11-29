# SPDX-License-Identifier: GPL-3.0-or-later
"""The SCOMP.CPP dispatcher forwarder on game.exe 1.14d, against a model.

Run: uv run python storm_dispatch_forward.py [--exe /path/to/game.exe]
    [--mutation-check]

# gaps-runs: FUN_0041ea20

A small `SOURCE` stdcall in the SCOMP.CPP compressed-sector neighbourhood:
  * FUN_0041ea20: a stdcall forwarder (RET 0x10, 4 stack args a0..a3) to the
    SCOMP.CPP dispatcher `FUN_0041e720`. It loads a0 ([EBP+0x8]) and a2
    ([EBP+0x10]) into EAX and ECX, then pushes the five callee slots in this
    order: 0, a3, a2, a1, a0 (so the callee sees stack[0]=a0, stack[1]=a1,
    stack[2]=a2, stack[3]=a3, stack[4]=0). It calls `FUN_0041e720` and returns
    its EAX unchanged. 30 bytes. No in-image CALL (XrefsTo: 0); the dispatcher
    is reached only through this forwarder and `FUN_00416ad0` (storm-file.md).

The dispatcher is a real, complex routine (null checks, a type-byte walk of the
SCOMP.CPP dispatch table at `0x6cfee0`..`0x6cfee4`, packed-word unpackers), so
this oracle hooks it as a no-op and checks only the forwarding: the callee is
reached with EAX = a0, ECX = a2, stack[0..4] = a0, a1, a2, a3, 0, the return
value (random per case) is propagated, and the stack is clean. `--mutation-check`
plants defects in the model and requires each to be caught.

Checks game.exe only: d2d has no SCOMP.CPP dispatcher counterpart (storm-file.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP,
)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x41EA20
CORE = 0x41E720
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


class Model:
    """The forwarder's expected callee args and return propagation. The
    mutation is a planted model bug."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, a0, a1, a2, a3, hook_ret):
        m = self.mutation
        eax, ecx = a0, a2
        stack = (a0, a1, a2, a3, 0)
        ret = hook_ret
        if m == "eax_zero":
            eax = 0
        elif m == "ecx_swap":
            ecx = a1
        elif m == "stack_shift":
            stack = (a1, a2, a3, 0, a0)
        elif m == "ret_plus_one":
            ret = (hook_ret + 1) & M32
        elif m == "extra_arg":
            stack = (a0, a1, a2, a3, a3)
        return (ret, eax, ecx, stack)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.called = []
        self.received = None
        self.hook_ret = 0
        # Hook the dispatcher the forwarder calls so only the forwarding is
        # checked. The dispatcher takes five stack args (a0..a3, 0), so nstack=5.
        self.machine.hook(CORE, self._on_core, 5)

    def _on_core(self, e):
        """Record the args the dispatcher received and return the scripted value."""
        self.called.append(CORE)
        self.received = {
            "eax": e.mu.reg_read(UC_X86_REG_EAX),
            "ecx": e.mu.reg_read(UC_X86_REG_ECX),
            "stack0": e.arg(0),
            "stack1": e.arg(1),
            "stack2": e.arg(2),
            "stack3": e.arg(3),
            "stack4": e.arg(4),
        }
        return self.hook_ret

    def run(self, address, *args, limit=100_000):
        """Call the forwarder with 4 stack args and require normal return and the
        expected stack cleanup (base minus 4 * POPS[address] bytes)."""
        machine = self.machine
        result = machine.call(address, *args, limit=limit)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[address]
        if esp != expected:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} "
                f"(want {expected:08x})")
        return result

    def run_forwarder(self, a0, a1, a2, a3, hook_ret):
        """Call the forwarder and verify the dispatcher was reached with the
        expected args."""
        self.called = []
        self.received = None
        self.hook_ret = hook_ret
        result = self.run(FORWARD, a0, a1, a2, a3)
        if self.called != [CORE]:
            raise SystemExit(
                f"FUN_{FORWARD:08x} did not call FUN_{CORE:08x}: {self.called}")
        return result, self.received


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        a0, a1, a2, a3 = (rng.getrandbits(32) for _ in range(4))
        hook_ret = rng.getrandbits(32)
        got_ret, got_r = rig.run_forwarder(a0, a1, a2, a3, hook_ret)
        want = model.run(a0, a1, a2, a3, hook_ret)
        got = (got_ret, got_r["eax"], got_r["ecx"],
               (got_r["stack0"], got_r["stack1"], got_r["stack2"],
                got_r["stack3"], got_r["stack4"]))
        want = (want[0], want[1], want[2], tuple(want[3]))
        if got != want:
            return (f"case {number} FUN_{FORWARD:08x} a0={a0:08x} a1={a1:08x} "
                    f"a2={a2:08x} a3={a3:08x}: {got} != {want}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=FORWARD)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases of the SCOMP.CPP dispatcher forwarder")
    if args.mutation_check:
        for name in ("eax_zero", "ecx_swap", "stack_shift", "ret_plus_one",
                     "extra_arg"):
            caught = compare(rig, args.seed, args.count, mutation=name)
            if caught is None:
                raise SystemExit(f"mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()
