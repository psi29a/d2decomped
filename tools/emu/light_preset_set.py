# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's light preset setter FUN_0044c820 (light_preset_set) against
a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python light_preset_set.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0044c820

    0044c820  CMP dword ptr [0x007a0634],0x0 ; the light record's pointer
    0044c827  JZ 0x0044c841                  ; no record: the flag and done
    0044c829  PUSH 0x1                       ; three words that stay for the second call
    0044c82b  PUSH 0x0
    0044c82d  PUSH 0x5
    0044c82f  CALL 0x004646a0                ; takes nothing: it reads DAT_007a6a70
    0044c834  PUSH EAX                       ; its answer joins them
    0044c835  MOV EAX,[0x007a0634]           ; and so does the record, last of all
    0044c83a  PUSH EAX
    0044c83b  CALL 0x0061c240                ; stdcall five words (RET 0x14 at 0x61c322)
    0044c840  RET
    0044c841  MOV byte ptr [0x007a060e],0x1
    0044c848  RET

(`Disasm 0044C820..0044C8A0`, read on 2026-12-21.) Without a record the function only
sets DAT_007a060e to 1. With one, the three words pushed before FUN_004646a0 belong to
the call that follows: FUN_004646a0 takes no stack word (`Disasm 004646A0..00464720`,
whose other exit is `CALL 0x620bb0` — itself `RET 0x4`), and FUN_0061c240 ends
`POP ESI; POP EBP; RET 0x14`, so it takes the record, that answer and 5, 0, 1. That
corrects names.tsv:524, which read `FUN_004646a0(5, 0, 1)`; unnamed-frontier.md:67 has
the same reading. The one caller is `FUN_004a2cb0` at 0x4a2d35.

Both callees are hooked here — the preset answers a value of its own per case — so what
shows is this function's own doing: whether it took each branch, which words reached
the second call in which order, and what it left in the globals around DAT_007a060e and
DAT_007a0634. EAX at the end is whatever the second callee answered.
`--mutation-check` plants one defect at a time in the model: `branch_inverted`,
`preset_call_missing`, `apply_not_called`, `first_of_the_three_wrong`,
`answer_not_passed_on`, `record_and_answer_swapped`, `flag_byte_wrong` and
`ret_leaves_a_word`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESI,
                               UC_X86_REG_EDI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C820
PRESET = 0x4646A0                   # takes no stack word; reads DAT_007a6a70
APPLY = 0x61C240                    # stdcall five words, RET 0x14
RECORD = 0x7A0634                   # the light record's pointer, a dword
FLAG = 0x7A060E                     # the byte set when there is no record
REGION_BASE = 0x7A0600              # the bytes read back around both
REGION_SIZE = 0x40
THREE_WORDS = (5, 0, 1)             # pushed before the preset call
PRESET_MASK = 0x1234ABCD            # a case turns its record into its preset answer
APPLY_ANSWER = 0x5A5A0001           # what the second hooked callee answers
INCOMING_EAX = 0xC0FFEE             # a caller's EAX, which nothing here writes

MASK32 = 0xFFFFFFFF
SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def fill(size, step):
    """The bytes the globals hold before a case: enough that any write shows."""
    return bytearray((step + 0x1D * offset) & 0xFF for offset in range(size))


class Case:
    """One light record pointer; zero means none at all."""

    def __init__(self, record):
        self.record = record & MASK32

    @property
    def has_record(self):
        return self.record != 0

    def __repr__(self):
        return f"record={self.record:#x}"


def fixed_cases():
    """No record, then records at values that could pass for a pointer or a count."""
    return (
        Case(0),
        Case(1),
        Case(MASK32),
        Case(0x80000000),
        Case(0x2A000000),            # an address the emulator has mapped
    )


def random_case(rng):
    record = rng.choice((0, 1, MASK32, 0x80000000, 0x2A000000, rng.getrandbits(32)))
    return Case(record)


