# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004199a0 of game.exe 1.14d, the audio stream destructor, against a
model transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python audio_stream_dtor.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004199a0

`FUN_004199a0` (172 bytes, 0x4199a0..0x419a4b) takes the stream in `ECX` and
ends on a bare `RET`, so it cleans no stack word. It opens an SEH frame
(state word -1, zeroed at `0x4199cf`, handler `0x6c9e98`, the previous
`FS:[0]`, the pushed `ECX` rewritten with the stream, the saved `ESI`/`EDI`
and the security cookie at `0x749de0` XORed with `EBP`), then runs three
stages:

    004199ca  MOV EDI,dword ptr [ESI + 0x8]  ; the file
    004199d8  ADD dword ptr [EDI + 0x144],-0x1
    004199e3  CALL 0x00419070                ; at 0: the file teardown
    004199f2  CALL 0x00412650                ; then SMemFree, tag 0x6cc824
    004199fa  TEST EAX,EAX / CMP [ESI+0x44]  ; the buffer at +0x3c
    00419a0a  CALL EDX                       ; its vtable slot +8, the buffer pushed
    00419a24  MOV dword ptr [ECX],EDX        ; the unlink of the stream itself

The file drop runs `FUN_00419070` (sfile_handle_teardown, names.tsv) and the
free only when the +0x144 count reaches 0. The buffer release reads the
vtable from the buffer, takes slot +8 and calls it thiscall with the buffer
pushed as the stack word. The unlink is the idiom this cluster shares: the
next `P = [stream]` gates it, the encoded previous `C = [stream+4]` resolves
to `~C` when it is signed-negative and to `stream + C - [P+4]` otherwise,
the slot takes `P`, `[P+4]` takes `C` and both stream words clear. The
epilogue restores `FS:[0]` and pops `ECX` from the cookie slot, so `ECX` at
the `RET` is the cookie XOR `EBP`, and `ESI`/`EDI`/`EBX` come back as they
went in.

`XrefsTo 0x4199a0` on 2026-12-17 lists five call sites: `0x419a56` in
`FUN_00419a50`, `0x419bb4` in `FUN_00419b90`, `0x419fdf` in `FUN_00419f30`,
`0x41a086` in `FUN_0041a020` (sfile_request_release, names.tsv) and
`0x41aa3a` in `FUN_0041a990`. Each caller drops its own reference count
(first the file at +0x144 here, then the stream at +0x4c) and frees the
stream block itself after the destructor answers.

The two helpers and the release slot are hooked as recorders, so what this
claims is the destructor itself: the frame words, the `FS:[0]` chain and what
it restores, which stage each field triggers, the unlink, the residual stack
words the calls leave, and the registers the `RET` keeps. 45 planted bugs
are checked: the frame words (the state word kept as pushed, handler,
previous `FS:[0]`, the stream slot, `ESI`, `EDI`, the cookie, the saved
`EBP`), the restore and the chain
set during the body, the file drop (skipped, wrong count offset, not
decremented, teardown or free missing, swapped, wrong tag, a lost word), the
release (skipped, ignoring the flag or the buffer, the wrong `ECX`, a lost
argument, slot +0, the wrong flag offset), the unlink (skipped, run with a
null next, the sign test flipped, the previous not complemented, two slot
formulas missing a term, the backlink or slot word not written, the pair not
cleared), the register residuals (EAX kept, ECX kept, EDX kept, EBX/ESI/EDI/
EBP not kept), the stack (ESP off by four, residual words lost, the edges
below and above written, a write past the stream block).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP,
                               UC_X86_REG_EIP)

import emu

FUNC = 0x4199A0
NAME = "audio_stream_dtor"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = bytes.fromhex("558bec6aff68989e6c00"   # PUSH EBP, the SEH state and handler
                      "64a100000000"           # MOV EAX,FS:[0]
                      "50515657"               # the previous FS:[0], ECX, ESI, EDI
                      "a1e09d740033c550"       # the cookie, XOR EBP, push
                      "8d45f464a300000000")    # LEA EAX,[EBP-0xc], MOV FS:[0],EAX
TAIL_AT = FUNC + 0x9B                          # 0x419a3b
TAIL = bytes.fromhex("8b4df464890d00000000"   # close the frame
                     "595f5e8be55dc3")        # POP ECX, POP EDI, POP ESI, MOV ESP,EBP, POP EBP, RET
