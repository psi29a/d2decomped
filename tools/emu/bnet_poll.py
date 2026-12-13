# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00441500 (bnet_poll) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python bnet_poll.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00441500

FUN_00441500 (0x441500..0x44199c) is one poll of the battle.net client. It
takes one stack word it never reads (`ret 4`) and answers 1 when it did work,
0 when it did not.

It starts with a 20-byte local: `SetRect` fills it from four constants, then
`FUN_004f97b0` looks at it and the word at `0x77bc18` or `0x77bc14` goes to
`FUN_004f9160`. With the state word at `0x77bbe4` equal to 2 and the pending
word at `0x77bbf0` nonzero, the tick less that word decides: within 0x7530 the
poll carries on, past it the state goes to 0, `FUN_00524a30(0x1415)` and
`FUN_0043fb50` report the timeout and the pending word clears.

`FUN_00447a10` OR-ed with `FUN_00449b70` is the work flag kept in the stack
frame, and the state word picks a block:

* state 1 reads a packet word from `FUN_00449bd0`, drops it when zero or when
  it is not the peer word at `0x77bbdc`, and switches on `FUN_00449c00` with
  the limit 0x20 and the map at `0x441a60`. Command 0 raises the serial word at
  `0x70cd60` by one, skipping a wrap to zero, stores it as the new peer word,
  calls `FUN_0044a4e0` and the interface word at `+0x34` with the empty string.
  The other commands only report a string id.
* state 2 does the same read and peer test, then switches with the limit 0x7d
  and the map at `0x4419cc`. Command 0 is the accept: it stores 3 at
  `client + 0x19`, the word from `FUN_00449be0` at `+0x1d`, the dword from
  `FUN_00449de0` at `+0x229`, copies the string from `FUN_00449bc0` to `+0x37`,
  sets the word at `0x77bda0`, calls the interface word at `+0x3c` and then
  `FUN_004f9160` and `FUN_004f9190`, and answers 1 from there. The other
  commands clear the state and report; three of them pick the string id from a
  client byte.
* state 3 reads the packet from `FUN_00449d50` and switches on the word at
  `+4`: the peer word runs commands 0x33, 0x32 and the two fallbacks, the word
  at `0x77bbe0` runs `FUN_00442eb0`.

The tail runs three timers against the tick: `0x77bdc0` with 0x3a98, which also
calls the interface word at `+0x30` and `FUN_004413e0`, `0x77bdbc` with 0x3a98
while the state is 3 (`FUN_00445020`) and `0x77bdb8` with 0x3e8
(`FUN_00442e00`). Each that fires adds its wrapped difference to its word and
raises the work flag. `FUN_0043e3a0` closes the poll. With no timer fired the
poll answers 0; with the work flag set it returns to the state dispatch, so one
call can run the blocks twice.

The oracle hooks the two helpers behind the local, the tick import, the work
flags, the packet readers, the report helpers, the interface vtable and the
timer callees. The two command tables are read out of the image. The fixed
cases cover the four states, both command tables and their limits, the serial
wrap, the accept path, each timer on its boundary, the mask that skips the ask,
the loop back and the pending timeout. The planted bugs drop the packet and peer
tests, both table indexes and both over-limit ids, the serial wrap and its two
stores, the interface call, the accept stores and the name copy, the three timer
thresholds and the timer store, the client mask, the work flag, the poll close
and the state clear.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x441500
GLOBAL_STATE = 0x77BBE4
GLOBAL_PEER = 0x77BBDC
GLOBAL_OTHER = 0x77BBE0
GLOBAL_PENDING = 0x77BBF0
GLOBAL_SERIAL = 0x70CD60
GLOBAL_TICK_A = 0x77BDC0
GLOBAL_TICK_B = 0x77BDBC
GLOBAL_TICK_C = 0x77BDB8
GLOBAL_READY = 0x77BDA0
GLOBAL_LINK_A = 0x77BC14
GLOBAL_LINK_B = 0x77BC18
GLOBAL_CLIENT = 0x77BBD8
GLOBAL_INTERFACE = 0x77B09C
GLOBALS = (GLOBAL_STATE, GLOBAL_PEER, GLOBAL_OTHER, GLOBAL_PENDING, GLOBAL_SERIAL,
           GLOBAL_TICK_A, GLOBAL_TICK_B, GLOBAL_TICK_C, GLOBAL_READY,
           GLOBAL_LINK_A, GLOBAL_LINK_B, GLOBAL_CLIENT, GLOBAL_INTERFACE)

