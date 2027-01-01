# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065c270 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python inventory_box_rect.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065c270

`FUN_0065c270` (`inventory_box_rect`, 0x65c270..0x65c2f0, 131 bytes,
`RET 0x10`, the callee cleaning its four stack words):

    PUSH EBP ; MOV EBP,ESP
    MOV EAX,[EBP + 0xc]                 ; arg 2
    MOV ECX,[0x0096d4f4]                ; the rectangle table
    SHL EAX,0x4 ; ADD EAX,[EBP + 0x8]   ; the row: arg 1 + arg 2 × 16
    TEST ECX,ECX ; JNZ row
      PUSH 0x7f ; CALL 0x00408090       ; assert_caller_address (cdecl)
      PUSH EAX ; PUSH 0x6cc837 ; CALL 0x00408a60   ; the fatal report (cdecl)
      ADD ESP,0xc ; PUSH -0x1 ; CALL 0x00681e09    ; the exit, does not return
    row: CMP EAX,[0x0096d4f0] ; JA bad  ; the row limit, unsigned
      IMUL EAX,EAX,0xf0 ; ADD EAX,ECX ; JNZ rect
    bad: PUSH 0xa3 ; JMP 0x0065c288                 ; row past the limit or a
                                                     ; zero row pointer: back
                                                     ; into the trio with the
                                                     ; pushed line
    rect: MOV ECX,[EBP + 0x14]        ; box n
    LEA ECX,[ECX + ECX*4 + 0xa]       ; n × 5 + 10
    LEA EAX,[EAX + ECX*0x4]           ; +(n × 5 + 10) × 4
    TEST EAX,EAX ; JNZ copy
      PUSH 0xa5 ; JMP 0x0065c288                   ; the box rectangle is null
    copy: five MOV pairs copy the dwords at the rectangle to [EBP + 0x10] (the
    output), the last one through EAX, so the answer is that fifth dword;
    POP EBP ; RET 0x10

So the row is `arg 1 + arg 2 × 16` in wrapping 32-bit arithmetic, the table is
`DAT_0096d4f4` (written by `d2d_inventory_txt_load` at 0x65b660, freed by
`d2d_inventory_free`, XrefsTo 2026-12-16) and the row limit is `DAT_0096d4f0`
(0x65c2a2 compares unsigned: `JA` to the 0xa3 assert, which the zero row
pointer lands on too). The box rectangle sits at row × 0xf0 + (n × 5 + 10) × 4
from the table; a null result takes the 0xa5 assert. The five dwords are copied
to the output word list and the fifth comes back. XrefsTo 0x65c270 on
2026-12-16 lists 20 calls, which sit in `FUN_004835b0`
(0x483631..0x4837d6), and that
pushes (the page, a word at 0x7a5218, a static rectangle at 0x7bcc94.. and the
box index 0..).

The three helpers are hooked (`machine.hook`, 0 stack words: cdecl, the frame
cleans them). The assert hook records the line and answers 0, which becomes the
fatal report's second argument; the fatal hook records the report string and
that answer; the exit hook records -1 and raises a private exception so the case
ends where the real one does not return.