HANDLER = 0x6C9E98                             # the SEH handler word
COOKIE_AT = 0x749DE0                           # the security cookie the frame XORs
COOKIE = 0xBB40E64E                            # the dword there in this image
TEARDOWN = 0x419070                            # sfile_handle_teardown (names.tsv)
FREE = 0x412650                                # SMemFree, four stack words
TAG = 0x6CC824                                 # the "delete" tag the free carries
FREE_RET = 0x4199F7                            # what the free CALL leaves
RELEASE_RET = 0x419A0C                         # what the release CALL leaves
TEARDOWN_ANS = 0x5A5A5A5A
FREE_ANS = 0xA5A5A5A5
RELEASE_ANS = 0xC3C3C3C3
FILE_OFF = 8                                   # the file the stream holds
COUNT_OFF = 0x144                              # the file's reference count
BUF_OFF = 0x3C                                 # the buffer object
FLAG_OFF = 0x44                                # the release gate
STREAM = 0x24000000                            # the stream record
STREAM_SIZE = 0x48
FILE = 0x24010000                              # the file record
FILE_SIZE = 0x148
BUFFER = 0x24020000                            # the buffer object
BUFFER_SIZE = 0x10
VTABLE = 0x24021000                            # its fake vtable
VTABLE_SIZE = 0x10
NEXT = 0x24030000                              # the next of the stream's link
NEXT_SIZE = 0x10
SLOT = 0x24040000                              # where the unlink writes
SLOT_SIZE = 0x10
EDGE = 0x10                                    # the bytes read on either side
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                        # the return word; the entry takes no stack word
ESP_AFTER_RET = ENTRY_ESP + 4                  # the RET pops the return word
WINDOW = 0x38                                  # the frame plus the residual call words
ABOVE = 0x28                                   # the caller side of the entry ESP
FRAME_EBP = 0x34                               # the PUSH EBP, at the top of the window
FRAME_STATE = 0x30
FRAME_HANDLER = 0x2C
FRAME_FS = 0x28                                # the previous FS:[0]
FRAME_STREAM = 0x24                            # the PUSH ECX, rewritten with the stream
FRAME_ESI = 0x20
FRAME_EDI = 0x1C
FRAME_COOKIE = 0x18                            # the cookie XOR EBP
CALL_RET_OFFSET = 0x14                         # the first word a CALL pushes over
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((STREAM, STREAM_SIZE + EDGE), (FILE, FILE_SIZE + EDGE),
          (BUFFER, BUFFER_SIZE + EDGE), (VTABLE, VTABLE_SIZE + EDGE),
          (NEXT, NEXT_SIZE + EDGE), (SLOT, SLOT_SIZE + EDGE))
NAMES = ("stream", "file", "buffer", "vtable", "next", "slot")
OBSERVABLES = NAMES + ("below", "above", "fs", "calls", "esp") + REGISTERS
VT_SLOT_AT = 0                                 # the release stub slot, set by the Rig

MUTATIONS = ("state_word_kept", "handler_word_lost", "fs_prev_word_lost",
             "esi_slot_lost", "edi_slot_lost", "cookie_word_lost",
             "saved_ebp_word_lost", "fs_not_restored", "fs_chain_not_set",
             "file_drop_skipped", "file_count_offset_is_140",
             "file_count_not_decremented", "teardown_not_called",
             "free_not_called", "teardown_after_free", "free_tag_is_820",
             "free_zero_word_lost", "release_skipped", "release_ignores_flag",
             "release_ignores_buffer", "release_ecx_is_buffer",
             "release_arg_is_0", "release_slot_is_first",
             "release_flag_offset_is_40", "unlink_skipped",
             "unlink_runs_when_p_zero", "prev_sign_test_flipped",
             "prev_not_complemented", "slot_missing_stream_term",
             "slot_missing_backlink_term", "backlink_not_written",
             "slot_word_not_written", "link_not_cleared",
             "eax_kept", "ecx_kept", "edx_kept", "ebx_not_kept",
             "esi_not_kept", "edi_not_kept", "ebp_not_kept",
             "esp_off_by_four", "residual_words_lost", "below_edge_written",
             "above_caller_written", "stream_written_past")


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def signed(value):
    return value - 0x100000000 if value & 0x80000000 else value