SET_RECT = 0x6CC498
GET_TICK_COUNT = 0x6CC260
PEEK_LOCAL = 0x4F97B0
SEND_LOCAL = 0x4F9160
CLOSE_LOCAL = 0x4F9190
WORK_A = 0x447A10
WORK_B = 0x449B70
REPORT_ID = 0x524A30
REPORT_TEXT = 0x43FB50
HAVE_PACKET = 0x449B30
READ_PACKET = 0x449D50
READ_COMMAND = 0x449C00
READ_OPCODE = 0x449BD0
FILL_WORD = 0x449BE0
FILL_DWORD = 0x449DE0
FILL_NAME = 0x449BC0
DROP_PACKET = 0x449D60
CLOSE_ONE = 0x442C20
CLOSE_TWO = 0x442B90
CLOSE_THREE = 0x442EB0
ASK_ONE = 0x443130
ASK_TWO = 0x4413E0
POLL_NAME = 0x44A4E0
TIMER_A = 0x445020
TIMER_C = 0x442E00
CLOSE_POLL = 0x43E3A0
REPORT_FORMAT = 0x43DAF0

CLIENT_WORD_19 = 0x19
CLIENT_WORD_1D = 0x1D
CLIENT_DWORD_229 = 0x229
CLIENT_TEXT_37 = 0x37
CLIENT_WORD_1EF = 0x1EF
CLIENT_BYTE_22D = 0x22D
CLIENT_BYTE_3C2 = 0x3C2
CLIENT_WORD_245 = 0x245
CLIENT_WORD_1F = 0x1F
PACKET_HEAD = 0x0
PACKET_WORD = 0x4
IFACE_SEND = 0x30
IFACE_REPORT = 0x34
IFACE_ACCEPT = 0x3C

HEAP_BASE = 0x20000000
CLIENT = HEAP_BASE
IFACE = HEAP_BASE + 0x1000
NAME_SOURCE = HEAP_BASE + 0x2000
PACKET = HEAP_BASE + 0x3000

EMPTY_STRING = 0x6CC837
LIMIT_PENDING = 0x7530
LIMIT_A = 0x3A98
LIMIT_C = 0x3E8
STATE_TWO = 2
STATE_THREE = 3
LIMIT_ONE = 0x20
LIMIT_TWO = 0x7D
COMMAND_ONE = 0x33
COMMAND_TWO = 0x32
REPORT_VALUE = 0x1234
ACCEPT_TAG = 3
READY_MARK = 1

TABLE_ONE_ADDR = 0x44199C
TABLE_ONE_MAP = 0x4419CC
TABLE_TWO_ADDR = 0x441A4C
TABLE_TWO_MAP = 0x441A60
TABLE_ONE_SIZE = 12
TABLE_TWO_SIZE = 5

ACCEPT_TARGET = 0x44190C
SERIAL_TARGET = 0x4417B7
FLAG_TWO_TARGET = 0x4416CE
FLAG_TWO_TARGET_B = 0x4416F6
FLAG_THREE_TARGET = 0x44171F
ONE_IDS = {0x441813: 0x1411, 0x44181A: 0x1412, 0x441821: 0x1413, 0x441828: 0x1414}
TWO_IDS = {0x4416B0: 0x1428, 0x4416A6: 0x1427, 0x4416BA: 0x1429, 0x4416C4: 0x142A,
           0x441747: 0x1426, 0x441751: 0x2775, 0x44175B: 0x2776, 0x441765: 0x1415}
TIMEOUT_ID = 0x1415
TIMEOUT_ID_WRONG = 0x1416

