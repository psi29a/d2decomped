# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0052e6d0 (table_next_free_key) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python table_next_free_key.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e6d0

FUN_0052e6d0 takes a table record in ECX and hands back the next key for it.
The record carries a counter at +0x48, a check flag at +0x4c and a word at
+0x44. Each pass adds 1 to the counter; when it wraps to 0 the flag is set
to 1 and the counter goes up again. While the flag is nonzero the pass asks
FUN_0052e650 (the table's key lookup, `ret 8`: ECX the record, on the stack
the counter and &record+0x44) whether the candidate key is taken — a nonzero
answer loops to the next candidate, a 0 answer stops. The counter comes back
in EAX; with the flag 0 the pass returns the bumped counter without any
lookup. The four callers FUN_005308c0, FUN_005308f0, FUN_00530930 and
FUN_00530bf0 store the result and then insert the record through
FUN_00530820 (net-join.md), so the answer is a fresh key for the table.

## The oracle

FUN_0052e650 is hooked (`ret 8`, nstack 2): its handler answers from a fixed
script of results (the last entry 0 so the real pass stops) and records each
(key, word-at-pointer) pair. Each case builds a record in guest memory —
counter, flag and word preset — calls the entry and compares the returned
counter, the record's three dwords afterwards, the call trace against the
model, the kept EDX/EBX/ESI/EDI sentinels, EIP and the stack pointer. Fixed
cases cover the flag-0 fast path, single and chained lookups, the counter
wrap from 0xFFFFFFFF with and without the flag preset, and the last
pre-wrap value. Mutants `no_wrap_flag`, `wrap_skips_increment`,
`no_increment`, `zero_result_keeps_going`, `flag_zero_calls_anyway`,
`word_not_passed` and `return_not_counter` plant model faults; each is
caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52E6D0
LOOKUP = 0x52E650          # ret 8: ECX record, stack (key, &rec+0x44)
OFF_WORD = 0x44
OFF_KEY = 0x48
OFF_FLAG = 0x4C
REC_SIZE = 0x60
CALL_LIMIT = 4000
WORD0 = 0x12345678
EDX_KEEP = 0xED5ED5ED
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED
# (counter0, flag0, script): the script's last entry is 0 so the real pass stops.
FIXED = ((5, 0, []), (5, 1, [0]), (5, 1, [7, 0]), (0xFFFFFFFF, 0, [0]),
         (0xFFFFFFFF, 1, [1, 0]), (0, 1, [2, 3, 0]), (0xFFFFFFFE, 0, []),
         (0xFFFFFFFF, 1, [4, 5, 6, 0]))


class CaseFailure(Exception):
    pass


class Rig:
    def __init__(self, machine):
        self.m = machine
        self.script = []
        self.trace = []
        self.rec = 0

    def install(self):
        def lookup(e):
            key = e.arg(0)
            word = self.m.r32(e.arg(1))
            self.trace.append((key, word))
            if len(self.trace) > len(self.script):
                raise CaseFailure(f"script exhausted after {len(self.script)} answers")
            return self.script[len(self.trace) - 1]

        self.m.hook(LOOKUP, lookup, 2)

    def setup(self, counter0, flag0, script):
        m = self.m
        self.script = list(script)
        self.trace = []
        self.rec = m.alloc(REC_SIZE)
        m.w32(self.rec + OFF_WORD, WORD0)
        m.w32(self.rec + OFF_KEY, counter0 & 0xFFFFFFFF)
        m.w32(self.rec + OFF_FLAG, flag0)


def model(counter0, flag0, script, claim=None):
    """The (final counter, final flag, trace) the entry must leave; a claim plants a fault."""
    counter = counter0 & 0xFFFFFFFF
    flag = flag0
    trace = []
    calls = 0
    cap = 16
    while cap > 0:
        cap -= 1
        if claim != "no_increment":
            counter = (counter + 1) & 0xFFFFFFFF
        if counter == 0:
            if claim != "no_wrap_flag":
                flag = 1
            if claim == "wrap_skips_increment":
                counter = 0                      # the jump lands on the flag check
            else:
                counter = (counter + 1) & 0xFFFFFFFF
        if flag == 0 and claim != "flag_zero_calls_anyway":
            break
        word = 0 if claim == "word_not_passed" else WORD0
        trace.append((counter, word))
        result = script[len(trace) - 1] if len(trace) <= len(script) else 1
        calls += 1
        if result == 0 and claim != "zero_result_keeps_going":
            break
    if claim == "return_not_counter":
        counter = 0
    return counter, flag, trace


def verify(machine, rig, case, claim=None):
    counter0, flag0, script = case
    rig.setup(counter0, flag0, script)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # no stack arguments
    got = machine.call(FUNC, ecx=rig.rec, limit=CALL_LIMIT,
                       regs={"edx": EDX_KEEP, "ebx": EBX_KEEP,
                             "esi": ESI_KEEP, "edi": EDI_KEEP})
    got &= 0xFFFFFFFF
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"eip=0x{machine.mu.reg_read(UC_X86_REG_EIP):08x} want RET_MAGIC")
    want_counter, want_flag, want_trace = model(counter0, flag0, script, claim)
    if got != want_counter:
        raise CaseFailure(f"eax=0x{got:08x} want 0x{want_counter:08x} (case {case})")
    if machine.mu.reg_read(UC_X86_REG_ESP) != entry_sp + 4:
        raise CaseFailure("stack pointer moved")
    if machine.r32(rig.rec + OFF_KEY) != want_counter:
        raise CaseFailure(f"+0x48 holds 0x{machine.r32(rig.rec + OFF_KEY):08x} want 0x{want_counter:08x}")
    if machine.r32(rig.rec + OFF_FLAG) != want_flag:
        raise CaseFailure(f"+0x4c holds {machine.r32(rig.rec + OFF_FLAG)} want {want_flag}")
    if machine.r32(rig.rec + OFF_WORD) != WORD0:
        raise CaseFailure(f"+0x44 moved to 0x{machine.r32(rig.rec + OFF_WORD):08x}")
    if rig.trace != want_trace:
        raise CaseFailure(f"trace {rig.trace} want {want_trace}")
    for reg, keep in ((UC_X86_REG_EDX, EDX_KEEP), (UC_X86_REG_EBX, EBX_KEEP),
                      (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        if machine.mu.reg_read(reg) != keep:
            raise CaseFailure(f"reg 0x{reg:x} clobbered: 0x{machine.mu.reg_read(reg):08x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261247)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        if made < len(FIXED):
            case = FIXED[made]
        else:
            rng = random.Random(seed + made)
            counter0 = rng.choice((rng.randrange(1 << 32), 0, 0xFFFFFFFF, 0xFFFFFFFE))
            flag0 = rng.randrange(2)
            depth = rng.randrange(4)
            script = [rng.randrange(1, 9) for _ in range(depth)] + [0]
            case = (counter0, flag0, script)
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({case}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0052e6d0 table_next_free_key")

    if args.mutation_check:
        claims = ("no_wrap_flag", "wrap_skips_increment", "no_increment",
                  "zero_result_keeps_going", "flag_zero_calls_anyway",
                  "word_not_passed", "return_not_counter")
        for claim in claims:
            caught = False
            for case in FIXED:
                try:
                    verify(machine, rig, case, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0052e6d0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()