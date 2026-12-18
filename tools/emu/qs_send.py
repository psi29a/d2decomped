# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's QServer send dispatch, FUN_006c03a0.

Run: cd tools/emu; .venv/bin/python -u qs_send.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 006c03a0

The transport send of qserver.md, called as (server, client, buf, len) by
the packet framing in net-join.md (FUN_0052b330, the three XrefsTo sites
0x52b402 / 0x52b441 / 0x52b469). Stdcall with four stack words, `RET 0x10`.

A null server returns 0. In local modes 1 and 2 (server +0x86c) the local
delivery callback at server +0xbcc takes (ECX the server, EDX the buffer,
the length on the stack) and its answer is returned; with no callback set
the run falls through. Otherwise `FUN_006be540` (qs_client_find: ECX the
server, EDX the client) looks the client up: a null answer returns 0, and so
does a client whose +0xc closing flag is set. The rest hands the buffer to
the transport the server runs — `FUN_006c2c70` (qsnt_send) when server +0 is
1, `FUN_006c3410` (qs98_send) when it is 0 — both as (ECX the server, EDX the
client, the buffer and the length on the stack), and returns their answer.

The rig hooks the three callees and installs the delivery callback at
`FUN_006be530` (the lock guard, a plain RET, otherwise idle here) so the
lookup pair, the send quadruple and the callback triple are part of what the
cases pin. Fixed cases cover the NT send, the callback in modes 1 and 2, a
null server, a missed lookup, a closing client, the 98 send and a callback
set in mode 0; more are random. `--mutation-check` plants defects in the
model and requires each to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP, UC_X86_REG_EDI)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6C03A0
CLIENT_FIND = 0x6BE540                          # qs_client_find(server, client)
NT_SEND = 0x6C2C70                              # qsnt_send(server, client, buf, len)
SEND98 = 0x6C3410                               # qs98_send(server, client, buf, len)
CB_SITE = 0x6BE530                              # the rig's stand-in delivery callback
SERVER_SIZE = 0xBD4                             # the server block (up to +0xbcc)
CLIENT_SIZE = 0x18                              # the client block (up to +0x10)
GUARD_SIZE = 16
GUARD_FILL = 0xD9
ENTRY_EAX = 0x42430000                          # what the rig hands the entry
KEEP_EBX = 0x12345678                           # a register the run must keep
KEEP_ESI = 0x9ABCDEF0                           # a register the run must restore
KEEP_EDI = 0x51525354                           # a register the run must keep
LIMIT = 200
FINAL_ESP = emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class Case:
    """One send: the server words, the client answer and the transport result."""

    def __init__(self, machine, server_on=True, client_id=0x550001, length=0x20,
                 nt=1, mode=0, cb=False, found=True, closing=0,
                 cb_result=0x31, nt_result=0x21, send98_result=0x41):
        self.server = machine.alloc(SERVER_SIZE + GUARD_SIZE) if server_on else 0
        self.client = machine.alloc(CLIENT_SIZE + GUARD_SIZE)
        self.buf = machine.alloc(length + GUARD_SIZE)
        self.pattern = bytes(((i * 7 + 3) & 0xFF) for i in range(length))
        self.client_id = client_id & 0xFFFFFFFF
        self.length = length
        self.nt = nt & 0xFFFFFFFF
        self.mode = mode & 0xFFFFFFFF
        self.cb = CB_SITE if cb else 0
        self.found = found
        self.closing = closing & 0xFFFFFFFF
        self.cb_result = cb_result & 0xFFFFFFFF
        self.nt_result = nt_result & 0xFFFFFFFF
        self.send98_result = send98_result & 0xFFFFFFFF
        self.arm(machine)

    def arm(self, machine):
        """Put the blocks back the way the send starts from."""
        if self.server:
            machine.mu.mem_write(self.server + SERVER_SIZE,
                                 bytes((GUARD_FILL,)) * GUARD_SIZE)
            machine.w32(self.server, self.nt)
            machine.w32(self.server + 0x86C, self.mode)
            machine.w32(self.server + 0xBCC, self.cb)
        machine.mu.mem_write(self.client + CLIENT_SIZE,
                             bytes((GUARD_FILL,)) * GUARD_SIZE)
        machine.w32(self.client + 0xC, self.closing)
        machine.w32(self.client + 0x10, 0x3AF)
        machine.mu.mem_write(self.buf + self.length,
                             bytes((GUARD_FILL,)) * GUARD_SIZE)
        machine.mu.mem_write(self.buf, self.pattern)

    def find_answer(self):
        return self.client if self.found else 0


