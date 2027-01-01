# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_004e4ce0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python itemstat_desc_pair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004e4ce0

`FUN_004e4ce0` (0x4e4ce0..0x4e4d7e, 158 bytes, `RET 0x18`, six stack words),
the item-stat description walker (`itemstat_desc_pair`):

    PUSH EBP ; MOV EBP,ESP
    MOV EAX,[EBP+0x18]                              ; EAX = arg4, a row block
    CMP word [EAX+0x3e],0 ; JNZ cont ; XOR EAX,EAX
    POP EBP ; RET 0x18                              ; zero tag word: 0
    cont: MOV EAX,[0x744304]                        ; P: the data-tables block
          PUSH EBX ; PUSH ESI
          MOV ESI,[EAX+0xbd4] ; SUB ESI,1           ; i = ItemStatCost row count - 1
          PUSH EDI
          JS one                                    ; count <= 0 (i negative): 1
          MOV EBX,ESI ; IMUL EBX,EBX,0x144          ; byte offset of row i
    top: CMP ESI,[EAX+0xbd4] ; JGE zero             ; loop head: i >= count now: 0
          MOV EDI,[EAX+0xbcc] ; ADD EDI,EBX ; JZ zero ; row pointer is null: 0
          MOV ECX,[EBP+0x18] ; MOV DX,[ECX+0x3e]
          CMP DX,[EDI+0x3e] ; JNZ next              ; tag word differs: next row
          MOV EDX,[EBP+0xc]                         ; arg1: the stat source unit
          MOV ECX,[EBP+0x1c]                        ; arg5: the flag output
          XOR EAX,EAX ; CMP ESI,[EBP+0x10] ; SETZ AL ; PUSH 0 ; PUSH ESI ; PUSH EDX
          MOV [ECX],EAX                             ; flag = (i == arg2)
          CALL 0x625d00                             ; stat getter: (arg1, i, 0), RET 0xc
          MOV ECX,[EBP+0x8]                         ; arg0
          PUSH ESI ; PUSH ECX
          CALL 0x4e4c50                             ; itemstat_desc_value: EAX = the stat
          CMP [EBP+0x14],EAX ; JNZ zero             ;            result, EDI = the row
          MOV EAX,[0x744304]                        ; equal: reload P (calls clobber it)
    next: SUB ESI,1 ; SUB EBX,0x144 ; TEST ESI,ESI ; JGE top
    one:  POP EDI ; POP ESI ; MOV EAX,1 ; POP EBX ; POP EBP ; RET 0x18
    zero: POP EDI ; POP ESI ; XOR EAX,EAX ; POP EBX ; POP EBP ; RET 0x18

So the walk goes from the last ItemStatCost row (the table at `[P+0xbcc]`,
stride 0x144, count `[P+0xbd4]`) down to row 0, looking for rows whose tag
word at +0x3e equals arg4's tag word (arg4 nonzero-tagged, else the answer
is 0 up front). On each hit it stores `(i == arg2)` into the dword at arg5,
pulls the stat through the getter thunk at 0x625d00 (`unit_stat` of arg1 at
row id i, layer 0), scales it through `itemstat_desc_value` (0x4e4c50, RET
8: EAX the stat result, EDI the row, stack words arg0 and i) and answers 0
at once when the scaled result differs from arg3. An equal result keeps the
scan going, so 1 is the answer when no tagged row's scaled value differs
(arg3 reads as the value each tagged row must carry); a row count that
shrinks under a hook makes the loop-head `i >= count` check answer 0; the
walk finishing answers 1, a null row pointer answers 0, and a count of
INT_MIN trips the loop-head check before any row is read (i = INT_MAX >=
INT_MIN).

XrefsTo 0x4e4ce0 on 2026-12-16 lists one call: FUN_004e4d80 at 0x4e4de8.
That caller bounds-checks its own index against the same count, resolves the
row pointer, runs one `itemstat_desc_value` first, and passes: arg0 and
arg1 its own first two words, arg2 the index, arg3 that first scaled result,
arg4 the row block, arg5 a stack slot it preloads with 1 (0x4e4de1).

Oracle plan: point 0x744304 at a fake block with a chosen count and row
base, allocate the rows with chosen tag words, and hook both callees
(0x625d00 with three stack words, 0x4e4c50 with two) recording what they
receive and answering per case; one hook may shrink the count word under the
walk. Observables: EAX, the dword at arg5 (planted with a sentinel) and the
ordered call list. `--mutation-check` plants one defect at a time in the
model.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDI

FUNC = 0x4E4CE0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000
INT_MIN = -2 ** 31

