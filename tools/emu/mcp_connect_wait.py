# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00449fb0 of game.exe 1.14d, the realm connection wait, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python mcp_connect_wait.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00449fb0

`FUN_00449fb0` (185 bytes, 0x449fb0..0x44a068) takes one stack word, the
pointer to the connect parameter struct (`RET 0x4`; its one caller
`FUN_0044a070` passes the address of `DAT_00798fb8`):

    00449fb0  PUSH EBP / MOV EBP,ESP / SUB ESP,0x10
    00449fb6  CMP dword ptr [0x007992ec],0x0 ; JNZ 0x449fd2
    00449fbf  PUSH 0x0 x4
    00449fc7  CALL dword ptr [0x006cc228]  ; CreateEventA(NULL,F,F,F,NULL)
    00449fcd  MOV [0x007992ec],EAX         ; the cached event handle
    00449fd2  MOV ECX,[EBP+0x8] ; CALL 0x0044a1d0 ; the parameter copy
    00449fda  CMP EAX,-0x1 ; JNZ 0x449fef
    00449fdf  MOV dword ptr [0x0079929c],0xb ; mcp_result 0xb, early exit
    00449fe9  MOV ESP,EBP / POP EBP / RET 0x4
    00449fef  PUSH ESI / PUSH EDI
    00449ff1  CALL dword ptr [0x006cc260]  ; GetTickCount
    00449ff7  MOV EDI,[0x006cc230]         ; WaitForSingleObject's entry
    00449ffd  MOV ESI,EAX ; ADD ESI,0xea60 ; the deadline, tick+60000 ms
    0044a005  MOV EAX,[0x00798fb4]         ; LOOP: the realm connection
    0044a00a  PUSH EAX ; CALL 0x006bc810   ; object_field_110_get, real code
    0044a010  TEST EAX,EAX ; JZ 0x44a057   ; null field: mcp_result 2
    0044a014  LEA ECX,[EBP+0x8] ; PUSH ECX ; the size word by address
    0044a018  LEA EDX,[EBP-0x10]           ; the sockaddr buffer
    0044a01b  MOV ECX,EAX                  ; the record
    0044a01d  MOV dword ptr [EBP+0x8],0x10 ; the slot now carries the size
    0044a024  CALL 0x0040dee0              ; getpeername under the lock
    0044a029  TEST EAX,EAX ; JZ 0x44a057   ; it failed: mcp_result 2
    0044a02d  CALL dword ptr [0x006cc260]  ; GetTickCount
    0044a033  CMP EAX,ESI ; JNC 0x44a057   ; tick >= deadline: mcp_result 2
    0044a037  MOV EDX,[0x007992ec] ; PUSH 0x0 ; PUSH EDX
    0044a040  CALL EDI                     ; WaitForSingleObject(h, 0)
    0044a042  TEST EAX,EAX ; JZ 0x44a061   ; WAIT_OBJECT_0: the epilogue
    0044a046  CMP EAX,0x102 ; JNZ 0x44a057 ; WAIT_TIMEOUT loops, other: 2
    0044a04d  PUSH 0xa ; CALL dword ptr [0x006cc258] ; Sleep(10)
    0044a055  JMP 0x44a005
    0044a057  MOV dword ptr [0x0079929c],0x2 ; mcp_result 2
    0044a061  POP EDI / POP ESI / MOV ESP,EBP / POP EBP / RET 0x4

The four imports are scripted per case (the event handle `CreateEventA`
answers, the `GetTickCount` sequence, the `WaitForSingleObject` answers, the
`Sleep` ms) and two helpers are hooked as recorders: `FUN_0044a1d0`, the
parameter struct copy (fastcall, the struct in ECX; here only its answer
matters, -1 taking the 0xb exit), and `FUN_0040dee0`, getpeername under the
record's lock (safesock.md:70: ECX the record, EDX a sockaddr, the stack
word the size by address; whether it worked). `FUN_006bc810`,
object_field_110_get, runs as real code over a fake connection block. What
this claims is the function itself: the one-time event cache (`DAT_007992ec`
written only when it starts at 0, the four null push words and the call's
return word left in the frame), the 0xb early exit, the 60000 ms deadline
(`GetTickCount` re-read per iteration, `>=` ending the wait), the per
iteration re-read of `DAT_00798fb4` and of its +0x110 field, the argument
slot overwritten with 0x10 before the getpeername call, the three way
`WaitForSingleObject` branch (0 leaves `mcp_result` untouched, 0x102 sleeps
10 ms and loops, anything else writes 2), the mcp_result writes (0xb and 2,
`DAT_0079929c`), the frame words each call leaves (the return words at
[EBP-0x18], [EBP-0x20], [EBP-0x24], [EBP-0x28], the saved ESI/EDI, the
sockaddr buffer left unwritten) and the registers the RET keeps per path.

