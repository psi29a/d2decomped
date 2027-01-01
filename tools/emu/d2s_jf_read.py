# SPDX-License-Identifier: GPL-3.0-or-later
r"""d2s_jf_read against game.exe (FUN_0056ac10).

    cd tools/emu && .venv/bin/python d2s_jf_read.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0056ac10

FUN_0056ac10 (0x56ac10..0x56acd7, `RET 0x14` — five stack words) reads the
save's "jf" record in the PlrSave2.cpp loader chain: ECX a save context whose
+0x70 word (the expansion gate d2s-save-write.md:56 describes admitting the
"jf"/"kf" writers) must be non-zero; arg1 the unit the record belongs to,
arg2 a cell holding the cursor pointer, arg3 the buffer end, arg4 a record
word forwarded on, and arg5 an optional error word. The function reads the tag
word at the cursor — it must be `0x666a`, "jf" of hireling.md's save layout
("after the corpse list ... writes 'jf'"), with fewer than two bytes left at
the cursor refused — and a wrong tag answers 0x16 and stores 0x65 in arg5. The
tag's two bytes are skipped, then `FUN_0056a7e0` (the same save record reader
the chain calls directly before it; `RET 0x14`: its position slot, the end,
the record word, 0 and an out value slot) continues the parse from the skipped
cursor; a nonzero answer there answers 0x16 with that out value stored in
arg5. With a unit present and the reader's answer zero, the chain runs
FUN_0055df00 (`RET 8`), the ItemMode stub FUN_0055f4f0 (stubs.md) and the unit
death test FUN_005541b0; a passing test asks `unit_max_lifestat` (FUN_00625d10,
`RET 4`) and sets the unit's life stat to that maximum through FUN_00627260's
`RET 0x10`, whose fourth word is the death result left on the stack by the
max-lifestat call's argument layout. Any path that reaches the tail writes the
position slot back through arg2 and answers 0; the sole caller is
`0056b32d -> 0056ac10` inside FUN_0056b180 (XrefsTo, measured 2026-12-27),
which feeds it its cursor cell and the unit `FUN_0056aa50` returned.

## Oracle

The context, the holder and error cells and a tagged buffer are planted per
case; every helper is hooked as a scripted black box: the record reader logs
its registers, its words and the position it is handed while writing its
planned position advance into its
position slot and its out value into the out slot (both then show up through
the holder and error cells, so a wrong frame or nstack cannot hide), the death
test answers a planned value, and the stat pair logs the four words it
receives. A pure Python model recomputes the event log, the answer EAX, the
holder cell's post-run word, the error cell's, EBX/EDI restoration and ESP
balance. Fixed cases cover all-good success with life restored, the closed
gate, a buffer too short, the exact-fit boundary (two bytes left is admitted),
a wrong tag with and without an error cell, a null unit, the reader failing
with and without an error cell, and a dead-unit skip of the stat pair; ten
model-only mutants diverge on those fixed cases, so each is caught at
`--mutation-check`'s default count and at `--count 1`.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x56AC10              # d2s_jf_read: ECX the save context, RET 0x14 (five stack words)
TAG = 0x666A                 # "jf" of hireling.md's save layout
ERR_WORD = 0x65              # what a wrong tag stores in the error cell
ERR_CODE = 0x16              # every failure answer (the chain treats it as an error)
SENTINEL = 0xDEADBEEF        # the plant() value of both cells: untouched shows up here
READER_F = 0x56A7E0          # the save record reader, RET 0x14: five stack words
DF00_F = 0x55DF00            # RET 8 after a FUN_0055dbc0 forwarding call
ITEM_MODE_F = 0x55F4F0       # the ItemMode stub (stubs.md), RET 4
DEATH_F = 0x5541B0           # the unit death test, plain RET (names.tsv's evidence rows)
MAX_LIFE_F = 0x625D10        # unit_max_lifestat (names.tsv), RET 4
SET_STAT_F = 0x627260        # RET 0x10: unit, stat, value and the leftover death word
OFF_GATE = 0x70              # the context's expansion gate word
D_EBX = 0xB3E8C0DE           # sentinels the function saves and restores on every path
D_EDI = 0xD1DA24D0
BUF_SIZE = 0x100
CALL_LIMIT = 400             # the function plus its hooked helpers is well under this


def dword(value):
    return struct.pack("<I", value & 0xFFFFFFFF)


class Rig:
    """One emulator running the jf record read with its six helpers hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.plan = None      # the current case's scripted helper answers
        machine.hook(READER_F, self.on_reader, 5)    # ret 0x14: five pushed words
        machine.hook(DF00_F, self.on_df00, 2)        # ret 8
        machine.hook(ITEM_MODE_F, self.on_item_mode, 1)   # ret 4
        machine.hook(DEATH_F, self.on_death, 0)
        machine.hook(MAX_LIFE_F, self.on_max_life, 1)     # ret 4
        machine.hook(SET_STAT_F, self.on_set_stat, 4)     # ret 0x10: four words

    def on_reader(self, current):
        """FUN_0056a7e0: ECX the context, EDX the unit; stack &pos, end, word, 0, out slot."""
        self.events.append(("read", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX),
                            current.r32(current.arg(0)),
                            current.arg(1), current.arg(2), current.arg(3)))
        current.mu.mem_write(current.arg(0), dword(self.plan["pos_new"]))    # the advance
        current.mu.mem_write(current.arg(4), dword(self.plan["out_value"]))   # the out slot
        return self.plan["reader_answer"]

    def on_df00(self, current):
        """FUN_0055df00: ECX the context, EDX the unit, two zero words."""
        self.events.append(("df00", current.mu.reg_read(UC_X86_REG_ECX),
                            current.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def on_item_mode(self, current):
        """The ItemMode stub: ECX the context."""
        self.events.append(("item_mode", current.mu.reg_read(UC_X86_REG_ECX)))
        return 0

    def on_death(self, current):
        """FUN_005541b0: ECX the unit; answers the planned death result."""
        self.events.append(("death", current.mu.reg_read(UC_X86_REG_ECX)))
        return self.plan["death"]

    def on_max_life(self, current):
        """unit_max_lifestat: its one stack word is the unit."""
        self.events.append(("max_life", current.arg(0)))
        return self.plan["max_life"]

    def on_set_stat(self, current):
        """FUN_00627260: unit, stat, value and the leftover death result word."""
        self.events.append(("set_stat", current.arg(0), current.arg(1),
                            current.arg(2), current.arg(3)))
        return 0

    def prepare(self, case):
        """Plant this case's context, cells and tagged buffer; return the addresses."""
        machine = self.machine
        context = machine.alloc(0x100)
        machine.w32(context + OFF_GATE, case["gate"])
        cursor = machine.alloc(BUF_SIZE) + 0x40
        end = cursor + case["space"]                  # the bytes left at the cursor
        machine.mu.mem_write(cursor, dword(case["tag"]))
        holder = machine.put(struct.pack("<I", SENTINEL))
        machine.w32(holder, cursor)                   # arg2's cell holds the cursor pointer
        err_cell = machine.put(struct.pack("<I", SENTINEL))
        return {"context": context, "cursor": cursor, "end": end,
                "holder": holder, "err": err_cell}


def model(case, addrs, mutation=None):
    """What the real function must do on this case's planted inputs (or a mutant's wrong logic)."""
    events = []
    holder_word = addrs["cursor"]          # untouched unless the tail writes it
    err_word = SENTINEL                    # the plant() value shows an untouched cell

    def done(answer):
        return {"events": tuple(events), "eax": answer,
                "holder": holder_word, "err": err_word}

    if case["gate"] == 0:
        return done(0)
    room = addrs["end"] - addrs["cursor"]
    too_short = room < 2 if mutation != "exact_fit_refused" else room <= 2
    if too_short:
        return done(0)
    wrong_tag = (False if mutation == "tag_forced" else case["tag"] != TAG)
    if wrong_tag:
        if not case["err_null"]:
            err_word = 0x66 if mutation == "err_code_wrong" else ERR_WORD
        return done(ERR_CODE)
    position = (addrs["cursor"] if mutation == "skip_forgets_two_bytes"
                else addrs["cursor"] + 2)

    unit = case["unit"]
    if unit == 0:
        if mutation != "unit_null_skips_write":
            holder_word = position
        return done(0)

    events.append(("read", addrs["context"], unit, position, addrs["end"], case["word"], 0))
    if case["reader_answer"]:
        if not case["err_null"]:
            err_word = (position if mutation == "a7e0_failure_writes_cursor"
                        else case["out_value"])
        return done(ERR_CODE)
    holder_word = case["pos_new"]

    events.append(("df00", addrs["context"], unit))
    events.append(("item_mode", addrs["context"]))
    death = case["death"]
    events.append(("death", unit))
    run_stats = (death == 0) if mutation != "death_gate_inverted" else (death != 0)
    if run_stats:
        events.append(("max_life", unit))
        stat_id = 7 if mutation == "stat_id_wrong" else 6
        value, extra = (case["max_life"], death)
        if mutation == "set_stat_words_swapped":
            value, extra = death, case["max_life"]
        expected = ("set_stat", unit, stat_id, value)
        events.append(expected if mutation == "death_word_dropped" else expected + (extra,))
    return done(0)


def run(rig, case, addrs):
    """Call once on the prepared cells and read the post-run facts."""
    machine = rig.machine
    rig.events = []
    rig.plan = case
    machine.call(FUNC, case["unit"], addrs["holder"], addrs["end"], case["word"],
                 0 if case["err_null"] else addrs["err"],
                 ecx=addrs["context"], limit=CALL_LIMIT,
                 regs={"ebx": D_EBX, "edi": D_EDI})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {"events": tuple(rig.events),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "holder": machine.r32(addrs["holder"]),
            "err": machine.r32(addrs["err"]),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def fixed_cases():
    def case(name, **over):
        base = dict(gate=1, tag=TAG, space=0x40, unit=0x77770000, word=0x12345678,
                    err_null=False, reader_answer=0, pos_new=0x31337777,
                    out_value=0x22220002, death=0, max_life=0xABCD)
        base.update(over)
        return dict(name=name, **base)

    return [
        case("all_good"),
        case("closed_gate", gate=0),
        case("buffer_too_short", space=1),
        case("exact_fit", space=2, unit=0),
        case("bad_tag", tag=0x666B),
        case("bad_tag_null_err", tag=0x6667, err_null=True),
        case("unit_null", unit=0),
        case("reader_fails", reader_answer=3),
        case("reader_fails_null_err", reader_answer=1, err_null=True),
        case("dead_unit_skips_stats", death=1),
    ]


def random_case(rng):
    return dict(name="random", gate=rng.randrange(2), tag=rng.choice((TAG, TAG, 0x666B)),
                space=rng.choice((0, 1, 2, 3, 8, 0x40)), unit=rng.choice((0, 0x77770000)),
                word=rng.randrange(1 << 32), err_null=rng.random() < 0.3,
                reader_answer=rng.choice((0, 0, 0, 1, 2)), pos_new=rng.randrange(1 << 32),
                out_value=rng.randrange(1 << 32), death=rng.randrange(2),
                max_life=rng.randrange(1 << 16))


MUTATIONS = [
    "exact_fit_refused",          # the boundary check refuses two bytes left (JA becomes JAE)
    "tag_forced",                 # every tag is treated as "jf" and the compare never fires
    "err_code_wrong",             # a wrong tag stores 0x66 instead of 0x65
    "skip_forgets_two_bytes",     # the position stays at the cursor, skipping no tag bytes
    "unit_null_skips_write",      # the null-unit path leaves the holder cell untouched
    "a7e0_failure_writes_cursor", # the reader's failure stores the position, not its out value
    "death_gate_inverted",        # the stat pair runs for a dead unit instead of a living one
    "stat_id_wrong",              # stat 7 (maxhp) is set instead of stat 6 (life)
    "set_stat_words_swapped",     # the max-life value and the death word trade places
    "death_word_dropped",         # the leftover death word never reaches the last call
]

FRAME = emu.STACK + emu.STACK_SIZE - 0x1000


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases; returns the first difference or None."""
    rng = random.Random(seed)
    cases = list(FIXED)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        addrs = rig.prepare(case)          # fresh cells per run: no state carries over
        want_model = model(case, addrs, mutation)
        got = run(rig, case, addrs)
        if got["events"] != want_model["events"]:
            return (f"case {number} ({case['name']}): events\n"
                    f"  got      {got['events']!r}\n  expected {want_model['events']!r}")
        if got["eax"] != want_model["eax"]:
            return (f"case {number} ({case['name']}): EAX {got['eax']:#x}, "
                    f"expected {want_model['eax']:#x}")
        if got["holder"] != want_model["holder"]:
            return (f"case {number} ({case['name']}): holder {got['holder']:#x}, "
                    f"expected {want_model['holder']:#x}")
        if not case["err_null"] and got["err"] != want_model["err"]:
            return (f"case {number} ({case['name']}): error word {got['err']:#x}, "
                    f"expected {want_model['err']:#x}")
        if got["ebx"] != D_EBX or got["edi"] != D_EDI:
            return (f"case {number} ({case['name']}): EBX/EDI came back "
                    f"{got['ebx']:#x}/{got['edi']:#x}")
        if got["esp"] != FRAME:
            return f"case {number}: ESP {got['esp']:#x}, expected {FRAME:#x}"
    return None


FIXED = fixed_cases()


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, default=None,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()