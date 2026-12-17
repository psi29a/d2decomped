#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052b570: close a QServer client's socket by its id.

    cd tools/emu && .venv/bin/python qserver_socket_close.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x52b570 0x52b595`, 2026-12-16) is: one stack word,
**ECX-free**: the argument x at [EBP+8] is pushed with the server handle from
`DAT_00882d08`, the source string `.\\SRC\\Server.cpp` at 0x6e0474 and the
reason 0x1d4, and the four go to `qs_disconnect` (FUN_006c06b0, cdecl `ret
0x10`: a0 the server, a1 the client id, a2 the source string, a3 the reason —
qserver.md "Disconnect by client id"). The forwarder ignores the answer and
returns with `ret 4`; net-join.md's disconnect path ends on this call ("closes
the socket"). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x52b570 0x52b595 /tmp/d.txt

# gaps-runs: 0052b570
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "call_dropped",
    "server_arg_wrong",
    "client_arg_wrong",
    "source_string_dropped",
    "reason_wrong",
    "order_swapped",
    "global_read_dropped",
    "ret_word_wrong",
)

FUNC = 0x52B570
NAME = "qserver_socket_close"
QS_DISCONNECT = 0x6C06B0                               # FUN_006c06b0, ret 0x10, 4 stack words
SERVER = 0x882D08                                     # DAT_00882d08, the QServer handle
SOURCE_STRING = 0x6E0474                              # ".\\SRC\\Server.cpp"
REASON = 0x1D4
GUARD_SIZE = 16                                       # sentinels around the handle word
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 29 + 7) & 0xFF) for i in range(size))


GUARD = pattern(GUARD_SIZE)


def simulate(case, claim=None):
    """The four words qs_disconnect receives, the answer and the ESP afterwards."""
    events = []
    if claim != "call_dropped":
        server = 0 if (claim == "global_read_dropped" or claim == "server_arg_wrong") else case.server
        client = 0 if claim == "client_arg_wrong" else case.client
        source = 0 if claim == "source_string_dropped" else SOURCE_STRING
        reason = 0 if claim == "reason_wrong" else REASON
        words = [server, client, source, reason]
        if claim == "order_swapped":
            words[1], words[2] = words[2], words[1]
        events.append(tuple(words))
    return events


def entry_stack():
    """The ESP machine.call starts FUN_0052b570 at (before its argument word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: qs_disconnect, hooked with a distinct random answer per case."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(QS_DISCONNECT, self.on_qs_disconnect, 4)   # ret 0x10: the callee pops four

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_qs_disconnect(self, machine):
        self.events.append((machine.arg(0), machine.arg(1), machine.arg(2), machine.arg(3)))
        return self.case.answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([f"{v & 0xFFFFFFFF:#x}" for v in event]) + ")"
                           for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.client, limit=CALL_LIMIT)   # the client id is the one stack word
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != case.answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {case.answer & 0xFFFFFFFF:#x} "
                     f"(the value qs_disconnect answered, carried through untouched)")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    got_edx = mu.reg_read(UC_X86_REG_EDX)
    if got_edx:
        diffs.append(f"EDX left at {got_edx:#x}, the model wants 0x0 (the function leaves it alone)")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    # no write of this call reaches memory: the handle word and its sentinels stay as seeded
    got_window = machine.read(SERVER - GUARD_SIZE, 2 * GUARD_SIZE)
    want_window = GUARD + case.server.to_bytes(4, "little") + GUARD[:12]
    if got_window != want_window:
        bad = next(i for i in range(len(want_window)) if got_window[i] != want_window[i])
        diffs.append(f"memory at {SERVER - GUARD_SIZE:#x} differs at index {bad}: it holds "
                     f"{got_window[bad]:#x}, the model wants {want_window[bad]:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261216)
    return [
        Case(machine, server=0x20010000, client=7, answer=rng.randrange(1, 1 << 30)),
        Case(machine, server=0x20018000, client=0, answer=rng.randrange(1, 1 << 30)),
        Case(machine, server=0x20020000, client=0xFFFFFFFF, answer=rng.randrange(1, 1 << 30)),
        Case(machine, server=0, client=1, answer=rng.randrange(1, 1 << 30)),
    ]


class Case:
    """One call: the server handle the global holds and the client id to close."""

    def __init__(self, machine, server, client, answer):
        self.server = server & 0xFFFFFFFF
        self.client = client & 0xFFFFFFFF
        self.answer = answer

    def arm(self, machine):
        """Seed the handle word with its sentinels around it."""
        machine.mu.mem_write(SERVER - GUARD_SIZE, GUARD)
        machine.w32(SERVER, self.server)
        machine.mu.mem_write(SERVER + 4, GUARD[:12])


def describe(case):
    """One line naming the case, for a failure message."""
    return f"server {case.server:#x}, client {case.client:#x}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=32)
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
    cases += random_cases(random.Random(args.seed), machine, max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, world, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from exc
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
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
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


def random_cases(rng, machine, count):
    """Servers and client ids of other shapes."""
    cases = []
    for _ in range(count):
        server = rng.choice((0, 0x20030000 + rng.randrange(0, 0x4000) * 16))
        client = rng.randrange(0, 8) if rng.randrange(5) else rng.randrange(0, 1 << 32)
        cases.append(Case(machine, server=server, client=client,
                          answer=rng.randrange(1, 1 << 30)))
    return cases[:count]


if __name__ == "__main__":

    main()