# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00485240 (damage_pair_stats) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python damage_pair_stats.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00485240

FUN_00485240 (`0x485240..0x485409`, ret 0x18) answers the adjusted min/max
stat pair behind one weapon damage line, with the blue-text flag. Its caller
FUN_00485410 passes (record, 0x15/0x16, 0x17/0x18 or 0x9f/0xa0, &lo, &hi,
&blue) with the unit in EAX; d2d re-implements it inside the damage lambda of
item_text.cpp (the comment cites this address), and item-names.md:58 lists the
stat pairs.

    A1 = record, unit = incoming EAX, outs at [ebp+0x14/0x18/0x1c]
    *out_lo = 1; *out_hi = 2                     ; before any check
    a null record or a null unit returns there — the blue word untouched
    layer = 0; alt = FUN_00625820(DAT_007bcbf4, &layer)   ; finds the worn twin
    if alt and alt != A1: A1 = alt               ; every later read of A1 is the
                                                 ; slot, now the worn record
    FUN_00627910(A1, unit, 1)                    ; stats on at layer 1
    lo_base = FUN_00625480(unit, P2, 0); hi_base = FUN_00625480(unit, P3, 0)
    if alt: FUN_00627910(A1, unit, layer) — the word the finder stored
    else:   FUN_006277f0(A1, unit)               ; stats back off instead
    raw_lo = FUN_006253b0(unit, P2, 0); raw_hi = FUN_006253b0(unit, P3, 0)
    blue when either raw is signed-below its base — then hi clamps to lo
    (max at least min), the comparison having run on the pre-clamp value
    bonus stat 0x110: read via FUN_00625480; when nonzero, the stat table at
    [0x744304] must hold more rows than the id and its param word must not be
    -0x15840, and [A1+0x1c] must be nonzero: FUN_0061c100(block, &slot) then
    FUN_0065ca30(value, answer, slot, 0, 0, 0); the decode adds to hi and
    raises blue when it is nonzero
    bonus stat 0x111: same shape with -0x15984; the decode's FUN_00483360 call
    gets ECX = the running hi, EDX = the decode and 100 on the stack (ret 4);
    its answer is added to hi while blue tests the decode itself
    *out_lo keeps lo_base — untouched by any bonus; *out_hi takes the result

## The oracle

Each case plants the records (their +0x1c block pointers), the stat table at
[0x744304], DAT_007bcbf4 and three out words behind sentinels. Every callee is
hooked — the finder answers a scripted record and stores the scripted layer
word, the two stat readers answer per-id scripts, env_phase_type and
stat_param_decode answer from lists, FUN_00483360 records ECX/EDX and its stack
word and answers one value. Twelve fixed cases cover a null record (nothing
queried), swapped stat ids, the blue comparisons dropped, the clamp run before
the comparisons, the worn twin's record ignored for later reads, the no-twin
path re-applying instead of stripping, the row-count gate off by one, the param
sentinel check dropped, blue raised from the scaled answer instead of the
decode, out_lo carrying a bonus, the defaults not written on an early return
and the scale call fed the min instead of the running max; random padding
varies every script, including negative values and twins equal to the record.
The comparison is the ordered event log, the post-call ESP and the three out
words. Each defect diverges on a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x485240
LAYER_FIND = 0x625820            # (global, &layer), ret 8
APPLY = 0x627910                 # (record, unit, layer), ret 0xc
STRIP = 0x6277F0                 # (record, unit), ret 8
STAT_VALUE = 0x625480            # unit_stat_value(unit, stat, layer), ret 0xc
RAW_VALUE = 0x6253B0             # the other stat read, ret 0xc
ENV_PHASE = 0x61C100             # env_phase_type(block, &slot), ret 8
DECODE = 0x65CA30                # stat_param_decode(value, answer, slot, 0,0,0)
SCALE = 0x483360                 # (ECX running hi, EDX decode, 100), ret 4

DAT_PTR_GLOBAL = 0x7BCBF4        # the finder's first argument
STAT_TABLE = 0x744304            # points at the planted row table
TABLE_ROWS_OFF = 0xBD4           # +0xbd4: the row count, gate is a strict >
TABLE_PARAM_OFF = 0xBCC          # +0xbcc: skipped when -0x15840 / -0x15984
RECORD_BLOCK_OFF = 0x1C          # the record's block pointer

