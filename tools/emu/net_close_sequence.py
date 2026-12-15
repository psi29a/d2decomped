# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's client transport close, FUN_0052a7e0.

Run: cd tools/emu; .venv/bin/python -u net_close_sequence.py --exe ../../../deps/bin/game.exe --mutation-check

# gaps-runs: 0052a7e0

net-join.md:95 names this function as the close and net-join.md:42..43 give the
critical section and the buffer word; safesock.md:33 names `FUN_0040d880` as
`closesocket`. Read from the disassembly (168 bytes, 0x52a7e0..0x52a887), from
the thunk at 0x6b0168 (`JMP [0x6cc598]`, `WSAGetLastError`) and from the file
string at 0x6e0400. Run by `tools/emu/net_close_sequence.py`
(`--mutation-check`), which replaces the five import stubs and hooks the three
local helpers, seeds the globals and reads the call order, the three global
words and the registers back after the run. Re-check with
`"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" ... -postScript Disasm 0x52a7e0 0x52a890`.

No arguments and a plain `RET`. The body takes the critical section at 0x882ce8,
frees the block the word at 0x882b34 holds with `FUN_0040b3c0(block,
".\\SRC\\Client.cpp", 0xda, 0)` when that word is set, zeroes it, sets the word
at 0x882d00 to 1 and leaves the section. It then waits 0x1770 ms on the handle
at 0x882cd8, frees the two queues at 0x882cdc and 0x882ce4 through
`FUN_0052b8b0(section, head)`, deletes the section and asks `FUN_0052b7e0`
whether the mode is local. A local mode returns there. Otherwise it closes the
socket at 0x730ae0 through `FUN_0040d880`, sets that word to -1, and tail-calls
`WSAGetLastError` when the close answered -1, or returns the close's answer.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "enter_missing",
    "enter_argument_wrong",
    "free_dropped",
    "free_line_wrong",
    "free_file_wrong",
    "free_null_skipped",
    "free_before_leave",
    "block_word_not_zeroed",
    "block_word_wrong",
    "flag_word_missing",
    "flag_word_value_wrong",
    "leave_missing",
    "leave_argument_wrong",
    "leave_after_stores",
    "wait_missing",
    "wait_handle_wrong",
    "wait_ms_wrong",
    "queue_free_dropped",
    "queue_free_order",
    "queue_free_argument_wrong",
    "delete_missing",
    "delete_argument_wrong",
    "local_answer_ignored",
    "close_missing",
    "close_argument_wrong",
    "socket_word_not_set",
    "socket_word_wrong",
    "wsa_not_tail_called",
    "wsa_called_when_close_ok",
    "ret_word_wrong",
)

FUNC = 0x52A7E0
NAME = "net_close_sequence"
CRIT = 0x882CE8                                # the critical section
BLOCK_WORD = 0x882B34                          # the block the body frees
HANDLE_WORD = 0x882CD8                         # the handle it waits on
QUEUE_SYSTEM = 0x882CDC                        # the first queue head
QUEUE_GAME = 0x882CE4                          # the second queue head
FLAG_WORD = 0x882D00                           # the word set to 1
SOCKET_WORD = 0x730AE0                         # the socket
QUEUE_FREE = 0x52B8B0                          # FUN_0052b8b0, the queue free
LOCAL_TEST = 0x52B7E0                          # FUN_0052b7e0, the local-mode test
CLOSE_SOCKET = 0x40D880                        # FUN_0040d880, closesocket
FREE = 0x40B3C0                                # FUN_0040b3c0, the debug free
ENTER_IAT = 0x6CC218                           # EnterCriticalSection
LEAVE_IAT = 0x6CC214                           # LeaveCriticalSection
WAIT_IAT = 0x6CC230                            # WaitForSingleObject
DELETE_IAT = 0x6CC1FC                          # DeleteCriticalSection
WSA_IAT = 0x6CC598                             # WSAGetLastError, through 0x6b0168
FILE_STRING = 0x6E0400                         # ".\SRC\Client.cpp"
OTHER_FILE = 0x6DD070                          # another file string
FREE_LINE = 0xDA
WAIT_MS = 0x1770                               # the six seconds of the wait
BLOCK_SIZE = 0x40
BLOCK_ANSWER = 0x2B2B2B20
HANDLE_ANSWER = 0x3C3C3C3C
QUEUE_HEAD = 0x4D4D4D4D
QUEUE_ALT_HEAD = 0x5E5E5E5E
SOCKET = 0x6F6F6F6F
LOCAL_ANSWER = 1
CLOSE_OK = 0
CLOSE_FAIL = 0xFFFFFFFF
INSIDE_RETURN = 0x52A887          # the RET after the tail JMP at 0x52a882
WSA_ANSWER = 0x7A7A7A7A
MASK = 0xFFFFFFFF
ENTRY_BYTES = 4
CALL_LIMIT = 200000


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


