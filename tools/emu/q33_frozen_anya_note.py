# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058a940 (the q33 note, Frozen Anya's class 0x20f variant) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python q33_frozen_anya_note.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058a940

FUN_0058a940 is the fastcall note of quest record 0x21 (the a5q3 "kill Anya" data,
 quests-act1.md: the class 0x20f think takes FUN_0058a940 / FUN_0058a980 in place of
 Tristram Cain's note and take): the unit arrives in EDX, ECX travels untouched into
 FUN_00543640 with EDX = 0x21 for the record. A null record returns 0 with nothing
 written. Otherwise the record's data pointer (+0x18) is the target: FUN_00620870 is
 called with the unit and &data[+0xc4] on the stack (the two position words land
 there, hooked here to write a known pair), then data + 0xe0 is set to 1 unconditionally -
 no already-noted guard, unlike the sibling FUN_005944b0 (+0x9c slot, guarded +0x67) -
 and 1 returns. blocking_top20.py and quest_cain_first_think.py hook it as a callee;
 quest_cain_spot.py runs only its siblings, so no shipped oracle executes this body.

The harness plants a record whose +0x18 points at a junk-filled data block with a
pre-set +0xe0 byte, runs the real function with both callees hooked (logging every
register and stack argument in order), and checks: the answer, the call log, the whole
data block against the planted image with the two position words and the flag byte
patched in, EDI / ESI restored to their incoming sentinels, and the stack back where
it started.

Mutants, each on the model side only: the record searched under id 4 instead of 0x21;
ECX expected dropped instead of passed through; an already-noted record skipped like
the sibling's; the position slot at +0x9c instead of +0xc4; the flag written to +0x67;
a null record expected to answer 1; EDI expected to end zero. Each must fail some
case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x58A940
RECORD_G = 0x543640               # record getter: ECX travels, EDX the quest id (hooked)
POSITION_G = 0x620870             # unit position into a stack slot (hooked, 2 stack args)

QUEST_ID = 0x21                   # the q33 record; the sibling note uses 4
DATA_SIZE = 0x100
RECORD_SIZE = 0x40
POS_X, POS_Y = 7, 9               # what the hooked position getter writes
M32 = 0xFFFFFFFF


def s32(value):
    value &= M32
    return value - 0x100000000 if value >= 0x80000000 else value


class Rig:
    """The machine, the hooks and the per-case state."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []                       # ordered ("find"/"place", ...) entries
        self.record = 0                     # what the record getter answers this case
        machine.hook(RECORD_G, self.find, 0)
        machine.hook(POSITION_G, self.place, 2)

    def find(self, machine):
        entry = ("find",
                 machine.mu.reg_read(UC_X86_REG_ECX) & M32,
                 machine.mu.reg_read(UC_X86_REG_EDX) & M32)
        self.log.append(entry)
        return self.record

    def place(self, machine):
        unit = machine.arg(0) & M32
        slot = machine.arg(1) & M32
        self.log.append(("place", unit, slot))
        machine.w32(slot, POS_X)
        machine.w32(slot + 4, POS_Y)
        return 0


def plant(machine, case):
    """A junk data block with the pre-set flag byte; a record whose +0x18 points at it."""
    rig = case["rig"]
    data = machine.alloc(DATA_SIZE)
    blob = bytearray()
    for index in range(DATA_SIZE // 4):
        word = (case["junk"] ^ (index * 0x6B2DC753)) & M32
        blob += word.to_bytes(4, "little")
    blob[0xE0] = case["noted"] & 0xFF
    machine.mu.mem_write(data, bytes(blob))
    record = machine.alloc(RECORD_SIZE)
    machine.w32(record + 0x18, data)
    unit = machine.alloc(0x40)
    rig.record = 0 if case["no_record"] else record
    return data, bytes(blob), record, unit


def expected_log(case, log_data, claim):
    quest_id = 4 if claim == "quest_id_wrong" else QUEST_ID
    entry_ecx = 0 if claim == "ecx_dropped" else case["cx"]
    find_entry = ("find", entry_ecx, quest_id)
    if case["no_record"]:
        return [find_entry]
    slot_offset = 0x9C if claim == "slot_from_plus_9c" else 0xC4
    place_entry = ("place", case["unit"], (log_data + slot_offset) & M32)
    if claim == "already_noted_skips" and (case["noted"] & 0xFF) != 0:
        return [find_entry]
    return [find_entry, place_entry]


def expected_answer(case, claim):
    if case["no_record"]:
        return 1 if claim == "null_record_returns_one" else 0
    if claim == "already_noted_skips" and (case["noted"] & 0xFF) != 0:
        return 0
    return 1


def expected_image(case, blob, claim):
    image = bytearray(blob)
    noted = case["noted"] & 0xFF
    if case["no_record"] or (claim == "already_noted_skips" and noted != 0):
        return bytes(image)                              # nothing runs on the data block at all
    slot_offset = 0x9C if claim == "slot_from_plus_9c" else 0xC4
    image[slot_offset:slot_offset + 8] = POS_X.to_bytes(4, "little") + POS_Y.to_bytes(4, "little")
    image[0x67 if claim == "flag_at_67" else 0xE0] = 1
    return bytes(image)


def verify(rig, case, claim=None):
    machine = rig.machine
    entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
    problems = []
    rig.log.clear()
    data, blob, record, unit = plant(machine, case)
    case["unit"] = unit
    log_data = data
    machine.call(FUNC, ecx=case["cx"], edx=unit, limit=50_000,
                 regs={"EDI": case["edi"], "ESI": case["esi"]})
    if machine.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        problems.append("did not return to the stub")
    want = expected_answer(case, claim)
    got = machine.mu.reg_read(UC_X86_REG_EAX) & M32
    if got != want:
        problems.append(f"EAX {got:#x}, want {want:#x}")
    for register, key in ((UC_X86_REG_EDI, "edi"), (UC_X86_REG_ESI, "esi")):
        restored = 0 if (claim == "saved_registers_not_restored" and key == "edi") else case[key]
        if (machine.mu.reg_read(register) & M32) != (restored & M32):
            problems.append(f"{key} {s32(machine.mu.reg_read(register)):#x}, want {s32(restored):#x}")
    if (machine.mu.reg_read(emu.UC_X86_REG_ESP) & M32) != entry_stack:
        problems.append("stack not back at its entry")
    want_log = expected_log(case, log_data, claim)
    if rig.log != want_log:
        for index, (got_entry, expect) in enumerate(zip(rig.log, want_log)):
            if got_entry != expect:
                rendered = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in got_entry)
                wanted = " ".join(v if isinstance(v, str) else f"{v:#x}" for v in expect)
                problems.append(f"call {index}: {rendered}, want {wanted}")
                break
        else:
            problems.append(f"{len(rig.log)} calls, want {len(want_log)}")
    after = bytes(machine.mu.mem_read(data, DATA_SIZE))
    want_image = expected_image(case, blob, claim)
    for index in range(DATA_SIZE):
        if after[index] != want_image[index]:
            problems.append(f"data byte {index:#x} is {after[index]:#02x}, want {want_image[index]:#02x}")
            break
    return problems


def fixed_cases():
    def case(no_record=False, noted=0, junk=0xA5A50000, cx=0xC0FFEE01, edi=0xDEADBEEF, esi=0xABCD1234):
        return {"no_record": no_record, "noted": noted, "junk": junk,
                "cx": cx & M32, "edi": edi & M32, "esi": esi & M32, "unit": 0}

    return [
        case(no_record=True),                                   # quest record 0x21 absent: answer 0, one call
        case(),                                                 # a fresh record: the full path
        case(noted=1),                                          # already-noted byte: still rewritten, still 1
        case(junk=0, cx=0, edi=0, esi=0),                       # every incoming register zeroed
        case(noted=0xFF, junk=M32, cx=M32, edi=M32, esi=M32),   # all-ones words and sentinels
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        cases.append({
            "no_record": rng.random() < 0.3,
            "noted": rng.choice((0, 0, 1, rng.randrange(256))),
            "junk": rng.randrange(M32 + 1),
            "cx": (rng.randrange(M32 + 1) | 1),
            "edi": (rng.randrange(M32 + 1) | 1),
            "esi": rng.randrange(M32 + 1),
            "unit": 0,
        })
    return cases


CLAIMS = ("quest_id_wrong", "ecx_dropped", "already_noted_skips", "slot_from_plus_9c",
          "flag_at_67", "null_record_returns_one", "saved_registers_not_restored")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261225)
    parser.add_argument("--count", type=int, default=40)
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
    rng = random.Random(args.seed)
    fixed = fixed_cases()
    cases = fixed + random_cases(rng, args.count - len(fixed))
    for number, case in enumerate(cases):
        case["rig"] = rig
        problems = verify(rig, case)
        if problems:
            raise SystemExit(f"case {number}: " + "; ".join(problems))
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} q33_frozen_anya_note")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for number, case in enumerate(cases):
                problems = verify(rig, case, claim)
                if problems:
                    caught = (number, problems[0])
                    break
            if caught is None:
                raise SystemExit(f"FAIL {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim} — case {caught[0]}: {caught[1]}")
        print("mutants ok")


if __name__ == "__main__":
    main()