CALL_LIMIT = 20000
MASK = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
OUT_SENTINEL = 0xA5A5B6C7        # the out words before a run
BLUE_SENTINEL = 0xC0FFEE11       # the blue word until something raises it
LO_DEFAULT, HI_DEFAULT = 1, 2    # the words written before any check

STAT_MIN_DAMAGE, STAT_MAX_DAMAGE = 0x15, 0x16     # the caller's stat pairs
STAT_SEC_MIN, STAT_SEC_MAX = 0x17, 0x18
STAT_THROW_MIN, STAT_THROW_MAX = 0x9F, 0xA0
BONUS_STAT_A, BONUS_STAT_B = 0x110, 0x111
PARAM_A, PARAM_B = -0x15840, -0x15984             # the two skip sentinels

CLAIMS = ("null_record_still_queries", "swapped_stat_ids",
          "blue_from_raw_compare_dropped", "clamp_before_compare",
          "equipped_swap_ignored", "no_alt_still_reapplies",
          "cap_gate_off_by_one", "param_word_check_dropped",
          "blue_from_scaled_not_bonus", "out_min_includes_bonuses",
          "defaults_untouched_on_early_return", "scale_uses_min_not_max")

mutation = None


class CaseFailure(Exception):
    pass


def s32(word):
    """A recorded word as the signed comparisons of game.exe read it."""
    return word - 0x100000000 if word >= 0x80000000 else word


def fixed_specs():
    """The twelve shapes, each diverging on one planted defect."""
    base = {"record": True, "unit": True, "alt": False}
    return [
        # 1: a null record — nothing is queried, the outs keep {1, 2}.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, "record": False,
         "unit": True, "alt": False,
         "stats": {STAT_MIN_DAMAGE: 7, STAT_MAX_DAMAGE: 9}, "raws": {}},
        # 2: the two stat ids are read in order; swapping them shows.
        {"p2": STAT_SEC_MIN, "p3": STAT_SEC_MAX, **base,
         "stats": {STAT_SEC_MIN: 7, STAT_SEC_MAX: 9}, "raws": {}},
        # 3: the raw comparisons are this case's only blue source.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 10, STAT_MAX_DAMAGE: 20},
         "raws": {STAT_MIN_DAMAGE: 4, STAT_MAX_DAMAGE: 30}},
        # 4: hi clamps to lo after the comparisons; only the flag diverges.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 5, STAT_MAX_DAMAGE: 3},
         "raws": {STAT_MIN_DAMAGE: 6, STAT_MAX_DAMAGE: 4}},
        # 5: the worn twin replaces the record for every later read.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base, "alt": True,
         "stats": {STAT_MIN_DAMAGE: 1, STAT_MAX_DAMAGE: 2, BONUS_STAT_A: 5},
         "raws": {}, "layer_word": 6, "env_answers": [(0x30, -7)],
         "decode_answers": [3], "scale_answer": 0},
        # 6: no twin found — the stats are stripped, not re-applied.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 1, STAT_MAX_DAMAGE: 2}, "raws": {}},
        # 7: the row-count gate is a strict greater; cap == id skips it.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 1, STAT_MAX_DAMAGE: 2, BONUS_STAT_B: 6},
         "raws": {}, "table_cap": BONUS_STAT_B, "table_param": 0x1234,
         "env_answers": [(0x30, -7)], "decode_answers": [3], "scale_answer": 2},
        # 8: the param word equal to -0x15840 skips the first bonus block.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 1, STAT_MAX_DAMAGE: 2, BONUS_STAT_A: 8},
         "raws": {}, "table_cap": 0x400, "table_param": PARAM_A},
        # 9: blue tests the decode; the scaled answer is zero here and the raws
        # sit above both bases so they raise nothing.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 1, STAT_MAX_DAMAGE: 2, BONUS_STAT_B: 6},
         "raws": {STAT_MIN_DAMAGE: 5, STAT_MAX_DAMAGE: 9},
         "table_cap": 0x400, "table_param": 0x1234,
         "env_answers": [(0x31, -8)], "decode_answers": [9], "scale_answer": 0},
        # 10: out_lo keeps lo_base even when a bonus moves hi.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 4, STAT_MAX_DAMAGE: 6, BONUS_STAT_A: 5},
         "raws": {}, "table_cap": 0x400, "table_param": 0x1234,
         "env_answers": [(0x30, -7)], "decode_answers": [3], "scale_answer": 0},
        # 11: a null unit still writes the defaults {1, 2} first.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, "record": True,
         "unit": 0, "alt": False,
         "stats": {STAT_MIN_DAMAGE: 7, STAT_MAX_DAMAGE: 9}, "raws": {}},
        # 12: the scale call is fed the running hi (moved by bonus A), not lo.
        {"p2": STAT_MIN_DAMAGE, "p3": STAT_MAX_DAMAGE, **base,
         "stats": {STAT_MIN_DAMAGE: 4, STAT_MAX_DAMAGE: 6, BONUS_STAT_A: 5,
                   BONUS_STAT_B: 7},
         "raws": {}, "table_cap": 0x400, "table_param": 0x1234,
         "env_answers": [(0x30, -7), (0x31, -8)], "decode_answers": [3, 4],
         "scale_answer": 2},
    ]


