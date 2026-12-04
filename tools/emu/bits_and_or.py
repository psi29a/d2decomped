# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00410B90 and FUN_00410C40 on game.exe 1.14d, against a model written
from their disassembly.

Run: cd tools/emu && .venv/bin/python bits_and_or.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00410b90 FUN_00410c40

`FUN_00410B90` (the byte-run AND, `0x410b90`) and `FUN_00410C40` (the byte-run
OR, `0x410c40`) are twins: 173 bytes each, a leaf with no call and no import,
and the same 68 instructions at the same relative offsets.  Comparing the two
listings instruction by instruction leaves ten differences: six branch targets
that differ by the `0xb0` between the two starts, and four operations, AND
becoming OR (`0x410be8`/`0x410c98` the dword of the loop, `0x410c17`/`0x410cc7`,
`0x410c23`/`0x410cd3` and `0x410c2e`/`0x410cde` the three tail bytes).  Both
take four stack arguments and `ret 0x10`; the incoming ECX is pushed at entry and
read nowhere:

    EAX = [EBP+0x14]; ADD EAX,7; CDQ; AND EDX,7; ADD EAX,EDX; SAR ECX,3    -> qw
    EAX = ECX; CDQ; AND EDX,3; ADD EAX,EDX; SAR EAX,2; ADD EAX,EAX; ADD EAX,EAX -> 4*dw
    EBX = [EBP+8] (a), EDX = [EBP+0xc] (b), EDI = [EBP+0x10] (dst), ESI = 0
    MOV [EBP+0x14],ECX          the fourth argument slot is overwritten with qw
    TEST EAX,EAX; JLE 0x410c02  4*dw <= 0: no dword loop
      loop (EBX = a - b spilled at [EBP-4], ESI = 4*dw):
        EBX = [EBX + EDX] AND/OR [EDX]; EDX += 4; ECX -= 1
        MOV [EDI + EDX - 4],EBX; JNZ
    tail: ECX = qw - 4*dw, and the switch on it runs MOV/AND/MOV byte triples at
          ESI+2, ESI+1 and ESI+0 for rem = 3, at ESI+1 and ESI+0 for rem = 2 and
          at ESI+0 only for rem = 1; anything else writes nothing.
    POP EDI; POP ESI; POP EBX; MOV ESP,EBP; POP EBP; RET 0x10

