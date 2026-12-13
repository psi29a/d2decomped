# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005528e0 (objgroup_roll_populate) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python objgroup_roll_populate.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005528e0

FUN_005528e0 takes two register inputs (ECX, EDX) and one stack argument (ret 4),
the objgroup index. EDX goes to FUN_0061a1f0 as its one argument; a 0 answer returns
at once. Otherwise FUN_006412f0 (objgroup_row) reads the row for the stack argument,
FUN_00546fa0 (the objrgn.cpp object seed, objects.md) hands back a pair of words,
and a null row returns that pointer without stepping the seed. Past the row test the
pair is stepped as (low * 0x6ac690c5) + high with both halves stored back, and the
roll is the new low word modulo 100 (magic 0x51eb851f, shr 5).

The row's eight ids are then walked: a null id ends the run with the accumulator so
far in EAX, otherwise the row's probability byte at +0x28+i joins the accumulator and
the walk stops at the first index where the roll sits below it (signed). Running out
of entries returns the total. On a hit FUN_00640e90 (objects_row) reads the row for
the id, its byte at +0x1b2 must be below 10 (else the assert trio at line 0xca8), the
PopulateFn slot at 0x731d00 must be non-null, the call through DAT_0x6cc34c must
answer 0 (else line 0xcab), and the row's density byte at +0x20+i must be below 0x80
(else line 0xcac). The tail calls PopulateFn[fn] with ECX and EDX as they came in and
three stack words: the density byte, the id and 100. EAX is that call's answer.

The oracle hooks the four callees and DAT_0x6cc34c, writes fresh stub slots into the
PopulateFn table per case, and reads the seed pair back afterwards.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5528E0
ROOM_GATE = 0x61A1F0     # stdcall, one stack argument: the value that came in EDX
OBJGROUP_ROW = 0x6412F0  # stdcall, the stack argument: the row pointer or 0
SEED_STEP = 0x546FA0     # (ECX, EDX) -> a pointer to the seed pair
OBJECTS_ROW = 0x640E90   # stdcall, the id: the objects.txt row
POPULATE_TABLE = 0x731D00
DISPATCH = 0x6CC34C      # called as CALL dword ptr [DISPATCH] with the slot pushed
ASSERT_CALLER = 0x408090
DIAGNOSTIC = 0x408A60
FATAL_EXIT = 0x681E09
LOG_GLOBAL = 0x6CC837
ASSERT_RETURN = 0xDEAD1234
MAGIC = 0x6AC690C5
DIV_MAGIC = 0x51EB851F
LINE_FN = 0xCA8
LINE_DISPATCH = 0xCAB
LINE_PARAM = 0xCAC
FN_BOUND = 10
PARAM_BOUND = 0x80
ENTRIES = 8
SLOTS = 10
ROW_SIZE = 0x34
DENS_OFF = 0x20
PROB_OFF = 0x28
FN_OFF = 0x1B2
OBJECT_SIZE = 0x200
SEED_SIZE = 8
POPULATE_ANSWER = 0x31337
LIMIT = 200_000


def i32(v):
    v &= 0xFFFFFFFF
    return v - (1 << 32) if v >= (1 << 31) else v


def w32(v):
    return v & 0xFFFFFFFF


def object_byte(index, fn):
    """The pattern the oracle fills the objects.txt row block with."""
    return (index * 29 + fn) % 251 or 0x5B


class Fatal(Exception):
    """game.exe's fatal exit, carrying the assert line and the diagnostic words."""

    def __init__(self, line, words):
        super().__init__(line)
        self.line = line
        self.words = words


def row_bytes(case):
    """The 0x34-byte objgroup row the oracle writes: ids, densities, probs, tail."""
    block = bytearray(ROW_SIZE)
    for index, (ident, prob, dens) in enumerate(case.row):
        block[4 * index: 4 * index + 4] = ident.to_bytes(4, "little")
        block[DENS_OFF + index] = dens
        block[PROB_OFF + index] = prob
    return block