MUTATIONS = (
    "packet_check_dropped",
    "opcode_zero_dropped",
    "peer_compare_dropped",
    "one_index_wrong",
    "one_id_wrong",
    "two_index_wrong",
    "two_id_wrong",
    "serial_wrap_dropped",
    "serial_store_dropped",
    "peer_store_dropped",
    "poll_name_dropped",
    "report_call_dropped",
    "accept_tag_dropped",
    "accept_word_dropped",
    "accept_dword_dropped",
    "accept_name_dropped",
    "accept_ready_dropped",
    "accept_close_dropped",
    "pending_limit_wrong",
    "pending_store_dropped",
    "timer_a_limit_wrong",
    "timer_a_store_dropped",
    "timer_b_limit_wrong",
    "timer_c_limit_wrong",
    "client_mask_wrong",
    "work_flag_lost",
    "close_poll_dropped",
    "state_clear_dropped",
)


class Case:
    """One poll: the globals, the answers and the client bytes."""

    def __init__(self, **fields):
        self.state = fields.get("state", 0)
        self.peer = fields.get("peer", 0x22)
        self.other = fields.get("other", 0x33)
        self.pending = fields.get("pending", 0)
        self.serial = fields.get("serial", 0x21)
        self.tick = fields.get("tick", 0x100000)
        self.timer_a = fields.get("timer_a", 0)
        self.timer_b = fields.get("timer_b", 0)
        self.timer_c = fields.get("timer_c", 0)
        self.work_a = fields.get("work_a", 0)
        self.work_b = fields.get("work_b", 0)
        self.have = fields.get("have", 1)
        self.opcode = fields.get("opcode", 0x22)
        self.command = fields.get("command", 0)
        self.peer_field = fields.get("peer_field", 0)
        self.head_field = fields.get("head_field", 0)
        self.fill_word = fields.get("fill_word", 0x77)
        self.fill_dword = fields.get("fill_dword", 0x88)
        self.name = fields.get("name", b"karla")
        self.flags = fields.get("flags", 0x11)
        self.byte = fields.get("byte", 1)
        self.flag_byte = fields.get("flag_byte", 1)
        self.interface = fields.get("interface", 1)
        self.peek = fields.get("peek", 1)
        self.label = fields.get("label", "case")


def read_tables(machine):
    """The two command tables, straight out of the image."""
    one = tuple(int.from_bytes(machine.read(TABLE_ONE_ADDR + 4 * i, 4), "little")
                for i in range(TABLE_ONE_SIZE))
    map_one = tuple(machine.read(TABLE_ONE_MAP, LIMIT_TWO + 1))
    two = tuple(int.from_bytes(machine.read(TABLE_TWO_ADDR + 4 * i, 4), "little")
                for i in range(TABLE_TWO_SIZE))
    map_two = tuple(machine.read(TABLE_TWO_MAP, LIMIT_ONE + 1))
    return (one, map_one, two, map_two)


