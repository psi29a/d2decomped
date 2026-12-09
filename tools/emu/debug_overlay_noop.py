# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00481850 (a one-byte RET stub called from the FPS/debug overlay) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python debug_overlay_noop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00481850

`FUN_00481850` (0x481850..0x481851) is one byte, `C3`, a plain RET with no operand. It reads no global,
writes nothing and takes no argument: the disassembly between it and the following `int3` padding holds
no instruction at all.

Its single caller is `FUN_00477980`, the FPS/debug overlay that net-join.md and frontier-ring.md name
and that prints FPS, ping, video mode and cache statistics; measured 2026-12-09 with
`grep -n "call.*0x481850"` over a full `objdump -d`. The call sits at `0x477bac`, in the branch guarded
by `DAT_007bb3ac == 0` that draws the memory lines, immediately before `FUN_00477760`. So this stub is
reached on a live path and does nothing when it is.

The oracle checks what "does nothing" has to mean here: EIP lands on the harness return marker, the
stack pointer comes back at the value a plain RET leaves it at (which separates `ret` from a hypothetical
`ret 4`), EAX still holds the zero the harness wrote on entry, and a watched buffer is intact. Four
wrong claims are planted — that the stub pops a stack argument, that it returns a nonzero value in EAX,
that it writes a byte into the watched buffer, and that it consumes the second of two pushed arguments —
each caught at --count 1 as well as on the default run.

Calling it with a bogus pointer is part of the cases: since the stub reads nothing, an argument that
points nowhere must not change the outcome, which rules out a read hidden behind the RET byte being
misread by the emulator.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x481850

WATCH_SIZE = 32                  # a watched buffer the stub must leave alone
BAD_POINTER = 0xDEADBEEF         # not mapped; the stub reads nothing, so it must survive


class CaseFailure(Exception):
    pass


def entry_sp(arg_count):
    """Where ESP stands when the callee starts: the harness pushes RET_MAGIC plus each argument."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * (arg_count + 1)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.watch = self.machine.alloc(WATCH_SIZE)

    def run(self, arg_count, pointer):
        mu = self.machine.mu
        pattern = bytes(range(0xC1, 0xC1 + WATCH_SIZE))      # a value any write would show up in
        mu.mem_write(self.watch, pattern)
        args = tuple([pointer] * arg_count)
        try:
            self.machine.call(FUNC, *args, limit=1000)
        except emu.UcError as err:
            raise CaseFailure(f"faulted on argument {pointer:#x}: {err}") from None

        return {
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "intact": bytes(mu.mem_read(self.watch, WATCH_SIZE)) == pattern,
        }

    def expected(self, arg_count, mutation=None):
        """What a plain RET leaves behind; each mutant below claims something the binary does not do."""
        sp = entry_sp(arg_count) + 4                          # the RET popped only its return address
        eax = 0                                               # the harness zeroes EAX on entry
        intact = True

        if mutation == "pops_a_stack_argument":               # a hypothetical `ret 4`
            sp += 4
        elif mutation == "consumes_two_arguments":            # a hypothetical `ret 8`
            sp += 8
        elif mutation == "returns_nonzero":
            eax = 1
        elif mutation == "writes_a_byte":
            intact = False

        return {"eip": emu.RET_MAGIC, "eax": eax, "esp": sp, "intact": intact}


def check_case(rig, arg_count, pointer, mutation=None):
    got = rig.run(arg_count, pointer)
    want = rig.expected(arg_count, mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"args {arg_count} pointer {pointer:#x}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=20)
    parser.add_argument("--seed", type=int, default=20261209)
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

    # the stub takes nothing, so pointers here are decoys; a read hidden behind the byte would fault
    cases = [(0, BAD_POINTER), (1, BAD_POINTER), (2, BAD_POINTER)]
    for index in range(args.count):
        cases.append((index % 3, 0x2000_0000 + index * 0x10 if index % 2 else BAD_POINTER))

    for arg_count, pointer in cases:
        check_case(rig, arg_count, pointer)
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} debug_overlay_noop")

    if args.mutation_check:
        mutants = [
            ("pops a stack argument as if it were ret 4", "pops_a_stack_argument", (1, BAD_POINTER)),
            ("consumes two arguments as if it were ret 8", "consumes_two_arguments", (2, BAD_POINTER)),
            ("returns a nonzero value in EAX", "returns_nonzero", (0, BAD_POINTER)),
            ("writes a byte into the watched buffer", "writes_a_byte", (1, BAD_POINTER)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, *case, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()