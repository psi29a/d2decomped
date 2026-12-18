#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005009d0 (button_font_label_set) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python button_font_label_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005009d0

FUN_005009d0 sets a kind-6 record's label font, its callback word and its label
text (frontend-menu-table.md: "the label at +0x64", the font picked by height
sits at +0x60; bnet-gateway-label.md calls this hand-off the unlabeled text
setter). Fastcall with the record in ECX, the font id in EDX and two stack words
(RET 8): one word lands at +0x264 and the other, a u16-unit string, is wide-copied
into the label at +0x64 through FUN_005267e0 (wide_copy), which runs for real here.
A record whose kind at +0 is not 6 — a button, per frontend-menu-table.md — runs
the line-0x84 internal error and exit(-1). The wide copy leaves its destination
back in EAX, so a success answers ctrl+0x64; both callers ignore the answer. Fixed
cases cover a label hand-off with a nonzero callback word, an empty string and two
wrong kinds; random cases bend kind, font id, callback word and string length;
each planted defect — any kind accepted, the label copied 4 bytes up, the
callback word taking the text pointer, the terminator left out, the answer zeroed
and the font slot left untouched — diverges on one of them. Checks game.exe only:
d2d has no D2Win counterpart claim here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5009D0
WIDE_COPY = 0x5267E0                   # runs for real: dst ECX, src EDX, plain RET
ASSERT_HELPER = 0x408090               # takes the line constant, hands a site back in EAX
REPORT = 0x408A60                      # the internal-error report: site and text
EXIT = 0x681E09                        # exit(-1), does not return in the game
EMPTY_TEXT = 0x6CC837
SITE_MAGIC = 0xD00DFACE
LINE_KIND = 0x84
KIND_VALID = 6                         # the button record
FONT_FIELD, LABEL_FIELD, CALLBACK_FIELD = 0x60, 0x64, 0x264
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CTRL_SIZE = 0x270                      # room for the callback word at +0x264
EBX_IN, ESI_IN, EDI_IN = 0x0BADC0DE, 0xFEEDFACE, 0x13579BDF


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def encoded(text_units):
    return "".join(chr(u) for u in text_units).encode("utf-16-le") + b"\0\0"


def predict(case, mutation=None):
    """(events, the answer or None when exit stopped the run).

    A success leaves no events — wide_copy runs for real and its writes are read
    back from memory — and answers with wide_copy's destination in EAX.
    """
    if case["kind"] != KIND_VALID:
        if mutation == "wrong_kind_accepts_all":
            return [], case["_ctrl"] + LABEL_FIELD
        line = LINE_KIND
        code = 0 if mutation == "exit_code_zero" else -1 & 0xFFFFFFFF
        return ([("assert", line), ("report", EMPTY_TEXT, SITE_MAGIC), ("exit", code)], None)
    answer = 0 if mutation == "ret_value_zeroed" else case["_ctrl"] + LABEL_FIELD
    return [], answer


def build_blocks(machine, case, seed):
    ctrl = machine.alloc(CTRL_SIZE)
    machine.mu.mem_write(ctrl, pattern(CTRL_SIZE, seed))
    machine.w32(ctrl, case["kind"])
    src = encoded(case["label_units"])
    src_block = machine.alloc(len(src) + 16)
    machine.mu.mem_write(src_block, src)
    case["_src"] = src_block
    case["_ctrl"] = ctrl
    return ctrl


