# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041a990 (sfile_close_open_streams) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sfile_close_open_streams.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041a990

FUN_0041a990 takes one stack word a0, the `.?AUFILEREC@@` handle record of
storm-file.md, and answers 1 with `RET 4`: under critical section `0x779068`
(it enters through the import slot `0x6cc218`, leaves through `0x6cc214`) it
closes the audio streams this handle holds open. The store-into-slot helper
`FUN_00415950` re-stores a0 into its own stack slot and always answers 1, so
the zero-answer branch at 0x41a9ad that releases the lock and returns 0 is not
reachable in stock; it stays out of the model. The walk seeds ESI from the word
at `0x70838c`, the audio-streams head of storm-file.md's list table, and a seed
reading signed-zero-or-negative ends the call with no stream touched. For each
visited record the next link C = [rec+4] is taken before the match is
processed: the walk continues to C while C reads signed-positive and stops on C
== 0 or any negative value. A record whose [+8] equals a0 cancels the queued
requests holding its buffer object through FUN_0041a300(0, [rec+0x3c]) (a cdecl
pair of stack words; even a zero buffer word is passed), clears the running
request's buffer reference when `0x77902c` names a request whose +0x28 is
non-zero and equals that same word, unlinks its record when [+0] is non-null —
P = [rec], the slot is ~C while C reads negative, else rec + C - [P+4]; the
slot takes P, [P+4] takes C re-read from the record after the slot write, and
the pair clears — then drops its [+0x4c] count; at zero the stream destructor
FUN_004199a0 runs on the record (thiscall through ECX) and SMemFree frees it
with the tag string `delete` at 0x6cc824, line -1 and flags 0. A match whose
[+0] reads zero skips the unlink but still drops the count. After the walk the
busy word [a0+0x134] clears to zero, the lock leaves and EAX is 1; ECX ends at
a0 and the three caller registers (EBX, EDI, ESI) come back as they went in.

Callers: names.tsv's sample_close_stream (00515e40) closes an open stream of a
sample through it, and sfile_open_wave_stream (0041b280) closes a busy handle
through it before opening anything new (sfile-open-wave-stream.md).

Hooks: the three callees become scripted stubs — FUN_0041a300 records its two
stack words (the zero and the buffer word), the destructor records ECX, SMemFree
records its four stack words — while the two lock import slots are replaced
with recorders. The real code under test is the walk, the slot
arithmetic and the count drops. Each case re-plants its whole memory from the
case description before calling, so mutation runs see identical inputs. Fixed
cases cover an empty list, a single tail-shaped free, two matches in a chain (a
formula-path unlink followed by a destructor), a running request whose buffer
reference clears, a zero-P match that only drops counts, a non-matching record
ahead of a match beside a closed request gate, and two matches that survive
their counts; random cases grow chains from the same builder. Each mutation is
caught by at least one fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UcError
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EBP,
                               UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x41A990
BASE = emu.STACK + emu.STACK_SIZE - 0x1000    # machine.call's argument area top
CS = 0x779068                                # the SFile critical section word
ENTER_IMPORT = 0x6CC218                      # EnterCriticalSection import slot
LEAVE_IMPORT = 0x6CC214                      # LeaveCriticalSection import slot
LIST_WORD = 0x70838C                         # audio-streams list head (the walk seed)
RUN_REQ = 0x77902C                           # the running request word
CANCEL = 0x41A300                            # (arg0, arg1) both on stack, RET 8
DTOR = 0x4199A0                              # audio_stream_dtor, ECX the record
FREE = 0x412650                              # SMemFree: four stack words, RET 0x10
TAG = 0x6CC824                               # the tag string "delete"
NEG_SENTINEL = 0xFEEEFEEE                    # a seed reading signed-negative
BUSY_PLANT = 0x0000BEEF                      # the busy word [a0+0x134] before the call
NOISE_FILE = 0x1A2B_3C4D                     # the record [+8] of a non-matching record
NOISE_WORD = 0x5A5A_5A5B                     # noise at words no real path reads
SLOT_NOISE = 0xC3C3_C3C3                     # a slot word's value before any unlink
COUNT_BAIT = 9                               # the [+0x48] bait for the count mutant
EBX_IN, EDI_IN, ESI_IN = 0x1DEADBEE, 0x0BADF00D, 0xDEADBEEF   # caller registers that must come back
CALL_LIMIT = 200_000
WALK_CAP = 4096                              # phantom-walk safety while a mutant mis-simulates
M32 = 0xFFFF_FFFF
REGISTERS = (("esp", UC_X86_REG_ESP, BASE), ("eip", UC_X86_REG_EIP, emu.RET_MAGIC),
             ("ebp", UC_X86_REG_EBP, 0), ("ebx", UC_X86_REG_EBX, EBX_IN),
             ("edi", UC_X86_REG_EDI, EDI_IN), ("esi", UC_X86_REG_ESI, ESI_IN))

