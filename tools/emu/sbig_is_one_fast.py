# SPDX-License-Identifier: GPL-3.0-or-later
"""The is-one fast core on game.exe 1.14d, against a model.

Run: cd tools/emu && .venv/bin/python sbig_is_one_fast.py --exe /path/to/game.exe [--mutation-check]

# gaps-runs: FUN_00422750

A small `SOURCE` internal of the SBig family (source-sbig-api.md names its
public wrapper `sbig_is_one`, `FUN_00423910`):
  * FUN_00422750: the number in ESI (the callers load it there first). It calls
    `sbig_normalize` (`FUN_00422140`) on it, then returns 1 exactly when
    count([+4]) − base([+0x10]) is 1, base < count and the word at
    data([+8]) + base·4 equals that 1; otherwise 0. Plain RET, no stack words.

`sbig_normalize` is hooked as a no-op so each case sets the struct fields
directly, which is what the wrapper's gates read afterwards: the fixed cases
include the wrap state (count 0 with base 0xFFFFFFFF) where count − base is 1
mod 2^32 but the unsigned `base < count` gate answers 0. `--mutation-check`
plants defects in the model and requires each to be caught. Checks game.exe
only: d2d has no Storm big numbers (source-sbig-api.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x422750
NORM = 0x422140        # sbig_normalize, hooked as a no-op
NORM_RET = 0x5A5A5A5A  # a sentinel the wrapper drops
M32 = 0xFFFFFFFF


class Model:
    """The gates' expected answer from the struct state.
    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, count, base, data, read):
        m = self.mutation
        delta = (base - count) & M32 if m == "delta_negated" else (count - base) & M32
        if m == "delta_any":
            gate = delta != 0 and base < count
        elif m == "drop_base_gate":
            gate = delta == 1
        else:
            gate = delta == 1 and base < count
        if m == "index_count":
            word_ok = read((data + 4 * count) & M32) == 1
        elif m == "drop_data_gate":
            word_ok = True
        else:
            word_ok = read((data + 4 * base) & M32) == 1
        hit = gate and word_ok
        if m == "ret_zero_on_hit":
            return 0 if hit else 1
        return int(hit)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.norm_calls = []
        self.struct = None
        self.machine.hook(NORM, self._on_norm, 0)

    def _on_norm(self, e):
        self.norm_calls.append(e.mu.reg_read(UC_X86_REG_ECX))
        if self.struct is not None and e.mu.reg_read(UC_X86_REG_ECX) != self.struct:
            raise SystemExit("sbig_normalize got ECX off the number")
        return NORM_RET

    def run_core(self, struct):
        result = self.machine.call(FUNC, regs={"ESI": struct}, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        return result

    def make_case(self, count, base, words):
        """A fresh number struct with the given count/base and planted words."""
        machine = self.machine
        struct = machine.alloc(0x20)
        block = machine.alloc(0x80)
        data = block + 16                     # slack below so data-4 stays mapped
        machine.w32(struct + 0x0, random.randrange(1, 64))    # capacity field
        machine.w32(struct + 0x4, count)
        machine.w32(struct + 0x8, data)
        machine.w32(struct + 0xC, random.randrange(1, 16))    # grow step field
        machine.w32(struct + 0x10, base)
        for index, word in words.items():
            machine.w32((data + 4 * index) & M32, word)
        self.struct = struct
        return data


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    cases = [
        # (count, base, planted words by buffer index); the first is the value 1.
        (1, 0, {0: 1}),
        (5, 4, {4: 1}),
        (3, 0, {0: 1}),                       # count - base != 1
        (2, 1, {1: 0, 2: 1}),                 # data gate fails, count-indexed read hits
        (0, M32, {-1: 1}),                    # the wrap state: delta 1 but base >= count
        (3, 4, {4: 1}),                       # base = count + 1
    ]
    cases += [(rng.randrange(0, 9), rng.randrange(0, 9), {}) for _ in range(count)]
    read = lambda address: rig.machine.r32(address)  # noqa: E731 - x86 wraps at 2^32
    for number, (case_count, case_base, words) in enumerate(cases):
        rig.norm_calls.clear()
        data = rig.make_case(case_count, case_base, words)
        got_ret = rig.run_core(rig.struct)
        want_ret = model.run(case_count, case_base, data, read)
        want_calls = 0 if mutation == "normalize_not_called" else 1
        if (got_ret, len(rig.norm_calls)) != (want_ret, want_calls):
            return (f"case {number} FUN_{FUNC:08x} count={case_count} base={case_base:#x}: "
                    f"ret {got_ret}, {len(rig.norm_calls)} normalize calls; "
                    f"want ret {want_ret}, {want_calls}")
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
    print(f"ok: {args.count + 6} cases of the is-one fast core")
    if args.mutation_check:
        for mutation in ("delta_any", "drop_base_gate", "index_count", "drop_data_gate",
                         "ret_zero_on_hit", "delta_negated", "normalize_not_called"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()