With the `CDQ`/`AND`/`ADD`/`SAR` pattern (MSVC's signed division, towards zero)
the counts are `qw = trunc((n + 7) / 8)` and `dw = trunc(qw / 4)`, so the dword
loop writes the first `4*dw` bytes and the tail the `qw - 4*dw` left ones:
`dst[i] = a[i] AND b[i]` for `i < qw`, that is over `ceil(n / 8)` bytes when
`n >= 0`.  A negative `qw` leaves `4*dw <= 0` (no loop) and a remainder in -3..0,
so nothing is written.  EAX at the `ret` is `4*dw` with its low byte replaced by
the byte stored at offset `4*dw` when the tail ran, and plain `4*dw` otherwise.

Both functions run the same cases.  The observables of a case are the three 512-byte buffers (both sources keep
their pattern, the destination keeps it outside the range written), a 16-byte
guard after the destination, the four argument slots the frame names (the fourth
holds `qw` afterwards, the other three keep the pointers), a block above the
arguments (the caller's frame), the returned EAX, the ESP after `ret 0x10` and
EIP == emu.RET_MAGIC.  The count stays within 4096 bits: a bigger positive count
makes `qw` run past the buffers and past the mapped heap, while the counts whose
`n + 7` wraps negative (`0x7fffffff`, `0x80000000`, `0xffffffff`) write nothing
and are covered.  `--mutation-check` plants one defect at a time in the model and
requires each of them to be caught.

`d2d` has no counterpart of either function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC_AND = 0x410B90
FUNC_OR = 0x410C40
FUNCS = ((FUNC_AND, "and"), (FUNC_OR, "or"))
CALL_LIMIT = 400000
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ARG_WORDS = 4                                  # RET 0x10 at 0x410c3a
ENTRY_ESP = SP_TOP - 4 * (1 + ARG_WORDS)        # ESP at the first instruction
SLOT4 = ENTRY_ESP + 4 * ARG_WORDS               # [EBP+0x14]: the count argument
ABOVE = ENTRY_ESP + 4 * (ARG_WORDS + 1)         # the caller's frame, above the arguments
BUF_SIZE, GUARD_SIZE = 512, 16
GUARD_BYTES = b"\x5C" * GUARD_SIZE
ABOVE_BYTES = b"\x3B" * 32
TAIL_FOR = {1: (0,), 2: (1, 0), 3: (2, 1, 0)}   # the tail bytes, per qw - 4*dw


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

    def run(self, func, a_fill, b_fill, dst_fill, count):
        """Call func(a, b, dst, count) with junk in the other registers."""
        machine = self.machine
        first = machine.alloc(BUF_SIZE)
        second = machine.alloc(BUF_SIZE)
        target = machine.alloc(BUF_SIZE)
        guard = machine.alloc(GUARD_SIZE)
        machine.mu.mem_write(first, pattern(a_fill))
        machine.mu.mem_write(second, pattern(b_fill))
        machine.mu.mem_write(target, pattern(dst_fill))
        machine.mu.mem_write(guard, GUARD_BYTES)
        machine.mu.mem_write(ABOVE, ABOVE_BYTES)
        machine.call(func, first, second, target, count & 0xFFFFFFFF, ecx=0x99,
                     regs={"eax": 0x77777777, "ebx": 0x88888888,
                           "esi": 0x99999999, "edi": 0xAAAAAAAA},
                     limit=CALL_LIMIT)
        return {
            "first": bytes(machine.read(first, BUF_SIZE)),
            "second": bytes(machine.read(second, BUF_SIZE)),
            "target": bytes(machine.read(target, BUF_SIZE)),
            "guard": bytes(machine.read(guard, GUARD_SIZE)) == GUARD_BYTES,
            "pointers": (machine.r32(ENTRY_ESP + 4) == first,
                         machine.r32(ENTRY_ESP + 8) == second,
                         machine.r32(ENTRY_ESP + 12) == target),
            "count_slot": machine.r32(SLOT4),
            "above": bytes(machine.read(ABOVE, 32)) == ABOVE_BYTES,
            "returned": machine.mu.reg_read(UC_X86_REG_EAX),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(fill of the first source, fill of the second, fill of the destination,
    count).  Both sides of the `JLE`, of each remainder arm and of the `n + 7`
    wrap, plus the counts that write nothing.  qw = ceil(count / 8)."""
    return [
        (0x11, 0x22, 0x33, 0x00000000),         # qw 0: nothing written
        (0x11, 0x22, 0x33, 0x00000001),         # qw 1: one tail byte
        (0xFF, 0x00, 0xA5, 0x00000008),         # qw 1: the last count of that arm
        (0x0F, 0xF0, 0x00, 0x00000009),         # qw 2: two tail bytes
        (0x0F, 0xF0, 0x00, 0x00000010),         # qw 2
        (0x0F, 0xF0, 0x00, 0x00000011),         # qw 3: three tail bytes
        (0x0F, 0xF0, 0x00, 0x00000018),         # qw 3: the last count before a dword
        (0x0F, 0xF0, 0x00, 0x00000019),         # qw 4: one dword, rem 0
        (0x0F, 0xF0, 0x00, 0x00000020),         # qw 4
        (0x0F, 0xF0, 0x00, 0x00000021),         # qw 5: one dword and one byte
        (0x0F, 0xF0, 0x00, 0x00000028),         # qw 5
        (0x0F, 0xF0, 0x00, 0x00000029),         # qw 6: one dword and two bytes
        (0x0F, 0xF0, 0x00, 0x00000030),         # qw 6
        (0x0F, 0xF0, 0x00, 0x00000031),         # qw 7: one dword and three bytes
        (0x0F, 0xF0, 0x00, 0x00000038),         # qw 7
        (0x0F, 0xF0, 0x00, 0x00000039),         # qw 8: two dwords, rem 0
        (0x0F, 0xF0, 0x00, 0x00000040),         # qw 8
        (0x0F, 0xF0, 0x00, 0x00000041),         # qw 9: two dwords and one byte
        (0x0F, 0xF0, 0x00, 0x00000401),         # qw 129: 32 dwords and one byte
        (0x0F, 0xF0, 0x00, 0x00001000),         # qw 512: the whole buffer
        (0x37, 0x5C, 0x9E, 0xFFFFFFFF),         # -1: n + 7 = 6, qw 0
        (0x37, 0x5C, 0x9E, 0xFFFFFFF8),         # -8: n + 7 = -1, qw 0
        (0x37, 0x5C, 0x9E, 0xFFFFFFF7),         # -9: qw -1
        (0x37, 0x5C, 0x9E, 0xFFFFFFDF),         # -33: qw -3
        (0x37, 0x5C, 0x9E, 0xFFFFFFD8),         # -40: qw -4, 4*dw = -4
        (0x37, 0x5C, 0x9E, 0x7FFFFFF9),         # n + 7 wraps to -2147483647
        (0x37, 0x5C, 0x9E, 0x80000000),         # qw -268435456
        (0x37, 0x5C, 0x9E, 0x7FFFFFFF),         # qw -268435455
    ]


def random_case(rng):
    count = rng.choice([
        rng.randint(-64, 4096),
        rng.randint(0, 4096),
        rng.randrange(0, 9),
        rng.choice([0xFFFFFFFF, 0x80000000, 0x7FFFFFFF, 0x7FFFFFF9]),
    ])
    return (rng.getrandbits(8), rng.getrandbits(8), rng.getrandbits(8),
            count & 0xFFFFFFFF)


def model(case, op="and", mutation=None):
    """What one of the two functions should do, from their disassembly.  The expectation
    is built from the inputs and the counts, never from the run.  A defect whose
    offsets leave the 512-byte buffers is reported as the writes the buffers can
    hold, which the run does not do."""
    a_fill, b_fill, dst_fill, count = case
    first = bytearray(pattern(a_fill))
    second = bytearray(pattern(b_fill))
    target = bytearray(pattern(dst_fill))
    top = s32(s32(count) + 7)                             # ADD EAX,7, it wraps
    if mutation == "count_shift_3":
        top = s32(s32(count) + 3)                         # bug: the wrong constant
    qw = trunc_div(top, 8)                                # SAR ECX,3
    if mutation == "count_floor":
        qw = top >> 3                                     # bug: floor, not trunc
    elif mutation == "count_div_4":
        qw = trunc_div(top, 4)                            # bug: the wrong shift
    elif mutation == "count_unsigned":
        qw = trunc_div(count, 8)                          # bug: the count unsigned
    dw = trunc_div(qw, 4)                                 # SAR EAX,2 after CDQ
    covered = 4 * dw                                      # ADD EAX,EAX twice
    if mutation == "dword_floor":
        covered = 4 * (qw >> 2)                           # bug: floor, not trunc
    elif mutation == "dword_dropped":
        covered = 0                                       # bug: the loop never runs
    join = (lambda x, y: x & y) if op == "and" else (lambda x, y: x | y)
    if mutation == "op_swapped":
        join = (lambda x, y: x | y) if op == "and" else (lambda x, y: x & y)
    remainder = qw - covered
    spots = range(max(covered, 0))                        # the dword loop, by byte
    if mutation == "tail_dropped":
        pass                                              # bug: the tail is skipped
    elif mutation == "tail_four":
        spots = list(spots) + [covered + step for step in range(4)]
    elif remainder in TAIL_FOR:
        step_by = 1 if mutation == "tail_off_by_one" else 0
        spots = list(spots) + [covered + step + step_by for step in TAIL_FOR[remainder]]
    written, tail_written = [], []
    for index in spots:
        if not 0 <= index < BUF_SIZE:
            continue
        left = first[index + 1] if mutation == "src_late" else first[index]
        value = join(left, second[index])
        if mutation == "dst_is_first":
            first[index] = value                          # bug: the wrong pointer
        else:
            target[index] = value
        written.append(index)
        if index >= covered:
            tail_written.append(index)                    # MOV AL,[ESI+EBX+k]
    returned = covered & 0xFFFFFFFF
    if tail_written:
        returned = (covered & 0xFFFFFF00) | target[tail_written[-1]]
    if mutation == "return_zero":
        returned = 0                                     # bug: no value
    elif mutation == "return_covered":
        returned = covered & 0xFFFFFFFF                  # bug: the tail byte lost
    elif mutation == "return_tail_only":
        returned = target[tail_written[-1]] if tail_written else 0  # bug: the high bits lost
    count_slot = qw & 0xFFFFFFFF
    if mutation == "count_slot_dropped":
        count_slot = count & 0xFFFFFFFF                  # bug: the store never runs
    elif mutation == "count_slot_dwords":
        count_slot = dw & 0xFFFFFFFF                     # bug: dw instead of qw
    elif mutation == "count_slot_bytes":
        count_slot = covered & 0xFFFFFFFF                # bug: the byte count
    esp = ENTRY_ESP + 4 + 4 * ARG_WORDS
    if mutation == "frame_not_popped":
        esp = ENTRY_ESP                                  # bug: no pops, no RET 0x10
    elif mutation == "ret_no_cleanup":
        esp = ENTRY_ESP + 4                              # bug: a plain RET
    return {
        "first": bytes(first),
        "second": bytes(second),
        "target": bytes(target),
        "guard": mutation != "guard_written",
        "pointers": (True, True, True) if mutation != "pointer_slot_written" else (False, True, True),
        "count_slot": count_slot,
        "above": mutation != "caller_frame_written",
        "returned": returned,
        "esp": esp,
    }


MUTATIONS = (
    "op_swapped", "count_shift_3", "count_floor", "count_div_4", "count_unsigned",
    "dword_floor", "dword_dropped", "tail_dropped", "tail_off_by_one", "tail_four",
    "src_late", "dst_is_first", "return_zero", "return_covered", "return_tail_only",
    "count_slot_dropped", "count_slot_dwords", "count_slot_bytes",
    "guard_written", "pointer_slot_written", "caller_frame_written",
    "frame_not_popped", "ret_no_cleanup",
)

KEYS = ("first", "second", "target", "guard", "pointers", "count_slot", "above",
        "returned", "esp")


def check(rig, seed, count, mutation=None, funcs=FUNCS):
    """Run the fixed cases then random ones against both twins; return a message
    on the first difference between a run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for func, op in funcs:
        for number, case in enumerate(cases):
            got = rig.run(func, *case)
            want = model(case, op, mutation)
            for key in KEYS:
                if got[key] != want[key]:
                    return (f"case {number} FUN_{func:08x} inputs={case!r} {key}: "
                            f"got={got[key]!r} want={want[key]!r}")
            if got["eip"] != emu.RET_MAGIC:
                return f"case {number} FUN_{func:08x} did not return: eip={got['eip']:08x}"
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
    for func, op in FUNCS:
        difference = check(rig, args.seed, args.count, funcs=((func, op),))
        if difference:
            raise SystemExit(f"FAIL {difference}")
        print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{func:08x} (bits_{op})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            for func, op in FUNCS:
                caught = check(rig, args.seed, args.count, mutation, ((func, op),))
                if not caught:
                    raise SystemExit(f"FAIL mutation {mutation} not caught "
                                     f"in FUN_{func:08x}")
                print(f"caught FUN_{func:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()
