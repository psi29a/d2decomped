# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0041e570 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python scomp_compress_dispatch.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041e570

`FUN_0041e570` is the SCOMP.CPP compressor dispatcher at `0x41e570` (423 bytes,
`0x41e570`..`0x41e716` plus `cc` padding).  Seven stack words come in and the
`RET 0x1c` gives them back:

    a0 [EBP+0x8]   the destination buffer
    a1 [EBP+0xc]   a dword: the bytes available on entry, the bytes produced on the way out
    a2 [EBP+0x10]  the source buffer
    a3 [EBP+0x14]  the byte count to compress
    a4 [EBP+0x18]  the method mask, in and out
    a5 [EBP+0x1c]  a word handed to each compressor by address
    a6 [EBP+0x20]  a word pushed as each compressor's fourth argument

Reading, in order:

1.  A null a0, a null a1, or `*a1 < a3` unsigned pushes 0x57 and calls
    `FUN_0041c340`, then returns 0.
2.  Five method bits are counted and cleared one at a time -- `0x40`, the sign
    bit, `0x1`, `0x2`, `0x8`, in that order -- and the count lands in the a3
    stack slot, which the function reuses.  A bit left over after those five
    returns 0 with the error word untouched.  The cleared mask (zero here, or
    the function would have returned) goes to `[EBP-0xc]` and `[EBP-0x4]`.
3.  Two methods or more, or one whose `[a0, a0+n)` range overlaps `[a2, a2+n)`,
    take SCOMP's shared work buffer: `FUN_0041e440` with EAX = n and EBX =
    `&[EBP-0xc]`, which answers a pointer into `[EBP-0x4]` and a flag into
    `[EBP-0xc]`.
4.  The five entries of the `{mask, function}` table at `0x6cfe9c`..`0x6cfec4`
    run in table order while their mask bit is still set.  Each one stages a
    buffer: the work buffer when the count-down is even, `a0 + 1` when it is
    odd, and `a0 + 1` when the staged range collides with the output range and
    the work buffer does not clear it.  Then ECX = the staged buffer, EDX =
    `&[EBP-0x8]` preloaded with n-1, and the four stack words a2, n, `&a5`, a6,
    calling the entry's function with `RET 0x10`.  A produced size of n-2 or
    less keeps that buffer as the output and shortens n; otherwise the entry's
    mask bit comes out of a4.
5.  After the table, when the output buffer is not a0 the payload is copied: to
    `a0 + 1` with the low byte of a4 written at `a0[0]` and n grown by one,
    while a zero a4 copies to a0 with no header byte.
6.  `[EBP-0xc]` goes out as the argument of `FUN_0041e510` with ESI carrying the
    work pointer, `*a1` is set before that call, and 1 comes back.

Every case runs game.exe's own dispatcher.  Eight callees are hooked and none
of them simulated: `FUN_0041c340` (`RET 4`) records the error code,
`FUN_0041e440` (plain `RET`) writes the flag EBX points at and answers the next
preallocated work buffer, `FUN_0041e510` (`RET 4`) records the flag and the
pointer, and the five table functions `0x41e360`, `0x41e3c0`, `0x41f980`,
`0x41e1f0` and `0x41df40` (`RET 0x10`) each answer one produced size and store
it through EDX.  `FUN_0041d2a0` and the CRT memmove behind it run for real, so
the final copy shows up in the arena.

The observables are the event log (one entry per hook call, with the registers
and stack words each callee received), the returned EAX, EIP at the return
sentinel, the ESP the `RET 0x1c` leaves behind, the whole arena afterwards, the
size dword, the seven argument words the function rewrites in the caller's
stack, and the frame: the three saved registers, the three locals and the saved
EBP.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

