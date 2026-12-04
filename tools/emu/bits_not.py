# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00410CF0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python bits_not.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00410cf0

`FUN_00410CF0` (the byte-run NOT, `0x410cf0..0x410d80`, 60 instructions) is the
complement of the `bits_and` / `bits_or` family: the same `qw`/`dw` split of the
count, a dword loop and a byte tail, but with `NOT` and only one source.  Three
stack arguments and `ret 0xc`; ESI, EDI and EBP are pushed at the top and popped
at the end, while EBX is pushed at `0x410d2c` and popped at `0x410d4f` only on
the path where the dword loop runs:

    EAX = [EBP+0x10]; ADD EAX,7; CDQ; AND EDX,7; ADD EAX,EDX; SAR ESI,3   -> qw
    EAX = qw; CDQ; AND EDX,3; ADD; SAR EAX,2; ADD EAX,EAX; ADD EAX,EAX    -> 4*dw
    EDX = [EBP+0xc] (dst), XOR ECX,ECX, EDI = [EBP+0x8] (src)
    TEST EAX,EAX; JLE 0x410d50   4*dw <= 0: no dword loop, ECX stays 0
      loop: ECX = (4*dw - 1) >> 2 + 1 = dw, EDI = src - dst,
            MOV [EBP+0x10],ECX*4   the count slot is overwritten with 4*dw
            repeat dw times: EBX = NOT [src + 4i]; MOV [dst + 4i],EBX
    tail (both paths): ECX = 4*dw (or 0), ESI = qw - 4*dw
      rem 1: byte 0; rem 2: bytes 1, 0; rem 3: bytes 2, 1, 0; else nothing,
      each byte: MOV AL,[ECX+EDI+k]; NOT AL; MOV [ECX+EDX+k],AL
    POP EDI; POP ESI; POP EBP; RET 0xc