class Case:
    """One close: the globals it starts from and the answers its helpers give."""

    def __init__(self, machine, block=1, local_answer=LOCAL_ANSWER,
                 close_answer=CLOSE_FAIL, wsa_answer=WSA_ANSWER, handle=None,
                 socket=None):
        self.has_block = bool(block)
        self.local_answer = local_answer
        self.close_answer = close_answer
        self.wsa_answer = wsa_answer
        self.handle = HANDLE_ANSWER if handle is None else handle
        self.socket = SOCKET if socket is None else socket
        self.block = machine.alloc(BLOCK_SIZE) if block else 0

    def arm(self, machine):
        """Seed the globals and the block the close starts from."""
        if self.block:
            machine.mu.mem_write(self.block, pattern(BLOCK_SIZE))
        machine.w32(BLOCK_WORD, self.block)
        machine.w32(HANDLE_WORD, self.handle)
        machine.w32(QUEUE_SYSTEM, QUEUE_HEAD)
        machine.w32(QUEUE_GAME, QUEUE_ALT_HEAD)
        machine.w32(FLAG_WORD, 0)
        machine.w32(SOCKET_WORD, self.socket)


def simulate(case, claim=None):
    """The calls a close makes, the words it leaves and the answer it returns."""
    events = []
    if claim != "enter_missing":
        owner = 0 if claim == "enter_argument_wrong" else CRIT
        events.append(("enter", owner))
    if case.has_block or claim == "free_null_skipped":
        if claim != "free_dropped":
            line = FREE_LINE if claim != "free_line_wrong" else FREE_LINE - 1
            file_string = FILE_STRING if claim != "free_file_wrong" else OTHER_FILE
            events.append(("free", case.block, file_string, line, 0))
    if claim != "free_before_leave":
        block_word = 0 if claim not in ("block_word_not_zeroed", "block_word_wrong") \
            else (case.block if claim == "block_word_not_zeroed" else BLOCK_ANSWER)
        flag_word = 1
        if claim == "flag_word_missing":
            flag_word = 0
        elif claim == "flag_word_value_wrong":
            flag_word = 2
        if claim != "leave_missing":
            owner = 0 if claim == "leave_argument_wrong" else CRIT
            seen = (case.block, 0) if claim == "leave_after_stores" else (block_word, flag_word)
            events.append(("leave", owner, seen[0] & MASK, seen[1] & MASK))
    block_word = case.block if claim == "block_word_not_zeroed" else 0
    if claim == "block_word_wrong":
        block_word = BLOCK_ANSWER
    flag_word = 0 if claim == "flag_word_missing" else (2 if claim == "flag_word_value_wrong" else 1)
    if claim != "wait_missing":
        handle = 0 if claim == "wait_handle_wrong" else case.handle
        ms = WAIT_MS if claim != "wait_ms_wrong" else WAIT_MS - 1
        events.append(("wait", handle, ms))
    first, second = ("queue", CRIT, QUEUE_SYSTEM), ("queue", CRIT, QUEUE_GAME)
    if claim == "queue_free_argument_wrong":
        second = ("queue", CRIT, QUEUE_SYSTEM)
    if claim == "queue_free_order":
        first, second = second, first
    if claim != "queue_free_dropped":
        events += [first, second]
    if claim != "delete_missing":
        owner = 0 if claim == "delete_argument_wrong" else CRIT
        events.append(("delete", owner))
    events.append(("local", case.local_answer))
    if case.local_answer != 0 and claim != "local_answer_ignored":
        return events, (block_word, flag_word, case.socket), case.local_answer
    if claim != "close_missing":
        owner = BLOCK_ANSWER if claim == "close_argument_wrong" else case.socket
        events.append(("close", owner))
    socket_word = -1
    if claim == "socket_word_not_set":
        socket_word = case.socket
    elif claim == "socket_word_wrong":
        socket_word = BLOCK_ANSWER
    answer = case.close_answer
    if case.close_answer == CLOSE_FAIL or claim == "wsa_called_when_close_ok":
        if claim != "wsa_not_tail_called":
            ret = INSIDE_RETURN if claim == "wsa_not_tail_called" else emu.RET_MAGIC
            events.append(("wsa", case.wsa_answer, ret))
            answer = case.wsa_answer
    return events, (block_word, flag_word, socket_word & MASK), answer


