# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00478640 of game.exe 1.14d, the nine-byte packet build and its send, against a
model written from its disassembly.

Run: cd tools/emu && .venv/bin/python packet_send_9b.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00478640

`FUN_00478640` (`0x478640..0x47867a`, 59 bytes, `DumpBytes 0x478640 0x47867b 0x3b 478640.txt`,
2026-12-08):

    00478640  PUSH EBP                        ; 55
    00478641  MOV EBP,ESP                     ; 8b ec
    00478643  SUB ESP,0xc                     ; 83 ec 0c        12 bytes of locals
    00478646  MOV AX,word ptr [EBP + 0x8]     ; 66 8b 45 08    the low word of the first argument
    0047864a  PUSH EDI                        ; 57             the caller's EDI, kept in the frame
    0047864b  MOV word ptr [EBP - 0x9],AX     ; 66 89 45 f7    buffer + 3
    0047864f  MOV byte ptr [EBP - 0xc],CL     ; 88 4d f4       buffer + 0, the opcode byte
    00478652  MOV CX,word ptr [EBP + 0xc]     ; 66 8b 4d 0c    the second argument
    00478656  MOV word ptr [EBP - 0xb],DX     ; 66 89 55 f5    buffer + 1, still the caller's EDX
    0047865a  MOV DX,word ptr [EBP + 0x10]    ; 66 8b 55 10    the third argument
    0047865e  LEA EAX,[EBP + -0xc]            ; 8d 45 f4
    00478661  PUSH EAX                        ; 50             the buffer, a pointer
    00478662  MOV EDI,0x9                     ; bf 09 00 00 00 the packet length
    00478667  MOV word ptr [EBP - 0x7],CX     ; 66 89 4d f9    buffer + 5
    0047866b  MOV word ptr [EBP - 0x5],DX     ; 66 89 55 fb    buffer + 7
    0047866f  CALL 0x00478350                 ; e8 dc fc ff ff
    00478674  POP EDI                         ; 5f
    00478675  MOV ESP,EBP                     ; 8b e5
    00478677  POP EBP                         ; 5d
    00478678  RET 0xc                         ; c2 0c 00

`EBP` is the entry ESP - 4, so the three arguments sit at the entry ESP + 4, + 8 and
+ 0xc and the `RET 0xc` leaves the entry ESP + 0x10. `SUB ESP,0xc` opens the 12-byte
local buffer at the entry ESP - 0x10; the five stores fill its first 9 bytes -- the
byte `CL` at + 0, the word of the incoming `EDX` at + 1 (the `MOV` of `CX` before it
touches `CX`, not `DX`), the low words of the three arguments at + 3, + 5 and + 7 --
and leave the last 3 bytes of the buffer as they were. `PUSH EDI` keeps the caller's
`EDI` at the entry ESP - 0x14, `LEA EAX,[EBP-0xc]` takes the buffer address and pushes
it as a pointer at the entry ESP - 0x18, and `MOV EDI,0x9` sets the length the sender
`FUN_00478350` reads in `EDI` ([net-packets.md](net-packets.md) describes it; it has no
names.tsv row and is cited by address). That callee takes the buffer as one stack word
and ends on `MOV ESP,EBP` / `POP EBP` / `RET 0x4` at `0x47853d`, so the hook takes 1;
its `POP EDI` here reads the entry ESP - 0x14 slot only on that count. The answer of
the send is not used and `EAX` comes back as the send left it; `EDI` comes back as the
`PUSH EDI` / `POP EDI` pair left it, and `EDX` comes back as the caller's high word
over the low word of the third argument. There is no branch in the function.

`XrefsTo 0x478640` (2026-12-08) lists no reference, and `build/gaps/functions.tsv`
(2026-12-08) counts 0 callers and 1 callee.

Watched memory is the 0x40 bytes of stack at the entry ESP - 0x20 (the `CALL` return
word `0x478674` at + 4, the buffer pointer at + 8, the saved `EDI` at + 0xc, the 12
bytes of the local buffer at + 0x10, the saved `EBP` at + 0x1c, the return word
`emu.call` pushed at + 0x20 and the three argument words at + 0x24, + 0x28 and
+ 0x2c, with the dwords below and above as decoys), the 0x20 bytes under that frame, a
heap block nothing may touch, `EAX` and the registers the frame keeps, the `ESP` after
the `RET 0xc`, `EIP == emu.RET_MAGIC` and the send event (the buffer pointer the
callee receives, the 12 bytes at that buffer, `EDI` 9, the `ESP` it is entered at
against the entry `ESP`, the return address it reads from the stack, `EAX` still the
buffer pointer, `ECX` and `EDX` with their low words already replaced by the second
and the third argument, `EBX`, `ESI` and `EBP` the frame pointer). The send answers
one word per case and the model expects it back in `EAX`; `ECX` comes back the way the
`MOV CX,[EBP+0xc]` left it and `EDX` the way the `MOV DX,[EBP+0x10]` left it. The
fixed cases run the opcode byte over `0x00..0x0f`, then take it and the words on
`0x7f` / `0x80` and `0x7fff` / `0x8000` and on `0xfe` / `0xff` / `0xffff`, with
arguments whose high words differ from the words that go into the buffer.

