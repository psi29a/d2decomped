# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00589540 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python q33_kill_anya_monster_timer.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00589540

`FUN_00589540` (`0x589540..0x589576`, 55 bytes) is `Q33_KillAnyaMonsterTimer`
of quests-act5.md, the a5q3 cleanup that runs on the frozen-Anya monster's
event. `ECX` is the quest context and the incoming `EDX` event is dropped on the
floor:

    PUSH EDI
    EDX = 0x21;  EDI = FUN_00543640(ECX, EDX)      ; the record of kind 0x21
    EDI == 0  ->  POP EDI;  RET                    ; no record, nothing else
    EAX = [[EDI+0x18]+0x9c]                        ; the data block's stored GUID
    ECX = [EDI+0x4];  EDX = 1
    EAX = FUN_00552f60(ECX, EDX, EAX)              ; the unit that GUID finds
    EAX == 0  ->  POP EDI;  RET                    ; nothing to clean up
    PUSH ESI;  ESI = EAX;  CALL FUN_00589340       ; A5Q3_KillMonsterInstantly(ESI, EDI)
    POP ESI;  POP EDI;  RET

`FUN_00589340` is a custom call reading `ESI` the object and `EDI` the record, so
the record has to survive the unit lookup in `EDI` and the object has to arrive
in `ESI`. Both are callee-saved and both are restored here, and nothing loads
`ECX` or `EDX` between the unit lookup and that call: whatever the lookup leaves
there goes in with it.

The three callees are hooked. A case's observables are the ordered log of the
calls — the kind handed to the record lookup, the base, type and GUID of the
unit lookup, the object plus `ECX`/`EDX` of the kill — with the returned `EAX`,
`EDI`, `ESI` and the ESP after the `ret`. `--mutation-check` plants one defect
at a time in the model and requires each of them to be caught.

`d2d` has no counterpart of this function yet.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x589540
FIND_RECORD = 0x543640        # ECX the context, EDX the kind: the record of that kind, 0 when absent
KIND = 0x21                   # a5q3's quest record kind
FIND_UNIT = 0x552F60          # ECX a base, EDX the unit type, one stack dword the GUID
UNIT_TYPE = 1
KILL = 0x589340               # A5Q3_KillMonsterInstantly: ESI the object, EDI the record
RECORD_BASE = 0x4             # the record's base field
RECORD_DATA = 0x18            # the record's data block pointer
GUID = 0x9C                   # nAnyaCorpseGUID inside the data block
GUID_DECOY = 0x98
EVENT = 0x1234_ABCD         # the incoming event pointer, which the function drops
BASE_DECOY = 0x8
RECORD_BLOCK = 0x20
DATA_BLOCK = 0xB0
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000      # where emu.Emu.call starts
ESP_AFTER_RET = SP_INIT         # no stack arguments and no cleanup
KEYS = ("calls", "returned", "edi", "esi", "esp")

Case = namedtuple("Case", "record_null base guid found ecx_after edx_after answer")


