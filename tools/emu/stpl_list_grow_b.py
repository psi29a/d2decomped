# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006100b0 (stpl_list_grow_b) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python stpl_list_grow_b.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006100b0

FUN_006100b0 is the STPL list grower that `stpl_list_grow_thunk_b`
(FUN_00610830) jumps into and that `ignorelist_rehash` (FUN_006108d0,
ignorelist-rehash.md) calls with twice its record count; it is the sibling of
FUN_0060f9d0 — the same 97 instructions with three call targets moved
(ignorelist-rehash.md:23). It is a thiscall on the descriptor in ECX (the
ignore table's embedded `{capacity, count, array, stride}` record) taking one
stack word N, the requested count, and ends `RET 4`; stpl_list_grow_thunk_b.py
hooks it as a stub, so this oracle covers its internals directly. XrefsTo on
`0x6100b0` (2026-12-19) lists three callers: the thunk `00610834`,
`ignorelist_rehash` at `006109aa` and `stpl_list_ctor_b` at `00610b8f`, which
passes 4.

The claim this oracle proves, step by step:

* Compare N against `[d+4]` (count): an equal word takes the no-op exit that
  only stores N back; below it runs the shrink loop; above it the grow path.
* Grow: when N exceeds `[d+0]` (capacity) the stride at `[d+0xc]` is divided
  into — a zero stride first calls FUN_0060e300 (thiscall, one stack word,
  `RET 4`), which returns the highest power of two at or below N below 21 and
  0x15 at or above it while storing 0x15 over `[d+0xc]`; a positive stride is
  used as-is. The
  count rounds up to a multiple of the stride (the stride minus the remainder,
  plus N) unless N divides evenly, that value is pushed and FUN_0060f720 runs on
  the descriptor (`RET 4`); its answer is unused. Slots `[count..N)` are then
  initialised with the free-record shape `{0xdddddddd, &slot+4, ~(&slot+4)}` —
  the shape stpl_hash_rehash.md documents for the twin's new records — and
  `[d+4]` takes N.
* Shrink: each slot from index N up to count-1 is passed to FUN_0060ecb0 (the
  drain, stubbed here) at its address, then its link pair is unlinked: L =
  `[slot+4]`, Q = &L, R = `[Q+4]`; a zero L skips the unlink; a signed-negative
  R writes L into ~R, a positive one into R + (Q - `[L+4]`); then `[L+4]` takes
  the re-read R pair and Q's two words clear. `[d+4]` takes N at the exit.

Hooks: FUN_0060e300 reproduces its disassembly in the stub (the side-effect
store included), FUN_0060f720 records the capacity word it receives, and
FUN_0060ecb0 records the record address — stock's drain is a no-op under the
stub, so the planted link pairs drive the unlink arithmetic on both sides. Each
case re-plants its descriptor and slot array before calling, so mutation runs
see identical inputs. Fixed cases cover the no-op (both at zero and above it),
a rounded grow with the byte fill, an exact-division grow that pushes the count
raw, a realloc grow through a stored stride, two stride-zero grows (one storing
0x15 over `[d+0xc]`, one returning the highest power of two at or below N
without a store and rounding N up), a uniform
free-shape shrink to N, a shrink whose erasures exercise the zero-L skip, the
negative-R complement write and the positive-R formula with re-reads that hit a
written word, and a shrink to zero; twelve planted model defects are each caught
by that run. EDI/ESI/EBX come back as they went in; ECX, EDX and EAX end where
the final block of the taken path left them — three registers compared per case
against a transcription of the instructions.

The descriptor fields keep their stock meanings from h-hasharrays.md's record
layout: `+0` capacity, `+4` count, `+8` array base, `+0xc` stride. The array
holds 12-byte records; nothing writes outside the planted region except the
transient `[EBP-4]` scratch of the shrink counter.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EBP, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x6100B0
BASE = emu.STACK + emu.STACK_SIZE - 0x1000    # machine.call's argument area top
GROW_STEP = 0x60E300                # stpl_grow_step_2: thiscall, one stack word, ret 4
RESIZE = 0x60F720                   # array realloc helper: one stack word, ret 4
DRAIN = 0x60ECB0                    # record drain (the unlink walk): bare RET
DEAD = 0xDDDD_DDDD                  # the free-record tag of stpl_hash_rehash.md
STRIDE_MAX = 0x15                   # the cap FUN_0060e300 stores over [d+0xc]
EBX_IN = 0x0BAD_BEEF                # caller EBX, restored by the epilogue
ESI_IN = 0xDEAD_BEEF                # caller ESI, restored by the epilogue
EDI_IN = 0xFEED_FACE                # caller EDI, restored by the epilogue
NOISE_WORD = 0xC3C3_C3C3            # slot words no real path reads
CALL_LIMIT = 200_000

MUTATIONS = (
    "fill_starts_one_off",          # the byte fill begins at count+1 instead of count
    "dead_shape_no_self_pointer",   # the free record's [+4] stays 0 instead of &slot+4
    "dead_shape_complement_is_negate", # [slot+8] takes -x instead of ~x
    "resize_rounds_down",           # the pushed capacity floors to a multiple of the stride
    "resize_gets_raw_count",        # resize gets the raw count with the rounding skipped
    "stride_store_omitted",         # FUN_0060e300's 0x15 store over [d+0xc] is missing
    "shrink_one_slot_short",        # the last erasure of a shrink does not run
    "unlink_runs_with_zero_l",      # a zero L still unlinks through ~R
    "unlink_sign_branch_inverted",  # a negative R takes the formula path and vice versa
    "formula_drops_q_term",         # the positive-R target is R + [L+4] without Q
    "pair_clear_omitted",           # Q's link pair survives the unlink
    "final_count_stays_old",        # [d+4] keeps its old value on one exit
)


def s32(value):
    return value - (1 << 32) if value & 0x8000_0000 else value


class Case:
    """One scripted run: a descriptor, a slot array and the requested count."""

    def __init__(self, index):
        self.index = index
        self.list_addr = 0
        self.base = 0
        self.slots = 0                    # words to plant in the array
        self.requested = 0                # the N passed on the stack
        self.initial = {}                 # each planted word, address -> value


def plant(case, addr, value):
    case.initial[addr] = value & 0xFFFF_FFFF


def build_case(machine, case, cap, count, stride, slots):
    """Plants the descriptor words and fills the slot array with noise; returns the base."""
    case.list_addr = machine.alloc(16)
    plant(case, case.list_addr + 0x0, cap)
    plant(case, case.list_addr + 0x4, count)
    plant(case, case.list_addr + 0x8, 0)          # the base lands below
    plant(case, case.list_addr + 0xC, stride)
    base = machine.alloc(12 * slots if slots else 16)
    case.base = base
    case.slots = slots
    for word in range(12 * slots):
        plant(case, base + 4 * word, NOISE_WORD)
    plant(case, case.list_addr + 0x8, base)
    return base


def free_shape(case, machine, slot_base, index):
    """Writes the grow path's free-record shape into one record by hand (for shrink plants)."""
    s = slot_base + 12 * index
    for w in range(12):
        plant(case, s + 4 * w, NOISE_WORD)
    plant(case, s, DEAD)
    plant(case, s + 4, (s + 4) & 0xFFFF_FFFF)
    plant(case, s + 8, (~(s + 4)) & 0xFFFF_FFFF)


class Rig:
    """Runs cases against the real code with the three callees scripted."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        machine.hook(GROW_STEP, self.on_grow_step, 1)
        machine.hook(RESIZE, self.on_resize, 1)
        machine.hook(DRAIN, self.on_drain, 0)

    def on_grow_step(self, e):
        """FUN_0060e300: reproduce its disassembly — the highest power of two at or
        below N below 21, 0x15 at or above it, storing 0x15 over [list+0xc] only
        on the latter."""
        n = e.arg(0) & 0xFFFF_FFFF
        if n >= STRIDE_MAX:
            self.machine.w32(e.mu.reg_read(UC_X86_REG_ECX) + 0xC, STRIDE_MAX)
            self.events.append(("grow_step", n, STRIDE_MAX))
            return STRIDE_MAX
        v = max(1, 1 << (n.bit_length() - 1)) if n else 1
        self.events.append(("grow_step", n, v))
        return v

    def on_resize(self, e):
        """The realloc helper: record the capacity word; its answer is unused."""
        self.events.append(("resize", e.arg(0) & 0xFFFF_FFFF))
        return 0

    def on_drain(self, e):
        """The stubbed drain of one record: record the record address it was handed."""
        self.events.append(("drain", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0


def simulate(case, mutation=None):
    """A transcription of the instructions against a copy of the planted memory.
    Only mutants read ``mutation``."""
    mem = dict(case.initial)

    def rd(addr):
        return mem.get(addr, NOISE_WORD) & 0xFFFF_FFFF

    def wr(addr, value):
        mem[addr] = value & 0xFFFF_FFFF

    events = []
    list_addr = case.list_addr
    base = case.base
    n = case.requested & 0xFFFF_FFFF
    count = rd(list_addr + 4)
    cap = rd(list_addr + 0x0)
    # registers as the instructions leave them; ECX/EDX/EAX are tracked because the
    # callers do not rely on them but the epilogue restores only EBX/ESI/EDI.
    eax = 0
    edx = 0
    ecx = list_addr

    if n > count:                                        # 0x412e4a gate -> grow path
        if n > cap:                                      # 0x6100c3 capacity check
            stride = rd(list_addr + 0xC)
            if stride == 0:                              # 0x6100cc zero-stride branch
                if n >= STRIDE_MAX:
                    step = STRIDE_MAX
                    if mutation != "stride_store_omitted":
                        wr(list_addr + 0xC, STRIDE_MAX)   # the store at 0x60e329
                else:
                    step = max(1, 1 << (n.bit_length() - 1)) if n else 1
                events.append(("grow_step", n, step))
            else:
                step = stride
            remainder = n % step                          # 0x6100dc DIV
            push_value = n if remainder == 0 else (step - remainder + n) & 0xFFFF_FFFF
            if mutation == "resize_rounds_down" and remainder:
                push_value = ((n // step) * step) & 0xFFFF_FFFF
            elif mutation == "resize_gets_raw_count":
                push_value = n
            events.append(("resize", push_value))        # 0x6100ed, answer unused
        first = count + 1 if mutation == "fill_starts_one_off" else count
        for index in range(first, n):                     # the slots [count..n) get the shape
            s = (base + 12 * index) & 0xFFFF_FFFF
            wr(s + 4, 0)
            wr(s + 8, 0)
            if mutation != "dead_shape_no_self_pointer":
                wr(s + 4, (s + 4) & 0xFFFF_FFFF)          # the self-pointer of the free shape
            back = (~(s + 4)) & 0xFFFF_FFFF if mutation != "dead_shape_complement_is_negate" \
                else (-(s + 4)) & 0xFFFF_FFFF
            wr(s, DEAD)
            wr(s + 8, back)
        edx = (12 * n) & 0xFFFF_FFFF                      # where the loop's counter ends
        ecx = (base + 12 * (n - 1)) & 0xFFFF_FFFF         # the last head write
        eax = (~((base + 12 * (n - 1)) + 4)) & 0xFFFF_FFFF
        if mutation != "final_count_stays_old":
            wr(list_addr + 4, n)                          # 0x610130
    elif n == count:                                     # the no-op exit at 0x610130
        eax = count                                      # EAX still holds [list+4] from 0x6100bc
        if mutation != "final_count_stays_old":
            wr(list_addr + 4, n)
    else:                                                # the shrink loop from 0x61013e
        offset = (12 * n) & 0xFFFF_FFFF
        limit = count - 1 if mutation == "shrink_one_slot_short" else count
        i = n
        while True:
            s = (base + offset) & 0xFFFF_FFFF
            ecx = s                                      # 0x61014d hands the record over
            events.append(("drain", s))                  # CALL FUN_0060ecb0, stubbed
            eax = (s + 4) & 0xFFFF_FFFF                  # Q at 0x610159
            edx = rd(s + 4)                              # L at 0x610154
            do_unlink = (edx != 0) or mutation == "unlink_runs_with_zero_l"
            if do_unlink:
                r_value = rd(eax + 4)                    # R = [Q+4]
                negative = s32(r_value) < 0
                if mutation == "unlink_sign_branch_inverted":
                    negative = not negative
                if negative:
                    target = (~r_value) & 0xFFFF_FFFF    # NOT ESI at 0x610165
                else:
                    formula = (eax - rd(edx + 4)) & 0xFFFF_FFFF   # Q - [L+4]
                    if mutation == "formula_drops_q_term":
                        formula = (rd(edx + 4) - eax) & 0xFFFF_FFFF
                    target = (r_value + formula) & 0xFFFF_FFFF
                wr(target, edx)                          # 0x610170 *target = L
                l2 = rd(eax)                             # the re-read pair at 0x610172/4
                r2 = rd(eax + 4)
                wr((l2 + 4) & 0xFFFF_FFFF, r2)           # [L+4] takes R
                if mutation != "pair_clear_omitted":
                    wr(eax, 0)
                    wr(eax + 4, 0)
                edx = r2                                 # 0x610174 reloads EDX after the write
                ecx = l2                                 # 0x610172 reloads ECX after the write
            i += 1
            offset = (offset + 12) & 0xFFFF_FFFF
            if not (i < limit):
                break
        eax = n & 0xFFFF_FFFF                             # 0x610198 reloads the argument
        if mutation != "final_count_stays_old":
            wr(list_addr + 4, n)                          # 0x61019b

    return {"events": events, "mem": mem,
            "regs": {"eax": eax & 0xFFFF_FFFF, "ecx": ecx & 0xFFFF_FFFF, "edx": edx & 0xFFFF_FFFF}}


def check(number, machine, rig, case, mutation):
    """Plant, simulate the claim, run the real code and demand agreement."""
    for addr, value in case.initial.items():
        machine.w32(addr, value)
    want = simulate(case, mutation)
    rig.events = []
    try:
        eax = machine.call(ADDR, case.requested & 0xFFFF_FFFF, ecx=case.list_addr,
                           regs={"ebx": EBX_IN, "esi": ESI_IN, "edi": EDI_IN}, limit=CALL_LIMIT)
    except RuntimeError as err:
        raise SystemExit(f"case {number}: emu fault with list {case.list_addr:#x} base {case.base:#x}: {err}") from None
    got_events = list(rig.events)
    if got_events != want["events"]:
        raise SystemExit(f"case {number}: call log {got_events}, want {want['events']}")
    for addr in case.initial:
        expected = want["mem"].get(addr, case.initial[addr]) & 0xFFFF_FFFF
        got = machine.r32(addr)
        if got != expected:
            raise SystemExit(f"case {number}: word at {addr:#x} is {got:#x}, want {expected:#x}")
    del eax                                              # the answer register is not a claim; EAX ends below
    registers = (("esp", UC_X86_REG_ESP, BASE), ("eip", UC_X86_REG_EIP, emu.RET_MAGIC),
                 ("ebp", UC_X86_REG_EBP, 0), ("ebx", UC_X86_REG_EBX, EBX_IN),
                 ("esi", UC_X86_REG_ESI, ESI_IN), ("edi", UC_X86_REG_EDI, EDI_IN),
                 ("eax", UC_X86_REG_EAX, want["regs"]["eax"]),
                 ("ecx", UC_X86_REG_ECX, want["regs"]["ecx"]),
                 ("edx", UC_X86_REG_EDX, want["regs"]["edx"]))
    for name, register, expected in registers:
        got = machine.mu.reg_read(register)
        if got != expected:
            raise SystemExit(f"case {number}: final {name.upper()} is {got:#x}, want {expected:#x}")


def fixed_cases(machine):
    """The shapes that pin each claim, so `--count 1` proves the same ground."""
    cases = []

    def add(case):
        cases.append(case)

    # 0: a rounded grow inside capacity — stride 3 over count 2 to N 5 pushes (3-2)+5.
    c = Case(0)
    build_case(machine, c, 8, 2, 3, 8)
    c.requested = 5
    add(c)

    # 1: an exact division grows by the raw count — stride 3, count 2, N 6 pushes 6.
    c = Case(1)
    build_case(machine, c, 8, 2, 3, 8)
    c.requested = 6
    add(c)

    # 2: a realloc grow through the stored stride — capacity 4 is below N 9, stride 4.
    c = Case(2)
    build_case(machine, c, 4, 1, 4, 12)
    c.requested = 9
    add(c)

    # 3: a zero-stride grow at the cap — FUN_0060e300 stores 0x15 and returns it;
    #    N=22 leaves remainder 1 and asks for the rounded capacity 42.
    c = Case(3)
    build_case(machine, c, 4, 0, 0, 24)
    c.requested = 22
    add(c)

    # 4: a zero-stride grow below the cap — the highest power of two (2) returns
    #    without a store and rounds N=3 up to capacity 4.
    c = Case(4)
    build_case(machine, c, 2, 0, 0, 6)
    c.requested = 3
    add(c)

    # 5: the no-op exit above zero — N equals the count; nothing else runs.
    c = Case(5)
    build_case(machine, c, 8, 4, 5, 8)
    c.requested = 4
    add(c)

    # 6: a uniform free-shape shrink to 2 — four self-referential records unlink and clear.
    c = Case(6)
    base = build_case(machine, c, 8, 6, 5, 8)
    for index in range(6):
        free_shape(c, machine, base, index)
    c.requested = 2
    add(c)

    # 7: a shrink exercising the three link shapes — the erasures run in index order
    #    and each one's writes land where the next one's reads happen.
    c = Case(7)
    base = build_case(machine, c, 8, 6, 5, 16)
    s3, s4, s5 = base + 36, base + 48, base + 60     # the records at indices 3..5 (N=3 erases them)
    plant(c, s3 + 4, (s4 + 8) & 0xFFFF_FFFF)         # record 3: L points into record 4's pair;
    plant(c, s3 + 8, (~(base + 80)) & 0xFFFF_FFFF)   # R negative — target ~R = base+80 (a kept word)
    plant(c, base + 20, ((s4 + 4) - 36) & 0xFFFF_FFFF)  # record 4's formula: [L+4] = Q-36 …
    plant(c, s4 + 4, (base + 16) & 0xFFFF_FFFF)      # L = base+16, so [L+4] is the word above
    plant(c, s4 + 8, (base + 96) & 0xFFFF_FFFF)      # R positive — target R+36 = base+132
    plant(c, s5 + 4, 0)                              # record 5: L zero — the unlink is skipped
    plant(c, s5 + 8, 0x9999_9999)
    c.requested = 3
    add(c)

    # 8: a shrink to zero — three planted records each erase.
    c = Case(8)
    base = build_case(machine, c, 4, 3, 5, 4)
    for index in range(3):
        free_shape(c, machine, base, index)
    c.requested = 0
    add(c)

    # 9: the no-op at zero — a count of 0 with N 0 takes the exit too.
    c = Case(9)
    build_case(machine, c, 4, 0, 5, 1)
    c.requested = 0
    add(c)

    # 10: a one-slot shrink — N one below the count erases exactly the last record.
    c = Case(10)
    base = build_case(machine, c, 4, 3, 5, 4)
    free_shape(c, machine, base, 2)
    c.requested = 2
    add(c)
    return cases


def random_case(machine, rng, index):
    """A random draw from the same pools; the descriptor and array are planted together."""
    case = Case(index)
    slots = rng.randrange(1, 40)
    count = rng.randrange(0, slots + 1)
    requested = rng.choice((rng.randrange(0, slots + 1), rng.randrange(0, slots + 2)))
    cap = rng.choice((rng.randrange(0, slots + 1), rng.randrange(slots, slots + 30)))
    stride = rng.choice((0, rng.randrange(1, 40), STRIDE_MAX))
    case.requested = requested
    build_case(machine, case, cap, count, stride, slots)
    for k in range(count):                            # each record is free-shaped or zero-linked
        if rng.random() < 0.5:
            free_shape(case, machine, case.base, k)
        else:
            s = case.base + 12 * k                    # a zero L keeps any erase off the links
            plant(case, s + 4, 0)
            plant(case, s + 8, 0)
    return case


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases run regardless)")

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
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (stpl_list_grow_b)")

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