ADDR = 0x41E570
TABLE = 0x6CFE9C              # the {mask, function} pairs, eight bytes apart
TABLE_END = 0x6CFEC4          # the bound the loop compares against
METHOD_BITS = (0x40, 0x80, 0x01, 0x02, 0x08)   # counted in this order
METHOD_MASK = 0x40 | 0x80 | 0x01 | 0x02 | 0x08
ERROR_SET = 0x41C340          # FUN_0041c340: RET 4
WORK_ACQUIRE = 0x41E440       # FUN_0041e440: plain RET, EAX in, EBX = flag out
WORK_RELEASE = 0x41E510       # FUN_0041e510: RET 4, EAX flag, ESI pointer
COMPRESSORS = (0x41E360, 0x41E3C0, 0x41F980, 0x41E1F0, 0x41DF40)

M32 = 0xFFFFFFFF
ARENA = 0x400
OFF_DST = 0x00
OFF_SRC = 0x80
WORK_OFF = (0x100, 0x180, 0x200, 0x280)
FRAME_SLOTS = (-0x18, -0x14, -0x10, -0x0C, -0x08, -0x04)
PATTERN = 0xA5                # arena and frame prefill, a missing write leaves it
FRAME_FILL = 0xA5A5A5A5       # the same, as the dword a frame slot keeps
ARENA_BYTES = bytes((0x3C + 7 * i) & 0xFF for i in range(ARENA))


class CaseFailure(Exception):
    pass


def poke(arena, index, value):
    """One byte of the arena, dropped when a mutated model points outside it."""
    if 0 <= index < len(arena):
        arena[index] = value


def spill(arena, src, dst, n):
    """n bytes from src to dst, keeping only the part that lands inside the arena."""
    lo = max(0, src)
    hi = min(len(arena), src + n)
    if hi <= lo:
        return
    span = arena[lo:hi]
    start = dst + (lo - src)
    end = min(len(arena), start + len(span))
    if end > start:
        arena[start:end] = span[:end - start]


def popcount(mask, mutation=None):
    """Step 2: the count of method bits, taken in the order the disassembly tests them."""
    bits = METHOD_BITS if mutation != "count_over_ff" else tuple(range(8))
    return sum(1 for bit in bits if mask & bit)


def leftover(mask, mutation=None):
    """The bits step 2 clears; a nonzero result returns 0 with the error word untouched."""
    keep = METHOD_MASK if mutation != "leftover_mask_43" else 0x43
    return mask & ~keep


def staging(stage, out, scratch, n, fallback, mutation=None):
    """Step 4's buffer pick: keep the staged range when it clears the output range."""
    if mutation == "stage_overlap_skipped":
        return stage
    if (stage + n) & M32 <= out or (out + n) & M32 <= stage:
        return stage
    if (stage + n) & M32 <= scratch or (scratch + n) & M32 <= stage:
        return stage if mutation == "stage_scratch_fallback_dropped" else scratch
    return fallback