def seed_step(low, high, mutation):
    """The pair step and the roll it leaves behind: (low, high, roll)."""
    if mutation == "seed_not_stepped":
        return low, high, low
    magic = 0x6AC690C6 if mutation == "magic_wrong" else MAGIC
    total = low * magic + high
    new_low, new_high = w32(total), (total >> 32) & 0xFFFFFFFF
    if mutation == "seed_words_swapped":
        new_low, new_high = new_high, new_low
    if mutation == "div_magic_wrong":
        quotient = new_low >> 5
    else:
        quotient = ((new_low * DIV_MAGIC) >> 32) >> 5
    divisor = 101 if mutation == "divisor_wrong" else 100
    roll = new_low if mutation == "roll_not_modulo" else new_low - divisor * quotient
    return new_low, new_high, w32(roll)


def model(case, mutation):
    """The calls and the answer FUN_005528e0 should produce, from the case alone.

    Returns ("ok", eax, trace, seed) or ("fatal", (line, words), trace, None).
    Mutations are defects planted in this expectation.
    """
    trace = [("room_gate", case.edx)]
    if case.gate == 0 and mutation != "gate_inverted":
        return ("ok", 0, trace, case.seed)
    trace.append(("objgroup_row", case.arg))
    trace.append(("seed_step", case.ecx, case.edx))
    low, high, roll = seed_step(*case.seed, mutation)
    if case.row is None:
        return ("ok", case.seed_ptr, trace, case.seed)

    block = row_bytes(case)
    weight_at = PROB_OFF + (1 if mutation == "prob_offset_wrong" else 0)
    total = 0
    index = ENTRIES - 1
    for index in range(ENTRIES):
        if case.row[index][0] == 0 and mutation != "null_entry_ignored":
            return ("ok", total, trace, (low, high))
        total = w32(total + block[weight_at + index])
        previous = w32(total - block[weight_at + index]) if mutation == "compare_before_add" else total
        if i32(roll) < i32(previous) and mutation != "compare_not_strict":
            break
        if mutation == "walk_bound_wrong" and index == ENTRIES - 2:
            break
    else:
        index = ENTRIES
    if index == ENTRIES or mutation == "no_hit_forced":
        return ("ok", total, trace, (low, high))

    ident = case.row[index][0]
    trace.append(("objects_row", total if mutation == "objects_row_arg_wrong" else ident))
    fn = object_byte(FN_OFF + 1, case.fn) if mutation == "fn_offset_wrong" else case.fn & 0xFF
    if fn >= (0x100 if mutation == "fn_bound_wrong" else FN_BOUND):
        return ("fatal", (LINE_FN, (LOG_GLOBAL, ASSERT_RETURN, LINE_FN)), trace, None)
    slot = case.slots[fn] if fn < SLOTS else 0      # a shifted read lands past the ten slots
    if slot == 0 and mutation != "table_null_ignored":
        return ("ok", 0, trace, (low, high))
    trace.append(("dispatch", slot))
    if case.dispatch != 0 and mutation != "dispatch_answer_ignored":
        return ("fatal", (LINE_DISPATCH, (LOG_GLOBAL, ASSERT_RETURN, LINE_DISPATCH)), trace, None)
    dens_at = DENS_OFF + (1 if mutation == "param_offset_wrong" else 0)
    param = block[dens_at + index]
    if param >= (0x100 if mutation == "param_bound_wrong" else PARAM_BOUND):
        return ("fatal", (LINE_PARAM, (LOG_GLOBAL, ASSERT_RETURN, LINE_PARAM)), trace, None)
    words = (param, ident, 0 if mutation == "tail_density_wrong" else 100)
    if mutation == "tail_words_swapped":
        words = (words[1], words[0], words[2])
    trace.append(("populate", fn, case.ecx, case.edx) + words)
    return ("ok", 0x77 if mutation == "return_wrong" else POPULATE_ANSWER, trace, (low, high))