STAT_GET = 0x625D00            # stat getter thunk: (unit, id, layer), RET 0xc
DESC_VALUE = 0x4E4C50          # itemstat_desc_value: EAX value, EDI row, RET 8
GLOBAL = 0x744304              # the data-tables block pointer
ROWS_PTR = 0xBCC               # row base inside the block
COUNT_OFF = 0xBD4              # row count (signed dword) inside the block
ROW_STRIDE = 0x144             # bytes per ItemStatCost row
TAG_OFF = 0x3E                 # the tag word compared on rows and on arg4
SENTINEL = 0xDEADBEEF          # the flag dword's planted pre-run content

TAG = 0x2A                     # a tag value the fixed cases match on
OTHER = 0x77                   # a tag value the fixed cases keep away


def s32(value):
    """A dword as the signed comparisons read it."""
    value &= MASK
    return value - (1 << 32) if value & 0x80000000 else value


def model(case, mutation=None):
    """What the disassembly says the case answers: (eax, flag, calls).

    case = (count, rows_zero, row_words, target, arg2, arg3, stat_map,
            desc_map, shrink); the calls list holds ("stat", unit token, id,
            layer) and ("desc", stat result, row index, unit token, id).
    """
    count, rows_zero, row_words, target, arg2, arg3, stat_map, desc_map, shrink = case
    flag = SENTINEL
    calls = []
    if mutation != "word_zero_check_off" and (target & 0xFFFF) == 0:
        return (0, flag, calls)
    n = s32(count)
    i = s32((n - 1) & MASK)
    if i < 0:
        return (1, flag, calls)
    if mutation == "loop_head_gate_off" and n == INT_MIN:
        return (1, flag, calls)          # the bent walk would run off the table
    if i >= n and mutation != "loop_head_gate_off":
        return (0, flag, calls)          # INT_MIN count: the loop head trips first
    current = n
    order = range(n - 1, -1, -1)
    if mutation == "loop_ascending":
        order = range(0, n)
    for i in order:
        gate_against = n if mutation == "count_reread_off" else current
        if mutation != "loop_head_gate_off" and i >= gate_against:
            return (0, flag, calls)
        if rows_zero and i == 0 and mutation != "null_row_guard_off":
            return (0, flag, calls)      # the row pointer wrapped to null
        word = row_words[i] if i < len(row_words) else 0   # rows past the list stay zeroed
        if mutation == "target_word_ignored" or (word & 0xFFFF) == (target & 0xFFFF):
            hit = 1 if i == (arg2 & MASK) else 0
            if mutation == "flag_always_one":
                flag = 1
            elif mutation == "flag_sticky" and flag == 1:
                pass
            else:
                flag = hit
            value = stat_map.get(i, 0)
            calls.append(("stat", "A" if mutation == "stat_unit_arg0" else "S",
                          i, 1 if mutation == "stat_layer_one" else 0))
            scaled = desc_map.get(i, 0)
            calls.append(("desc", value, i, "A", i))
            if (scaled & MASK) != (arg3 & MASK):
                if mutation == "desc_mismatch_continue":
                    pass                   # the bent walk keeps scanning
                else:
                    return (0, flag, calls)
            elif shrink is not None and mutation != "count_reread_off":
                current = shrink           # the desc hook wrote a smaller count
    return (1, flag, calls)


