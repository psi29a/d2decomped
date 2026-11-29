# SPDX-License-Identifier: GPL-3.0-or-later
"""The D2Win window-procedure factory on game.exe 1.14d, against a model.

Run: uv run python wndproc_factory.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: FUN_00420d50

A small `SOURCE` stdcall in the D2Win window neighbourhood:
  * FUN_00420d50: hands out the window procedure FUN_00420cf0 (`ret 4`, one
    stack argument that must be 0). With 0 it returns the procedure's address
    (the `LRESULT (hwnd, msg, wParam, lParam)` that calls the message dispatcher
    `FUN_00420b00` and falls back to `DefWindowProcA`). With any nonzero value it
    calls the error reporter `FUN_0041c340(0x57)` (the invalid-parameter path:
    stores the code at 0x7790f4 and calls `SetLastError`) and returns 0. 37
    bytes. The argument's meaning is not known: orphan, no in-image callers, no
    data refs.

The error reporter is a real routine, so this oracle hooks it as a no-op and
checks only this function: the procedure address is returned for 0 (and the
reporter is not reached), and the reporter is reached with 0x57 for a nonzero
argument while the function returns 0. The stack is clean in both paths.
`--mutation-check` plants defects in the model and requires each to be caught.
Checks game.exe only: d2d has no Win32 window procedure (its front end reads
SDL events itself).
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FORWARD = 0x420d50
CORE = 0x41c340   # the error reporter (set-last-error)
WNDPROC = 0x420cf0
ERR_CODE = 0x57   # invalid-parameter code the factory passes
M32 = 0xFFFFFFFF
POPS = {FORWARD: 0}


class Model:
    """The factory's expected return and error-reporter argument.
    The mutation is a planted defect in the model."""

    def __init__(self, mutation=None):
        self.mutation = mutation

    def run(self, arg):
        m = self.mutation
        if arg == 0:
            # return the WndProc; the reporter is not reached
            if m == "wndproc_zero":
                want_ret = 0
            elif m == "wndproc_plus_one":
                want_ret = (WNDPROC + 1) & M32
            else:
                want_ret = WNDPROC
            return (want_ret, None)
        # nonzero arg: report the invalid parameter, return 0
        if m == "err_code_plus_one":
            want_arg = (ERR_CODE + 1) & M32
            want_ret = 0
        elif m == "err_code_zero":
            want_arg = 0
            want_ret = 0
        elif m == "ret_plus_one":
            want_arg = ERR_CODE
            want_ret = 1
        else:
            want_arg = ERR_CODE
            want_ret = 0
        return (want_ret, want_arg)


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.called = []
        self.core_args = None
        # The error reporter is stdcall with one stack arg (the code), `ret 4`;
        # the factory pushes 0x57 and calls it. The hook pops that single slot
        # so the factory's own `ret 4` leaves the stack clean.
        self.machine.hook(CORE, self._on_core, 1)

    def _on_core(self, e):
        self.called.append(CORE)
        self.core_args = (e.arg(0),)
        return 0  # the factory ignores the reporter's return value

    def run(self, address, *args, limit=100_000):
        machine = self.machine
        result = machine.call(address, *args, limit=limit)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{address:08x} did not return within the budget")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = self.base - 4 * POPS[address]
        if esp != expected:
            raise SystemExit(
                f"FUN_{address:08x} left the stack dirty: {esp:08x} (want {expected:08x})")
        return result

    def run_factory(self, arg):
        self.called = []
        self.core_args = None
        result = self.run(FORWARD, arg)
        if arg != 0 and self.called != [CORE]:
            raise SystemExit(f"FUN_{FORWARD:08x} did not call the error reporter: {self.called}")
        return result, self.core_args


def compare(rig, seed, count, mutation=None):
    rng = random.Random(seed)
    model = Model(mutation)
    for number in range(count):
        arg = 0 if rng.random() < 0.5 else rng.getrandbits(32)
        got_ret, got_args = rig.run_factory(arg)
        want_ret, want_arg = model.run(arg)
        got_call = got_args[0] if got_args else None
        if got_ret != want_ret or got_call != want_arg:
            return (f"case {number} FUN_{FORWARD:08x} arg={arg:08x}: "
                    f"ret {got_ret:08x} != {want_ret:08x}, "
                    f"reporter arg {got_call} != {want_arg}")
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
    print(f"ok: {args.count} cases of the D2Win window-procedure factory")
    if args.mutation_check:
        for mutation in ("wndproc_zero", "wndproc_plus_one", "err_code_plus_one",
                        "err_code_zero", "ret_plus_one"):
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
