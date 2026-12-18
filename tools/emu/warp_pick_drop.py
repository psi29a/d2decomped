#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00467000 (warp_pick_drop): whether the cursor's walk drops a warp tile.

    cd tools/emu && .venv/bin/python warp_pick_drop.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x467000 0x4670a0`, 2026-12-17) is: a stdcall
`ret 0x10` with the unit in EAX, the player's screen x in EDX and the
once-per-room flag's address in EDI (the caller `FUN_00467ac0` at 0x467c29
loads `0x7a6aa0`; cursor-units.md "A warp dropped"). The four stack words
are the player's unit, the player's screen y, the cursor's x and the cursor's
y (cursor-units.md:313). The body: a null unit or a type other than 5 answers
0; the select-box hit test `FUN_00463ee0` (unit in ECX, x in EDX, y on the
stack, `ret 4`) runs twice — once for the player's screen point, once for
the cursor — and a 0 answer ends the call; the moving test `FUN_00622d00`
(the player's unit pushed, `ret 4`) must answer nonzero; `get_7a0650`
(`FUN_0044bf30`) must answer nonzero; then the click clock `[0x7a048c]`
(`FUN_0044daa0`) is compared with the warp deadline `[0x7a04c8]`
(`FUN_0044dac0`): under it, the deadline is set 500 ms ahead (`FUN_0044dad0`,
collision.md:531) and the call answers 1 — the warp is dropped; at or over
it, the flag word behind EDI decides — set answers 0 with nothing written,
clear runs the same deadline store and sets the word to 1, also answering 0
(cursor-units.md: the first time since the room change the warp is kept).
Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x467000 0x4670a0 /tmp/d.txt

# gaps-runs: 00467000

The oracle hooks the six helpers as recorders — each logs its address, the
ECX and EDX at the call and the stack words above the return address — and
runs the body as game.exe's own code with the unit type, the flag word and
the six helper answers set per case. Each case checks the ordered events,
EAX, ECX and EDX at the `RET`, the flag word behind EDI, EBX/ESI (the entry
values), EDI (the flag word's address), EBP 0, ESP and EIP == RET_MAGIC.
The flag word and the unit type word live in scratch heap the oracle
allocates; the real `0x7a6aa0` global is left alone. Fixed cases cover the
null unit, a non-tile type, each gate answering 0 in turn, the click clock
under and at or over the deadline, and the flag word set and clear.
Thirty planted bugs are checked: each of the eight helper calls dropped at
its spot, the null-unit and type gates skipped, each gate answer ignored,
the clock comparison inverted, the drop answering 0, the keep flag written
or skipped, the deadline store's value wrong, the two clock reads swapped,
the hit test's EDX or words or the moving test's word zeroed, ECX or EDX
zero at the `RET`, EBX/ESI/EDI/EBP left clobbered and the `RET` off by a
word.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x467000
FLAG_WINDOW = 0x1F4                    # 500 ms, the deadline store's addend
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
CALL_LIMIT = 1000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # ret 0x10 lands ESP on base

# the six helpers in run order: (address, stack words the callee pops,
# stack words above the return address the recorder logs)
CALS_HIT = 0x463EE0                    # select-box hit test (ret 4)
CALS_MOVE = 0x622D00                   # the moving test (ret 4)
CALS_7A0650 = 0x44BF30                 # get_7a0650
CALS_CLOCK = 0x44DAA0                  # reads [0x7a048c], the click clock
CALS_DEADLINE = 0x44DAC0               # reads [0x7a04c8], the warp deadline
CALS_WRITE = 0x44DAD0                  # [0x7a04c8] = ECX
CALLED = ((CALS_HIT, 1, 1), (CALS_MOVE, 1, 1), (CALS_7A0650, 0, 0),
          (CALS_CLOCK, 0, 0), (CALS_DEADLINE, 0, 0), (CALS_WRITE, 0, 0))

# dropped-call claims: the claim names the (address, occurrence) removed
DROPPED = {
    "hit1_dropped": (CALS_HIT, 0),
    "hit2_dropped": (CALS_HIT, 1),
    "move_dropped": (CALS_MOVE, 0),
    "flag7a0650_dropped": (CALS_7A0650, 0),
    "clock_read_dropped": (CALS_CLOCK, 0),
    "deadline_read_dropped": (CALS_DEADLINE, 0),
    "clock_reread_dropped": (CALS_CLOCK, 1),
    "deadline_write_dropped": (CALS_WRITE, 0),
}

CLAIMS = tuple(sorted(DROPPED)) + (
    "null_unit_proceeds",
    "type_check_missing",
    "hit1_ignored",
    "hit2_ignored",
    "move_ignored",
    "flag7a0650_ignored",
    "clock_compare_inverted",
    "drop_returns_zero",
    "keep_flag_not_written",
    "drop_flag_written",
    "write_value_wrong",
    "clock_reads_swapped",
    "hit1_edx_zero",
    "hit2_word_zeroed",
    "move_word_zeroed",
    "ecx_at_ret_zero",
    "edx_at_ret_zero",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
    "esp_off_by_word",
)


def _u32(v):
    return v & 0xFFFFFFFF


class Case:
    """One run: the unit's kind, the four words, the incoming registers and
    the six helper answers."""

    def __init__(self, unit_null, unit_type, hit1, hit2, move, flag_7a0650,
                 now, deadline, flag_in, word1, word2, word3, word4,
                 ecx_in, edx_in, seed):
        self.unit_null = unit_null
        self.unit_type = unit_type
        self.hit1 = hit1
        self.hit2 = hit2
        self.move = move
        self.flag_7a0650 = flag_7a0650
        self.now = _u32(now)
        self.deadline = _u32(deadline)
        self.flag_in = flag_in
        self.word1 = _u32(word1)      # the player's unit
        self.word2 = _u32(word2)      # the player's screen y
        self.word3 = _u32(word3)      # the cursor's x
        self.word4 = _u32(word4)      # the cursor's y
        self.ecx_in = _u32(ecx_in)
        self.edx_in = _u32(edx_in)    # the player's screen x
        self.seed = seed


class World:
    """The scratch words and the recorder events of one run."""

    def __init__(self, machine):
        self.machine = machine
        self.unit_word = machine.alloc(4)
        self.flag_word = machine.alloc(4)
        self.events = []
        self.hit_answers = []
        for addr, nstack, nwords in CALLED:
            machine.hook(addr, self._recorder(addr, nwords), nstack)

    def _recorder(self, addr, nwords):
        def fn(machine):
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            edx = machine.mu.reg_read(UC_X86_REG_EDX)
            words = tuple(machine.arg(i) for i in range(nwords))
            self.events.append((addr, ecx, edx, words))
            if addr == CALS_HIT:
                return self.hit_answers.pop(0)
            if addr == CALS_MOVE:
                return self.move_ans
            if addr == CALS_7A0650:
                return self.flag_7a0650_ans
            if addr == CALS_CLOCK:
                return self.now_ans
            if addr == CALS_DEADLINE:
                return self.deadline_ans
            return 0
        return fn

    def reset(self, case):
        self.events = []
        self.hit_answers = [case.hit1, case.hit2]
        self.move_ans = case.move
        self.flag_7a0650_ans = case.flag_7a0650
        self.now_ans = case.now
        self.deadline_ans = case.deadline
        m = self.machine
        m.w32(self.unit_word, case.unit_type)
        m.w32(self.flag_word, case.flag_in)


def simulate(world, case, claim):
    """What must happen, bent by the claim; the events, the RET registers
    and the flag word."""
    unit = 0 if case.unit_null else world.unit_word
    events = []
    eax = 0
    flag_after = case.flag_in
    wrote = False

    unit_ok = (not case.unit_null) or claim == "null_unit_proceeds"
    type_ok = (case.unit_type == 5) or claim == "type_check_missing"
    if unit_ok and type_ok:
        events.append((CALS_HIT, unit,
                       0 if claim == "hit1_edx_zero" else case.edx_in,
                       (case.word2,)))
        if case.hit1 or claim == "hit1_ignored":
            events.append((CALS_HIT, unit, case.word3,
                           (0 if claim == "hit2_word_zeroed" else case.word4,)))
            if case.hit2 or claim == "hit2_ignored":
                events.append((CALS_MOVE, unit, case.word1,
                               (0 if claim == "move_word_zeroed" else case.word1,)))
                if case.move or claim == "move_ignored":
                    events.append((CALS_7A0650, unit, case.word1, ()))
                    if case.flag_7a0650 or claim == "flag7a0650_ignored":
                        clock = (CALS_CLOCK, unit, case.word1, ())
                        deadline = (CALS_DEADLINE, unit, case.word1, ())
                        if claim == "clock_reads_swapped":
                            events.extend((deadline, clock))
                        else:
                            events.extend((clock, deadline))
                        value = _u32(case.now
                                     + (0x100 if claim == "write_value_wrong"
                                        else FLAG_WINDOW))
                        drop = ((case.now < case.deadline)
                                != (claim == "clock_compare_inverted"))
                        if drop:
                            if claim != "clock_reread_dropped":
                                events.append((CALS_CLOCK, unit, case.word1, ()))
                            if claim != "deadline_write_dropped":
                                events.append((CALS_WRITE, value, case.word1, ()))
                            wrote = True
                            eax = 0 if claim == "drop_returns_zero" else 1
                            flag_after = (1 if claim == "drop_flag_written"
                                          else case.flag_in)
                        elif case.flag_in == 0 or claim == "keep_flag_not_written":
                            if claim != "keep_flag_not_written":
                                if claim != "clock_reread_dropped":
                                    events.append((CALS_CLOCK, unit,
                                                   case.word1, ()))
                                if claim != "deadline_write_dropped":
                                    events.append((CALS_WRITE, value,
                                                   case.word1, ()))
                                wrote = True
                                flag_after = 1
    # ECX and EDX at the RET: the body writes ECX per hit setup and, on the
    # store paths, the deadline value; EDX per the two argument loads.
    if unit_ok and type_ok:
        if case.hit1 or claim == "hit1_ignored":
            if case.hit2 or claim == "hit2_ignored":
                edx = case.word1
            else:
                edx = case.word3
        else:
            edx = case.edx_in
        value = _u32(case.now + (0x100 if claim == "write_value_wrong" else FLAG_WINDOW))
        ecx = value if wrote else unit
    else:
        ecx, edx = case.ecx_in, case.edx_in
    if claim == "ecx_at_ret_zero":
        ecx = 0
    if claim == "edx_at_ret_zero":
        edx = 0
    drop = DROPPED.get(claim)
    if drop is not None:
        addr, occurrence = drop
        seen = 0
        kept = []
        for event in events:
            if event[0] == addr:
                if seen == occurrence:
                    seen += 1
                    continue
                seen += 1
            kept.append(event)
        events = kept
    regs = {
        "ebx": 0 if claim == "ebx_clobbered" else EBX_KEEP,
        "esi": 0 if claim == "esi_clobbered" else ESI_KEEP,
        "edi": 0 if claim == "edi_clobbered" else world.flag_word,
        "ebp": 0xDEADBEEF if claim == "ebp_clobbered" else 0,
        "esp": FINAL_ESP + 4 if claim == "esp_off_by_word" else FINAL_ESP,
    }
    return events, eax, ecx, edx, flag_after, regs


def verify(machine, world, case, claim):
    """Run the real function and compare against the (bent) model."""
    world.reset(case)
    unit = 0 if case.unit_null else world.unit_word
    machine.call(FUNC, case.word1, case.word2, case.word3, case.word4,
                 ecx=case.ecx_in, edx=case.edx_in,
                 regs={"eax": unit, "edi": world.flag_word,
                       "ebx": EBX_KEEP, "esi": ESI_KEEP},
                 limit=CALL_LIMIT)
    mu = machine.mu
    events, eax, ecx, edx, flag_after, regs = simulate(world, case, claim)
    diffs = []
    if world.events != events:
        diffs.append(f"the run gave {describe_events(world.events)}, "
                     f"the model says {describe_events(events)}")
    for name, reg, want in (("EAX", UC_X86_REG_EAX, eax),
                            ("ECX", UC_X86_REG_ECX, ecx),
                            ("EDX", UC_X86_REG_EDX, edx)):
        got = mu.reg_read(reg)
        if got != want:
            diffs.append(f"{name} came back {got:#010x}, want {want:#010x}")
    got_flag = machine.r32(world.flag_word)
    if got_flag != flag_after:
        diffs.append(f"the flag word kept {got_flag:#010x}, want {flag_after:#010x}")
    for name, reg in (("EBX", UC_X86_REG_EBX), ("ESI", UC_X86_REG_ESI),
                      ("EDI", UC_X86_REG_EDI), ("EBP", UC_X86_REG_EBP),
                      ("ESP", UC_X86_REG_ESP)):
        got = mu.reg_read(reg)
        if got != regs[name.lower()]:
            diffs.append(f"{name} came back {got:#010x}, want {regs[name.lower()]:#010x}")
    got_eip = mu.reg_read(UC_X86_REG_EIP)
    if got_eip != emu.RET_MAGIC:
        diffs.append(f"EIP came back {got_eip:#010x}, want {emu.RET_MAGIC:#010x}")
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def describe_events(events):
    parts = []
    for addr, ecx, edx, words in events:
        w = " ".join(f"{v:#x}" for v in words)
        parts.append(f"{addr:08x}(ecx {ecx:#010x}, edx {edx:#010x}"
                     + (f", [{w}]" if w else "") + ")")
    return " -> ".join(parts) if parts else "no calls"


def fixed_cases():
    return [
        Case(True, 5, 1, 1, 1, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 1),
        Case(False, 4, 1, 1, 1, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 2),
        Case(False, 5, 1, 1, 1, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 3),
        Case(False, 5, 0, 1, 1, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 4),
        Case(False, 5, 1, 0, 1, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 5),
        Case(False, 5, 1, 1, 0, 1, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 6),
        Case(False, 5, 1, 1, 1, 0, 0x1000, 0x2000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 7),
        Case(False, 5, 1, 1, 1, 1, 0x2000, 0x1000, 0,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 8),
        Case(False, 5, 1, 1, 1, 1, 0x2000, 0x1000, 1,
             0x11111111, 0x22222222, 0x33333333, 0x44444444,
             0x55555555, 0x66666666, 9),
    ]


def make_case(rng):
    return Case(rng.random() < 0.15, rng.choice((5, 5, rng.randrange(0, 8))),
                rng.randrange(0, 2), rng.randrange(0, 2), rng.randrange(0, 2),
                rng.randrange(0, 2), rng.randrange(0, 0x100000000),
                rng.randrange(0, 0x100000000), rng.randrange(0, 2),
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
                rng.randrange(0, 0x100000000))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            verify(machine, world, case, None)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} warp_pick_drop")

    if not args.mutation_check:
        return

    uncaught = []
    for claim in CLAIMS:
        caught_at = None
        for index, case in enumerate(fixed_cases()):
            try:
                verify(machine, world, case, claim)
            except SystemExit as stop:
                caught_at = f"fixed case {index}: {stop}"
                break
        if caught_at is None:
            uncaught.append(claim)
            print(f"NOT caught {claim}")
        else:
            print(f"caught {claim}: {caught_at}")

    if uncaught:
        raise SystemExit("claims not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()