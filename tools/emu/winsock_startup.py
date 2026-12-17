#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040d890 (winsock_startup) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python winsock_startup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040d890

FUN_0040d890 is the WSAStartup wrapper host_address_string.py already names: a
/GS function with no arguments of its own. It reserves a 0x194-byte frame, stores
the security cookie (the global at 0x749de0 XOR EBP) at [EBP-4], then calls
0x6b0132 — the import thunk whose table entry resolves to WSAStartup — with
EAX = &local buffer and the version word 0x101 (Winsock 1.1). The call's answer
goes through NEG/SBB/ADD into EAX as "one when WSAStartup answered zero, else
zero", the cookie is restored and checked through __security_check_cookie at
0x681a48, and the frame leaves with a plain RET. Callers: host_address_string
resolves a hostname only once Winsock is up, bnftp_get_patch checks it before a
patch download; a third direct call site sits at 0x51d115 inside an unnamed
region.

The oracle hooks the thunk itself (two stack words, stdcall): it records the
buffer pointer and the version word, optionally writes into the WSADATA region
through that pointer, and returns a scripted answer — zero for success, or one
of several error values. Fixed cases cover a success with a buffer write (the
wrapper must pass the frame-local pointer through untouched), WSA error -1, a
second nonzero code, and the version word exactly 0x101. Each planted defect
diverges on them; ESP returns to where the call began, EBX/ESI/EDI survive and
EAX carries the mapped answer. Checks game.exe only: d2d has no counterpart yet.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI
from unicorn.x86_const import UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40D890
WSA_THUNK = 0x6B0132                     # JMP [0x6cc564] -> the WSAStartup import
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
FRAME = 0x194                            # the local buffer region below the cookie
VERSION_WORD = 0x101                     # MAKEWORD(1, 1)
EBX_IN, ESI_IN, EDI_IN = 0x11223344, 0x55667788, 0x99AABBCC
RESTORED = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}


class CaseFailure(Exception):
    pass


BUFFER_SLOT = STACK_BASE - 8 - FRAME       # &local: the saved EBP push plus SUB ESP,FRAME


def model(eax_answer, mutation=None):
    """The mapped answer from WSAStartup's return value."""
    if mutation == "answer_not_mapped":
        return eax_answer                  # the raw return, without the NEG/SBB/ADD
    if mutation == "success_inverted":
        return 0 if eax_answer == 0 else 1
    if mutation == "negative_error_maps_one":
        negative = (eax_answer & 0x80000000) != 0
        return 1 if negative or eax_answer == 0 else 0
    return 1 if eax_answer == 0 else 0


def predict_version(mutation=None):
    return 0x202 if mutation == "version_word_wrong" else VERSION_WORD


def predict_buffer(mutation=None):
    # machine.call pins sp, so machine.call pins sp and the frame-local slot keeps one fixed address;
    # a mutant forgets the SUB and names the slot one frame higher
    return STACK_BASE - FRAME if mutation == "buffer_pointer_off_by_frame" else BUFFER_SLOT


class World:
    """One machine plus what the WSAStartup hook saw; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []                   # (buffer pointer, version word)
        self.writes = []                  # (offset from the buffer, bytes) the hook made
        self.next_answer = 0              # the scripted WSAStartup return value
        self.next_write = None            # (offset, data) to place through the buffer
        machine.hook(WSA_THUNK, self._wsa_startup, 2)

    def _wsa_startup(self, e):
        # the wrapper pushes the buffer first and the version word last, so the
        # callee sees the version at [esp+4] and the pointer above it
        version = e.arg(0) & 0xFFFF
        buffer = e.arg(1)
        self.calls.append((buffer, version))
        if self.next_write is not None:
            off, data = self.next_write
            e.mu.mem_write(buffer + off, data)
            self.writes.append((off, data))
        return self.next_answer           # the stub pops the two stack words


def run_one(machine, world, case):
    """One real call against the machine; compares against the model prediction."""
    world.calls.clear()
    world.writes.clear()
    # The frame-local buffer is uninitialized stack: zero a window around sp so the
    # residue of the previous case cannot leak into this one.
    machine.mu.mem_write(STACK_BASE - 0x400, b"\0" * 0x600)
    world.next_answer = case["answer"]
    world.next_write = case.get("write")

    machine.call(FUNC, limit=200, regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    eax = machine.mu.reg_read(UC_X86_REG_EAX)
    esp = machine.mu.reg_read(UC_X86_REG_ESP)

    diffs = []
    want = model(case["answer"], case.get("mutation"))
    if len(world.calls) != 1:
        diffs.append(f"WSAStartup calls: {len(world.calls)}, model says 1")
    else:
        buffer, version = world.calls[0]
        want_buffer = predict_buffer(case.get("mutation"))
        if buffer != want_buffer:
            diffs.append(f"buffer pointer {buffer:#x} != the frame-local slot {want_buffer:#x}")
        want_version = predict_version(case.get("mutation"))
        if version != want_version:
            diffs.append(f"version word {version:#x} != {want_version:#x}")
    if case.get("write") is not None and world.writes != [case["write"]]:
        diffs.append(f"buffer writes: {world.writes}, model says {[case['write']]}")
    # the frame-local buffer must hold only what the hook placed there; EBP is the
    # entry stack less eight (one saved-EBP push), and the cookie sits at its top
    ebp = STACK_BASE - 8
    region = bytes(machine.mu.mem_read(ebp - FRAME, FRAME))
    expected = bytearray(b"\0" * FRAME)
    for off, data in world.writes:
        expected[off: off + len(data)] = data
    expected[FRAME - 4:] = struct.pack("<I", machine.r32(0x749DE0) ^ ebp)
    if bytes(expected) != region:
        diffs.append("the local buffer changed beyond the hook's write")
    if eax != want:
        diffs.append(f"EAX {eax} != model {want}")
    for name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read(RESTORED[name])
        if got != sent:
            diffs.append(f"{name} not preserved: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("success_inverted", "a zero answer maps to 0 and an error to 1"),
    ("negative_error_maps_one", "a negative WSA error maps to success as well"),
    ("answer_not_mapped", "the raw WSAStartup return leaves in EAX instead of the mapping"),
    ("version_word_wrong", "the version word goes out as 0x202 instead of 0x101"),
    ("buffer_pointer_off_by_frame", "the buffer pointer forgets the SUB and sits one frame up"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "success with buffer write", "answer": 0,
         "write": (0, bytes(b"\xDE\xAD\xBE\xEF"))},
        {"tag": "WSA error minus one", "answer": -1 & 0xFFFFFFFF},
        {"tag": "other nonzero code", "answer": 0x2749},
        {"tag": "large positive code", "answer": 0x7FFFFFFF},
    ]


def random_case(rng):
    answer = rng.choice([0, 0, -rng.randint(1, 6), rng.getrandbits(32)])
    return {"tag": "random", "answer": answer & 0xFFFFFFFF}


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
        try:
            run_one(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {case_index} ({case['tag']}): FAIL: {err}") from None
    print(f"{len(cases)} cases ok for FUN_0040d890 winsock_startup")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, case in enumerate(fixed_cases()):
            bent = dict(case)
            bent["mutation"] = name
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