class Rig:
    """One emulator with the stat getter and itemstat_desc_value hooked;
    each case builds a fake data-tables block and calls FUN_004e4ce0."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.machine.hook(STAT_GET, self.on_stat, 3)
        self.machine.hook(DESC_VALUE, self.on_desc, 2)
        self.calls = []
        self.case = None

    def token(self, pointer):
        if pointer == self.stat_unit:
            return "S"
        if pointer == self.arg0_buf:
            return "A"
        return format(pointer, "#x")

    def on_stat(self, e):
        unit, stat_id, layer = e.arg(0), s32(e.arg(1)), e.arg(2)
        self.calls.append(("stat", self.token(unit), stat_id, layer))
        return self.case[6].get(stat_id, 0)

    def on_desc(self, e):
        value = e.mu.reg_read(UC_X86_REG_EAX)
        row = e.mu.reg_read(UC_X86_REG_EDI)
        first, stat_id = e.arg(0), s32(e.arg(1))
        row_index = (row - self.rows_base) // ROW_STRIDE if self.rows_base else None
        self.calls.append(("desc", value, row_index, self.token(first), stat_id))
        if self.case[8] is not None:
            self.machine.w32(self.page + COUNT_OFF, self.case[8] & MASK)
        return self.case[7].get(stat_id, 0)

    def run(self, case):
        """(count, rows_zero, row_words, target, arg2, arg3, stat_map,
        desc_map, shrink): build the world, call, and read the observables."""
        count, rows_zero, row_words, target, arg2, arg3, _, _, _ = case
        m = self.machine
        self.calls = []
        self.case = case
        self.page = m.alloc(0x1000)
        if rows_zero or s32(count) <= 0:
            self.rows_base = 0           # the walk must not read any row here
        else:
            self.rows_base = m.alloc(ROW_STRIDE * count + 0x40)
            for i, word in enumerate(row_words):
                self.mu.mem_write(self.rows_base + i * ROW_STRIDE + TAG_OFF,
                                  struct.pack("<H", word & 0xFFFF))
        m.w32(self.page + ROWS_PTR, self.rows_base)
        m.w32(self.page + COUNT_OFF, count & MASK)
        m.w32(GLOBAL, self.page)
        self.arg0_buf = m.alloc(0x40)
        self.stat_unit = m.alloc(0x40)
        ref_row = m.alloc(0x60)
        self.mu.mem_write(ref_row + TAG_OFF, struct.pack("<H", target & 0xFFFF))
        flag_at = m.alloc(0x20)
        for off in range(0, 0x20, 4):
            m.w32(flag_at + off, SENTINEL)
        answer = m.call(FUNC, self.arg0_buf, self.stat_unit, arg2, arg3,
                        ref_row, flag_at, limit=LIMIT) & MASK
        return {"eax": answer, "flag": m.r32(flag_at), "calls": list(self.calls)}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


MUTATIONS = (
    "word_zero_check_off",
    "empty_count_zero",
    "null_row_guard_off",
    "loop_head_gate_off",
    "desc_mismatch_continue",
    "flag_always_one",
    "loop_ascending",
    "flag_sticky",
    "stat_layer_one",
    "stat_unit_arg0",
    "target_word_ignored",
    "count_reread_off",
)


def fixed_cases():
    """The twelve hand-picked cases: the zero tag, an empty table, the
    INT_MIN count that trips the loop head, a null row base, a walk with no
    match, the equal-hit shapes, the differing hit that answers 0 at once,
    the count shrinking under a hook, the multi-hit overwrite and the flag
    landing on the index arg2 names."""
    return [
        (2, False, [OTHER, OTHER], 0, 0, 5, {}, {}, None),
        (0, False, [], TAG, 0, 5, {}, {}, None),
        (INT_MIN & MASK, False, [], TAG, 0, 5, {}, {}, None),
        (1, True, [OTHER], TAG, 0, 5, {}, {}, None),
        (2, False, [0, OTHER], TAG, 1, 5, {}, {}, None),
        (1, False, [TAG], TAG, 0, 777, {0: 42}, {0: 777}, None),
        (2, False, [OTHER, TAG], TAG, 1, 999, {1: 7}, {1: 999}, None),
        (2, False, [TAG, OTHER], TAG, 5, 12345, {0: 9}, {0: 4321}, None),
        (3, False, [TAG, OTHER, TAG], TAG, 2, 12345,
         {2: 1, 1: 2, 0: 3}, {2: 12345, 1: 0, 0: 0}, 1),
        (3, False, [TAG, TAG, TAG], TAG, 0, 777,
         {2: 1, 1: 2, 0: 3}, {2: 777, 1: 777, 0: 777}, None),
        (2, False, [TAG, 0], TAG, 1, 55, {0: 8}, {0: 55}, None),
        (2, False, [TAG, TAG], TAG, 1, 99, {1: 4, 0: 6}, {1: 99, 0: 99}, None),
    ]


def random_case(rng):
    count = rng.choice([rng.randint(1, 6), rng.randint(1, 6), 0,
                        -rng.randint(1, 3), INT_MIN & MASK])
    if 1 <= s32(count) <= 6:
        words = [rng.choice([TAG, OTHER, 0, rng.randint(0, 0xFFFF)])
                 for _ in range(count)]
    else:
        words = [OTHER]                  # unused; kept for the null-base bend
    rows_zero = count == 1 and rng.random() < 0.15
    target = rng.choice([TAG, OTHER, 0, rng.randint(0, 0xFFFF)])
    arg2 = rng.choice([rng.randint(-2, count + 1) if count >= 1 else
                       rng.randint(-2, 2), 0, -1])
    arg3 = rng.choice([5, 777, rng.randint(0, 1000)])
    n = s32(count)
    stat_map = {i: rng.randint(0, 50) for i in range(max(n, 0))}
    desc_map = {i: rng.choice([0, 4321, arg3]) for i in range(max(n, 0))}
    shrink = rng.choice([None, None, None, rng.randint(0, n)]) \
        if n >= 1 else None
    return (count, rows_zero, words, target, arg2, arg3, stat_map, desc_map,
            shrink)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        bent = None if mutation == "empty_count_zero" else mutation
        answer, flag, calls = model(case, bent)
        want = {"eax": answer, "flag": flag, "calls": calls}
        if mutation == "empty_count_zero" and s32(case[0]) <= 0 and \
                (case[3] & 0xFFFF) != 0:
            want["eax"] = 0
        for key in ("eax", "flag", "calls"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} itemstat_desc_pair")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()