class Rig:
    """Run FUN_00441500 in the emulator with every callee hooked."""

    def __init__(self, machine):
        self.e = machine
        self.calls = []
        for addr, handler, nstack in (
                (PEEK_LOCAL, self.peek_local, 1),
                (SEND_LOCAL, self.send_local, 1),
                (CLOSE_LOCAL, self.close_local, 0),
                (WORK_A, self.work_a, 0),
                (WORK_B, self.work_b, 0),
                (REPORT_ID, self.report_id, 0),
                (REPORT_TEXT, self.report_text, 0),
                (HAVE_PACKET, self.have_packet, 0),
                (READ_PACKET, self.read_packet, 0),
                (READ_COMMAND, self.read_command, 0),
                (READ_OPCODE, self.read_opcode, 0),
                (FILL_WORD, self.fill_word, 0),
                (FILL_DWORD, self.fill_dword, 0),
                (FILL_NAME, self.fill_name, 0),
                (DROP_PACKET, self.drop_packet, 0),
                (CLOSE_ONE, self.close_one, 0),
                (CLOSE_TWO, self.close_two, 0),
                (CLOSE_THREE, self.close_three, 0),
                (ASK_ONE, self.ask_one, 0),
                (ASK_TWO, self.ask_two, 1),
                (POLL_NAME, self.poll_name, 1),
                (TIMER_A, self.timer_a, 0),
                (TIMER_C, self.timer_c, 0),
                (CLOSE_POLL, self.close_poll, 0)):
            machine.hook(addr, handler, nstack)
        self.iface_send = self.slot("iface_send")
        self.iface_report = self.slot("iface_report")
        self.iface_accept = self.slot("iface_accept")
        self.override(machine, GET_TICK_COUNT, "GetTickCount", self.tick_count)
        self.override(machine, SET_RECT, "SetRect", self.set_rect)

    def override(self, machine, iat, name, handler):
        stub = int.from_bytes(machine.mu.mem_read(iat, 4), "little")
        machine.slots[stub] = (name, handler)

    def slot(self, name):
        address = emu.STUB + 16 * (len(self.e.slots) + 1)
        self.e.slots[address] = (name, getattr(self, name))
        return address

    def reg(self, machine, name):
        from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX
        return machine.mu.reg_read(UC_X86_REG_ECX if name == "ecx" else UC_X86_REG_EDX)

    # ---- the hooks ----------------------------------------------------
    def peek_local(self, machine):
        self.calls.append(("PEEK",))
        return self.case.peek

    def send_local(self, machine):
        self.calls.append(("SEND", machine.arg(0)))
        return 0

    def close_local(self, machine):
        self.calls.append(("CLOSE_LOCAL",))
        return 0

    def work_a(self, machine):
        self.calls.append(("WORK_A",))
        return self.case.work_a

    def work_b(self, machine):
        self.calls.append(("WORK_B",))
        return self.case.work_b

    def report_id(self, machine):
        self.calls.append(("ID", self.reg(machine, "ecx")))
        return REPORT_VALUE

    def report_text(self, machine):
        self.calls.append(("TEXT", self.reg(machine, "ecx"), self.reg(machine, "edx")))
        return 0

    def have_packet(self, machine):
        self.calls.append(("HAVE",))
        return self.case.have

    def read_packet(self, machine):
        self.calls.append(("PACKET",))
        return PACKET

    def read_command(self, machine):
        self.calls.append(("COMMAND",))
        return self.case.command

    def read_opcode(self, machine):
        self.calls.append(("OPCODE",))
        return self.case.opcode

    def fill_word(self, machine):
        self.calls.append(("FILL_WORD",))
        return self.case.fill_word

    def fill_dword(self, machine):
        self.calls.append(("FILL_DWORD",))
        return self.case.fill_dword

    def fill_name(self, machine):
        self.calls.append(("FILL_NAME",))
        return NAME_SOURCE

    def drop_packet(self, machine):
        self.calls.append(("DROP",))
        return 0

    def close_one(self, machine):
        self.calls.append(("CLOSE_ONE",))
        return 0

    def close_two(self, machine):
        self.calls.append(("CLOSE_TWO", self.reg(machine, "ecx")))
        return 0

    def close_three(self, machine):
        self.calls.append(("CLOSE_THREE", self.reg(machine, "ecx")))
        return 0

    def ask_one(self, machine):
        self.calls.append(("ASK_ONE",))
        return 0

    def ask_two(self, machine):
        self.calls.append(("ASK_TWO", machine.arg(0)))
        return 0

    def poll_name(self, machine):
        self.calls.append(("POLL_NAME", self.reg(machine, "ecx"), self.reg(machine, "edx"),
                           machine.arg(0)))
        return 0

    def timer_a(self, machine):
        self.calls.append(("TIMER_A",))
        return 0

    def timer_c(self, machine):
        self.calls.append(("TIMER_C",))
        return 0

    def close_poll(self, machine):
        self.calls.append(("CLOSE_POLL",))
        return 0

    def tick_count(self, machine):
        self.calls.append(("TICK",))
        return self.case.tick, 0

    def set_rect(self, machine):
        self.calls.append(("RECT", machine.arg(1), machine.arg(2), machine.arg(3),
                           machine.arg(4)))
        return 0, 5

    def iface_send(self, machine):
        self.calls.append(("IFACE_SEND", self.reg(machine, "ecx")))
        return 0, 0

    def iface_report(self, machine):
        self.calls.append(("IFACE_REPORT", self.reg(machine, "ecx"), self.reg(machine, "edx"),
                           machine.arg(0), machine.arg(1)))
        return 0, 2

    def iface_accept(self, machine):
        self.calls.append(("IFACE_ACCEPT", self.reg(machine, "ecx"), self.reg(machine, "edx")))
        return 0, 0

    # ---- the run ------------------------------------------------------
    def load(self, case):
        machine = self.e
        machine.w32(GLOBAL_STATE, case.state)
        machine.w32(GLOBAL_PEER, case.peer)
        machine.w32(GLOBAL_OTHER, case.other)
        machine.w32(GLOBAL_PENDING, case.pending)
        machine.w32(GLOBAL_SERIAL, case.serial)
        machine.w32(GLOBAL_TICK_A, case.timer_a)
        machine.w32(GLOBAL_TICK_B, case.timer_b)
        machine.w32(GLOBAL_TICK_C, case.timer_c)
        machine.w32(GLOBAL_READY, 0)
        machine.w32(GLOBAL_LINK_A, 0x5151)
        machine.w32(GLOBAL_LINK_B, 0x6262)
        machine.mu.mem_write(CLIENT, b"\0" * 0x400)
        machine.mu.mem_write(IFACE, b"\0" * 0x100)
        machine.w32(GLOBAL_CLIENT, CLIENT)
        machine.w32(GLOBAL_INTERFACE, IFACE if case.interface else 0)
        machine.w32(IFACE + IFACE_SEND, self.iface_send)
        machine.w32(IFACE + IFACE_REPORT, self.iface_report)
        machine.w32(IFACE + IFACE_ACCEPT, self.iface_accept)
        machine.w32(CLIENT + CLIENT_WORD_1EF, case.flags)
        machine.mu.mem_write(CLIENT + CLIENT_BYTE_22D, bytes([case.byte]))
        machine.mu.mem_write(CLIENT + CLIENT_BYTE_3C2, bytes([case.flag_byte]))
        machine.w32(PACKET + PACKET_HEAD, case.head_field)
        machine.w32(PACKET + PACKET_WORD, case.peer_field)
        machine.mu.mem_write(NAME_SOURCE, case.name + b"\0")
        self.calls = []
        self.case = case

    def run(self, case):
        self.load(case)
        answer = self.e.call(ADDR, 0)
        machine = self.e
        return (tuple(self.calls), answer,
                tuple(machine.r32(address) for address in GLOBALS),
                (machine.r32(CLIENT + CLIENT_WORD_19), machine.r32(CLIENT + CLIENT_WORD_1D),
                 machine.r32(CLIENT + CLIENT_DWORD_229)),
                bytes(machine.read(CLIENT + CLIENT_TEXT_37, 0x10)))


