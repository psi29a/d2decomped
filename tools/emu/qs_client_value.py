#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0052b610: read a QServer client's caller value by its id.

    cd tools/emu && .venv/bin/python qs_client_value.py \
        --exe /path/to/game.exe --mutation-check

The reading (Ghidra `Disasm 0x52b610 0x52b635`, 2026-12-19) is: one stack word,
the client id at [EBP+8]. A clear id answers with the dword at `DAT_00882d0c` —
the value `FUN_0052b5e0` keeps there for client 0 (net-join.md's forwarder
table) — and no call runs. Any other id is pushed with the server handle from
`DAT_00882d08` and goes to `qs_client_value` (`FUN_006bf0c0`, `ret 8`:
a0 the server, a1 the id); its answer comes back in EAX untouched and the
`ret 4` cleans the one word.

    0052b610  PUSH EBP
    0052b611  MOV EBP,ESP
    0052b613  MOV EAX,dword ptr [EBP + 0x8]  ; the client id
    0052b616  TEST EAX,EAX
    0052b618  JZ 0x0052b62a                  ; client 0: no call
    0052b61a  PUSH EAX                       ; a1, the id
    0052b61b  MOV EAX,[0x00882d08]           ; the QServer handle
    0052b620  PUSH EAX                       ; a0, the server
    0052b621  CALL 0x006bf0c0                ; qs_client_value
    0052b626  POP EBP
    0052b627  RET 0x4
    0052b62a  MOV EAX,[0x00882d0c]           ; the value client 0 keeps
    0052b62f  POP EBP
    0052b630  RET 0x4

The callee (read the same day, `Disasm 0x6bf0c0 0x6bf0e0`) answers 0 when its
second word is clear, otherwise takes the server in ECX and the id on the stack
to `qs_client_find` (`FUN_006be540`: ECX the server, EDX the id, a plain `ret`)
and answers with that client's `+0x20`, or 0 when the find misses. qserver.md
gives the server's client hash (`+0xc` the mask, `+0x14` the bucket heads,
`+0x1c` one critical section per bucket) and the client record's `+0` id,
`+4` next by id and `+0x20` the caller's value.

So the real bytes are run here with only the two Win32 critical-section imports
scripted: the model builds a server block with the hash and walks it the way
`qs_client_find` does, and the comparison covers the answer, the bucket each
case lands in, the id and value words that bucket's chain holds, the
critical sections entered and left, and EAX. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x52b610 0x52b635 /tmp/d.txt

# gaps-runs: 0052b610
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "call_dropped",
    "server_arg_wrong",
    "client_arg_wrong",
    "order_swapped",
    "global_read_dropped",
    "zero_id_goes_to_server",
    "zero_id_reads_server_value",
    "ret_word_wrong",
)

FUNC = 0x52B610
NAME = "qs_client_value_forward"
SERVER = 0x882D08                                  # DAT_00882d08, the QServer handle
CLIENT_ZERO = 0x882D0C                             # DAT_00882d0c, the value client 0 keeps
ENTER = 0x6CC218                                   # EnterCriticalSection
LEAVE = 0x6CC214                                   # LeaveCriticalSection

SERVER_SIZE = 0xC4C                                # the server block (qserver.md)
SERVER_LOCKS = 0x40                                # the hash holds 0x40 buckets (mask 0x3f)
CLIENT_SIZE = 0x664                                # a client record (qserver.md)
GUARD_SIZE = 16                                    # sentinels around the two global words
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 29 + 7) & 0xFF) for i in range(size))


GUARD = pattern(GUARD_SIZE)


