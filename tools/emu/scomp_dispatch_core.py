# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x41e720 SCOMP.CPP dispatcher core of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python scomp_dispatch_core.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0041e720

`FUN_0041e720` (416 bytes, 0x41e720..0x41e8c0) takes five stack words
(a0 destination, a1 pointer to the size, a2 source, a3 source size, a4 a
handler word) and answers 1 or 0 with `RET 0x14`:

    0041e720  PUSH EBP
    0041e726  MOV EAX,[EBP + 0xc]        ; a1, the size in/out
    0041e729  MOV ECX,[EAX]              ; the requested size
    0041e72b  MOV EDX,[EBP + 0x8]        ; a0, the destination
    0041e736  MOV ESI,[EBP + 0x14]       ; a3, the source size
    0041e745  MOV EDI,[EBP + 0x10]       ; a2, the source
    0041e75c  MOV [EBP - 0x4],ECX        ; the requested size, kept
    0041e75f  JNZ 0x0041e773             ; a0 set, size >= a3, a2 set, a3 >= 1
    0041e761  PUSH 0x57
    0041e763  CALL 0x0041c340            ; the error reporter, ret 4
    0041e770  RET 0x14                   ; ... and the answer is 0
    0041e773  CMP ESI,ECX                ; a3 == the requested size
    0041e777  CMP EDX,EDI                ; a0 == a2
    0041e779  JZ 0x0041e8b2              ; same buffer: nothing runs
    0041e77f  PUSH ESI                   ; a3
    0041e780  PUSH EDI                   ; a2
    0041e781  PUSH EDX                   ; a0
    0041e782  CALL 0x0041d2a0            ; storm_mem_copy_memcpy, ret 0xc
    0041e795  MOVZX ECX,byte ptr [EDI]   ; the method byte
    0041e798  ADD EDI,0x1                ; the payload starts behind it
    0041e79b  SUB ESI,0x1                ; the payload size
    ... the five method bits 0x8, 0x2, 0x1, the sign bit and 0x40 are counted
        and cleared; a bit outside 0xcb jumps to the epilogue with 0 ...
    0041e7f9  CMP EAX,0x2                ; two method bits or more
    0041e7fc  JNC 0x0041e810
    0041e801  CMP EBX,EDI                ; the payload and a0 ranges overlap
    0041e80a  JBE 0x0041e821
    0041e80c  TEST EAX,EAX
    0041e80e  JZ 0x0041e821
    0041e810  MOV EAX,[EBP - 0x4]        ; the requested size
    0041e813  LEA EBX,[EBP - 0x10]
    0041e816  CALL 0x0041e440            ; scomp_shared_buffer, plain ret
    0041e821  MOV ESI,0x6cfee8           ; the {mask, function} table
    0041e830  TEST dword ptr [ESI - 0x4],ECX
    0041e833  JZ 0x0041e887              ; this entry's bit is not asked
    0041e83b  SUB ECX,0x1                ; the method count steps down
    0041e83e  TEST CL,0x1
    0041e844  JNZ 0x0041e849
    0041e846  MOV EDI,[EBP + 0x8]        ; an odd count stages on a0
    0041e849  LEA ECX,[EDI + EBX*0x1]    ; staged + payload
    ... the range is clamped against a2+1 and the shared buffer ...
    0041e870  PUSH ECX                   ; a4
    0041e871  PUSH EBX                   ; the payload size
    0041e872  MOV [EBP - 0x8],EDX        ; preloaded with the requested size
    0041e875  PUSH EAX                   ; a2 + 1
    0041e87d  CALL EAX                   ; the entry, ret 0xc
    0041e87f  MOV EBX,[EBP - 0x8]        ; the size the entry wrote
    0041e892  CMP EAX,ECX                ; the produced buffer against a0
    0041e89c  CALL 0x0041d2a0            ; the copy to a0, when they differ
    0041e8ab  MOV [ECX],EBX              ; the size out
    0041e8ad  CALL 0x0041e510            ; scomp_buffer_release, ret 4
    0041e8b4  MOV EAX,0x1

names.tsv gives `FUN_0041d2a0` as `storm_mem_copy_memcpy`, `FUN_0041e440` as
`scomp_shared_buffer`, `FUN_0041e510` as `scomp_buffer_release` and
`FUN_0041c340` as the error reporter the Storm file helpers call with 0x57.
The five table entries are named already: `FUN_0041e000`
(`scomp_explode_work_buffer`), `FUN_0041e340` (`storm_unpack_forward`),
`FUN_0041f9e0`, `FUN_0041e400` and `FUN_0041e3a0` (the two word-copy
forwarders). storm-file.md:350 documents the stdcall forwarder `FUN_0041ea20`
that reaches this core with a0..a3 and a fifth zero word, and
scomp-shared-buffer.md covers the buffer the core borrows.