The observables of a case are the return (or the fatal trio's records), the
0x28-byte output region (0x14 copied plus a 0x14-byte tail the function must
not touch, pre-filled with a pattern) and whether it returned. The table is a
pattern the model rebuilds from the case seed, so any row, box or stride
difference shows in the copied dwords. The fixed cases put the row at zero, at
the limit and one past it, with a null table, a zero row pointer (the wrap
`0xf0 + 0xffffff10`), a null box rectangle (`0x10 + 0xfffffff0`), an arg-1 wrap
and an arg-2 shift wrap. `--mutation-check` plants one defect at a time in the
model.

`d2d` has no counterpart of this function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65C270
ROW_LIMIT = 0x96D4F0               # the row limit, DAT_0096d4f0
TABLE = 0x96D4F4                   # the rectangle table base, DAT_0096d4f4
ASSERT = 0x408090                  # assert_caller_address (cdecl), pops 0
FATAL = 0x408A60                   # the fatal report (cdecl), pops 0
EXIT = 0x681E09                    # the exit, which does not return, pops 0
LINE_NULL_TABLE = 0x7F             # the line the null-table assert pushes
LINE_ROW = 0xA3                    # the line for a row past the limit / zero pointer
LINE_NULL_RECT = 0xA5              # the line the null-rectangle assert pushes
REPORT = 0x6CC837                  # the string the fatal arm pushes
EXIT_CODE = 0xFFFFFFFF             # PUSH -0x1
ROW_STRIDE = 0xF0                  # bytes per row, IMUL 0xf0
MASK = 0xFFFFFFFF
TABLE_SIZE = 0x20000               # the patterned table the cases read from
OUT_SIZE = 0x28                    # 0x14 copied plus a 0x14-byte tail
CALL_LIMIT = 100000


class Exited(Exception):
    """The exit callee does not return: the case ends where the real one does."""


def pat(offset, seed):
    """The table's byte pattern at an offset from the base. The upper offset
    bits go in too: 37 alone repeats every 256 bytes, which is shorter than the
    0xf00-byte step of sixteen rows."""
    return (offset * 37 + (offset >> 8) * 53 + seed * 11) & 0xFF


def prepat(offset, seed):
    """The output region's pre-fill pattern (a byte the table pattern cannot
    be confused with is not needed: the comparison is against the model)."""
    return ((offset * 29 + seed * 7) & 0x7F) | 0x80


def table_dword(offset, seed):
    """The dword the pattern holds at a table offset, little-endian."""
    value = 0
    for k in range(4):
        value |= pat(offset + k, seed) << (8 * k)
    return value


class Rig:
    """One emulator; each case refills the table, the output region and the
    two globals, then calls the function."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.table = self.machine.alloc(TABLE_SIZE)
        self.out = self.machine.alloc(OUT_SIZE)
        self.machine.hook(ASSERT, self.on_assert, 0)
        self.machine.hook(FATAL, self.on_fatal, 0)
        self.machine.hook(EXIT, self.on_exit, 0)
        self.calls = None

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return 0

    def on_fatal(self, e):
        self.calls.append(("fatal", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0)))
        raise Exited()

    def run(self, case):
        """(arg1, arg2, box, base, limit, seed): set the two globals, refill
        the table and the output region with their patterns, call
        FUN_0065c270 and return what it did."""
        arg1, arg2, box, base, limit, seed = case
        machine = self.machine
        machine.w32(ROW_LIMIT, limit)
        machine.w32(TABLE, base)
        machine.mu.mem_write(self.table, bytes(pat(i, seed)
                                               for i in range(TABLE_SIZE)))
        machine.mu.mem_write(self.out, bytes(prepat(i, seed)
                                             for i in range(OUT_SIZE)))
        self.calls = []
        returned = True
        answer = None
        try:
            answer = machine.call(FUNC, arg1, arg2, self.out, box,
                                  limit=CALL_LIMIT, require_return=True)
        except Exited:
            returned = False
        return {
            "returned": returned,
            "eax": answer,
            "calls": list(self.calls),
            "out": bytes(machine.read(self.out, OUT_SIZE)),
        }


def fatal_calls(line, seed, report=REPORT, exit_code=EXIT_CODE):
    """The trio the assert path runs: the line, the report with the assert's
    answer (0 under the hook), then the exit."""
    return [("assert", line), ("fatal", report, 0), ("exit", exit_code)]


def model(case, mutation=None):
    """What FUN_0065c270 should do, from the disassembly and the case only."""
    arg1, arg2, box, base, limit, seed = case
    row = (arg1 + ((arg2 << 4) & MASK)) & MASK
    if mutation == "args_swapped":
        row = (arg2 + ((arg1 << 4) & MASK)) & MASK
    elif mutation == "row_stride_eight":
        row = (arg1 + ((arg2 << 3) & MASK)) & MASK
    _globals_after = (limit, base)
    if base == 0:
        line = 0x80 if mutation == "null_base_line_wrong" else LINE_NULL_TABLE
        code = 0 if mutation == "exit_code_zero" else EXIT_CODE
        report = REPORT + 1 if mutation == "report_word_wrong" else REPORT
        return {"returned": False, "eax": None,
                "calls": fatal_calls(line, seed, report, code),
                "out": bytes(prepat(i, seed) for i in range(OUT_SIZE))}
    over = row > limit
    if mutation == "row_bound_off_by_one":
        over = row > limit + 1
    elif mutation == "row_check_swapped":
        over = limit > row
    if over:
        return {"returned": False, "eax": None,
                "calls": fatal_calls(LINE_ROW, seed),
                "out": bytes(prepat(i, seed) for i in range(OUT_SIZE))}
    pointer = (row * ROW_STRIDE + base) & MASK
    if pointer == 0 and mutation != "zero_ptr_check_dropped":
        return {"returned": False, "eax": None,
                "calls": fatal_calls(LINE_ROW, seed),
                "out": bytes(prepat(i, seed) for i in range(OUT_SIZE))}
    if mutation == "box_offset_nine":
        box_part = (((box * 5 + 9) & MASK) * 4) & MASK
    elif mutation == "box_stride_four":
        box_part = (((box * 4 + 10) & MASK) * 4) & MASK
    else:
        box_part = (((box * 5 + 10) & MASK) * 4) & MASK
    rect = (pointer + box_part) & MASK
    if rect == 0:
        line = 0xA4 if mutation == "rect_null_line_wrong" else LINE_NULL_RECT
        if mutation != "rect_null_check_dropped":
            return {"returned": False, "eax": None,
                    "calls": fatal_calls(line, seed),
                    "out": bytes(prepat(i, seed) for i in range(OUT_SIZE))}
    offset = (row * ROW_STRIDE + box_part) & MASK
    if mutation == "row_sixteen_off":
        offset = (offset + 16 * ROW_STRIDE) & MASK
    count = 4 if mutation == "copy_four_dwords" else 5
    data = bytearray(prepat(i, seed) for i in range(OUT_SIZE))
    for i in range(count):
        value = table_dword((offset + 4 * i) & MASK, seed)
        for k in range(4):
            data[4 * i + k] = (value >> (8 * k)) & 0xFF
    if mutation == "return_is_first_dword":
        answer = table_dword(offset & MASK, seed)   # the first dword, not the
    else:                                           # fifth the epilogue leaves
        answer = table_dword((offset + 0x10) & MASK, seed)
    return {"returned": True, "eax": answer, "calls": [], "out": bytes(data)}


MUTATIONS = ("null_base_line_wrong", "row_bound_off_by_one",
             "row_check_swapped", "zero_ptr_check_dropped",
             "rect_null_check_dropped", "rect_null_line_wrong",
             "box_offset_nine", "box_stride_four", "copy_four_dwords",
             "return_is_first_dword", "args_swapped", "row_stride_eight",
             "row_sixteen_off", "exit_code_zero", "report_word_wrong")

OBSERVABLES = ("returned", "eax", "calls", "out")


def fixed_cases(rig):
    """The row inside, at the limit and one past it; a row past the limit;
    a null table; the zero row pointer wrap (0xf0 + 0xffffff10); the null box
    rectangle (0x10 + 0xfffffff0 through box 214748362); an arg-1 wrap and an
    arg-2 shift wrap; boxes 0, 1 and 10; and the row limit at 0x100 so the
    in-range rows stay inside the patterned table."""
    t = rig.table
    limit = 0x100
    return [
        (0x10, 0x1, 0, t, limit, 1),         # the row 0x20, box 0
        (0x30, 0x1, 1, t, limit, 2),         # the row 0x40, box 1
        (0x0, 0x4, 10, t, limit, 3),         # the row 0x40, box 10
        (limit, 0, 0, t, limit, 4),          # the row exactly at the limit
        (limit + 1, 0, 0, t, limit, 5),      # one past: the 0xa3 assert
        (0x200, 0x10, 0, t, limit, 6),       # past the limit: the 0xa3 assert
        (0x10, 0x20, 0, 0, limit, 7),        # the null table, 0x7f
        (1, 0, 0, 0xFFFFFF10, limit, 8),     # the zero row pointer, 0xa3
        (0, 0, 214748362, 0x10, limit, 9),   # the null rectangle, 0xa5
        (0xFFFFFFFF, 1, 3, t, limit, 10),    # arg 1 wraps: the row is 0xf
        (0x20, 0x10000000, 2, t, limit, 11), # arg 2 × 16 wraps to 0
    ]


def random_case(rng, rig):
    """The patterned table as the base and the limit at 0x140 or below, so a
    row that passes the limit keeps the rectangle inside the table and a row
    past it takes the assert; boxes 0..40; the arguments small three times out
    of four and random words otherwise (a random row either wraps past the
    limit or stays inside it, both safe)."""
    limit = rng.choice([0x100, 0xFF, 0, rng.randint(1, 0x140)])
    arg1 = rng.getrandbits(32) if rng.randrange(4) else rng.randint(0, 0x40)
    arg2 = rng.getrandbits(32) if rng.randrange(4) else rng.randint(0, 0x10)
    box = rng.randint(0, 40)
    return (arg1, arg2, box, rig.table, limit, rng.getrandbits(8))


def describe(key, got, want):
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if key == "out":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig)
    while len(cases) < count:
        cases.append(random_case(rng, rig))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} inventory_box_rect")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
