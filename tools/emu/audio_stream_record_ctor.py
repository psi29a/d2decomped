# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00419700 (audio_stream_record_ctor) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python audio_stream_record_ctor.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00419700

FUN_00419700 is the `.?AUAUDIOSTREAM@@` record constructor (storm-file.md:243):
thiscall with ECX the list, three stack words — a mode/link word at [EBP+8],
extra bytes at [EBP+0xc] and smem flags at [EBP+0x10] — and `ret 0xc`. It asks
FUN_00413020 (storm_mem_alloc) for 0x50 + extra bytes tagged with the string at
0x708408 (which reads ".?AUAUDIOSTREAM@@"), line -2 and flags | 8; a non-null
answer gets its link pair (+0, +4) zeroed. A non-zero mode word then calls
FUN_00417d80 (the list insert) with ECX the incoming list, the record as the
link and where 0 — even on the failed-allocation path, when the link word is 0.
The answer is the record or 0; ESI and EDI are restored. The only real caller,
sfile_open_wave_stream (FUN_0041b280 at 0x41b57b), passes ECX 0x708384 with mode
2, extra 0 and flags 0. The oracle hooks both callees and scripts the answer;
planted defects — missing flag bit 8, size without the extra bytes, a link call
when the mode word is zero, no link after a failed allocation, a where word that
is not zero and the list taken from the extra — each diverge on a fixed case.
Checks game.exe only; d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x419700
ALLOC = 0x413020
INSERT = 0x417D80
TAG_STRING = 0x708408          # the .rdata string that reads ".?AUAUDIOSTREAM@@"
MUTATIONS = ("flags_without_bit8", "size_without_extra", "link_when_mode_zero",
             "no_link_after_failed_alloc", "where_not_zero", "list_from_extra")
MASK32 = 0xFFFFFFFF
EBX_IN, ESI_IN, EDI_IN = 0x1BADB002, 0xF1F2F3F4, 0xFEEDFACE
RECORD_JUNK = 0xC0FFEE11       # what the fake record holds before the link zeroing


class CaseFailure(Exception):
    pass


mutation = None


def fixed_cases():
    """The gate combinations plus edge words; includes the real caller's values."""
    cases = []
    for alloc_ok in (True, False):
        for mode in (0, 1, 2):
            cases.append({"alloc_ok": alloc_ok, "mode": mode, "extra": 0,
                          "flags": 2, "list": 0x6C1570DE})
    cases.append({"alloc_ok": True, "mode": 0, "extra": MASK32 - 0x4F, "flags": 0, "list": 0})
    cases.append({"alloc_ok": True, "mode": 1, "extra": 8, "flags": 0xFFFFFFF7, "list": 0})
    return cases


def random_case(rnd):
    """A case with random words, including wrapping sizes and a null list."""
    return {"alloc_ok": rnd.random() < 0.5, "mode": rnd.randrange(4),
            "extra": rnd.choice([rnd.getrandbits(32), rnd.getrandbits(16), 0]),
            "flags": rnd.getrandbits(32), "list": rnd.choice([0, rnd.getrandbits(32)])}


def model(case):
    """The callee calls (alloc args then the optional insert entry) and the answer."""
    extra = case["extra"] if mutation != "size_without_extra" else 0
    size = (0x50 + extra) & MASK32
    flags = case["flags"] | 8 if mutation != "flags_without_bit8" else case["flags"] & MASK32
    alloc_call = (size, TAG_STRING, (-2) & MASK32, flags)
    answer = case["record"] if case["alloc_ok"] else 0
    calls = [alloc_call]
    if case["mode"] != 0 or mutation == "link_when_mode_zero":
        linked = answer
        if linked == 0 and mutation == "no_link_after_failed_alloc":
            calls.append(None)      # the model would skip the insert; game does not
        else:
            where = case["mode"] if mutation == "where_not_zero" else 0
            ecx = extra & MASK32 if mutation == "list_from_extra" else case["list"]
            calls.append((ecx, linked, case["mode"], where))
    return calls, answer


def check_one(machine, state, case):
    """Run one case and compare the game with the model; raises on a mismatch."""
    state["log"].clear()
    state["fail_alloc"] = not case["alloc_ok"]
    machine.mu.mem_write(state["record_buf"], RECORD_JUNK.to_bytes(4, "little") * 4)
    case["record"] = state["record_buf"]
    got = machine.call(FUNC, case["mode"], case["extra"], case["flags"],
                       ecx=case["list"], limit=2000,
                       regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}) & MASK32
    calls, answer = model(case)
    expect = [entry for entry in calls if entry is not None]
    if state["log"] != expect:
        raise CaseFailure(f"case {case!r}: callee calls {state['log']}, model {expect}")
    if got != answer:
        raise CaseFailure(f"case {case!r}: game.exe answered {got:#x}, model {answer:#x}")
    if answer:
        pair = (machine.r32(answer), machine.r32(answer + 4))
        if pair != (0, 0):
            raise CaseFailure(f"case {case!r}: record link pair left at ({pair[0]:#x}, {pair[1]:#x})")
        junk = machine.r32(answer + 8)
        if junk != RECORD_JUNK:
            raise CaseFailure(f"case {case!r}: record +8 touched, was {junk:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
        raise CaseFailure(f"case {case!r}: post-call ESP {esp:#x}, expected {emu.STACK + emu.STACK_SIZE - 0x1000:#x}")
    for register, sentinel in ((UC_X86_REG_EBX, EBX_IN), (UC_X86_REG_ESI, ESI_IN), (UC_X86_REG_EDI, EDI_IN)):
        actual = machine.mu.reg_read(register)
        if actual != sentinel:
            raise CaseFailure(f"case {case!r}: callee-saved register left at {actual:#x}, sentinel was {sentinel:#x}")


def check(machine, count):
    """Run the fixed cases and random padding up to count; returns the case count."""
    state = {"log": [], "record_buf": machine.alloc(0x10), "fail_alloc": False}

    def alloc(_emu):
        """storm_mem_alloc: log its four stack arguments; return a fake record or null."""
        state["log"].append(tuple(_emu.arg(i) for i in range(4)))
        return 0 if state["fail_alloc"] else state["record_buf"]

    def insert(_emu):
        """The list insert: log ECX and its three stack words; returns 0."""
        state["log"].append((machine.mu.reg_read(UC_X86_REG_ECX), _emu.arg(0), _emu.arg(1), _emu.arg(2)))
        return 0

    machine.hook(ALLOC, alloc, 4)
    machine.hook(INSERT, insert, 3)
    rnd = random.Random(20261217)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rnd))
    for entry in cases:
        check_one(machine, state, entry)
    return len(cases)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then each defect)."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_cases()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count)} cases for FUN_00419700 audio_stream_record_ctor")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()