def simulate(case, claim=None):
    """(the words the bucket's chain holds, the bucket the walk lands in, the
    critical sections entered and left, the answer) for one case."""
    handle = 0 if claim in ("global_read_dropped", "server_arg_wrong") else case.handle
    client = 0 if claim == "client_arg_wrong" else case.client
    mask = SERVER_LOCKS - 1 if handle else 0
    bucket = client & mask
    events = []
    answer = 0
    if claim == "zero_id_goes_to_server":
        client = case.client or 1
    if client and claim == "order_swapped":
        handle, client = 0, case.handle              # an id names no server block: nothing found, no lock
    if client and claim != "call_dropped":
        lock = case.lock_address(bucket)
        if handle:
            events.append((lock, 1))
        found = [node.value for node in case.chain if node.id == client]
        if not handle or not found:
            answer = 0
        else:
            answer = found[0]
        if handle:
            events.append((lock, 0))
    else:
        answer = 0 if claim == "zero_id_reads_server_value" else case.client_zero
    words = () if not handle else chain_words(case, bucket)
    return words, bucket, events, answer


def chain_words(case, bucket):
    """The id and value words of the chain planted in one bucket of the hash."""
    return tuple(value for node in case.chain if node.id & (SERVER_LOCKS - 1) == bucket
                 for value in (node.id, node.value))


def entry_stack():
    """The ESP machine.call starts FUN_0052b610 at (before its argument word)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class World:
    """The rig: the two critical-section imports scripted, the lock state recorded."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.locked = {}
        for slot, handler in ((ENTER, self.on_enter), (LEAVE, self.on_leave)):
            stub = machine.r32(slot)
            machine.slots[stub] = (machine.slots[stub][0], lambda _e, h=handler: (h(_e), 1))

    def reset(self, case):
        self.events = []
        self.locked = {}
        self.case = case
        case.arm(self.machine)

    def on_enter(self, machine):
        address = machine.arg(0)
        self.events.append((address, 1))
        self.locked[address] = self.locked.get(address, 0) + 1
        return 0

    def on_leave(self, machine):
        address = machine.arg(0)
        self.events.append((address, 0))
        left = self.locked.get(address, 0) - 1
        self.locked[address] = left
        if left < 0:
            raise CaseFailure(f"LeaveCriticalSection on {address:#x} with no EnterCriticalSection")
        return 0