`XrefsTo 0x449fb0` on 2026-12-17 lists one call site: 0x44a108 in
`FUN_0044a070`, which sets mcp_result to 0 at 0x44a08f, builds the parameter
struct and hands its address (the `DAT_00798fb8` word) to this wait; the
caller then answers whether mcp_result is still 0.

55 planted bugs are checked: the event cache (the call skipped, the guard
ignored, the handle not stored, the four null words recorded wrong, the
early-exit path's frame words), the copy call (skipped, the ECX recorded
wrong, its -1 answer ignored, the 0xb value or the EAX residual wrong), the
deadline (the 0xea60 constant, the `>=` compare read as `>`, the tick frame
word, the EAX and EDX residuals), the mcp_result writes (skipped, the value,
written on the success path too, a neighbour of the global clobbered), the
field read (the +0x114 offset, the null field still calling getpeername, the
call's frame words), the getpeername call (skipped, the record, the buffer,
the size word or the slot clobber recorded wrong, a failed call still
waiting), the wait (skipped, the handle taken from the incoming value or
zeroed, the timeout recorded as 1, the 0 answer still sleeping, the other
answer looping or writing nothing, the EAX residual), Sleep (skipped, the ms
recorded wrong), the loop (the connection and the field cached instead of
re-read, the connection drop scripted into the hook not modelled), the
residuals per path (EAX, ECX, EDX, ESI, EDI, EBP), the frame and stack (the
saved EBP word, ESP off by four, the edges below and above, the argument
word above the entry ESP), and the blocks (a write past the connection
block, the parameter block written).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x449FB0
NAME = "mcp_connect_wait"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec83ec10833dec927900007513")   # frame, CMP [event],0, JNZ
EARLY_AT = FUNC + 0x2F                                    # 0x449fdf
EARLY = bytes.fromhex("c7059c9279000b000000")             # MOV [mcp_result],0xb
STAT2_AT = FUNC + 0xA7                                    # 0x44a057
STAT2 = bytes.fromhex("c7059c92790002000000")             # MOV [mcp_result],2
TAIL_AT = FUNC + 0xB1                                     # 0x44a061
TAIL = bytes.fromhex("5f5e8be55dc20400")                  # POP EDI/ESI, RET 4
COPY = 0x44A1D0          # the parameter struct copy, fastcall, plain call
GETPEER = 0x40DEE0       # getpeername under the record's lock, RET 4
CREATE_EVENT_A = 0x6CC228
WAIT_FOR_SINGLE_OBJECT = 0x6CC230
SLEEP = 0x6CC258
GET_TICK_COUNT = 0x6CC260
STATUS_G = 0x79929C      # mcp_result (frontier-ring.md:23)
EVENT_G = 0x7992EC       # the cached CreateEventA handle
CONN_G = 0x798FB4        # the realm connection (mcp_poll_dispatch's word)
DEADLINE_MS = 0xEA60     # ADD ESI,0xea60 at 0x449fff, 60000 ms
WAIT_TIMEOUT = 0x102
EVENT_RET = 0x449FCD     # the return word the CreateEventA CALL leaves
COPY_RET = 0x449FDA      # the return word the copy CALL leaves
TICK1_RET = 0x449FF7     # the return word of the first GetTickCount CALL
F110_RET = 0x44A010      # the return word of the object_field_110_get CALL
PEER_RET = 0x44A029      # the return word of the getpeername CALL
TICK2_RET = 0x44A033     # the return word of the second GetTickCount CALL
WAIT_RET = 0x44A042      # the return word of the WaitForSingleObject CALL
SLEEP_RET = 0x44A055     # the return word of the Sleep CALL
CONN = 0x24100000        # the fake realm connection
CONN_SIZE = 0x118
CONN_FIELD = 0x110       # conn+0x110, the word FUN_006bc810 reads
PARM = 0x24110000        # the fake parameter struct (the caller passes DAT_00798fb8)
PARM_SIZE = 0x80
EDGE = 0x10                                  # the bytes read on either side
MASK = 0xFFFFFFFF
GWIN = 0xC                                   # the window around each global
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                      # the return word over the one stack arg
ESP_AFTER_RET = ENTRY_ESP + 8                # RET 4 pops the return word and the arg
BUFFER = ENTRY_ESP - 0x14                    # the sockaddr buffer at [EBP-0x10]
SIZE_PTR = ENTRY_ESP + 4                     # the argument slot, by address
WINDOW = 0x30                                # the frame below the entry ESP
ABOVE = 0x10                                 # the caller side of the entry ESP
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((CONN, CONN_SIZE + EDGE), (PARM, PARM_SIZE + EDGE))
NAMES = ("connb", "parmb")
GLOBALS = (("statusw", STATUS_G), ("eventw", EVENT_G), ("connw", CONN_G))
OBSERVABLES = NAMES + tuple(n for n, _ in GLOBALS) + ("below", "above", "calls", "esp") + REGISTERS