So the core is SCOMP.CPP's dispatcher: it refuses a null destination, a source
smaller than the source size, a null source or a zero source size; a source
size equal to the requested size copies straight to the destination; otherwise
the method byte picks table entries, two bits or more (or one bit whose payload
range overlaps the destination) borrow the shared work buffer, each entry runs
on the destination or on the buffer as the count steps down, the produced
buffer is copied to the destination, the size is written back and the buffer is
given back. The destination slot (a2) and the source size slot (a3) of the
caller are reused as locals, so their words are part of the observable.

## The oracle

The five table entries, the error reporter, the copy, the shared buffer and the
release are hooked with their own stack word counts. Each entry records its
thiscall register, the size word it was handed, the three stack words and the
size it writes back; the copy, the release and the shared buffer record their
words. The observables are the ordered calls, the answer, the five caller slot
words after the run and the size word. `--mutation-check` plants one defect at
a time in the model and requires each of them to be caught. Checks game.exe
only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESI)

import emu

FUNC = 0x41E720
NAME = "scomp_dispatch_core"
ASSERT = 0x41C340                                  # the error reporter, one word
COPY = 0x41D2A0                                    # storm_mem_copy_memcpy, three words
SHARED = 0x41E440                                  # scomp_shared_buffer, no word
RELEASE = 0x41E510                                 # scomp_buffer_release, one word
ASSERT_CODE = 0x57
MARKER = 0x7                                       # what the shared buffer hands back
# the {mask, function} pairs of the table, in the order the walk meets them
# (the cursor starts at 0x6cfee8 and steps down by 8 to 0x6cfecc)
TABLE = ((0x8, 0x41E000), (0x2, 0x41E340), (0x1, 0x41F9E0),
         (0x80, 0x41E400), (0x40, 0x41E3A0))