With the `CDQ`/`AND`/`ADD`/`SAR` pattern (MSVC's signed division, towards zero)
the counts are `qw = trunc((n + 7) / 8)` and `dw = trunc(qw / 4)`, so
`dst[i] = NOT src[i]` for `i < 4*dw` by dword and for the `qw - 4*dw` left ones
by byte, that is over `ceil(n / 8)` bytes when `n >= 0`.  A negative `qw` leaves
`4*dw <= 0` (no loop) and a remainder of -3..0, so nothing is written.  Only the
dword-loop path overwrites the third argument slot: `[EBP+0x10]` becomes `4*dw`
there, and keeps the caller's count otherwise.  EAX at the `ret` is `4*dw` with
its low byte replaced by `NOT src[4*dw]` when the tail ran (the k=0 byte is the
last one stored), and plain `4*dw` otherwise.

The observables of a case are the two 512-byte buffers (the source keeps its
pattern, the destination its pattern outside the range written), a 16-byte guard
after the destination, the three argument slots (the third holds `4*dw` only when
the dword loop ran), a 32-byte block above the arguments, the returned EAX, the
junk values EBX/ESI/EDI leave with, the ESP after `ret 0xc` and
EIP == emu.RET_MAGIC.  The count stays within 4096 bits: a bigger positive count
makes `qw` run past the buffers and past the mapped heap, while the counts whose
`n + 7` wraps negative (`0x7fffffff`, `0x80000000`, `0xffffffff`) write nothing
and are covered.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x410CF0
CALL_LIMIT = 400000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 3                                  # RET 0xc at 0x410d80
ENTRY_ESP = SP_TOP - 4 * (1 + ARG_WORDS)        # ESP at the first instruction
SLOT3 = ENTRY_ESP + 4 * ARG_WORDS               # [EBP+0x10]: the count argument
ABOVE = ENTRY_ESP + 4 * (ARG_WORDS + 1)         # the caller's frame, above the arguments
BUF_SIZE, GUARD_SIZE = 512, 16
GUARD_BYTES = b"\x5C" * GUARD_SIZE
ABOVE_BYTES = b"\x3B" * 32
TAIL_FOR = {1: (0,), 2: (1, 0), 3: (2, 1, 0)}   # the tail bytes, per qw - 4*dw
JUNK = {"eax": 0x77777777, "ebx": 0x88888888, "esi": 0x99999999, "edi": 0xAAAAAAAA}


def s32(value):
    """A dword as the x86 registers read it; the input may be any integer."""
    value &= 0xFFFFFFFF
    return value - 0x100000000 if value >= 0x80000000 else value


def trunc_div(value, divisor):
    """The `CDQ` / `AND` / `ADD` / `SAR` pattern: the quotient towards zero."""
    quotient = abs(value) // divisor
    return quotient if value >= 0 else -quotient


def pattern(fill):
    """A buffer the model and the run both start from."""
    return bytes(((i * 7 + fill * 3 + 5) & 0xFF) for i in range(BUF_SIZE))


class Rig:
    """One emulator; every case writes fresh buffers and stack sentinels."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def run(self, src_fill, dst_fill, count):
        """Call func(src, dst, count) with junk in the other registers."""
        machine = self.machine
        source = machine.alloc(BUF_SIZE)
        target = machine.alloc(BUF_SIZE)
        guard = machine.alloc(GUARD_SIZE)
        machine.mu.mem_write(source, pattern(src_fill))
        machine.mu.mem_write(target, pattern(dst_fill))
        machine.mu.mem_write(guard, GUARD_BYTES)
        machine.mu.mem_write(ABOVE, ABOVE_BYTES)
        machine.call(FUNC, source, target, count & 0xFFFFFFFF, ecx=0x99,
                     regs=dict(JUNK), limit=CALL_LIMIT)
        return {
            "source": bytes(machine.read(source, BUF_SIZE)),
            "target": bytes(machine.read(target, BUF_SIZE)),
            "guard": bytes(machine.read(guard, GUARD_SIZE)) == GUARD_BYTES,
            "pointers": (machine.r32(ENTRY_ESP + 4) == source,
                         machine.r32(ENTRY_ESP + 8) == target),
            "count_slot": machine.r32(SLOT3),
            "above": bytes(machine.read(ABOVE, 32)) == ABOVE_BYTES,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(fill of the source, fill of the destination, count).  Both sides of the
    `JLE`, of each remainder arm and of the `n + 7` wrap, plus the counts that
    write nothing.  qw = ceil(count / 8)."""
    return [
        (0x11, 0x22, 0x00000000),         # qw 0: nothing written
        (0x11, 0x22, 0x00000001),         # qw 1: one tail byte, count slot kept
        (0xFF, 0x00, 0x00000008),         # qw 1: the last count of that arm
        (0x0F, 0xF0, 0x00000009),         # qw 2: two tail bytes
        (0x0F, 0xF0, 0x00000010),         # qw 2
        (0x0F, 0xF0, 0x00000011),         # qw 3: three tail bytes
        (0x0F, 0xF0, 0x00000018),         # qw 3: the last count before a dword
        (0x0F, 0xF0, 0x00000019),         # qw 4: one dword, rem 0, slot = 4
        (0x0F, 0xF0, 0x00000020),         # qw 4
        (0x0F, 0xF0, 0x00000021),         # qw 5: one dword and one byte
        (0x0F, 0xF0, 0x00000028),         # qw 5
        (0x0F, 0xF0, 0x00000029),         # qw 6: one dword and two bytes
        (0x0F, 0xF0, 0x00000030),         # qw 6
        (0x0F, 0xF0, 0x00000031),         # qw 7: one dword and three bytes
        (0x0F, 0xF0, 0x00000038),         # qw 7
        (0x0F, 0xF0, 0x00000039),         # qw 8: two dwords, rem 0
        (0x0F, 0xF0, 0x00000040),         # qw 8
        (0x0F, 0xF0, 0x00000041),         # qw 9: two dwords and one byte
        (0x0F, 0xF0, 0x00000401),         # qw 129: 32 dwords and one byte
        (0x0F, 0xF0, 0x00001000),         # qw 512: the whole buffer
        (0x37, 0x5C, 0xFFFFFFFF),         # -1: n + 7 = 6, qw 0
        (0x37, 0x5C, 0xFFFFFFF8),         # -8: n + 7 = -1, qw 0
        (0x37, 0x5C, 0xFFFFFFF7),         # -9: qw -1, rem -1
        (0x37, 0x5C, 0xFFFFFFDF),         # -33: qw -3, rem -3
        (0x37, 0x5C, 0xFFFFFFD8),         # -40: qw -4, 4*dw = -4, rem 0
        (0x37, 0x5C, 0x7FFFFFF9),         # n + 7 wraps to -2147483647, qw -268435456
        (0x37, 0x5C, 0x80000000),         # n + 7 = 7, qw 0
        (0x37, 0x5C, 0x7FFFFFFF),         # n + 7 wraps to 0x7ffffff6+8, qw -268435455
    ]


def random_case(rng):
    count = rng.choice([
        rng.randint(-64, 4096),
        rng.randint(0, 4096),
        rng.randrange(0, 9),
        rng.choice([0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x7FFFFFF9]),
    ])
    return (rng.getrandbits(8), rng.getrandbits(8), count & 0xFFFFFFFF)


def model(case, mutation=None):
    """What FUN_00410CF0 should do, from its disassembly.  The expectation is
    built from the inputs only, never from the run.  A defect whose offsets leave
    the 512-byte buffers is reported as the writes the buffers can hold, which
    the run does not do."""
    src_fill, dst_fill, count = case
    source = bytearray(pattern(src_fill))
    target = bytearray(pattern(dst_fill))
    top = s32(s32(count) + 7)                             # ADD EAX,7, it wraps
    if mutation == "count_shift_3":
        top = s32(s32(count) + 3)                         # bug: the wrong constant
    qw = trunc_div(top, 8)                                # SAR ESI,3
    if mutation == "count_floor":
        qw = top >> 3                                     # bug: floor, not trunc
    elif mutation == "count_div_4":
        qw = trunc_div(top, 4)                            # bug: the wrong shift
    elif mutation == "count_unsigned":
        qw = trunc_div(count & 0xFFFFFFFF, 8)             # bug: the count unsigned
    dw = trunc_div(qw, 4)                                 # SAR EAX,2 after CDQ
    covered = 4 * dw                                      # ADD EAX,EAX twice
    if mutation == "dword_floor":
        covered = 4 * (qw >> 2)                           # bug: floor, not trunc
    remainder = qw - covered
    spots = range(max(covered, 0))                        # the dword loop, by byte
    if mutation == "dword_dropped":
        spots = []                                        # bug: the loop never runs; the tail still does
    elif mutation == "dword_off_by_one":
        spots = [index + 4 for index in spots]           # bug: the wrong store offset
    if mutation == "tail_dropped":
        pass                                              # bug: the tail is skipped
    elif mutation == "tail_off_by_one":
        spots = list(spots) + [covered + step + 1 for step in TAIL_FOR.get(remainder, ())]
    elif mutation == "tail_four":
        spots = list(spots) + [covered + step for step in range(4)]
    elif mutation == "tail_byte0_dropped" and remainder in (2, 3):
        spots = list(spots) + [covered + step for step in TAIL_FOR[remainder][:-1]]
    elif remainder in TAIL_FOR:
        spots = list(spots) + [covered + step for step in TAIL_FOR[remainder]]
    for index in spots:
        if not 0 <= index < BUF_SIZE:
            continue
        left = source[index]
        if mutation == "src_late" and index + 1 < BUF_SIZE:
            left = source[index + 1]                      # bug: the source read one late
        value = (~left) & 0xFF
        if mutation == "not_vs_neg":
            value = (-left) & 0xFF                        # bug: NEG instead of NOT
        elif mutation == "store_without_not":
            value = left                                  # bug: the store drops the NOT
        if mutation == "dst_is_src":
            source[index] = value                         # bug: the wrong pointer
        else:
            target[index] = value
    returned = covered & 0xFFFFFFFF
    if remainder in TAIL_FOR:
        # the tail ran: its k=0 byte is the last stored and lands in AL
        returned = (covered & 0xFFFFFF00) | ((~pattern(src_fill)[covered]) & 0xFF)
    if mutation == "return_zero":
        returned = 0                                      # bug: no value
    elif mutation == "return_covered":
        returned = covered & 0xFFFFFFFF                   # bug: the tail byte lost
    elif mutation == "return_qw":
        returned = qw & 0xFFFFFFFF                        # bug: qw instead of 4*dw
    elif mutation == "return_al_only":
        returned = returned & 0xFF                        # bug: the high bits lost
    count_slot = count & 0xFFFFFFFF                       # the slot keeps the count ...
    if max(covered, 0) > 0:
        count_slot = covered & 0xFFFFFFFF                 # ... except when the loop ran
    if mutation == "count_slot_dropped":
        count_slot = count & 0xFFFFFFFF                   # bug: the store never runs
    elif mutation == "count_slot_always":
        count_slot = covered & 0xFFFFFFFF                 # bug: the bits_and store, unconditional
    elif mutation == "count_slot_qw":
        count_slot = qw & 0xFFFFFFFF                      # bug: qw instead of 4*dw
    elif mutation == "count_slot_dwords":
        count_slot = dw & 0xFFFFFFFF                      # bug: dw instead of 4*dw
    esp = ENTRY_ESP + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                                  # bug: no pops, no RET 0xc
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                              # bug: a plain RET
    return {
        "source": bytes(source),
        "target": bytes(target),
        "guard": mutation != "guard_written",
        "pointers": (True, True) if mutation != "pointer_slot_written" else (False, True),
        "count_slot": count_slot,
        "above": mutation != "caller_frame_written",
        "returned": returned,
        "ebx": JUNK["ebx"],
        "esi": JUNK["esi"],
        "edi": JUNK["edi"],
        "esp": esp,
    }


MUTATIONS = (
    "count_shift_3", "count_floor", "count_div_4", "count_unsigned",
    "dword_floor", "dword_dropped", "dword_off_by_one", "tail_dropped",
    "tail_off_by_one", "tail_four", "tail_byte0_dropped", "src_late",
    "not_vs_neg", "store_without_not", "dst_is_src", "return_zero",
    "return_covered", "return_qw", "return_al_only", "count_slot_dropped",
    "count_slot_always", "count_slot_qw", "count_slot_dwords",
    "guard_written", "pointer_slot_written", "caller_frame_written",
    "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("source", "target", "guard", "pointers", "count_slot", "above",
        "returned", "ebx", "esi", "edi", "esp")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(*case)
        want = model(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} (bits_not)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()