def predict(case, claim=None):
    """The calls and the answer."""
    calls = []
    if not case.server:
        answer = ENTRY_EAX if claim == "zero_server_returns_entry" else 0
        return ("done", answer, calls)
    local = case.mode in (1, 2)
    if claim == "cb_mode_gate":
        local = True
    if local and case.cb and claim != "cb_dropped":
        cb_server, cb_buf = case.server, case.buf
        cb_length = case.length
        if claim == "cb_regs_swapped":
            cb_server, cb_buf = cb_buf, cb_server
        if claim == "cb_length_zero":
            cb_length = 0
        calls.append(("cb", cb_server, cb_buf, cb_length))
        answer = ENTRY_EAX if claim == "cb_answer_wrong" else case.cb_result
        return ("done", answer, calls)
    find_id = case.mode if claim == "find_id_wrong" else case.client_id
    calls.append(("find", case.server, find_id))
    entry = case.find_answer()
    if not entry:
        if claim == "find_zero_returns_entry":
            return ("done", ENTRY_EAX, calls)
        if claim == "find_zero_sends":
            entry = 0
        else:
            return ("done", 0, calls)
    blocked = case.closing != 0
    if claim == "closing_ignored":
        blocked = False
    if claim == "closing_check_inverted":
        blocked = not blocked
    if blocked:
        return ("done", 0, calls)
    use_nt = case.nt != 0
    if claim == "transport_swap":
        use_nt = not use_nt
    send_server, send_client = case.server, entry
    if claim == "send_regs_swapped":
        send_server, send_client = send_client, send_server
    send_length = 0 if claim == "send_length_zero" else case.length
    tag = "sendnt" if use_nt else "send98"
    calls.append((tag, send_server, send_client, case.buf, send_length))
    if use_nt:
        answer = (case.nt_result + 1) & 0xFFFFFFFF if claim == "nt_answer_wrong" \
            else case.nt_result
    else:
        answer = (case.send98_result + 1) & 0xFFFFFFFF \
            if claim == "send98_answer_wrong" else case.send98_result
    return ("done", answer, calls)


def run(machine, case):
    return machine.call(FUNC, case.server, case.client_id, case.buf, case.length,
                        limit=LIMIT, regs={"eax": ENTRY_EAX, "ebx": KEEP_EBX,
                                           "esi": KEEP_ESI, "edi": KEEP_EDI})