def model(case, mutation=None, tables=None):
    """What the poll leaves behind, as the fields the rig reads."""
    table_one, map_one, table_two, map_two = tables
    calls = []
    state = {"word": case.state, "peer": case.peer & 0xFFFF, "pending": case.pending,
             "serial": case.serial & 0xFFFF, "a": case.timer_a, "b": case.timer_b,
             "c": case.timer_c, "ready": 0}
    client = {"tag": 0, "word": 0, "dword": 0, "text": b""}

    def finish(answer):
        return (tuple(calls), answer,
                (state["word"], state["peer"], case.other, state["pending"], state["serial"],
                 state["a"], state["b"], state["c"], state["ready"], 0x5151, 0x6262,
                 CLIENT, IFACE if case.interface else 0),
                (client["tag"], client["word"], client["dword"]),
                client["text"][:0x10].ljust(0x10, b"\0"))

    def report(string_id, fmt=REPORT_FORMAT):
        calls.append(("ID", string_id))
        calls.append(("TEXT", REPORT_VALUE, fmt))

    calls.append(("RECT", 0x91, 0xB, 0x28F, 0x47))
    calls.append(("PEEK",))
    calls.append(("SEND", 0x6262 if case.peek else 0x5151))

    if state["word"] == STATE_TWO and case.pending:
        calls.append(("TICK",))
        elapsed = (case.tick - case.pending) & 0xFFFFFFFF
        limit = LIMIT_PENDING - 1 if mutation == "pending_limit_wrong" else LIMIT_PENDING
        if elapsed > limit:
            state["word"] = 0
            if mutation != "pending_store_dropped":
                state["pending"] = 0
            report(TIMEOUT_ID, 0)

    while True:
        calls.append(("WORK_A",))
        calls.append(("WORK_B",))
        work = (case.work_a | case.work_b) & 0xFFFFFFFF
        if mutation == "work_flag_lost":
            work = 0
        answered = 0
        if state["word"] - 1 == 0:
            block_one(calls, case, state, map_two, table_two, mutation, report)
        elif state["word"] - 2 == 0:
            answered = block_two(calls, case, state, client, map_one, table_one, mutation,
                                 report)
        elif state["word"] - 3 == 0:
            block_three(calls, case, state, mutation)
        if answered:
            return finish(1)

        calls.append(("TICK",))
        fired = False
        elapsed = (case.tick - state["a"]) & 0xFFFFFFFF
        limit = LIMIT_A + 1 if mutation == "timer_a_limit_wrong" else LIMIT_A
        if elapsed >= limit:
            if mutation != "timer_a_store_dropped":
                state["a"] = (state["a"] + elapsed) & 0xFFFFFFFF
            fired = True
            calls.append(("IFACE_SEND", IFACE))
            skip = bool(case.flags & 8) and bool(case.flags & 4)
            if mutation == "client_mask_wrong":
                skip = bool(case.flags & 8) or bool(case.flags & 4)
            if not skip:
                if case.byte:
                    calls.append(("HAVE",))
                value = 1 if case.byte and not case.have else 0
                calls.append(("ASK_TWO", value))
        if state["word"] == STATE_THREE:
            calls.append(("TICK",))
            elapsed = (case.tick - state["b"]) & 0xFFFFFFFF
            limit = LIMIT_A + 1 if mutation == "timer_b_limit_wrong" else LIMIT_A
            if elapsed >= limit:
                state["b"] = (state["b"] + elapsed) & 0xFFFFFFFF
                fired = True
                calls.append(("TIMER_A",))
        calls.append(("TICK",))
        elapsed = (case.tick - state["c"]) & 0xFFFFFFFF
        limit = LIMIT_C + 1 if mutation == "timer_c_limit_wrong" else LIMIT_C
        if elapsed >= limit:
            state["c"] = (state["c"] + elapsed) & 0xFFFFFFFF
            fired = True
            calls.append(("TIMER_C",))
        if mutation != "close_poll_dropped":
            calls.append(("CLOSE_POLL",))
        if not fired:
            return finish(0)
        if not work:
            return finish(1)


