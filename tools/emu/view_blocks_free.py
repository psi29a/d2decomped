# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00475ef0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python view_blocks_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00475ef0

`view_blocks_free` tears down the view blocks and the cached handles
(0x475ef0..0x475fc1, no arguments):

    ECX = DAT_007b953c
    ECX == 0: return; EAX 0, memory untouched
    each gate, in order, DAT_007b9540 / 44 / 4c / 50 == 0 (lines 0xfb..0xfe):
        FUN_00408090(line)                       ; the caller-address assert
        FUN_00408a60(0x6cc837, its return, line) ; the internal-error report
        FUN_00681e09(-1)                         ; exit; the path does not
                                                  ; return
    FUN_005179a4(DAT_007b953c)      ; the 0x8000-size block free
    then FUN_005179a4 on each of DAT_007b9540/44/4c/50 that is non-zero
    zero DAT_007b953c/40/44/4c/50 and DAT_007b8d2c
    tail jump to cached_handles_free (0x475eb0); EAX is its answer

The release wrapper, the assert, the report, the exit and the tail callee
are hooked: each hook records its arguments and answers from the case. The
six globals sit at their image addresses and are saved at rig start and
restored around each case. The oracle reads back the call list (the tail call also carries the six
globals it is entered with, expected zeroed), EAX, the fatal code and the
six globals after the run. `--mutation-check` plants one
defect per run; each mutant must be caught by a fixed case. Fixed fixtures
cover the early return, each of the four gates, two zero gates at once (the
first one in address order wins), a plain teardown and a teardown with the
handles in reverse order.

Context: view-state-clear.md documents the neighbouring view globals; the
DAT_007b954c grid is built by block_ptr_grid_build and the tail callee is
cached_handles_free (unnamed-frontier.md). Callers per `XrefsTo 0x475ef0`:
FUN_0044f360 at 0x44f73f and the unlisted function at 0x44d550.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x475EF0                  # view_blocks_free
ASSERT = 0x408090                # the caller-address assert (line on the stack)
REPORT = 0x408A60                # the internal-error report
FATAL = 0x681E09                 # exit(-1), does not return
RELEASE = 0x5179A4               # the 0x8000-size block free wrapper
TAIL = 0x475EB0                  # cached_handles_free
EMPTY_STRING = 0x6CC837
ASSERT_RET = 0xCAFEBABE          # what the assert hook hands back
G953C = 0x7B953C
G9540 = 0x7B9540
G9544 = 0x7B9544
G954C = 0x7B954C
G9550 = 0x7B9550
G8D2C = 0x7B8D2C
GATES = ((G9540, 0xFB), (G9544, 0xFC), (G954C, 0xFD), (G9550, 0xFE))
HANDLES = (G953C, G9540, G9544, G954C, G9550)
ZEROED = HANDLES + (G8D2C,)
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000


def wrap(x):
    return x & M32


class FatalStop(Exception):
    """Raised out of the exit hook: game.exe's exit does not return."""


