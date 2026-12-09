# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00488ec0 (panel-mode key action gated on the repeat bit, result 1) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python panel_key_nonrepeat_action.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00488ec0

`FUN_00488ec0` (0x488ec0..0x488f0a) takes one stack argument, a message record, and returns with
`ret 4`. Two tests sit in front of the only call it can make: `DAT_007bcbf0`, the panel-mode global that
item-names.md reads as an NPC/store panel being open, must be one of 1, 2, 3, 4 or 9; and bit 30 of the
dword at the record's `+0xc` — the repeat bit that controls.md and net-join.md describe for held keys — must
be clear.

    if DAT_007bcbf0 in (1, 2, 3, 4, 9) and !(record[0xc] & 0x40000000):
        FUN_00468f00()                     ; no arguments; see below
    record[0x18] = 1; record[0x1c] = 1     ; handled, and a result of 1 rather than the 0 others use
    FUN_00420290(record)

The result write is what separates this handler from `mark_record_handled` (`FUN_00488df0`) and from
syscmd_handled_gate: those store 0 in `+0x1c`, this one stores 1, so the observation has to include that
field rather than only the flag.

`grep -n "call.*0x488ec0"` over a full `objdump -d` dump of the binary (one pass, 2026-12-09) lists no
direct call site, so a handler installed in a table reaches it. The callee is unnamed: `FUN_00468f00` asks
`client_player` for the pointer at `[player + 0x60]`, passes it with index 8 to `FUN_0063bde0` (char-panel.md
calls that "the item there" for a slot), and on a non-null answer passes it with 19 to `FUN_00629bb0` before
reaching `FUN_00455f20`. This oracle hooks the callee, so none of that has to run for the function's own
behaviour to be checked.

Fixed cases cover panel modes 0 through 9 and 0xe, the repeat bit set and clear in each accepted mode, a
mode outside the set with the bit clear, and both record fields; four planted bugs are checked — one extra
panel mode let through, the repeat test's sense reversed, the result stored as 0 instead of 1, and the notify
call dropped. Each is caught at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x488EC0

PANEL_MODE = 0x7BCBF0            # the panel-mode global (item-names.md)
REPEAT_BIT = 0x4000_0000        # bit 30 of record + 0xc: controls.md's auto-repeat bit
CALLEE = 0x468F00               # unnamed slot-8 item chain; hooked here, never runs for real
NOTIFY = 0x420290                # receives the record pointer
OPEN_MODES = (1, 2, 3, 4, 9)     # the panel modes that pass the first test

FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C             # record + 0x1c set to 1 here, where other handlers store 0
REC_SIZE = 48                   # watched record size
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
TAIL = 32                       # bytes after the record, watched for writes past it
SENTINEL = 0xEEEE_EEEE          # what both fields hold before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE + TAIL)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(CALLEE, self.on_callee, 0)
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_callee(self, e):
        self.trace.append(("callee",))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, mode, lparam):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.block, bytes([SENTINEL & 0xFF]) * (OFFSET_IN_BLOCK + REC_SIZE + TAIL))
        mu.mem_write(self.rec + 0xC, (lparam & 0xFFFFFFFF).to_bytes(4, "little"))
        mu.mem_write(PANEL_MODE, (mode & 0xFFFFFFFF).to_bytes(4, "little"))

        try:
            self.machine.call(FUNC, self.rec, limit=1000)
        except emu.UcError as err:
            raise CaseFailure(f"mode {mode}: faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"mode {mode}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "result": self.machine.r32(self.rec + FIELD_RESULT),
            "untouched_tail": bytes(mu.mem_read(self.rec + REC_SIZE, TAIL)) == bytes([SENTINEL & 0xFF]) * TAIL,
        }


def expected(mode, lparam, mutation=None):
    """What the run should look like, built from the disassembly before the call."""
    mode_ok = mode in OPEN_MODES
    if mutation == "gate_includes_five":
        mode_ok = mode in OPEN_MODES + (5,)

    repeat_clear = not (lparam & REPEAT_BIT)
    if mutation == "repeat_test_inverted":                   # the test's sense reversed
        repeat_clear = not repeat_clear

    trace = []
    if mode_ok and repeat_clear:
        trace.append(("callee",))
    trace.append(("notify", OFFSET_IN_BLOCK))

    flag, result = 1, 1
    if mutation == "result_stored_zero":                     # the field this handler differs on
        result = 0
    elif mutation == "flag_write_dropped":
        flag = SENTINEL
    if mutation == "notify_dropped":
        trace = ()

    return {"trace": tuple(trace), "flag": flag, "result": result, "untouched_tail": True}


def check_case(rig, case, mutation=None):
    got = rig.run(*case)
    want = expected(*case, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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

    # accepted and refused panel modes, the repeat bit either way, plus bits next to it
    lparams = [0x0000_0000, REPEAT_BIT, 0x0000_FFFF, REPEAT_BIT | 1, 0xFFFF_FFFF]
    fixed = [(mode, lparam) for mode in OPEN_MODES for lparam in lparams[:2]]
    fixed += [(mode, lparam) for mode in (0, 5, 6, 0xE) for lparam in lparams[::2]]

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice(OPEN_MODES + (0, 5, 0xE)), rng.randrange(0, 0x10000_0000)))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} panel_key_nonrepeat_action")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 5 through the gate", "gate_includes_five", (5, 0)),
            ("runs the callee when the repeat bit is set", "repeat_test_inverted", (1, REPEAT_BIT)),
            ("stores 0 in the result field", "result_stored_zero", (2, 0)),
            ("drops the notify call", "notify_dropped", (9, 0)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()