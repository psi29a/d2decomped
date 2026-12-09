# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00488df0 (marks the record handled and hands it on) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python mark_record_handled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00488df0

`FUN_00488df0` (0x488df0..0x488e0b) takes one stack argument, a message record, and returns with
`ret 4`. Its whole body is four instructions and one call:

    record[0x18] = 1; record[0x1c] = 0        ; handled / result of the message record
    FUN_00420290(record)                      ; marks it handled for the window procedure and hands it on

There is no gate, no branch and no global read: `grep -n "call.*0x488df0"` over a full `objdump -d` of
the binary (one pass, 2026-12-09) lists no direct call site, so a handler installed in a table reaches it.
It is the shortest member of the family that syscmd_handled_gate (`FUN_0044c570`) and clear_messages_handler
(`FUN_00452090`) belong to; both are named in names.tsv and both end the same way.

The observations are that `FUN_00420290` receives this case's record, that `+0x18` became 1 and `+0x1c`
became 0, and that nothing else in the watched range changed. The record is placed 16 bytes into a larger
allocation so a handler that passed a derived pointer instead of its own argument shows up as a different
offset. Four planted bugs are checked — the result write dropped, the handled write dropped, the notify call
dropped and the argument shifted by one dword — each caught at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x488DF0

NOTIFY = 0x420290               # receives the record pointer (syscmd_handled_gate does the same)
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer would show as a different offset
REC_SIZE = 48                   # watched record size
TAIL = 32                       # extra bytes after the record, to watch for writes past it
SENTINEL = 0xEEEE_EEEE          # what both fields hold before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        # the record sits OFFSET_IN_BLOCK in, and TAIL bytes after it are watched too
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE + TAIL)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self):
        mu = self.machine.mu
        self.trace = []
        pattern = bytes([SENTINEL & 0xFF]) * (OFFSET_IN_BLOCK + REC_SIZE + TAIL)
        mu.mem_write(self.block, pattern)
        try:
            self.machine.call(FUNC, self.rec, limit=1000)
        except emu.UcError as err:
            raise CaseFailure(f"faulted: {err}") from None
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")
        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + 0x18),
            "cleared": self.machine.r32(self.rec + 0x1C),
            "untouched_tail": bytes(mu.mem_read(self.rec + REC_SIZE, TAIL)) == bytes([SENTINEL & 0xFF]) * TAIL,
        }


def expected(mutation=None):
    """What the run should look like: one notify on this record and the two field writes."""
    flag, cleared = 1, 0
    if mutation == "result_write_dropped":
        cleared = SENTINEL
    elif mutation == "handled_write_dropped":
        flag = SENTINEL

    offset = OFFSET_IN_BLOCK
    if mutation == "argument_shifted":                     # a derived pointer instead of the argument
        offset += 4
    trace = () if mutation == "notify_dropped" else (("notify", offset),)
    return {"trace": trace, "flag": flag, "cleared": cleared, "untouched_tail": True}


def check_case(rig, mutation=None):
    got = rig.run()
    want = expected(mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure("case: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=8)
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
    for _ in range(args.count):                          # no inputs beyond the record pointer
        check_case(rig)
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} mark_record_handled")

    if args.mutation_check:
        mutants = [
            ("drops the result write on the record", "result_write_dropped"),
            ("leaves the handled flag at its sentinel", "handled_write_dropped"),
            ("drops the notify call", "notify_dropped"),
            ("passes a pointer one dword into the record", "argument_shifted"),
        ]
        for name, mutation in mutants:
            try:
                check_case(rig, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()