def pat16(off, seed):
    """The two pattern bytes a fresh ctrl block holds at offset off."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in (off, off + 1))


def run_one(machine, world, case):
    world.events.clear()
    ctrl = build_blocks(machine, case, case["_seed"])
    mutation = case.get("mutation")
    label_off = 0x68 if mutation == "label_offset_wrong" else LABEL_FIELD
    old_font = int.from_bytes(machine.read(ctrl + FONT_FIELD, 4), "little")
    machine.call(FUNC, case["_src"], case["callback_word"], ecx=ctrl, edx=case["font_id"],
                 limit=200, regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    want_events, want_answer = predict(case, mutation)
    diffs = []
    if world.events != want_events:
        diffs.append(f"events {world.events} != model {want_events}")
    exit_path = bool(world.events and world.events[-1][0] == "exit")
    if not exit_path:
        eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
        if want_answer is None or eax != (want_answer & 0xFFFFFFFF):
            diffs.append(f"EAX {eax:#x} != model answer")
        got_font = int.from_bytes(machine.read(ctrl + FONT_FIELD, 4), "little")
        want_font = old_font if mutation == "font_slot_untouched" else case["font_id"]
        if got_font != want_font:
            diffs.append(f"+0x60 {got_font:#x} != model {want_font:#x}")
        got_cb = int.from_bytes(machine.read(ctrl + CALLBACK_FIELD, 4), "little")
        want_cb = case["_src"] if mutation == "callback_gets_text_pointer" else case["callback_word"]
        if got_cb != (want_cb & 0xFFFFFFFF):
            diffs.append(f"+0x264 {got_cb:#x} != model {want_cb:#x}")
        src_bytes = encoded(case["label_units"])
        written = len(src_bytes) - (2 if mutation == "terminator_not_copied" else 0)
        if machine.read(ctrl + label_off, written) != src_bytes[:written]:
            diffs.append("the label bytes diverge from the source")
        got_tail = machine.read(ctrl + label_off + written, 2)
        want_tail = pat16(label_off + written, case["_seed"])   # nothing lands past the modelled write
        if got_tail != want_tail:
            diffs.append(f"the words past the write {got_tail!r} != the pattern {want_tail!r}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != STACK_BASE:
            diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    for name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read({"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
                                   "edi": UC_X86_REG_EDI}[name])
        if got != sent:
            diffs.append(f"{name} changed: {got:#x}")
    if not exit_path and machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'} ({case['tag']}): " + "; ".join(diffs))




MUTATIONS = [
    ("wrong_kind_accepts_all", "a kind other than 6 takes the success path"),
    ("label_offset_wrong", "the label lands at +0x68 instead of +0x64"),
    ("callback_gets_text_pointer", "+0x264 takes the text pointer instead of the stack word"),
    ("terminator_not_copied", "the string's NUL pair is not copied"),
    ("ret_value_zeroed", "a success answers 0 instead of the destination in EAX"),
    ("font_slot_untouched", "+0x60 keeps its old value"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "label hand-off", "kind": KIND_VALID, "font_id": 0xA, "callback_word": 0x2A3B4C5D,
         "label_units": [0x47, 0x41, 0x54, 0x45, 0x57, 0x41, 0x59]},
        {"tag": "empty label", "kind": KIND_VALID, "font_id": 3, "callback_word": 0,
         "label_units": []},
        {"tag": "wrong kind 5", "kind": 5, "font_id": 0xA, "callback_word": 0x1234,
         "label_units": [0x41]},
        {"tag": "wrong kind zero", "kind": 0, "font_id": 7, "callback_word": 0xFFFF,
         "label_units": [0x42, 0x43]},
    ]


def random_case(rng):
    length = rng.randint(0, 24)
    units = []
    for _ in range(length):
        pick = rng.random()
        units.append(rng.randint(0x20, 0x7E) if pick < 0.8 else rng.randint(0x100, 0x2FFF))
    return {"tag": "random",
            "kind": KIND_VALID if rng.random() < 0.8 else rng.getrandbits(32),
            "font_id": rng.choice([0xA, rng.randint(0, 0x40)]),
            "callback_word": rng.choice([0, rng.getrandbits(32)]) & 0xFFFFFFFF,
            "label_units": units}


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
    print(f"{len(cases)} cases ok for FUN_005009d0 button_font_label_set")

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


class World:
    """One machine plus the hooked error trio's event log; state cleared per run."""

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


if __name__ == "__main__":
    main()