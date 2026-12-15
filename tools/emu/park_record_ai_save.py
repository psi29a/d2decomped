# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x541fe0 park record AI save of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python park_record_ai_save.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00541fe0

`FUN_00541fe0` (437 bytes, 0x541fe0..0x542194) takes the unit in `EAX`, the
park record in `EDI` and the game in `EBX` and returns with a plain `RET`:

    00541fe6  MOV ECX,[0x00744304]        ; the class table holder
    00541fed  MOV ESI,EAX                 ; the unit
    00541fef  MOV EAX,[ESI + 0x4]         ; its class id
    00541ff4  MOV [EBP - 0x4],EAX
    00541ff9  CMP EAX,[ECX + 0xa80]       ; inside the table
    00542001  IMUL EAX,EAX,0x1a8
    00542007  ADD EAX,[ECX + 0xa78]       ; the class record
    00542011  MOV ECX,[ESI + 0xc4]        ; the unit flags
    00542017  SHR ECX,0x1a
    0054201d  MOV ECX,[0x007314c0]        ; the super-unique word
    0054202b  OR [EDI + 0x50],EDX         ; ... the unique bit
    0054202e  MOV [EDI + 0x4c],ECX
    0054203f  MOV [EDI + 0x4c],ECX        ; bit 0x11 writes the same word
    00542048  OR [EDI + 0x50],ECX         ; ... and the other bit
    0054204b  MOVZX EAX,byte ptr [EAX + 0xd]   ; the monstats byte
    0054204f  TEST dword ptr [0x006ce26c],EAX
    00542057  TEST dword ptr [0x006ce268],EAX
    0054205f  TEST dword ptr [0x006ce270],EAX
    00542067  PUSH 0x0
    00542069  PUSH 0xa                    ; AI command 10
    0054206b  MOV EDX,ESI
    0054206d  MOV ECX,EBX
    0054206f  CALL 0x0058efa0             ; the command, or 0
    00542078  MOV ECX,[EAX + 0xc]
    0054207f  MOV [EDI + 0x4c],ECX        ; its first argument, when not 0
    00542085  MOV [EDI + 0x50],EDX
    00542088  PUSH ESI
    00542089  CALL 0x0058f000             ; the map AI control field
    0054208e  CMP dword ptr [EAX],0x0
    00542093  LEA EDX,[EDI + 0x24]
    00542098  CALL 0x00666120             ; the list moves into the record
    005420a0  CMP EAX,0x10b
    005420a7  CMP EAX,0xf3
    005420ae  TEST dword ptr [EDI + 0x18],0x800
    005420b7  CMP word ptr [EDI + 0x3c],0x6
    005420be  PUSH 0x0                    ; command 10 again, no zero test
    005420c6  CALL 0x0058efa0
    005420d2  MOV [EDI + 0x4c],ECX
    005420db  CMP dword ptr [ESI],0x1     ; a monster
    005420e0  MOV ECX,[ESI + 0x4]
    00542105  MOVSX ECX,word ptr [EAX + 0x2]   ; the class record's base id
    00542115  CMP ECX,0x44
    0054211a  LEA EDX,[ECX + -0x41]       ; scratch index 3
    0054211f  CMP ECX,0x21f
    00542127  MOV EDX,0x1                 ; scratch index 1
    0054212e  CALL 0x0058ec50
    00542133  MOV [EDI + 0x4c],EAX
    00542139  CMP EAX,0x138
    00542140  CMP dword ptr [ESI],0x1
    00542145  MOV ESI,[ESI + 0x14]        ; the monster data
    0054214c  MOV AL,byte ptr [ESI + 0xe]
    00542152  MOV [EDI + 0x4c],EAX
    0054215a  XOR AL,AL                   ; ... 0 without a monster data
    00542167  CMP EAX,0x137               ; the same pair again
    00542190  RET

names.tsv gives `FUN_0058ec50` as `ai_control_scratch_get` (a scratch word by
index from the monster data), `FUN_0058f000` as `ai_control_field_38_address`
(control + 0x38, `RET 4`, one stack word) and `FUN_00541d20` as
`inactive_node_find_or_add`. `FUN_0058efa0` takes the game in ECX, the unit in
EDX and two stack words (`RET 8`) and answers the AI command record whose
arguments sit at +0xc and +0x10; `FUN_00666120` is a thiscall that moves the
dword at [ECX] into [EDX] and clears [ECX]. collision.md:5233 documents this
function as the save half of parking a monster, with `FUN_00541e20` as its
mirror and `FUN_005421a0` as its only caller.

