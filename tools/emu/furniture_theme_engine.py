# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00552200 (furniture_theme_engine) in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python furniture_theme_engine.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00552200

`FUN_00552200` (0x552200..0x5523b6) is the room-theme furniture engine both `FUN_005523c0`
(choice 0) and `FUN_005523e0` (choice 1) forward to. It takes the choice in EAX plus three stack
dwords (`ret 0xc`): the caller object, the unit the furniture is placed for, and a span record whose
four dwords at +0/+4/+8/+0xc bound the area.

The run, in disassembly order:

    cmp  esi,[0x731eb0] / jge        ; the choice is a signed index into the theme list
    mov  ecx,[ebp+8] / mov edx,[ebp+0xc] / call FUN_00546fa0   ; the seed object at [caller+0x10f0]
    mov  eax,[ecx] / mov edi,[ecx+4] / mul 0x6ac690c5          ; the seed steps once
    add  eax,edi / adc edx,ebx / mov [ecx],eax / mov [ecx+4],edx
    and  eax,1                       ; the new low bit is the parity
    lea  ecx,[esi+esi*1] / add eax,ecx / mov eax,[eax*4+0x731ea0]
    push eax / call FUN_00640e90     ; d2d_objects_row on DAT_0x731ea0[parity + choice*2]

The row's +0xd0 and +0xd4 are the margin along x and y. Parity 0 walks x from span[0] + margin_x in
steps of 2 * margin_x while the position stays below span[2] - margin_x + span[0], holding y at
span[1] + 1; parity 1 walks y from span[1] + margin_y in steps of 2 * margin_y while it stays below
span[3] - margin_y + span[1], holding x at span[0] + 1. The two walks hand `FUN_00550220` (the fits
check) different registers: the x walk passes ECX the unit and EDX the margin along y, the y walk
passes ECX the row and EDX the unit. Both pass EAX the span record, ESI a pointer to the two position
dwords, EDI the margin along x, and the two stack dwords the callee pops (`ret 8`). A 1 answer calls
`FUN_00555230` with ECX 2, EDX the table entry for this choice's half, and seven stack dwords
(position x, position y, the caller object, the unit, 1, 0, 0). A 1 answer with a null unit reaches
the internal error path with line 0xb12 on the x walk and 0xb25 on the y walk (`FUN_00408090`,
`FUN_00408a60` with 0x6cc837, then `FUN_00681e09(-1)`).

The function is void: `ret 0xc` over its three stack dwords and no answer of its own. The oracle
checks the call sequence, the seed object's two dwords afterwards, and the stack the epilogue leaves.

DAT_0x731ea0 holds 0x68..0x6b (objects.txt ids 104..107) and DAT_0x731eb0 holds 2, read from the PE
image's .data on 2026-12-13; the oracle presets them so the model and the run agree.

```sh
cd tools/emu
.venv/bin/python furniture_theme_engine.py --exe /path/to/game.exe --mutation-check
```
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

import unicorn.x86_const as U

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x552200
NAME = "furniture_theme_engine"
LIMIT = 200_000

K_MAG = 0x6AC690C5          # the seed multiplier loaded at 0x552229
TABLE = 0x731EA0            # four object ids
COUNT = 0x731EB0            # how many choices the theme list holds
TABLE_IDS = (0x68, 0x69, 0x6A, 0x6B)
COUNT_VALUE = 2

RNG_GETTER = 0x546FA0       # reads [caller + 0x10f0], plain ret
OBJECTS_ROW = 0x640E90      # stdcall (index)
FITS = 0x550220             # ret 8 over two dwords
MAKER = 0x555230            # seven stack dwords
LINE_HOOK = 0x408090
FILE_HOOK = 0x408A60
ABORT_HOOK = 0x681E09
ASSERT_FILE = 0x6CC837
ASSERT_LINE_X = 0xB12
ASSERT_LINE_Y = 0xB25
ASSERT_LINE_RESULT = 0x5A5A  # what the line helper hands back in this run
ABORT_ARG = 0xFFFFFFFF

ROW_MARGIN_X = 0xD0
ROW_MARGIN_Y = 0xD4
MAKER_KIND = 2
ROW_SIZE = 0x110            # room for the +0xd0/+0xd4 pair
SEED_SIZE = 8
SPAN_SIZE = 16