class Rig:
    """One emulator with the three callees hooked; each case scripts what they answer."""

    def __init__(self, exe, seed):
        self.machine = emu.Emu(exe)
        self.rng = random.Random(seed ^ 0x5EED)
        self.record = self.machine.alloc(RECORD_BLOCK)
        self.data = self.machine.alloc(DATA_BLOCK)
        self.calls = []
        self.has_record = False
        self.found = 0
        self.ecx_after = 0
        self.edx_after = 0
        self.answer = 0
        self.machine.hook(FIND_RECORD, self.find_record, 0)
        self.machine.hook(FIND_UNIT, self.find_unit, 1)
        self.machine.hook(KILL, self.kill, 0)

    def find_record(self, machine):
        mu = machine.mu
        self.calls.append(("record", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return self.record if self.has_record else 0

    def find_unit(self, machine):
        mu = machine.mu
        self.calls.append(("unit", mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX), machine.arg(0)))
        mu.reg_write(UC_X86_REG_ECX, self.ecx_after)     # what the lookup leaves behind
        mu.reg_write(UC_X86_REG_EDX, self.edx_after)
        return self.found

    def kill(self, machine):
        mu = machine.mu
        self.calls.append(("kill", mu.reg_read(UC_X86_REG_ESI), mu.reg_read(UC_X86_REG_EDI),
                           mu.reg_read(UC_X86_REG_ECX), mu.reg_read(UC_X86_REG_EDX)))
        return self.answer

    def run(self, case, edi, esi):
        """Call FUN_00589540 with the case's context in ECX; return what it did."""
        machine = self.machine
        self.calls = []
        self.has_record = not case.record_null
        self.found = case.found
        self.ecx_after = case.ecx_after
        self.edx_after = case.edx_after
        self.answer = case.answer
        machine.w32(self.record + RECORD_BASE, case.base)
        machine.w32(self.record + BASE_DECOY, case.base ^ 0x5A5A)
        machine.w32(self.record + RECORD_DATA, self.data)
        machine.w32(self.data + GUID, case.guid)
        machine.w32(self.data + GUID_DECOY, case.guid ^ 0xA5A5)
        machine.call(FUNC, ecx=entry_context(case), edx=EVENT,
                     regs={"edi": edi, "esi": esi}, limit=CALL_LIMIT)
        mu = machine.mu
        return {"calls": tuple(self.calls), "returned": mu.reg_read(UC_X86_REG_EAX),
                "edi": mu.reg_read(UC_X86_REG_EDI), "esi": mu.reg_read(UC_X86_REG_ESI),
                "esp": mu.reg_read(UC_X86_REG_ESP), "eip": mu.reg_read(UC_X86_REG_EIP)}


def entry_context(case):
    """The entry ECX quest context, distinct from the record's game field."""
    return case.base ^ 0x13579BDF


def fixed_cases():
    """No record, a record with no unit behind the GUID, and the plain hit."""
    return [
        Case(True, 0x100, 0x200, 0x300, 0x400, 0x500, 0x600),
        Case(False, 0x100, 0x200, 0, 0x400, 0x500, 0x600),
        Case(False, 0x100, 0x200, 0x300, 0x400, 0x500, 0x600),
        Case(False, 0, 0, 0, 0, 0, 0),
        Case(False, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF, 0xFFFF_FFFF),
        Case(False, 0x8000_0000, 1, 2, 3, 4, 5),
    ]


def random_case(rng):
    words = [0, 1, 0xFFFF, 0x8000_0000, 0xFFFF_FFFF, rng.getrandbits(32)]
    pick = rng.choice
    return Case(pick([True, False]), pick(words), pick(words), pick(words),
                pick(words), pick(words), pick(words))


def model(case, edi, esi, record, mutation=None):
    """What FUN_00589540 should do, from the disassembly only."""
    context = case.edx_after if mutation == "ecx_is_the_event" else entry_context(case)
    if case.record_null:
        return {"calls": (("record", context, KIND),),
                "returned": case.answer if mutation == "record_null_answers" else 0,
                "edi": 0 if mutation == "edi_clobbered" else edi,
                "esi": esi, "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}
    calls = [("record", context, 0x20 if mutation == "kind_is_0x20" else KIND)]
    guid = case.guid
    if mutation == "guid_from_decoy":
        guid = case.guid ^ 0xA5A5
    base = case.base
    if mutation == "base_from_decoy":
        base = case.base ^ 0x5A5A
    calls.append(("unit", base, 0 if mutation == "unit_type_is_zero" else UNIT_TYPE, guid))
    kill = case.found or mutation == "kill_when_missing"
    if kill and mutation != "kill_not_called":
        ecx = case.base if mutation == "kill_sees_the_base" else case.ecx_after
        calls.append(("kill", case.found, record, ecx, case.edx_after))
    returned = 0
    if kill and mutation != "kill_not_called":
        returned = 0 if mutation == "answer_dropped" else case.answer
    return {"calls": tuple(calls), "returned": returned,
            "edi": 0 if mutation == "edi_clobbered" else edi,
            "esi": case.found if mutation == "esi_clobbered" else esi,
            "esp": ESP_AFTER_RET, "eip": emu.RET_MAGIC}


MUTATIONS = (
    "kind_is_0x20", "ecx_is_the_event", "record_null_answers", "unit_type_is_zero", "guid_from_decoy",
    "base_from_decoy", "kill_when_missing", "kill_not_called", "kill_sees_the_base", "answer_dropped",
    "edi_clobbered", "esi_clobbered",
)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    rig.rng.seed(seed ^ 0x5EED)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        edi = rig.rng.randrange(1, 1 << 32)
        esi = rig.rng.randrange(1, 1 << 32)
        got = rig.run(case, edi, esi)
        want = model(case, edi, esi, rig.record, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={tuple(case)!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe), args.seed)
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"(q33_kill_anya_monster_timer)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()