So the function copies what the AI needs of a unit into the park record: the
two unit flag bits write a fixed word and OR a bit each into the argument pair,
the monstats byte decides whether command 10 supplies the pair, the map AI list
moves into record +0x24, classes 0x10b and 0xf3 (and a boss-6 unique) ask for
command 10 once more without the zero test, a monster whose class record names
base 0x44 or 0x21f takes a scratch word, and classes 0x138 and 0x137 take the
monster data byte at +0xe (0 without one). The arguments land in +0x4c and
+0x50; the last store to +0x4c wins.

## The oracle

The command fetch, the control field getter, the list move and the scratch
getter are hooked with their own stack word counts. The class table holder
`0x744304`, the two flag words and the three monstats masks are written with
case values, and the class table itself is a block the oracle lays out, so the
record address, the monstats byte and the base word are all known. The
observables are the ordered calls, the three record words the run leaves
(+0x24, +0x4c, +0x50) and the control word the move consumed. A class id
outside the table leaves the record pointer at 0 and the next read faults, so
the cases stay inside the table. `--mutation-check` plants one defect at a time
in the model and requires each of them to be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI)

import emu

FUNC = 0x541FE0
NAME = "park_record_ai_save"
AI_FIND = 0x58EFA0                                    # the command, ret 8
AI_FIELD = 0x58F000                                   # ai_control_field_38_address, ret 4
AI_MOVE = 0x666120                                    # the list move, plain ret
SCRATCH = 0x58EC50                                    # ai_control_scratch_get, plain ret
TABLE_HOLDER = 0x744304                               # the class table holder
TABLE_BASE = 0xA78                                    # the record array
TABLE_COUNT = 0xA80                                   # the record count
CLASS_RECORD = 0x1A8
CLASS_COUNT = 0x220
FLAG_WORD = 0xC4                                      # the unit flags
MONSTATS = 0xD                                        # the class record's byte
BASE_WORD = 0x2                                       # the class record's base id
FLAG_SUPER = 0x1A
FLAG_UNIQUE = 0x11
SUPER_WORD = 0x7314C0
UNIQUE_BIT = 0x7314C4
OTHER_BIT = 0x7314C8
MASKS = (0x6CE26C, 0x6CE268, 0x6CE270)                # tested in this order
MASK_VALUES = (0x2, 0x1, 0x4)
COMMAND = 0xA
BASE_ONE = 0x44                                       # scratch index 3
BASE_TWO = 0x21F                                      # scratch index 1
CLASS_SUPER = 0x10B
CLASS_ELITE = 0xF3
CLASS_MONSTER_A = 0x138
CLASS_MONSTER_B = 0x137
MONSTER_WORD = 0x14
MONSTER_BYTE = 0xE
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def _u32(value):
    return value & 0xFFFFFFFF


def _s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value >= 0x8000 else value