MUTATIONS = (
    "gate_inverted",          # the room gate's 0 answer taken as a pass
    "seed_not_stepped",       # the pair left as it came in, the roll from the old low
    "seed_words_swapped",     # the halves stored the other way round
    "magic_wrong",            # the multiplier off by one
    "div_magic_wrong",        # the roll taken without the divide magic
    "roll_not_modulo",        # the raw low word instead of the remainder
    "divisor_wrong",          # the remainder taken modulo 101
    "compare_before_add",     # the roll tested against the previous total
    "compare_not_strict",     # the walk runs past the first entry over the total
    "walk_bound_wrong",       # the walk stops after seven entries
    "null_entry_ignored",     # a null id no longer ends the run
    "prob_offset_wrong",      # the weights read one byte late
    "no_hit_forced",          # the walk runs to the end whatever the roll
    "objects_row_arg_wrong",  # the accumulator passed instead of the id
    "fn_offset_wrong",        # the PopulateFn byte read one later
    "fn_bound_wrong",         # the byte accepted up to 0xff
    "table_null_ignored",     # a null slot taken as callable
    "dispatch_answer_ignored",  # a non-zero answer no longer aborts
    "param_offset_wrong",     # the density read one byte late
    "param_bound_wrong",      # the density accepted up to 0xff
    "tail_words_swapped",     # the density and the id exchanged
    "tail_density_wrong",     # the third stack word 0 instead of 100
    "return_wrong",           # the tail call's answer replaced
)


class Case:
    """One run: the register inputs, the row, the seed pair and the table shape."""

    __slots__ = ("ecx", "edx", "arg", "gate", "row", "seed", "fn", "dispatch",
                 "null_slot", "slots", "seed_ptr")

    def __init__(self, ecx, edx, arg, gate, row, seed, fn, dispatch, null_slot):
        self.ecx, self.edx, self.arg, self.gate = ecx, edx, arg, gate
        self.row, self.seed, self.fn, self.dispatch = row, tuple(seed), fn, dispatch
        self.null_slot = null_slot
        self.slots = [0] * SLOTS
        self.seed_ptr = 0


def fixed_cases():
    """Shapes that reach a different branch or land on a bound."""
    early = [(5, 30, 30), (6, 70, 48), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0)]
    bounds = [(3, 25, 0), (28, 50, 128), (0, 25, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0)]
    full = [(139, 33, 1), (140, 33, 2), (144, 34, 3), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0)]
    gap = [(9, 40, 7), (0, 0, 0), (7, 60, 9), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0), (0, 0, 0)]
    deep = [(1, 10, 4), (2, 20, 5), (3, 30, 6), (4, 20, 7), (5, 10, 8), (6, 5, 9), (7, 4, 10), (8, 1, 11)]
    return [
        Case(0x1111, 0x2222, 3, 1, early, (7, 666), 1, 0, None),       # a hit on the second entry
        Case(0x1111, 0x2222, 3, 0, early, (7, 666), 1, 0, None),       # the room gate closed
        Case(0x1111, 0x2222, 3, 1, None, (7, 666), 1, 0, None),        # no row
        Case(0x1111, 0x2222, 3, 1, full, (0, 0), 9, 0, None),          # the walk runs to the end
        Case(0x1111, 0x2222, 3, 1, gap, (1, 1), 2, 0, None),           # a null id mid walk
        Case(0x1111, 0x2222, 3, 1, early, (0xFFFFFFFF, 0xFFFFFFFF), 1, 0, None),   # the wrap seed
        Case(0x1111, 0x2222, 3, 1, bounds, (0x1234, 0), 0xA, 0, None),  # the PopulateFn byte past 10
        Case(0x1111, 0x2222, 3, 1, bounds, (0x1234, 0), 4, 0, 4),      # a null table slot
        Case(0x1111, 0x2222, 3, 1, bounds, (0x1234, 0), 4, 1, None),   # the dispatch answers non-zero
        Case(0x1111, 0x2222, 3, 1, bounds, (0x1234, 0), 4, 0, None),   # the density byte past 0x80
        Case(0x1111, 0x2222, 3, 1, deep, (5, 6), 3, 0, None),          # eight non-null entries, a hit at the end
        Case(0, 0, 0, 1, [(1, 100, 127)] + [(0, 0, 0)] * 7, (1 << 31, 1), 0, 0, None),   # the first entry hits
        Case(0x4242, 0x5353, 3, 1, [(9, 1, 3), (8, 1, 4), (7, 1, 5), (6, 1, 6),
                                    (5, 1, 7), (4, 1, 8), (3, 1, 9), (2, 1, 10)],
             (11, 202), 5, 0, None),               # the roll sits past the whole row
    ]