class Mem:
    """The fake blocks as plain dwords, so the model and the rig agree."""

    def __init__(self, words):
        self.words = dict(words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset))
                        for offset in range(0, size, 4))


def incoming_of(seed):
    """The registers the entry sees: the stream in ECX."""
    return {"eax": 0x60000000 + seed, "ebx": 0x0C000000 + seed,
            "ecx": STREAM, "edx": 0x30000000 + seed,
            "esi": 0x40000000 + seed, "edi": 0x10000000 + seed,
            "ebp": 0x7FFE0000 + seed}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[STREAM] = case["next_on"]
    words[STREAM + 4] = case["link_prev"]
    words[STREAM + FILE_OFF] = case["file"]
    words[STREAM + BUF_OFF] = case["buffer"]
    words[STREAM + FLAG_OFF] = case["flag"]
    if case["file"]:
        words[FILE + COUNT_OFF] = case["count"]
    if case["buffer"]:
        words[BUFFER] = VTABLE
    words[VTABLE + 8] = VT_SLOT_AT
    if case["next_on"]:
        words[NEXT + 4] = case["backlink"]
    return Mem(words)


def build(seed, file_form, count_form, buffer_form, link_form):
    """One case whose dereferences stay inside the fake blocks: the file is
    present or not with a count that reaches 0, stays or wraps; the buffer is
    present, gated by the flag or absent; the link either has a next to
    splice out (the encoded previous resolving to the slot block) or not."""
    incoming = incoming_of(seed)
    file = FILE if file_form else 0
    count = {"trigger": 1, "stay": 0x30 + seed, "wrap": 0}[count_form]
    if buffer_form == "both":
        buffer, flag = BUFFER, 0x6B000000 + seed
    elif buffer_form == "flag0":
        buffer, flag = BUFFER, 0
    elif buffer_form == "flag_only":
        buffer, flag = 0, 0x6B000000 + seed
    else:
        buffer, flag = 0, 0
    if link_form == "pos":
        prev = (0x1000 + seed) & MASK
        backlink = (STREAM + prev - SLOT) & MASK
    elif link_form == "neg":
        prev = (~SLOT) & MASK
        backlink = 0x51000000 + seed
    else:
        # P stays 0; C keeps a word the unlink would clear if it ever ran
        prev, backlink = 0x51000000 + seed, 0
    case = {"seed": seed, "file": file, "count": count, "buffer": buffer,
            "flag": flag, "next_on": NEXT if link_form != "none" else 0,
            "link_prev": prev, "backlink": backlink,
            "fs": 0x1BAD0000 + seed, "incoming": incoming}
    case["mem"] = image(case)
    return case


SHAPES = ((0, "trigger", "none", "none"),
          (0, "trigger", "both", "none"),
          (0, "trigger", "none", "pos"),
          (0, "trigger", "none", "neg"),
          (1, "trigger", "none", "none"),
          (1, "stay", "both", "pos"),
          (1, "trigger", "both", "neg"),
          (1, "stay", "flag0", "none"),
          (1, "wrap", "none", "pos"),
          (0, "trigger", "both", "pos"),
          (1, "wrap", "flag_only", "none"),
          (0, "trigger", "flag0", "neg"))


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    return build(seed, rng.randrange(2), rng.choice(("trigger", "stay", "wrap")),
                 rng.choice(("none", "both", "flag0", "flag_only")),
                 rng.choice(("none", "pos", "neg")))


