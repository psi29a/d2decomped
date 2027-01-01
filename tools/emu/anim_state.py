# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00500310 (anim_state) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python anim_state.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00500310

FUN_00500310 is a thiscall with no stack argument and a plain `ret`:

```text
00500310  CMP dword ptr [ECX],0x2    ; the control's kind
00500313  JZ 0x00500331              ; kind 2 is fine
00500315  PUSH 0x50                  ; the line
00500317  CALL 0x00408090            ; the caller-address check
0050031c  PUSH EAX
0050031d  PUSH 0x6cc837              ; the empty string
00500322  CALL 0x00408a60            ; the diagnostic
00500327  ADD ESP,0xc
0050032a  PUSH -0x1
0050032c  CALL 0x00681e09            ; the fatal exit
00500331  MOV EAX,dword ptr [ECX + 0x50]
00500334  RET
```

So a control whose `+0` is not 2 takes the internal-error path of the codebase
(`assert_caller_address` with the line 0x50, `FUN_00408a60` with the empty
string at 0x6cc837, that caller address and the line, then `FUN_00681e09` with
-1; runtime-support.md "The internal-error path"), which does not return in the
stock game.exe. The accepted kind hands back the field at `+0x50`; in the
rejected runs that load and the `ret` run only because the oracle's
`FUN_00681e09` hook returns `FATAL_RETURN` (a synthetic continuation).

The only caller is `FUN_00433bf0` (XrefsTo one entry), which reads the animation
state of a kind-2 control.

The oracle hooks the three diagnostic callees with the nstacks taken from the
call site's cleanups (the first two 0 because `ADD ESP,0xc` clears them there,
the last 1 so the -1 is consumed), records their arguments, and checks EIP, ESP
and EAX plus the call records against an independent model. `--mutation-check`
plants one defect per run; every mutant must be caught. Fixed fixtures cover
the accepted kind, each side of it, and a record whose `+0x50` and `+0x54`
differ.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x500310
NAME = "anim_state"

M32 = 0xFFFFFFFF
KIND = 2                  # CMP dword ptr [ECX],0x2
LINE = 0x50               # PUSH 0x50 before the caller-address check
EMPTY_STRING = 0x6CC837   # the empty file name of the diagnostic
ASSERT_RETURN = 0xCAFEBABE   # what the caller-address hook hands back
FATAL_RETURN = 0xF00DBEEF    # what the fatal hook hands back
FIELD, NEXT = 0x50, 0x54


class CaseFailure(Exception):
    """One case that does not match the model."""


class Rig:
    """Hooks the three diagnostic callees and records their arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.record = machine.alloc(0x80)
        machine.hook(0x408090, self.assert_address, 0)
        machine.hook(0x408A60, self.report, 0)
        machine.hook(0x681E09, self.fatal, 1)

    def assert_address(self, machine):
        self.calls.append(("assert", machine.arg(0)))
        return ASSERT_RETURN

    def report(self, machine):
        self.calls.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def fatal(self, machine):
        self.calls.append(("fatal", machine.arg(0)))
        return FATAL_RETURN

    def run(self, kind, field, following):
        machine = self.machine
        self.calls = []
        machine.w32(self.record, kind)
        machine.w32(self.record + FIELD, field)
        machine.w32(self.record + NEXT, following)
        machine.call(FUNC, ecx=self.record, limit=10_000)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure("the function did not return")
        return {"eax": machine.mu.reg_read(UC_X86_REG_EAX),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "calls": list(self.calls)}


def model(kind, field, following, claim=None):
    """What the function should do, from the disassembly and the case only."""
    wrong_kind = kind != KIND if claim != "guard_is_inverted" else kind == KIND
    calls = []
    if wrong_kind:
        line = 0 if claim == "line_is_zero" else LINE
        address = 0 if claim == "assert_result_dropped" else ASSERT_RETURN
        calls.append(("assert", LINE))
        calls.append(("report", EMPTY_STRING, address, line))
        code = 1 if claim == "exit_code_is_one" else (-1) & M32
        calls.append(("fatal", code))
    answer = following if claim == "field_is_the_next" else field
    return {"eax": answer, "calls": tuple(calls)}


def verify(rig, kind, field, following, claim=None):
    """Run one case and compare the run with the model."""
    got = rig.run(kind, field, following)
    want = model(kind, field, following, claim)
    if got["calls"] != list(want["calls"]):
        raise CaseFailure(f"calls {got['calls']} want {list(want['calls'])}")
    if got["eax"] != want["eax"]:
        raise CaseFailure(f"eax {got['eax']:#010x} want {want['eax']:#010x}")
    if got["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"stack dirty after return: {got['esp']:#x}")


FIXED = (
    ("accepted_kind", dict(kind=KIND, field=7, following=9)),
    ("kind_below", dict(kind=KIND - 1, field=7, following=9)),
    ("kind_above", dict(kind=KIND + 1, field=0x8000_0000, following=1)),
    ("kind_zero", dict(kind=0, field=1, following=2)),
    ("fields_apart", dict(kind=2, field=0xDEAD_BEEF, following=0xFACE)),
)

CLAIMS = (
    "guard_is_inverted",
    "line_is_zero",
    "assert_result_dropped",
    "exit_code_is_one",
    "field_is_the_next",
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--count", type=int, default=48)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))

    made = 0
    for name, case in FIXED:
        try:
            verify(rig, **case)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    rng = random.Random(args.seed)
    while made < args.count:
        kind = rng.choice((0, 1, 2, 2, 2, 3, 0x7FFFFFFF, 0x8000_0000))
        field = rng.getrandbits(32)
        following = rng.getrandbits(32)
        try:
            verify(rig, kind, field, following)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for _, case in FIXED:
                try:
                    verify(rig, claim=claim, **case)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                kind = rng.choice((0, 1, 2, 3, 0x8000_0000))
                try:
                    verify(rig, kind, rng.getrandbits(32), rng.getrandbits(32), claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()