def random_cases(rng, n):
    out = []
    while len(out) < n:
        gate = rng.choice((0, 1))
        row = None if rng.random() < 0.15 else [
            (rng.choice((0, rng.randint(1, 400))), rng.randint(0, 100), rng.randint(0, 255))
            for _ in range(ENTRIES)
        ]
        if row is not None and rng.random() < 0.6:      # a run that stops early, like the shipped rows
            for k in range(rng.randint(1, ENTRIES), ENTRIES):
                row[k] = (0, 0, 0)
        out.append(Case(rng.getrandbits(32), rng.getrandbits(32), rng.randint(0, 200), gate, row,
                        (rng.getrandbits(32), rng.getrandbits(32)), rng.randint(0, 12),
                        rng.choice((0, 0, 0, 1)), rng.choice((None, None, None, 0, 9))))
    return out


class Rig:
    """The globals, the stub slots and the per-case blocks."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.gate_answer = 1
        self.dispatch = 0
        self.seed_ptr = 0
        self.row_ptr = 0
        self.object_ptr = 0
        machine.mu.mem_write(POPULATE_TABLE, bytes(4 * SLOTS))
        self.slot_addrs = []
        for index in range(SLOTS):
            slot = emu.STUB + 16 * (len(machine.slots) + 1)
            machine.slots[slot] = (f"populate_{index}", self.on_populate(index))
            self.slot_addrs.append(slot)
        dispatch = emu.STUB + 16 * (len(machine.slots) + 1)

        def on_dispatch(current):                 # the slot pushed before the indirect call
            self.trace.append(("dispatch", current.arg(0)))
            return (self.dispatch, 1)

        machine.slots[dispatch] = ("dispatch", on_dispatch)
        machine.mu.mem_write(DISPATCH, dispatch.to_bytes(4, "little"))

        def on_gate(current):                     # FUN_0061a1f0: the room test
            self.trace.append(("room_gate", current.arg(0)))
            return self.gate_answer

        machine.hook(ROOM_GATE, on_gate, 1)

        def on_row(current):                      # FUN_006412f0: the objgroup row
            self.trace.append(("objgroup_row", current.arg(0)))
            return self.row_ptr

        machine.hook(OBJGROUP_ROW, on_row, 1)

        def on_seed(current):                     # FUN_00546fa0: the object seed pair
            self.trace.append(("seed_step", current.mu.reg_read(emu.UC_X86_REG_ECX),
                               current.mu.reg_read(emu.UC_X86_REG_EDX)))
            return self.seed_ptr

        machine.hook(SEED_STEP, on_seed, 0)

        def on_object(current):                   # FUN_00640e90: the objects.txt row
            self.trace.append(("objects_row", current.arg(0)))
            return self.object_ptr

        machine.hook(OBJECTS_ROW, on_object, 1)

        def on_assert(current):                   # FUN_00408090: the line, then a fixed address
            self.trace.append(("assert", current.arg(0)))
            return ASSERT_RETURN

        machine.hook(ASSERT_CALLER, on_assert, 0)  # cdecl: the caller cleans its word

        def on_diagnostic(current):               # FUN_00408A60: log file, address, line
            self.trace.append(("diagnostic", current.arg(0), current.arg(1), current.arg(2)))
            return 0

        machine.hook(DIAGNOSTIC, on_diagnostic, 3)

        def on_fatal(current):                    # FUN_00681E09(-1): game.exe exits here
            words = next((t[1:] for t in reversed(self.trace) if t[0] == "diagnostic"), None)
            line = next((t[1] for t in reversed(self.trace) if t[0] == "assert"), -1)
            raise Fatal(line, words)

        machine.hook(FATAL_EXIT, on_fatal, 1)

    def on_populate(self, index):
        def handler(current):
            self.trace.append(("populate", index,
                               current.mu.reg_read(emu.UC_X86_REG_ECX),
                               current.mu.reg_read(emu.UC_X86_REG_EDX),
                               current.arg(0), current.arg(1), current.arg(2)))
            return (POPULATE_ANSWER, 3)      # the callee pops its three words

        return handler

    def prepare(self, case):
        """Fresh blocks and table slots for one case."""
        self.trace = []
        self.gate_answer = case.gate
        self.dispatch = case.dispatch
        self.seed_ptr = self.machine.alloc(SEED_SIZE)
        self.machine.mu.mem_write(self.seed_ptr,
                                  case.seed[0].to_bytes(4, "little") + case.seed[1].to_bytes(4, "little"))
        case.seed_ptr = self.seed_ptr
        self.row_ptr = 0
        if case.row is not None:
            self.row_ptr = self.machine.alloc(ROW_SIZE)
            self.machine.mu.mem_write(self.row_ptr, bytes(row_bytes(case)))
        self.object_ptr = self.machine.alloc(OBJECT_SIZE)
        self.machine.mu.mem_write(self.object_ptr,
                                  bytes(object_byte(i, case.fn) for i in range(OBJECT_SIZE)))
        self.machine.mu.mem_write(self.object_ptr + FN_OFF, bytes([case.fn & 0xFF]))
        case.slots = [0 if case.null_slot == index else addr for index, addr in enumerate(self.slot_addrs)]
        for index, slot in enumerate(case.slots):
            self.machine.mu.mem_write(POPULATE_TABLE + 4 * index, slot.to_bytes(4, "little"))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    rng = random.Random(args.seed)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed) + random_cases(rng, args.count - len(fixed))

    def run_case(case):
        rig.prepare(case)
        try:
            eax = machine.call(ADDR, case.arg, ecx=case.ecx, edx=case.edx, limit=LIMIT)
        except Fatal as err:
            steps = [t for t in rig.trace if t[0] not in ("assert", "diagnostic")]
            return ("fatal", (err.line, err.words), steps, None)
        eip_after = machine.mu.reg_read(emu.UC_X86_REG_EIP)
        if eip_after != emu.RET_MAGIC:
            raise SystemExit(f"case arg={case.arg}: did not return (EIP {eip_after:#x})")
        seed = (machine.r32(rig.seed_ptr), machine.r32(rig.seed_ptr + 4))
        return ("ok", eax, rig.trace, seed)

    errors = []

    def report(number, case, why, mutation):
        note = f"case {number}: {why}"
        errors.append(note if mutation is None else f"{mutation}: {note}")

    def compare(number, case, got, want, mutation):
        if got[0] != want[0]:
            report(number, case, f"path: got {got[0]}, want {want[0]}", mutation)
            return
        if got[0] == "fatal":
            if got[1] != want[1]:
                report(number, case, f"abort: got {got[1]}, want {want[1]}", mutation)
                return
        elif got[1] != want[1]:
            report(number, case, f"eax: got {got[1]:#x}, want {want[1]:#x}", mutation)
            return
        if got[2] != want[2]:
            for step, (g, e) in enumerate(zip(got[2], want[2])):
                if g != e:
                    report(number, case, f"call {step}: got {g}, want {e}", mutation)
                    return
            report(number, case, f"call count: got {len(got[2])}, want {len(want[2])}", mutation)
            return
        if got[3] != want[3]:
            report(number, case, f"seed: got {tuple(f'{v:#x}' for v in got[3])}, "
                                 f"want {tuple(f'{v:#x}' for v in want[3])}", mutation)

    def check_all(mutation):
        for number, case in enumerate(cases):
            compare(number, case, run_case(case), model(case, mutation), mutation)

    base = len(errors)
    check_all(None)
    for note in errors[base:]:
        print(f"FAIL {note}")
    failed = len(errors) > base
    if not failed:
        print(f"ok: {len(cases)} cases for FUN_005528e0 (objgroup_roll_populate)")

    caught = 0
    missed = 0
    if args.mutation_check:
        for mutation in MUTATIONS:
            before = len(errors)
            check_all(mutation)
            if len(errors) > before:
                caught += 1
                print(f"caught FUN_005528e0.{mutation}: {errors[before]}")
            else:
                print(f"FAIL mutation {mutation} not caught")
                missed += 1
        print(f"ok: {caught} mutations caught for FUN_005528e0" if caught == len(MUTATIONS)
              else f"FAIL: {caught} of {len(MUTATIONS)} mutations caught")
    # The caught mutants put their notes in errors; only a baseline failure or a
    # missed mutant is a failure of this run.
    raise SystemExit(1 if failed or missed else 0)


if __name__ == "__main__":
    main()