def model(case, mutation=None):
    """What the entry should do, from the disassembly and the case only."""
    incoming = case["incoming"]
    mem = image(case)
    fs0 = case["fs"] if mutation == "fs_chain_not_set" else (ENTRY_ESP - 0x10) & MASK

    # the actual shapes, for the register residuals the RET keeps
    file0 = case["file"]
    zero = bool(file0) and (case["count"] - 1) & MASK == 0
    release0 = bool(case["buffer"]) and case["flag"] != 0
    unlink0 = bool(case["next_on"])

    # the file drop, 0x4199ca..0x4199f7
    steps = []
    count = case["count"]
    if file0 and mutation != "file_drop_skipped":
        off = 0x140 if mutation == "file_count_offset_is_140" else COUNT_OFF
        if mutation != "file_count_not_decremented":
            count = (count - 1) & MASK
            mem.w32(file0 + off, count)
        if count == 0:
            if mutation != "teardown_not_called":
                steps.append(("teardown", file0, incoming["edx"], (), fs0))
            if mutation != "free_not_called":
                tag = 0x6CC820 if mutation == "free_tag_is_820" else TAG
                words = (file0, tag, MASK, 0)
                if mutation == "free_zero_word_lost":
                    words = (file0, tag, MASK)
                steps.append(("free", file0, incoming["edx"], words, fs0))
    if mutation == "teardown_after_free" and len(steps) == 2:
        steps.reverse()

    # the buffer release, 0x4199f7..0x419a0a
    buffer = case["buffer"]
    flag = mem.r32(STREAM + (0x40 if mutation == "release_flag_offset_is_40"
                             else FLAG_OFF))
    release = bool(buffer) and bool(flag)
    if mutation == "release_skipped":
        release = False
    if mutation == "release_ignores_flag":
        release = release or (bool(buffer) and not flag)
    if mutation == "release_ignores_buffer":
        release = release or (not buffer and bool(flag))
    if release:
        vtable = buffer if mutation == "release_ecx_is_buffer" else mem.r32(buffer)
        slot = 0 if mutation == "release_slot_is_first" else 8
        arg = 0 if mutation == "release_arg_is_0" else buffer
        steps.append(("release", vtable, mem.r32(vtable + slot), (arg,), fs0))

    # the unlink of the stream, 0x419a0c..0x419a34
    following = mem.r32(STREAM)
    previous = mem.r32(STREAM + 4)
    run = bool(following)
    if mutation == "unlink_skipped":
        run = False
    if mutation == "unlink_runs_when_p_zero":
        run = True
    if run:
        negative = signed(previous) < 0
        if mutation == "prev_sign_test_flipped":
            negative = not negative
        if negative:
            slot = previous if mutation == "prev_not_complemented" \
                else (~previous) & MASK
        elif mutation == "slot_missing_stream_term":
            slot = (previous - mem.r32(following + 4)) & MASK
        elif mutation == "slot_missing_backlink_term":
            slot = (STREAM + previous) & MASK
        else:
            slot = (STREAM + previous - mem.r32(following + 4)) & MASK
        if mutation != "slot_word_not_written":
            mem.w32(slot, following)
        if mutation != "backlink_not_written":
            mem.w32(following + 4, previous)
        if mutation != "link_not_cleared":
            mem.w32(STREAM, 0)
            mem.w32(STREAM + 4, 0)

    # the frame and the residual call words, 0x4199a0..0x4199bf
    frame = bytearray(pattern(WINDOW, case["seed"]))
    frame[FRAME_EBP:FRAME_EBP + 4] = dword(0 if mutation == "saved_ebp_word_lost"
                                           else incoming["ebp"])
    frame[FRAME_STATE:FRAME_STATE + 4] = \
        dword(MASK if mutation == "state_word_kept" else 0)   # 0x4199cf zeroes it
    frame[FRAME_HANDLER:FRAME_HANDLER + 4] = \
        dword(0 if mutation == "handler_word_lost" else HANDLER)
    frame[FRAME_FS:FRAME_FS + 4] = dword(0 if mutation == "fs_prev_word_lost"
                                         else case["fs"])
    frame[FRAME_STREAM:FRAME_STREAM + 4] = dword(STREAM)
    frame[FRAME_ESI:FRAME_ESI + 4] = dword(0 if mutation == "esi_slot_lost"
                                           else incoming["esi"])
    frame[FRAME_EDI:FRAME_EDI + 4] = dword(0 if mutation == "edi_slot_lost"
                                           else incoming["edi"])
    frame[FRAME_COOKIE:FRAME_COOKIE + 4] = \
        dword(0 if mutation == "cookie_word_lost"
              else (COOKIE ^ (ENTRY_ESP - 4)) & MASK)
    if mutation != "residual_words_lost":
        if zero:                       # the free's four pushes over the frame
            frame[CALL_RET_OFFSET:CALL_RET_OFFSET + 4] = dword(0)
            frame[CALL_RET_OFFSET - 4:CALL_RET_OFFSET] = dword(MASK)
            frame[CALL_RET_OFFSET - 8:CALL_RET_OFFSET - 4] = dword(TAG)
            frame[CALL_RET_OFFSET - 0xC:CALL_RET_OFFSET - 8] = dword(file0)
            frame[CALL_RET_OFFSET - 0x10:CALL_RET_OFFSET - 0xC] = dword(FREE_RET)
        if release:
            frame[CALL_RET_OFFSET:CALL_RET_OFFSET + 4] = dword(buffer)
            frame[CALL_RET_OFFSET - 4:CALL_RET_OFFSET] = dword(RELEASE_RET)
    if mutation == "below_edge_written":
        frame[0:4] = dword(MASK)

    above = bytearray(pattern(ABOVE, (case["seed"] + 1) & 0x7F))
    above[0:4] = dword(emu.RET_MAGIC)
    if mutation == "above_caller_written":
        above[8:12] = dword(0)

    # the register residuals the RET keeps: 0x4199f7 reloads EAX with the
    # buffer on every path, the release or the unlink may overtake it, and
    # 0x419a0c reloads EDX with the next on every path
    eax = buffer
    if release0:
        eax = RELEASE_ANS
    if unlink0:
        eax = following
    edx = following
    kept = {"eax": incoming["eax"] if mutation == "eax_kept" else eax & MASK,
            "ecx": incoming["ecx"] if mutation == "ecx_kept"
            else (COOKIE ^ (ENTRY_ESP - 4)) & MASK,
            "edx": incoming["edx"] if mutation == "edx_kept" else edx & MASK}
    for name in ("ebx", "esi", "edi", "ebp"):
        kept[name] = 0 if mutation == name + "_not_kept" else incoming[name]

    whole = {"below": bytes(frame), "above": bytes(above),
             "fs": (ENTRY_ESP - 0x10) & MASK if mutation == "fs_not_restored"
             else case["fs"],
             "calls": steps,
             "esp": ENTRY_ESP if mutation == "esp_off_by_four" else ESP_AFTER_RET}
    for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
        whole[name] = mem.block(base, size)
    if mutation == "stream_written_past":
        block = whole["stream"]
        whole["stream"] = (block[:STREAM_SIZE] + dword(MASK)
                           + block[STREAM_SIZE + 4:])
    whole.update(kept)
    return whole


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
    """One emulator with the teardown, the free and the release slot hooked;
    each case refills the fake blocks and the frame sentinels."""

    def __init__(self, exe):
        global VT_SLOT_AT
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in ((STOCK_AT, STOCK, "head"), (TAIL_AT, TAIL, "tail")):
            if bytes(machine.read(at, len(stock))) != stock:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(stock)} "
                                 f"{what} bytes the oracle rebuilds")
        if bytes(machine.read(COOKIE_AT, 4)) != dword(COOKIE):
            raise SystemExit(f"0x{COOKIE_AT:08x} does not hold the cookie the oracle rebuilds")
        self.seen = ()
        machine.hook(TEARDOWN, self.teardown_call, 0)
        machine.hook(FREE, self.free_call, 4)
        VT_SLOT_AT = emu.STUB + 16 * (len(machine.slots) + 1)
        machine.slots[VT_SLOT_AT] = ("buf_release",
                                     lambda e: (self.release_call(e), 1))

    def fs0(self, machine):
        return int.from_bytes(machine.mu.mem_read(emu.TEB, 4), "little")

    def teardown_call(self, machine):
        """Take the file the entry hands over."""
        self.seen += (("teardown", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX), (),
                       self.fs0(machine)),)
        return TEARDOWN_ANS

    def free_call(self, machine):
        """Take the four words the entry pushes for SMemFree."""
        self.seen += (("free", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX),
                       tuple(machine.arg(i) for i in range(4)),
                       self.fs0(machine)),)
        return FREE_ANS

    def release_call(self, machine):
        """Take the buffer through its vtable slot, thiscall with one word."""
        self.seen += (("release", machine.mu.reg_read(UC_X86_REG_ECX),
                       machine.mu.reg_read(UC_X86_REG_EDX),
                       (machine.arg(0),), self.fs0(machine)),)
        return RELEASE_ANS

    def run(self, case):
        """A case dict: call the entry and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        mu.mem_write(emu.TEB, dword(case["fs"]))
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        machine.call(FUNC, limit=1_000_000, regs=dict(case["incoming"]))
        result = {"calls": list(self.seen),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "fs": int.from_bytes(mu.mem_read(emu.TEB, 4), "little"),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for name, (base, size) in zip(NAMES, BLOCKS, strict=False):
            result[name] = bytes(mu.mem_read(base, size))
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
        got = rig.run(case)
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
