# SPDX-License-Identifier: GPL-3.0-or-later
r"""skill_state_26_blast against game.exe (FUN_005c8980).

    cd tools/emu && .venv/bin/python skill_state_26_blast.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005c8980

FUN_005c8980 is the state 0x26 hit of the strike family (skills.md "The state 0x26
hit"). Inputs: ECX the game record, EDX the unit and one stack word the level,
with `RET 0x4`.

- `FUN_00553540(game, unit)` gives the unit's target; a null answer returns 0 at
  once, before the disguise walk.
- The body then walks the disguise list of the record behind `[0x744304]` — the
  id words at `+0x17c`, their count a short at `+0x180` (compcode.md:198). Each
  sign-extended id is tested with `FUN_00639df0(unit, id)`; the id must also be
  below the state count at `[0x744304]+0xc4`. A held state's stat list comes
  from `FUN_006256b0(unit, id)`, and stat `0x15e` off that list
  (`FUN_00625d00(list, 0x15e, 0)`) names a skill. A negative skill or one at or
  past `[0x744304]+0xba0` stops that entry.
- A valid skill adds its to-hit — `skill_to_hit` `FUN_006449f0(unit, skill,
  level)` — into a running total, and `skill_row(skill)` `FUN_0045c4b0` gives
  the row whose `+0x1a5` SrcDam byte, when set, replaces the `0x80` default.
- The walk's end zero-fills a `0x70`-byte record through `FUN_00681ef0`, rolls
  `FUN_0057ec10(game, unit, target, total, 0)`, stores the answer's low word at
  record `+4` and `1` at record `+0x60`, and hands the record to `FUN_0057dbf0`
  with the SrcDam byte. The answer is 1 on the walk path, 0 only with no target.

Two callers (XrefsTo, measured 2026-12-28): `FUN_0056ca40` at `0x56ca69`, the
srvstfunc 1 start behind skills.md's "Attack at a spot", and `FUN_005c8ad0` at
`0x5c8b5a`, the Rabies do.

## Oracle

Every callee is a hook: the target lookup, the state test, the stat-list finder,
the stat reader, the row getter, the to-hit and the two hit calls each log their
arguments and answer a value planted per case; the CRT fill clears what it is
asked to. The record behind `[0x744304]` is planted per case with an id-word
table at `+0x17c`, the count at `+0x180`, the state count at `+0xc4`, the
States.txt row block at `+0xbc` and the skill count at `+0xba0`, and each skill
row is a real block with its `+0x1a5` byte set or clear. The model replays the
walk from those planted inputs alone. The observables are the ordered event
list, the `0x70` record words after the call, EAX, and EBX/ESI/EDI/ESP at the
`RET`. Fixed cases cover a null target, a zero count, one entry per skip path, a
negative id word, a SrcDam byte that replaces the default, a walk with two
contributing states and an id the state test drops that still has a list behind
it; random cases re-roll the same inputs. Ten planted defects — `target_gate_dropped`,
`count_ignored`, `id_not_sign_extended`, `state_test_dropped`,
`state_count_test_dropped`, `list_null_ignored`, `skill_negative_ignored`,
`skill_count_test_dropped`, `srdam_default_kept` and `record_flag_wrong` — each
diverge on a fixed case, so each is caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_EIP,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5C8980            # skill_state_26_blast: one stack word, RET 4
REC_GLOBAL = 0x744304      # the record pointer the walk re-reads
IDS_OFF = 0x17C            # +0x17c: the disguise id words (signed)
COUNT_OFF = 0x180          # +0x180: their count (a short, signed against 0)
STATE_COUNT_OFF = 0xC4     # +0xc4: the state count
STATES_BASE_OFF = 0xBC     # +0xbc: the States.txt row block, states_row's base
SKILL_COUNT_OFF = 0xBA0    # +0xba0: the skill count
STATE_ROW_SIZE = 0x3C      # the States.txt row size
RECORD_SIZE = 0xC00        # the planted record: past +0xba0, the skill count
TARGET = 0x553540          # FUN_00553540(game, unit): the unit's target; nstack 2
TEST_STATE = 0x639DF0      # does the unit hold the state; nstack 2
FIND_LIST = 0x6256B0       # the stat list behind a held state; nstack 2
READ_STAT = 0x625D00       # the stat getter thunk; nstack 3
ROW = 0x45C4B0             # skill_row(ECX skill id); plain RET
TO_HIT = 0x6449F0          # skill_to_hit(unit, skill, level); nstack 3
FILL = 0x681EF0            # the CRT zero-fill; the caller cleans its three words
ROLL = 0x57EC10            # the to-hit roll; nstack 5
BLAST = 0x57DBF0           # the take-blast; nstack 3
STAT_SKILL = 0x15E         # the stat that names a state's skill
SRC_DAM_OFF = 0x1A5        # the row's SrcDam byte
REC_SIZE = 0x70            # the hit record's size
DEFAULT_SRC_DAM = 0x80
LIMIT = 20_000
D_EBX = 0xB3E8C0DE
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0


class CaseFailure(Exception):
    pass


def as_word(value):
    """The MOVSX of a table word, as the push leaves it: sign-extended to 32 bits."""
    word = value & 0xFFFF
    return ((word - 0x10000) if word & 0x8000 else word) & 0xFFFFFFFF


class Rig:
    """Runs FUN_005c8980 on game.exe with its nine callees hooked."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.plant = {}
        machine.hook(TARGET, self.on_target, 2)
        machine.hook(TEST_STATE, self.on_test_state, 2)
        machine.hook(FIND_LIST, self.on_find_list, 2)
        machine.hook(READ_STAT, self.on_read_stat, 3)
        machine.hook(ROW, self.on_row, 0)
        machine.hook(TO_HIT, self.on_to_hit, 3)
        machine.hook(FILL, self.on_fill, 0)
        machine.hook(ROLL, self.on_roll, 5)
        machine.hook(BLAST, self.on_blast, 3)

    def on_target(self, e):
        self.events.append(("target", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return self.plant["target"]

    def on_test_state(self, e):
        self.events.append(("test_state", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return 1 if (e.arg(1) & 0xFFFFFFFF) in self.plant["held"] else 0

    def on_find_list(self, e):
        self.events.append(("find_list", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        return self.plant["lists"].get(e.arg(1) & 0xFFFFFFFF, 0)

    def on_read_stat(self, e):
        self.events.append(("read_stat", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                            e.arg(2) & 0xFFFFFFFF))
        return self.plant["skills"].get(e.arg(0) & 0xFFFFFFFF, 0)

    def on_row(self, e):
        skill = e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
        self.events.append(("row", skill))
        return self.plant["rows"].get(skill, 0)

    def on_to_hit(self, e):
        self.events.append(("to_hit", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                            e.arg(2) & 0xFFFFFFFF))
        return self.plant["to_hits"].get(e.arg(1) & 0xFFFFFFFF, 0)

    def on_fill(self, e):
        dst, value, size = e.arg(0), e.arg(1), e.arg(2)
        self.events.append(("fill", dst, value & 0xFF, size))
        e.mu.mem_write(dst, bytes([value & 0xFF]) * size)
        return 0

    def on_roll(self, e):
        # The call site pushes three words (a zero, the total and the target) and
        # leaves the game in ECX and the unit in EDX.
        self.events.append(("roll", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                            e.arg(2) & 0xFFFFFFFF))
        return self.plant["roll_answer"]

    def on_blast(self, e):
        # The call site pushes the record, the SrcDam byte and the target, and
        # leaves the game in ECX and the unit in EDX.
        self.events.append(("blast", e.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            e.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF,
                            e.arg(2) & 0xFFFFFFFF))
        return 0


def build(machine, spec):
    """Plant the record behind 0x744304 and this case's hook answers."""
    ids = spec["ids"]
    # The record reaches past +0xba0 (the skill count); the id-word table sits
    # behind it at +0x200, which the +0xbc states base would otherwise cover.
    record = machine.alloc(RECORD_SIZE + 2 * len(ids))
    table = record + RECORD_SIZE
    machine.mu.mem_write(table, b"".join(((i & 0xFFFF) | (0x8000 if i < 0 else 0)).to_bytes(2, "little")
                                         for i in ids))
    machine.w32(record + IDS_OFF, table)
    machine.mu.mem_write(record + COUNT_OFF, (spec["count"] & 0xFFFF).to_bytes(2, "little"))
    machine.w32(record + STATE_COUNT_OFF, spec["state_count"])
    machine.w32(record + SKILL_COUNT_OFF, spec["skill_count"])
    # The walk reads the state's row pointer out of the record before it asks for
    # the stat list: [record]+0xbc + id * 0x3c, and a null one skips the entry.
    states_base = machine.alloc(STATE_ROW_SIZE * max(spec["state_count"], 1))
    machine.w32(record + STATES_BASE_OFF, states_base)
    machine.w32(REC_GLOBAL, record)

    rows = {}
    for skill, src_dam in spec["rows"].items():
        block = machine.alloc(0x200)
        machine.mu.mem_write(block + SRC_DAM_OFF, bytes([src_dam & 0xFF]))
        rows[skill] = block

    return {"spec": spec, "record": record, "rows": rows}


def predict(case, mutation=None):
    """What a model of this function produces; returns (events, record words, eax)."""
    spec = case["spec"]
    events = [("target", spec["game"], spec["unit"])]
    # The null-target gate: with the defect dropped, a null target still walks and rolls.
    if spec["target"] == 0 and mutation != "target_gate_dropped":
        return events, {}, 0, 0

    # Only the state ids are table words; the stat-list pointers and the skill
    # ids are full dwords, so they key their maps as they are.
    held = set(as_word(i) for i in spec["held"])
    lists = {as_word(k): v for k, v in spec["lists"].items()}
    skills = dict(spec["skills"])
    to_hits = dict(spec["to_hits"])

    total = 0
    src_dam = DEFAULT_SRC_DAM
    if mutation == "srdam_default_kept":
        src_dam = DEFAULT_SRC_DAM

    ids = [as_word(i) for i in spec["ids"]]
    if mutation == "id_not_sign_extended":
        ids = [i & 0xFFFF for i in spec["ids"]]
    count = len(ids) if mutation == "count_ignored" else spec["count"]
    for index in range(count):
        identifier = ids[index]
        events.append(("test_state", spec["unit"], identifier))
        keep_held = True if mutation == "state_test_dropped" else identifier in held
        if not keep_held:
            continue
        over_states = identifier >= spec["state_count"]
        if mutation == "state_count_test_dropped":
            over_states = False
        if over_states:
            continue
        found = lists.get(identifier, 0)
        events.append(("find_list", spec["unit"], identifier))
        if found == 0 and mutation != "list_null_ignored":
            continue
        skill = skills.get(found, 0)
        events.append(("read_stat", found, STAT_SKILL, 0))
        negative = skill < 0
        over_skills = skill >= spec["skill_count"]
        if mutation == "skill_negative_ignored":
            negative = False
        if mutation == "skill_count_test_dropped":
            over_skills = False
        if negative or over_skills:
            continue
        events.append(("to_hit", spec["unit"], skill, spec["level"]))
        total = (total + to_hits.get(skill, 0)) & 0xFFFFFFFF
        events.append(("row", skill))
        block = case["rows"].get(skill, 0)
        if block:
            # The code tests the byte and stores it only when non-zero, so a zero
            # leaves whatever the default or an earlier row put there.
            byte = case["machine_byte"](block)
            if byte and mutation != "srdam_default_kept":
                src_dam = byte

    events.append(("fill", case["rec"], 0, REC_SIZE))
    events.append(("roll", spec["game"], spec["unit"], spec["target"], total, 0))
    flag = 0 if mutation == "record_flag_wrong" else 1
    events.append(("blast", spec["game"], spec["unit"], spec["target"], case["rec"], src_dam))
    words = {4: spec["roll_answer"] & 0xFFFF, 0x60: flag}
    return events, words, 1, total


def check(rig, case, mutation=None):
    machine = rig.machine
    spec = case["spec"]
    rig.plant = {"target": spec["target"], "held": set(as_word(i) for i in spec["held"]),
                 "lists": {as_word(k): v for k, v in spec["lists"].items()},
                 "skills": dict(spec["skills"]),
                 "rows": case["rows"],
                 "to_hits": dict(spec["to_hits"]),
                 "roll_answer": spec["roll_answer"]}
    case["machine_byte"] = lambda block: machine.read(block + SRC_DAM_OFF, 1)[0]
    case["rec"] = REC_BASE

    want_events, want_words, want_eax, want_total = predict(case, mutation)
    case["total"] = want_total
    rig.events.clear()
    # The record lives at a fixed stack address, so clear it: the null-target path
    # returns before the zero-fill and would otherwise leave the previous case's words.
    for offset in range(0, REC_SIZE, 4):
        machine.w32(REC_BASE + offset, 0)
    machine.call(FUNC, spec["level"], ecx=spec["game"], edx=spec["unit"], limit=LIMIT,
                 regs={"ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})

    diffs = []
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run did not return to its caller (eip {machine.mu.reg_read(UC_X86_REG_EIP):08x})")

    got = [tuple(event) for event in rig.events]
    if got != want_events:
        at = next((i for i in range(max(len(got), len(want_events)))
                   if i >= len(got) or i >= len(want_events) or got[i] != want_events[i]), 0)
        diffs.append(f"events[{at}]: got {got[at] if at < len(got) else None}, "
                     f"model says {want_events[at] if at < len(want_events) else None}")

    for offset in range(0, REC_SIZE, 4):
        want = want_words.get(offset, 0)
        after = machine.r32(REC_BASE + offset)
        if after != want:
            diffs.append(f"record word +{offset:#x}: got {after:#010x}, want {want:#010x}")

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if got_eax != want_eax:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {want_eax:#010x}")

    # The callee-saved registers are reloaded before the two hit calls; the null-target
    # path returns before that, so it hands the entry values back untouched.
    if spec["target"] == 0:
        reloads = ((UC_X86_REG_EBX, D_EBX), (UC_X86_REG_ESI, D_ESI), (UC_X86_REG_EDI, D_EDI))
    else:
        # The blast hook pops its three words and leaves EAX holding its answer, so
        # the pops at the end hand back what the two hit calls left in those slots:
        # the roll's answer in EBX's, the record's address in EDI's.
        reloads = ((UC_X86_REG_EBX, spec["roll_answer"] & 0xFFFF),
                   (UC_X86_REG_ESI, 0), (UC_X86_REG_EDI, D_EBX))
    for register, keep in reloads:
        after = machine.mu.reg_read(register) & 0xFFFFFFFF
        if after != keep:
            diffs.append(f"register {register:#x}: got {after:#010x}, expected {keep:#010x}")

    base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP) & 0xFFFFFFFF
    if got_esp != base_sp:
        diffs.append(f"ESP after return: got {got_esp:#010x}, want {base_sp:#010x}")

    if diffs:
        raise CaseFailure(f"{mutation or 'model'}: " + "; ".join(diffs))


# The record's address, measured: machine.call puts the return address and the one
# stack word below its base, the callee pushes EBP / EBX / ESI / EDI over that and
# then SUBs 0x80, so the record lands at EBP-0x80 = base - 0x8c.
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
REC_BASE = BASE_SP - 0x8C


def arm(ids, held=(), lists=None, skills=None, to_hits=None, rows=None, **over):
    spec = {"game": 0x6A6E0001, "unit": 0x7E7E0002, "level": 5, "target": 0x8C8C0003,
            "roll_answer": 0x1234ABCD, "ids": list(ids), "count": len(ids),
            "held": list(held), "lists": dict(lists or {}), "skills": dict(skills or {}),
            "to_hits": dict(to_hits or {}), "rows": dict(rows or {}),
            "state_count": 0x100, "skill_count": 0x200}
    spec.update(over)
    return spec


# Fixed scenarios: a null target, a zero count, one entry per skip path, a negative
# id word, a SrcDam byte that replaces the default, and two contributing states.
FIXED = [
    arm([3, 4], target=0),
    arm([7, 8, 9], count=0, held=[7]),
    arm([0x21, 0x22], held=[0x21], state_count=0x21,
        lists={0x21: 0x11110000}, skills={0x11110000: 0x30}),
    arm([0x21], held=[0x21], lists={0x21: 0}, skills={0: 0x30}),
    arm([0x21], held=[0x21], lists={0x21: 0x11110000}, skills={0x11110000: -1}),
    arm([0x21], held=[0x21], lists={0x21: 0x11110000}, skills={0x11110000: 0x30},
        skill_count=0x30),
    arm([-32768, -1, 0x7FFF], held=[-1], lists={-1: 0x11110000},
        skills={0x11110000: 0x30}, to_hits={0x30: 7}),
    arm([0x21, 0x22], held=[0x21, 0x22],
        lists={0x21: 0x11110000, 0x22: 0x22220000},
        skills={0x11110000: 0x30, 0x22220000: 0x31},
        to_hits={0x30: 11, 0x31: 13}, rows={0x30: 0x40, 0x31: 0}),
    arm([0x21, 0x22], held=[0x21, 0x22],
        lists={0x21: 0x11110000, 0x22: 0x22220000},
        skills={0x11110000: 0x30, 0x22220000: 0x31},
        to_hits={0x30: 11, 0x31: 13}, rows={0x30: 0, 0x31: 0x2A}),
    # An id the state test drops still has a stat list and a valid skill behind it,
    # so dropping that test adds its to-hit into the total.
    arm([0x21, 0x22], held=[0x21],
        lists={0x21: 0x11110000, 0x22: 0x22220000},
        skills={0x11110000: 0x30, 0x22220000: 0x31},
        to_hits={0x30: 11, 0x31: 13}, rows={0x30: 0x40}),
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    "target_gate_dropped",                 # a null target still walks and rolls
    "count_ignored",                       # the walk runs past the count into the planted tail
    "id_not_sign_extended",                # the id words lose their sign extension
    "state_test_dropped",                  # every id counts as held
    "state_count_test_dropped",            # an id at or past the state count still reads a list
    "list_null_ignored",                   # a missing stat list still reads a stat
    "skill_negative_ignored",              # a negative stat answer still reaches the to-hit
    "skill_count_test_dropped",            # a skill at or past the count still reaches the to-hit
    "srdam_default_kept",                  # the row's SrcDam byte never replaces the default
    "record_flag_wrong",                   # record +0x60 takes 0 instead of 1
]


def random_case(rng):
    total = rng.randrange(0, 8)
    ids = []
    for _ in range(total):
        # Ids under the state count are drawn often: the state test and the
        # state-count test both gate on the id's value, so a walk needs small
        # ids to tell the two tests apart.
        if rng.random() < 0.6:
            value = rng.randrange(0, 0x21)
        else:
            value = rng.randrange(-32768, 65536)
        ids.append(value if rng.random() < 0.8 else rng.choice([-1, -2, 0x7FFF, 0x8000]))
    held = [i for i in ids if rng.random() < 0.7]
    lists = {}
    skills = {}
    to_hits = {}
    rows = {}
    # A stat list is planted for most ids, held or not: an id the state test drops
    # still has a list to read, so dropping that test changes the walk's total.
    for identifier in ids:
        if rng.random() < 0.75:
            found = rng.randrange(0x1000, 0xF0000000) & 0xFFFFFFFC
            lists[identifier] = found
            skill = rng.choice((-1, -2, rng.randrange(0, 0x40)))
            skills[found] = skill
            if skill >= 0:
                to_hits[skill] = rng.randrange(0, 0x1_0000)
                rows[skill] = rng.choice((0, 0x2A, 0x80, 0xFF))
    return arm(ids, held=held, lists=lists, skills=skills, to_hits=to_hits, rows=rows,
               count=rng.randrange(0, total + 1),
               state_count=rng.choice((0, 1, 0x21, 0x100)),
               skill_count=rng.choice((0, 1, 0x30, 0x200)),
               target=0 if rng.random() < 0.15 else rng.randrange(0x1000, 0xF0000000),
               roll_answer=rng.randrange(0, 0x1_0000_0000),
               level=rng.choice((0, 1, 5, 30)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=0x5C8980)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    total = max(args.count, len(FIXED))     # the hand cases run whatever --count asks for
    machine = emu.Emu(str(exe))
    machine.alloc(1 << 20)          # slack below the case blocks
    rig = Rig(machine)
    rng = random.Random(args.seed)
    specs = [dict(spec) for spec in FIXED]
    while len(specs) < total:
        specs.append(random_case(rng))

    def run(number, mutation=None):
        case = build(machine, specs[number])
        try:
            check(rig, case, mutation=mutation)
        except CaseFailure as err:
            return str(err)
        return None

    for number in range(total):
        failed = run(number)
        if failed:
            raise SystemExit(f"case {number}: FAIL: {failed}")
    print(f"ok: {total} cases for FUN_005c8980 skill_state_26_blast")

    if not args.mutation_check:
        return

    # The mutation pass walks the same cases the base pass did, so a defect that only
    # shows up on a random case is still caught at --count 1.
    for name in MUTATIONS:
        caught_at = None
        for number in range(total):
            failed = run(number, mutation=name)
            if failed:
                caught_at = number
                break
        if caught_at is None:
            raise SystemExit(f"mutant {name} was not caught")
        print(f"caught FUN_005c8980.{name}")
    print("mutants ok")


if __name__ == "__main__":
    main()