LEGAL_BITS = (0x8, 0x2, 0x1, 0x80, 0x40)           # the counting order
METHOD_MASK = 0xCB
METHODS = (0x0, 0x1, 0x2, 0x4, 0x8, 0x10, 0x20, 0x40, 0x80, 0xC0,
           0x3, 0x9, 0x41, 0x82, 0x83, 0xC3, 0xCB)
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(e, name):
    constant = {"EAX": UC_X86_REG_EAX, "EBX": UC_X86_REG_EBX,
                "ECX": UC_X86_REG_ECX, "EDX": UC_X86_REG_EDX,
                "ESI": UC_X86_REG_ESI}[name]
    return _u32(e.mu.reg_read(constant))


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.sizes = {}
        self.buffer = 0
        self.pool = machine.alloc(0x8000)
        self.size_ptr = machine.alloc(0x20)

    def install(self):
        m = self.machine
        m.hook(ASSERT, self.report, 1)
        m.hook(COPY, self.copy, 3)
        m.hook(SHARED, self.shared, 0)
        m.hook(RELEASE, self.release, 1)
        for index, (_mask, address) in enumerate(TABLE):
            m.hook(address, self.make_entry(index), 3)

    def report(self, e):
        self.trace.append(("assert", _u32(e.arg(0))))
        return 0

    def copy(self, e):
        self.trace.append(("copy", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
        return 0

    def shared(self, e):
        self.trace.append(("shared", _reg(e, "EAX")))
        e.mu.mem_write(_reg(e, "EBX"), struct.pack("<I", MARKER))
        return self.buffer

    def release(self, e):
        self.trace.append(("release", _reg(e, "ESI"), _u32(e.arg(0))))
        return 0

    def make_entry(self, index):
        def entry(e):
            mask, _address = TABLE[index]
            out = _reg(e, "EDX")
            self.trace.append(("work", mask, _reg(e, "ECX"), e.r32(out),
                               _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            size = self.sizes[index]
            e.mu.mem_write(out, struct.pack("<I", size))
            return size
        return entry

    def run(self, cfg):
        """The events, the answer, the caller's slot words and the size word."""
        machine = self.machine
        self.trace = []
        self.sizes = cfg["sizes"]
        self.buffer = cfg["buffer"]
        if cfg["src"]:
            machine.mu.mem_write(cfg["src"], bytes([cfg["method"]]))
        machine.w32(cfg["size_ptr"], cfg["size_word"])
        base = emu.STACK + emu.STACK_SIZE - 0x1000
        answer = machine.call(FUNC, cfg["dst"], cfg["size_ptr"], cfg["src"],
                              cfg["count"], cfg["extra"], limit=CALL_LIMIT)
        words = tuple(machine.r32(base - 20 + 4 * index) for index in range(5))
        return {"events": tuple(self.trace), "answer": answer, "words": words,
                "size_out": machine.r32(cfg["size_ptr"])}


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(rig, seed, **overrides):
    """A case: the two buffers, the method byte, the sizes and the five words
    the table entries answer with."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    cfg.setdefault("dst", rig.pool + cfg.pop("dst_off", rng.choice((0x0, 0x10, 0x40))))
    cfg.setdefault("src", rig.pool + cfg.pop("src_off", rng.choice((0x0, 0x1000))))
    cfg.setdefault("count", rng.randint(1, 0x40))
    cfg.setdefault("size_word", max(0, cfg["count"] + rng.choice((-4, -1, 0, 0, 8, 0x100))))
    cfg.setdefault("method", rng.choice(METHODS))
    cfg.setdefault("extra", rng.getrandbits(32))
    cfg.setdefault("sizes", tuple(rng.getrandbits(20) for _index in TABLE))
    cfg.setdefault("size_ptr", rig.size_ptr)
    cfg.setdefault("buffer", rig.pool + 0x6000)
    return cfg


def _clamp(staged, payload, payload_at, buffer, dst, claim):
    """The staged buffer of one entry, clamped against the payload range."""
    if staged + payload <= payload_at and claim != "clamp_keep_first_dropped":
        return staged
    if _u32(payload + payload_at) <= staged and claim != "clamp_keep_second_dropped":
        return staged
    if staged + payload <= buffer:
        return buffer
    if _u32(payload + buffer) > staged:
        return buffer if claim == "clamp_fallback_swapped" else dst
    return dst if claim == "clamp_fallback_swapped" else buffer


def model(cfg, claim=None):
    """The events, the answer, the slot words and the size word the run should
    leave; a claim plants one wrong rule the real code has to break."""
    events = []
    dst = cfg["dst"]
    src = cfg["src"]
    count = cfg["count"]
    wanted = cfg["size_word"]
    extra = cfg["extra"]
    words = [dst, cfg["size_ptr"], src, count, extra]
    size_out = wanted

    refused = dst == 0 and claim != "guard_null_dropped"
    refused = refused or (wanted < count and claim != "guard_size_dropped")
    refused = refused or (src == 0 and claim != "guard_src_dropped")
    refused = refused or (count < 1 and claim != "guard_count_dropped")
    if refused:
        if claim != "assert_dropped":
            events.append(("assert", ASSERT_CODE + 1 if claim == "assert_code_wrong"
                           else ASSERT_CODE))
        return events, 0, tuple(words), size_out

    if count == wanted:
        same = dst == src
        if same and claim != "equal_same_copy":
            return events, 1, tuple(words), size_out
        if claim != "equal_copy_dropped":
            events.append(("copy", dst, src, count))
        return events, 1, tuple(words), size_out

    method = cfg["method"]
    bits = sum(1 for bit in LEGAL_BITS if method & bit)
    if claim == "method_count_wrong":
        bits = _u32(bits + 1)
    if method & ~METHOD_MASK and claim != "method_mask_wrong":
        words[3] = bits
        return events, 1 if claim == "method_reject_answer" else 0, tuple(words), size_out

    payload = _u32(count - 1)
    payload_at = _u32(src + 1)
    overlap = _u32(payload_at + payload) > dst and _u32(dst + payload) > payload_at
    take = bits >= 2
    if claim == "buffer_threshold_wrong":
        take = bits >= 1
    if not take and overlap and bits != 0 and claim != "buffer_overlap_dropped":
        take = True
    if claim == "buffer_always":
        take = True
    if claim == "buffer_never":
        take = False
    buffer = 0
    marker = 0
    if take:
        events.append(("shared", payload if claim == "shared_size_wrong" else wanted))
        buffer = cfg["buffer"]
        marker = MARKER
    words[2] = buffer

    live = bits
    made = payload_at                    # EAX and EBX carry the last entry over
    made_size = payload
    carried_at = payload_at
    carried_size = payload
    order = TABLE
    if claim == "table_order_reversed":
        order = tuple(reversed(TABLE))
    if claim == "table_entry_dropped" and len(order) > 1:
        order = order[1:]
    for index, (mask, _address) in enumerate(order):
        hit = bool(method & mask)
        if claim == "mask_test_inverted":
            hit = not hit
        if not hit:
            continue
        staged = dst if live % 2 else buffer
        if claim == "parity_inverted":
            staged = buffer if live % 2 else dst
        live = _u32(live - 1)
        staged = _clamp(staged, carried_size, carried_at, buffer, dst, claim)
        events.append(("work", mask, staged,
                       payload if claim == "handler_size_in_wrong" else wanted,
                       _u32(carried_at + carried_size) if claim == "handler_args_swapped" else carried_at,
                       carried_at if claim == "handler_args_swapped" else carried_size,
                       extra))
        made = staged
        made_size = cfg["sizes"][index]
        carried_at = staged
        carried_size = made_size
    words[3] = bits if claim == "count_slot_dropped" else live

    if made != dst or claim == "tail_same_copy":
        if claim != "tail_copy_dropped":
            events.append(("copy", dst, made,
                           wanted if claim == "tail_copy_size_wrong" else made_size))
    if claim == "size_word_dropped":
        size_out = wanted
    else:
        size_out = made_size
    if claim != "release_dropped":
        if claim == "release_args_swapped":
            events.append(("release", marker, buffer))
        elif claim == "release_buffer_dropped":
            events.append(("release", 0, marker))
        else:
            events.append(("release", buffer, marker))
    return events, 1 if claim != "answer_dropped" else 0, tuple(words), size_out


def verify(rig, cfg, claim=None):
    events, answer, words, size_out = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got {list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    if got["answer"] != answer:
        raise CaseFailure(f"answer got=0x{got['answer']:08x} want=0x{answer:08x}")
    if got["words"] != tuple(words):
        raise CaseFailure(f"caller slots got {[hex(v) for v in got['words']]} "
                          f"want {[hex(v) for v in words]}")
    if got["size_out"] != size_out:
        raise CaseFailure(f"size word got=0x{got['size_out']:08x} want=0x{size_out:08x}")


FIXED = (
    ("null_destination", dict(dst=0, count=8, size_word=0x40)),
    ("null_source", dict(src=0, count=8, size_word=0x40)),
    ("zero_source_size", dict(count=0, size_word=8)),
    ("short_size", dict(count=8, size_word=4)),
    ("equal_count_same_buffer", dict(dst_off=0, src_off=0, count=8, size_word=8)),
    ("equal_count_copy", dict(count=8, size_word=8)),
    ("method_zero", dict(method=0x0, count=4, size_word=0x40)),
    ("method_rejected", dict(method=0x4)),
    ("one_bit_plain", dict(method=0x8, count=6, size_word=0x40)),
    ("one_bit_overlap", dict(dst_off=0x10, src_off=0, method=0x2, count=8, size_word=0x40)),
    ("two_bits", dict(method=0x3, count=8, size_word=0x40)),
    ("four_bits", dict(method=0x83, count=9, size_word=0x60)),
    ("sign_bit_only", dict(method=0x80, count=5, size_word=0x20)),
    ("clamp_fallback", dict(dst_off=0x10, src_off=0, method=0x3, count=0x40, size_word=0x200)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(rig, args.seed + made, **overrides)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(rig, args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("assert_dropped", "assert_code_wrong", "guard_null_dropped",
                  "guard_size_dropped", "guard_src_dropped", "guard_count_dropped",
                  "equal_copy_dropped", "equal_same_copy", "method_mask_wrong",
                  "method_count_wrong", "method_reject_answer", "buffer_always",
                  "buffer_never", "buffer_overlap_dropped", "buffer_threshold_wrong",
                  "shared_size_wrong", "parity_inverted", "count_slot_dropped",
                  "table_order_reversed", "table_entry_dropped", "mask_test_inverted",
                  "handler_args_swapped", "handler_size_in_wrong",
                  "clamp_keep_first_dropped", "clamp_keep_second_dropped",
                  "clamp_fallback_swapped",
                  "tail_copy_dropped", "tail_copy_size_wrong", "tail_same_copy",
                  "size_word_dropped", "release_dropped", "release_args_swapped",
                  "release_buffer_dropped", "answer_dropped")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(rig, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(rig, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()