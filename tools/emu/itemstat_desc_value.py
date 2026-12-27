# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004e4c50 (itemstat_desc_value) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python itemstat_desc_value.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004e4c50

`FUN_004e4c50` (`0x4e4c50..0x4e4cdd`, 141 bytes, `RET 0x8`) takes the value to
scale in EAX, a table row in EDI and two stack words: a pointer whose first
dword is compared against 4, then a stat id. From
`Disasm.java 004e4c50..004e4cda` on 2026-12-22:

    004e4c56  the byte at [edi+0x54] decides whether a stat term enters: below
              2 or above 5 (both unsigned, JC then JA) and EDI's own value goes
              through untouched
    004e4c62  otherwise the word at [edi+0x56] is an index: TEST/JL reads its
              high bit as a sign and so can never fire on a zero-extended word,
              and [[0x744304]+0xbd4] bound against it signed; past either and
              the call answers 0 at once, past the tail
    004e4c7a  index * 0x144 + [[0x744304]+0xbcc], and 0 leaves through that same
              answer of 0
    004e4c90  two words pushed, the client's own player from FUN_00463dd0 and the
              index on top of them, so FUN_00625480 (unit_stat_value, RET 0xc)
              reads them as its three arguments. Its answer is shifted right by
              the byte at [esi+0x18], multiplied by the value in EBX and shifted
              again by the byte at [edi+0x55]
    004e4caf  either way, the result shifts right by the byte at [edi+0x18]
    004e4cb4  a stat id of 0x7a with that pointer set, its first dword 4 and
              FUN_00629bb0(item, 0x39) nonzero adds 0x32

Three shifts, three rows' worth of bytes: the CPU takes each as signed with the
count masked to five bits. `XrefsTo 0x4e4c50` lists two call sites, `0x4e4d4d`
in `FUN_004e4ce0` (`itemstat_desc_pair`, names.tsv:1625) and `0x4e4dc8` in
`FUN_004e4d80`; both push the pair this function scales.

## The oracle

The rig owns a table page behind `0x744304` (its row base at `+0xbcc`, its row
count at `+0xbd4`), a row of that table as EDI, an item block and the answers
of the three callees it hooks: the client's player (plain `RET`),
`unit_stat_value` (`RET 0xc`) and `FUN_00629bb0(item, 0x39)` (two words). The
observables are the ordered calls with their arguments — including which unit
and which layer the stat lookup is handed — the answer in EAX, the byte shifts
the planted rows carry and the EBX/EDI/ESI the function restores.

Thirteen fixed cases cover an in-range op on both of its bounds, an op below and
above that range, the op byte read from another offset, an index equal to the
row count, one whose high bit is set against a larger table, a bound whose own
high bit is set, a row pointer that computes to 0, a stat id of 0x7a with the
item type both matching and not, one with the type test answered and the bonus
applied, negative values on both sides of the shifts and a value too small to
survive the stat row's shift. `--mutation-check` plants twelve model defects and
requires a run to catch one: `the_op_gate_reads_the_other_byte_of_the_row`,
`the_op_range_starts_at_one`, `the_op_range_ends_at_four`,
`the_stat_index_bound_is_one_more`, `the_index_bound_compares_unsigned`,
`the_zero_row_pointer_check_is_gone`,
`the_layer_handed_the_stat_lookup_is_not_zero`,
`the_client_player_answer_is_not_passed_on`,
`the_stat_term_and_the_value_switch_places`,
`the_last_shift_comes_from_the_stat_row`, `the_bonus_needs_no_item_type_check`
and `the_bonus_amount_is_one_more`.

Run it with `cd tools/emu && ./.venv/bin/python itemstat_desc_value.py --exe
/path/to/game.exe [--count N] [--mutation-check]`. The d2d side of the item
description strings is not compared here.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4E4C50
NAME = "itemstat_desc_value"

CLIENT_PLAYER = 0x463DD0      # [0x7a6a70], a plain RET; the two words around it belong to the next call
STAT_VALUE = 0x625480         # unit_stat_value(unit, stat id, layer): RET 0xc
ITEM_TEST = 0x629BB0          # (item, code), two words

