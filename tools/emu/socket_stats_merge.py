# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_006276c0 (socket_stats_merge) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python socket_stats_merge.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006276c0

FUN_006276c0 (`0x6276c0..0x6277db`, RET 0x8: two stack arguments) merges the
by-time stats of one stat list into another, as unnamed-frontier.md:417 names
it; its only caller is FUN_00562660, the socketing operation. When argument
A's dword +0 is zero or one and B's stat list at B+0x5c is expanded (flag
0x80000000 at its +0x10), it walks that list's records at `[list+0x48]`, a
signed count word at `+0x4c`, eight bytes each. Each record's stat id is the
word at +2; its ItemStatCost row (table at `[0x744304]+0xbcc`, count at
`+0xbd4`) carries an op byte at +0x54 and only ops 6 and 7 act. For those,
each of up to three target ids at row +0x58 (until 0xffff) is totalled in A's
list by FUN_00626200 (ECX = [A+0x5c], EDX = id << 16) and stored back through
FUN_00625150 with the list in EBX and key, value, row and ctx on the stack
(ret 0x10). The answer in EAX is whatever the last walk step left: zero on
the null-argument exits, the mode word or the B list pointer on their gates,
the walk end when no record runs, 0xffff when a terminator ended the targets
and 3 when three were processed.

## The oracle

The ItemStatCost table is planted at `[0x744304]` per case (row count and row
pointer in a fake block, rows carrying op byte and target words), the two
argument structures with their stat lists, and a null page stands in for
game.exe's low memory so an out-of-range id reads its op byte from zero. The
total helper and the setter are hooked (the setter through its ret-0x10 stack
words); every answered total comes from a per-case table, so each stored
value is modelled exactly.

Fixed cases cover the happy walk with a terminator, an out-of-range record id
and target id, the failing mode gate, a null argument, an unexpanded list, an
empty record count and records whose targets end early or run past three
words. A case may set its own `table_count`; the boundary cases declare 104,
so record 777 and target 999 really are past the table while every other id in
them stays inside it. Random cases re-roll the modes, records, ops, target
lists and gates.

`--mutation-check` flips one expectation per defect; some case catches each:
`total_key_param_set`, `total_list_from_arg2`, `store_row_zeroed`,
`store_ctx_is_arg2`, `target_limit_raised`, `terminator_processed`,
`record_stride_four`, `array_at_plus_24`, `early_exit_eax_zeroed`,
`op_filter_always_pass`.

d2d has no counterpart of this function (not compared; stubs.md lists its two
op rows as unreachable).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn import UC_PROT_ALL
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6276C0
TOTALS = 0x626200              # stat totals: ECX list, EDX key << 16, plain RET
SETTERS = 0x625150             # the set: EBX list, stack key/value/row/ctx, ret 0x10
TABLES_AT = 0x744304           # the game's table-base global, replanted per case

ROW_STRIDE = 0x144             # one ItemStatCost row
ROWS_AT = 0xBCC                # the row pointer inside the fake table block
COUNT_AT = 0xBD4               # its record count
MODES_OK = (0, 1)              # A's dword +0 gate
CALL_LIMIT = 4000

JUNK = 0xA5A5C3C3
SENTINEL = 0xBEEF              # the unread word of every record slot

# Two arguments: emu.call leaves the return word below BASE; RET 0x8 pops it
# plus the two stack words on the way out.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE - 4 * 3
EXIT_ESP = ENTRY_SP + 4 + 8

EBX_KEEP = 0xEB3EB3EB
ESI_KEEP = 0xE51E51E5
EDI_KEEP = 0xED1ED1ED


class CaseFailure(Exception):
    pass


