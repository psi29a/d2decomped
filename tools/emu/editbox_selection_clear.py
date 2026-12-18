#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004fdcc0 (editbox_selection_clear) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python editbox_selection_clear.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004fdcc0

FUN_004fdcc0 is the "a different control takes the focus" side of focus_control_set
(unnamed-frontier.md): fastcall with the losing control in ECX and no stack words.
A null control runs the line-0x1a4 internal error (assert helper, report against
the empty file string, exit(-1)); a control whose kind at +0 is not 1 — the edit
box, ui-editbox.md — runs line 0x1a6 through the same shared tail; a valid one
writes -1 over the selection anchor at +0x54 and 0 over its partner at +0x58, the
pair editbox_has_selection reads (its -1 or equal-to-+0x58 answer marks "no
selection"). The oracle hooks the assert helper (line constant in, a fixed site
out), the error report and exit(-1); fixed cases cover a dirty pair being cleared,
the null control, kind 5 and another wrong kind; each planted defect — the null
path reporting the kind line, the kind test inverted or dropped, the anchor value
wrong, the two words swapped, the partner word left alone and a zero exit code —
diverges on one of them. Checks game.exe only: d2d has no D2Win counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FDCC0
ASSERT_HELPER = 0x408090                 # takes the line constant, hands a site back in EAX
REPORT = 0x408A60                        # the internal-error report: site and text
EXIT = 0x681E09                          # exit(-1), does not return in the game
EMPTY_TEXT = 0x6CC837
SITE_MAGIC = 0xD00DFACE                  # what the hooked assert hands back
LINE_NULL, LINE_KIND = 0x1A4, 0x1A6
KIND_VALID = 1                           # the edit box
ANCHOR_FIELD, PARTNER_FIELD = 0x54, 0x58
ANCHOR_NONE = 0xFFFFFFFF                 # the -1 that marks "no anchor"
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CTRL_SIZE = 0x70                         # a kind-1 control block with room for +0x58
EAX_IN, EBX_IN, ESI_IN, EDI_IN = 0x13579BDF, 0x0BADC0DE, 0xDEADBEEF, 0xFEEDFACE


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


M32 = 0xFFFFFFFF


def predict(case, mutation=None):
    """(events, the pair expected in +0x54/+0x58 or None when exit stopped the run)."""
    null = case["null"]
    if null:
        line = LINE_KIND if mutation == "null_line_is_kind" else LINE_NULL
        code = 0 if mutation == "exit_code_zero" else -1 & M32
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    if case["kind"] != KIND_VALID:
        if mutation == "wrong_kind_accepts_all":
            return [], (ANCHOR_NONE, 0)
        line = LINE_KIND
        code = 0 if mutation == "exit_code_zero" else -1 & M32
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    if mutation == "kind_check_inverted":
        # a valid kind now trips the assert path in the bent model
        return ([("assert", LINE_KIND), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", -1 & M32)], None)
    anchor, partner = ANCHOR_NONE, 0
    if mutation == "anchor_value_zero":
        anchor = 0
    elif mutation == "pair_swapped":
        anchor, partner = case["partner_before"] & M32, ANCHOR_NONE
    elif mutation == "partner_untouched":
        partner = case["partner_before"] & M32
    return [], (anchor, partner)


class World:
    """One machine plus the hooked helper's event log; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(ASSERT_HELPER, self._assert, 1)
        machine.hook(REPORT, self._report, 2)
        machine.hook(EXIT, self._exit, 1)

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


def build_blocks(machine, case, seed):
    ctrl = None if case["null"] else machine.alloc(CTRL_SIZE)
    if ctrl is not None:
        machine.mu.mem_write(ctrl, pattern(CTRL_SIZE, seed))
        machine.w32(ctrl, case["kind"])
        machine.w32(ctrl + ANCHOR_FIELD, case["anchor_before"])
        machine.w32(ctrl + PARTNER_FIELD, case["partner_before"])
    case["_ctrl"] = ctrl
    return ctrl


def words(machine, ctrl):
    return (machine.r32(ctrl + ANCHOR_FIELD), machine.r32(ctrl + PARTNER_FIELD))


def run_one(machine, world, case):
    world.events.clear()
    ctrl = build_blocks(machine, case, case["_seed"])
    machine.call(FUNC, ecx=ctrl if ctrl is not None else 0,
                 limit=200, regs={"eax": EAX_IN, "ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    want_events, want_pair = predict(case, case.get("mutation"))
    diffs = []
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    exit_path = bool(world.events and world.events[-1][0] == "exit")
    if not exit_path and ctrl is not None and want_pair is not None \
            and words(machine, ctrl) != tuple(want_pair):
        diffs.append(f"the pair {words(machine, ctrl)} != model {(tuple(want_pair))}")
    if not exit_path and machine.mu.reg_read(UC_X86_REG_EAX) != EAX_IN:
        diffs.append("eax changed")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if not exit_path and esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    for name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read({"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
                                   "edi": UC_X86_REG_EDI}[name])
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if not exit_path and machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("null_line_is_kind", "the null control reports line 0x1a6 instead of 0x1a4"),
    ("kind_check_inverted", "a valid kind 1 trips the assert path"),
    ("wrong_kind_accepts_all", "any kind clears instead of asserting"),
    ("anchor_value_zero", "the anchor word gets 0 instead of -1"),
    ("pair_swapped", "the two words take each other's values"),
    ("partner_untouched", "+0x58 keeps its old value"),
    ("exit_code_zero", "the assert path exits with 0 instead of -1"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "dirty pair cleared", "kind": KIND_VALID, "null": False,
         "anchor_before": 0x1234, "partner_before": 0x5678},
        {"tag": "already clear", "kind": KIND_VALID, "null": False,
         "anchor_before": ANCHOR_NONE, "partner_before": 0},
        {"tag": "null control", "kind": KIND_VALID, "null": True,
         "anchor_before": 7, "partner_before": 9},
        {"tag": "wrong kind 5", "kind": 5, "null": False,
         "anchor_before": 0x1234, "partner_before": 0x5678},
        {"tag": "wrong kind zero", "kind": 0, "null": False,
         "anchor_before": -1 & 0xFFFFFFFF, "partner_before": 1},
    ]


def random_case(rng):
    null = rng.random() < 0.15
    return {"tag": "random",
            "kind": KIND_VALID if not null and rng.random() < 0.6 else rng.getrandbits(32),
            "null": null,
            "anchor_before": rng.choice([rng.getrandbits(32), -rng.randint(1, 9), 0]) & 0xFFFFFFFF,
            "partner_before": rng.choice([rng.getrandbits(32), rng.randint(0, 64)]) & 0xFFFFFFFF}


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
    print(f"{len(cases)} cases ok for FUN_004fdcc0 editbox_selection_clear")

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