def plan(state, case, mutation=None):
    """What FUN_0041e570 decides on these arguments: the event log and the writes."""
    ev = []
    frame = dict.fromkeys(FRAME_SLOTS, FRAME_FILL)
    frame[-0x18] = frame[-0x14] = frame[-0x10] = 0        # the three saved registers
    args = [0 if case["null_dst"] else case["dst"], case["cell"], case["src"],
            case["n"], case["mask"], case["a5"], case["a6"]]
    a0, _a1, a2, n, mask, _a5, a6 = args
    available = case["size"]

    bad_size = available < n
    if mutation == "guard_size_le":
        bad_size = available <= n
    elif mutation == "guard_size_ignored":
        bad_size = False
    if case["null_dst"] or bad_size:
        ev.append(("error", 0x56 if mutation == "error_code_56" else 0x57))
        return dict(events=ev, eax=0 if mutation != "error_path_returns_one" else 1,
                    arena=bytes(ARENA_BYTES), size=available, frame=frame, args=args)

    count = popcount(mask, mutation)
    args[3] = count
    if leftover(mask, mutation):
        return dict(events=ev, eax=0, arena=bytes(ARENA_BYTES), size=available,
                    frame=frame, args=args)
    frame[-0x0C] = 0
    frame[-0x04] = 0

    scratch = 0
    acquires = 0
    overlap = (a0 + n) & M32 > a2 and (a2 + n) & M32 > a0
    take = count >= 2 or (count == 1 and overlap)
    if mutation == "work_on_ge_one":
        take = count >= 1
    elif mutation == "work_overlap_and":
        take = count >= 2 or (a0 + n) & M32 > a2 or (a2 + n) & M32 > a0
    if take:
        value = 1 if acquires % 2 == 0 else 0
        if mutation == "work_flag_always_zero":
            value = 0
        ptr = case["work"][acquires % len(case["work"])]
        acquires += 1
        ev.append(("acquire", n, value, ptr))
        scratch = ptr
        frame[-0x0C] = value
        frame[-0x04] = 0 if mutation == "work_slot_not_written" else ptr

    out = a2
    body = 0
    for entry_mask, entry_fn in state["table"]:
        if not entry_mask & mask:
            continue
        tested = count - body if mutation == "counter_not_decremented" else count - body - 1
        body += 1
        parity = (tested >> 1) & 1 if mutation == "counter_test_bit_2" else tested & 1
        stage = scratch if parity else (a0 + 1) & M32
        if mutation == "stage_parity_inverted":
            stage = (a0 + 1) & M32 if parity else scratch
        stage = staging(stage, out, scratch, n, (a0 + 1) & M32, mutation)
        produced = case["answers"][(body - 1) % len(case["answers"])]
        ev.append(("compress", entry_fn, stage, out, n, state["a5_slot"], a6,
                   (n - 1) & M32, produced))
        frame[-0x08] = produced
        better = (produced + 1) < n
        if mutation == "improve_le":
            better = (produced + 1) <= n
        if better:
            out = stage
            n = produced
        elif mutation != "mask_bit_not_cleared":
            mask &= ~entry_mask
    frame[-0x14] = count - body
    args[2] = state["table_end"]
    args[3] = count - body
    args[4] = mask

    arena = bytearray(ARENA_BYTES)
    dst_i = a0 - case["base"]
    out_i = out - case["base"]
    if out == (a0 + 1) & M32:
        poke(arena, dst_i, mask & 0xFF)
        if mutation != "tail_size_not_incremented":
            n = (n + 1) & M32
    elif out != a0:
        if mask:
            head = dst_i if mutation == "tail_copy_to_a0" else dst_i + 1
            spill(arena, out_i, head, n)
            if mutation != "tail_header_skipped":
                poke(arena, dst_i, mask & 0xFF)
            if mutation != "tail_size_not_incremented":
                n = (n + 1) & M32
        else:
            spill(arena, out_i, dst_i, n)

    flag = 0 if mutation == "release_arg_zero" else frame[-0x0C]
    ev.append(("release", flag, frame[-0x04], flag, n))
    return dict(events=ev, eax=0 if mutation == "returns_zero" else 1,
                arena=bytes(arena), size=n, frame=frame, args=args)


def run_case(machine, state, case, mutation=None):
    """One call of game.exe's dispatcher, compared against plan()."""
    state["events"] = []
    state["acquires"] = 0
    sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4 * 8
    state["a5_slot"] = sp - 4 + 0x1C
    want = plan(state, case, mutation)

    machine.mu.mem_write(case["base"], ARENA_BYTES)
    machine.w32(case["cell"], case["size"])

    ebp = sp - 4
    machine.mu.mem_write(ebp + FRAME_SLOTS[0], bytes([PATTERN]) * 0x20)

    machine.call(ADDR, 0 if case["null_dst"] else case["dst"], case["cell"], case["src"],
                 case["n"], case["mask"], case["a5"], case["a6"], limit=200_000)

    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure("the function did not return")
    got_frame = bytes(machine.read(ebp + FRAME_SLOTS[0], len(FRAME_SLOTS) * 4))
    want_frame = b"".join(struct.pack("<I", want["frame"][slot] & M32) for slot in FRAME_SLOTS)
    if got_frame != want_frame:
        bad = [i for i in range(0, len(want_frame), 4) if got_frame[i:i + 4] != want_frame[i:i + 4]]
        raise CaseFailure(f"frame dwords differ at slots {[FRAME_SLOTS[i // 4] for i in bad]}")
    got_args = [machine.r32(ebp + 8 + 4 * i) for i in range(7)]
    if got_args != want["args"]:
        raise CaseFailure(f"argument words differ: got {[hex(v) for v in got_args]}"
                          f" want {[hex(v) for v in want['args']]}")
    got_eax = machine.mu.reg_read(UC_X86_REG_EAX)
    if got_eax != want["eax"]:
        raise CaseFailure(f"EAX = {got_eax:#x}, want {want['eax']:#x}")
    if state["events"] != want["events"]:
        raise CaseFailure(f"hook calls differ:\n  got  {state['events']}\n  want {want['events']}")
    if want["arena"] is not None:
        got = bytes(machine.read(case["base"], ARENA))
        if got != want["arena"]:
            diffs = [i for i in range(ARENA) if got[i] != want["arena"][i]]
            raise CaseFailure(f"arena differs at {diffs[:8]} of {len(diffs)} bytes")
    got_size = machine.r32(case["cell"])
    if got_size != want["size"]:
        raise CaseFailure(f"*a1 = {got_size:#x}, want {want['size']:#x}")
    esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if esp != sp + 4 + 0x1C:
        raise CaseFailure(f"ESP after RET 0x1c = {esp:#x}, want {sp + 4 + 0x1C:#x}")