def _reg(e, name):
    constant = {"EBX": UC_X86_REG_EBX, "ECX": UC_X86_REG_ECX,
                "EDX": UC_X86_REG_EDX, "EDI": UC_X86_REG_EDI}[name]
    return _u32(e.mu.reg_read(constant))


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}
        self.unit = machine.alloc(0x200)
        self.record = machine.alloc(0x80)
        self.monster = machine.alloc(0x40)
        self.control = machine.alloc(0x20)
        self.command = machine.alloc(0x40)
        self.table = machine.alloc(0xA88 + CLASS_RECORD * CLASS_COUNT)
        self.records = self.table + 0xA88
        machine.w32(TABLE_HOLDER, self.table)
        tables = machine.view("data_tables", self.table)
        tables.monstats = self.records
        tables.spawn_class_count = CLASS_COUNT
        machine.w32(SUPER_WORD, 0x13579BDF)
        machine.w32(UNIQUE_BIT, 0x100)
        machine.w32(OTHER_BIT, 0x200)
        for address, value in zip(MASKS, MASK_VALUES, strict=True):
            machine.w32(address, value)

    def install(self):
        m = self.machine
        m.hook(AI_FIND, self.find, 2)
        m.hook(AI_FIELD, self.field, 1)
        m.hook(AI_MOVE, self.move, 0)
        m.hook(SCRATCH, self.scratch, 0)

    def find(self, e):
        self.trace.append(("find", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)), _u32(e.arg(1))))
        return self.answers["command"]

    def field(self, e):
        self.trace.append(("field", _u32(e.arg(0))))
        return self.answers["control"]

    def move(self, e):
        source = _reg(e, "ECX")
        target = _reg(e, "EDX")
        self.trace.append(("move", source, target))
        value = e.r32(source)
        e.mu.mem_write(target, struct.pack("<I", value))
        e.mu.mem_write(source, struct.pack("<I", 0))
        return 0

    def scratch(self, e):
        self.trace.append(("scratch", _reg(e, "ECX"), _reg(e, "EDX")))
        return self.answers["scratch"]

    def prepare(self, cfg):
        machine = self.machine
        machine.mu.mem_write(self.unit, b"\0" * 0x200)
        machine.mu.mem_write(self.record, b"\0" * 0x80)
        machine.mu.mem_write(self.monster, b"\0" * 0x40)
        machine.mu.mem_write(self.command, b"\0" * 0x40)
        unit_view = machine.view("unit", self.unit)
        unit_view.type = cfg["type"]
        unit_view["class"] = cfg["class"]
        unit_view.flags = cfg["flags"]
        unit_view.data = cfg["monster"]
        machine.w32(self.record + 0x18, cfg["type_flags"])
        machine.mu.mem_write(self.record + 0x3C, struct.pack("<H", cfg["boss"]))
        machine.mu.mem_write(self.monster + MONSTER_BYTE, bytes([cfg["monster_byte"]]))
        machine.mu.mem_write(self.monster + 0xF, bytes([(_u32(cfg["monster_byte"] + 1)) & 0xFF]))
        machine.mu.mem_write(self.control, struct.pack("<I", cfg["control_word"]))
        machine.w32(self.command + 0xC, cfg["command_arg0"])
        machine.w32(self.command + 0x10, cfg["command_arg1"])
        at = self.records + cfg["class"] * CLASS_RECORD
        machine.mu.mem_write(at, struct.pack("<H", (_u32(cfg["base_word"] + 0x4000)) & 0xFFFF))
        machine.w32(at + BASE_WORD, cfg["base_word"])
        machine.mu.mem_write(at + MONSTATS, bytes([cfg["monstats"]]))

    def run(self, cfg):
        """The events, the three record words and the control word."""
        machine = self.machine
        self.trace = []
        self.answers = {"command": cfg["command"], "control": cfg["control"],
                        "scratch": cfg["scratch"]}
        self.prepare(cfg)
        machine.call(FUNC, regs={"eax": cfg["unit"], "edi": cfg["record"],
                                 "ebx": cfg["game"]}, limit=CALL_LIMIT)
        return {"events": tuple(self.trace),
                "fields": (machine.r32(cfg["record"] + 0x24),
                           machine.r32(cfg["record"] + 0x4C),
                           machine.r32(cfg["record"] + 0x50)),
                "control": machine.r32(cfg["control"])}


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(rig, seed, **overrides):
    """A case: the unit, its class record, the command answers and the record
    fields the run reads."""
    rng = random.Random(seed)
    cfg = {"seed": seed}
    cfg.update(overrides)
    cfg.setdefault("unit", rig.unit)
    cfg.setdefault("record", rig.record)
    cfg.setdefault("game", emu.HEAP + 0x1000)
    cfg.setdefault("monster", rig.monster)
    cfg.setdefault("control", rig.control)
    cfg.setdefault("command", rig.command)
    cfg.setdefault("type", rng.choice((0, 1)))
    cfg.setdefault("class", rng.choice((0x20, 0x44, 0xF3, 0x10B, 0x137, 0x138, 0x21F)))
    cfg.setdefault("flags", rng.getrandbits(32))
    cfg.setdefault("monstats", rng.choice((0x0, 0x1, 0x2, 0x4, 0x6)))
    cfg.setdefault("base_word", rng.choice((0x20, BASE_ONE, BASE_TWO, 0x50)))
    cfg.setdefault("monster_byte", rng.getrandbits(8))
    cfg.setdefault("type_flags", rng.choice((0x0, 0x800, 0x800 | rng.getrandbits(8))))
    cfg.setdefault("boss", rng.choice((0, 5, 6, 7)))
    cfg.setdefault("command_arg0", rng.getrandbits(32))
    cfg.setdefault("command_arg1", rng.getrandbits(32))
    cfg.setdefault("control_word", rng.getrandbits(32))
    cfg.setdefault("scratch", rng.getrandbits(32))
    return cfg


