#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040df20 (socket_getname_locked) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python socket_getname_locked.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040df20

FUN_0040df20 is the locked getsockname of the Battle.net connection helpers, a
sibling of socket_send_locked (src-frontier.md): fastcall with one stack word and
RET 0x4. ECX = the connection record, EDX = the name out-pointer, the stack word
the socklen pointer; conn+8 holds the SOCKET. It enters the record's critical
section at +0xc through the KERNEL32 import slot, calls getsockname (the WS2_32
thunk 0x6b0144, stdcall over three stack words: the socket from conn+8, EDX and
the stack word) with the section held, leaves it, and answers one when the call did
not return SOCKET_ERROR (-1), zero otherwise. The record stays untouched; only the
getsockname answer is observed, through its mapping.

The oracle hooks the getsockname thunk (three stack words, recording the socket,
the name pointer and the socklen word, returning a scripted answer) and replaces
the Enter/LeaveCriticalSection stub slots so their order lands in an event log.
Fixed cases cover success, SOCKET_ERROR, another nonzero code, and a distinctive
socket field; each planted defect — the mapping inverted for errors, any nonzero
answer counted as failure, the events out of order, the socklen word dropped, the
name pointer dropped, and the socket read from conn+4 instead of conn+8 — diverges
on them. ESP returns to where the call began after RET 0x4, the connection block
and the name buffer stay as they were, EBX/ESI/EDI survive and EAX carries the
mapped answer. Checks game.exe only: d2d has no Battle.net client counterpart.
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
FUNC = 0x40DF20
GETSOCKNAME_THUNK = 0x6B0144             # JMP [0x6cc568] -> WS2_32 getsockname
ENTER_CS, LEAVE_CS = "EnterCriticalSection", "LeaveCriticalSection"
STACK_BASE = emu.STACK + emu.STACK_SIZE - 0x1000
CONN_SIZE = 0x40
SOCK_FIELD = 8                            # conn+8: the SOCKET getsockname runs on
NAME_SIZE = 0x20
EBX_IN, ESI_IN, EDI_IN = 0x0F0F0F0F, 0xCACA9BAC, 0xDEDE1234
M32 = 0xFFFFFFFF


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """A block with no zero byte, so any write shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def predict(case, mutation=None):
    """(events, the mapped answer) from the case alone."""
    sock = case["sock"] if mutation != "sock_offset_wrong" else case["_conn4_word"]
    enter = ("enter_cs",)
    getsock = ("getsockname", sock, case["_name"], case["word"])
    if mutation == "stack_word_dropped":
        getsock = ("getsockname", sock, case["_name"], 0)
    if mutation == "name_buffer_dropped":
        getsock = ("getsockname", sock, 0, case["word"])
    events = [enter, getsock, ("leave_cs",)]
    if mutation == "events_out_of_order":
        events = [getsock, enter, ("leave_cs",)]
    answer_raw = case["answer"]
    if mutation == "error_maps_success":
        answer = 1 if answer_raw in (0, M32) else 0
    elif mutation == "any_nonzero_error":
        answer = 1 if answer_raw == 0 else 0
    else:
        answer = 0 if answer_raw == M32 else 1
    return events, answer


def slot_for(machine, name):
    """The stub slot emu filled for one import; its handler is what runs."""
    for addr, (slot_name, _) in machine.slots.items():
        if slot_name == name:
            return addr
    raise CaseFailure(f"no stub slot for {name}")


class World:
    """One machine plus the event log and scripted answers; state cleared per run."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []                  # ("enter_cs",) / ("getsockname", ...) / ("leave_cs",)
        self.next_answer = 0
        machine.hook(GETSOCKNAME_THUNK, self._getsockname, 3)
        for name in (ENTER_CS, LEAVE_CS):
            addr = slot_for(machine, name)
            tag = ("enter_cs",) if name == ENTER_CS else ("leave_cs",)
            machine.slots[addr] = (name, lambda e, t=tag: (self._event(e, t), 1))

    def _event(self, e, tag):
        self.events.append(tag)
        return 0                          # the stubs pop one stack word each

    def _getsockname(self, e):
        sock, name, namlen = (e.arg(0), e.arg(1), e.arg(2))
        self.events.append(("getsockname", sock, name, namlen))
        return self.next_answer           # the stub pops the three stack words