Case = namedtuple("Case", "choice caller unit span low high margins answers maker")

MUTATIONS = (
    "choice_test_unsigned",
    "gate_comparison_swapped",
    "seed_constant_wrong",
    "seed_high_dropped",
    "seed_carry_dropped",
    "seed_state_not_stored",
    "parity_from_the_old_seed",
    "index_drops_the_parity",
    "row_id_drops_the_parity",
    "objects_row_not_called",
    "row_margin_offsets_swapped",
    "walk_axis_swapped",
    "x_start_drops_the_margin",
    "y_start_drops_the_margin",
    "x_step_drops_the_margin",
    "y_step_drops_the_margin",
    "x_limit_ignores_the_origin",
    "y_limit_ignores_the_origin",
    "limit_test_inclusive",
    "first_spot_before_the_test",
    "fits_edx_is_the_other_margin",
    "loop_b_registers_swapped",
    "fits_pair_y_dropped",
    "fits_stack_dwords_dropped",
    "maker_never_called",
    "maker_called_on_zero",
    "maker_kind_wrong",
    "maker_table_index_fixed",
    "maker_position_words_swapped",
    "maker_unit_dropped",
    "assert_line_wrong",
    "assert_needs_no_unit",
)


def u32(value):
    return value & 0xFFFF_FFFF


def s32(value):
    value &= 0xFFFF_FFFF
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


