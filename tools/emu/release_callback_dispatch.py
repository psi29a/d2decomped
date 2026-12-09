# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044c520 (record word picks one of two registered release callbacks) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python release_callback_dispatch.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044c520

`FUN_0044c520` (0x44c520..0x44c564) takes one stack argument, a message record, and returns with
`ret 4`. It reads `DAT_007a061c` first and jumps to the epilogue when that dword is zero:

    if DAT_007a061c == 0: ret 4                       ; je 0x44c561 skips past both calls
    switch (record[0xa], read as an unsigned word) {   ; movzx eax,WORD PTR [esi+0xa]
        case 1: FUN_004692f0();                      ; no arguments
        case 2: FUN_00469370();                      ; no arguments
        default: nothing                             ; the two compares fall through
    }
    record[0x18] = 1; record[0x1c] = 0               ; handled / result of the message record
    FUN_00420290(record)

This is the sibling of `FUN_0044c4d0` ([press-callback-dispatch.md](press-callback-dispatch.md)): same
gate, same record word test, same tail. What differs is the pair of invokers, which reads the release
side of the same two callback slots: `FUN_004692f0` uses `DAT_007a6b14` and `FUN_00469370` uses
`DAT_007a6f8c`. Per [controls.md](controls.md) the handler table at `0x712698` is `{press, release,
flag}`, so the four bytes past its base (`0x71269c`) are the release field — and that is what
`FUN_004694a0` stores into these two globals for control codes `0x101` and `0x102`, listed by
controls.md as mouse buttons.

`XrefsTo 0x44c520` lists no direct call site (measured 2026-12-09); a handler installed in a table
reaches it. The stand-ins record which invoker ran and in what order relative to the notify, write
nothing, so the observations are that trace, both record fields and the pointer handed to
`FUN_00420290`. Fixed cases cover the closed gate and words 0, 1, 2, 3, 0x7fff and 0xffff; four
planted bugs are checked — an inverted gate, the two invokers' codes swapped, the notify call dropped
and the handled flag left untouched. Each is caught at --count 1 as well as on the default run.

As with the press side, words with the high bit set fail both compares whichever load instruction is
used, so the unsignedness of the record word comes from the disassembly and cannot be probed by
execution. The meaning of the word beyond selecting between the two invokers is not established here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C520

GATE = 0x7A061C                 # the dword that gates the whole body
CODE_WORD = 0xA                 # record + 0xa, the upper half of wParam (structs.tsv)
INVOKER_ONE = 0x4692F0          # word 1; uses DAT_007a6b14
INVOKER_TWO = 0x469370          # word 2; uses DAT_007a6f8c
NOTIFY = 0x420290               # receives the record pointer
FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_CLEAR = 0x1C              # record + 0x1c cleared (result)
REC_SIZE = 48                   # watched record size
SENTINEL = 0xEEEE_EEEE          # what both fields hold when the body never ran


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one case with the three callees replaced by recording stand-ins."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.rec = self.machine.alloc(REC_SIZE)
        for addr, fn, nstack in ((INVOKER_ONE, self.on_one, 0), (INVOKER_TWO, self.on_two, 0),
                                 (NOTIFY, self.on_notify, 1)):
            self.machine.hook(addr, fn, nstack)

    def on_one(self, e):
        self.trace.append(("invoker", INVOKER_ONE))
        return 0

    def on_two(self, e):
        self.trace.append(("invoker", INVOKER_TWO))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.rec))     # offset from this case's record
        return 0

    def run(self, gate, word):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.rec, bytes([SENTINEL & 0xFF]) * REC_SIZE)   # both fields must show up here
        mu.mem_write(self.rec + CODE_WORD, (word & 0xFFFF).to_bytes(2, "little"))
        mu.mem_write(GATE, (gate & 0xFFFFFFFF).to_bytes(4, "little"))

        self.machine.call(FUNC, self.rec, limit=200000)
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"gate {gate} word {word}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        return {
            "trace": tuple(self.trace),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "cleared": self.machine.r32(self.rec + FIELD_CLEAR),
        }


def expected(gate, word, mutation=None):
    """What the run should look like, built from the disassembly before the call."""
    if not gate and mutation != "gate_inverted":
        return {"trace": (), "flag": SENTINEL, "cleared": SENTINEL}

    if mutation == "codes_swapped":                               # the two arms trade places
        picked = {1: INVOKER_TWO, 2: INVOKER_ONE}.get(word)
    else:
        picked = {1: INVOKER_ONE, 2: INVOKER_TWO}.get(word)

    trace = []
    if picked is not None:
        trace.append(("invoker", picked))
    if mutation != "notify_dropped":
        trace.append(("notify", 0))                               # this case's record pointer

    flag, cleared = 1, 0
    if mutation == "flag_write_dropped":
        flag = SENTINEL
    return {"trace": tuple(trace), "flag": flag, "cleared": cleared}


def check_case(rig, case, mutation=None):
    gate, word = case
    got = rig.run(gate, word)
    want = expected(gate, word, mutation)
    problems = []
    for field in ("trace", "flag", "cleared"):
        if got[field] != want[field]:
            problems.append(f"{field}: {got[field]!r} != {want[field]!r}")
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

    # the closed gate, both selected arms, both empty arms and words that differ in sign bit only
    fixed = [
        (0, 1),                    # gate closed: nothing runs, fields keep their sentinels
        (1, 0),                    # empty arm, low word
        (1, 1),                    # invoker one
        (1, 2),                    # invoker two
        (1, 3),                    # empty arm above both
        (1, 0x7FFF),               # the largest word with the high bit clear
        (1, 0x8000),               # the same value seen as signed
        (1, 0xFFFF),               # no match either way
        (1, 0xABCD),
    ]

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice((0, 1)), rng.randrange(0, 0x10000)))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} release_callback_dispatch")

    if args.mutation_check:
        mutants = [
            ("runs the body with the gate closed", "gate_inverted", (0, 1)),
            ("swaps which word reaches which invoker", "codes_swapped", (1, 2)),
            ("drops the notify call", "notify_dropped", (1, 1)),
            ("leaves the handled flag at its sentinel", "flag_write_dropped", (1, 3)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()