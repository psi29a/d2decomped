# SPDX-License-Identifier: GPL-3.0-or-later
"""The SBig from-binary pair wrapper on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_from_binary_pair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00426070

A small `SOURCE` __thiscall in the SBig API neighbourhood (source-frontier.md):
  * FUN_00426070: takes `this` in `ecx` and four stack args (a0, a1, a2, a3)
    (`RET 0x10`). It calls the binary importer `FUN_00423850`
    (`SBigFromBinary`) twice: first with (*this, a0, a1), then with (*(this + 4),
    a2, a3). EAX on return is the second call's EAX. The core is a real big-number routine
    (reads bytes into a number), so this oracle hooks it as a no-op and checks
    only the forwarding: the core is reached twice, in order, with (*this, a0, a1)
    then (*(this + 4), a2, a3), the second call's return (a random value per
    call) is the function's, and the stack is clean. `--mutation-check` plants
    defects in the model and requires each to be caught. Checks game.exe only:
    d2d has no SRP or Warden big numbers (source-frontier.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x426070
CORE = 0x423850
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


def word(rng):
    """A 32-bit value mixing edge cases (0, small, sign, max) and random."""
    return rng.choice((0, 1, 2, 0x7FFFFFFF, 0x80000000, M32, rng.randint(0, 0x40), rng.randint(0, M32)))


class Model:
    """The expected args of the two FUN_00423850 calls made by FUN_00426070.
    The mutation is a planted defect in the model. The function returns the
    second call's EAX; the two calls (in order) are checked as well."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, v0, v1, a0, a1, a2, a3, rets):
        """v0 = *this, v1 = *(this + 4). Baseline: call 1 = (v0, a0, a1),
        call 2 = (v1, a2, a3)."""
        m = self.mutation
        c1 = [v0, a0, a1]
        c2 = [v1, a2, a3]
        if m == "c1_v0_zero":
            c1[0] = 0
        elif m == "c1_v0_a0_swap":
            c1[0] = a0
        elif m == "c1_v0_c2_swap":
            c1[0] = v1
        elif m == "c1_a0_a1_swap":
            c1[1], c1[2] = a1, a0
        elif m == "c1_args_inverted":
            c1 = [a1, a0, v0]
        if m == "c2_v1_zero":
            c2[0] = 0
        elif m == "c2_v1_a2_swap":
            c2[0] = a2
        elif m == "c2_v1_c1_swap":
            c2[0] = v0
        elif m == "c2_a2_a3_swap":
            c2[1], c2[2] = a3, a2
        elif m == "c2_args_inverted":
            c2 = [a3, a2, v1]
        if m == "calls_inverted":
            c1, c2 = c2, c1
        ret = rets[1]
        if m == "ret_first":
            ret = rets[0]
        elif m == "ret_zero":
            ret = 0
        elif m == "ret_plus_one":
            ret = (rets[1] + 1) & M32
        return (tuple(c1), tuple(c2), ret)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        # A two-dword struct: this[0] and this[1]. ecx points at this[0].
        self.this_slot = self.machine.alloc(8)
        # Core FUN_00423850 (SBigFromBinary): three stack args.
        self.machine.hook(CORE, self._on_core, 3)

    def _on_core(self, e):
        self.calls.append((e.arg(0), e.arg(1), e.arg(2)))
        return self.rets[len(self.calls) - 1]

    def run(self, v0, v1, a0, a1, a2, a3, rets):
        machine = self.machine
        self.rets = rets
        self.calls = []
        machine.w32(self.this_slot, v0)
        machine.w32(self.this_slot + 4, v1)
        result = machine.call(FORWARD, a0, a1, a2, a3, ecx=self.this_slot, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FORWARD:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base
        if esp != expected:
            raise SystemExit(
                f"FUN_{FORWARD:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_pair(self, v0, v1, a0, a1, a2, a3, rets):
        ret = self.run(v0, v1, a0, a1, a2, a3, rets)
        if len(self.calls) != 2:
            raise SystemExit(
                f"FUN_{FORWARD:08x} made {len(self.calls)} core calls (want 2)")
        return ret, self.calls


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        v0, v1 = word(rng), word(rng)
        a0, a1, a2, a3 = word(rng), word(rng), word(rng), word(rng)
        rets = (rng.randint(0, M32), rng.randint(0, M32))
        ret, got_calls = rig.run_pair(v0, v1, a0, a1, a2, a3, rets)
        want_c1, want_c2, want_ret = model.run(v0, v1, a0, a1, a2, a3, rets)
        if got_calls != [want_c1, want_c2] or ret != want_ret:
            return (f"case {number} FUN_{FORWARD:08x} v0={v0:08x} v1={v1:08x} "
                    f"a0={a0:08x} a1={a1:08x} a2={a2:08x} a3={a3:08x}: "
                    f"calls {got_calls} != [{list(want_c1)}, {list(want_c2)}], "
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
    print(f"ok: {args.count} cases of the SBig from-binary pair wrapper")
    if args.mutation_check:
        for mutation in ("c1_v0_zero", "c1_v0_a0_swap", "c1_v0_c2_swap",
                        "c1_a0_a1_swap", "c1_args_inverted", "c2_v1_zero",
                        "c2_v1_a2_swap", "c2_v1_c1_swap", "c2_a2_a3_swap",
                        "c2_args_inverted", "calls_inverted", "ret_first",
                         "ret_zero", "ret_plus_one"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:150]}")


if __name__ == "__main__":
    main()