class Rig:
    """One emulator per case; the four game callees and the three error helpers are hooks."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.span = self.machine.alloc(SPAN_SIZE)
        self.row = self.machine.alloc(ROW_SIZE)
        self.seed = self.machine.alloc(SEED_SIZE)
        self.calls = []
        self.case = None
        self.seen = 0
        machine = self.machine
        machine.hook(RNG_GETTER, self.on_seed_getter, 0)
        machine.hook(OBJECTS_ROW, self.on_objects_row, 1)
        machine.hook(FITS, self.on_fits, 2)
        machine.hook(MAKER, self.on_maker, 7)
        machine.hook(LINE_HOOK, self.on_line, 0)
        machine.hook(FILE_HOOK, self.on_file, 0)
        machine.hook(ABORT_HOOK, self.on_abort, 0)

    # -- hooks ----------------------------------------------------------
    def reg(self, name):
        return self.machine.mu.reg_read(getattr(U, "UC_X86_REG_" + name)) & 0xFFFF_FFFF

    def on_seed_getter(self, e):
        self.calls.append(("seed", self.reg("ECX"), self.reg("EDX")))   # a register pair, no stack words
        return self.seed

    def on_objects_row(self, e):
        self.calls.append(("row", e.arg(0)))
        return self.row

    def on_fits(self, e):
        pair = (e.r32(self.reg("ESI")), e.r32(self.reg("ESI") + 4))
        record = ("fits", self.reg("EAX"), self.reg("ECX"), self.reg("EDX"), self.reg("EDI"),
                  pair, (e.arg(0), e.arg(1)))
        answer = self.case.answers[min(self.seen, len(self.case.answers) - 1)]
        self.seen += 1
        self.calls.append(record + (answer,))
        return answer

    def on_maker(self, e):
        words = tuple(e.arg(i) for i in range(7))
        self.calls.append(("maker", self.reg("ECX"), self.reg("EDX"), words, self.case.maker))
        return self.case.maker

    def on_line(self, e):
        self.calls.append(("line", e.arg(0)))
        return ASSERT_LINE_RESULT

    def on_file(self, e):
        self.calls.append(("file", e.arg(0), e.arg(1)))
        return 0

    def on_abort(self, e):
        self.calls.append(("abort", e.arg(0)))
        e.w32(e.mu.reg_read(U.UC_X86_REG_ESP), emu.RET_MAGIC)     # the real call does not return
        return 0

    # -- run ------------------------------------------------------------
    def run(self, case):
        machine = self.machine
        self.case = case
        self.calls = []
        self.seen = 0
        machine.mu.mem_write(TABLE, b"".join(v.to_bytes(4, "little") for v in TABLE_IDS))
        machine.mu.mem_write(COUNT, COUNT_VALUE.to_bytes(4, "little"))
        machine.mu.mem_write(self.span, b"".join(u32(v).to_bytes(4, "little") for v in case.span))
        machine.mu.mem_write(self.row + ROW_MARGIN_X, u32(case.margins[0]).to_bytes(4, "little"))
        machine.mu.mem_write(self.row + ROW_MARGIN_Y, u32(case.margins[1]).to_bytes(4, "little"))
        machine.mu.mem_write(self.seed, u32(case.low).to_bytes(4, "little")
                             + u32(case.high).to_bytes(4, "little"))
        eax = machine.call(ADDR, case.caller, case.unit, self.span,
                           regs={"EAX": u32(case.choice)}, limit=LIMIT)
        return {"calls": tuple(self.calls), "eax": eax & 0xFFFF_FFFF,
                "seed": (machine.r32(self.seed), machine.r32(self.seed + 4)),
                "esp": machine.mu.reg_read(U.UC_X86_REG_ESP) & 0xFFFF_FFFF,
                "ebp": machine.mu.reg_read(U.UC_X86_REG_EBP) & 0xFFFF_FFFF}


def model(case, span_ptr, row_ptr, mutation=None):
    """What the disassembly does, call by call, against the same numbers the run sees."""
    calls = []
    seed = (case.low, case.high)
    gated = s32(case.choice) >= COUNT_VALUE
    if mutation == "choice_test_unsigned":
        gated = u32(case.choice) >= COUNT_VALUE
    elif mutation == "gate_comparison_swapped":
        gated = COUNT_VALUE >= s32(case.choice)
    if gated:
        return calls, seed

    calls.append(("seed", case.caller, case.unit))
    constant = (K_MAG ^ 1) if mutation == "seed_constant_wrong" else K_MAG
    product = case.low * constant
    if mutation == "seed_high_dropped":
        low, high = u32(product), u32(product >> 32)
    else:
        sum_low = (product & 0xFFFF_FFFF) + case.high   # add eax,edi then adc edx,ebx
        low = u32(sum_low)
        carry = 1 if sum_low > 0xFFFF_FFFF else 0
        high = u32((product >> 32) if mutation == "seed_carry_dropped" else (product >> 32) + carry)
    if mutation != "seed_state_not_stored":
        seed = (low, high)

    parity = (case.low & 1) if mutation == "parity_from_the_old_seed" else (low & 1)
    axis = (1 - parity) if mutation == "walk_axis_swapped" else parity
    index = u32(2 * case.choice) if mutation == "index_drops_the_parity" else u32(parity + 2 * case.choice)
    row_word = TABLE_IDS[u32(2 * case.choice)] if mutation == "row_id_drops_the_parity" else TABLE_IDS[index]
    if mutation != "objects_row_not_called":
        calls.append(("row", row_word))

    margin_x, margin_y = case.margins
    if mutation == "row_margin_offsets_swapped":
        margin_x, margin_y = margin_y, margin_x
    x0, y0, x1, y1 = case.span
    if axis == 0:
        x, y = u32(x0 + margin_x), u32(y0 + 1)
        limit, step = u32(x1 - margin_x + x0), 2 * margin_x
        if mutation == "x_start_drops_the_margin":
            x = x0
        if mutation == "x_step_drops_the_margin":
            step = 2
        if mutation == "x_limit_ignores_the_origin":
            limit = u32(x1 - margin_x)
    else:
        x, y = u32(x0 + 1), u32(y0 + margin_y)
        limit, step = u32(y1 - margin_y + y0), 2 * margin_y
        if mutation == "y_start_drops_the_margin":
            y = y0
        if mutation == "y_step_drops_the_margin":
            step = 2
        if mutation == "y_limit_ignores_the_origin":
            limit = u32(y1 - margin_y)

    def keep(value):
        return value <= limit if mutation == "limit_test_inclusive" else value < limit

    def answers_at(count):
        return case.answers[min(count, len(case.answers) - 1)]

    seen = 0
    if seen > 4096:
        raise SystemExit("model: the walk does not end")
    if keep(x if axis == 0 else y) or mutation == "first_spot_before_the_test":
        while True:
            answer = answers_at(seen)
            seen += 1
            if axis == 0:
                calls.append(("fits", span_ptr, case.unit, margin_y, margin_x, (x, y),
                              (case.unit, margin_y), answer))
            else:
                calls.append(("fits", span_ptr, row_ptr, case.unit, margin_x, (x, y),
                              (case.unit, margin_y), answer))
            if mutation == "loop_b_registers_swapped" and axis == 1:
                calls[-1] = ("fits", span_ptr, case.unit, row_ptr, margin_x, (x, y),
                             (case.unit, margin_y), answer)
            if mutation == "fits_edx_is_the_other_margin" and axis == 0:
                calls[-1] = ("fits", span_ptr, case.unit, margin_x, margin_x, (x, y),
                             (case.unit, margin_y), answer)
            if mutation == "fits_pair_y_dropped":
                calls[-1] = calls[-1][:5] + ((x, 0),) + calls[-1][6:]
            if mutation == "fits_stack_dwords_dropped":
                calls[-1] = calls[-1][:6] + ((0, 0),) + calls[-1][7:]
            if answer == 1 or mutation == "maker_called_on_zero":
                if case.unit == 0:
                    line = ASSERT_LINE_X if axis == 0 else ASSERT_LINE_Y
                    if mutation == "assert_line_wrong":
                        line = ASSERT_LINE_Y if axis == 0 else ASSERT_LINE_X
                    if mutation != "assert_needs_no_unit":
                        calls.append(("line", line))
                        calls.append(("file", ASSERT_FILE, ASSERT_LINE_RESULT))
                        calls.append(("abort", ABORT_ARG))
                        return calls, seed
                words = (x, y, case.caller, case.unit, 1, 0, 0)
                if mutation == "maker_position_words_swapped":
                    words = (y, x) + words[2:]
                if mutation == "maker_unit_dropped":
                    words = words[:3] + (0,) + words[4:]
                kind = 1 if mutation == "maker_kind_wrong" else MAKER_KIND
                word = TABLE_IDS[0] if mutation == "maker_table_index_fixed" else \
                    (TABLE_IDS[u32(2 * case.choice)] if axis == 0 else TABLE_IDS[index])
                if mutation != "maker_never_called":
                    calls.append(("maker", kind, word, words, case.maker))
            if axis == 0:
                x = u32(x + step)
            else:
                y = u32(y + step)
            seen_at_end = seen
            if seen_at_end > 4096:
                raise SystemExit("model: the walk does not end")
            if not keep(x if axis == 0 else y):
                break
    return calls, seed


def fixed_cases():
    """One case per shape the disassembly branches on."""
    span = (0, 0, 20, 20)
    return (
        # both parities on both choices, so both halves of the table are covered
        Case(0, 0x1000, 0x2000, span, 4, 0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, span, 4, 1, (2, 2), (1,), 0x77),
        Case(1, 0x1000, 0x2000, span, 4, 0, (2, 2), (0,), 0x77),
        Case(1, 0x1000, 0x2000, span, 4, 1, (2, 2), (1,), 0x77),
        # the signed gate: a choice at the count returns, the top bit runs the body
        Case(2, 0x1000, 0x2000, span, 4, 0, (2, 2), (1,), 0x77),
        Case(0x8000_0000, 0x1000, 0x2000, span, 4, 1, (2, 2), (1,), 0x77),
        # no spot at all: the walk starts on its limit
        Case(0, 0x1000, 0x2000, (0, 0, 4, 20), 4, 0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, (30, 30, 4, 4), 4, 1, (2, 2), (1,), 0x77),
        # exactly one spot on each walk, and one that lands on the limit
        Case(0, 0x1000, 0x2000, (0, 0, 5, 20), 4, 0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, (0, 0, 20, 5), 4, 1, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, (0, 0, 8, 20), 4, 0, (2, 2), (1,), 0x77),
        # a spot the fits check refuses, then one it accepts
        Case(0, 0x1000, 0x2000, span, 4, 0, (2, 2), (0, 1, 0), 0x77),
        Case(0, 0x1000, 0x2000, span, 4, 1, (2, 2), (0, 0, 1), 0x77),
        # the null unit: the internal error path, on each walk
        Case(0, 0x1000, 0, span, 4, 0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0, span, 4, 1, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0, span, 4, 1, (2, 2), (0,), 0x77),
        # a nonzero origin, so a limit that drops it changes the walk
        Case(0, 0x1000, 0x2000, (4, 0, 20, 20), 4, 0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, (0, 4, 20, 20), 4, 1, (2, 2), (1,), 0x77),
        # margins that differ, and a caller object of zero
        Case(0, 0, 0x2000, span, 4, 0, (1, 5), (1,), 0x77),
        Case(1, 0, 0x2000, span, 4, 1, (5, 1), (1,), 0x77),
        # a wide seed whose high dword carries into the low word
        Case(0, 0x1000, 0x2000, span, 0xFFFF_FFF0, 0xFFFF_FFF0, (2, 2), (1,), 0x77),
        Case(0, 0x1000, 0x2000, (0, 0, 40, 40), 0x1234_5678, 0x9ABC_DEF0, (3, 3), (1, 0, 1), 0x11),
        Case(1, 0x1000, 0x2000, (0, 0, 40, 40), 0x1234_5678, 0x9ABC_DEF0, (3, 3), (1, 0, 1), 0x11),
    )


def random_case(rng):
    margin_x = rng.randint(1, 5)
    margin_y = rng.randint(1, 5)
    x0 = rng.randint(0, 16)
    y0 = rng.randint(0, 16)
    width = 2 * margin_x + rng.randint(0, 24)
    height = 2 * margin_y + rng.randint(0, 24)
    unit = 0 if rng.random() < 0.15 else rng.choice([0x2000, 0x3000, 0x4000])
    answers = tuple(rng.choice([0, 1, 1, 2]) for _ in range(rng.randint(1, 4)))
    return Case(rng.randint(0, 3), rng.getrandbits(32) & ~0xF, unit,
                (x0, y0, x0 + width, y0 + height),
                rng.getrandbits(32), rng.getrandbits(32), (margin_x, margin_y),
                answers, rng.getrandbits(32))


def sweep(count, seed):
    rng = random.Random(seed)
    fixed = fixed_cases()
    return tuple(fixed) + tuple(random_case(rng) for _ in range(max(0, count - len(fixed))))


def describe(case):
    return (f"choice={case.choice:#x} unit={case.unit:#x} span={tuple(case.span)} "
            f"seed=({case.low:#x},{case.high:#x}) margins={tuple(case.margins)} answers={case.answers}")


def check(exe, cases_to_run, mutation=None):
    """One emulator per case; report the first difference found."""
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    for number, case in enumerate(cases_to_run):
        rig = Rig(exe)
        got = rig.run(case)
        want_calls, want_seed = model(case, rig.span, rig.row, mutation)
        problems = []
        if got["calls"] != want_calls:
            for index in range(max(len(got["calls"]), len(want_calls))):
                left = got["calls"][index] if index < len(got["calls"]) else None
                right = want_calls[index] if index < len(want_calls) else None
                if left != right:
                    problems.append(f"call {index}: got={left!r} want={right!r}")
                    break
        if got["seed"] != want_seed:
            problems.append(f"seed: got=({got['seed'][0]:#x},{got['seed'][1]:#x}) "
                            f"want=({want_seed[0]:#x},{want_seed[1]:#x})")
        stopped_early = got["calls"][-1:] == (("abort", ABORT_ARG),)
        if not stopped_early and got["esp"] != entry_sp:           # ret 0xc over the three dwords
            problems.append(f"esp={got['esp']:#x} want={entry_sp:#x}")
        if not stopped_early and got["ebp"] != 0:                  # pop ebp restores the caller's
            problems.append(f"ebp={got['ebp']:#x} want the caller's (0 here)")
        if problems:
            return f"case {number} ({describe(case)}): " + "; ".join(problems[:2])
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    fixed = fixed_cases()
    difference = check(exe, sweep(args.count, args.seed))
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(sweep(args.count, args.seed))} cases of FUN_{ADDR:08x} ({NAME})")

    if args.mutation_check:
        random_only = []
        for mutation in MUTATIONS:
            caught = check(exe, fixed, mutation)
            if caught:
                print(f"caught {mutation}: {caught[:110]}")
                continue
            caught = check(exe, sweep(args.count, args.seed), mutation)
            if caught:
                random_only.append(mutation)
                print(f"caught {mutation} (random cases only): {caught[:110]}")
                continue
            raise SystemExit(f"FAIL mutation {mutation} is not caught on any case")
        if random_only:
            raise SystemExit(f"FAIL caught only by random cases: {', '.join(random_only)}")
        print(f"mutations ok: {len(MUTATIONS)} caught, each by a fixed case")


if __name__ == "__main__":
    main()
