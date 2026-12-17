# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00523480 (loader_slot_file_load) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python loader_slot_file_load.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00523480

FUN_00523480 loads one named file through Storm. EAX the size word, ECX the file name, plain
RET. It stores 0x400 into the size word, calls SFileLoadFile (`FUN_0041b650`, `RET 0x14`,
arguments name, buffer-out pointer, size word, 1, 0), then walks the shared tail loader-slot-
strings.md "The three slots" describes: a zero buffer-out or a zero size word answers 0 with
nothing else called; otherwise the terminator helper `FUN_005232b0` runs on the size word's
current value in EDI (bare RET), and a nonzero answer keeps the loaded buffer (the function
returns it), while a zero answer frees the buffer through `FUN_00416710` (`RET 4`, the free
helper) and returns 0. The free helper's answer is ignored. The 0x400 prefill stays in the
size word on the failure paths unless the load callee overwrote it. Caller: FUN_005234d0
(loader_slot_strings) at 0x523529; XrefsTo 2026-12-17.

The three callees are hooked, so this test supplies the load's side effects (the buffer-out
word and an optional size-word rewrite), the terminator's answer and the free helper's answer.
Observations are the returned EAX, the ordered hook log with each argument, the size word after
the call and the kept registers EBX/ESI/EDI. Fixed cases cover the keep path, the drop path, a
zero buffer-out, a zeroed size word, a shrunk size word with the terminator on the updated
value, both zero at once and a free helper answering 0; each planted defect diverges on at
least one of them.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_EIP,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x523480
LOAD = 0x41B650             # SFileLoadFile(name, buffer-out, size word, 1, 0): RET 0x14
TERM = 0x5232B0             # the terminator helper, EDI the size word's value: bare RET
FREE = 0x416710             # the free helper (buffer): RET 4
SIZE_PREFILL = 0x400
LIMIT = 2000
EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