MUTATIONS = ("copy_call_skipped", "copy_ecx_is_zero", "copy_ecx_is_event0",
             "copy_ret_word_lost", "copy_answer_ignored",
             "early_status_value_wrong", "early_eax_zeroed",
             "event_call_skipped", "event_guard_ignored",
             "event_handle_not_stored", "event_args_recorded_wrong",
             "tick1_skipped", "deadline_add_is_0x1000",
             "deadline_compare_is_gt", "status2_write_skipped",
             "status2_value_wrong", "status2_on_success",
             "field_offset_is_114", "null_field_still_calls_peer",
             "field110_frame_words_lost", "peer_call_skipped",
             "peer_ecx_is_conn", "peer_edx_is_buffer_plus_4",
             "peer_size_word_is_0x14", "arg_slot_not_clobbered",
             "peer_fail_still_waits", "peer_fail_eax_is_one",
             "tick2_frame_word_lost", "wait_call_skipped",
             "wait_handle_is_zero", "wait_handle_is_event0",
             "wait_timeout_is_one", "wait_zero_still_sleeps",
             "wait_other_loops", "wait_other_status_skipped",
             "wait_other_eax_zeroed", "sleep_call_skipped",
             "sleep_arg_wrong", "deadline_eax_zeroed",
             "deadline_edx_is_handle", "conn_cached_first_read",
             "field_cached", "drop_side_effect_not_modelled",
             "esi_not_kept", "edi_not_kept", "ecx_residual_zeroed",
             "edx_residual_is_field", "esp_off_by_four",
             "saved_ebp_word_lost", "below_edge_written",
             "above_ret_word_lost", "above_arg_word_lost",
             "conn_block_written_past", "parm_block_written",
             "status_window_neighbor_clobbered")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Mem:
    """The fake blocks and global windows as plain dwords."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


class Script:
    """A scripted answer list. The rig is strict (the case must fit the
    flow); the model clamps at the end so a planted bug diverges in the
    observables instead of raising."""

    def __init__(self, values, strict=False, label="script"):
        self.values = list(values)
        self.index = 0
        self.strict = strict
        self.label = label

    def take(self):
        if self.index < len(self.values):
            value = self.values[self.index]
        elif self.strict:
            raise SystemExit(f"{self.label} script of {len(self.values)} exhausted")
        elif not self.values:
            return 0
        else:
            value = self.values[-1]
        self.index += 1
        return value


def incoming_of(seed):
    """The registers the entry sees; the function keeps none of them but EDX
    on its two early paths and EBP through the frame."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": 0x0000BEEF + seed, "edx": 0x0000D000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks and around the globals."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[CONN + CONN_FIELD] = case["field"]
    for _, g in GLOBALS:
        window = pattern(GWIN, (case["seed"] + g // 0x1000) & 0x7F)
        for offset in range(0, GWIN, 4):
            words[g - 4 + offset] = int.from_bytes(window[offset:offset + 4], "little")
    words[STATUS_G] = case["status0"]
    words[EVENT_G] = case["event0"]
    words[CONN_G] = case["conn"]
    return Mem(words)


def build(seed, event0, conn, field, copy_ans, peer_ans, drop_at,
          ticks, waits, event_handle=0):
    """One case: the incoming event handle and realm connection words, the
    copy answer, the getpeername answers with the call that drops the
    connection, the GetTickCount sequence and the WaitForSingleObject
    answers, and the handle CreateEventA answers with."""
    case = {"seed": seed, "incoming": incoming_of(seed), "arg": PARM,
            "event0": event0, "conn": conn, "field": field,
            "copy_ans": copy_ans, "peer_ans": list(peer_ans),
            "drop_at": drop_at, "ticks": list(ticks), "waits": list(waits),
            "event_handle": event_handle,
            "status0": ((0x1234567 * (seed + 1)) & 0x7FFFFFF0) | 0x37}
    case["mem"] = image(case)
    return case


SHAPES = (
    # (event0, conn, field, copy_ans, peer_ans, drop_at, ticks, waits, event_handle)
    # 1: the early exit, the event cached now
    (0, CONN, 0x0A1B0C01, -1, [], 0, [], [], 0x00C0FE01),
    # 2: the early exit, the event already cached
    (0x00C0FE77, 0, 0, -1, [], 0, [], [], 0),
    # 3: a null realm connection
    (0x00C0FE77, 0, 0, 0x21, [], 0, [0x01000000], []),
    # 4: a null +0x110 field
    (0, CONN, 0, 0, [], 0, [0x02000000], [], 0x00C0FE02),
    # 5: getpeername fails on the first call
    (0x00C0FE77, CONN, 0x0A1B0C05, 0, [0], 0, [0x03000000], []),
    # 6: the deadline passes between iterations
    (0, CONN, 0x0A1B0C06, 0, [1], 0,
     [0x04000000, 0x04000000 + DEADLINE_MS + 7], [], 0x00C0FE06),
    # 7: the deadline hit exactly (the compare is >=)
    (0x00C0FE77, CONN, 0x0A1B0C07, 0, [1], 0,
     [0x05000000, 0x05000000 + DEADLINE_MS], []),
    # 8: WaitForSingleObject answers something else than 0 or 0x102
    (0x00C0FE77, CONN, 0x0A1B0C08, 0, [1], 0,
     [0x06000000, 0x06000100], [0x101]),
    # 9: two timeouts, then the event; the ticks sit past a 0x1000 deadline
    (0, CONN, 0x0A1B0C09, 0, [1, 1, 1], 0,
     [0x07000000, 0x07001388, 0x07001770, 0x07001B58],
     [WAIT_TIMEOUT, WAIT_TIMEOUT, 0], 0x00C0FE09),
    # 10: the connection drops under the first getpeername call
    (0x00C0FE77, CONN, 0x0A1B0C0A, 0, [1], 1,
     [0x08000000, 0x08000064], [WAIT_TIMEOUT]),
    # 11: the event signalled at once, the handle cached now
    (0, CONN, 0x0A1B0C0B, 0, [1], 0,
     [0x09000000, 0x09000001], [0], 0x00C0FE0B),
    # 12: the event signalled at once, the handle already cached
    (0x00C0FE77, CONN, 0x7F7F7F00, 0, [1], 0,
     [0x7F7F0000, 0x7F7F0100], [0]),
    # 13: the getpeername answer 0 on the second call
    (0x00C0FE77, CONN, 0x0A1B0C0D, 0, [1, 0], 0,
     [0x0D000000, 0x0D000064, 0x0D0000C8], [WAIT_TIMEOUT]),
    # 14: the deadline passes on the second iteration
    (0, CONN, 0x0A1B0C0E, 0, [1, 1], 0,
     [0x0E000000, 0x0E000064, 0x0E000000 + DEADLINE_MS], [WAIT_TIMEOUT],
     0x00C0FE0E),
    # 15: CreateEventA answers 0 (the handle stays 0, the wait polls it)
    (0, CONN, 0x0A1B0C0F, 0, [1], 0,
     [0x0F000000, 0x0F000001], [0], 0),
    # 16: the large values on both sides of the 0x80 byte boundary
    (0x7F7F7F7F, CONN, 0x7F7F7F7F, 0x7F7F7F7F, [1, 1], 0,
     [0x7F7F7F00, 0x7F7F7F01, 0x7F7F7F02], [WAIT_TIMEOUT, 0], 0x7F7F7F7F),
    # 17: the deadline wraps at 32 bits; the second tick exits with status 2
    (0x00C0FE77, CONN, 0x0A1B0C11, 0, [1], 0,
     [0xFFFFFFF0, 0xFFFFFFF0], [], 0x00C0FE11),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape)
                 for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    scenario = rng.randrange(8)
    event0 = rng.choice((0, 0x00C0FE00 + (seed & 0x7F)))
    event_handle = rng.choice((0, 0x00C0FE00 + (seed & 0x7F)))
    base = rng.randrange(0x01000000, 0x70000000)
    field = rng.randrange(1 << 24) | 0x0A1B0C00
    if scenario == 0:                       # the early exit
        return build(seed, event0, rng.choice((0, CONN)), field, -1,
                     [], 0, [], [], event_handle)
    if scenario == 1:                       # a null connection
        return build(seed, event0, 0, 0, rng.randrange(1 << 24),
                     [], 0, [base], [])
    if scenario == 2:                       # a null field
        return build(seed, event0, CONN, 0, rng.randrange(1 << 24),
                     [], 0, [base], [])
    if scenario == 3:                       # getpeername fails at once
        return build(seed, event0, CONN, field, 0, [0], 0, [base], [])
    if scenario == 4:                       # the deadline passes
        extra = rng.randrange(0, 0x10000)
        return build(seed, event0, CONN, field, 0, [1], 0,
                     [base, base + DEADLINE_MS + extra], [])
    if scenario == 5:                       # the wait answers something else
        other = rng.choice((0x101, 0x103, 0xE8, 0x80000006))
        return build(seed, event0, CONN, field, 0, [1], 0,
                     [base, base + rng.randrange(1, 0x1000)], [other])
    if scenario == 6:                       # timeouts, then the event
        loops = rng.randrange(1, 4)
        return build(seed, event0, CONN, field, 0, [1] * (loops + 1), 0,
                     [base + i * 0x64 for i in range(loops + 2)],
                     [WAIT_TIMEOUT] * loops + [0])
    # the connection drops under the first getpeername call
    return build(seed, event0, CONN, field, 0, [1], 1,
                 [base, base + rng.randrange(1, 0x1000)], [WAIT_TIMEOUT])


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    inc = case["incoming"]
    mem = image(case)
    arg = case["arg"]
    steps = []
    frame = bytearray(pattern(WINDOW, case["seed"]))
    above = bytearray(pattern(ABOVE, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(0 if mutation == "above_ret_word_lost" else emu.RET_MAGIC)
    above[4:8] = dword(0 if mutation == "above_arg_word_lost" else arg)
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    def fw(off, value):
        frame[WINDOW + off:WINDOW + off + 4] = dword(value)

    ticks = Script(case["ticks"])
    waits = Script(case["waits"])
    peers = Script(case["peer_ans"])
    peer_calls = 0

    def status2():
        if mutation != "status2_write_skipped":
            mem.w32(STATUS_G, 0x1 if mutation == "status2_value_wrong" else 0x2)

    def finish(eax, ecx, edx):
        """The observables a path leaves: the epilogue has run (RET 4 popped
        the return word and the arg), the registers as the RET keeps them."""
        whole = {"below": bytes(frame), "above": bytes(above), "calls": steps,
                 "esp": ENTRY_ESP + 4 if mutation == "esp_off_by_four"
                 else ESP_AFTER_RET}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            whole[name] = mem.block(base, size)
        if mutation == "conn_block_written_past":
            block = bytearray(mem.block(CONN, CONN_SIZE + EDGE))
            block[CONN_SIZE:CONN_SIZE + 4] = dword(MASK)
            whole["connb"] = bytes(block)
        if mutation == "parm_block_written":
            block = bytearray(mem.block(PARM, PARM_SIZE + EDGE))
            block[0:4] = dword(MASK)
            whole["parmb"] = bytes(block)
        for name, g in GLOBALS:
            window = bytearray(mem.block(g - 4, GWIN))
            if mutation == "status_window_neighbor_clobbered" and name == "statusw":
                window[0:4] = dword(MASK)
            whole[name] = bytes(window)
        whole.update({"eax": eax & MASK, "ebx": inc["ebx"] & MASK,
                      "ecx": 0 if mutation == "ecx_residual_zeroed" else ecx & MASK,
                      "edx": edx & MASK,
                      "esi": 0 if mutation == "esi_not_kept" else inc["esi"] & MASK,
                      "edi": 0 if mutation == "edi_not_kept" else inc["edi"] & MASK,
                      "ebp": inc["ebp"] & MASK})
        return whole

    # PUSH EBP; the frame base
    fw(-4, 0 if mutation == "saved_ebp_word_lost" else inc["ebp"])
    # the one-time event cache
    if mem.r32(EVENT_G) == 0 or mutation == "event_guard_ignored":
        fw(-0x18, 0)
        fw(-0x1C, 0)
        fw(-0x20, 0)
        fw(-0x24, 0)
        fw(-0x28, EVENT_RET)
        if mutation != "event_call_skipped":
            args = (case["event_handle"], 0, 0, 0) \
                if mutation == "event_args_recorded_wrong" else (0, 0, 0, 0)
            steps.append(("event",) + args)
        if mutation != "event_handle_not_stored":
            mem.w32(EVENT_G, case["event_handle"])
    # the parameter copy, 0x449fd5
    if mutation != "copy_call_skipped":
        ecx = arg
        if mutation == "copy_ecx_is_zero":
            ecx = 0
        elif mutation == "copy_ecx_is_event0":
            ecx = case["event0"]
        steps.append(("copy", ecx))
    if mutation != "copy_ret_word_lost":
        fw(-0x18, COPY_RET)
    copy_ans = case["copy_ans"]
    if copy_ans == -1 and mutation != "copy_answer_ignored":
        # the early exit: mcp_result 0xb, the frame as the copy CALL left it
        mem.w32(STATUS_G, 0x0A if mutation == "early_status_value_wrong" else 0x0B)
        eax = 0 if mutation == "early_eax_zeroed" else copy_ans
        return finish(eax, arg, inc["edx"])
    # the wait: PUSH ESI / PUSH EDI, the deadline, the loop
    fw(-0x18, inc["esi"])
    fw(-0x1C, inc["edi"])
    t0 = ticks.take()
    if mutation != "tick1_skipped":
        steps.append(("tick", t0))
    fw(-0x20, TICK1_RET)
    deadline = (t0 + (0x1000 if mutation == "deadline_add_is_0x1000" else DEADLINE_MS)) & MASK
    conn = mem.r32(CONN_G)
    field = 0
    ecx = arg            # the copy CALL's ECX; the loop refines it per path
    edx = inc["edx"]     # untouched until 0x44a018
    guard = len(ticks.values) + len(waits.values) + len(peers.values) + 8
    for _ in range(guard):
        if mutation != "conn_cached_first_read":
            conn = mem.r32(CONN_G)
        if mutation != "field_cached":
            at = 0x114 if mutation == "field_offset_is_114" else CONN_FIELD
            field = 0 if conn == 0 else mem.r32(conn + at)
        # the object_field_110_get CALL and its frame words
        if mutation != "field110_frame_words_lost":
            fw(-0x20, conn)
            fw(-0x24, F110_RET)
            fw(-0x28, ENTRY_ESP - 4)
        if field == 0 and mutation != "null_field_still_calls_peer":
            # the null field: ECX and EDX carry what an earlier iteration left
            status2()
            return finish(0, ecx, edx)
        # the getpeername CALL, 0x44a024; ECX the record, EDX the buffer
        ecx = field
        edx = BUFFER
        peer_calls += 1
        if mutation != "peer_call_skipped":
            ecx_rec = conn if mutation == "peer_ecx_is_conn" else field
            edx_rec = BUFFER + 4 if mutation == "peer_edx_is_buffer_plus_4" else BUFFER
            size_rec = 0x14 if mutation == "peer_size_word_is_0x14" else 0x10
            steps.append(("peer", ecx_rec, edx_rec, SIZE_PTR, size_rec))
            fw(-0x20, SIZE_PTR)
            if mutation != "arg_slot_not_clobbered":
                above[4:8] = dword(0x10)
            fw(-0x24, PEER_RET)
        ans = peers.take()
        if case["drop_at"] == peer_calls and mutation != "drop_side_effect_not_modelled":
            mem.w32(CONN_G, 0)
        if ans == 0 and mutation != "peer_fail_still_waits":
            status2()
            eax = 1 if mutation == "peer_fail_eax_is_one" else 0
            return finish(eax, field, BUFFER)
        # the second GetTickCount, 0x44a02d
        t = ticks.take()
        steps.append(("tick", t))
        if mutation != "tick2_frame_word_lost":
            fw(-0x20, TICK2_RET)
        past = t > deadline if mutation == "deadline_compare_is_gt" else t >= deadline
        if past:
            status2()
            eax = 0 if mutation == "deadline_eax_zeroed" else t
            edx = mem.r32(EVENT_G) if mutation == "deadline_edx_is_handle" else BUFFER
            return finish(eax, field, edx)
        # WaitForSingleObject(h, 0), 0x44a040; 0x44a037 sets EDX to the handle
        handle = mem.r32(EVENT_G)
        edx = handle
        if mutation != "wait_call_skipped":
            rec = 0
            if mutation == "wait_handle_is_event0":
                rec = case["event0"]
            elif mutation != "wait_handle_is_zero":
                rec = handle
            timeout = 1 if mutation == "wait_timeout_is_one" else 0
            steps.append(("wait", rec, timeout))
        fw(-0x20, 0)            # the timeout word, pushed first
        fw(-0x24, handle)       # the handle word, pushed second
        fw(-0x28, WAIT_RET)
        wans = waits.take()
        if wans == 0 and mutation != "wait_zero_still_sleeps":
            # WAIT_OBJECT_0: the epilogue, mcp_result untouched
            if mutation == "status2_on_success":
                mem.w32(STATUS_G, 0x2)
            edx = field if mutation == "edx_residual_is_field" else handle
            return finish(0, field, edx)
        if wans == WAIT_TIMEOUT or mutation == "wait_other_loops" or (
                wans == 0 and mutation == "wait_zero_still_sleeps"):
            # WAIT_TIMEOUT: Sleep(10) and loop
            if mutation != "sleep_call_skipped":
                steps.append(("sleep", 0x11 if mutation == "sleep_arg_wrong" else 0xA))
            fw(-0x20, 0xA)
            fw(-0x24, SLEEP_RET)
            continue
        # anything else: mcp_result 2
        if mutation != "wait_other_status_skipped":
            status2()
        eax = 0 if mutation == "wait_other_eax_zeroed" else wans
        return finish(eax, field, handle)
    # a planted bug that loops past its scripts lands here; the observables
    # already differ from the entry's run
    status2()
    return finish(0, field, handle)


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for index in range(len(got)):
                if isinstance(got[index], (bytes, tuple)):
                    if got[index] != want[index]:
                        return describe(f"{key}[{index}]", got[index], want[index])
                elif got[index] != want[index]:
                    return (f"{key}[{index}]: got={got[index]!r} want={want[index]!r}"
                            if key == "calls" else
                            f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                            f"want=0x{want[index]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={got!r} want={want!r}"


class Rig:
    """One emulator with the two helpers hooked and the four imports
    scripted; each case refills the fake blocks, the global windows and the
    frame sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (EARLY_AT, EARLY, "early"),
                                (STAT2_AT, STAT2, "status"), (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        self.case = None
        self.seen = []
        self.peer_calls = 0
        machine.hook(COPY, self.copy_call, 0)
        machine.hook(GETPEER, self.peer_call, 1)
        self.override(machine, CREATE_EVENT_A, "CreateEventA", self.create_event)
        self.override(machine, GET_TICK_COUNT, "GetTickCount", self.tick_count)
        self.override(machine, WAIT_FOR_SINGLE_OBJECT, "WaitForSingleObject", self.wait_for)
        self.override(machine, SLEEP, "Sleep", self.nap)

    def override(self, machine, iat, name, handler):
        stub = int.from_bytes(machine.mu.mem_read(iat, 4), "little")
        machine.slots[stub] = (name, handler)

    # ---- the hooks ----------------------------------------------------
    def create_event(self, h):
        """Take the CreateEventA call: the four null words; answer the case's
        handle."""
        self.seen.append(("event", h.arg(0), h.arg(1), h.arg(2), h.arg(3)))
        return self.case["event_handle"], 4

    def tick_count(self, h):
        value = self.ticks.take()
        self.seen.append(("tick", value))
        return value, 0

    def wait_for(self, h):
        """Take the WaitForSingleObject call: the handle, the 0 timeout."""
        self.seen.append(("wait", h.arg(0), h.arg(1)))
        return self.waits.take(), 2

    def nap(self, h):
        self.seen.append(("sleep", h.arg(0)))
        return 0, 1

    def copy_call(self, h):
        """Take the parameter copy: the struct pointer in ECX."""
        self.seen.append(("copy", h.mu.reg_read(UC_X86_REG_ECX)))
        return self.case["copy_ans"]

    def peer_call(self, h):
        """Take the getpeername call: the record in ECX, the sockaddr buffer
        in EDX, the size word by address on the stack."""
        size_ptr = h.arg(0)
        self.seen.append(("peer", h.mu.reg_read(UC_X86_REG_ECX),
                          h.mu.reg_read(UC_X86_REG_EDX),
                          size_ptr, h.r32(size_ptr)))
        self.peer_calls += 1
        if self.case["drop_at"] == self.peer_calls:
            self.machine.w32(CONN_G, 0)
        return self.peers.take()

    # ---- one case -----------------------------------------------------
    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.seen = []
        self.peer_calls = 0
        self.ticks = Script(case["ticks"], strict=True, label="ticks")
        self.waits = Script(case["waits"], strict=True, label="waits")
        self.peers = Script(case["peer_ans"], strict=True, label="peers")
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        for _, g in GLOBALS:
            mu.mem_write(g - 4, case["mem"].block(g - 4, GWIN))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, case["arg"], limit=2_000_000,
                     regs=dict(case["incoming"]))
        result = {"calls": list(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            result[name] = bytes(mu.mem_read(base, size))
        for name, g in GLOBALS:
            result[name] = bytes(mu.mem_read(g - 4, GWIN))
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


def check(exe, seed, count, mutation=None):
    """Run the cases and return the first difference, or None."""
    rig = Rig(exe)
    fixed = fixed_cases()
    rng = random.Random(seed)
    for number in range(1, count + 1):
        case = fixed[number - 1] if number <= len(fixed) else make_case(rng, number)
        try:
            got = rig.run(case)
        except SystemExit as err:
            return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                    f"script error: {err}")
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        parser.error("--count must be at least 1")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not the game.exe 1.14d this oracle reads")
    if args.mutation_check:
        difference = check(exe, args.seed, max(args.count, 12))
        if difference is not None:
            raise SystemExit(f"FAIL the stock model differs: {difference}")
        for mutation in MUTATIONS:
            found = check(exe, args.seed, max(args.count, 12), mutation)
            if found is None:
                print(f"FAIL mutation {mutation} not caught")
                return 1
            print(f"caught {mutation}: {found}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x} {NAME}")
        return 0
    found = check(exe, args.seed, args.count)
    if found is not None:
        print(found)
        return 1
    fixed = len(fixed_cases())
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({min(fixed, args.count)} of them fixed)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())