MUTATIONS = (
    "busy_word_clear_omitted",       # the [a0+0x134] clear after the walk is missing
    "stop_after_first_match",        # a matched record ends the whole call
    "setle_becomes_setge",           # the next-link gate inverts: one visit, then stop
    "match_offset_wrong",            # the match reads [+0xc] instead of [+8]
    "cancel_call_skipped",           # the FUN_0041a300 call is missing on a match
    "cancel_arg_order_swapped",      # the two stack words swap places
    "running_request_clear_omitted", # [[req]+0x28] keeps its buffer reference
    "unlink_runs_with_zero_p",       # a zero [+0] still unlinks
    "pair_clear_omitted",            # the link pair is left in place
    "count_word_offset_wrong",       # the count is read at +0x48 instead of +0x4c
    "free_before_dtor",              # SMemFree's record lands before the destructor's
    "slot_formula_without_add",      # the formula slot drops the rec term
    "complement_inverted",           # ~C applies to non-negative C and back
)


def s32(value):
    return value - (1 << 32) if value & 0x8000_0000 else value


class Case:
    """One scripted run: a handle, an optional request and a planted stream chain."""

    def __init__(self, index):
        self.index = index
        self.a0 = 0
        self.seed = NEG_SENTINEL
        self.req = 0
        self.initial = {}                 # each word layout plants, address -> value


def plant(case, addr, value):
    case.initial[addr] = value & M32


def new_record(machine, case, matched, bufval, count):
    """Allocates and plants one stream record; returns (rec, w, q).

    w is the word this record's unlink lands on when it is unlinked; q is the
    block its [+0] points at. The [+0x48] word carries the count mutant's bait
    and no real path reads it.
    """
    rec = machine.alloc(0x60)
    w = machine.alloc(8)
    q = machine.alloc(16)
    plant(case, rec, q)
    plant(case, rec + 4, NOISE_WORD)                  # the shape sets the real value
    plant(case, rec + 8, case.a0 if matched else NOISE_FILE)
    plant(case, rec + 0xC, NOISE_WORD)
    plant(case, rec + 0x3C, bufval)
    plant(case, rec + 0x48, COUNT_BAIT)
    plant(case, rec + 0x4C, count)
    plant(case, w, SLOT_NOISE)
    plant(case, q, NOISE_WORD)
    plant(case, q + 4, NOISE_WORD)
    return rec, w, q


def build_chain(machine, case, specs):
    """specs in visit order: (matched, bufval, count). Returns the record addresses.

    Every record but the last is mid-shaped: its C names the next record and,
    when it has a P block, [P+4] is back-computed so the formula path lands on
    this record's own W word. The last record is tail-shaped: C = ~W unlinks
    into W and stops the walk.
    """
    slots = []
    for matched, bufval, count in specs:
        slots.append(new_record(machine, case, matched, bufval, count))
    recs = []
    for index, (rec, w, q) in enumerate(slots):
        recs.append(rec)
        if index == len(slots) - 1:
            plant(case, rec + 4, (~w) & M32)
            continue
        nxt = slots[index + 1][0]
        plant(case, rec + 4, nxt)
        if q:
            plant(case, q + 4, (rec + nxt - w) & M32)
    return recs


def finish_case(machine, case):
    """Plants the busy word, the list seed and the request state."""
    plant(case, case.a0 + 0x134, BUSY_PLANT)
    plant(case, LIST_WORD, case.seed)
    if case.req:
        plant(case, RUN_REQ, case.req)
        plant(case, case.req + 0x28, case.reqbuf)
    else:
        plant(case, RUN_REQ, 0)


