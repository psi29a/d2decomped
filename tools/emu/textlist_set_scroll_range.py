#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fc5e0 (textlist_set_scroll_range) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python textlist_set_scroll_range.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fc5e0

FUN_004fc5e0 is the kind-4 setter the character-select scrolling path uses
(char-select.md "enabled via FUN_004fc5e0 only when total - visible > 0"): fastcall
with no stack words. A null control runs the line-0x582 internal error and exit(-1);
a control whose kind at +0 is not 4 (the text list, tcpip-menu.md "kind 4") runs
line 0x583 the same way; a valid one loads [control+0x90] — the scrollbar child the
list owns — and tail-jumps to FUN_00507f20 (scrollbar_set_range) with that inner
control in ECX and EDX untouched, so the range value passes straight through. The
tail returns into this function's caller: no stack words are cleaned here.

The oracle hooks the assert helper (line constant in, a fixed site out), the error
report, exit(-1) and the tail target itself; fixed cases cover a plain forward with
a nonzero range, the null control, kind 5 and another wrong kind. Each planted
defect — the null path reporting the kind line, the kind test inverted or dropped,
the child read from +0x8c instead of +0x90, the value not forwarded and a zero exit
code — diverges on them; ESP returns to where the call began and EBX/ESI/EDI are
left as they were. Checks game.exe only: d2d has no D2Win counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FC5E0
ASSERT_HELPER = 0x408090                 # takes the line constant, hands a site back in EAX
REPORT = 0x408A60                        # the internal-error report: site and text
EXIT = 0x681E09                          # exit(-1), does not return in the game
TAIL_TARGET = 0x507F20                   # scrollbar_set_range, thiscall, plain RET
EMPTY_TEXT = 0x6CC837
SITE_MAGIC = 0xD00DFACE                  # what the hooked assert hands back
LINE_NULL, LINE_KIND = 0x582, 0x583
KIND_VALID = 4                           # the text list
CHILD_FIELD = 0x90                       # the scrollbar child the list owns
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CTRL_SIZE = 0x100                        # a kind-4 control block with room for +0x90
INNER_SIZE = 0x60
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xDEADBEEF, 0xFEEDFACE


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def predict(case, mutation=None):
    """(events, the answer or None when exit stopped the run)."""
    kind = case["kind"]
    null = case["null"]
    bad_kind = kind != KIND_VALID
    if null:
        line = LINE_KIND if mutation == "null_line_is_kind" else LINE_NULL
        code = 0 if mutation == "exit_code_zero" else -1 & 0xFFFFFFFF
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    if bad_kind:
        if mutation == "wrong_kind_accepts_all":
            inner = case["_inner"]
            events = [("set_range", inner, case["value"])]
            return events, 1
        line = LINE_KIND
        code = 0 if mutation == "exit_code_zero" else -1 & 0xFFFFFFFF
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    if mutation == "kind_check_inverted":
        # a valid kind now trips the assert path in the bent model
        line = LINE_KIND
        code = -1 & 0xFFFFFFFF
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    inner_off = 0x8C if mutation == "inner_offset_wrong" else CHILD_FIELD
    inner = case["_blocks"][inner_off] if not null else 0
    value = 0 if mutation == "value_not_forwarded" else case["value"]
    return ([("set_range", inner, value)], case["scripted"])