def block_one(calls, case, state, map_two, table_two, mutation, report):
    calls.append(("HAVE",))
    if not case.have and mutation != "packet_check_dropped":
        return
    calls.append(("OPCODE",))
    opcode = case.opcode & 0xFFFF
    if opcode == 0 and mutation != "opcode_zero_dropped":
        return
    if opcode != state["peer"] and mutation != "peer_compare_dropped":
        return
    calls.append(("COMMAND",))
    command = case.command
    if command > LIMIT_ONE:
        if mutation != "state_clear_dropped":
            state["word"] = 0
        report(TIMEOUT_ID_WRONG if mutation == "one_id_wrong" else 0x1414)
        return
    index = map_two[(command + 1) & 0x1F] if mutation == "one_index_wrong" else map_two[command]
    target = table_two[index]
    if target != SERIAL_TARGET:
        if mutation != "state_clear_dropped":
            state["word"] = 0
        report(ONE_IDS[target])
        return
    old = state["serial"]
    bumped = (old + 1) & 0xFFFF
    if bumped == 0 and mutation != "serial_wrap_dropped":
        bumped = 1
    state["serial"] = old if mutation == "serial_store_dropped" else bumped
    state["word"] = STATE_TWO
    if mutation != "poll_name_dropped":
        calls.append(("POLL_NAME", CLIENT + CLIENT_WORD_1F, CLIENT + CLIENT_WORD_245, bumped))
    state["peer"] = old if mutation == "peer_store_dropped" else bumped
    if mutation != "report_call_dropped":
        calls.append(("IFACE_REPORT", CLIENT + CLIENT_WORD_1F, CLIENT + CLIENT_WORD_245,
                      EMPTY_STRING, 0))