def show(events):
    return "[" + ", ".join(f"({a:#x}, {b})" for a, b in events) + "]"


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when claimed."""
    world.reset(case)
    want_words, want_bucket, want_events, want_answer = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, case.client, limit=CALL_LIMIT)
    mu = machine.mu
    got_words, got_bucket, got_events = read_back(machine, case, world)
    if got_words != want_words:
        diffs.append(f"the chain holds {show_words(got_words)}, the model wants {show_words(want_words)}")
    if got_bucket != want_bucket:
        diffs.append(f"the walk lands in bucket {got_bucket:#x}, the model wants {want_bucket:#x}")
    if got_events != want_events:
        diffs.append(f"the critical sections were {show(got_events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    # no write of this call reaches memory: the two global words stay as the case seeded them
    got_server_word = machine.r32(SERVER)
    if got_server_word != case.seeded:
        diffs.append(f"DAT_00882d08 left at {got_server_word:#x}, the case seeded {case.seeded:#x}")
    got_zero_word = machine.r32(CLIENT_ZERO)
    if got_zero_word != case.client_zero:
        diffs.append(f"DAT_00882d0c left at {got_zero_word:#x}, the case seeded {case.client_zero:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def read_back(machine, case, world):
    """What the run left behind: the chain of the bucket it walked, and the locks."""
    if not case.seeded:
        return (), 0, list(world.events)
    heads = machine.r32(case.base + 0x14)
    mask = machine.r32(case.base + 0xc)
    bucket = case.client & mask if mask else 0
    if not case.handle:
        return (), bucket, list(world.events)
    words = []
    node = machine.r32(heads + bucket * 4) if heads else 0
    while node:
        words.append(machine.r32(node))
        words.append(machine.r32(node + 0x20))
        node = machine.r32(node + 4)
    return tuple(words), bucket, list(world.events)


def show_words(words):
    return "[" + ", ".join(f"{v & 0xFFFFFFFF:#x}" for v in words) + "]"


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    rng = random.Random(20261219)
    def value():
        return rng.randrange(1, 1 << 30)
    return [
        Case(machine, handle=0x20010000, client=7, client_zero=value(), chain=((7, value()),)),
        Case(machine, handle=0x20018000, client=0, client_zero=value(), chain=((7, value()),)),
        Case(machine, handle=0x20020000, client=0xFFFFFFFF, client_zero=value(),
             chain=((7, value()), (0xFFFFFFFF, value()))),
        Case(machine, handle=0, client=1, client_zero=value(), chain=((1, value()),)),
        Case(machine, handle=0x20028000, client=5, client_zero=0, chain=()),
    ]


class Case:
    """One call: the handle the server global holds, the block that block points
    at, the value client 0 keeps, and a client chain planted in the hash."""

    def __init__(self, machine, handle, client, client_zero, chain):
        self.handle = handle & 0xFFFFFFFF
        self.client = client & 0xFFFFFFFF
        self.client_zero = client_zero & 0xFFFFFFFF
        self.chain = []
        self.base = 0
        self.seeded = self.handle
        for client_id, value in chain:
            node = machine.alloc(CLIENT_SIZE)
            machine.w32(node, client_id & 0xFFFFFFFF)
            machine.w32(node + 0x20, value & 0xFFFFFFFF)
            self.chain.append(Node(client_id & 0xFFFFFFFF, value & 0xFFFFFFFF, node))

    def lock_address(self, bucket):
        """The critical section of one bucket: the array sits past the block."""
        return self.base + SERVER_SIZE + bucket * 0x18

    def build(self, machine):
        """The server block, its hash and the chain, planted once for this case."""
        base = machine.alloc(SERVER_SIZE + SERVER_LOCKS * 0x18)
        self.base = base
        self.seeded = base
        machine.mu.mem_write(base, b"\0" * (SERVER_SIZE + SERVER_LOCKS * 0x18))
        machine.w32(base + 0xc, SERVER_LOCKS - 1)
        machine.w32(base + 0x14, 0)
        heads = machine.alloc(SERVER_LOCKS * 4)
        machine.w32(base + 0x14, heads)
        machine.w32(base + 0x1c, base + SERVER_SIZE)
        for node in self.chain:
            bucket = node.id & (SERVER_LOCKS - 1)
            machine.w32(node.addr + 4, machine.r32(heads + bucket * 4))
            machine.w32(heads + bucket * 4, node.addr)

    def arm(self, machine):
        """Seed the two global words; the handle names the planted block."""
        machine.mu.mem_write(SERVER - GUARD_SIZE, GUARD)
        machine.w32(SERVER, self.seeded if self.seeded else self.handle)
        machine.mu.mem_write(SERVER + 4, GUARD[:12])
        machine.w32(CLIENT_ZERO, self.client_zero)
        machine.mu.mem_write(CLIENT_ZERO + 4, GUARD[:12])


class Node:
    """One planted client record."""

    def __init__(self, client_id, value, addr):
        self.id = client_id
        self.value = value
        self.addr = addr


def describe(case):
    """One line naming the case, for a failure message."""
    chain = ", ".join(f"{node.id:#x}={node.value:#x}" for node in case.chain)
    return f"handle {case.seeded:#x}, client {case.client:#x}, client-0 value {case.client_zero:#x}, chain [{chain}]"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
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
    for case in cases:
        if case.seeded:
            case.build(machine)          # the planted chain survives each run of the case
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
    """Handles, ids and chains of other shapes."""
    cases = []
    for _ in range(count):
        handle = rng.choice((0, 0x20030000 + rng.randrange(0, 0x4000) * 16))
        client = rng.randrange(0, 8) if rng.randrange(5) else rng.randrange(0, 1 << 32)
        chain = ((client, rng.randrange(1, 1 << 30)),) if rng.randrange(2) else ()
        cases.append(Case(machine, handle=handle, client=client,
                          client_zero=rng.randrange(0, 1 << 30), chain=chain))
    return cases[:count]


if __name__ == "__main__":

    main()