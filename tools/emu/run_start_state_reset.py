# SPDX-License-Identifier: GPL-3.0-or-later
"""The state-block reset the game's run function performs, against a model from
game.exe 1.14d's disassembly.

Run: cd tools/emu && .venv/bin/python run_start_state_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00483310

`FUN_00483310` (37 bytes, 0x483310..0x483334) takes no argument and makes no ESP
adjustment. It clears the state block at `0x7bc9d4`, whose other members are
named in names.tsv (`set_7bc9d4` writes +0 from the act-4 ending packet,
`get_7bc9d7` reads +3; quests-act4.md also documents +4 as the LoD cinematic
gate):

    00483310  MOV byte ptr [0x007bc9d4],0x0
    00483317  CALL 0x0040eb10                 ; the video-mode stub
    0048331c  TEST EAX,EAX
    0048331e  SETZ AL                         ; +2 = (callee returned 0)
    00483321  MOV [0x007bc9d6],AL
    00483326  MOV byte ptr [0x007bc9d8],0x0   ; +4
    0048332d  MOV byte ptr [0x007bc9d7],0x0   ; +3
    00483334  RET

`FUN_0040eb10`, the only internal call, is a five-byte body in this build:
`XOR EAX,EAX; RET`, so the zero flag is always set and +2 lands as 1. video.md
describes it from its callers as the interlaced video-mode setter; here it
returns 0 with no arguments taken. `XrefsTo`-equivalents (game-calls.tsv) list
one caller for each: `FUN_00483310` ← `FUN_0044f360`, the game's run function,
which net-join.md places after `GetVersionEx` and before `FUN_004680b0`.

The return value is whatever EAX holds at the RET: TEST clears no bits and
SETZ touches only AL, so it is `(callee_value & 0xffffff00) | (callee_value==0)`.

tools/emu/run_start_state_reset.py runs game.exe's own code. The function reads
no input, so each case intercepts the callee at its entry with a UC_HOOK_CODE on
0x40eb10 that loads EAX with the wanted value and jumps straight to the RET two
bytes in — a return-value override, which is what varies between cases: the four
values below cover a negative and the zero that this build produces. Patching the
callee's body instead leaves stale translated code behind on the second run of
one emulator; the entry hook has no such state. The observable is the ordered
write trace over the block (0x7bc9d4..0x7bca00) plus the returned EAX; six mutants
are planted in the model only (`block_base_off_by_one`, `d4_write_dropped`,
`result_byte_dropped`, `zero_test_inverted`, `trailing_writes_order_swapped`,
`call_result_ignored`) and the first case fires each of them, so a single-case run
covers the set.

Trace date: 2026-12-13.
"""
import argparse
import hashlib
import os
from pathlib import Path

from unicorn import UC_HOOK_CODE, UC_HOOK_MEM_WRITE
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x483310              # the reset itself; no arguments, RET with no pop
CALLEE = 0x40EB10            # XOR EAX,EAX; RET in this build (the video-mode stub)
CALLEE_RET = CALLEE + 2      # the RET inside it: the interception's landing point
BLOCK_BASE = 0x7BC9D4        # the state block; +0 set by set_7bc9d4, +3 read by get_7bc9d7
HOOK_END = BLOCK_BASE + 0x2C # a generous range around the four stored bytes
RES_OFF, D7_OFF, D8_OFF = 2, 3, 4   # 0x7bc9d6, 0x7bc9d7, 0x7bc9d8 relative to the base
RET_VALUES = (-1, 0, 1, 255)        # first is negative: it fires every mutant on case 0


class Rig:
    """One emulator per case with a patched callee and a write hook on the block."""

    def __init__(self, exe):
        self.exe = str(exe)
        self.trace = []
        self.ret_value = 0
        e = emu.Emu(exe)
        e.mu.hook_add(UC_HOOK_CODE, self._intercept_callee, begin=CALLEE, end=CALLEE)
        e.mu.hook_add(UC_HOOK_MEM_WRITE, self._on_write)
        self.e = e

    def _intercept_callee(self, mu, address, size, user):
        mu.reg_write(UC_X86_REG_EAX, self.ret_value & 0xFFFFFFFF)
        mu.reg_write(UC_X86_REG_EIP, CALLEE_RET)

    def _on_write(self, mu, access, addr, size, value, user):
        if BLOCK_BASE <= addr < HOOK_END:
            self.trace.append((addr, int(value) & 0xFF))

    def run(self, ret_value=0):
        self.ret_value = ret_value
        self.trace = []
        eax = self.e.call(FUNC, limit=10_000)
        return {"trace": tuple(self.trace), "eax": eax}


# ---- the model ----------------------------------------------------------------


def model_case(ret_value, mutation=None):
    """The four ordered stores over the block and the EAX left at the RET."""
    base = BLOCK_BASE + 1 if mutation == "block_base_off_by_one" else BLOCK_BASE
    z = 1 if ret_value == 0 else 0
    if mutation == "zero_test_inverted":
        z = 0 if ret_value == 0 else 1
    trace = []
    if mutation != "d4_write_dropped":
        trace.append((base + 0, 0))                       # byte [0x7bc9d4] = 0
    if mutation != "result_byte_dropped":
        trace.append((base + RES_OFF, z))                 # byte [0x7bc9d6] = SETZ result
    pair = ((base + D8_OFF, 0), (base + D7_OFF, 0))       # +4 then +3, in program order
    if mutation == "trailing_writes_order_swapped":
        pair = tuple(reversed(pair))
    for addr, value in pair:
        trace.append((addr, value))
    eax = 1 if mutation == "call_result_ignored" else ((ret_value & 0xFFFFFF00) | z)
    return tuple(trace), eax


MUTATIONS = (
    "block_base_off_by_one", "d4_write_dropped", "result_byte_dropped",
    "zero_test_inverted", "trailing_writes_order_swapped", "call_result_ignored",
)


def check(rig, seed, count, mutation=None):
    """Run the case values in rotation; return a message on the first
    difference between the run and the model, else None."""
    rig.cases_run = count
    for number in range(count):
        ret_value = RET_VALUES[number % len(RET_VALUES)]
        got = rig.run(ret_value)
        want_trace, want_eax = model_case(ret_value, mutation)
        if got["trace"] != want_trace:
            first = next((k for k, (g, w) in enumerate(zip(got["trace"], want_trace)) if g != w),
                         min(len(got["trace"]), len(want_trace)))
            return (f"case {number} FUN_{FUNC:08x}: trace[{first}] got={got['trace'][first:first+1]} "
                    f"want={want_trace[first:first+1]}")
        if got["eax"] != want_eax:
            return f"case {number} FUN_{FUNC:08x}: eax got={got['eax']:#x} want={want_eax:#x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    data = exe.read_bytes()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()