MUTATIONS = [
    "guard_size_le",
    "guard_size_ignored",
    "error_code_56",
    "error_path_returns_one",
    "leftover_mask_43",
    "count_over_ff",
    "work_on_ge_one",
    "work_overlap_and",
    "work_slot_not_written",
    "work_flag_always_zero",
    "counter_not_decremented",
    "counter_test_bit_2",
    "stage_parity_inverted",
    "stage_overlap_skipped",
    "stage_scratch_fallback_dropped",
    "improve_le",
    "mask_bit_not_cleared",
    "tail_copy_to_a0",
    "tail_header_skipped",
    "tail_size_not_incremented",
    "release_arg_zero",
    "returns_zero",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=11)
    parser.add_argument("--count", type=int, default=200)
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
    state = {"events": [], "acquires": 0}
    raw = machine.read(TABLE, 5 * 8)
    state["table"] = [(struct.unpack_from("<I", raw, 8 * i)[0],
                       struct.unpack_from("<I", raw, 8 * i + 4)[0]) for i in range(5)]
    state["table_end"] = TABLE_END
    arena = machine.alloc(ARENA)
    cell = machine.alloc(16)
    work = [arena + off for off in WORK_OFF]

    def error_stub(e):
        state["events"].append(("error", e.arg(0)))
        return 0

    def acquire_stub(e):
        size = e.mu.reg_read(UC_X86_REG_EAX)
        flag = e.mu.reg_read(UC_X86_REG_EBX)
        value = 1 if state["acquires"] % 2 == 0 else 0
        ptr = work[state["acquires"] % len(work)]
        state["acquires"] += 1
        machine.w32(flag, value)
        state["events"].append(("acquire", size, value, ptr))
        return ptr

    def release_stub(e):
        state["events"].append(("release", e.mu.reg_read(UC_X86_REG_EAX),
                                e.mu.reg_read(UC_X86_REG_ESI), e.arg(0),
                                machine.r32(cell)))
        return 0

    def compressor_stub(fn):
        def run(e):
            produced = case_answers[0][state["calls"] % len(case_answers[0])]
            state["calls"] += 1
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            state["events"].append(("compress", fn, e.mu.reg_read(UC_X86_REG_ECX), e.arg(0),
                                    e.arg(1), e.arg(2), e.arg(3), machine.r32(edx), produced))
            machine.w32(edx, produced)
            return 0
        return run

    case_answers = [[]]
    machine.hook(ERROR_SET, error_stub, 1)
    machine.hook(WORK_ACQUIRE, acquire_stub, 0)
    machine.hook(WORK_RELEASE, release_stub, 1)
    for fn in COMPRESSORS:
        machine.hook(fn, compressor_stub(fn), 4)

    def make(dst_off, src_off, n, size, mask, answers, null_dst=False):
        return dict(base=arena, cell=cell, dst=arena + dst_off, src=arena + src_off,
                    n=n, size=size, mask=mask, a5=arena + 0x3C0, a6=0x1234,
                    answers=answers, work=work, null_dst=null_dst)

    fixed = [
        make(OFF_DST, OFF_SRC, 16, 16, 0x41, [14, 4, 9]),
        make(OFF_DST, OFF_SRC, 16, 32, 0x40, [2, 15]),
        make(OFF_DST, OFF_SRC, 24, 24, 0x81, [23, 5, 22]),
        make(OFF_DST, OFF_SRC, 8, 8, 0x02, [7, 3]),
        make(OFF_DST, OFF_SRC, 32, 32, 0x08, [31]),
        make(OFF_DST, OFF_SRC, 4, 4, 0x00, [3]),
        make(OFF_DST, OFF_SRC, 12, 12, 0x100, [5]),
        make(OFF_DST, OFF_SRC, 12, 12, 0x41, [5], null_dst=True),
        make(OFF_DST + 1, OFF_DST + 1, 12, 12, 0x41, [5]),
        make(OFF_DST, OFF_SRC, 0, 0, 0x41, [0xFFFFFFFF]),
        make(OFF_DST, OFF_SRC, 20, 20, 0xCB, [1, 19, 3, 18, 2]),
        make(OFF_DST, OFF_SRC, 12, 4, 0x41, [5]),
        make(OFF_DST, OFF_SRC, 16, 16, 0x45, [7, 3]),
        make(OFF_DST, OFF_SRC, 16, 16, 0x01, [5]),
        make(OFF_DST, OFF_SRC + 0x40, 0x40, 0x40, 0xC3, [0x3F, 0x3E]),
    ]

    rng = random.Random(args.seed)
    cases = list(fixed)
    for _ in range(max(0, args.count - len(fixed))):
        n = rng.randrange(0, 0x40)
        mask = rng.choice([0x00, 0x01, 0x02, 0x08, 0x40, 0x80, 0x41, 0x43, 0x82, 0x0A, 0xCB,
                           0x42, 0x88, 0x04, 0x10, 0x100])
        dst_off = rng.choice([OFF_DST, OFF_DST + 1, OFF_DST + 4])
        # One method with no work buffer leaves the work pointer at zero, and the
        # staging pick can hand that zero to the compressor; keep those layouts clear
        # of a collision, or make the ranges overlap so the buffer is taken.
        if sum(1 for bit in METHOD_BITS if mask & bit) == 1 and rng.random() < 0.5:
            src_off = dst_off + n + rng.randrange(1, 9)
        elif n:
            src_off = dst_off + rng.randrange(0, n)
        else:
            src_off = rng.choice([OFF_SRC, dst_off, OFF_DST + 0x40])
        answers = [rng.randrange(0, 0x40) for _ in range(rng.randrange(1, 4))]
        cases.append(make(dst_off, src_off, n, n + rng.randrange(0, 8), mask, answers))

    failures = 0
    for index, case in enumerate(cases):
        case_answers[0] = case["answers"]
        state["calls"] = 0
        try:
            run_case(machine, state, case)
        except (CaseFailure, RuntimeError) as e:
            failures += 1
            print(f"case {index}: FAIL: {e}")
    if failures:
        raise SystemExit(f"{failures} of {len(cases)} cases failed")
    print(f"ok: {len(cases)} cases")

    if args.mutation_check:
        uncaught = []
        for mutation in MUTATIONS:
            caught_at = None
            for index, case in enumerate(fixed):
                case_answers[0] = case["answers"]
                state["calls"] = 0
                try:
                    run_case(machine, state, case, mutation=mutation)
                except (CaseFailure, RuntimeError):
                    caught_at = index
                    break
            if caught_at is None:
                uncaught.append(mutation)
                print(f"mutant {mutation}: NOT CAUGHT")
            else:
                print(f"mutant {mutation}: caught by case {caught_at}")
        if uncaught:
            raise SystemExit(f"uncaught mutants: {uncaught}")
        print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()