def sign_extend(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def plant_row(machine, rows_at, stat, op, targets):
    """One ItemStatCost row: the op byte at +0x54 and its target words."""
    row = bytearray(ROW_STRIDE)
    row[0x54] = op & 0xFF
    for index, word in enumerate(targets):
        row[0x58 + index * 2] = word & 0xFF
        row[0x59 + index * 2] = (word >> 8) & 0xFF
    machine.mu.mem_write(rows_at + stat * ROW_STRIDE, bytes(row))


def build(machine, case):
    """One planted world per case: table, structures, records; stable reruns."""
    if "table_base" in case:
        machine.w32(TABLES_AT, case["table_base"])
        for stat, (op, targets) in case["rows"].items():
            plant_row(machine, case["rows_at"], stat, op, targets)
        return

    spec_ids = list(case["records"])
    for _op, targets in case["rows"].values():
        spec_ids.extend(w for w in targets if w != 0xFFFF)
    phantom_ids = list(case.get("phantom", {}).get("ids", ()))
    if "table_count" not in case:
        case["table_count"] = max(spec_ids + phantom_ids + [0]) + 1

    case["table_base"] = machine.alloc(0xC00)
    case["rows_at"] = machine.alloc(case["table_count"] * ROW_STRIDE + 0x10)
    machine.w32(case["table_base"] + ROWS_AT, case["rows_at"])
    machine.w32(case["table_base"] + COUNT_AT, case["table_count"])
    machine.w32(TABLES_AT, case["table_base"])
    for stat, (op, targets) in case["rows"].items():
        if stat < case["table_count"]:             # a row past the declared table is never planted
            plant_row(machine, case["rows_at"], stat, op, targets)

    if case.get("arg1_null"):
        case["struct_a"] = 0
        case["list_a"] = machine.alloc(0x20)
    else:
        case["struct_a"] = machine.alloc(0x70)
        machine.w32(case["struct_a"], case["mode_word"] & 0xFFFFFFFF)
        case["list_a"] = machine.alloc(0x20)
        machine.w32(case["struct_a"] + 0x5C, case["list_a"])

    if case.get("arg2_null"):
        case["struct_b"] = 0
        case["list_b"] = 0
    else:
        case["struct_b"] = machine.alloc(0x70)
        case["list_b"] = machine.alloc(0x80)
        flags = (0x80000000 if case.get("expand", True) else 0) | JUNK & 0xFFFF
        machine.w32(case["list_b"] + 0x10, flags)
        machine.w32(case["struct_b"] + 0x5C, case["list_b"])

    records = case["records"] if not case.get("arg2_null") else []
    if records:
        case["array_at"] = machine.alloc(len(records) * 16 + 16)
        for slot, stat in enumerate(records):
            rec = case["array_at"] + slot * 8
            machine.w32(rec, SENTINEL | ((stat & 0xFFFF) << 16))
    phantom = case.get("phantom")
    if phantom:
        case["phantom_array"] = machine.alloc(16)
        for slot, stat in enumerate(phantom["ids"]):
            rec = case["phantom_array"] + slot * 8
            machine.w32(rec, SENTINEL | ((stat & 0xFFFF) << 16))
    if not case.get("arg2_null"):
        if "array_at" not in case:
            case["array_at"] = machine.alloc(16)     # the empty record slot
        machine.w32(case["list_b"] + 0x48, case["array_at"])
        machine.w32(case["list_b"] + 0x4C, sign_extend(case["count_word"]) & 0xFFFFFFFF)
        if phantom:
            machine.w32(case["list_b"] + 0x24, case["phantom_array"])
            machine.w32(case["list_b"] + 0x28,
                        sign_extend(len(phantom["ids"])) & 0xFFFFFFFF)




def expected(case, mutation=None):
    """The whole call as (events, expected EAX); a claim bends one entry."""
    if case.get("arg1_null"):
        return [], 0
    if case.get("arg2_null"):
        return [], 0
    mode = case["mode_word"] & 0xFFFF
    if mode not in MODES_OK:
        return [], bend_gate(case, mutation, mode)
    list_b = case["list_b"]
    if not case.get("expand", True):
        return [], bend_gate(case, mutation, list_b)

    array_at = case.get("array_at", 0)
    count = sign_extend(case["count_word"])
    records = case["records"]
    if mutation == "array_at_plus_24":
        phantom = case.get("phantom") or {"ids": []}
        array_at = case.get("phantom_array", 0)
        records = phantom["ids"]
        count = len(phantom["ids"])

    end = (array_at + max(count, 0) * 8) & 0xFFFFFFFF
    stride = 4 if mutation == "record_stride_four" else 8

    events = []
    answer = bend_gate(case, mutation, end)
    total_list = case.get("list_a", 0)
    if mutation == "total_list_from_arg2":
        total_list = list_b

    positions = []
    pos = array_at
    while pos < end:
        positions.append(pos)
        pos += stride
    for index, pos in enumerate(positions):
        offset = pos - array_at
        if stride == 8 or index % 2 == 0:
            slot = offset // 8
            stat = records[slot] if slot < len(records) else 0
        else:
            stat = 0                                # the pair's empty half-word
        in_table = stat < case["table_count"]
        op = case["rows"].get(stat, (0,))[0] if in_table else 0
        answer = bend_gate(case, mutation,
                           (case["rows_at"] + stat * ROW_STRIDE) if in_table else 0)
        if not (mutation == "op_filter_always_pass" or op in (6, 7)):
            continue
        limit = 4 if mutation == "target_limit_raised" else 3
        targets = case["rows"].get(stat, (0, []))[1]
        seen = 0
        read_at = 0
        while True:
            # The row past its planted words is zero-filled, so the walk keeps
            # finding target id 0 until a terminator or the counter stops it.
            word = targets[read_at] if read_at < len(targets) else 0
            read_at += 1
            if seen >= limit:
                break                               # the counter simply stops
            if word == 0xFFFF and mutation != "terminator_processed":
                answer = bend_gate(case, mutation, 0xFFFF)
                break
            key = ((word << 16) | (0x2000 if mutation == "total_key_param_set"
                                    else 0)) & 0xFFFFFFFF
            target_row = ((case["rows_at"] + word * ROW_STRIDE)
                          if word < case["table_count"] else 0)
            if mutation == "store_row_zeroed":
                target_row = 0
            ctx = case.get("struct_b", 0) if mutation == "store_ctx_is_arg2" \
                else case.get("struct_a", 0)
            events.append(("total", total_list, key))
            events.append(("store", total_list, key,
                           case["totals"].get(word & 0xFFFF, 0), target_row, ctx))
            seen += 1
            answer = 3
    return events, answer


def bend_gate(case, mutation, value):
    """The early_exit_eax_zeroed claim turns every expected non-zero EAX into 0."""
    if mutation == "early_exit_eax_zeroed" and value != 0:
        return 0
    return value


def describe(case):
    return (f"m={case['mode_word']} r={len(case['records'])} "
            f"exp={case.get('expand', True)}")


class Rig:
    """Answers the total helper and the setter; records every call."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.totals = {}

        machine.hook(TOTALS, self.on_total, 0)
        machine.hook(SETTERS, self.on_set, 4)
        # An out-of-range id makes game.exe read its op byte at address 0x54;
        # a mapped zero page stands in for the game's low memory there.
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)

    def reset(self, case):
        self.events = []
        self.totals = case["totals"]

    def on_total(self, m):
        ecx = m.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        edx = m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF
        self.events.append(("total", ecx, edx))
        return self.totals.get((edx >> 16) & 0xFFFF, 0)

    def on_set(self, m):
        list_at = m.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF
        key, value, row, ctx = (m.arg(0), m.arg(1), m.arg(2), m.arg(3))
        self.events.append(("store", list_at, key & 0xFFFFFFFF, value,
                            row & 0xFFFFFFFF, ctx & 0xFFFFFFFF))
        return 0


def fixed_cases():
    """The walk runs; the gates and record shapes vary per case."""
    cases = []

    def base(**over):
        case = {
            "mode_word": 0,
            "records": [],
            "rows": {},
            "totals": {},
            "count_word": 0,
            "expand": True,
        }
        case.update(over)
        return case

    # A happy walk: an op-6 record ending with a terminator, an op-3 record
    # that never acts (its targets would act under the claim), and an op-7
    # record whose second target is out of range for the table.
    cases.append(base(
        records=[10, 20, 30],
        count_word=3,
        rows={10: (6, [101, 102, 0xFFFF]),
              20: (3, [101, 102, 0xFFFF]),
              30: (7, [103, 999, 0xFFFF])},
        totals={101: 0x11110000, 102: JUNK, 103: 2, 999: 7},
        table_count=104,                              # 999 is past the declared table: its row is null
    ))
    cases.append(base(mode_word=5))                       # the mode gate fails
    cases.append(base(arg1_null=True, records=[10],       # a null argument
                      count_word=1, rows={10: (6, [101, 0xFFFF])}))
    cases.append(base(expand=False, records=[10],         # an unexpanded list
                      count_word=1, rows={10: (7, [102, 0xFFFF])},
                      totals={102: 3}))
    cases.append(base(count_word=0))                      # no record runs
    cases.append(base(                                    # early- and late-ending targets
        records=[40, 50],
        count_word=2,
        rows={40: (6, [0xFFFF, 101]),                    # a terminator first
              50: (7, [101, 102, 103, 999])},            # more targets than the cap
        totals={101: 5, 102: 6, 103: 7, 999: 8},
    ))
    cases.append(base(records=[777],                      # an id past the declared table
                      count_word=1, rows={777: (6, [101, 0xFFFF])},
                      totals={101: 9}, table_count=104))
    return cases


def random_case(rng):
    ids = [rng.randrange(1, 400) for _ in range(rng.randrange(0, 3))]
    rows = {}
    totals = {}
    for stat in ids:
        op = rng.choice((6, 7, 0, 2, 8, 11))
        count = rng.randrange(0, 4)
        targets = [rng.randrange(1, 400) if rng.randrange(4) else 0xFFFF
                   for _ in range(count)]
        rows[stat] = (op, targets)
        for word in targets:
            totals[word & 0xFFFF] = rng.getrandbits(32)
    case = {
        "mode_word": rng.choice(MODES_OK) if rng.randrange(4) else rng.getrandbits(16),
        "records": ids,
        "count_word": len(ids),
        "rows": rows,
        "totals": totals,
        "expand": rng.randrange(8) != 0,
    }
    if rng.randrange(10) == 0:
        case["arg2_null"] = True
    if ids:
        case.setdefault("phantom", {"ids": [rng.randrange(400, 600)]})
    return case


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    build(machine, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")

    want_events, want_eax = expected(case, mutation)
    eax = machine.call(
        FUNC, case["struct_a"], case["struct_b"], limit=CALL_LIMIT,
        regs={"ebx": EBX_KEEP, "esi": ESI_KEEP, "edi": EDI_KEEP})

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    for reg, keep in ((UC_X86_REG_ESI, ESI_KEEP), (UC_X86_REG_EBX, EBX_KEEP)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if eax != want_eax & 0xFFFFFFFF:
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model says {want_eax & 0xFFFFFFFF:#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    if sp != EXIT_ESP:
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {EXIT_ESP:#x}")


CLAIMS = (
    "total_key_param_set",
    "total_list_from_arg2",
    "store_row_zeroed",
    "store_ctx_is_arg2",
    "target_limit_raised",
    "terminator_processed",
    "record_stride_four",
    "array_at_plus_24",
    "early_exit_eax_zeroed",
    "op_filter_always_pass",
)


def main():
    parser = argparse.ArgumentParser(description="the socketed item's stat merge")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} socket_stats_merge")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()