# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig assign helper on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_assign.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004221b0

A small `SOURCE` thiscall in the SBig API neighbourhood:
  * FUN_004221b0: a thiscall (`RET 4`) that copies one number into another:
    ECX = dst, the stack argument = src. If the two handles differ, it calls
    `sbig_copy` (`FUN_004215c0`, thiscall, `RET 8`) with ECX = dst and src's
    used count (`+4`) and buffer (`+8`) on the stack. It then copies src's grow
    step (`+0xc`) and first-digit index (`+0x10`) into dst, and returns dst in
    EAX. 49 bytes.

`FUN_004215c0` is a real routine (reallocates and copies the buffer), so this
oracle hooks it and checks only the forwarding and the field copies: the core
is reached with ECX = dst and src's count/buffer on the stack iff the handles
differ, the two field copies land in dst, the return is dst (never the core's
return, which is a random value per case here), and the stack is clean.
`--mutation-check` plants defects in the model and requires each to be caught.
Checks game.exe only: d2d has no SRP or Warden big numbers (source-frontier.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x4221b0
CORE = 0x4215c0
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected forwarding and field copies of FUN_004221b0.
    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, dst, src, vals, hook_ret):
        """Returns (called, core_args, dst_c, dst_10, ret).
        vals: dict of offset -> src field value."""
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
            core_args = (vals[4], vals[8])
            if m == "core_args_inverted":
                core_args = (vals[8], vals[4])
            elif m == "core_count_zero":
                core_args = (0, vals[8])
            elif m == "core_buffer_zero":
                core_args = (vals[4], 0)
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
        ret = dst
        if m == "ret_core":
            ret = hook_ret
        if m == "ret_zero":
            ret = 0
        elif m == "ret_dest":
            ret = src
        return (should_call, core_args, dst_c, dst_10, ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.called = []
        self.hook_ret = 0
        # FUN_004215c0 is a thiscall (ECX = source, count and buffer on the
        # stack, RET 8). The hook pops those two args so the assigner's RET 4
        # leaves the stack clean.
        self.machine.hook(CORE, self._on_core, 2)

    def _on_core(self, e):
        self.called.append(CORE)
        self.core_args = (e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1))
        return self.hook_ret

    def write_fields(self, address, vals):
        for off, v in vals.items():
            self.machine.w32(address + off, v)

    def run(self, dst, src, vals):
        machine = self.machine
        self.called = []
        self.core_args = None
        result = machine.call(FORWARD, src, ecx=dst, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[FORWARD]
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result, machine.r32(dst + 0xc), machine.r32(dst + 0x10)

    def run_assign(self, dst, src, vals):
        ret, dst_c, dst_10 = self.run(dst, src, vals)
        return ret, self.called, self.core_args, dst_c, dst_10


def case(rng, rig):
    """Allocates dst and src, writes src's fields, and returns
    (dst, src, vals). src is sometimes dst."""
    machine = rig.machine
    dst = machine.alloc(0x20)
    src = machine.alloc(0x20)
    vals = {off: word(rng) for off in (0, 4, 8, 0xc, 0x10)}
    if rng.random() < 0.2:
        # dst == src: the core is skipped and the copies are no-ops.
        rig.write_fields(dst, vals)
        return dst, dst, vals
    rig.write_fields(src, vals)
    old_dst = {off: word(rng) for off in (0, 4, 8, 0xc, 0x10)}
    rig.write_fields(dst, old_dst)
    return dst, src, vals


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        dst, src, vals = case(rng, rig)
        hook_ret = rig.hook_ret = rng.randint(0, M32)
        ret, called, core_args, dst_c, dst_10 = rig.run_assign(dst, src, vals)
        want_called, want_core_args, want_c, want_10, want_ret = model.run(dst, src, vals, hook_ret)
        got_called = CORE in called
        got_core_args = None if not want_called else (core_args[1:] if core_args else None)
        got = (got_called, got_core_args, dst_c, dst_10, ret)
        want = (want_called, want_core_args, want_c, want_10, want_ret)
        if got != want:
            return (f"case {number} FUN_{FORWARD:08x} dst={dst:08x} src={src:08x} "
                    f"vals={vals}: "
                    f"called {got_called} != {want_called}, "
                    f"core {got_core_args} != {want_core_args}, "
                    f"c {dst_c:08x} != {want_c:08x}, "
                    f"10 {dst_10:08x} != {want_10:08x}, "
                    f"ret {ret:08x} != {want_ret:08x}")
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
    print(f"ok: {args.count} cases of the SBig assign helper")
    if args.mutation_check:
        for mutation in ("call_inverted", "call_never", "call_always",
                        "core_args_inverted", "core_count_zero", "core_buffer_zero",
                        "c_not_copied", "c_plus_one",
                        "ten_not_copied", "ten_plus_one",
                        "ret_zero", "ret_dest", "ret_core"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