TABLE_GLOBAL = 0x744304       # the scripted block behind it
ROW_BASE_OFF = 0xBCC          # its rows start here
ROW_COUNT_OFF = 0xBD4         # and this many of them there are
ROW_STRIDE = 0x144

OP_OFF = 0x54                 # the byte that decides whether a stat term enters
DESC_SHIFT_OFF = 0x55         # the shift applied after the value's multiplication
INDEX_OFF = 0x56              # the word that indexes the rows
ROW_SHIFT_OFF = 0x18          # the shift applied to the stat's own answer
TAIL_SHIFT_OFF = 0x18         # the last shift, out of the row in EDI

OP_LOW = 2                    # and high: below or above either leaves the value alone
OP_HIGH = 5
HIGH_BIT = 0x8000             # the TEST before the bound sets its flag on bit 31, so this never fires
BONUS_STAT = 0x7A             # the stat id that gets a bonus
ITEM_TYPE = 4                 # the first dword of the pointer it needs
BONUS_TEST = 0x39             # FUN_00629bb0's code for it
BONUS = 0x32

SENTINEL = 0xC0FFEE00         # what a restored register would still hold
ROW_FILL_LIMIT = 64           # how many rows of the table get their shift planted
WORD_MASK = 0xFFFF_FFFF
CALL_LIMIT = 400


class CaseFailure(Exception):
    """A difference between a run and the model."""


def _u32(value):
    return value & WORD_MASK


def s32(value):
    """A dword read as signed, as every shift here reads it."""
    value &= WORD_MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def sar(value, count):
    """A right shift the CPU takes as signed, its count masked to five bits."""
    return s32(s32(value) >> (count & 0x1F))


