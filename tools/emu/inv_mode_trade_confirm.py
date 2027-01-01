# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00487c60 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python inv_mode_trade_confirm.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00487c60

`FUN_00487c60` (`0x487c60..0x487c92`, 51 bytes) takes no argument and `ret`s
plainly.  It guards the inventory mode `0x7bcbf0` and then sets it to 6:

    CMP dword [0x7bcbf0], 5      ; the mode has to be 5
    JZ 0x487c88
    PUSH 0x1ea1                  ; the line, as the argument of the check
    CALL 0x408090                ; the caller-address check; EAX its answer
    PUSH EAX
    PUSH 0x6cc837                ; the empty file name of the diagnostic
    CALL 0x408A60                ; the reporter: file, address, line
    ADD ESP,0xc
    PUSH -1
    CALL 0x681E09                ; the fatal report, exit code -1
0x487c88 MOV dword [0x7bcbf0], 6 ; the mode becomes 6
         RET

On the accepted path `EAX` is left as it came in: no instruction between the
entry and the `RET` writes it.  On the rejected path the three diagnostic
callees are hooked, so after the last one hands back the run continues into the
store and the `RET`, and the `EAX` that comes back is the fatal hook's.

The three callees take the stack dwords the way the call site leaves them: the
line goes to the check, the reporter takes the file, the address and the line,
and `ADD ESP,0xc` cleans the three dwords before the exit code is pushed.  The
observables of a case are those events, the mode after the call, `EAX`, EIP and
the ESP after the `ret`.  `--mutation-check` plants one defect at a time in the
model and requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x487C60
NAME = "inv_mode_trade_confirm"
STATE = 0x7BCBF0                # the inventory mode the compare reads and the store writes
MODE = 0x5                     # CMP dword ptr [0x7bcbf0],0x5
NEW_MODE = 0x6                 # MOV dword ptr [0x7bcbf0],0x6
LINE = 0x1EA1                  # PUSH 0x1ea1 at 0x487c69
FILE_STRING = 0x6CC837         # PUSH 0x6cc837 at 0x487c74
EXIT_CODE = 0xFFFF_FFFF        # PUSH -1 at 0x487c81
ASSERT_RETURN = 0xCAFEBABE     # what the caller-address hook hands back
FATAL_RETURN = 0xF00DBEEF      # what the fatal hook hands back
ESP_AFTER_RET = emu.STACK + emu.STACK_SIZE - 0x1000


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(machine, register):
    return _u32(machine.mu.reg_read(register))


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(seed, **overrides):
    """One case: the incoming mode and the incoming EAX."""
    rng = random.Random(seed)
    cfg = {"state": rng.choice([MODE, MODE, rng.getrandbits(32)]),
           "eax": rng.getrandbits(32)}
    cfg.update(overrides)
    return cfg


class Rig:
    """Hooks the three diagnostic callees and records their arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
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

    def run(self, cfg):
        machine = self.machine
        self.calls = []
        machine.w32(STATE, _u32(cfg["state"]))
        machine.call(FUNC, regs={"eax": _u32(cfg["eax"])}, limit=10_000)
        return {"calls": list(self.calls), "state": machine.r32(STATE),
                "eax": _reg(machine, UC_X86_REG_EAX),
                "esp": _reg(machine, UC_X86_REG_ESP),
                "eip": _reg(machine, UC_X86_REG_EIP)}


def model(cfg, claim=None):
    """What the function should do, from the disassembly and the case only."""
    state, eax = _u32(cfg["state"]), _u32(cfg["eax"])
    wanted = NEW_MODE if claim == "mode_expected_is_six" else MODE
    accepted = (state != wanted) if claim == "accept_test_is_ne" else (state == wanted)
    line = LINE + 1 if claim == "line_is_two_more" else LINE
    calls = []
    if not accepted:
        calls.append(("assert", line))
        if claim != "no_report":
            file_arg = LINE if claim == "file_and_line_swapped" else FILE_STRING
            address = 0 if claim == "report_address_is_zero" else ASSERT_RETURN
            calls.append(("report", file_arg, address, line))
        if claim != "no_exit":
            code = 0 if claim == "exit_code_is_zero" else EXIT_CODE
            calls.append(("fatal", code))
    if claim == "no_store":
        after = state
    elif claim == "new_mode_is_five":
        after = NEW_MODE - 1
    else:
        after = NEW_MODE
    if accepted and claim == "eax_set_on_accept":
        returned = 1
    elif accepted:
        returned = eax
    else:
        returned = FATAL_RETURN
    esp = ESP_AFTER_RET + 4 if claim == "cleanup_off_by_four" else ESP_AFTER_RET
    return {"calls": calls, "state": after, "eax": returned, "esp": esp,
            "eip": emu.RET_MAGIC}


def verify(rig, cfg, claim=None):
    """Run one case and compare the run with the model, field by field."""
    got = rig.run(cfg)
    want = model(cfg, claim)
    for key in ("calls", "state", "eax", "esp", "eip"):
        if got[key] != want[key]:
            raise CaseFailure(f"{key}: got {got[key]} want {want[key]}")


FIXED = (
    ("mode_five", dict(state=MODE)),
    ("mode_six", dict(state=NEW_MODE)),
    ("mode_zero", dict(state=0)),
    ("high_bits", dict(state=0x8000_0000, eax=0xFFFF_FFFF)),
    ("nulls", dict(state=0, eax=0)),
    ("near_miss", dict(state=MODE + 1)),
)

CLAIMS = (
    "accept_test_is_ne",
    "mode_expected_is_six",
    "new_mode_is_five",
    "no_store",
    "line_is_two_more",
    "file_and_line_swapped",
    "report_address_is_zero",
    "no_report",
    "exit_code_is_zero",
    "no_exit",
    "eax_set_on_accept",
    "cleanup_off_by_four",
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
    for name, overrides in FIXED:
        cfg = build(args.seed + made, **overrides)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            for index, (_name, overrides) in enumerate(FIXED):
                cfg = build(args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim)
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