def build_blocks(machine, case):
    conn = machine.alloc(CONN_SIZE)
    machine.mu.mem_write(conn, pattern(CONN_SIZE, case["_seed"]))
    machine.w32(conn + SOCK_FIELD, case["sock"])
    case["_conn4_word"] = machine.r32(conn + 4)
    name = machine.alloc(NAME_SIZE)
    machine.mu.mem_write(name, pattern(NAME_SIZE, case["_seed"] + 1))
    case["_conn"], case["_name"] = conn, name
    return conn, name


def run_one(machine, world, case):
    world.events.clear()
    world.next_answer = case["answer"]
    conn, name = build_blocks(machine, case)

    machine.call(FUNC, case["word"], ecx=conn, edx=name, limit=200,
                 regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN})
    events, answer = predict(case, case.get("mutation"))
    if world.events != events:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): "
                          f"events {world.events} != model {events}")
    eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if eax != answer:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): "
                          f"EAX {eax:#x} != model {answer:#x}")
    diffs = []
    expected_conn = bytearray(pattern(CONN_SIZE, case["_seed"]))
    expected_conn[SOCK_FIELD: SOCK_FIELD + 4] = case["sock"].to_bytes(4, "little")
    if bytes(expected_conn) != bytes(machine.mu.mem_read(conn, CONN_SIZE)):
        diffs.append("the connection block changed")
    if bytes(machine.mu.mem_read(name, NAME_SIZE)) != pattern(NAME_SIZE, case["_seed"] + 1):
        diffs.append("the name buffer changed")
    for reg_name, sent in (("ebx", EBX_IN), ("esi", ESI_IN), ("edi", EDI_IN)):
        got = machine.mu.reg_read({"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI,
                                   "edi": UC_X86_REG_EDI}[reg_name])
        if got != sent:
            diffs.append(f"{reg_name} not preserved: {got:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append("EIP is not the return magic")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != STACK_BASE:
        diffs.append(f"ESP {esp:#x} != the entry stack {STACK_BASE:#x}")
    if diffs:
        raise CaseFailure(f"{case.get('mutation') or 'model'} ({case['tag']}): " + "; ".join(diffs))


MUTATIONS = [
    ("error_maps_success", "SOCKET_ERROR counts as success and other codes as failure"),
    ("any_nonzero_error", "any nonzero getsockname answer counts as failure"),
    ("events_out_of_order", "the critical section enters after the call instead of before"),
    ("stack_word_dropped", "the socklen pointer goes out as 0 instead of the stack word"),
    ("name_buffer_dropped", "the name out-pointer goes out as 0 instead of EDX"),
    ("sock_offset_wrong", "the socket is read from conn+4 instead of conn+8"),
]


def fixed_cases():
    """Each case names the bend it pins; each defect diverges on one of them."""
    return [
        {"tag": "plain success", "answer": 0, "sock": 0x514, "word": 0x1234},
        {"tag": "socket error", "answer": M32, "sock": 0x77, "word": 96},
        {"tag": "other nonzero code", "answer": 0x2749, "sock": 1, "word": 0xAABBCCDD},
        {"tag": "zero socklen word", "answer": 0, "sock": 0xF00D, "word": 0},
    ]


def random_case(rng):
    return {"tag": "random",
            "answer": rng.choice([0, M32, rng.randint(1, 0x7FFF)]),
            "sock": rng.choice([0, M32, rng.getrandbits(32)]),
            "word": rng.choice([rng.getrandbits(32), rng.randint(0, 64)])}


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
    print(f"{len(cases)} cases ok for FUN_0040df20 socket_getname_locked")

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