class Rig:
    """Runs one scripted case against the three hooked callees."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.spec = None
        machine.hook(LOAD, self.on_load, 5)
        machine.hook(TERM, self.on_term, 0)
        machine.hook(FREE, self.on_free, 1)

    def on_load(self, e):
        self.machine.w32(e.arg(1), self.spec["buffer"] & 0xFFFFFFFF)
        if self.spec["size_after"] is not None:
            self.machine.w32(e.arg(2), self.spec["size_after"] & 0xFFFFFFFF)
        self.log.append(("load", e.arg(0) & 0xFFFFFFFF, e.arg(2) & 0xFFFFFFFF,
                         e.arg(3) & 0xFFFFFFFF, e.arg(4) & 0xFFFFFFFF))
        return 1

    def on_term(self, e):
        self.log.append(("term", e.mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF))
        return self.spec["term_answer"] & 0xFFFFFFFF

    def on_free(self, e):
        self.log.append(("free", e.arg(0) & 0xFFFFFFFF))
        return self.spec["free_answer"] & 0xFFFFFFFF


def build(machine, spec):
    """Script one case: a size word and a name string."""
    size_word = machine.alloc(4)
    machine.w32(size_word, 0)
    name = machine.put(b"data\\global\\slot\\file.wav")
    return {"size_word": size_word, "name": name,
            "buffer": spec["buffer"] & 0xFFFFFFFF,
            "size_after": spec["size_after"],
            "term_answer": spec["term_answer"] & 0xFFFFFFFF,
            "free_answer": spec["free_answer"] & 0xFFFFFFFF}


def predict(case, mutation):
    """What a model of this function produces for one case; `mutation` bends the logic and must
    diverge on some fixed case. Returns (eax, log, size_word_after)."""
    log = [("load", case["name"], case["size_word"], 1, 0)]
    size_after = case["size_after"]
    word = SIZE_PREFILL if size_after is None else size_after
    if mutation == "size_not_prefilled":
        word = case["size_after"] if case["size_after"] is not None else 0
    buffer = case["buffer"]
    if buffer == 0 and mutation != "zero_buffer_still_terms":
        return (0, log, word)
    if word == 0 and mutation != "zero_size_still_terms":
        return (0, log, word)
    term_arg = SIZE_PREFILL if mutation == "term_arg_is_400" else word
    if mutation in ("zero_buffer_still_terms", "zero_size_still_terms") and (buffer == 0 or word == 0):
        term_arg = word
    log.append(("term", term_arg))
    keep = case["term_answer"] != 0
    if mutation == "term_answer_dropped":
        keep = False
    if mutation == "keep_frees_anyway":
        keep = keep and False
    if keep:
        eax = 0 if mutation == "keep_returns_zero" else buffer
        return (eax, log, word)
    free_arg = buffer
    if mutation == "free_arg_wrong":
        free_arg = word
    log.append(("free", free_arg))
    eax = 0
    if mutation == "drop_returns_buffer":
        eax = buffer
    if mutation == "free_result_used":
        eax = case["free_answer"]
    return (eax, log, word)


def check(rig, case, mutation=None):
    want = predict(case, mutation)
    machine = rig.machine
    rig.log = []
    rig.spec = case
    eax = machine.call(ADDR, ecx=case["name"], edx=0, limit=LIMIT,
                       regs={"eax": case["size_word"], "ebx": EBX_KEEP,
                             "esi": ESI_KEEP, "edi": EDI_KEEP})
    got = (eax & 0xFFFFFFFF, list(rig.log), machine.r32(case["size_word"]))
    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")
    base = emu.STACK + emu.STACK_SIZE - 0x1000
    if machine.mu.reg_read(UC_X86_REG_ESP) != base:
        diffs.append(f"stack pointer after return: got {machine.mu.reg_read(UC_X86_REG_ESP):#010x}, want {base:#010x}")
    if got[0] != want[0]:
        diffs.append(f"eax: got {got[0]:#010x}, model says {want[0]:#010x}")
    if got[1] != want[1]:
        diffs.append(f"calls: got {got[1]}, model says {want[1]}")
    if got[2] != want[2]:
        diffs.append(f"size word: got {got[2]:#010x}, model says {want[2]:#010x}")
    for register, keep in ((UC_X86_REG_EBX, EBX_KEEP), (UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EDI, EDI_KEEP)):
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")
    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# Fixed scenarios: keep, drop, zero buffer-out, zeroed size word, a shrunk size word, both
# zero, and the free helper answering 0.
FIXED_CASES = [
    {"buffer": 0x0B10F000, "size_after": None, "term_answer": 1, "free_answer": 1},
    {"buffer": 0x0B10F000, "size_after": None, "term_answer": 0, "free_answer": 1},
    {"buffer": 0, "size_after": None, "term_answer": 1, "free_answer": 1},
    {"buffer": 0x0C0DE000, "size_after": 0, "term_answer": 1, "free_answer": 1},
    {"buffer": 0x0C0DE000, "size_after": 0x120, "term_answer": 0x55, "free_answer": 0},
    {"buffer": 0, "size_after": 0, "term_answer": 0, "free_answer": 0},
    {"buffer": 0x0BEEF000, "size_after": None, "term_answer": 0, "free_answer": 0},
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("size_not_prefilled", "the 0x400 prefill into the size word is missing"),
    ("zero_buffer_still_terms", "a zero buffer-out still runs the terminator helper"),
    ("zero_size_still_terms", "a zero size word still runs the terminator helper"),
    ("term_arg_is_400", "the terminator helper gets 0x400 instead of the size word's current value"),
    ("term_answer_dropped", "the terminator helper's answer is ignored and the buffer is dropped"),
    ("keep_frees_anyway", "the buffer is freed even when the terminator helper keeps it"),
    ("free_arg_wrong", "the free helper gets the size word instead of the buffer"),
    ("drop_returns_buffer", "the drop path returns the buffer instead of 0"),
    ("keep_returns_zero", "the keep path returns 0 instead of the buffer"),
    ("free_result_used", "the free helper's answer becomes the return value"),
]


def random_case(rng):
    return {"buffer": rng.choice((0, 0, rng.randrange(0x10000, 0x70000000) | 1)),
            "size_after": rng.choice((None, None, 0, rng.randrange(1, 0x10000))),
            "term_answer": rng.choice((0, 1, rng.randrange(0, 0x1_0000_0000))),
            "free_answer": rng.choice((0, 1, rng.randrange(0, 0x1_0000_0000)))}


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
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(random_case(rng))

    rig = Rig(machine)
    for case_index, spec in enumerate(cases):
        case = build(machine, spec)
        try:
            check(rig, case)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            case = build(machine, spec)
            try:
                check(rig, case, mutation=name)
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