class Rig:
    """One emulator; the case fills the six globals, the hooks record the
    calls and answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.saved_globals = {addr: self.machine.r32(addr) for addr in ZEROED}
        self.calls = []
        self.fatal_code = None
        self.tail_answer = 0
        m = self.machine
        m.hook(ASSERT, self.on_assert, 0)
        m.hook(REPORT, self.on_report, 0)
        m.hook(FATAL, self.on_fatal, 1)
        m.hook(RELEASE, self.on_release, 0)
        m.hook(TAIL, self.on_tail, 0)

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return ASSERT_RET

    def on_report(self, e):
        self.calls.append(("report", e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_fatal(self, e):
        code = e.arg(0)
        self.calls.append(("fatal", code))
        self.fatal_code = code
        raise FatalStop()

    def on_release(self, e):
        self.calls.append(("free", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_tail(self, e):
        # the six globals as the tail callee sees them (expected zeroed)
        self.calls.append(("tail", tuple(e.r32(a) for a in ZEROED)))
        return self.tail_answer

    def setup(self, spec):
        """(g953c, h40, h44, h4c, h50, g8d2c, tail_answer): the six globals
        and the answer the tail callee gives back."""
        (g953c, h40, h44, h4c, h50, g8d2c, tail_answer) = spec
        m = self.machine
        self.calls = []
        self.fatal_code = None
        self.tail_answer = tail_answer
        values = {G953C: g953c, G9540: h40, G9544: h44, G954C: h4c,
                  G9550: h50, G8D2C: g8d2c}
        for addr, value in values.items():
            m.w32(addr, value)
        return {"globals": values, "tail_answer": tail_answer}

    def run(self, case):
        """The call; (eax, None) on the return path, (None, code) on the
        fatal path."""
        try:
            eax = self.machine.call(FUNC, limit=CALL_LIMIT)
        except FatalStop:
            return None, self.fatal_code
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"did not return (EIP {eip:#x})")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:#x}")
        return eax, None

    def observe(self, case, eax, fatal):
        return {"calls": list(self.calls), "fatal": fatal, "eax": eax,
                "globals": tuple(self.machine.r32(a) for a in ZEROED)}


def fixed_cases():
    """(g953c, h40, h44, h4c, h50, g8d2c, tail_answer): the early return,
    each gate on its own, two zero gates at once, a plain teardown and a
    teardown with the handles in reverse order."""
    return [
        # DAT_007b953c == 0: the early return, nothing called, nothing written
        (0, 0, 0, 0, 0, 0, 0x11111111),
        # the first gate (DAT_007b9540) is zero: the fatal triad at 0xfb
        (0x20000001, 0, 0x20000002, 0x20000003, 0x20000004, 0x51515151,
         0x22222222),
        # the second gate (DAT_007b9544): the triad at 0xfc
        (0x20000001, 0x20000002, 0, 0x20000003, 0x20000004, 0, 0x33333333),
        # the third gate (DAT_007b954c): the triad at 0xfd
        (0x20000001, 0x20000002, 0x20000003, 0, 0x20000004, 0x61616161,
         0x44444444),
        # the fourth gate (DAT_007b9550): the triad at 0xfe
        (0x20000001, 0x20000002, 0x20000003, 0x20000004, 0, 0, 0x55555555),
        # two zero gates: the first one in address order (0xfd) wins
        (0x20000001, 0x20000002, 0x20000003, 0, 0, 0x71717171, 0x66666666),
        # the plain teardown: five frees, six zeroes, the tail call
        (0x30000001, 0x30000002, 0x30000003, 0x30000004, 0x30000005,
         0x7B8D2C2C, 0x77777777),
        # the same with the handles in reverse order and DAT_007b8d2c 0
        (0x40000005, 0x40000004, 0x40000003, 0x40000002, 0x40000001, 0,
         0x12345678),
        # the first two handle globals zero: the 0xfb triad wins
        (0x50000001, 0, 0, 0x50000003, 0x50000004, 0x12345678, 0x99999999),
    ]


def random_case(rng):
    """Random globals: each of the six sits on 0 about a third of the time,
    the tail answer is non-zero."""
    spec = [0 if rng.random() < 0.34 else 0x60000000 + rng.getrandbits(27)
            for _ in range(6)]
    return tuple(spec) + (rng.getrandbits(31) + 1,)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    g = case["globals"]

    def result(calls, fatal, eax, values):
        return {"calls": calls, "fatal": fatal, "eax": eax,
                "globals": tuple(values[a] for a in ZEROED)}

    values = dict(g)
    calls = []
    if g[G953C] == 0 and mutation != "entry_check_dropped":
        return result(calls, None, 0, values)
    gates = list(GATES)
    if mutation == "gate_order_swapped":
        gates.reverse()
    elif mutation == "gate_first_dropped":
        gates = gates[1:]
    elif mutation == "gate_last_dropped":
        gates = gates[:-1]
    for addr, line in gates:
        zero = g[addr] == 0
        fire = (not zero) if mutation == "gate_check_inverted" else zero
        if fire:
            calls.append(("assert", line))
            rep_line = wrap(line + 1) if mutation == "report_line_wrong" \
                else line
            calls.append(("report", EMPTY_STRING, ASSERT_RET, rep_line))
            code = 0 if mutation == "fatal_code_wrong" else wrap(-1)
            calls.append(("fatal", code))
            return result(calls, code, None, values)
    free_order = list(HANDLES)
    if mutation == "free_order_reversed":
        free_order = [G953C] + list(reversed(HANDLES[1:]))
    for addr in free_order:
        if addr == G953C:
            if mutation != "first_free_dropped":
                calls.append(("free", g[G953C]))
            continue
        if g[addr] == 0:
            continue
        if mutation == "last_free_dropped" and addr == G9550:
            continue
        calls.append(("free", g[addr]))
    for addr in ZEROED:
        if mutation == "zero_953c_skipped" and addr == G953C:
            continue
        if mutation == "zero_8d2c_skipped" and addr == G8D2C:
            continue
        values[addr] = 0
    if mutation == "tail_dropped":
        return result(calls, None, 0, values)
    calls.append(("tail", tuple(0 for _ in ZEROED)))
    eax = 0 if mutation == "eax_track_dropped" else case["tail_answer"]
    return result(calls, None, eax, values)


MUTATIONS = ("entry_check_dropped", "gate_first_dropped",
             "gate_last_dropped", "gate_order_swapped", "gate_check_inverted",
             "fatal_code_wrong", "report_line_wrong", "first_free_dropped",
             "last_free_dropped", "free_order_reversed", "zero_953c_skipped",
             "zero_8d2c_skipped", "tail_dropped", "eax_track_dropped")

OBSERVABLES = ("calls", "fatal", "eax", "globals")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class EmuFailure(RuntimeError):
    """The emulator could not complete a case: never a mutation catch."""


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax, fatal = rig.run(case)
            got = rig.observe(case, eax, fatal)
        except RuntimeError as err:
            raise EmuFailure(f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}") from None
        finally:
            for addr, value in rig.saved_globals.items():
                rig.machine.w32(addr, value)
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    try:
        difference = check(rig, args.seed, args.count)
    except EmuFailure as err:
        raise SystemExit(f"FAIL {err}") from None
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} view_blocks_free")
    if args.mutation_check:
        fixed = len(fixed_cases())
        for mutation in MUTATIONS:
            try:
                caught = check(rig, args.seed, fixed, mutation)
            except EmuFailure as err:
                raise SystemExit(f"FAIL mutation {mutation}: {err}") from None
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()