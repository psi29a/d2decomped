# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig field-extractor on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_extract_pair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00423d30

A small `SOURCE` stdcall in the SBig API neighbourhood (source-sbig-api.md):
  * FUN_00423d30: takes three stack args (dst, out1, out2) (`RET 0xc`).
    It calls `FUN_00423770` with EAX = dst + 0x158 and EDI = dst (ECX passed
    through from the caller), then copies two fields out of the number struct:
    *out1 = dst[0x160], *out2 = dst[0x15c]. It leaves the out2 pointer in EAX
    (the register holds it after the last store). The core `FUN_00423770` is
    a real routine (it calls `FUN_004235f0`, `FUN_00421bd0`, `FUN_00421cb0`), so this oracle hooks it as a no-op and checks only the
    forwarding: the core is reached once with (dst + 0x158, ecx, dst), the two
    field copies are correct, EAX is the out2 pointer, and the stack is clean. `--mutation-check` plants
    defects in the model and requires each to be caught. Checks game.exe only:
    d2d has no SRP or Warden big numbers (source-sbig-api.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_EDI, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x423D30
CORE = 0x423770
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected core args and field copies of FUN_00423d30.
    The mutation is a planted defect in the model. The function leaves the out2
    pointer in EAX; `ret` models that. The core call args and the two field
    copies are checked as well."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def ret(self, dst, out2):
        """EAX on return: the out2 pointer."""
        if self.mutation == "ret_zero":
            return 0
        if self.mutation == "ret_dst":
            return dst
        return out2

    def run(self, dst, out1, out2, v158, v15c, v160, ecx_in):
        """dst is the number pointer; v158/v15c/v160 are the values at
        dst+0x158/dst+0x15c/dst+0x160 (v158 is not read by this function,
        only its address is passed to the core). ecx_in is the ECX register
        value that reaches the core (passed through from the caller)."""
        m = self.mutation
        # Baseline: core called once with EAX=dst+0x158, EDI=dst, ECX=ecx_in.
        core_eax = (dst + 0x158) & M32
        core_edi = dst
        core_ecx = ecx_in
        if m == "core_eax_plus_one":
            core_eax = (core_eax + 1) & M32
        elif m == "core_eax_zero":
            core_eax = 0
        elif m == "core_eax_edi_swap":
            core_eax = dst
        elif m == "core_edi_zero":
            core_edi = 0
        elif m == "core_edi_core_eax_swap":
            core_edi = core_eax
        elif m == "core_ecx_zero":
            core_ecx = 0
        elif m == "core_ecx_core_eax_swap":
            core_ecx = core_eax
        # Baseline: *out1 = v160, *out2 = v15c.
        copy1 = v160
        copy2 = v15c
        if m == "copy1_v15c_swap":
            copy1 = v15c
        elif m == "copy1_zero":
            copy1 = 0
        elif m == "copy1_v158":
            copy1 = v158
        elif m == "copy2_v160_swap":
            copy2 = v160
        elif m == "copy2_zero":
            copy2 = 0
        elif m == "copy2_v158":
            copy2 = v158
        return (core_eax, core_edi, core_ecx, copy1, copy2)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # Core FUN_00423770: no stack args, uses EAX/ECX/EDI.
        self.machine.hook(CORE, self._on_core, 0)

    def _on_core(self, e):
        # Order (EAX, EDI, ECX) matches Model.run's (core_eax, core_edi, core_ecx).
        self.core_calls.append((
            e.mu.reg_read(UC_X86_REG_EAX),
            e.mu.reg_read(UC_X86_REG_EDI),
            e.mu.reg_read(UC_X86_REG_ECX),
        ))
        return self.core_ret

    def run(self, out1, out2, v158, v15c, v160, ecx_in, core_ret):
        machine = self.machine
        self.core_calls = []
        self.core_ret = core_ret
        # Allocate the number struct (at least 0x164 bytes).
        dst = machine.alloc(0x164)
        self.dst = dst
        machine.w32(dst + 0x158, v158)
        machine.w32(dst + 0x15c, v15c)
        machine.w32(dst + 0x160, v160)
        # Allocate output pointers.
        out1 = machine.alloc(4)
        out2 = machine.alloc(4)
        result = machine.call(FORWARD, dst, out1, out2, ecx=ecx_in, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        # Read back the field copies.
        copy1 = machine.r32(out1)
        copy2 = machine.r32(out2)
        return result, copy1, copy2, dst, out2

    def run_extract(self, out1, out2, v158, v15c, v160, ecx_in, core_ret):
        ret, copy1, copy2, dst, out2 = self.run(out1, out2, v158, v15c, v160, ecx_in, core_ret)
        if len(self.core_calls) != 1:
            raise SystemExit(
                f"FUN_{FORWARD:08x} made {len(self.core_calls)} core calls (want 1)")
        return ret, self.core_calls[0], copy1, copy2, dst, out2


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        out1 = word(rng)
        out2 = word(rng)
        v158 = word(rng)
        v15c = word(rng)
        v160 = word(rng)
        ecx_in = word(rng)
        core_ret = rng.randint(0, M32)
        ret, (core_eax, core_edi, core_ecx), copy1, copy2, dst, out2 = rig.run_extract(
            out1, out2, v158, v15c, v160, ecx_in, core_ret)
        want_eax, want_edi, want_ecx, want_copy1, want_copy2 = model.run(
            dst, out1, out2, v158, v15c, v160, ecx_in)
        want_ret = model.ret(dst, out2)
        if (ret, core_eax, core_edi, core_ecx, copy1, copy2) != (
            want_ret, want_eax, want_edi, want_ecx, want_copy1, want_copy2):
            return (f"case {number} FUN_{FORWARD:08x} dst={dst:08x} out1={out1:08x} "
                    f"out2={out2:08x} v158={v158:08x} v15c={v15c:08x} "
                    f"v160={v160:08x} ecx_in={ecx_in:08x}: "
                    f"core ({core_eax:08x}, {core_edi:08x}, {core_ecx:08x}) != "
                    f"({want_eax:08x}, {want_edi:08x}, {want_ecx:08x}), "
                    f"ret {ret:08x} != {want_ret:08x}, "
                    f"copies ({copy1:08x}, {copy2:08x}) != "
                    f"({want_copy1:08x}, {want_copy2:08x})")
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
    print(f"ok: {args.count} cases of the SBig field extractor")
    if args.mutation_check:
        for mutation in ("core_eax_plus_one", "core_eax_zero", "core_eax_edi_swap",
                        "core_edi_zero", "core_edi_core_eax_swap",
                        "core_ecx_zero", "core_ecx_core_eax_swap",
                        "copy1_v15c_swap", "copy1_zero", "copy1_v158",
                        "copy2_v160_swap", "copy2_zero", "copy2_v158",
                        "ret_zero", "ret_dst"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