`--mutation-check` plants one defect at a time in the model: the send
(`send_skipped`, `length_is_eight`, `buffer_points_at_saved_edi`,
`buffer_points_at_ebp`), the five stores (`cmd_store_dropped`, `edx_word_dropped`,
`arg0_word_dropped`, `arg1_word_dropped`, `arg2_word_dropped`, `cmd_from_arg0`,
`edx_word_from_arg0`, `arg0_word_from_edx`, `last_field_dword_copied`,
`words_big_endian`,
`buffer_tail_zeroed`, `buffer_one_byte_low`), the frame (`saved_ebp_missing`,
`saved_edi_missing`, `buffer_word_missing`, `call_word_missing`,
`return_word_missing`, `argument_word_missing`), the answer and the registers
(`answer_ignored`, `eax_is_zero`, `edx_kept`, `edi_not_restored`, `ecx_is_zero`,
`ecx_kept`, `ebx_is_zero`, `esi_not_kept`, `ebp_not_restored`), the stack
(`esp_off_by_four`) and the sentinels (`heap_written`, `band_under_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

FUNC = 0x478640
NAME = "packet_send_9b"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec83ec0c668b450857668945f7884df4668b4d0c668955f5"
                      "668b55108d45f450bf0900000066894df9668955fbe8dcfcffff"
                      "5f8be55dc20c00")
SENDER = 0x478350                    # the C->S packet sender net-packets.md documents
SENDER_STACK = 1                     # its RET 0x4 pops the buffer word
LENGTH = 9                           # MOV EDI,0x9: the packet length the sender reads
BUFFER_SIZE = 12                     # SUB ESP,0xc: the local buffer, 9 bytes of it stored
BUFFER_STORED = 9                    # the bytes the five stores fill
SLOTS = ((0, 1), (1, 2), (3, 2), (5, 2), (7, 2))   # offset and width of the five stores
RETURN_SITE = FUNC + 0x34            # 0x478674, where the CALL returns
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 16             # emu.call pushes RET_MAGIC and the three arguments
FRAME_EBP = ENTRY_ESP - 4            # PUSH EBP / MOV EBP,ESP
BUFFER = ENTRY_ESP - 0x10            # LEA EAX,[EBP-0xc]: the local buffer
SAVED_EDI = ENTRY_ESP - 0x14         # the PUSH EDI slot the POP EDI reads back
HOOK_ESP = ENTRY_ESP - 0x1c          # the return word the CALL pushes
ESP_AFTER_RET = ENTRY_ESP + 0x10     # RET 0xc over the return word and the arguments
BELOW, FRAME, UNDER = 0x20, 0x40, 0x20    # the frame band above, and the band under it
OFF_CALL = BELOW - 0x1c
OFF_POINTER = BELOW - 0x18
OFF_EDI = BELOW - 0x14
OFF_BUFFER = BELOW - 0x10
OFF_EBP = BELOW - 4
OFF_RET = BELOW
OFF_ARG0, OFF_ARG1, OFF_ARG2 = BELOW + 4, BELOW + 8, BELOW + 0xc
SCRATCH = 0x80
CALL_LIMIT = 100000
EDGES = (0, 1, 0x7F, 0x80, 0xFE, 0xFF, 0x7FFF, 0x8000, 0xFFFF, 0x7FFFFFFF, 0x80000000)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CMD_ENUMERATION = tuple(range(0x10))          # the opcode byte over a nibble, fixed cases
ARG_ROTATION = ((0, 0, 0), (0x0000FFFF, 0xFFFF0000, 0x12345678),
                (0x80000001, 0x00007FFF, 0xFFFFFFFF), (0x0000DEAD, 0xBEEF0000, 0x00010001))
EDGE_CASES = ((0x7F, 0x7FFF, (0x0000FFFF, 0x00000001, 0x80000000)),
              (0x80, 0x8000, (0x7FFFFFFF, 0xFFFFFFFF, 0x0000FFFF)),
              (0xFE, 0xFFFE, (0x80000000, 0x00007FFF, 0x12345678)),
              (0xFF, 0xFFFF, (0, 0x80000000, 0x7FFFFFFF)))
CLOBBER = 0x7A061C                # what a callee could leave in a register it keeps


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


DROP_STORE = {"cmd_store_dropped": 0, "edx_word_dropped": 1, "arg0_word_dropped": 2,
              "arg1_word_dropped": 3, "arg2_word_dropped": 4}
WRONG_SOURCE = {"cmd_from_arg0": (0, 2), "edx_word_from_arg0": (1, 2),
                "arg0_word_from_edx": (2, 1)}


def packet(seed, fields, mutation=""):
    """The 12 bytes of the local buffer: the pattern of its slot in the frame with the
    five stores over it, the last 3 bytes as they were, and the planted defect of
    ``mutation`` on the store it names."""
    data = bytearray(pattern(FRAME, seed & 0x7F)[OFF_BUFFER:OFF_BUFFER + BUFFER_SIZE])
    for index, (offset, width) in enumerate(SLOTS):
        value = fields[index]
        if DROP_STORE.get(mutation) == index:
            continue
        source = WRONG_SOURCE.get(mutation, (-1, -1))[0]
        if source == index:
            value = fields[WRONG_SOURCE[mutation][1]] & ((1 << (8 * width)) - 1)
        if mutation == "last_field_dword_copied" and index == 4:
            data[offset:offset + 4] = dword(value)
        elif mutation == "words_big_endian" and width == 2:
            data[offset:offset + 2] = value.to_bytes(2, "big")
        else:
            data[offset:offset + width] = value.to_bytes(width, "little")
    if mutation == "buffer_tail_zeroed":
        data[BUFFER_STORED:] = b"\x00" * (BUFFER_SIZE - BUFFER_STORED)
    return bytes(data)


def frame_image(seed, case, mutation="", drop=(), buffer_at=OFF_BUFFER, pointer=None):
    """The stack region as the call should leave it: the pattern with the return word
    emu.call pushed, the three arguments, the saved EBP and EDI, the pointer the frame
    pushes and the 12 bytes of the local buffer, all from the case inputs."""
    (arguments, incoming, _answer, _seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_EBP, incoming["ebp"]),
              (OFF_EDI, incoming["edi"]),
              (OFF_POINTER, BUFFER if pointer is None else pointer),
              (OFF_CALL, RETURN_SITE), (OFF_ARG0, arguments[0]), (OFF_ARG1, arguments[1]),
              (OFF_ARG2, arguments[2]))
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    fields = (incoming["ecx"] & 0xFF, incoming["edx"] & 0xFFFF,
              (arguments[0] & 0xFFFF), (arguments[1] & 0xFFFF), (arguments[2] & 0xFFFF))
    data[buffer_at:buffer_at + BUFFER_SIZE] = packet(seed, fields, mutation)
    return bytes(data)


class Rig:
    """One emulator with the sender hooked; each case re-rolls the arguments, the
    incoming registers, the answer and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(SENDER, self.on_send, SENDER_STACK)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_send(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        buffer = machine.arg(0)
        self.events += (("send", buffer, machine.read(buffer, BUFFER_SIZE),
                         mu.reg_read(UC_X86_REG_EDI), esp - ENTRY_ESP, machine.r32(esp),
                         mu.reg_read(UC_X86_REG_EAX), mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EBX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(arguments, incoming, answer, seed): set the state, call the function with
        its three stack words, and return what it did and left behind."""
        (arguments, incoming, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer = answer
        self.events = ()
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, (seed + 4) & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.call(FUNC, *arguments, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "under": bytes(machine.read(ENTRY_ESP - BELOW - UNDER, UNDER)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def incoming_of(index, ecx=None, edx=None):
    """The registers the case hands the function: one distinct value per register,
    with the ECX and the EDX the case picks."""
    return dict(eax=0x30000000 + index, ebx=0x0C000000 + index,
                ecx=(0xAABBCC00 + index) if ecx is None else ecx,
                edx=(0x11220000 + index) if edx is None else edx,
                esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(arguments, incoming, answer, seed): the opcode byte over 0x00..0x0f with the
    arguments rotating through four patterns, then the byte and the words on 0x7f /
    0x80 and on 0xfe / 0xff / 0xffff with arguments whose high words differ from the
    words that reach the buffer."""
    cases = [(ARG_ROTATION[index % len(ARG_ROTATION)],
              incoming_of(index, ecx=cmd, edx=0x11220000 | index),
              0x40000000 + index * 16 + 3, index)
             for index, cmd in enumerate(CMD_ENUMERATION)]
    for index, (cmd, word, arguments) in enumerate(EDGE_CASES):
        base = len(CMD_ENUMERATION) + index
        cases.append((arguments, incoming_of(base, ecx=cmd, edx=0x99000000 | word),
                      0x50000000 + index * 7, base))
    return cases


def random_case(rng):
    """Three random arguments, one of them 0 or on an edge once out of five times,
    random incoming registers, one opcode byte on an edge once out of five times and
    one answer that differs from the incoming EAX."""
    arguments = []
    for _ in range(3):
        roll = rng.randrange(5)
        if roll == 0:
            arguments.append(0)
        elif roll == 4:
            arguments.append(rng.choice(EDGES))
        else:
            arguments.append(rng.getrandbits(32))
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    if rng.randrange(5) == 0:
        incoming["ecx"] = rng.choice(EDGES[:6]) | (rng.getrandbits(24) << 8)
    return (tuple(arguments), incoming, rng.getrandbits(32), rng.getrandbits(8))


def fields_of(case):
    """The five values the stores take: the byte CL, the word of the incoming EDX and
    the low words of the three arguments, in the order the frame stores them."""
    (arguments, incoming, _answer, _seed) = case
    return (incoming["ecx"] & 0xFF, incoming["edx"] & 0xFFFF,
            (arguments[0] & 0xFFFF), (arguments[1] & 0xFFFF), (arguments[2] & 0xFFFF))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    sender gets the buffer pointer and the nine bytes it holds with EDI 9, the answer
    comes back in EAX and the frame keeps what the disassembly says it keeps."""
    (arguments, incoming, answer, seed) = case
    fields = fields_of(case)
    ecx = (incoming["ecx"] & 0xFFFF0000) | (arguments[1] & 0xFFFF)
    edx = (incoming["edx"] & 0xFFFF0000) | (arguments[2] & 0xFFFF)
    events = ()
    if mutation != "send_skipped":
        pointer = BUFFER
        if mutation == "buffer_points_at_saved_edi":
            pointer = SAVED_EDI
        elif mutation == "buffer_points_at_ebp":
            pointer = FRAME_EBP
        length = 8 if mutation == "length_is_eight" else LENGTH
        data = packet(seed, fields, mutation)
        events = (("send", pointer, data, length, HOOK_ESP - ENTRY_ESP, RETURN_SITE,
                   BUFFER, ecx, edx, incoming["ebx"], incoming["esi"], FRAME_EBP),)
    eax = answer
    if mutation == "answer_ignored":
        eax = incoming["eax"]
    elif mutation == "eax_is_zero":
        eax = 0
    frame_at = OFF_BUFFER
    pointer = None
    if mutation == "buffer_one_byte_low":
        frame_at = OFF_BUFFER - 1
    elif mutation == "buffer_points_at_saved_edi":
        pointer = SAVED_EDI
    elif mutation == "buffer_points_at_ebp":
        pointer = FRAME_EBP
    drop = ()
    for name, offset in (("saved_ebp_missing", OFF_EBP), ("saved_edi_missing", OFF_EDI),
                         ("buffer_word_missing", OFF_POINTER), ("call_word_missing", OFF_CALL),
                         ("return_word_missing", OFF_RET), ("argument_word_missing", OFF_ARG1)):
        if mutation == name:
            drop = (offset,)
    under = pattern(UNDER, (seed + 4) & 0x7F)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:0x10] + b"\x00" + scratch[0x11:]
    if mutation == "band_under_written":
        under = under[:0x10] + b"\x00" + under[0x11:]
    return {
        "events": events,
        "frame": frame_image(seed, case, mutation, drop, frame_at, pointer),
        "under": under,
        "scratch": scratch,
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": (0 if mutation == "ecx_is_zero" else
                (incoming["ecx"] if mutation == "ecx_kept" else ecx)),
        "edx": incoming["edx"] if mutation == "edx_kept" else edx,
        "esi": CLOBBER if mutation == "esi_not_kept" else incoming["esi"],
        "edi": LENGTH if mutation == "edi_not_restored" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "under", "scratch", "eax", "ebx", "ecx", "edx",
               "esi", "edi", "ebp", "esp")

MUTATIONS = ("send_skipped", "length_is_eight", "buffer_points_at_saved_edi",
             "buffer_points_at_ebp", "cmd_store_dropped", "edx_word_dropped",
             "arg0_word_dropped", "arg1_word_dropped", "arg2_word_dropped",
             "cmd_from_arg0", "edx_word_from_arg0", "arg0_word_from_edx",
             "last_field_dword_copied", "words_big_endian", "buffer_tail_zeroed",
             "buffer_one_byte_low", "saved_ebp_missing", "saved_edi_missing",
             "buffer_word_missing", "call_word_missing", "return_word_missing",
             "argument_word_missing", "answer_ignored", "eax_is_zero", "edx_kept",
             "edi_not_restored", "ecx_is_zero", "ecx_kept", "ebx_is_zero",
             "esi_not_kept", "ebp_not_restored", "esp_off_by_four", "heap_written",
             "band_under_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "under", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()