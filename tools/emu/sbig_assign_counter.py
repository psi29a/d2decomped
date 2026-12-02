# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig assign-and-decrement helper on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_assign_counter.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423d80

A small `SOURCE` thiscall in the SBig API neighbourhood (source-sbig-api.md):
  * FUN_00423d80: a thiscall (`RET 8`) that copies one number into another
    and decrements a counter in its `this` object. ECX = `this`,
    the two stack args are `dst` and `src`. If `dst != src` it calls
    `sbig_copy` (`FUN_004215c0`, thiscall, `RET 8`) with ECX = dst and
    src's count (`+4`) and buffer (`+8`) on the stack. It then copies src's
    grow step (`+0xc`) and first-digit index (`+0x10`) into dst, and
    decrements `this[+0x140]`; the decrement is inside the dst != src branch,
    so it does not happen when the handles are equal. EAX is not set to a
    result. 59 bytes.

`FUN_004215c0` is a real routine (reallocates and copies the buffer), so this
oracle hooks it and checks only the forwarding and the side effects: the core
is reached with ECX = dst and src's count/buffer on the stack iff the handles
differ, the two field copies land in dst, the counter in `this` is decremented only on that path,
and the stack is clean. `--mutation-check` plants defects in the model and
requires each to be caught.
Checks game.exe only: d2d has no SRP or Warden big numbers (source-sbig-api.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x423d80
CORE = 0x4215c0
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected forwarding and side effects of FUN_00423d80.
    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, dst, src, this, vals, this_val, hook_ret):
        """Returns (called, core_args, dst_c, dst_10, this_140); core_args is
        (ECX, count, buffer) of the core call.
        vals: dict of offset -> value for both dst and src (same layout).
        this: the counter object pointer.
        this_val: the initial value at this[0x140]."""
        m = self.mutation
        should_call = (dst != src)
        if m == "call_inverted":
            should_call = (dst == src)
        elif m == "call_never":
            should_call = False
        elif m == "call_always":
            should_call = True
        core_args = None
        if should_call:
            core_args = (dst, vals[4], vals[8])
            if m == "core_ecx_src":
                core_args = (src, vals[4], vals[8])
            elif m == "core_ecx_zero":
                core_args = (0, vals[4], vals[8])
            elif m == "core_arg0_zero":
                core_args = (dst, 0, vals[8])
            elif m == "core_arg1_zero":
                core_args = (dst, vals[4], 0)
            elif m == "core_args_inverted":
                core_args = (dst, vals[8], vals[4])
        dst_c = vals[0xc]
        dst_10 = vals[0x10]
        if m == "c_not_copied":
            dst_c = 0
        elif m == "c_plus_one":
            dst_c = (vals[0xc] + 1) & M32
        if m == "ten_not_copied":
            dst_10 = 0
        elif m == "ten_plus_one":
            dst_10 = (vals[0x10] + 1) & M32
        this_140 = this_val
        if should_call:
            if m == "counter_not_dec":
                pass  # keep this_140 unchanged
            elif m == "counter_plus_one":
                this_140 = (this_140 + 1) & M32
            else:
                this_140 = (this_140 - 1) & M32
        return (should_call, core_args, dst_c, dst_10, this_140)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.called = []
        self.hook_ret = 0
        # FUN_004215c0 is a thiscall (ECX = dst, count and buffer on the
        # stack, RET 8). The hook pops those two args so the assigner's RET 8
        # leaves the stack clean.
        self.machine.hook(CORE, self._on_core, 2)

    def _on_core(self, e):
        self.called.append(CORE)
        self.core_args = (e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1))
        return self.hook_ret

    def write_fields(self, address, vals):
        for off, v in vals.items():
            self.machine.w32(address + off, v)

    def run(self, dst, src, this, this_val):
        machine = self.machine
        self.called = []
        self.core_args = None
        result = machine.call(FORWARD, dst, src, ecx=this, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[FORWARD]
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result, machine.r32(dst + 0xc), machine.r32(dst + 0x10), machine.r32(this + 0x140)

    def run_assign(self, dst, src, this, this_val):
        ret, dst_c, dst_10, this_140 = self.run(dst, src, this, this_val)
        return ret, self.called, self.core_args, dst_c, dst_10, this_140


def case(rng, rig):
    """Allocates dst, src, and this; writes fields; returns the tuple.
    dst is sometimes src (the skip path)."""
    machine = rig.machine
    dst = machine.alloc(0x20)
    src = machine.alloc(0x20)
    this = machine.alloc(0x200)
    vals = {off: word(rng) for off in (4, 8, 0xc, 0x10)}
    this_val = word(rng)
    if rng.random() < 0.2:
        # dst == src: the core is skipped and nothing is written.
        rig.write_fields(dst, vals)
        rig.write_fields(this, {0x140: this_val})
        return dst, dst, this, this_val, vals
    rig.write_fields(src, vals)
    old_dst = {off: word(rng) for off in (4, 8, 0xc, 0x10)}
    rig.write_fields(dst, old_dst)
    rig.write_fields(this, {0x140: this_val})
    return dst, src, this, this_val, vals


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        dst, src, this, this_val, vals = case(rng, rig)
        hook_ret = rig.hook_ret = rng.randint(0, M32)
        ret, called, core_args, dst_c, dst_10, this_140 = rig.run_assign(dst, src, this, this_val)
        want_called, want_core_args, want_c, want_10, want_140 = model.run(dst, src, this, vals, this_val, hook_ret)
        got_called = CORE in called
        got_core_args = core_args if want_called else None
        got = (got_called, got_core_args, dst_c, dst_10, this_140)
        want = (want_called, want_core_args, want_c, want_10, want_140)
        if got != want:
            return (f"case {number} FUN_{FORWARD:08x} dst={dst:08x} src={src:08x} "
                    f"this={this:08x} this_val={this_val:08x} vals={vals}: "
                    f"called {got_called} != {want_called}, "
                    f"core {got_core_args} != {want_core_args}, "
                    f"c {dst_c:08x} != {want_c:08x}, "
                    f"10 {dst_10:08x} != {want_10:08x}, "
                    f"140 {this_140:08x} != {want_140:08x}")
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
    print(f"ok: {args.count} cases of the SBig assign-and-decrement helper")
    if args.mutation_check:
        for mutation in ("call_inverted", "call_never", "call_always",
                        "core_ecx_src", "core_ecx_zero",
                        "core_arg0_zero", "core_arg1_zero",
                        "core_args_inverted",
                        "c_not_copied", "c_plus_one",
                        "ten_not_copied", "ten_plus_one",
                        "counter_not_dec", "counter_plus_one"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