def entry_stack():
    """The ESP machine.call starts FUN_0052a7e0 at: a return word."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the imports and the helpers hooked, each call logged."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.stub(ENTER_IAT, "Enter", 1, self.on_enter)
        self.stub(LEAVE_IAT, "Leave", 1, self.on_leave)
        self.stub(WAIT_IAT, "Wait", 2, self.on_wait)
        self.stub(DELETE_IAT, "Delete", 1, self.on_delete)
        self.stub(WSA_IAT, "WSA", 0, self.on_wsa)
        machine.hook(FREE, self.on_free, 2)
        machine.hook(QUEUE_FREE, self.on_queue, 0)
        machine.hook(LOCAL_TEST, self.on_local, 0)
        machine.hook(CLOSE_SOCKET, self.on_close, 0)

    def stub(self, iat, name, nstack, handler):
        """Replace one import stub with this rig's handler."""
        address = self.machine.r32(iat)
        self.machine.slots[address] = (name, lambda e: (handler(e), nstack))

    def reset(self, case):
        self.events = []
        self.case = case
        case.arm(self.machine)

    def on_enter(self, machine):
        self.events.append(("enter", machine.arg(0)))
        return 0

    def on_leave(self, machine):
        self.events.append(("leave", machine.arg(0), self.machine.r32(BLOCK_WORD),
                            self.machine.r32(FLAG_WORD)))
        return 0

    def on_wait(self, machine):
        self.events.append(("wait", machine.arg(0), machine.arg(1)))
        return 0

    def on_delete(self, machine):
        self.events.append(("delete", machine.arg(0)))
        return 0

    def on_wsa(self, machine):
        ret = machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))
        self.events.append(("wsa", self.case.wsa_answer, ret))
        return self.case.wsa_answer

    def on_free(self, machine):
        self.events.append(("free", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX), machine.arg(0), machine.arg(1)))
        return 0

    def on_queue(self, machine):
        self.events.append(("queue", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 1

    def on_local(self, machine):
        self.events.append(("local", self.case.local_answer))
        return self.case.local_answer

    def on_close(self, machine):
        self.events.append(("close", machine.mu.reg_read(UC_X86_REG_ECX)))
        return self.case.close_answer


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & MASK:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real close against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_words, want_answer = simulate(case, claim)
    diffs = []
    machine.call(FUNC, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    for name, address, value in (("block", BLOCK_WORD, want_words[0]),
                                 ("flag", FLAG_WORD, want_words[1]),
                                 ("socket", SOCKET_WORD, want_words[2])):
        got = machine.r32(address)
        if got != value & MASK:
            diffs.append(f"the {name} word left at {got:#x}, the model wants {value & MASK:#x}")
    got = mu.reg_read(UC_X86_REG_EAX)
    if got != want_answer & MASK:
        diffs.append(f"EAX left at {got:#x}, the model wants {want_answer & MASK:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + (0 if claim == "ret_word_wrong" else ENTRY_BYTES)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine),                                                   # a block, a failed close
        Case(machine, block=0),                                          # no block to free
        Case(machine, local_answer=0),                                   # a remote mode, a failed close
        Case(machine, local_answer=0, close_answer=CLOSE_OK),            # remote, a close that answered 0
        Case(machine, local_answer=0, close_answer=5),                   # remote, a close that answered 5
        Case(machine, block=0, local_answer=0, close_answer=CLOSE_OK),    # the short path
        Case(machine, handle=0x11, socket=0x22),                          # other handle and socket
        Case(machine, block=0, local_answer=1),                           # a local mode with no block
    ]


def random_cases(rng, machine, count):
    """Closes of other global values and helper answers."""
    cases = []
    for _ in range(count):
        cases.append(Case(machine,
                          block=rng.randrange(2),
                          local_answer=rng.choice((0, 0, 1, 2)),
                          close_answer=rng.choice((CLOSE_FAIL, CLOSE_OK, rng.getrandbits(16))),
                          wsa_answer=rng.getrandbits(32),
                          handle=rng.getrandbits(32),
                          socket=rng.getrandbits(32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"block {case.block:#x}, local {case.local_answer}, close {case.close_answer:#x}, "
            f"handle {case.handle:#x}, socket {case.socket:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261214)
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
        if args.count <= 16:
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


if __name__ == "__main__":
    main()