class World:
    """One machine plus the hooked helper's event log; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.bad_tail = False
        self.scripted_answer = 1
        machine.hook(ASSERT_HELPER, self._assert, 1)
        machine.hook(REPORT, self._report, 2)
        machine.hook(EXIT, self._exit, 1)
        machine.hook(TAIL_TARGET, self._set_range, 0)

    def _assert(self, e):
        self.events.append(("assert", e.arg(0) & 0xFFFFFFFF))
        return SITE_MAGIC                 # the site the report will see

    def _report(self, e):
        self.events.append(("report", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return 0                          # stdcall: the caller's ADD ESP would pop two

    def _exit(self, e):
        self.events.append(("exit", e.arg(0) & 0xFFFFFFFF))
        e.mu.emu_stop()
        return 0

    def _set_range(self, e):
        if e.r32(e.mu.reg_read(UC_X86_REG_ESP)) != emu.RET_MAGIC:
            self.bad_tail = True
        self.events.append(("set_range", e.mu.reg_read(UC_X86_REG_ECX),
                            e.mu.reg_read(UC_X86_REG_EDX)))
        return self.scripted_answer       # the stub pops nothing; plain RET shape


def build_blocks(machine, case, seed):
    inner = machine.alloc(INNER_SIZE)
    machine.mu.mem_write(inner, pattern(INNER_SIZE, seed + 2))
    ctrl = machine.alloc(CTRL_SIZE) if not case["null"] else None
    case["_inner"] = inner
    case["_blocks"] = {0x8C: 0, CHILD_FIELD: 0}   # null controls leave both words zero
    if ctrl is not None:
        machine.mu.mem_write(ctrl, pattern(CTRL_SIZE, seed))
        machine.w32(ctrl, case["kind"])
        machine.w32(ctrl + 0x8C, inner - 4)       # a decoy one word below the child
        machine.w32(ctrl + CHILD_FIELD, inner)
        case["_blocks"] = {0x8C: (inner - 4) & 0xFFFFFFFF, CHILD_FIELD: inner}
    case["_ctrl"] = ctrl
    return ctrl


def run_one(machine, world, case):
    world.events.clear()
    world.bad_tail = False
    world.scripted_answer = case["scripted"]
    ctrl = build_blocks(machine, case, case["_seed"])
    machine.call(FUNC, ecx=ctrl if ctrl is not None else 0, edx=case["value"],
                 limit=200, regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    want_events, want_answer = predict(case, case.get("mutation"))
    diffs = []
    if world.bad_tail:
        diffs.append("scrollbar_set_range was entered by CALL, not the tail jump")
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    if world.events and world.events[-1][0] == "exit":
        pass                               # exit stopped the run; EAX/ESP say nothing
    else:
        eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
        if want_answer is None or eax != want_answer:
            diffs.append(f"EAX {eax:#x} != model answer")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != STACK_BASE:
            diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    for name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read({"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
                                   "edi": UC_X86_REG_EDI}[name])
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC and not (world.events and world.events[-1][0] == "exit"):
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("null_line_is_kind", "the null control reports line 0x583 instead of 0x582"),
    ("kind_check_inverted", "a valid kind 4 trips the assert path"),
    ("wrong_kind_accepts_all", "any kind forwards instead of asserting"),
    ("inner_offset_wrong", "the child is read from +0x8c instead of +0x90"),
    ("value_not_forwarded", "the range value goes out as 0 instead of EDX"),
    ("exit_code_zero", "the error path exits with 0 instead of -1"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "plain forward", "kind": KIND_VALID, "null": False, "value": 0x1234, "scripted": 1},
        {"tag": "null control", "kind": KIND_VALID, "null": True, "value": 7, "scripted": 1},
        {"tag": "wrong kind 5", "kind": 5, "null": False, "value": -3 & 0xFFFFFFFF, "scripted": 1},
        {"tag": "wrong kind large", "kind": 0x7FFFFFFF, "null": False, "value": 0, "scripted": 1},
    ]


def random_case(rng):
    null = rng.random() < 0.15
    return {"tag": "random",
            "kind": KIND_VALID if not null and rng.random() < 0.6 else rng.getrandbits(32),
            "null": null,
            "value": rng.choice([rng.getrandbits(32), -rng.randint(1, 9), rng.randint(0, 64)]) & 0xFFFFFFFF,
            "scripted": rng.choice([1, 1, rng.randint(2, 0x100)])}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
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
    cases = list(fixed_cases())
    while len(cases) < args.count:
        cases.append(random_case(rng))

    for case_index, case in enumerate(cases):
        case["_seed"] = 0x1000 * (case_index + 1)
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_004fc5e0 textlist_set_scroll_range")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
            bent["_seed"] = 0x1000 * (case_index + 1)
            try:
                run_one(machine, world, bent)
            except CaseFailure:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")

    if uncaught:
        raise SystemExit(f"mutants not caught: {', '.join(uncaught)}")


if __name__ == "__main__":
    main()