def block_two(calls, case, state, client, map_one, table_one, mutation, report):
    calls.append(("HAVE",))
    if not case.have and mutation != "packet_check_dropped":
        return False
    calls.append(("OPCODE",))
    opcode = case.opcode & 0xFFFF
    if opcode == 0 and mutation != "opcode_zero_dropped":
        return False
    if opcode != state["peer"] and mutation != "peer_compare_dropped":
        return False
    calls.append(("COMMAND",))
    command = case.command
    if command > LIMIT_TWO:
        if mutation != "state_clear_dropped":
            state["word"] = 0
        report(TIMEOUT_ID_WRONG if mutation == "two_id_wrong" else TIMEOUT_ID)
        return False
    index = map_one[(command + 1) & 0x7D] if mutation == "two_index_wrong" else map_one[command]
    target = table_one[index]
    if target == ACCEPT_TARGET:
        return accept(calls, case, state, client, mutation)
    if target == FLAG_TWO_TARGET:
        string_id = 0x5522 if case.flags & 0x20 else 0x14F4
    elif target == FLAG_TWO_TARGET_B:
        string_id = 0x5521 if case.flags & 0x20 else 0x14F3
    elif target == FLAG_THREE_TARGET:
        string_id = 0x2AB1 if case.flag_byte else 0x2AB2
    else:
        string_id = TWO_IDS[target]
    if mutation != "state_clear_dropped":
        state["word"] = 0
    report(string_id)
    return False


def accept(calls, case, state, client, mutation):
    if mutation != "accept_tag_dropped":
        client["tag"] = ACCEPT_TAG
    calls.append(("FILL_WORD",))
    if mutation != "accept_word_dropped":
        client["word"] = case.fill_word & 0xFFFF
    calls.append(("FILL_DWORD",))
    if mutation != "accept_dword_dropped":
        client["dword"] = case.fill_dword
    calls.append(("FILL_NAME",))
    if mutation != "accept_name_dropped":
        client["text"] = case.name
    if mutation != "accept_ready_dropped":
        state["ready"] = READY_MARK
    calls.append(("IFACE_ACCEPT", CLIENT + CLIENT_WORD_1F, CLIENT + CLIENT_WORD_245))
    calls.append(("SEND", 0))
    if mutation != "accept_close_dropped":
        calls.append(("CLOSE_LOCAL",))
    return True


def block_three(calls, case, state, mutation):
    calls.append(("HAVE",))
    if not case.have and mutation != "packet_check_dropped":
        return
    calls.append(("PACKET",))
    field = case.peer_field & 0xFFFF
    if field == 0:
        return
    if field != state["peer"]:
        if field == case.other & 0xFFFF:
            calls.append(("CLOSE_THREE", PACKET))
        calls.append(("DROP",))
        return
    calls.append(("COMMAND",))
    command = case.command
    if command == COMMAND_ONE:
        calls.append(("CLOSE_ONE",))
    elif command == COMMAND_TWO:
        calls.append(("ASK_ONE",))
        calls.append(("ASK_TWO", 1))
    elif case.head_field:
        calls.append(("CLOSE_ONE",))
    else:
        calls.append(("CLOSE_TWO", PACKET))
    calls.append(("DROP",))


