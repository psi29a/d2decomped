# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051752f, a list-node pointer helper in the 0x517xxx cluster,
in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python archive_list_node.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0051752f

FUN_0051752f (thiscall, `ret 4`): this = ECX (a node), arg = the one stack
argument. When arg is 0 it returns the address 4 bytes past the node
(`this + 4`); otherwise it returns the node's first dword plus arg
(`*this + arg`). It reads only the node's first dword and has no side
effects. Four callers in the image: `FUN_0051755c`, `FUN_005175cb`,
`FUN_005175f1`, `FUN_00517607`. The oracle runs game.exe's own code and
compares EAX with a model written from the disassembly.  `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught.  No callee is simulated.  Checks game.exe only: d2d has no counterpart.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NODE = 0x51752F
M32 = 0xFFFFFFFF


class Rig:
    """Calls FUN_0051752f and requires a clean return."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000

    def run(self, arg, ecx):
        machine = self.machine
        result = machine.call(NODE, arg, ecx=ecx, limit=100_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{NODE:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(
                f"FUN_{NODE:08x} left the stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def want(node, value, arg, mutation):
    """The model for FUN_0051752f, with an optional planted defect."""
    if arg == 0:
        base_want = (node + 4) & M32
        if mutation == "wrong_offset":
            return (node + 5) & M32              # bug: off by one
        if mutation == "always_deref":
            return value                          # bug: ignores the arg==0 branch
        return base_want
    base_want = (value + arg) & M32
    if mutation == "no_deref":
        return (node + arg) & M32                # bug: uses node, not *node
    if mutation == "always_node4":
        return (node + 4) & M32                  # bug: ignores the arg!=0 branch
    if mutation == "drop_arg":
        return value                             # bug: ignores arg
    if mutation == "wrong_base":
        return (value + arg + 1) & M32           # bug: off by one
    return base_want


def fixed_cases():
    # (node_value, arg): the arg==0 branch needs fixed cases; a random word is
    # almost never 0.  Each also pins node_value so the arg!=0 mutants have a
    # known value to differ from.
    return [
        (0x12345678, 0), (0x12345678, 1),
        (0, 0), (0, 1),
        (M32, 0), (M32, 1),
        (0x80000000, 0), (0x80000000, 1),
        (0xDEADBEEF, 0x999),
    ]


def random_cases(rng, n):
    out = []
    for _ in range(n):
        value = rng.getrandbits(32)
        arg = 0 if rng.random() < 0.25 else rng.getrandbits(32)
        out.append((value, arg))
    return out


def check_case(rig, node_value, arg, mutation):
    """Alloc a fresh node, run the function, and return (got, want)."""
    machine = rig.machine
    node = machine.alloc(8)
    machine.w32(node, node_value)
    machine.w32(node + 4, (node_value + 1) & M32)  # not read
    got = rig.run(arg, node)
    return got, want(node, node_value, arg, mutation)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = fixed_cases() + random_cases(rng, args.count - len(fixed_cases()))

    for number, (node_value, arg) in enumerate(cases):
        got, expected = check_case(rig, node_value, arg, None)
        if got != expected:
            raise SystemExit(
                f"case {number} FUN_{NODE:08x} node_value={node_value:#x} "
                f"arg={arg:#x} got={got:#010x} want={expected:#010x}")
    print(f"ok: {len(cases)} cases of the 0x517xxx list-node pointer "
          f"helper FUN_{NODE:08x}")
    if args.mutation_check:
        for mutation in (
            "wrong_offset", "no_deref", "always_node4",
            "always_deref", "drop_arg", "wrong_base"):
            first_bad = None
            for number, (node_value, arg) in enumerate(cases):
                got, expected = check_case(rig, node_value, arg, mutation)
                if got != expected:
                    first_bad = (number, node_value, arg, got, expected)
                    break
            if first_bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            number, node_value, arg, got, expected = first_bad
            print(
                f"caught {mutation}: case {number} node_value={node_value:#x} "
                f"arg={arg:#x} got={got:#010x} want={expected:#010x}")


if __name__ == "__main__":
    main()