class Rig:
    """Runs cases against the real code with the three callees and the lock scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        if machine.cstr(TAG) != "delete":
            raise SystemExit(f'{TAG:#x} is not the tag string "delete"')
        machine.hook(CANCEL, self.on_cancel, 2)
        machine.hook(DTOR, self.on_dtor, 0)
        machine.hook(FREE, self.on_free, 4)
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCS", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCS", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])

    def on_cancel(self, e):
        """The queued-request cancel: record its two stack words."""
        self.events.append(("cancel", e.arg(0), e.arg(1)))
        return 0

    def on_dtor(self, e):
        """The stream destructor: record the record carried in ECX."""
        self.events.append(("dtor", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_free(self, e):
        """SMemFree: record its four stack words."""
        self.events.append(("free", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_enter(self, e):
        self.events.append(("enter", e.arg(0)))
        return (0, 1)

    def on_leave(self, e):
        self.events.append(("leave", e.arg(0)))
        return (0, 1)


def simulate(machine, case, mutation=None):
    """The events and the final memory the claim predicts. Reads of unplanted
    addresses fall back to the machine; only a mutant can send the walk there."""
    events = [("enter", CS)]
    mem = dict(case.initial)

    def rd(addr):
        val = mem.get(addr)
        if val is not None:
            return val
        in_range = (emu.STACK <= addr < emu.STACK + emu.STACK_SIZE
                    or emu.HEAP <= addr < emu.HEAP + emu.HEAP_SIZE
                    or emu.STUB <= addr < emu.STUB + emu.STUB_SIZE
                    or 0x400000 <= addr < 0xD00000)
        if in_range:
            try:
                return machine.r32(addr)
            except UcError:
                pass
        return NOISE_WORD

    seed = case.seed & M32
    if s32(seed) > 0:
        esi = seed
        for _ in range(WALK_CAP):
            c_top = rd(esi + 4)
            gate = (s32(c_top) <= 0) if mutation != "setle_becomes_setge" else (s32(c_top) >= 0)
            nxt = (((1 if gate else 0) - 1) & M32) & c_top
            filew = rd(esi + 0xC) if mutation == "match_offset_wrong" else rd(esi + 8)
            if filew == case.a0:
                reqv = rd(RUN_REQ)
                bufw = rd(esi + 0x3C)
                if reqv and mutation != "running_request_clear_omitted":
                    ref = rd(reqv + 0x28)
                    if ref and ref == bufw:
                        mem[reqv + 0x28] = 0
                if mutation != "cancel_call_skipped":
                    args = (bufw, 0) if mutation == "cancel_arg_order_swapped" else (0, bufw)
                    events.append(("cancel", *args))
                p = rd(esi)
                c = rd(esi + 4)
                if p or mutation == "unlink_runs_with_zero_p":
                    neg = bool(c & 0x8000_0000) ^ (mutation == "complement_inverted")
                    if neg:
                        slot = (~c) & M32
                    else:
                        base_term = 0 if mutation == "slot_formula_without_add" else esi
                        slot = (base_term + c - rd(p + 4)) & M32
                    mem[slot] = p
                    p2 = mem[esi]                 # the EDX reload after the slot write
                    c2 = mem[esi + 4]             # the EAX reload, which the slot may have hit
                    mem[p2 + 4] = c2              # [P+4] takes C again
                    if mutation != "pair_clear_omitted":
                        mem[esi] = 0
                        mem[esi + 4] = 0
                cnt_off = 0x48 if mutation == "count_word_offset_wrong" else 0x4C
                old = rd(esi + cnt_off)
                mem[esi + cnt_off] = (old - 1) & M32
                if old == 1:
                    pair = [("dtor", esi), ("free", esi, TAG, M32, 0)]
                    events.extend(list(reversed(pair)) if mutation == "free_before_dtor" else pair)
                if mutation == "stop_after_first_match":
                    break
            esi = nxt
            if esi == 0:
                break
    if mutation != "busy_word_clear_omitted":
        mem[case.a0 + 0x134] = 0
    events.append(("leave", CS))
    want = {addr: mem.get(addr, case.initial[addr]) for addr in sorted(case.initial)}
    return events, want


def check(number, machine, rig, case, mutation):
    """Plant, simulate the claim, run the real code and demand agreement."""
    for addr, value in case.initial.items():
        machine.w32(addr, value)
    want_events, want_mem = simulate(machine, case, mutation)
    rig.events = []
    eax = machine.call(ADDR, case.a0, limit=CALL_LIMIT,
                       regs={"ebx": EBX_IN, "edi": EDI_IN, "esi": ESI_IN})
    if eax != 1:
        raise SystemExit(f"case {number}: EAX is {eax:#x}, want 1")
    got_events = list(rig.events)
    if got_events != want_events:
        raise SystemExit(f"case {number}: call log {got_events}, want {want_events}")
    for addr, value in want_mem.items():
        got = machine.r32(addr)
        if got != value:
            raise SystemExit(f"case {number}: word at {addr:#x} is {got:#x}, want {value:#x}")
    ecx_want = case.a0 & M32
    for name, register, want in REGISTERS:
        got = machine.mu.reg_read(register)
        if got != want:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {want:#x}")
    if machine.mu.reg_read(UC_X86_REG_ECX) != ecx_want:
        raise SystemExit(f"case {number}: final ECX is "
                         f"{machine.mu.reg_read(UC_X86_REG_ECX):#x}, want {ecx_want:#x}")


def fixed_cases(machine):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    cases = []

    # 0: an empty list — only the lock pair and the busy-word clear run.
    c0 = Case(0)
    c0.a0 = machine.alloc(0x160)
    finish_case(machine, c0)
    cases.append(c0)

    # 1: one tail-shaped match with count 1 — cancel, unlink into ~C, destructor and free.
    c1 = Case(1)
    c1.a0 = machine.alloc(0x160)
    buf = machine.alloc(0x60)
    recs = build_chain(machine, c1, [(True, buf, 1)])
    c1.seed = recs[0]
    finish_case(machine, c1)
    cases.append(c1)

    # 2: two matches in a chain — a formula-path unlink (count survives), then a tail free.
    c2 = Case(2)
    c2.a0 = machine.alloc(0x160)
    buf0, buf1 = machine.alloc(0x60), machine.alloc(0x60)
    recs = build_chain(machine, c2, [(True, buf0, 3), (True, buf1, 1)])
    c2.seed = recs[0]
    finish_case(machine, c2)
    cases.append(c2)

    # 3: a running request whose +0x28 holds the matched record's buffer word.
    c3 = Case(3)
    c3.a0 = machine.alloc(0x160)
    buf = machine.alloc(0x60)
    recs = build_chain(machine, c3, [(True, buf, 2)])
    c3.seed = recs[0]
    c3.req = machine.alloc(0x60)
    c3.reqbuf = buf
    finish_case(machine, c3)
    cases.append(c3)

    # 4: a zero-P match — without an unlink, only the count drops.
    c4 = Case(4)
    c4.a0 = machine.alloc(0x160)
    buf = machine.alloc(0x60)
    rec = new_record(machine, c4, True, buf, 3)
    plant(c4, rec[0], 0)                                 # the null link: no unlink runs
    plant(c4, rec[0] + 4, (~rec[1]) & M32)               # tail-shaped C either way
    c4.seed = rec[0]
    finish_case(machine, c4)
    cases.append(c4)

    # 5: a non-matching record ahead of a match, beside a request gate matching no record.
    c5 = Case(5)
    c5.a0 = machine.alloc(0x160)
    buf0, buf1 = machine.alloc(0x60), machine.alloc(0x60)
    recs = build_chain(machine, c5, [(False, buf0, 4), (True, buf1, 1)])
    c5.seed = recs[0]
    c5.req = machine.alloc(0x60)
    c5.reqbuf = NOISE_FILE                               # a reference no record holds
    finish_case(machine, c5)
    cases.append(c5)

    # 6: two matches that survive their counts — unlink shapes without destructors.
    c6 = Case(6)
    c6.a0 = machine.alloc(0x160)
    buf0, buf1 = machine.alloc(0x60), machine.alloc(0x60)
    recs = build_chain(machine, c6, [(True, buf0, 5), (True, buf1, 7)])
    c6.seed = recs[0]
    finish_case(machine, c6)
    cases.append(c6)
    return cases


def random_case(machine, rng, index):
    """A random chain grown by the same builder; the request gate is a coin flip."""
    case = Case(index)
    case.a0 = machine.alloc(0x160)
    n = rng.randrange(0, 5)
    specs = []
    bufs = []
    for _ in range(n):
        matched = rng.random() < 0.6
        buf = machine.alloc(0x60) if rng.random() < 0.8 else NOISE_FILE + len(bufs)
        bufs.append(buf)
        specs.append((matched, buf, rng.choice((1, 1, 2, 3, 9, 0))))
    if specs:
        recs = build_chain(machine, case, specs)
        case.seed = recs[0]
    else:
        case.seed = NEG_SENTINEL
    if rng.random() < 0.4:
        case.req = machine.alloc(0x60)
        pool = bufs + [NOISE_FILE, 0]
        case.reqbuf = rng.choice(pool)
    finish_case(machine, case)
    return case


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases(machine)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(random_case(machine, rng, len(cases)))

    for number, case in enumerate(cases):
        check(number, machine, rig, case, None)
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (sfile_close_open_streams)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, machine, rig, case, mutation)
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