class Rig:
    """One emulator; the preset answers a value of its own and the second callee records."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []                     # this case's calls, in order
        self.preset_value = 0               # what this case's preset answers
        self.machine.hook(PRESET, self.on_preset, 0)
        self.machine.hook(APPLY, self.on_apply, 5)

    def on_preset(self, machine):
        """FUN_004646a0: it takes nothing, so only the fact that it ran is recorded."""
        self.calls.append(("preset",))
        return self.preset_value & MASK32

    def on_apply(self, machine):
        """FUN_0061c240: record its five stack words, which are its own to pop."""
        base = machine.mu.reg_read(UC_X86_REG_ESP) + 4
        self.calls.append(("apply", tuple(machine.r32(base + 4 * index) for index in range(5))))
        return 0x5A5A0001

    def run(self, case):
        """Fill the globals around both fields and call FUN_0044c820."""
        machine = self.machine
        pattern = bytes(fill(REGION_SIZE, 0x31))
        machine.mu.mem_write(REGION_BASE, pattern)
        machine.w32(RECORD, case.record)
        self.preset_value = (case.record ^ PRESET_MASK) & MASK32

        self.calls.clear()
        returned = machine.call(FUNC, regs={"eax": INCOMING_EAX}, limit=1000)
        read = machine.mu.reg_read
        return {
            "calls": tuple(self.calls),
            "pattern": pattern,
            "region": bytes(machine.read(REGION_BASE, REGION_SIZE)),
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
        }


def model(case, got, mutation=None):
    """What the setter does: with no record it sets DAT_007a060e to 1 and calls nothing;
    with one, FUN_004646a0 runs for its answer and FUN_0061c240 takes the record, that
    answer and 5, 0, 1 — five words it pops itself."""
    inverted = mutation == "branch_inverted"
    with_record = (case.record != 0) if not inverted else (case.record == 0)

    preset_answer = (case.record ^ PRESET_MASK) & MASK32     # this case's preset answer
    words = [case.record, preset_answer, *THREE_WORDS]
    if mutation == "first_of_the_three_wrong":
        words[2] = 6
    elif mutation == "record_and_answer_swapped":
        words[0], words[1] = words[1], words[0]
    elif mutation == "answer_not_passed_on":
        words[1] = 0

    calls = ()
    if with_record:
        names = ("preset", "apply")
        names = tuple(name for name in names
                      if (name != "preset" or mutation != "preset_call_missing")
                      and (name != "apply" or mutation != "apply_not_called"))
        calls = (("preset",),) + (("apply", tuple(words)),) if len(names) == 2 else \
            (("preset",),) if names == ("preset",) else ()

    region = bytearray(got["pattern"])
    # The record pointer is read and left as it was; only the flag branch writes anything.
    at = RECORD - REGION_BASE
    region[at:at + 4] = case.record.to_bytes(4, "little")
    if not with_record:
        region[FLAG - REGION_BASE] = 0 if mutation == "flag_byte_wrong" else 1

    ran = tuple(name for name, *_ in calls)
    eax = INCOMING_EAX
    if "apply" in ran:
        eax = APPLY_ANSWER                                   # the second callee's answer
    elif "preset" in ran:
        eax = case.record                                    # EAX reloaded with the record
    return {
        "calls": calls,
        "pattern": got["pattern"],
        "region": bytes(region),
        "eax": eax & MASK32,
        "ecx": 0,
        "edx": 0,
        "ebx": 0,
        "esi": 0,
        "edi": 0,
        "ebp": 0,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
    }





MUTATIONS = (
    "branch_inverted", "preset_call_missing", "apply_not_called", "first_of_the_three_wrong",
    "answer_not_passed_on", "record_and_answer_swapped", "flag_byte_wrong",
    "ret_leaves_a_word",
)

KEYS = ("calls", "region", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, got, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} light_preset_set")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()