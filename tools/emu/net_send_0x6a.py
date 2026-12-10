# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00478010 of game.exe 1.14d, the one-byte 0x6a send and the two counter
adds, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python net_send_0x6a.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00478010

`FUN_00478010` (`0x478010..0x478036`, 39 bytes, `DumpBytes 0x478010 0x478037`,
2026-12-08):

    00478010  PUSH EBP                       ; 55
    00478011  MOV EBP,ESP                    ; 8b ec
    00478013  PUSH ECX                       ; 51            the caller's ECX, kept in the frame
    00478014  LEA EAX,[EBP - 0x1]            ; 8d 45 ff      the local byte
    00478017  PUSH EAX                       ; 50            the buffer
    00478018  PUSH 0x0                       ; 6a 00         the flag
    0047801a  PUSH 0x1                       ; 6a 01         the length
    0047801c  MOV byte ptr [EBP - 0x1],0x6a  ; c6 45 ff 6a   the one byte of the packet
    00478020  CALL 0x0052ae50                ; e8 2b 2e 0b 00
    00478025  ADD dword ptr [0x007a6af8],0x1 ; 83 05 f8 6a 7a 00 01
    0047802c  ADD dword ptr [0x007a6b00],0x1 ; 83 05 00 6b 7a 00 01
    00478033  MOV ESP,EBP                    ; 8b e5         drops the saved ECX
    00478035  POP EBP                        ; 5d
    00478036  RET                            ; c3

The frame is `EBP` = the entry ESP - 4, so the local byte sits at the entry ESP -
5, inside the high byte of the dword the `PUSH ECX` left at the entry ESP - 8: the
saved `ECX` word comes back with its top byte replaced by `0x6a`, and nothing reads
it again because `MOV ESP,EBP` drops that slot. The raw send `FUN_0052ae50` -- the
`send(len, flag, buf)` net-join.md documents, whose own `CMP DX,0x204` reads
`[ebp+0x8]` as the length -- gets three stack words, length 1, flag 0 and the
buffer, and cleans them with its `RET 0xc`, so the hook takes 3. Then 1 is added to
the dwords at `DAT_007a6af8` and `DAT_007a6b00`, the pair the C->S senders keep
read and write together (`XrefsTo` on 2026-12-08 lists the two as read and written
in the functions `0x477ca0`, `0x477da0`, `0x477dd0`, `0x477ee0`, `0x477f70`,
`0x4781d0` twice and `0x478350`, plus this site, and none of those has a names.tsv
row), and the plain `RET` leaves the entry ESP + 4.
The answer of the send is not used: `EAX` comes back as whatever the send left.

`XrefsTo 0x478010` (2026-12-08) lists no reference, and `build/gaps/functions.tsv`
(2026-12-08) counts 0 callers and 1 callee.

Watched memory is the 0x40-byte image region at `0x7a6af0` (`DAT_007a6af8` at
+0x8 and `DAT_007a6b00` at +0x10, with the dwords beside them as decoys), the
0x40 bytes of stack at the entry ESP - 0x20 (the return word `emu.call` pushes,
the saved `EBP`, the saved `ECX` with its `0x6a` top byte, the buffer word, the
flag 0, the length 1 and the return word the `CALL` leaves at the entry ESP -
0x18, and the local byte at entry ESP - 5), the 0x20 bytes
under that frame, a heap buffer nothing may touch, `EAX` and the registers the
frame keeps, the `ESP` after the `RET`, `EIP == emu.RET_MAGIC` and the send event
(the three stack words the callee receives, the byte at the buffer, the `ESP` it
is entered at, the return address it reads from the stack and the registers it
finds). The send answers a fresh value per case and the model expects it back in
`EAX`. The fixed cases put the two counters on 0, on 1, on `0xffffffff` (the add
wraps to 0), on `0x80000000` and on `0x7fffffff`, and hand the function an `ECX`
whose top byte is `0x6a` once and is not otherwise, so the byte the local store
lands on shows.