def random_spec(rnd):
    """Random pairs: caller stat ids or arbitrary ones, signed values, twins
    equal to the record or not, blocks missing, gates both ways."""
    pair = rnd.choice([(STAT_MIN_DAMAGE, STAT_MAX_DAMAGE),
                       (STAT_SEC_MIN, STAT_SEC_MAX),
                       (STAT_THROW_MIN, STAT_THROW_MAX),
                       (rnd.randrange(1, 0x10F), rnd.randrange(1, 0x10F))])
    stats = {pair[0]: rnd.choice([rnd.randrange(-20, 40), rnd.randrange(0, 30)]),
             pair[1]: rnd.choice([rnd.randrange(-20, 40), rnd.randrange(0, 30)])}
    for stat in (BONUS_STAT_A, BONUS_STAT_B):
        if rnd.random() < 0.6:
            stats[stat] = rnd.choice([rnd.randrange(1, 12), 0, rnd.randrange(-9, -1)])
    return {"p2": pair[0], "p3": pair[1],
            "record": rnd.random() < 0.85, "unit": rnd.random() < 0.85 or 0,
            "alt": rnd.random() < 0.6,
            "stats": stats,
            "raws": {pair[0]: rnd.randrange(-5, 30), pair[1]: rnd.randrange(-5, 30)},
            "table_cap": rnd.choice([rnd.randrange(0x100, 0x800),
                                     BONUS_STAT_A, BONUS_STAT_B + 1]),
            "table_param": rnd.choice([rnd.randrange(-0x20000, 0x20000), PARAM_A]),
            "layer_word": rnd.randrange(0, 9),
            "env_answers": [(rnd.randrange(0x10, 0x40), rnd.randrange(-9, 9))
                            for _ in range(2)],
            "decode_answers": [rnd.randrange(-6, 15) for _ in range(2)],
            "scale_answer": rnd.randrange(-20, 40)}