class World:
    """The rig: the three callees and the callback, each recording what it got."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.case = None
        machine.hook(CLIENT_FIND, self.on_find, 0)
        machine.hook(NT_SEND, self.on_nt, 2)
        machine.hook(SEND98, self.on_98, 2)
        machine.hook(CB_SITE, self.on_cb, 1)

    def reset(self, case):
        self.calls = []
        self.case = case
        case.arm(self.machine)

    def on_find(self, machine):
        self.calls.append(("find", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case.find_answer()

    def on_nt(self, machine):
        self.calls.append(("sendnt", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1)))
        return self.case.nt_result

    def on_98(self, machine):
        self.calls.append(("send98", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.arg(0), machine.arg(1)))
        return self.case.send98_result

    def on_cb(self, machine):
        self.calls.append(("cb", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        return self.case.cb_result


def verify(machine, world, case, claim=None):
    """One real send against the model, or against a bent model when claimed."""
    world.reset(case)
    _kind, answer, want_calls = predict(case, claim)
    got = run(machine, case)
    diffs = []
    if world.calls != want_calls:
        diffs.append(f"the calls were {world.calls}, the model wants {want_calls}")
    if machine.read(case.buf, case.length) != case.pattern:
        diffs.append("the buffer changed under the run")
    for base, size in ((case.server, SERVER_SIZE), (case.client, CLIENT_SIZE),
                       (case.buf, case.length)):
        if base:
            tail = machine.read(base + size, GUARD_SIZE)
            if tail != bytes((GUARD_FILL,)) * GUARD_SIZE:
                diffs.append(f"the guard tail at {base + size:#x} is {tail.hex()}")
    if got != answer:
        diffs.append(f"EAX left at {got:#x}, the model wants {answer:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != FINAL_ESP:
        diffs.append(f"ESP left at {left:#x}, the model wants {FINAL_ESP:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    ebx_want = KEEP_EBX + 1 if claim == "ebx_clobbered" else KEEP_EBX
    esi_want = KEEP_ESI + 1 if claim == "esi_clobbered" else KEEP_ESI
    edi_want = KEEP_EDI + 1 if claim == "edi_clobbered" else KEEP_EDI
    ebp_want = 1 if claim == "ebp_clobbered" else 0
    for register, wanted in ((UC_X86_REG_EBX, ebx_want), (UC_X86_REG_ESI, esi_want),
                             (UC_X86_REG_EDI, edi_want), (UC_X86_REG_EBP, ebp_want)):
        if machine.mu.reg_read(register) != wanted:
            diffs.append(f"register {register:#x} is {machine.mu.reg_read(register):#x}, "
                         f"the model wants {wanted:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


CLAIMS = (
    "zero_server_returns_entry",
    "cb_dropped",
    "cb_regs_swapped",
    "cb_length_zero",
    "cb_answer_wrong",
    "cb_mode_gate",
    "find_id_wrong",
    "find_zero_returns_entry",
    "find_zero_sends",
    "closing_ignored",
    "closing_check_inverted",
    "transport_swap",
    "send_regs_swapped",
    "send_length_zero",
    "nt_answer_wrong",
    "send98_answer_wrong",
    "ebx_clobbered",
    "esi_clobbered",
    "edi_clobbered",
    "ebp_clobbered",
)


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                             # the NT send
        Case(machine, mode=1, cb=True),                            # the callback, mode 1
        Case(machine, server_on=False),                            # a null server
        Case(machine, found=False),                                # the lookup misses
        Case(machine, closing=1),                                  # a closing client
        Case(machine, nt=0),                                       # the 98 send
        Case(machine, cb=True),                                    # a callback set in mode 0
        Case(machine, mode=2, cb=True, length=0),                  # the callback, mode 2
    ]


def random_cases(rng, machine, count):
    """Random sends: the mode, the callback, the lookup and the results."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          server_on=rng.random() < 0.9,
                          client_id=rng.choice((0, 0xFFFFFFFF, rng.randrange(0x10000))),
                          length=rng.choice((0, 1, 0x20, rng.randrange(0x100))),
                          nt=rng.choice((0, 1, rng.randrange(4))),
                          mode=rng.choice((0, 1, 2, 3, 0xFF)),
                          cb=rng.random() < 0.5,
                          found=rng.random() < 0.8,
                          closing=rng.choice((0, 0, 1, rng.randrange(4))),
                          cb_result=rng.choice((0, 1, 0x31, rng.randrange(0x100))),
                          nt_result=rng.choice((0, 1, 0x21, rng.randrange(0x100))),
                          send98_result=rng.choice((0, 1, 0x41, rng.randrange(0x100)))))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"server {case.server:#x}, id {case.client_id:#x}, len {case.length:#x}, "
            f"nt {case.nt}, mode {case.mode}, cb {case.cb:#x}, "
            f"found {case.found}, closing {case.closing}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    world = World(machine)
    cases = fixed_cases(machine)
    cases += random_cases(random.Random(args.seed), machine,
                          max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 16:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_006c03a0 qs_send")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_006c03a0.{claim}")
            print(f"caught FUN_006c03a0.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()