`--mutation-check` plants one defect at a time in the model: the send
(`send_skipped`, `first_argument_is_zero`, `flag_argument_is_one`,
`buffer_points_at_ebp`, `byte_store_dropped`, `answer_ignored`), the counters
(`first_increment_dropped`, `second_increment_dropped`, `first_increment_is_two`,
`first_increment_at_sibling`), the frame (`saved_ebp_missing`,
`saved_ecx_missing`, `byte_at_sibling_offset`, `buffer_word_missing`,
`flag_word_missing`, `length_word_missing`, `return_word_missing`,
`call_word_missing`), the answer and
the registers (`eax_is_zero`, `eax_is_buffer`, `ebx_is_zero`, `ecx_is_zero`,
`edx_is_zero`, `esi_not_kept`, `edi_not_kept`, `ebp_not_restored`), the stack
(`esp_off_by_four`) and the sentinel (`heap_written`).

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

FUNC = 0x478010
NAME = "net_send_0x6a"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec518d45ff506a006a01c645ff6ae82b2e0b008305f86a7a0001"
                      "8305006b7a00018be55dc3")
SEND = 0x52AE50                    # the raw send net-join.md documents as (len, flag, buf)
SEND_STACK = 3                     # its RET 0xc pops the three words
FIRST_COUNTER, SECOND_COUNTER = 0x7A6AF8, 0x7A6B00
COUNTERS = (FIRST_COUNTER, SECOND_COUNTER)
COUNTER_AT, COUNTER_REGION = 0x7A6AF0, 0x40
SIBLING = 0x7A6AFC                 # the dword above the first counter, a decoy
LENGTH, FLAG = 1, 0                # the two immediate words the frame pushes
BYTE = 0x6A                        # the one byte of the packet, MOV byte ptr [ebp-1],0x6a
SITE = 0x15                        # the offset of 0x478025, past the CALL
MASK = 0xFFFFFFFF
BELOW, FRAME = 0x20, 0x40          # the watched stack region under, and over, the entry ESP
UNDER = 0x20                       # the watched band under that region
SCRATCH = 0x80
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC, no argument
FRAME_EBP = ENTRY_ESP - 4         # PUSH EBP / MOV EBP,ESP
BUFFER = ENTRY_ESP - 5            # LEA EAX,[EBP-0x1]: the local byte
ESP_AFTER_RET = ENTRY_ESP + 4     # the plain RET over the return word
HOOK_ESP = ENTRY_ESP - 24         # the five pushes and the return word
OFF_RET, OFF_EBP, OFF_ECX = BELOW, BELOW - 4, BELOW - 8
OFF_BUF, OFF_FLAG, OFF_LEN = BELOW - 12, BELOW - 16, BELOW - 20
OFF_CALL = BELOW - 24              # the return word the CALL pushes, left by the hook
OFF_BYTE = BELOW - 5              # the local byte, the top byte of the saved ECX slot
EDGES = (0, 1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def saved_ecx(ecx_in, top=BYTE):
    """The word the PUSH ECX leaves: the caller's ECX with its top byte taken by
    the local byte the frame stores over it."""
    return (ecx_in & 0xFFFFFF) | (top << 24)


def counter_image(seed, values, stores=(), extra=()):
    """The 0x40 bytes of the counter region: the pattern with the two case dwords
    at their slots, then each (address, value) the adds claim, from the inputs."""
    data = bytearray(pattern(COUNTER_REGION, seed & 0x7F))
    for address, value in zip(COUNTERS, values, strict=True):
        offset = address - COUNTER_AT
        data[offset:offset + 4] = dword(value)
    for address, value in list(stores) + list(extra):
        offset = address - COUNTER_AT
        if not 0 <= offset <= COUNTER_REGION - 4:
            raise ValueError(f"write at 0x{address:x} outside the region at 0x{COUNTER_AT:x}")
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def frame_image(seed, incoming, byte=BYTE, byte_at=OFF_BYTE, ecx_saved=None, drop=()):
    """The stack region as the call should leave it: the pattern with the return
    word emu.call pushed, the saved EBP, the saved ECX with its top byte the local
    byte, the buffer word, the flag and the length, and the local byte itself."""
    data = bytearray(pattern(FRAME, seed & 0x7F))
    saved = incoming["ecx"] if ecx_saved is None else ecx_saved
    writes = ((OFF_RET, emu.RET_MAGIC), (OFF_EBP, incoming["ebp"]), (OFF_ECX, saved),
              (OFF_BUF, BUFFER), (OFF_FLAG, FLAG), (OFF_LEN, LENGTH),
              (OFF_CALL, FUNC + SITE))
    for offset, value in writes:
        if offset not in drop:
            data[offset:offset + 4] = dword(value)
    if byte is not None:
        data[byte_at] = byte
    return bytes(data)


class Rig:
    """One emulator with the send hooked; each case re-rolls the two counters, the
    incoming registers, the answer and the sentinels."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes the oracle rebuilds")
        machine.hook(SEND, self.on_send, SEND_STACK)
        self.mutation = mutation
        self.scratch = machine.alloc(SCRATCH)
        self.events = ()
        self.answer = 0

    def on_send(self, machine):
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        buffer = machine.arg(2)
        self.events += (("send", machine.arg(0), machine.arg(1), buffer,
                         machine.mu.mem_read(buffer, 1)[0], esp - ENTRY_ESP,
                         machine.r32(esp), mu.reg_read(UC_X86_REG_EAX),
                         mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX),
                         mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                         mu.reg_read(UC_X86_REG_EBP)),)
        return self.answer

    def run(self, case):
        """(counters, incoming, answer, seed): set the state, call the function with
        no argument, and return what it did and left behind."""
        (values, incoming, answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answer = answer
        self.events = ()
        machine.mu.mem_write(COUNTER_AT, counter_image(seed, values))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 2) & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(ENTRY_ESP - BELOW - UNDER, pattern(UNDER, (seed + 4) & 0x7F))
        machine.call(FUNC, regs=incoming, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "counters": bytes(machine.read(COUNTER_AT, COUNTER_REGION)),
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


def incoming_of(index, ecx=None):
    """The registers the case hands the function: one distinct value per register,
    with an ECX the case picks."""
    return dict(eax=0x30000000 + index, ebx=0x0C000000 + index,
                ecx=(0xAABBCC00 + index) if ecx is None else ecx,
                edx=0x60000000 + index, esi=0x40000000 + index,
                edi=0x10000000 + index, ebp=0x7FFE0000 + index)


def fixed_cases():
    """(counters, incoming, answer, seed): the two counters on 0, on 1, on 0xffffffff where the add wraps
    to 0, one at a time on 0x80000000 and on 0x7fffffff, and on two values that
    differ; the ECX is on a top byte of 0x6a once and off it otherwise, so the byte
    the local store lands on shows."""
    counters_list = ((0, 0), (1, 1), (0xFFFFFFFF, 0xFFFFFFFF), (0x80000000, 0),
                     (0, 0x7FFFFFFF), (0x7FFFFFFF, 0x80000000), (0x11111111, 0x22222222),
                     (0xFFFFFFFF, 1))
    return [(counters, incoming_of(index, ecx=(0x6A112233 if index == 3 else None)),
             0x40000000 + index * 16 + 3, index)
            for index, counters in enumerate(counters_list)]


def random_case(rng):
    """Two random counters, one of them 0 or on an edge once out of five times,
    random incoming registers and one answer that differs from the other."""
    values = []
    for _ in range(len(COUNTERS)):
        roll = rng.randrange(5)
        if roll == 0:
            values.append(0)
        elif roll == 4:
            values.append(rng.choice(EDGES))
        else:
            values.append(rng.getrandbits(32))
    incoming = dict((name, rng.getrandbits(32)) for name in REGISTERS)
    if rng.randrange(5) == 0:
        incoming["ecx"] = (BYTE << 24) | rng.getrandbits(24)
    return (tuple(values), incoming, rng.getrandbits(32), rng.getrandbits(8))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only:
    the send takes the length, the flag and the buffer the frame built, the two
    counters take the value the add leaves and the answer comes back in EAX."""
    (values, incoming, answer, seed) = case
    first, second = ((value + 1) & MASK for value in values)
    counters = {FIRST_COUNTER: first, SECOND_COUNTER: second}
    extra = ()
    if mutation == "first_increment_dropped":
        counters = {FIRST_COUNTER: values[0], SECOND_COUNTER: second}
    elif mutation == "second_increment_dropped":
        counters = {FIRST_COUNTER: first, SECOND_COUNTER: values[1]}
    elif mutation == "first_increment_is_two":
        counters = {FIRST_COUNTER: (values[0] + 2) & MASK, SECOND_COUNTER: second}
    elif mutation == "first_increment_at_sibling":
        counters = {FIRST_COUNTER: values[0], SECOND_COUNTER: second}
        extra = ((SIBLING, (values[0] + 1) & MASK),)
    events = ()
    if mutation != "send_skipped":
        length = 0 if mutation == "first_argument_is_zero" else LENGTH
        flag = FLAG if mutation != "flag_argument_is_one" else 1
        if mutation == "buffer_points_at_ebp":
            buffer, byte = FRAME_EBP, incoming["ebp"] & 0xFF
        else:
            buffer, byte = BUFFER, BYTE
        if mutation == "byte_store_dropped":
            byte = pattern(FRAME, seed & 0x7F)[OFF_BYTE]
        events = (("send", length, flag, buffer, byte, HOOK_ESP - ENTRY_ESP,
                   FUNC + SITE, buffer, incoming["ecx"], incoming["edx"],
                   incoming["esi"], incoming["edi"], FRAME_EBP),)
    eax = answer
    if mutation == "answer_ignored":
        eax = incoming["eax"]
    elif mutation == "eax_is_zero":
        eax = 0
    elif mutation == "eax_is_buffer":
        eax = BUFFER
    frame = frame_image(seed, incoming)
    if mutation == "byte_at_sibling_offset":
        frame = frame_image(seed, incoming, byte_at=OFF_BYTE - 1,
                            ecx_saved=incoming["ecx"])
    elif mutation == "byte_store_dropped":
        frame = frame_image(seed, incoming, byte=None, ecx_saved=incoming["ecx"])
    for name, offset in (("saved_ebp_missing", OFF_EBP), ("saved_ecx_missing", OFF_ECX),
                         ("buffer_word_missing", OFF_BUF), ("flag_word_missing", OFF_FLAG),
                         ("length_word_missing", OFF_LEN), ("return_word_missing", OFF_RET),
                         ("call_word_missing", OFF_CALL)):
        if mutation == name:
            frame = frame_image(seed, incoming, drop=(offset,))
    under = pattern(UNDER, (seed + 4) & 0x7F)
    scratch = pattern(SCRATCH, (seed + 2) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:0x10] + b"\x00" + scratch[0x11:]
    return {
        "events": events,
        "counters": counter_image(seed, values, counters.items(), extra),
        "frame": frame,
        "under": under,
        "scratch": scratch,
        "eax": eax,
        "ebx": 0 if mutation == "ebx_is_zero" else incoming["ebx"],
        "ecx": 0 if mutation == "ecx_is_zero" else incoming["ecx"],
        "edx": 0 if mutation == "edx_is_zero" else incoming["edx"],
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0x7A061C if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": 0 if mutation == "ebp_not_restored" else incoming["ebp"],
        "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "counters", "frame", "under", "scratch", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("send_skipped", "first_argument_is_zero", "flag_argument_is_one",
             "buffer_points_at_ebp", "byte_store_dropped", "answer_ignored",
             "first_increment_dropped", "second_increment_dropped",
             "first_increment_is_two", "first_increment_at_sibling",
             "saved_ebp_missing", "saved_ecx_missing", "byte_at_sibling_offset",
             "call_word_missing", "buffer_word_missing", "flag_word_missing",
             "length_word_missing",
             "return_word_missing", "eax_is_zero",
             "eax_is_buffer", "ebx_is_zero", "ecx_is_zero", "edx_is_zero",
             "esi_not_kept", "edi_not_kept", "ebp_not_restored", "esp_off_by_four",
             "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("counters", "frame", "under", "scratch"):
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
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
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