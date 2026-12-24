# SPDX-License-Identifier: GPL-3.0-or-later
"""The SRP SBig wrapper "new number from a dword" on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_new_from_dword.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_0052a240

A small `SOURCE` fastcall in the SRP wrapper family (srp-sha.md "The SBig
wrappers" describes it as "u): a new number set to u"):
  * FUN_0052a240: ECX the dword value. It pushes that value, makes room for a
    stack local holding an output handle, calls `sbig_new` (FUN_00423950) with
    the local's address as its single stack argument, then calls
    `sbig_from_unsigned` (FUN_004238b0, RET 8) with the written handle as its
    first stack argument and the saved value as its second, and returns the
    handle in EAX. 33 bytes, plain RET: the callee cleans its own arguments.

The two callees are real routines (the constructor allocates 0x168 bytes and
builds 16 temporaries; the set one grows and appends a word), so this oracle
hooks both with scripted per-case results and checks only the wrapper wiring:
`sbig_new` is reached once with the address of the function's own stack local,
`sbig_from_unsigned` receives exactly that handle and the incoming value in
that order, the returned EAX is the handle `sbig_new` wrote (not either
callee's return value), and the stack is clean. `--mutation-check` plants
defects in the model and requires each to be caught. Checks game.exe only:
d2d has no SRP big numbers (source-sbig-api.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52A240
NEW = 0x423950        # sbig_new: one stack arg (the output handle slot), RET 4
FROMU = 0x4238B0      # sbig_from_unsigned: (dst, u) on the stack, RET 8
STACK_LO = emu.STACK
STACK_HI = emu.STACK + emu.STACK_SIZE


class Model:
    """The wrapper's expected callee arguments and return propagation.
    The mutation is a planted defect in the model."""

    def __init__(self, script, mutation=None):
        self.script = script          # (handle written by sbig_new, new's EAX, fromu's EAX)
        self.mutation = mutation

    def run(self, value, calls, fromu_args, out_ptr):
        handle, new_ret, fromu_ret = self.script
        m = self.mutation
        if m == "no_fromu":
            want_calls = (NEW,)
            want_args = None
        else:
            want_calls = (NEW, FROMU)
            want_args = (handle, value)
        if m == "swap_args":
            want_args = (value, handle)
        elif m == "u_zero":
            want_args = (handle, 0)
        elif m == "dst_is_out_ptr":
            want_args = (out_ptr, value)
        if m == "ret_fromu_ret":
            want_ret = fromu_ret
        elif m == "ret_new_ret":
            want_ret = new_ret
        elif m == "ret_input_u":
            want_ret = value
        else:
            want_ret = handle
        return (want_ret, want_calls, want_args)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.script = (0, 0, 0)       # per case: handle, new's return, fromu's return
        self.calls = []
        self.out_ptr = None
        self.fromu_args = None
        # The constructor takes one stack arg and the set wrapper two (RET 8);
        # each hook pops them so the wrapper's plain RET leaves the stack clean.
        self.machine.hook(NEW, self._on_new, 1)
        self.machine.hook(FROMU, self._on_fromu, 2)

    def _on_new(self, e):
        self.calls.append(NEW)
        self.out_ptr = e.arg(0)
        handle, new_ret, _ = self.script
        if not (STACK_LO <= self.out_ptr < STACK_HI):
            raise SystemExit(f"sbig_new got {self.out_ptr:08x}, off the function's stack")
        e.w32(self.out_ptr, handle)
        return new_ret

    def _on_fromu(self, e):
        self.calls.append(FROMU)
        self.fromu_args = (e.arg(0), e.arg(1))
        return self.script[2]

    def run_wrapper(self, value, script):
        self.script = script
        self.calls = []
        self.out_ptr = None
        self.fromu_args = None
        result = self.machine.call(FUNC, ecx=value, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_{FUNC:08x} left the stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def distinct(rng, *values):
    """A random 32-bit value differing from each given one."""
    while (v := rng.randrange(0x1000, 0x2000_0000)) in values:
        pass
    return v


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    fixed = (
        (0, 0),                          # the SRP callers' empty-number form
        (1, None),
        (0xFFFFFFFF, None),
        (0x8000_0000, None),
        (0x7FFF_FFF9, None),
    )
    cases = [(u, h) for u, h in fixed]
    cases += [(rng.getrandbits(32), None) for _ in range(count)]
    for number, (value, forced_handle) in enumerate(cases):
        handle = 0 if forced_handle is not None else distinct(rng)
        new_ret = distinct(rng, handle)
        fromu_ret = distinct(rng, handle, new_ret)
        script = (handle, new_ret, fromu_ret)
        got_ret = rig.run_wrapper(value, script)
        got = (got_ret, tuple(rig.calls), rig.fromu_args)
        want = Model(script, mutation).run(value, None, None, rig.out_ptr)
        if got != want:
            return f"case {number} FUN_{FUNC:08x} value={value:08x}: {got} != {want}"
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
    print(f"ok: {args.count + 5} cases of the SRP new-from-dword wrapper")
    if args.mutation_check:
        for mutation in ("swap_args", "u_zero", "dst_is_out_ptr", "ret_fromu_ret",
                         "ret_new_ret", "ret_input_u", "no_fromu"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()