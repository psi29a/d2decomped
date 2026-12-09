# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0048a3b0 (a cube-screen message swallowed as handled) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python cube_screen_record_handled.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0048a3b0

`FUN_0048a3b0` (0x48a3b0..0x48a3d4) takes one stack argument, a message record, and returns with `ret 4`. Its
whole body sits behind one compare:

    if DAT_007bcbf0 == 0xe:            ; menu.md reads this value as the cube panel, set by FUN_0048a460
        record[0x18] = 1; record[0x1c] = 0
        FUN_00420290(record)           ; marks the message handled and hands it on

On any other panel mode nothing happens: neither field is written and `FUN_00420290` is not called. That gate
is what separates this handler from `mark_record_handled` (`FUN_00488df0`), which performs the same two writes
and the same call with no condition in front of them, so both a refused-mode case and an accepted one matter
here.

The result value is 0 at `+0x1c`, matching syscmd_handled_gate (`FUN_0044c570`) and clear_messages_handler
(`FUN_00452090`), while its sibling `panel_key_nonrepeat_action` (`FUN_00488ec0`) stores 1 — so the oracle
reports that field on its own.

`grep -n "call.*0x48a3b0"` over an `objdump -d` dump of the binary (one pass, 2026-12-09) lists no direct
call site, so a handler installed in a table reaches it. Fixed cases cover panel mode 0xe against 0xd, 0xf and 0xa; four
mutants are checked — another mode let through the gate, the handled write dropped, the result stored as 1
instead of 0, and the notify call dropped. Each is caught at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x48A3B0

PANEL_MODE = 0x7BCBF0            # the panel-mode global (menu.md: 0xe is the cube)
CUBE_MODE = 0xE                 # the only mode that runs the body
NOTIFY = 0x420290                # receives the record pointer

FIELD_FLAG = 0x18               # record + 0x18 set to 1 (handled)
FIELD_RESULT = 0x1C             # record + 0x1c cleared here
OFFSET_IN_BLOCK = 16            # the record sits here, so a derived pointer shows as a different offset
REC_SIZE = 48                    # watched record size
SENTINEL = 0xEEEE_EEEE          # what both fields hold before the call


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.block = self.machine.alloc(OFFSET_IN_BLOCK + REC_SIZE)
        self.rec = self.block + OFFSET_IN_BLOCK
        self.machine.hook(NOTIFY, self.on_notify, 1)

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.block))
        return 0

    def run(self, mode):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.block, bytes([SENTINEL & 0xFF]) * (OFFSET_IN_BLOCK + REC_SIZE))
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
        }


def expected(mode, mutation=None):
    """What the run should look like: one notify on this record and the two field writes."""
    if mode != CUBE_MODE and not (mutation == "gate_widened" and mode == 0xF):
        return {"trace": (), "flag": SENTINEL, "result": SENTINEL}

    flag, result = 1, 0
    if mutation == "handled_write_dropped":
        flag = SENTINEL
    elif mutation == "result_stored_one":                 # what panel_key_nonrepeat_action does instead
        result = 1
    trace = () if mutation == "notify_dropped" else (("notify", OFFSET_IN_BLOCK),)
    return {"trace": trace, "flag": flag, "result": result}


def check_case(rig, mode, mutation=None):
    got = rig.run(mode)
    want = expected(mode, mutation=mutation)
    problems = [f"{field}: {got[field]!r} != {want[field]!r}" for field in want if got[field] != want[field]]
    if problems:
        raise CaseFailure(f"mode {mode}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=20)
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
    modes = [CUBE_MODE, 0xD, 0xF, 0xA, 0] * max(1, args.count // 5)
    for mode in modes:
        check_case(rig, mode)
    print(f"ok: {len(modes)} cases for FUN_{FUNC:08x} cube_screen_record_handled")

    if args.mutation_check:
        mutants = [
            ("lets panel mode 0xf through the gate", "gate_widened", 0xF),
            ("leaves the handled flag at its sentinel", "handled_write_dropped", CUBE_MODE),
            ("stores 1 in the result field", "result_stored_one", CUBE_MODE),
            ("drops the notify call", "notify_dropped", CUBE_MODE),
        ]
        for name, mutation, mode in mutants:
            try:
                check_case(rig, mode, mutation=mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on mode {mode:#x}")
        print("mutants ok")


if __name__ == "__main__":
    main()