def fixed_cases():
    """The cases that have to catch the planted bugs on their own."""
    return [
        Case(label="the state word is unknown"),
        Case(state=1, have=0, label="state 1 without a packet"),
        Case(state=1, opcode=0, label="state 1 with a zero opcode"),
        Case(state=1, opcode=0, peer=0, label="state 1 with a zero opcode and a zero peer"),
        Case(state=2, opcode=0, peer=0, command=0x2A, label="state 2 with a zero opcode"),
        Case(state=1, opcode=0x7F, label="state 1 with a foreign opcode"),
        Case(state=1, command=0x1F, label="state 1 command 0x1f"),
        Case(state=1, command=0x30, label="state 1 past the command limit"),
        Case(state=1, command=0, serial=0xFFFF, label="state 1 serial at the wrap"),
        Case(state=1, command=1, work_a=1, label="state 1 reports with work left"),
        Case(state=1, command=0, serial=0x40, work_a=1, label="state 1 stores a new peer"),
        Case(state=2, command=0x7E, label="state 2 past the command limit"),
        Case(state=2, opcode=0x7F, label="state 2 with a foreign opcode"),
        Case(state=2, command=0x1E, label="state 2 command 0x1e reads a client byte"),
        Case(state=2, command=0x2A, label="state 2 command 0x2a"),
        Case(state=2, command=0, label="state 2 command 0 accepts"),
        Case(state=2, command=0, name=b"", label="state 2 accepts an empty name"),
        Case(state=3, label="state 3 with an empty packet word"),
        Case(state=3, peer_field=0x22, head_field=1, command=0x40, label="state 3 with a head"),
        Case(state=3, peer_field=0x22, command=COMMAND_ONE, label="state 3 command 0x33"),
        Case(state=3, peer_field=0x22, command=COMMAND_TWO, label="state 3 command 0x32"),
        Case(state=3, peer_field=0x33, label="state 3 on the other word"),
        Case(state=3, peer_field=0x22, have=0, label="state 3 without a packet"),
        Case(timer_a=0x100000 - LIMIT_A, label="timer a on the boundary"),
        Case(timer_a=0x1000, flags=0xC, label="timer a fires with the mask set"),
        Case(timer_a=0x1000, flags=0x8, label="timer a with one mask bit"),
        Case(state=3, peer_field=0, timer_b=0x100000 - LIMIT_A, label="timer b on the boundary"),
        Case(timer_c=0x100000 - LIMIT_C, label="timer c on the boundary"),
        Case(state=2, pending=0x1000, label="the pending word times out"),
        Case(state=2, pending=0x100000 - LIMIT_PENDING, label="the pending word on the boundary"),
        Case(timer_a=0x1000, work_a=1, label="a timer fires with work left"),
    ]


def random_cases(rng, count):
    """Random states, commands and answers."""
    cases = []
    for _ in range(max(count, 0)):
        cases.append(Case(
            state=rng.randrange(0, 4),
            peer=rng.choice((0x00, 0x22, 0x7F, 0xFF)),
            other=rng.choice((0x00, 0x22, 0x33, 0x80)),
            pending=rng.choice((0, rng.randrange(0, 0x20000))),
            serial=rng.choice((0x00, 0x21, 0xFFFE, 0xFFFF)),
            tick=rng.randrange(0x10000, 0x200000),
            timer_a=rng.choice((0, rng.randrange(0, 0x40000))),
            timer_b=rng.choice((0, rng.randrange(0, 0x40000))),
            timer_c=rng.choice((0, rng.randrange(0, 0x40000))),
            work_a=rng.randrange(2),
            work_b=rng.randrange(2),
            have=rng.randrange(2),
            opcode=rng.choice((0x00, 0x22, 0x7F, 0xFF)),
            command=rng.randrange(0, 0x90),
            peer_field=rng.choice((0x00, 0x22, 0x33, 0x7F)),
            head_field=rng.randrange(2),
            fill_word=rng.randrange(0x10000),
            fill_dword=rng.randrange(0x100000),
            name=rng.choice((b"", b"karla", b"lyra", b"icarus")),
            flags=rng.randrange(0, 0x40),
            byte=rng.randrange(2),
            flag_byte=rng.randrange(2),
            peek=rng.randrange(2),
            label="random",
        ))
    return cases


def compare(number, case, got, want):
    for index, (left, right) in enumerate(zip(got, want)):
        if left != right:
            raise SystemExit(f"FAIL case {number} {case.label!r}: field {index} "
                             f"real {left!r} != model {right!r}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261213)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    exe = Path(exe)
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    tables = read_tables(rig.e)
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))

    def check(number, case, mutation):
        want = model(case, mutation, tables)
        compare(number, case, rig.run(case), want)

    for number, case in enumerate(cases):
        check(number, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (bnet_poll)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()