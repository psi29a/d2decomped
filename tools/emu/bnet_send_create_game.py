#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_0044A400: bnet_send_create_game — the MCP 0x03 CREATEGAME sender.

# gaps-runs: 0044a400

    cd tools/emu && .venv/bin/python bnet_send_create_game.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x44A400 0x44A4E0`, 2026-12-24;
docs/design/battlenet.md:145 "03 CREATEGAME 0x44a400" and mcp-connect.md:148):
ECX the record, DX a word, no stack arguments, a plain RET. It publishes 0
through FUN_00449bf0 (which writes DAT_0079929c), builds a ten-byte frame in
its own locals — byte 3 at +0, the DX word at +1..+2, the dword at record
+0x40 at +3..+6 and the bytes at record +0x44/+0x45/+0x46 at +7..+9 — keeps
the DX word as the request id in DAT_00798f8c, then appends the three
NUL-terminated strings at record +0, +0x10 and +0x20 after the frame with
FUN_0044a170 (each call's limit is 0x400; each grows the length word at
[EBP-4] by its size with its NUL and returns the byte after it). The total
plus 0xA is compared against 0xFFFF: below it, DAT_00798fb0 is cleared and
FUN_006bc8a0 sends (the connection from DAT_00798fb4, the frame base at
EBP-0x410, the length) with its answer returned; at or above it the abort
trio fires — the line 0xC1 through FUN_00408090, the empty string at
0x6cc837 through FUN_00408a60 and FUN_00681e09(-1). Sole caller
FUN_0043fe40 (out-of-scope.tsv, Battle.net). Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x44A400 0x44A4E0 /tmp/d.txt

The appender is a recorded stand-in with one documented deviation: it copies
faithfully but does not enforce the 0x400 limit (the real callee would take
the same trio at its own line 0x26), and it adds a per-append surplus to the
length word only — emu's stack holds barely 4 KB above this frame, so a
total reaching 0xFFFF is otherwise unreachable and this function's own
threshold check would stay dead. The send stand-in captures the first ten
buffer bytes, which the real code wrote from the record before any hook ran,
so the frame layout is observable. DAT_00798f8c, DAT_00798fb0 and
DAT_0079929c are real memory: the request-id store, the token clear and the
publish value are checked after every run.

Checks game.exe only: d2d has no realm client (mcp-connect.md).
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "publish_value_not_zero",
    "packet_id_not_three",
    "request_word_wrong",
    "frame_dword_offset_wrong",
    "triple_bytes_wrong",
    "request_id_global_not_stored",
    "token_not_cleared",
    "append_slots_wrong",
    "append_order_reversed",
    "append_limit_not_400",
    "sent_length_missing_header",
    "fatal_threshold_off",
    "esi_clobbered",
    "edi_clobbered",
)

FUNC = 0x44A400
NAME = "bnet_send_create_game"
PUBLISH = 0x449BF0                # publish_arg_79929c(value; ret 4): writes DAT_0079929c, returns the value
APPEND = 0x44A170                 # (ECX string, EDX length word, EDI destination; stack limit; ret 4)
SEND = 0x6BC8A0                   # (connection, buffer, length; ret 0xC): sends one MCP packet
ASSERT_CALLER = 0x408090          # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60           # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09           # ends emulation for real via Fatal below
ABORT_LINE = 0xC1                 # this frame's own threshold, source line 193
ERROR_FILE = 0x6CC837             # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A        # what the assert hook hands back to the report
FRAME_SIZE = 0xA                  # ADD EAX,0xa at 0x44a493: the header rides along with the strings
LENGTH_LIMIT = 0xFFFF             # CMP EAX,0xffff at 0x44a496: at or above it the trio fires
APPENDER_LIMIT = 0x400            # the limit each of the three appends is given
PUBLISH_GLOBAL = 0x79929C         # where publish_arg_79929c writes its argument
REQUEST_ID_GLOBAL = 0x798F8C      # the request id the replies compare against (a word)
TOKEN_GLOBAL = 0x798FB0           # cleared just before the send
CONNECTION_GLOBAL = 0x798FB4      # the realm connection the send carries
REQUEST_PLANTED = 0xBEEF          # what DAT_00798f8c holds before every run
TOKEN_PLANTED = 0xF0F0F0F0        # what DAT_00798fb0 holds before every run
STRING_OFFSETS = (0x0, 0x10, 0x20)   # the three strings inside the record
FIELD_OFFSET = 0x40               # the frame's dword comes from here
TRIPLE_OFFSET = 0x44              # the frame's last three bytes come from here
SENTINEL_SI = 0xE51E51E5          # ESI and EDI are pushed at entry and restored on every path
SENTINEL_DI = 0xD1D1D1D1


def label_for(address, names):
    """The planted buffers become names; anything else stays an address."""
    if address in names:
        return names[address]
    return f"{address & 0xFFFFFFFF:#x}"


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


def base():
    """The stack top machine.call starts at; this function takes no stack arguments."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


def frame_pointers():
    """No stack arguments: E0 is base() - 4 and PUSH EBP puts EBP at base() - 8.

    The length word sits at [EBP-4], the appended strings start right after
    the ten-byte frame at EBP-0x406, and the send carries the buffer at
    EBP-0x410.
    """
    entry_ebp = base() - 8
    return entry_ebp - 4, entry_ebp - 0x406, entry_ebp - 0x410


class Rig:
    """Every callee recorded; the appender copies faithfully and grows the length word."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.names = {}            # address -> label of the planted buffers
        self.ptrs = {}             # the case's planted addresses
        self.case = None           # the case being verified
        self.appends_seen = 0
        machine.hook(PUBLISH, self.on_publish, 1)
        machine.hook(APPEND, self.on_append, 1)
        machine.hook(SEND, self.on_send, 3)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def on_publish(self, machine):
        value = machine.arg(0)
        machine.w32(PUBLISH_GLOBAL, value)      # the real callee writes DAT_0079929c
        self.events.append(("publish", value))
        return value

    def on_append(self, machine):
        source = machine.mu.reg_read(UC_X86_REG_ECX)
        length_word = machine.mu.reg_read(UC_X86_REG_EDX)
        destination = machine.mu.reg_read(UC_X86_REG_EDI)
        limit = machine.arg(0)
        text = self.machine.cstr(source)
        size = len(text) + 1
        surplus = self.case.surplus[self.appends_seen] if self.appends_seen < len(self.case.surplus) else 0
        self.appends_seen += 1
        total = (self.machine.r32(length_word) + size + surplus) & 0xFFFFFFFF
        self.machine.w32(length_word, total)    # the real callee adds size; the surplus keeps 0xFFFF reachable
        self.machine.mu.mem_write(destination, text.encode() + b"\0")
        self.events.append(("append", source, length_word, destination, limit))
        return (destination + size) & 0xFFFFFFFF   # "returns the byte after it"

    def on_send(self, machine):
        connection = machine.arg(0)
        buffer = machine.arg(1)
        length = machine.arg(2)
        header = bytes(self.machine.read(buffer, FRAME_SIZE))
        self.events.append(("send", label_for(connection, self.names), buffer, length, header))
        return self.case.send_result

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                        # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One run: the record's strings and fields, the DX word and the results."""

    def __init__(self, strings=("alpha", "beta", "gamma"), dx=0x234,
                 field_dword=0xDEADBEEF, triple=(1, 2, 3), surplus=(0, 0, 0),
                 send_result=1):
        self.strings = tuple(strings)
        self.dx = dx & 0xFFFF
        self.field_dword = field_dword
        self.triple = tuple(triple)
        self.surplus = tuple(surplus)
        self.send_result = send_result

    def arm(self, machine, rig):
        """Plant the record and the connection global; return every address."""
        record = machine.alloc(0x50)
        for offset, text in zip(STRING_OFFSETS, self.strings):
            data = text.encode("latin-1")
            machine.mu.mem_write(record + offset, data + b"\0")
        machine.w32(record + FIELD_OFFSET, self.field_dword)
        for index, byte_value in enumerate(self.triple):
            machine.mu.mem_write(record + TRIPLE_OFFSET + index, bytes([byte_value & 0xFF]))
        connection = machine.alloc(16)
        rig.names[record] = "record"
        rig.names[connection] = "conn"
        return {"record": record, "conn": connection}


def plan(case, rig, mutation=None):
    """The events, EAX, ESP and the three globals a real run must produce.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    length_word, strings_start, buffer = frame_pointers()
    record = rig.ptrs["record"]
    totals = []
    running = 0
    for index, text in enumerate(case.strings):
        running += len(text.encode("latin-1")) + 1 + case.surplus[index]
        totals.append(running)
    total = totals[-1] if totals else 0

    publish_value = 0 if mutation != "publish_value_not_zero" else 1
    events = [("publish", publish_value)]

    id_word = case.dx
    if mutation == "request_word_wrong":
        id_word ^= 0x5555                          # the model reads a different word
    dword_bytes = case.field_dword.to_bytes(4, "little")
    triple_bytes = bytes(byte & 0xFF for byte in case.triple)
    if mutation == "frame_dword_offset_wrong":
        dword_bytes = (0).to_bytes(4, "little")    # record+0x3c is planted zero
    if mutation == "triple_bytes_wrong":
        triple_bytes = bytes([case.triple[1] & 0xFF, case.triple[2] & 0xFF, 0])   # +0x47 reads zero
    id_byte = 2 if mutation == "packet_id_not_three" else 3
    header = bytes([id_byte, id_word & 0xFF, (id_word >> 8) & 0xFF]) + dword_bytes + triple_bytes

    slot_offsets = STRING_OFFSETS
    if mutation == "append_slots_wrong":
        slot_offsets = (STRING_OFFSETS[0], STRING_OFFSETS[1], 0x30)   # the third from elsewhere
    limit = 0x3FF if mutation == "append_limit_not_400" else APPENDER_LIMIT
    appends = []
    cursor = strings_start
    for index, offset in enumerate(slot_offsets):
        appends.append(("append", record + offset, length_word, cursor, limit))
        # the copy advances by the string with its NUL; a surplus rides on the length word only
        cursor += len(case.strings[index].encode("latin-1")) + 1
    if mutation == "append_order_reversed":
        appends = list(reversed(appends))
    events += appends

    total_plus_header = (total + FRAME_SIZE) & 0xFFFFFFFF
    length = total if mutation == "sent_length_missing_header" else total_plus_header
    fatal = (total_plus_header > LENGTH_LIMIT if mutation == "fatal_threshold_off"
             else total_plus_header >= LENGTH_LIMIT)   # the model sends at exactly 0xFFFF when bent

    # on the trio path the token is never touched; the claim pretends the send path leaves it too
    token_after = TOKEN_PLANTED if fatal or mutation == "token_not_cleared" else 0
    request_id_after = REQUEST_PLANTED if mutation == "request_id_global_not_stored" else id_word
    result = case.send_result
    esp = base()
    if fatal:
        events += [("assert", ABORT_LINE), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
    else:
        events.append(("send", label_for(rig.ptrs["conn"], rig.names), buffer, length, header))
    return events, result, esp, (publish_value, request_id_after, token_after), fatal, header


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, (str, bool, bytes))
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    rig.names = {}
    rig.case = case
    rig.appends_seen = 0
    ptrs = case.arm(machine, rig)
    rig.ptrs = ptrs
    machine.w32(CONNECTION_GLOBAL, ptrs["conn"])
    machine.w32(REQUEST_ID_GLOBAL, REQUEST_PLANTED)
    machine.w32(TOKEN_GLOBAL, TOKEN_PLANTED)
    machine.w32(PUBLISH_GLOBAL, 0xFFFFFFFF)
    want = plan(case, rig, claim)
    fatal_value = None
    try:
        machine.call(FUNC, ecx=ptrs["record"], edx=case.dx,
                     regs={"esi": SENTINEL_SI, "edi": SENTINEL_DI}, limit=200000)
    except Fatal as err:
        fatal_value = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    publish_now = machine.r32(PUBLISH_GLOBAL) & 0xFFFFFFFF
    request_now = machine.r32(REQUEST_ID_GLOBAL) & 0xFFFF
    token_now = machine.r32(TOKEN_GLOBAL) & 0xFFFFFFFF
    for name, got, expect in (("DAT_0079929c", publish_now, want[3][0] & 0xFFFFFFFF),
                              ("DAT_00798f8c", request_now, want[3][1] & 0xFFFF),
                              ("DAT_00798fb0", token_now, want[3][2] & 0xFFFFFFFF)):
        if got != expect:
            diffs.append(f"{name} is {got:#x}, the model wants {expect:#x}")
    if fatal_value is not None:
        if not want[4]:
            diffs.append("the run ended with the trio but the model wanted a send")
        elif fatal_value != -1:
            diffs.append(f"the exit carried {fatal_value:#x}, the model wants -1")
    else:
        if want[4]:
            diffs.append("the model expected the trio but the function returned")
        else:
            if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                diffs.append(f"the run stopped at {mu.reg_read(UC_X86_REG_EIP):#x}")
            eax = mu.reg_read(UC_X86_REG_EAX)
            if eax != want[1] & 0xFFFFFFFF:
                diffs.append(f"EAX left at {eax:#x}, the model wants {want[1] & 0xFFFFFFFF:#x}")
            esp = mu.reg_read(UC_X86_REG_ESP)
            if esp != want[2]:
                diffs.append(f"ESP left at {esp:#x}, the model wants {want[2]:#x}")
            for name, register, sentinel in (("ESI", UC_X86_REG_ESI, SENTINEL_SI),
                                             ("EDI", UC_X86_REG_EDI, SENTINEL_DI)):
                expect = 0 if claim == f"{name.lower()}_clobbered" else sentinel
                got = mu.reg_read(register)
                if got != expect:
                    diffs.append(f"{name} left at {got:#x}, the model wants {expect:#x}")
            send_events = [event for event in rig.events if event[0] == "send"]
            if len(send_events) == 1 and send_events[0][4] != want[5]:
                diffs.append(f"the frame header was {send_events[0][4]!r}, the model wants {want[5]!r}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    base_size = 3 * 3                                   # "aa", "bb" and "cc" carry their NULs
    below_surplus = LENGTH_LIMIT - FRAME_SIZE - base_size - 1   # the total plus the header lands on 0xFFFE
    at_surplus = below_surplus + 1                      # one more byte lands exactly on 0xFFFF
    return [
        Case(),                                                       # the plain CREATEGAME packet
        Case(strings=("", "", "z"), dx=0),                            # empty strings and a zero request id
        Case(strings=("aa", "bb", "cc"), surplus=(below_surplus, 0, 0), send_result=0x77),
        Case(strings=("aa", "bb", "cc"), surplus=(at_surplus, 0, 0)),  # the threshold itself: the trio
        Case(strings=("q", "r", "s"), surplus=(0x500, 0, 0)),         # past the appender's limit; it sends anyway
    ]


def random_cases(rng, count):
    """Strings, words and surpluses of their own."""
    alphabet = ["", "a", "zz", "abcd", "abcdefghijklmn", " realm ", "x"]
    cases = []
    for _ in range(count):
        strings = tuple(rng.choice(alphabet) for _ in STRING_OFFSETS)
        base_size = sum(len(text) + 1 for text in strings)
        surplus = (0, 0, 0)
        if rng.randrange(3) == 0:                 # sometimes walk the threshold from below or above
            target = LENGTH_LIMIT - FRAME_SIZE - base_size + rng.choice([-1, 0, 1])
            surplus = (max(target, 0), 0, 0)
        cases.append(Case(
            strings=strings,
            dx=rng.randrange(1 << 16),
            field_dword=rng.getrandbits(32),
            triple=(rng.getrandbits(8), rng.getrandbits(8), rng.getrandbits(8)),
            surplus=surplus,
            send_result=rng.randrange(1 << 24)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    sizes = [len(text.encode("latin-1")) + 1 for text in case.strings]
    return (f"strings {case.strings!r} sizes {sizes}, dx {case.dx:#04x}, "
            f"surplus {case.surplus[0]}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()