class Rig:
    """The emulated game with the client's player, the stat lookup and the type test hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.calls = []
        self.player = 0
        self.stat_answer = 0
        self.type_answer = 0
        machine.hook(CLIENT_PLAYER, self.on_player, 0)
        machine.hook(STAT_VALUE, self.on_stat_value, 3)
        machine.hook(ITEM_TEST, self.on_item_test, 2)

    def on_player(self, machine):
        self.calls.append(("player",))
        return self.player

    def on_stat_value(self, machine):
        """The three words it is handed: the unit, the stat and the layer."""
        self.calls.append(("stat", _u32(machine.arg(0)), _u32(machine.arg(1)), _u32(machine.arg(2))))
        return self.stat_answer

    def on_item_test(self, machine):
        self.calls.append(("type", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return self.type_answer


def plant(machine, case):
    """The table page behind 0x744304, the rows it points at and the row EDI takes."""
    page = machine.alloc(0x1000)
    rows = _u32(case["rows"])          # a case may plant 0 there on purpose: nothing is read then
    machine.w32(page + ROW_BASE_OFF, _u32(rows))
    machine.w32(page + ROW_COUNT_OFF, _u32(case["count"]))
    machine.w32(TABLE_GLOBAL, page)

    row = _u32(case["row"])
    machine.mu.mem_write(row + OP_OFF, bytes([case["op"] & 0xFF]))
    machine.mu.mem_write(row + DESC_SHIFT_OFF, bytes([case["desc_shift"] & 0xFF]))
    machine.mu.mem_write(row + INDEX_OFF, (case["index"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(row + TAIL_SHIFT_OFF, bytes([case["tail_shift"] & 0xFF]))
    # a case whose rows plant at 0 reads nothing there: its pointer comes out 0 and the call answers 0
    for index in range(0 if not rows else min(_u32(case["count"]), ROW_FILL_LIMIT)):
        machine.mu.mem_write(rows + index * ROW_STRIDE + ROW_SHIFT_OFF, bytes([case["row_shift"] & 0xFF]))
    if rows:                       # the selected row can sit past the fill limit: plant it too
        index = case["index"] & 0xFFFF
        if index < _u32(case["count"]):
            machine.mu.mem_write(rows + index * ROW_STRIDE + ROW_SHIFT_OFF, bytes([case["row_shift"] & 0xFF]))


def expected(case, claim=None):
    """What one case answers: its calls in order and the value it hands back."""
    op = case["desc_shift"] if claim == "the_op_gate_reads_the_other_byte_of_the_row" else case["op"]
    low, high = OP_LOW, OP_HIGH
    if claim == "the_op_range_starts_at_one":
        low = OP_LOW - 1
    elif claim == "the_op_range_ends_at_four":
        high = OP_HIGH - 1

    calls = []
    if low <= op <= high:
        index = case["index"] & 0xFFFF
        bound = _u32(case["count"]) + (1 if claim == "the_stat_index_bound_is_one_more" else 0)
        # the CPU compares that bound signed; read unsigned it stops a negative count from firing
        blocked = (index >= bound) if claim == "the_index_bound_compares_unsigned" \
            else (s32(index) >= s32(bound))
        row_pointer = (index * ROW_STRIDE + _u32(case["rows"])) & WORD_MASK
        zero_row = row_pointer == 0 and claim != "the_zero_row_pointer_check_is_gone"
        if blocked or zero_row:
            return {"calls": (), "eax": 0}
        calls.append(("player",))
        calls.append(("stat",
                      0 if claim == "the_client_player_answer_is_not_passed_on" else _u32(case["player"]),
                      index,
                      1 if claim == "the_layer_handed_the_stat_lookup_is_not_zero" else 0))
        stat = s32(case["stat_answer"])
        value = s32(case["value"])
        row_shift = case["row_shift"]
        tail_shift = case["tail_shift"] if claim != "the_last_shift_comes_from_the_stat_row" \
            else row_shift
        if claim == "the_stat_term_and_the_value_switch_places":
            result = sar(sar(value, row_shift) * stat, case["desc_shift"])
        else:
            result = sar(sar(stat, row_shift) * value, case["desc_shift"])
    else:
        result = s32(case["value"])
        tail_shift = case["tail_shift"]

    result = sar(result, tail_shift)
    if case["stat_id"] == BONUS_STAT and case["item"]:
        needs_type_test = case["item_type"] == ITEM_TYPE or claim == "the_bonus_needs_no_item_type_check"
        if needs_type_test:
            calls.append(("type", _u32(case["item"]), BONUS_TEST))
            if case["type_answer"]:
                result += BONUS + (1 if claim == "the_bonus_amount_is_one_more" else 0)
    return {"calls": tuple(calls), "eax": s32(result)}


def verify(machine, rig, case, claim=None):
    """One run of the real function against the model's expectation."""
    plant(machine, case)
    rig.calls = []
    rig.player = _u32(case["player"])
    rig.stat_answer = case["stat_answer"]
    rig.type_answer = case["type_answer"]

    machine.call(FUNC, _u32(case["item"]), _u32(case["stat_id"]),
                 regs={"eax": _u32(case["value"]), "edi": _u32(case["row"]),
                       "ebx": SENTINEL, "esi": SENTINEL}, limit=CALL_LIMIT)

    want = expected(case, claim)
    got = {"calls": tuple(rig.calls), "eax": s32(machine.mu.reg_read(UC_X86_REG_EAX))}
    for label, found, expectation in (("calls", got["calls"], want["calls"]), ("EAX", got["eax"], want["eax"])):
        if found != expectation:
            raise CaseFailure(f"{label}: got {found!r} want {expectation!r}")

    for name, register, value in (("EBX", UC_X86_REG_EBX, SENTINEL), ("EDI", UC_X86_REG_EDI, _u32(case["row"])),
                                  ("ESI", UC_X86_REG_ESI, SENTINEL)):
        kept = s32(machine.mu.reg_read(register))
        if kept != s32(value):
            raise CaseFailure(f"{name} did not come back what it was given")


def new_rows(machine, count=ROW_FILL_LIMIT):
    """Room for `count` rows of the stat table, zeroed."""
    return _u32(machine.alloc(ROW_STRIDE * max(count, ROW_FILL_LIMIT)))


