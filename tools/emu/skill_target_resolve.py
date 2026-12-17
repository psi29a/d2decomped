#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_005da490 (skill_target_resolve): the skill's target, resolved and stored.

    cd tools/emu && .venv/bin/python skill_target_resolve.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x5da490 0x5da538`, 2026-12-17) is: a record
call with two stack words ([ebp+8] and [ebp+0xc], `ret 8`) and the skill
record in EBX, the callee-saved word the callers load. A null record answers
0 at once, without the ESI/EDI pushes. With a record the body walks three
candidate sources, stopping at the first that answers: the unit cast at
`FUN_00553540` (arg0, arg1; skills.md:660 "Its target is FUN_00553540's path
target", skills.md:1884 "the unit cast at"), kept when the reach test
`FUN_00622c40` (arg1, the unit, 0; skills.md:488 "melee reach at swing start
... out of reach returns 0") answers nonzero; the record's own stored target
when its +0x20 word (`skill_get_20`, 0x644500) is other than 6 — `FUN_00552f60`
(ECX arg0, EDX the id, the +0x24 word on the stack) finds it by its id
(skills.md:772), 6 being the no-target sentinel (skills.md, the Charge path
"stores the target type/id, or 6/0 when there is none"); and failing both,
the pick `FUN_0056bd10` (ECX arg0, EDX arg1, stack 0, 0, the radius from
`FUN_0056e510` (arg1; skills.md:598 "the weapon's range + 4"), 0x20003, -1,
0; skills.md:470 "the target (or one found by FUN_0056bd10, flags 0x20003)")
with the unit the pick answers. A found unit is stored: `skill_set_20`
(0x6445e0) takes [unit] into +0x20 and `skill_set_24` (0x644620) takes
[unit+0xc] into +0x24, and the unit is the answer; with none found, +0x20
is set to 6 and the answer is 0. The callers: FUN_005da7e0 (0x5da81a) reaches
the call on the Leap Attack take-off flag 0x100 after FUN_005da120's take-off
path answers nonzero (skills.md:653), EBX carrying FUN_006439f0's result;
FUN_005da660 (0x5da6ab, the strike, skills.md:653) calls after
FUN_006439f0 (ECX the unit) answers nonzero. Re-check with

    "$GHIDRA_INSTALL_DIR/support/analyzeHeadless" tools/ghidra/project \
        D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x5da490 0x5da538 /tmp/d.txt

# gaps-runs: 005da490

The oracle hooks the five helpers as recorders — each logs its address, the
ECX and EDX at the call and the stack words above the return address — and
runs the body as game.exe's own code with the record words and the three
candidate answers set per case. The four record accessors (0x644500,
0x644530, 0x6445e0, 0x644620) run as the game's own code against a scratch
record block, so the final +0x20/+0x24 words are the observable end state;
the candidate units are scratch blocks carrying sentinel words at +0 and
+0xc, the words the success stores read. Each case checks the ordered events,
EAX, ECX and EDX at the `RET` (ECX the last store's value — 6 on the fallback
— EDX per path: the incoming EDX on the cast-at path, the id on the by-id
path, arg1 on the pick path and the fallback), the record block's +0x20/+0x24,
EBX (the record), ESI/EDI (the entry values), EBP 0, ESP and EIP ==
RET_MAGIC. Fixed cases cover the null record, a cast-at unit kept through
the reach test, a unit found by its id, a unit from the pick (with and
without a by-id miss before it), the fallback with the id stored and without
it, a cast-at answer the model reads as null, and a reach failure into the
pick path. Thirty-seven planted bugs are checked: the null-record gate
skipped, each of the five helper calls dropped at its spot, the cast-at words
swapped, the cast-at answer zeroed, the reach words swapped, the reach answer
ignored, the +0x20 gate inverted, the by-id EDX zeroed, the by-id answer
zeroed, the radius ECX zeroed, the radius EDX stale, the pick flags wrong,
the pick radius zeroed, the pick EDX zeroed, the pick answer zeroed or
ignored, the fallback write skipped, of the wrong value, writing +0x24 or
answering arg1, the two success stores skipped or of the wrong value, ECX
zero or stale at the `RET`, EDX zero or stale at the `RET`, EBX/ESI/EDI/EBP
left clobbered and the `RET` off by a word.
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
FUNC = 0x5DA490
CALL_LIMIT = 1000
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000   # ret 8 lands ESP on base
NO_TARGET = 6                     # the +0x20 sentinel: no target id stored
PICK_FLAGS = 0x20003              # skills.md:470/609, the melee pick flags

# the five helpers in run order: (address, stack words the callee pops)
CALS_CAST_AT = 0x553540           # (arg0, arg1) -> the unit cast at, or 0
CALS_REACH = 0x622C40             # (arg1, unit, 0) -> in reach
CALS_BY_ID = 0x552F60             # ECX arg0, EDX the id, stack (param4) -> unit or 0
CALS_RADIUS = 0x56E510            # ECX arg1 -> the radius
CALS_PICK = 0x56BD10              # ECX arg0, EDX arg1, six words -> unit or 0
CALLED = ((CALS_CAST_AT, 2), (CALS_REACH, 3), (CALS_BY_ID, 1),
          (CALS_RADIUS, 0), (CALS_PICK, 6))

CLAIMS = (
    "by_id_answer_zeroed",
    "by_id_dropped",
    "by_id_edx_zero",
    "cast_at_answer_zeroed",
    "cast_at_dropped",
    "cast_at_words_swapped",
    "ebx_clobbered",
    "ebp_clobbered",
    "ecx_stale_at_ret",
    "ecx_zero_at_ret",
    "edi_clobbered",
    "edx_stale_at_ret",
    "edx_zero_at_ret",
    "esi_clobbered",
    "esp_off_by_word",
    "fallback_returns_arg1",
    "fallback_set24_written",
    "fallback_value_wrong",
    "fallback_write_skipped",
    "null_record_proceeds",
    "param3_gate_inverted",
    "pick_answer_zeroed",
    "pick_dropped",
    "pick_edx_zero",
    "pick_flags_wrong",
    "pick_ignored",
    "pick_radius_zeroed",
    "radius_dropped",
    "radius_ecx_zero",
    "radius_edx_stale",
    "reach_dropped",
    "reach_ignored",
    "reach_words_wrong",
    "set20_skipped",
    "set20_value_wrong",
    "set24_skipped",
    "set24_value_wrong",
)


def _u32(v):
    return v & 0xFFFFFFFF


class Case:
    """One run: the two words, the record's two words, the three candidate
    answers, the sentinel words of the candidate units, the incoming
    registers."""

    def __init__(self, record_null, arg0, arg1, param3, param4,
                 ca_null, reach, by_null, radius, pk_null,
                 ca_w0, ca_wc, by_w0, by_wc, pk_w0, pk_wc,
                 ecx_in, edx_in, esi_in, edi_in, seed):
        self.record_null = record_null
        self.arg0 = _u32(arg0)
        self.arg1 = _u32(arg1)
        self.param3 = _u32(param3)    # the record's +0x20 word at entry
        self.param4 = _u32(param4)    # the record's +0x24 word at entry
        self.ca_null = ca_null        # FUN_00553540 answers 0
        self.reach = reach            # FUN_00622c40's answer
        self.by_null = by_null        # FUN_00552f60 answers 0
        self.radius = _u32(radius)    # FUN_0056e510's answer
        self.pk_null = pk_null        # FUN_0056bd10 answers 0
        self.ca_w0 = _u32(ca_w0)      # the cast-at unit's +0 word
        self.ca_wc = _u32(ca_wc)      # the cast-at unit's +0xc word
        self.by_w0 = _u32(by_w0)
        self.by_wc = _u32(by_wc)
        self.pk_w0 = _u32(pk_w0)
        self.pk_wc = _u32(pk_wc)
        self.ecx_in = _u32(ecx_in)
        self.edx_in = _u32(edx_in)
        self.esi_in = _u32(esi_in)
        self.edi_in = _u32(edi_in)
        self.seed = seed


class World:
    """The scratch record, the three scratch units and the recorder events
    of one run."""

    def __init__(self, machine):
        self.machine = machine
        self.record = machine.alloc(0x28)
        self.ca_unit = machine.alloc(0x10)
        self.by_unit = machine.alloc(0x10)
        self.pk_unit = machine.alloc(0x10)
        self.events = []
        self.case = None
        for addr, nstack in CALLED:
            machine.hook(addr, self._recorder(addr, nstack), nstack)

    def _recorder(self, addr, nstack):
        def fn(machine):
            ecx = machine.mu.reg_read(UC_X86_REG_ECX)
            edx = machine.mu.reg_read(UC_X86_REG_EDX)
            words = tuple(machine.arg(i) for i in range(nstack))
            self.events.append((addr, ecx, edx, words))
            case = self.case
            if addr == CALS_CAST_AT:
                return 0 if case.ca_null else self.ca_unit
            if addr == CALS_REACH:
                return case.reach
            if addr == CALS_BY_ID:
                return 0 if case.by_null else self.by_unit
            if addr == CALS_RADIUS:
                return case.radius
            return 0 if case.pk_null else self.pk_unit
        return fn

    def reset(self, case):
        self.case = case
        self.events = []
        m = self.machine
        m.w32(self.record + 0x20, case.param3)
        m.w32(self.record + 0x24, case.param4)
        for base, w0, wc in ((self.ca_unit, case.ca_w0, case.ca_wc),
                             (self.by_unit, case.by_w0, case.by_wc),
                             (self.pk_unit, case.pk_w0, case.pk_wc)):
            m.w32(base, w0)
            m.w32(base + 0xC, wc)


def simulate(world, case, claim):
    """What must happen, bent by the claim; the events, the RET registers
    and the record's two words."""
    events = []
    p3, p4 = case.param3, case.param4
    edx_now = case.edx_in        # EDX as the by-id call leaves it
    eax = 0
    ecx = case.ecx_in
    edx = case.edx_in
    want20, want24 = p3, p4
    unit = 0
    found = False
    via = ""

    proceed = (not case.record_null) or claim == "null_record_proceeds"
    if proceed:
        # the unit cast at, kept through the reach test
        ca = 0 if case.ca_null else world.ca_unit
        if claim == "cast_at_answer_zeroed":
            ca = 0
        if claim != "cast_at_dropped":
            words = ((case.arg1, case.arg0) if claim == "cast_at_words_swapped"
                     else (case.arg0, case.arg1))
            events.append((CALS_CAST_AT, case.ecx_in, case.edx_in, words))
        if ca != 0:
            if claim != "reach_dropped":
                words = ((ca, case.arg0, 0) if claim == "reach_words_wrong"
                         else (case.arg1, ca, 0))
                events.append((CALS_REACH, case.ecx_in, case.edx_in, words))
            if case.reach or claim == "reach_ignored":
                found, via, unit = True, "ca", ca
        # the record's stored target, found by its id
        if not found:
            gate = p3 != NO_TARGET
            if claim == "param3_gate_inverted":
                gate = not gate
            if gate:
                if claim != "by_id_dropped":
                    by_edx = 0 if claim == "by_id_edx_zero" else p3
                    events.append((CALS_BY_ID, case.arg0, by_edx, (p4,)))
                edx_now = p3
                by = 0 if case.by_null else world.by_unit
                if claim == "by_id_answer_zeroed":
                    by = 0
                if by != 0:
                    found, via, unit = True, "by", by
            # the radius and the pick
            if not found:
                if claim != "radius_dropped":
                    r_ecx = 0 if claim == "radius_ecx_zero" else case.arg1
                    r_edx = case.edx_in if claim == "radius_edx_stale" else edx_now
                    events.append((CALS_RADIUS, r_ecx, r_edx, ()))
                rad = 0 if claim == "pick_radius_zeroed" else case.radius
                if claim != "pick_dropped":
                    flags = 0x20002 if claim == "pick_flags_wrong" else PICK_FLAGS
                    pk_edx = 0 if claim == "pick_edx_zero" else case.arg1
                    events.append((CALS_PICK, case.arg0, pk_edx,
                                   (0, 0, rad, flags, 0xFFFFFFFF, 0)))
                pk = 0 if case.pk_null else world.pk_unit
                if claim == "pick_answer_zeroed":
                    pk = 0
                if pk or claim == "pick_ignored":
                    found, via = True, "pick"
                    unit = pk if pk else world.pk_unit

    if found:
        units = {world.ca_unit: (case.ca_w0, case.ca_wc),
                 world.by_unit: (case.by_w0, case.by_wc),
                 world.pk_unit: (case.pk_w0, case.pk_wc)}
        w0, wc = units[unit]
        want20 = case.param3 if claim in ("set20_skipped", "set20_value_wrong") else w0
        want24 = case.param4 if claim in ("set24_skipped", "set24_value_wrong") else wc
        eax = unit
        ecx = wc                  # skill_set_24 loads ECX with the stored word
        if claim == "ecx_zero_at_ret":
            ecx = 0
        if claim == "ecx_stale_at_ret":
            ecx = case.ecx_in
        if via == "by":
            edx = p3              # MOV EDX,EDI at 0x5da4d8, preserved since
        elif via == "pick":
            edx = case.arg1       # MOV EDX,ESI at 0x5da500, preserved since
        if claim == "edx_zero_at_ret":
            edx = 0
        if claim == "edx_stale_at_ret":
            edx = case.edx_in
    elif proceed:
        # the fallback: +0x20 = 6, the answer 0
        want20 = case.param3 if claim == "fallback_write_skipped" else NO_TARGET
        if claim == "fallback_value_wrong":
            want20 = 0
        want24 = 0 if claim == "fallback_set24_written" else p4
        eax = case.arg1 if claim == "fallback_returns_arg1" else 0
        ecx = NO_TARGET           # skill_set_20 loads ECX with 6
        edx = case.arg1
    regs = {
        "ebx": 0 if claim == "ebx_clobbered" else (0 if case.record_null else world.record),
        "esi": 0 if claim == "esi_clobbered" else case.esi_in,
        "edi": 0 if claim == "edi_clobbered" else case.edi_in,
        "ebp": 0xDEADBEEF if claim == "ebp_clobbered" else 0,
        "esp": FINAL_ESP + 4 if claim == "esp_off_by_word" else FINAL_ESP,
    }
    return events, eax, ecx, edx, (want20, want24), regs


def verify(machine, world, case, claim):
    """Run the real function and compare against the (bent) model."""
    world.reset(case)
    record = 0 if case.record_null else world.record
    machine.call(FUNC, case.arg0, case.arg1,
                 ecx=case.ecx_in, edx=case.edx_in,
                 regs={"ebx": record, "esi": case.esi_in, "edi": case.edi_in},
                 limit=CALL_LIMIT)
    mu = machine.mu
    events, eax, ecx, edx, (want20, want24), regs = simulate(world, case, claim)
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
    got20 = machine.r32(world.record + 0x20)
    got24 = machine.r32(world.record + 0x24)
    if (got20, got24) != (want20, want24):
        diffs.append(f"the record words came back +0x20 {got20:#010x} "
                     f"+0x24 {got24:#010x}, want {want20:#010x} {want24:#010x}")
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
        # the null record: the early 0
        Case(True, 0x11110000, 0x22220000, 1, 2,
             False, 1, False, 0x510, False,
             0x0A000001, 0x0A000002, 0x0B000001, 0x0B000002, 0x0C000001, 0x0C000002,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 1),
        # the cast-at unit kept through the reach test
        Case(False, 0x11110000, 0x22220000, 6, 7,
             False, 1, False, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 2),
        # a unit found by its id (+0x20 other than 6)
        Case(False, 0x11110000, 0x22220000, 7, 9,
             True, 1, False, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 3),
        # a unit from the pick, +0x20 the sentinel 6
        Case(False, 0x11110000, 0x22220000, 6, 8,
             True, 1, False, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 4),
        # the fallback: reach 0, the by-id miss, the pick miss
        Case(False, 0x11110000, 0x22220000, 3, 5,
             False, 0, True, 0x510, True,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 5),
        # a cast-at answer the model reads as null
        Case(False, 0x11110000, 0x22220000, 2, 4,
             False, 1, False, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 6),
        # the pick after a by-id miss (EDX carries the id into the radius call)
        Case(False, 0x11110000, 0x22220000, 3, 9,
             True, 1, True, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 7),
        # the fallback without a by-id call (+0x20 already 6)
        Case(False, 0x11110000, 0x22220000, 6, 11,
             False, 0, False, 0x510, True,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 8),
        # the reach failure into the pick path
        Case(False, 0x11110000, 0x22220000, 6, 13,
             False, 0, False, 0x510, False,
             0xCA000001, 0xCA00000C, 0xB1000001, 0xB100000C, 0xC1000001, 0xC100000C,
             0x55555555, 0x66666666, 0xE51E51E5, 0xE61E61E6, 9),
    ]


def make_case(rng):
    return Case(rng.random() < 0.12,
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
                rng.choice((6, 6, rng.randrange(0, 64))),
                rng.randrange(1, 0x100000000),
                rng.random() < 0.4, rng.randrange(0, 2), rng.random() < 0.4,
                rng.randrange(1, 0x100000000), rng.random() < 0.4,
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
                rng.randrange(1, 0x100000000), rng.randrange(1, 0x100000000),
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} skill_target_resolve")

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