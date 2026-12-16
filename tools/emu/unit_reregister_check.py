# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00465f20 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python unit_reregister_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00465f20

`FUN_00465f20` (0x465f20..0x465fc0, 0xa1 bytes, plain RET, the unit arrives
in **EAX** — `MOV ESI,EAX` at entry, no ECX/EDX move; collision.md "The
unit-table re-register check on creation"):

    PUSH EBP ; MOV EBP,ESP ; PUSH ECX ; PUSH ESI
    MOV ESI,EAX                                   ; ESI = the unit
    CALL 0x463a50                                 ; insert (ESI): the caller tests the result
    TEST EAX,EAX ; JNZ done                       ; non-zero: answer the unit as given
    MOV EDX,[ESI]          ; type                 ; zero: look the unit's own type/id up
    MOV ECX,[ESI+0xc]      ; id                   ; in table A
    PUSH EDX                 ; the type (4th argument)
    MOV EAX,ECX ; AND EAX,0x7f                    ; bucket = id & 0x7f in EAX
    SHL EDX,9 ; ADD EDX,0x7a5e70                  ; table = 0x7a5e70 (table A) + type << 9
    CALL 0x463940                                 ; unit_find_in_chain (EAX bucket, EDX table, ECX id, type)
    CMP EAX,ESI ; JNZ checked                     ; the entry IS this unit:
    PUSH 0x1c6 ; CALL 0x408090                    ;   assert_caller_address(0x1c6)
    PUSH EAX ; PUSH 0x6cc837 ; CALL 0x408a60      ;   AppError with the result and the text
    ADD ESP,0xc ; PUSH -1 ; CALL 0x681e09         ;   exit -1 (the real process terminates here)
    checked:
    TEST EAX,EAX ; JZ free                        ; no entry: free and answer 0
    MOV ECX,[EAX+0xc4] ; MOV EDI,[EAX]            ; the entry's flags and type
    MOV EAX,[EAX+0xc]      ; the entry's id
    SHR ECX,0x15 ; MOV EDX,EDI ; SHL EDX,9        ; ECX >>= 21; EDX = type << 9
    AND ECX,1 ; MOV EBX,EAX ; MOV ECX,EAX         ; ECX = bit 21; EBX = id (4th arg), ECX = id
    JE table_a                                    ; bit 21 clear: table A, else table B
    ADD EDX,0x7a5270 ; JMP mask                   ; table B
    table_a: ADD EDX,0x7a5e70                     ; table A
    mask: AND ECX,0x7f                            ; bucket = id & 0x7f
    CALL 0x465e80                                 ; unit_remove_from_table (ECX bucket, EDX table, EDI type, EBX id)
    CALL 0x463a50                                 ; insert (ESI) again
    TEST EAX,EAX ; JNZ done                       ; in now: answer the unit
    free:
    CALL 0x465870                                 ; client unit free (ESI)
    XOR ESI,ESI
    done: MOV EAX,ESI ; POP ESI ; MOV ESP,EBP ; POP EBP ; RET

So: the insert either takes (answer = the unit) or its zero branch runs
(the callee's zero condition is untraced, collision.md) and then table A
decides. The entry being this very unit is the
double-registration assert (0x1c6, the AppError text at 0x6cc837 — an empty
string in this image — and exit -1); under the oracle's hooks the exit
stands in returns 0 and the walk falls into the free path. A different
entry holding the slot is unlinked from the table its own bit 21 selects,
the unit is inserted once more, and the second answer decides between the
unit and a free (answer 0). A missing entry frees at once.

XrefsTo 0x465f20 on 2026-12-16 lists three calls: FUN_00465fd0 at
0x46617e, FUN_00466360 at 0x4666c3 and FUN_00466200 at 0x4662e1 — the
unit-creation/assignment cluster units.md "Client-side units" describes
(item packets, monster packets and the ambient critters).

Oracle plan: hook the insert (0x463a50, plain RET, reads ESI), the chain
lookup (0x463940, one stack word — the type), the unlink (0x465e80, plain
RET, ECX/EDX/EDI/EBX), the free (0x465870, plain RET, reads ESI) and the
assert trio (0x408090, 0x408a60 plain; 0x681e09 pops its -1 and stands in
with 0). The unit and the conflicting entry are dirty-filled blocks with
chosen type/id/flag fields. Observables: the answer (the unit, 0, or a raw
value as hex) and the ordered call list. `--mutation-check` plants one
defect at a time in the model.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

FUNC = 0x465F20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
LIMIT = 200_000

INSERT = 0x463A50              # insert unit (ESI): the caller tests its result (zero condition untraced)
FIND = 0x463940                # unit_find_in_chain: EAX bucket, EDX table, ECX id, stack type
REMOVE = 0x465E80              # unit_remove_from_table: ECX bucket, EDX table, EDI type, EBX id
FREE = 0x465870                # client unit free (ESI)
ASSERT_ADDR = 0x408090         # assert_caller_address: returns the call site (stood in here)
APP_ERROR = 0x408A60           # the AppError box helper
EXIT = 0x681E09                # exit -1; the stand-in answers 0 so the walk continues

TABLE_A = 0x7A5E70
TABLE_B = 0x7A5270
BUCKET_MASK = 0x7F
TYPE_SHIFT = 9
STRIDE = 0x200                 # 0x80 chain heads per type, 4 bytes each
FLAG_BIT = 0x200000            # +0xc4 bit 21: table B
APPERROR_TEXT = 0x6CC837       # the AppError text pointer (an empty string in this image)
ASSERT_LINE = 0x1C6
ASSERT_SITE = 0x465F5B         # what the assert stub hands back as the call site
UNIT_SIZE = 0xD8
SENTINEL = 0xDEADBEEF


def model(case, mutation=None):
    """What the disassembly says the case answers: (answer token, calls).

    case = (unit_type, unit_id, insert_first, insert_second, find_result,
            entry_type, entry_id, entry_bit21); find_result is "unit",
            "other" or "zero". The answer token is "U" for the unit, "0"
            for null, or the value as hex.
    """
    unit_type, unit_id, insert_first, insert_second, find_result, \
        entry_type, entry_id, entry_bit21 = case
    calls = [("insert", "U")]
    if insert_first != 0:
        if mutation == "insert_result_used":
            return (format(insert_first & MASK, "#x"), calls)
        return ("U", calls)
    if mutation == "find_skipped":
        return ("U", calls)
    bucket = unit_id if mutation == "find_bucket_unmasked" else unit_id & BUCKET_MASK
    base = TABLE_B if mutation == "find_table_base_b" else TABLE_A
    if mutation == "find_type_shift_off":
        table = (base + unit_type) & MASK
    else:
        table = (base + ((unit_type << TYPE_SHIFT) & MASK)) & MASK
    calls.append(("find", bucket & MASK, table, unit_id & MASK, unit_type & MASK))
    if find_result == "unit":
        if mutation == "self_entry_not_fatal":
            find_result = "zero"          # the bent model lets the double registration pass
        else:
            line = 0x1C7 if mutation == "assert_id_wrong" else ASSERT_LINE
            calls.append(("assert", line))
            calls.append(("apperror", APPERROR_TEXT, ASSERT_SITE))
            calls.append(("exit", 0xFFFFFFFF))
            calls.append(("free", "U"))   # the stand-in exit answers 0: the free path follows
            return ("0", calls)
    if find_result == "other":
        rbucket = entry_id if mutation == "remove_bucket_unmasked" else entry_id & BUCKET_MASK
        if mutation == "remove_table_bit_ignored":
            rbase = TABLE_A
        else:
            rbase = TABLE_B if entry_bit21 else TABLE_A
        rtable = (rbase + ((entry_type << TYPE_SHIFT) & MASK)) & MASK
        calls.append(("remove", rbucket & MASK, rtable, entry_type & MASK,
                      entry_id & MASK))
        calls.append(("insert", "U"))
        second = 1 if mutation == "second_insert_ignored" else insert_second
        if second != 0:
            return ("U", calls)
    if mutation == "free_missing":
        return ("0", calls)
    if mutation == "free_returns_unit":
        return ("U", calls)
    calls.append(("free", "U"))
    return ("0", calls)


class Rig:
    """One emulator with the insert, the lookup, the unlink, the free and
    the assert trio hooked; each case builds a unit and an optional
    conflicting entry and calls FUN_00465f20 with the unit in EAX."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(INSERT, self.on_insert, 0)
        self.machine.hook(FIND, self.on_find, 1)
        self.machine.hook(REMOVE, self.on_remove, 0)
        self.machine.hook(FREE, self.on_free, 0)
        self.machine.hook(ASSERT_ADDR, self.on_assert, 0)
        self.machine.hook(APP_ERROR, self.on_apperror, 0)
        self.machine.hook(EXIT, self.on_exit, 1)
        self.calls = []
        self.inserts = 0
        self.case = None

    def token(self, pointer):
        if pointer == self.unit:
            return "U"
        if pointer == self.entry:
            return "E"
        if pointer & MASK == 0:
            return "0"
        return format(pointer & MASK, "#x")

    def on_insert(self, e):
        self.inserts += 1
        self.calls.append(("insert", self.token(e.mu.reg_read(UC_X86_REG_ESI))))
        return self.case[2] if self.inserts == 1 else self.case[3]

    def on_find(self, e):
        bucket = e.mu.reg_read(UC_X86_REG_EAX)
        table = e.mu.reg_read(UC_X86_REG_EDX)
        unit_id = e.mu.reg_read(UC_X86_REG_ECX)
        unit_type = e.arg(0)
        self.calls.append(("find", bucket, table, unit_id, unit_type))
        return {"unit": self.unit, "other": self.entry}.get(self.case[4], 0)

    def on_remove(self, e):
        self.calls.append(("remove", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.mu.reg_read(UC_X86_REG_EDI),
                           e.mu.reg_read(UC_X86_REG_EBX)))
        return 0

    def on_free(self, e):
        self.calls.append(("free", self.token(e.mu.reg_read(UC_X86_REG_ESI))))
        return 0

    def on_assert(self, e):
        self.calls.append(("assert", e.arg(0)))
        return ASSERT_SITE

    def on_apperror(self, e):
        self.calls.append(("apperror", e.arg(0), e.arg(1)))
        return 0

    def on_exit(self, e):
        self.calls.append(("exit", e.arg(0) & MASK))
        return 0                 # the stand-in lets the walk continue

    def block(self, unit_type, unit_id, flags):
        b = self.machine.alloc(UNIT_SIZE + 0x40, zero=False)
        for off in range(0, UNIT_SIZE, 4):       # dirty it; only the three fields may matter
            self.machine.w32(b + off, SENTINEL)
        self.machine.w32(b, unit_type & MASK)
        self.machine.w32(b + 0xC, unit_id & MASK)
        self.machine.w32(b + 0xC4, flags)
        return b

    def run(self, case):
        """(unit_type, unit_id, insert_first, insert_second, find_result,
        entry_type, entry_id, entry_bit21): build the world, call, and read
        the observables."""
        m = self.machine
        self.calls = []
        self.inserts = 0
        self.case = case
        self.unit = self.block(case[0], case[1], 0)
        self.entry = self.block(case[5], case[6],
                                FLAG_BIT if case[7] else 0) \
            if case[4] == "other" else self.block(case[5], case[6], 0)
        answer = m.call(FUNC, regs={"eax": self.unit}, limit=LIMIT)
        eip = m.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        answer &= MASK
        return {"answer": self.token(answer), "calls": list(self.calls)}


def describe(key, got, want):
    return f"got={got!r} want={want!r}"


MUTATIONS = (
    "insert_result_used",
    "find_skipped",
    "self_entry_not_fatal",
    "remove_table_bit_ignored",
    "remove_bucket_unmasked",
    "find_bucket_unmasked",
    "find_table_base_b",
    "find_type_shift_off",
    "second_insert_ignored",
    "free_missing",
    "free_returns_unit",
    "assert_id_wrong",
)


def fixed_cases():
    """The twelve hand-picked cases: the insert taking at once and taking a
    distinctive value, the missing entry, the double registration, the
    unlink on tables A and B with a wide entry id, the masked find bucket,
    the type shift that wraps the table base, and the second insert's two
    answers."""
    return [
        (3, 0x100, 1, 0, "zero", 0, 0, False),
        (3, 0x100, 0, 0, "zero", 0, 0, False),
        (2, 0x78, 0, 0, "unit", 0, 0, False),
        (2, 0x78, 0, 1, "other", 5, 0x12345678, False),
        (2, 0x78, 0, 0, "other", 5, 0x12345678, True),
        (2, 0x78, 0, 1, "other", 9, 0x300, False),
        (0, 0, 0, 0, "zero", 0, 0, False),
        (7, 0x12345678, 0, 0, "zero", 0, 0, False),
        (0x00400001, 5, 0, 0, "zero", 0, 0, False),
        (4, 0x20, 0, 7, "other", 0x00400001, 0x100, True),
        (6, 0x40, 0x12345678, 0, "zero", 0, 0, False),
        (5, 0x90, 0, 0, "unit", 1, 0x10, False),
    ]


def random_case(rng):
    unit_type = rng.choice([rng.randint(0, 9), rng.randint(0, 0xFFFF),
                            rng.randint(0, MASK)])
    unit_id = rng.choice([rng.randint(0, 0x7F), rng.randint(0, 0x123456),
                          rng.randint(0, MASK)])
    insert_first = rng.choice([0, 0, 1, rng.randint(1, 100)])
    insert_second = rng.choice([0, 1, rng.randint(1, 100)])
    find_result = rng.choice(["unit", "other", "other", "zero"])
    entry_type = rng.choice([rng.randint(0, 9), rng.randint(0, MASK)])
    entry_id = rng.choice([rng.randint(0, 0x7F), rng.randint(0, MASK)])
    entry_bit21 = rng.random() < 0.5
    return (unit_type, unit_id, insert_first, insert_second, find_result,
            entry_type, entry_id, entry_bit21)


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
        answer, calls = model(case, mutation)
        want = {"answer": answer, "calls": calls}
        for key in ("answer", "calls"):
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} unit_reregister_check")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()