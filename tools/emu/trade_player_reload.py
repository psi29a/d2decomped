#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
"""FUN_00566CC0: reload a trade backup onto the player (strip, items, gold).

# gaps-runs: 00566cc0

    cd tools/emu && .venv/bin/python trade_player_reload.py \
        --exe ../../../deps/bin/game.exe --mutation-check

The reading (Ghidra `Disasm 0x566cc0 0x566d90`, 2026-12-24) is: a fastcall that
takes **ECX** the player unit and **EDX** a record, no stack argument, plain
RET. It calls `FUN_006221a0` (player_data) on the unit — a null answer is the
assert of line 0x880 then exit(-1) — then runs twelve times over counters
1..12 calling the empty stub `FUN_0063be30` (`RET 8`, inventory.md:56) with
the dword at record+0x60 and the counter. Next it reads player data +0x5c, the
trade backup record (a null answer is the assert of line 0x888 then exit(-1)),
sends `FUN_00540e60(unit, record, 9, 0)` (the event clear its callers in
ai-control.md and collision.md use), and reads the backup's items in with
`FUN_005337f0` — size from backup+4, the words 0x60, 0x2000 and mode 0, and a
frame out-word, the same reader the other three list readers call (weapon-
switch.md:179). Then `unit_stat_value(record, 0xe, 0)` reads the record's gold;
when it is above zero and the word at record+0x10 is neither 0 nor 0x11, the
gold is restored through the capped add form `FUN_0053ff00` (stats.md:54):
first −the current gold, then the backup's +0x10, the gold trade_backup_make
saved there (names.tsv). Both ends restore EBX/ESI/EDI; EAX keeps the last
callee's answer. Its one call site is `FUN_005678f0` (trade_restore) at
0x5679cb, where the record is `[EDI+0x60]` and the player-frontier.md:150
reading is "the player stripped and its items re-read from the backup". What
the record itself is stays mechanical here: only its +0x60, +0x10 and the
stat/gold uses are traced. Re-check with

    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
        -scriptPath tools/ghidra/scripts -postScript Disasm 0x566cc0 0x566d90 /tmp/d.txt

Every callee but the frame math is a recorded stand-in, so the events are the
claim; the planted backup words (+4 size against a +8 decoy, +0x10 gold against
a +0x14 decoy) make each offset check observable. The TBL/inventory data the
real function would touch lives in MPQs this machine has none of.

Checks game.exe only: no d2d counterpart can be claimed yet — player-frontier.md
lists trade_restore's family as "no counterpart (no trade)".
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "stub_counter_start_zero",
    "stub_loop_count_off",
    "event9_type_wrong",
    "load_size_offset_wrong",
    "load_cap_wrong",
    "stat_id_wrong",
    "type_gate_missing",
    "gold_gate_includes_zero",
    "negation_missing",
    "saved_offset_wrong",
    "unit_assert_line_wrong",
    "backup_assert_line_wrong",
)

FUNC = 0x566CC0
NAME = "trade_player_reload"
PLAYER_DATA = 0x6221A0            # player_data: ECX unit, its +0x14 (names.tsv)
EMPTY_STUB = 0x63BE30             # RET 8, nothing done (inventory.md:56)
EVENT_CLEAR = 0x540E60            # the event clear of ai-control.md / collision.md
ITEM_LOAD = 0x5337F0              # the list reader with mode 0 (weapon-switch.md:179)
STAT_READ = 0x625480              # unit_stat_value(unit, stat id, layer)
GOLD_ADD = 0x53FF00               # the capped add form (stats.md:54, bugs.md 50)
ASSERT_CALLER = 0x408090          # returns its answer; the pushes are cleaned by ADD ESP
ERROR_REPORT = 0x408A60           # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09           # ends emulation for real via Fatal below
UNIT_ASSERT_LINE = 0x880          # a null player_data answer (PlrTrade.cpp)
BACKUP_ASSERT_LINE = 0x888        # a null trade backup at player data +0x5c
ERROR_FILE = 0x6CC837             # the empty string the report reads
ASSERT_ANSWER = 0x1A1A1A1A        # what the assert hook hands back to the report

STUB_CALLS = 12                   # counters 1..12 (CMP EDI,0xd; JL)
RECORD_SLOT = 0x60                # the dword handed to every empty stub
TYPE_WORD = 0x10                  # record+0x10: neither 0 nor 0x11 restores the gold
GOLD_STAT = 0xE                   # unit_stat_value / FUN_0053ff00 stat id
BACKUP_SIZE = 4                   # backup+4, the item bytes' size
BACKUP_GOLD = 0x10                # backup+0x10, the saved gold (trade_backup_make)
ITEM_CAP = 0x2000                 # the third stack word of FUN_005337f0
LOAD_MODE = 0                     # the fourth stack word (weapon-switch.md:179)
ADD_ANSWER = 0x5A5A5A5A           # what every FUN_0053ff00 stand-in returns
UNIT_SIZE = 0x80                  # the planted allocations
RECORD_SIZE = 0x80
DATA_SIZE = 0x80
BACKUP_SIZE_ALLOC = 0x40

SENTINELS = {"ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED}


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


class CaseFailure(Exception):
    pass


class Rig:
    """Every callee recorded; the planted records answer the real reads."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = {}          # gold answers and scripted return values
        machine.hook(PLAYER_DATA, self.on_player_data, 1)   # RET 4: one stack word
        machine.hook(EMPTY_STUB, self.on_stub, 2)
        machine.hook(EVENT_CLEAR, self.on_event_clear, 2)
        machine.hook(ITEM_LOAD, self.on_item_load, 5)
        machine.hook(STAT_READ, self.on_stat_read, 3)
        machine.hook(GOLD_ADD, self.on_gold_add, 1)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def label(self, address):
        """Allocated buffers and the frame out-word become names."""
        for name in ("unit", "record", "player_data", "backup"):
            if address == self.answers.get(name):
                return name
        if address == self.answers.get("out_ptr"):
            return "out"
        return f"{address & 0xFFFFFFFF:#x}"

    def on_player_data(self, machine):
        unit = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        self.events.append(("player_data", self.label(unit), self.label(machine.arg(0))))
        return self.answers["pd_answer"]

    def on_stub(self, machine):
        self.events.append(("empty_stub", machine.arg(0), machine.arg(1)))
        return 0

    def on_event_clear(self, machine):
        unit = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        record = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        self.events.append(("event9", self.label(unit), self.label(record),
                            machine.arg(0), machine.arg(1)))
        return 0

    def on_item_load(self, machine):
        unit = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        record = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        words = [machine.arg(index) for index in range(5)]
        self.events.append(("item_load", self.label(unit), self.label(record),
                            *words[:4], self.label(words[4])))
        return 1

    def on_stat_read(self, machine):
        self.events.append(("stat_read", self.label(machine.arg(0)),
                            machine.arg(1), machine.arg(2)))
        return self.answers["gold"]

    def on_gold_add(self, machine):
        record = machine.mu.reg_read(emu.UC_X86_REG_ECX)   # fastcall: ECX the record
        stat = machine.mu.reg_read(emu.UC_X86_REG_EDX)
        self.events.append(("add_gold", self.label(record), stat, machine.arg(0)))
        return ADD_ANSWER

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return ASSERT_ANSWER

    def on_error(self, machine):
        self.events.append(("error", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        value = machine.arg(0)
        if value >= 0x80000000:
            value -= 1 << 32                       # the only code seen: -1
        self.events.append(("exit", value))
        raise Fatal(value)


class Case:
    """One call: the planted player data, backup record and the scripted answers."""

    def __init__(self, gold=5000, type_word=1, size=0x1E0, saved_gold=7000,
                 decoy_size=0xDEAD, decoy_saved=0xC0FFEE, stub_value=0xBEEFCAFE,
                 pd_null=False, backup_null=False):
        self.gold = gold
        self.type_word = type_word
        self.size = size
        self.saved_gold = saved_gold
        self.decoy_size = decoy_size
        self.decoy_saved = decoy_saved
        self.stub_value = stub_value
        self.pd_null = pd_null
        self.backup_null = backup_null

    def arm(self, machine):
        """Plant the four buffers; everything else is the function's own frame."""
        rig_pointers = {}
        unit = machine.alloc(UNIT_SIZE)
        record = machine.alloc(RECORD_SIZE)
        data = machine.alloc(DATA_SIZE)
        backup = machine.alloc(BACKUP_SIZE_ALLOC)
        machine.w32(unit + 0x14, data)             # player_data reads this for real? no:
        # the stand-in answers, but keeping the field true costs nothing
        machine.w32(data + 0x5C, 0 if self.backup_null else backup)
        machine.w32(record + TYPE_WORD, self.type_word & 0xFFFFFFFF)
        machine.w32(record + RECORD_SLOT, self.stub_value & 0xFFFFFFFF)
        machine.w32(backup + BACKUP_SIZE, self.size & 0xFFFFFFFF)
        machine.w32(backup + 8, self.decoy_size & 0xFFFFFFFF)
        machine.w32(backup + BACKUP_GOLD, self.saved_gold & 0xFFFFFFFF)
        machine.w32(backup + BACKUP_GOLD + 4, self.decoy_saved & 0xFFFFFFFF)
        rig_pointers.update(unit=unit, record=record, player_data=data, backup=backup)
        return unit, rig_pointers


def entry_stack():
    """The ESP machine.call starts FUN_00566CC0 at: no stack argument."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def plan(case, mutation=None):
    """The events, the final EAX and ESP, and the fatal flag a real run must show.

    One expectation bends per claim; every bend is observable on some fixed case.
    """
    counters = range(1, STUB_CALLS + 1)
    if mutation == "stub_counter_start_zero":
        counters = range(0, STUB_CALLS)
    elif mutation == "stub_loop_count_off":
        counters = range(1, STUB_CALLS)
    events = [("player_data", "unit", "record")]
    if case.pd_null:
        line = UNIT_ASSERT_LINE + (1 if mutation == "unit_assert_line_wrong" else 0)
        events += [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
        return events, 0, entry_stack() + 4, True
    for counter in counters:
        events.append(("empty_stub", case.stub_value & 0xFFFFFFFF, counter))
    if case.backup_null:
        line = BACKUP_ASSERT_LINE + (1 if mutation == "backup_assert_line_wrong" else 0)
        events += [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", -1)]
        return events, 0, entry_stack() + 4, True
    event_type = 8 if mutation == "event9_type_wrong" else 9
    events.append(("event9", "unit", "record", event_type, 0))
    size = case.decoy_size if mutation == "load_size_offset_wrong" else case.size
    cap = 0x1000 if mutation == "load_cap_wrong" else ITEM_CAP
    events.append(("item_load", "unit", "record", size & 0xFFFFFFFF, 0x60, cap,
                   LOAD_MODE, "out"))
    stat_id = GOLD_STAT + 1 if mutation == "stat_id_wrong" else GOLD_STAT
    events.append(("stat_read", "record", stat_id, 0))
    eax = case.gold & 0xFFFFFFFF                  # the skip path keeps the answer
    restores = case.gold > 0 and case.type_word not in (0, 0x11)
    if mutation == "type_gate_missing":             # the type words are ignored
        restores = case.gold > 0
    elif mutation == "gold_gate_includes_zero":     # a zero answer still restores
        restores = case.gold >= 0 and case.type_word not in (0, 0x11)
    if restores:
        value = -case.gold if mutation != "negation_missing" else case.gold
        events.append(("add_gold", "record", GOLD_STAT, value & 0xFFFFFFFF))
        saved = case.decoy_saved if mutation == "saved_offset_wrong" else case.saved_gold
        events.append(("add_gold", "record", GOLD_STAT, saved & 0xFFFFFFFF))
        eax = ADD_ANSWER                          # the last add's scripted answer
    return events, eax, entry_stack() + 4, False


def show(events):
    return "[" + ", ".join("(" + ", ".join([event[0]] + [str(v) if isinstance(v, str)
                           else f"{v & 0xFFFFFFFF:#x}" for v in event[1:]]) + ")"
                          for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    unit, pointers = case.arm(machine)
    rig.answers.update({name: address for name, address in pointers.items()})
    rig.answers["out_ptr"] = entry_stack() - 0xC   # the frame out-word at [EBP-8]
    rig.answers["pd_answer"] = 0 if case.pd_null else pointers["player_data"]
    rig.answers["gold"] = case.gold
    want = plan(case, claim)
    try:
        machine.call(FUNC, ecx=unit, edx=pointers["record"],
                     regs=dict(SENTINELS), limit=200000)
        fatal = None
    except Fatal as err:
        fatal = err.value
    mu = machine.mu
    diffs = []
    if rig.events != want[0]:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want[0])}")
    if fatal is not None:
        if not want[3] or fatal != -1:
            diffs.append(f"the run ended exit({fatal:#x}), the model wants "
                         f"{'a non-fatal return' if not want[3] else 'a different one'}")
    else:
        if want[3]:
            diffs.append("the model expected a fatal run but the function returned")
        if mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {mu.reg_read(emu.UC_X86_REG_EIP):#x}")
        if mu.reg_read(UC_X86_REG_EAX) != want[1] & 0xFFFFFFFF:
            diffs.append(f"EAX left at {mu.reg_read(UC_X86_REG_EAX):#x}, "
                         f"the model wants {want[1] & 0xFFFFFFFF:#x}")
        sp = mu.reg_read(UC_X86_REG_ESP)
        if sp != want[2]:
            diffs.append(f"ESP left at {sp:#x}, the model wants {want[2]:#x}")
        registers = {"ebx": UC_X86_REG_EBX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI}
        for name, constant in registers.items():
            got = mu.reg_read(constant)
            if got != SENTINELS[name]:
                diffs.append(f"{name.upper()} left at {got:#x}, the model wants "
                             f"{SENTINELS[name]:#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    return [
        Case(gold=5000),                                        # the plain restore
        Case(gold=0, type_word=1),                              # no gold to subtract
        Case(gold=123, type_word=0),                            # the type gate skips it
        Case(gold=9, type_word=0x11),                           # the other skip value
        Case(gold=-3, type_word=2),                             # a negative answer skips too
        Case(gold=5000, pd_null=True),                        # no player data: fatal 0x880
        Case(gold=5000, backup_null=True),                      # no backup: fatal 0x888
        Case(gold=4321, type_word=5, decoy_size=0xFEEDFACE,     # the decoys are read past
             decoy_saved=0x12345678, saved_gold=111),
        Case(gold=-2147483648, type_word=1),                    # the smallest int skips
        Case(gold=2147483647, type_word=0x11 - 1),              # the largest positive gold
    ]


def random_cases(rng, count):
    """Gold answers, type words and decoys of their own."""
    cases = []
    for _ in range(count):
        if rng.randrange(8) == 0:
            cases.append(Case(gold=rng.randrange(0, 10000), pd_null=True))
        elif rng.randrange(6) == 0:
            cases.append(Case(gold=rng.randrange(0, 10000), backup_null=True))
        else:
            cases.append(Case(
                gold=rng.choice([rng.randrange(-2147483648, 2147483648),
                                 rng.randrange(0, 10), rng.randrange(0, 300000)]),
                type_word=rng.choice([0, 1, 2, 0x11, rng.randrange(0, 0x100)]),
                size=rng.randrange(0, 0x2000),
                saved_gold=rng.randrange(0, 500000),
                decoy_size=rng.randrange(0, 1 << 32),
                decoy_saved=rng.randrange(0, 1 << 32),
                stub_value=rng.randrange(0, 1 << 32)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    state = "no player data" if case.pd_null else ("backupless" if case.backup_null
                                               else f"type {case.type_word:#x}")
    return f"gold {case.gold}, {state}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")
    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()