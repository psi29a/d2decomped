#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0040e0d0: the dotted-quad text of a host, given as a string.

    cd tools/emu && .venv/bin/python host_address_string.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x40e0d0 0x40e1c0`, 2026-12-15) is: **ECX** the host
string. It is handed, with the format `"%d.%d.%d.%d"` at 0x6cdea4 and four
scratch slots, to the sscanf-like `FUN_00684bd5`; a return of 4 means the host
already was a dotted quad and that same pointer comes back. Otherwise the name
goes to the resolver at 0x6b0192, whose result carries an address list at +0xc;
when that list and its first entry are both present the first entry's word is
handed to 0x6b013e and the text it returns is copied, NUL included, into the
static buffer at 0x75d040, which is then the answer. A resolver result that
fails to yield an address falls back: 0x6b0168 must report 0x276d (10093,
WSANOTINITIALISED), `FUN_0040d890` the WSAStartup wrapper must return non-zero, and
the resolver runs a second time; that second result sets a flag which makes
the teardown thunk 0x6b0138 follow the copy; the thunk is also taken when the
second result fails. Every
other way out returns 0. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x40e0d0 0x40e1c0 /tmp/d.txt

# gaps-runs: 0040e0d0
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "sscanf_call_dropped",
    "format_arg_wrong",
    "scan_arg_wrong",
    "scanned_value_wrong",
    "quad_test_dropped",
    "quad_answer_wrong",
    "lookup_call_dropped",
    "lookup_arg_wrong",
    "first_hostent_test_dropped",
    "first_list_test_dropped",
    "first_entry_test_dropped",
    "last_error_call_dropped",
    "last_error_test_dropped",
    "last_error_value_wrong",
    "wsa_call_dropped",
    "wsa_test_dropped",
    "second_lookup_dropped",
    "second_hostent_test_dropped",
    "second_list_test_dropped",
    "second_entry_test_dropped",
    "address_string_call_dropped",
    "address_arg_wrong",
    "cleanup_after_copy_dropped",
    "cleanup_after_failure_dropped",
    "copy_dropped",
    "copy_stops_early",
    "buffer_address_wrong",
    "answer_is_host",
    "ret_word_wrong",
)

FUNC = 0x40E0D0
NAME = "host_address_string"
SCAN = 0x684BD5                                       # FUN_00684bd5, the sscanf-like
LOOKUP = 0x6B0192                                     # Ordinal_5260, the resolver
LAST_ERROR = 0x6B0168                                 # Ordinal_11160
WSA_START = 0x40D890                                  # FUN_0040d890, the WSAStartup wrapper
ADDRESS_STRING = 0x6B013E                             # Ordinal_1260, word to text
TEARDOWN = 0x6B0138                                   # Ordinal_11660
BUFFER = 0x75D040                                     # the static text the answer points at
FORMAT = 0x6CDEA4                                     # "%d.%d.%d.%d"
HOSTENT_SIZE = 0x18
HOSTENT_LIST = 0xC                                    # the address list field
LIST_SIZE = 8
ENTRY_SIZE = 8
QUAD_SCANNED = 4
NOT_INITIALISED = 0x276D                              # 10093 WSANOTINITIALISED, the error the fallback waits for
BLOCK_SIZE = 0x20
BUF_SIZE = 64
ENTRY_BYTES = 4                                       # the return word, no stack arguments
CALL_LIMIT = 200000
SHAPES = ("null", "nolist", "noentry", "ok")


class CaseFailure(Exception):
    pass


def pattern(size):
    return bytes(((i * 17 + 3) & 0xFF) for i in range(size))


BUF_PATTERN = pattern(BUF_SIZE)


class Case:
    """One host: the string, the two resolver results, the text and the fallback answers."""

    def __init__(self, machine, host=b"d2.example.com", scanned=0, first="ok", second="ok",
                 text=b"10.0.0.1", address=0x0100A8C0, last_error=NOT_INITIALISED, wsa=1):
        self.host = host
        self.scanned = scanned
        self.first = first
        self.second = second
        self.text = text
        self.address = address
        self.last_error = last_error
        self.wsa = wsa
        self.host_block = machine.alloc(len(host) + 8)
        self.text_block = machine.alloc(len(text) + 8)
        self.first_block, self.first_list, self.first_entry = self._blocks(machine)
        self.second_block, self.second_list, self.second_entry = self._blocks(machine)

    def _blocks(self, machine):
        return machine.alloc(HOSTENT_SIZE), machine.alloc(LIST_SIZE), machine.alloc(ENTRY_SIZE)

    def _entry(self, machine, shape, block, block_list, block_entry):
        if shape == "null":
            return
        machine.mu.mem_write(block, pattern(HOSTENT_SIZE))
        machine.w32(block + HOSTENT_LIST, 0 if shape == "nolist" else block_list)
        if shape == "nolist":
            return
        machine.mu.mem_write(block_list, pattern(LIST_SIZE))
        machine.w32(block_list, 0 if shape == "noentry" else block_entry)
        if shape == "noentry":
            return
        machine.mu.mem_write(block_entry, pattern(ENTRY_SIZE))
        machine.w32(block_entry, self.address)

    def arm(self, machine):
        """Seed the host, the resolver results, the text and the static buffer."""
        machine.mu.mem_write(self.host_block, self.host + b"\0")
        machine.mu.mem_write(self.text_block, self.text + b"\0")
        self._entry(machine, self.first, self.first_block, self.first_list, self.first_entry)
        self._entry(machine, self.second, self.second_block, self.second_list, self.second_entry)
        machine.mu.mem_write(BUFFER, BUF_PATTERN)


def copied(case, claim=None):
    """How many bytes the copy loop moves on the copy path, the NUL included."""
    if claim == "copy_dropped":
        return 0
    if claim == "copy_stops_early":
        return 1
    return len(case.text) + 1


def want_buffer(case, count, claim=None):
    """The static buffer after the call: the pattern, with `count` bytes of text over it."""
    out = bytearray(BUF_PATTERN)
    if count:
        start = 1 if claim == "buffer_address_wrong" else 0
        out[start:start + count] = (case.text + b"\0")[:count]
    return bytes(out)


def simulate(case, claim=None):
    """The calls one host makes, the answer, EDX and the buffer afterwards.

    EDX is checked only on the copy path, where the loop leaves it one past the
    last byte; the other paths leave it wherever the last call put it.
    """
    events = []
    scanned = 3 if claim == "scanned_value_wrong" else case.scanned
    if claim != "sscanf_call_dropped":
        fmt = FORMAT + 4 if claim == "format_arg_wrong" else FORMAT
        scan = 0 if claim == "scan_arg_wrong" else case.host_block
        events.append(("scan", fmt, scan, scanned))
    if scanned == QUAD_SCANNED and claim != "quad_test_dropped":
        answer = 0 if claim == "quad_answer_wrong" else case.host_block
        return events, answer, None, want_buffer(case, 0)

    if claim != "lookup_call_dropped":
        events.append(("lookup", 0 if claim == "lookup_arg_wrong" else case.host_block))
    dropped = claim in ("first_hostent_test_dropped", "first_list_test_dropped", "first_entry_test_dropped")
    if case.first == "ok" or dropped:
        text = case.address + 1 if claim == "address_arg_wrong" else case.address
        if claim != "address_string_call_dropped":
            events.append(("address_string", text))
        return copy_out(events, case, claim, cleanup=False)

    if claim != "last_error_call_dropped":
        events.append(("last_error", case.last_error))
    wanted = 0x276E if claim == "last_error_value_wrong" else NOT_INITIALISED
    if case.last_error != wanted and claim != "last_error_test_dropped":
        return events, 0, None, want_buffer(case, 0)
    if claim != "wsa_call_dropped":
        events.append(("wsa_start", case.wsa))
    if case.wsa and claim != "wsa_test_dropped":
        if claim != "second_lookup_dropped":
            events.append(("lookup", case.host_block))
        dropped = claim in ("second_hostent_test_dropped", "second_list_test_dropped", "second_entry_test_dropped")
        if case.second == "ok" or dropped:
            text = case.address + 1 if claim == "address_arg_wrong" else case.address
            if claim != "address_string_call_dropped":
                events.append(("address_string", text))
            return copy_out(events, case, claim, cleanup=True)
        if claim != "cleanup_after_failure_dropped":
            events.append(("teardown",))        # a second result with no address tears down
    return events, 0, None, want_buffer(case, 0)


def copy_out(events, case, claim, cleanup):
    """The shared tail: the text into the static buffer, then the answer and the teardown."""
    count = copied(case, claim)
    shift = 1 if claim == "buffer_address_wrong" else 0
    if cleanup and claim != "cleanup_after_copy_dropped":
        events.append(("teardown",))
    answer = case.host_block if claim == "answer_is_host" else BUFFER
    return events, answer, BUFFER + count + shift, want_buffer(case, count, claim)


def entry_stack():
    """The ESP machine.call starts FUN_0040e0d0 at."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - ENTRY_BYTES


class World:
    """The rig: the scan, the resolver, the error, the startup wrapper, the text and the teardown."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        self.lookups = 0
        machine.hook(SCAN, self.on_scan, 0)          # cdecl: the caller's ADD ESP,0x18 pops the six
        machine.hook(LOOKUP, self.on_lookup, 1)      # Winsock is stdcall: the callee pops
        machine.hook(LAST_ERROR, self.on_last_error, 0)
        machine.hook(WSA_START, self.on_wsa_start, 0)
        machine.hook(ADDRESS_STRING, self.on_address_string, 1)
        machine.hook(TEARDOWN, self.on_teardown, 0)

    def reset(self, case):
        self.events = []
        self.case = case
        self.lookups = 0
        self.buffer_at_teardown = None
        case.arm(self.machine)

    def on_scan(self, machine):
        self.events.append(("scan", machine.arg(1), machine.arg(0), self.case.scanned))
        return self.case.scanned

    def on_lookup(self, machine):
        self.lookups += 1
        self.events.append(("lookup", machine.arg(0)))
        return self._block(self.case.first if self.lookups == 1 else self.case.second)

    def _block(self, shape):
        if shape == "null":
            return 0
        return self.case.first_block if self.lookups == 1 else self.case.second_block

    def on_last_error(self, machine):
        self.events.append(("last_error", self.case.last_error))
        return self.case.last_error

    def on_wsa_start(self, machine):
        self.events.append(("wsa_start", self.case.wsa))
        return self.case.wsa

    def on_address_string(self, machine):
        self.events.append(("address_string", machine.arg(0)))
        return self.case.text_block

    def on_teardown(self, machine):
        self.buffer_at_teardown = bytes(machine.read(BUFFER, BUF_SIZE))
        self.events.append(("teardown",))
        return 0


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [f"{v & 0xFFFFFFFF:#x}" for v in event[1:]])
                           + ")" for event in events) + "]"


def verify(machine, world, case, claim=None):
    """One real host against the model, or against a bent model when claimed."""
    world.reset(case)
    want_events, want_answer, want_edx, want_buf = simulate(case, claim)
    diffs = []
    answer = machine.call(FUNC, ecx=case.host_block, limit=CALL_LIMIT)
    mu = machine.mu
    if world.events != want_events:
        diffs.append(f"the calls were {show(world.events)}, the model wants {show(want_events)}")
    if answer != want_answer & 0xFFFFFFFF:
        diffs.append(f"EAX left at {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    for name, register in (("EBP", UC_X86_REG_EBP), ("ESI", UC_X86_REG_ESI), ("EDI", UC_X86_REG_EDI)):
        got = mu.reg_read(register)
        if got:
            diffs.append(f"{name} left at {got:#x}, the model wants 0x0")
    if want_edx is not None:
        got = mu.reg_read(UC_X86_REG_EDX)
        if got != want_edx & 0xFFFFFFFF:
            diffs.append(f"EDX left at {got:#x}, the model wants {want_edx & 0xFFFFFFFF:#x}")
    left = mu.reg_read(UC_X86_REG_ESP)
    want_esp = entry_stack() + ENTRY_BYTES + (4 if claim == "ret_word_wrong" else 0)
    if left != want_esp:
        diffs.append(f"ESP left at {left:#x}, the model wants {want_esp:#x}")
    if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
    if world.buffer_at_teardown is not None and world.buffer_at_teardown != want_buf:
        diffs.append(f"the buffer at {BUFFER:#x} holds "
                     f"{world.buffer_at_teardown[:12].hex()} when the teardown runs; "
                     f"the model wants {want_buf[:12].hex()} there (the copy runs before "
                     f"the successful retry's teardown)")
    got_buf = machine.read(BUFFER, BUF_SIZE)
    if got_buf != want_buf:
        diffs.append(f"the buffer at {BUFFER:#x} holds {got_buf[:12].hex()}, the model wants "
                     f"{want_buf[:12].hex()}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases(machine):
    """The cases that pin each part of the reading."""
    return [
        Case(machine, host=b"1.2.3.4", scanned=QUAD_SCANNED),          # a dotted quad, scanned 4
        Case(machine, host=b"1.2.3.4", scanned=3),                     # the same host, scanned 3
        Case(machine, scanned=1, first="ok"),                          # scanned 1, resolved at once
        Case(machine, scanned=5, first="ok", text=b"255.255.255.255"), # scanned 5, a long text
        Case(machine, first="ok", text=b""),                           # an empty text
        Case(machine, first="ok", address=0x7F000001, text=b"127.0.0.1"),   # another address word
        Case(machine, first="null", second="ok"),                      # the fallback, second result good
        Case(machine, first="null", second="null", text=b"192.0.2.9"), # the fallback, both fail
        Case(machine, first="nolist", second="ok"),                    # no address list on the first
        Case(machine, first="noentry", second="nolist"),               # no entry, then no list
        Case(machine, first="null", last_error=0x276E),                # the error is not 10093
        Case(machine, first="null", last_error=0),                     # no error at all
        Case(machine, first="null", wsa=0),                            # the startup wrapper fails
        Case(machine, first="null", wsa=1, second="noentry"),          # the second result has no entry
        Case(machine, scanned=2, first="ok", text=b"hostalias"),       # a text with no dot
        Case(machine, scanned=0, first="noentry", second="ok", address=0xC0A80101),
    ]


def random_cases(rng, machine, count):
    """Hosts of other shapes, results, texts and fallback answers."""
    cases = []
    for _ in range(count):
        length = rng.randrange(0, 14)
        cases.append(Case(machine,
                          host=bytes(rng.randrange(0x61, 0x7B) for _ in range(length)) or b"h",
                          scanned=rng.randrange(0, 7),
                          first=rng.choice(SHAPES),
                          second=rng.choice(SHAPES),
                          text=bytes(rng.randrange(0x30, 0x3A) for _ in range(rng.randrange(0, 16))),
                          address=rng.randrange(0, 1 << 32),
                          last_error=rng.choice((0, NOT_INITIALISED, 0x276E, 0x2745)),
                          wsa=rng.randrange(2)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    return (f"host {case.host!r}, scanned {case.scanned}, first {case.first}, second {case.second}, "
            f"text {case.text!r}, error {case.last_error:#x}, startup {case.wsa}")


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


if __name__ == "__main__":
    main()