def model(cfg, claim=None):
    """The events, the record words and the control word the run should leave;
    a claim plants one wrong rule the real code has to break."""
    events = []
    unit = cfg["unit"]
    record = cfg["record"]
    game = cfg["game"]
    klass = cfg["class"]
    field_4c = 0
    field_50 = 0
    moved = 0

    flags = cfg["flags"]
    if (flags >> (0x1B if claim == "flag_bit_a_wrong" else FLAG_SUPER)) & 1:
        field_4c = 0x13579BDF if claim != "flag_word_wrong" else 0
        field_50 |= 0x100
    if (flags >> (0x12 if claim == "flag_bit_b_wrong" else FLAG_UNIQUE)) & 1:
        if claim != "flag_second_store_dropped":
            field_4c = 0x13579BDF
        if claim != "flag_second_or_dropped":
            field_50 |= 0x200

    monstats = cfg["monstats"]
    if claim == "monstats_byte_wrong":
        monstats = (_u32(cfg["type_flags"]) >> 8) & 0xFF
    hit = bool(monstats & MASK_VALUES[0]) or bool(monstats & MASK_VALUES[1])
    if claim != "monstats_third_dropped":
        hit = hit or bool(monstats & MASK_VALUES[2])
    if hit and claim != "command_leg_dropped":
        events.append(("find", game, unit,
                       COMMAND + 1 if claim == "command_id_wrong" else COMMAND, 0))
        command = 0 if claim == "command_null_assumed" else cfg["command"]
        if command:
            arg0 = cfg["command_arg0"]
            arg1 = cfg["command_arg1"]
            if claim == "command_args_swapped":
                arg0, arg1 = arg1, arg0
            if arg0 or claim == "command_zero_test_dropped":
                field_4c = arg0
                field_50 = arg1
        events.append(("field", unit))
        word = cfg["control_word"]
        if word or claim == "move_null_test_dropped":
            events.append(("move", cfg["control"],
                           record + (0x28 if claim == "move_target_wrong" else 0x24)))
            moved = word

    leg = klass == CLASS_SUPER or klass == CLASS_ELITE
    if claim == "class_leg_dropped":
        leg = False
    if claim == "boss_test_dropped":
        leg = True
    if not leg and (cfg["type_flags"] & 0x800) and cfg["boss"] == (5 if claim == "boss_number_wrong" else 6):
        leg = True
    if leg:
        events.append(("find", game, unit, COMMAND, 0))
        if cfg["command"]:
            arg0 = cfg["command_arg1"] if claim == "command_args_swapped" else cfg["command_arg0"]
            arg1 = cfg["command_arg0"] if claim == "command_args_swapped" else cfg["command_arg1"]
            if not (arg0 == 0 and claim == "boss_zero_test_added"):
                field_4c = arg0
                field_50 = arg1

    if cfg["type"] == 1 or claim == "unit_type_dropped":
        base = _s16(cfg["base_word"] + 0x4000) if claim == "base_head_wrong" else _s16(cfg["base_word"])
        index = 0
        if 0 <= base < CLASS_COUNT:
            if base == BASE_ONE:
                index = 1 if claim == "base_index_swapped" else 3
            elif base == BASE_TWO:
                index = 3 if claim == "base_index_swapped" else 1
        if index and claim != "scratch_dropped":
            events.append(("scratch", unit, index))
            field_4c = cfg["scratch"]

    if klass == CLASS_MONSTER_A or klass == CLASS_MONSTER_B:
        if claim == "monster_leg_dropped":
            pass
        elif cfg["type"] == 1 and cfg["monster"] and claim != "monster_null_dropped":
            field_4c = _u32(cfg["monster_byte"] + 1) if claim == "monster_byte_wrong" \
                else cfg["monster_byte"]
        elif claim != "monster_zero_dropped":
            field_4c = 0

    control = 0 if moved or claim == "move_source_dropped" else cfg["control_word"]
    return events, (moved, field_4c, field_50, control)