def plan(spec, unit, record, alt, blocks):
    """The full expectation: the ordered events plus the three end words."""
    p2, p3 = spec["p2"], spec["p3"]
    stats, raws = spec["stats"], spec["raws"]
    lo_key, hi_key = (p3, p2) if mutation == "swapped_stat_ids" else (p2, p3)
    events = []

    def query(key):
        events.append(("stat_value", unit & MASK, key & MASK, 0))
        return s32(stats.get(key, 0) & MASK)

    if record == 0 or unit == 0:
        if mutation == "null_record_still_queries" and record == 0:
            lo = query(lo_key)
            hi = query(hi_key)
            return events, (lo & MASK, hi & MASK, BLUE_SENTINEL)
        if mutation == "defaults_untouched_on_early_return" and unit == 0:
            return events, (OUT_SENTINEL, OUT_SENTINEL, BLUE_SENTINEL)
        return events, (LO_DEFAULT & MASK, HI_DEFAULT & MASK, BLUE_SENTINEL)

    worn = alt if (alt != 0 and alt != record) else record
    call_record = record if mutation == "equipped_swap_ignored" else worn
    block_record = call_record
    events.append(("layer_find", spec.get("global_word", 0x7D0000) & MASK))
    events.append(("apply", call_record & MASK, unit & MASK, 1))
    lo_base = query(lo_key)
    hi_base = query(hi_key)
    if alt != 0:
        layer_arg = spec.get("layer_word", 5) & MASK
        events.append(("apply", call_record & MASK, unit & MASK, layer_arg))
    elif mutation == "no_alt_still_reapplies":
        events.append(("apply", record & MASK, unit & MASK, 0))
    else:
        events.append(("strip", record & MASK, unit & MASK))

    events.append(("raw_value", unit & MASK, p2 & MASK, 0))
    events.append(("raw_value", unit & MASK, p3 & MASK, 0))
    blue = False
    hi_now = hi_base
    lo_out = lo_base
    if mutation == "clamp_before_compare":
        if hi_now <= lo_base:
            hi_now = lo_base
        blue = (s32(raws.get(lo_key, 0) & MASK) < lo_base
                or s32(raws.get(hi_key, 0) & MASK) < hi_now)
    elif mutation == "blue_from_raw_compare_dropped":
        blue = False                                    # the comparisons gone
        if hi_now <= lo_base:
            hi_now = lo_base
    else:
        blue = (s32(raws.get(p2, 0) & MASK) < lo_base
                or s32(raws.get(p3, 0) & MASK) < hi_base)
        if hi_now <= lo_base:
            hi_now = lo_base

    env_idx = dec_idx = 0
    for stat_id, param_skip in ((BONUS_STAT_A, PARAM_A), (BONUS_STAT_B, PARAM_B)):
        value = query(stat_id)
        if s32(value & MASK) == 0:
            continue
        cap = s32(spec.get("table_cap", 0x800) & MASK)     # check_one's default too
        param = s32(spec.get("table_param", 0x4321) & MASK)   # check_one's default
        gate = cap >= stat_id if mutation == "cap_gate_off_by_one" else cap > stat_id
        if not gate:
            continue
        if mutation != "param_word_check_dropped" and param == param_skip:
            continue
        block = blocks.get(block_record, 0) & MASK
        if block == 0:
            continue
        env_list = spec.get("env_answers", [(0x30, 0)])     # check_one's defaults
        dec_list = spec.get("decode_answers", [0])
        env_ret, env_out = env_list[env_idx % len(env_list)]
        env_idx += 1
        events.append(("env_phase", block))
        decode = s32(dec_list[dec_idx % len(dec_list)] & MASK)
        dec_idx += 1
        events.append(("decode", value & MASK, env_ret & MASK, env_out & MASK))
        if stat_id == BONUS_STAT_A:
            hi_now += decode
            if mutation == "out_min_includes_bonuses":
                lo_out += decode
            raised = decode != 0
        else:
            scaled = s32(spec.get("scale_answer", 0) & MASK)
            feed = lo_base if mutation == "scale_uses_min_not_max" else hi_now
            events.append(("scale", feed & MASK, 100, decode & MASK))
            hi_now += scaled
            raised = scaled != 0 if mutation == "blue_from_scaled_not_bonus" \
                else decode != 0
        blue = blue or raised

    end = (lo_out & MASK, hi_now & MASK, 1 if blue else BLUE_SENTINEL)
    return events, end