def make_case(machine, rng, **overrides):
    """A row of a table with planted shifts and an item or none."""
    rows = new_rows(machine)
    case = {"rows": rows, "count": rng.choice((0, 1, 2, 4, 8)), "row": _u32(machine.alloc(ROW_STRIDE)),
            "player": _u32(machine.alloc(0x100)),
            "item": _u32(machine.alloc(0x40)) if rng.randrange(4) else 0,
            "value": rng.choice((0, 1, -1, 7, 0x1234, rng.randrange(-1 << 16, 1 << 16))),
            "op": rng.choice((0, 1, 2, 2, 3, 4, 5, 5, 6, 9)),
            "index": rng.choice((0, 1, 2, 3, 4, 0x7FFF, rng.randrange(8))),
            "item_type": rng.choice((0, 4, 4, 5)),
            "stat_id": rng.choice((0, 1, 0x7A, 0x7A, rng.randrange(0x100))),
            "row_shift": rng.choice((0, 1, 3, 8)), "desc_shift": rng.choice((0, 2, 7, 15)),
            "tail_shift": rng.choice((0, 1, 4, 31)),
            "stat_answer": rng.choice((0, -1, 1, 5, 0x1_0000, rng.randrange(-1 << 20, 1 << 20))),
            "type_answer": rng.choice((0, 1))}
    case.update(overrides)
    if case["item"]:
        machine.w32(case["item"], case["item_type"])
    return case


def fixed_cases(machine):
    """One case per shape the op gate, the index gates and the bonus make."""
    def case(**overrides):
        base = {"rows": new_rows(machine), "count": 4,
                "row": _u32(machine.alloc(ROW_STRIDE)), "player": _u32(machine.alloc(0x100)),
                "item": _u32(machine.alloc(0x40)), "value": 0x1_0000, "op": 3, "index": 1,
                "item_type": ITEM_TYPE, "stat_id": 1, "row_shift": 3, "desc_shift": 7,
                "tail_shift": 2, "stat_answer": 0x40_0000, "type_answer": 1}
        base.update(overrides)
        if base["item"]:
            machine.w32(base["item"], base["item_type"])
        return base

    return [
        case(),                                        # an op inside the range with a real stat term
        case(op=OP_LOW),                               # its low bound
        case(op=OP_HIGH),                              # and its high bound
        case(op=1, value=-4096),                       # below the range: the value goes through
        case(op=9, value=1 << 20),                     # above it
        case(desc_shift=1, tail_shift=1),              # an op byte read from another offset's field
        case(index=4),                                 # an index equal to the row count
        case(index=0x8001, count=0x1_0000, value=3,    # a high-bit index: that sign test cannot fire
             rows=new_rows(machine, 0x8002)),
        case(index=2, count=0x8000_0001),              # a bound whose high bit is set reads as negative
        case(index=0, rows=0),                         # a row pointer that computes to 0
        case(stat_id=BONUS_STAT, item_type=ITEM_TYPE),         # the bonus applied
        case(stat_id=BONUS_STAT, item_type=5),                # the item type that misses it
        case(stat_id=BONUS_STAT + 1, item_type=ITEM_TYPE),     # another stat id with the same item
        case(value=3),                                         # a value too small to survive that shift either way
    ]


MUTATIONS = ("the_op_gate_reads_the_other_byte_of_the_row", "the_op_range_starts_at_one",
             "the_op_range_ends_at_four", "the_stat_index_bound_is_one_more",
             "the_index_bound_compares_unsigned", "the_zero_row_pointer_check_is_gone",
             "the_layer_handed_the_stat_lookup_is_not_zero",
             "the_client_player_answer_is_not_passed_on",
             "the_stat_term_and_the_value_switch_places",
             "the_last_shift_comes_from_the_stat_row", "the_bonus_needs_no_item_type_check",
             "the_bonus_amount_is_one_more")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")

    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    def run(claim):
        for index, case in enumerate(cases):
            try:
                verify(machine, rig, case, claim)
            except CaseFailure as err:
                return f"case {index} op={case['op']} index={case['index']}: {err}"
        return None

    difference = run(None)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} ({NAME}, {len(fixed)} of them fixed)")

    if not args.mutation_check:
        return
    for mutation in MUTATIONS:
        caught = run(mutation)
        if not caught:
            raise SystemExit(f"FAIL mutation {mutation} was not caught")
        print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:150]}")
    print(f"ok: {len(MUTATIONS)} mutations for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()