def verify(rig, cfg, claim=None):
    events, fields = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got {list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    if got["fields"] != tuple(fields[:3]):
        raise CaseFailure(f"record got {[hex(v) for v in got['fields']]} "
                          f"want {[hex(v) for v in fields[:3]]}")
    if got["control"] != fields[3]:
        raise CaseFailure(f"control got=0x{got['control']:08x} want=0x{fields[3]:08x}")


FIXED = (
    ("quiet_player", dict(type=0, klass=0x20, monstats=0, base_word=0x20, flags=0,
                          type_flags=0, boss=0)),
    ("monster_quiet", dict(type=1, klass=0x20, monstats=0, base_word=0x20, flags=0,
                           type_flags=0, boss=0)),
    ("super_flag_only", dict(type=1, klass=0x20, monstats=0, base_word=0x20,
                             flags=1 << FLAG_SUPER, type_flags=0, boss=0)),
    ("unique_flag_only", dict(type=1, klass=0x20, monstats=0, base_word=0x20,
                              flags=1 << FLAG_UNIQUE, type_flags=0, boss=0)),
    ("both_flags", dict(type=1, klass=0x20, monstats=0, base_word=0x20,
                        flags=(1 << FLAG_SUPER) | (1 << FLAG_UNIQUE), type_flags=0, boss=0)),
    ("monstats_third_mask", dict(type=0, klass=0x20, monstats=0x4, base_word=0x20, flags=0,
                                 type_flags=0, boss=0)),
    ("command_null", dict(type=0, klass=0x20, monstats=0x2, base_word=0x20, flags=0,
                          type_flags=0, boss=0, command=0)),
    ("command_zero_argument", dict(type=0, klass=0x20, monstats=0x2, base_word=0x20,
                                   flags=0, type_flags=0, boss=0, command_arg0=0)),
    ("boss_zero_argument", dict(type=0, klass=0x20, monstats=0, base_word=0x20, flags=0,
                                type_flags=0x800, boss=6, command_arg0=0)),
    ("control_word_zero", dict(type=0, klass=0x20, monstats=0x2, base_word=0x20, flags=0,
                               type_flags=0, boss=0, control_word=0)),
    ("super_unique_class", dict(type=1, klass=CLASS_SUPER, monstats=0, base_word=0x20,
                                flags=0, type_flags=0, boss=0)),
    ("elite_class", dict(type=0, klass=CLASS_ELITE, monstats=0, base_word=0x20, flags=0,
                         type_flags=0, boss=0)),
    ("boss_six", dict(type=0, klass=0x20, monstats=0, base_word=0x20, flags=0,
                      type_flags=0x800, boss=6)),
    ("base_one", dict(type=1, klass=0x20, monstats=0, base_word=BASE_ONE, flags=0,
                      type_flags=0, boss=0)),
    ("base_two", dict(type=1, klass=0x20, monstats=0, base_word=BASE_TWO, flags=0,
                      type_flags=0, boss=0)),
    ("base_other", dict(type=1, klass=0x20, monstats=0, base_word=0x50, flags=0,
                        type_flags=0, boss=0)),
    ("monster_class_a", dict(type=1, klass=CLASS_MONSTER_A, monstats=0, base_word=0x20,
                             flags=0, type_flags=0, boss=0)),
    ("monster_class_b_null", dict(type=1, klass=CLASS_MONSTER_B, monstats=0, base_word=0x20,
                                  flags=0, type_flags=0, boss=0, monster=0)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(rig, args.seed + made, **fixups(overrides))
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(rig, args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("flag_bit_a_wrong", "flag_bit_b_wrong", "flag_word_wrong",
                  "flag_second_store_dropped", "flag_second_or_dropped",
                  "monstats_byte_wrong", "monstats_third_dropped",
                  "command_leg_dropped", "command_id_wrong", "command_null_assumed",
                  "command_zero_test_dropped", "command_args_swapped",
                  "move_null_test_dropped", "move_target_wrong", "move_source_dropped",
                  "class_leg_dropped", "boss_test_dropped", "boss_number_wrong",
                  "boss_zero_test_added", "unit_type_dropped", "base_head_wrong",
                  "base_index_swapped", "scratch_dropped", "monster_leg_dropped",
                  "monster_null_dropped", "monster_byte_wrong", "monster_zero_dropped")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(rig, args.seed + 900000 + index, **fixups(overrides))
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(rig, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


def fixups(overrides):
    """The FIXED spellings the builder takes: `klass` and `class_` name the
    class id, which is a keyword of its own."""
    out = dict(overrides)
    if "klass" in out:
        out["class"] = out.pop("klass")
    out.pop("class_", None)
    return out


if __name__ == "__main__":
    main()