def check_one(machine, rig, spec):
    """Plant one case, run the function and compare log, ESP and out words."""
    mu = machine.mu
    unit = machine.alloc(0x20) if spec.get("unit") is True else int(spec.get("unit", 0))
    record = machine.alloc(0x20) if spec.get("record") is True \
        else int(spec.get("record", 0))
    alt = machine.alloc(0x20) if spec.get("alt") is True else int(spec.get("alt", 0))
    blocks = {}
    for rec in (record, alt):
        if rec:
            block = machine.alloc(8)
            mu.mem_write(rec + RECORD_BLOCK_OFF, block.to_bytes(4, "little"))
            blocks[rec] = block
    out_words = [machine.alloc(4) for _ in range(3)]
    for addr in out_words:
        mu.mem_write(addr, OUT_SENTINEL.to_bytes(4, "little"))
    mu.mem_write(out_words[2], BLUE_SENTINEL.to_bytes(4, "little"))
    table = machine.alloc(0xC00)
    cap = spec.get("table_cap", 0x800) & MASK
    param = spec.get("table_param", 0x4321) & MASK
    mu.mem_write(table + TABLE_ROWS_OFF, cap.to_bytes(4, "little"))
    mu.mem_write(table + TABLE_PARAM_OFF, param.to_bytes(4, "little"))
    machine.w32(STAT_TABLE, table)
    global_word = spec.get("global_word", 0x7D0000) & MASK
    machine.w32(DAT_PTR_GLOBAL, global_word)

    rig.log = []
    rig._env_idx = rig._dec_idx = 0
    rig.unit, rig.record, rig.alt = unit, record, alt
    rig.blocks, rig.stats, rig.raws = blocks, spec["stats"], spec["raws"]
    rig.layer_word = spec.get("layer_word", 5) & MASK
    rig.env_answers = list(spec.get("env_answers", [(0x30, 0)]))
    rig.decode_answers = list(spec.get("decode_answers", [0]))
    rig.scale_answer = spec.get("scale_answer", 0) & MASK
    rig.alt_return = alt

    machine.call(FUNC, record, spec["p2"], spec["p3"], out_words[0], out_words[1],
                 out_words[2], regs={"EAX": unit}, limit=CALL_LIMIT)

    events, ends = plan(spec, unit, record, alt, blocks)
    if tuple(rig.log) != tuple(events):
        raise CaseFailure(f"log {rig.log}, expected {events}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"post-call ESP {esp:#x}, expected {SP_INIT:#x}")
    for name, addr, want in zip(("lo", "hi", "blue"), out_words, ends, strict=True):
        got = machine.r32(addr) & MASK
        if got != want:
            raise CaseFailure(f"out {name} is {got:#x}, expected {want:#x}")


class Rig:
    """One emulator with every callee hooked; nothing runs for real."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.blocks = {}
        self.stats = {}
        self.raws = {}
        self.alt_return = 0
        machine.hook(LAYER_FIND, self.layer_find, 2)
        machine.hook(APPLY, self.apply, 3)
        machine.hook(STRIP, self.strip, 2)
        machine.hook(STAT_VALUE, self.stat_value, 3)
        machine.hook(RAW_VALUE, self.raw_value, 3)
        machine.hook(ENV_PHASE, self.env_phase, 2)
        machine.hook(DECODE, self.decode, 6)
        machine.hook(SCALE, self.scale, 1)

    def layer_find(self, machine):
        self.log.append(("layer_find", machine.arg(0) & MASK))
        slot = machine.arg(1) & MASK
        if slot:
            mu_write(machine, slot, self.layer_word)
        return self.alt_return & MASK

    def apply(self, machine):
        self.log.append(tuple(["apply"] + [machine.arg(i) & MASK for i in range(3)]))
        return 0

    def strip(self, machine):
        self.log.append(tuple(["strip"] + [machine.arg(i) & MASK for i in range(2)]))
        return 0

    def stat_value(self, machine):
        args = tuple(machine.arg(i) & MASK for i in range(3))
        self.log.append(("stat_value", *args))
        return self.stats.get(args[1], 0) & MASK

    def raw_value(self, machine):
        args = tuple(machine.arg(i) & MASK for i in range(3))
        self.log.append(("raw_value", *args))
        return self.raws.get(args[1], 0) & MASK

    def env_phase(self, machine):
        block, slot = machine.arg(0) & MASK, machine.arg(1) & MASK
        self.log.append(("env_phase", block))
        ret, out = self.env_answers[self._env_idx % len(self.env_answers)]
        self._env_idx += 1
        if slot:
            mu_write(machine, slot, out & MASK)
        return ret & MASK

    def decode(self, machine):
        args = tuple(machine.arg(i) & MASK for i in range(3))
        self.log.append(("decode", *args))
        answer = self.decode_answers[self._dec_idx % len(self.decode_answers)]
        self._dec_idx += 1
        return answer & MASK

    def scale(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX) & MASK
        edx = machine.mu.reg_read(UC_X86_REG_EDX) & MASK
        self.log.append(("scale", ecx, machine.arg(0) & MASK, edx))
        return self.scale_answer & MASK


def mu_write(machine, addr, value):
    machine.mu.mem_write(addr, (value & MASK).to_bytes(4, "little"))


def check(machine, count, seed):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(seed)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state["rig"], spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then
    each planted defect on a fresh machine)."""
    global mutation
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count, args.seed)} cases "
          "for FUN_00485240 damage_pair_stats")
    if args.mutation_check:
        for name in CLAIMS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count, args.seed)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()