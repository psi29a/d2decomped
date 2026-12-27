# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster relation test FUN_0047a5b0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_other_hostile_to_local.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 0047a5b0

    0047a5b0  PUSH ESI
    0047a5b1  MOV ESI,ECX                    ; the record
    0047a5b3  CALL 0x00463dd0                ; the local player's unit pointer
    0047a5b8  TEST ESI,ESI                   ; the record is tested after that lookup ran
    0047a5ba  JZ 0x0047a5da
    0047a5bc  TEST EAX,EAX                   ; and so is the local player's absence
    0047a5be  JZ 0x0047a5da
    0047a5c0  MOV EAX,dword ptr [EAX + 0xc]  ; the local unit's id
    0047a5c3  MOV ECX,dword ptr [ESI + 0x10] ; the record's id, into ECX
    0047a5c6  PUSH 0x8                       ; the relation mask
    0047a5c8  MOV EDX,EAX                    ; and the local id, into EDX
    0047a5ca  CALL 0x004dc440                ; (record id, local id, 8) - the order FUN_0047a5e0 has
    0047a5cf  TEST EAX,EAX
    0047a5d1  JZ 0x0047a5da
    0047a5d3  MOV EAX,0x1                    ; a nonempty relation answers exactly 1
    0047a5d8  POP ESI
    0047a5d9  RET
    0047a5da  XOR EAX,EAX
    0047a5dc  POP ESI
    0047a5dd  RET

(`Disasm 0047A5B0..0047A690`, 144 bytes, read on 2026-12-21; the function ends at the `RET` of
0x47a5dd and 0x47a5e0 starts the next one.) Fastcall ECX a roster record. It answers exactly
either 0 or 1, never the relation word itself, and writes nothing.

The two callees are read as far as this claim needs. `FUN_00463dd0` is `MOV EAX,[0x7a6a70];
RET` (`Disasm 00463DD0..00463E80`): the local player's unit pointer, taken from that global on
every call and before either null test runs. `FUN_004dc440` takes its mask on the stack and
ends `POP EDI; POP ESI; POP EBP; RET 0x4` (`Disasm 004DC440..004DC4A0`, reading `[EBP + 0x8]`),
so one stack word is consumed. This function saves and restores only ESI, so EBX, EDI and EBP
come back as they went in.

names.tsv:968 and party.md:459 name this `roster_other_hostile_to_local`;
`XrefsTo 0047a5b0` puts its two callers at 0x49b0ea in `FUN_0049b030` and 0x49c30a in
`FUN_0049c270`. Its three siblings are the same shape with one thing changed each: 0x47a5e0
swaps the two ids, 0x47a610 uses mask 1 and 0x47a640 does both.

A case lays out a record block and a local unit block, both pattern-filled with their id word
in place, plants the global at 0x7a6a70, and calls with ECX the record. `FUN_004dc440` is
hooked and records the registers it was entered in and the word behind the return address;
the local unit's lookup runs game.exe's own code. The observables are that log, EAX at the
end, ESP there, ECX/EDX back at whatever was passed on, EBX/ESI/EDI/EBP, EIP == emu.RET_MAGIC,
every byte of both blocks and the planted global itself. `--mutation-check` plants one defect
at a time in the model: `record_null_test_dropped`, `local_null_test_dropped`, `ids_swapped`,
`local_id_not_dereferenced`, `record_id_offset_wrong`, `mask_is_loot_mask`,
`answer_is_the_relation`, `relation_test_inverted`, `esi_not_restored` and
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
FUNC = 0x47A5B0
LOCAL_UNIT_GLOBAL = 0x7A6A70          # DAT_007a6a70, read by FUN_00463dd0 on every call
RELATION = 0x4DC440                   # (ECX id, EDX id, one stack word the mask); RET 0x4
RECORD_ID_OFF = 0x10                  # the record's id
LOCAL_ID_OFF = 0xC                    # the local unit's id
WRONG_RECORD_OFF = 0x8                # a neighbour of it, never read here
MASK = 8                              # PUSH 0x8: what this function passes
LOOT_MASK = 1                         # what its sibling FUN_0047a610 pushes instead
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
NULL_READ = 0                         # a word read through a null pointer, as one dropped test reads
RELATION_ANSWER = 0x8                 # a relation word with the mask's own bit set
NO_RELATION = 0                       # no relation of that kind
OTHER_RELATION = 0x800                # nonzero and not one, so an answer of it shows
# Registers a caller leaves behind. This function saves ESI itself and never touches EBX, EDI
# or EBP, so all four come back as they went in; EDX is set only when it asks anything.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xD2EDA5B              # nothing leaves a caller's EDX in this function's way
INCOMING_ESI = 0x47A5B0F              # not the record's address, so a missing pop shows
INCOMING_EDI = 0x29A0BEEF
INCOMING_EBP = 0xBEEFBAAD


def fill(size, step):
    """The bytes a block holds around its own fields: enough that any write shows."""
    return bytearray((step + 0x1F * offset) & 0xFF for offset in range(size))


class Case:
    """One record and local unit, or the absence of either, and what the relation answers.
    """

    def __init__(self, has_record=True, local_id=0x2A00, relation=RELATION_ANSWER):
        self.has_record = has_record
        self.local_id = local_id                      # None: no local player at all
        self.relation = relation & MASK32

    def __repr__(self):
        record = "record" if self.has_record else "no record"
        local = f"local id {self.local_id:#x}" if self.local_id is not None else "no local"
        return f"{record}, {local}, relation={self.relation:#x}"


class Rig:
    """One emulator with the relation lookup hooked; it records its registers and its word."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = ()
        self.answer = RELATION_ANSWER
        # RET 0x4: the callee consumes the mask itself.
        self.machine.hook(RELATION, lambda current: self.on_call(current), 1)

    def on_call(self, machine):
        """Record which registers this function passed on and the word behind the return."""
        read = machine.mu.reg_read
        taken = tuple(machine.r32(read(UC_X86_REG_ESP) + 4 + 4 * index) for index in range(1))
        self.calls += ((read(UC_X86_REG_ECX), read(UC_X86_REG_EDX), taken),)
        return self.answer

    def run(self, case):
        """Lay out the two blocks, plant the global and call FUN_0047a5b0 with the record."""
        machine = self.machine
        record = machine.alloc(BLOCK_SIZE + 16)
        local = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(record, bytes(fill(BLOCK_SIZE, 0x2A)))
        filled = bytearray(fill(BLOCK_SIZE, 0x5B))
        if case.local_id is not None:
            filled[LOCAL_ID_OFF:LOCAL_ID_OFF + 4] = (case.local_id & MASK32).to_bytes(4, "little")
        machine.mu.mem_write(local, bytes(filled))
        machine.w32(LOCAL_UNIT_GLOBAL, local if case.local_id is not None else 0)
        record_before = bytes(machine.read(record, BLOCK_SIZE))
        local_before = bytes(machine.read(local, BLOCK_SIZE))
        global_before = machine.r32(LOCAL_UNIT_GLOBAL)

        self.calls = ()
        self.answer = case.relation
        returned = machine.call(FUNC, ecx=record if case.has_record else 0, edx=INCOMING_EDX,
                                limit=1000,
                                regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                      "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "record": record,
            "local": local,
            "calls": self.calls,
            "eax": returned,
            "ecx": read(UC_X86_REG_ECX),
            "edx": read(UC_X86_REG_EDX),
            "ebx": read(UC_X86_REG_EBX),
            "esi": read(UC_X86_REG_ESI),
            "edi": read(UC_X86_REG_EDI),
            "ebp": read(UC_X86_REG_EBP),
            "esp": read(UC_X86_REG_ESP),
            "eip": read(UC_X86_REG_EIP),
            "record_after": bytes(machine.read(record, BLOCK_SIZE)),
            "local_after": bytes(machine.read(local, BLOCK_SIZE)),
            "global_after": machine.r32(LOCAL_UNIT_GLOBAL),
            "record_before": record_before,
            "local_before": local_before,
            "global_before": global_before,
        }


def word(block, offset):
    """One word of a block as the emulator holds it."""
    return int.from_bytes(block[offset:offset + 4], "little")


SP_TOP = emu.STACK + emu.STACK_SIZE - 0x1000   # where emu.Emu.call starts


def model(case, got, mutation=None):
    """What it does: read the local player's pointer whatever happens next, give up on a null
    record or no local player, else ask about the relation of the two ids with mask 8 and
    answer 1 when that is nonzero. ESI goes back as it came in and nothing is written."""
    # The blocks exist whatever the case; a dropped test still reads through its null pointer,
    # so that word answers 0 rather than the block's own.
    record_id = word(got["record_before"], RECORD_ID_OFF) if case.has_record else NULL_READ
    local_id = word(got["local_before"], LOCAL_ID_OFF) if case.local_id is not None else NULL_READ

    asked = True
    if not case.has_record and mutation != "record_null_test_dropped":
        asked = False                                 # a port that skips the record's test
    if case.local_id is None and mutation != "local_null_test_dropped":
        asked = False                                 # one that asks with no local player

    if mutation == "ids_swapped":                     # the order FUN_0047a5e0 has
        passed = (local_id, record_id)
    elif asked:
        wrong_record = word(got["record_before"], WRONG_RECORD_OFF) \
            if mutation == "record_id_offset_wrong" else record_id
        local_word = got["local"] if mutation == "local_id_not_dereferenced" else local_id
        passed = (wrong_record, local_word)

    nonzero = case.relation != 0
    tested = not nonzero if mutation == "relation_test_inverted" else nonzero
    if not asked:
        answer = 0
    elif mutation == "answer_is_the_relation":         # the relation word handed back
        answer = case.relation
    else:
        answer = 1 if tested else 0

    left = mutation == "esi_not_restored"             # ESI not put back
    return {
        "calls": ((passed[0], passed[1], (MASK if mutation != "mask_is_loot_mask"
                                         else LOOT_MASK,)),) if asked else (),
        "eax": answer,
        "ecx": passed[0] if asked else (got["record"] if case.has_record else 0),
        # EDX carries the local id only into the call this function makes
        "edx": passed[1] if asked else INCOMING_EDX,
        "ebx": INCOMING_EBX,
        "esi": (got["record"] if case.has_record else 0) if left else INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": SP_TOP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "record_after": got["record_before"],
        "local_after": got["local_before"],
        "global_after": got["global_before"],
    }


MUTATIONS = (
    "record_null_test_dropped", "local_null_test_dropped", "ids_swapped",
    "local_id_not_dereferenced", "record_id_offset_wrong", "mask_is_loot_mask",
    "answer_is_the_relation", "relation_test_inverted", "esi_not_restored",
    "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip",
        "record_after", "local_after", "global_after")


def fixed_cases():
    """A relation of that kind, one that is not, an answer that is not one and no local player;
    each id word differs from the words around it."""
    return (
        Case(True, 0x2A00, RELATION_ANSWER),
        Case(True, 0x2A00, NO_RELATION),
        Case(True, 0x2A00, OTHER_RELATION),           # nonzero and not one
        Case(False, 0x2A00, RELATION_ANSWER),         # no record: the lookup still runs
        Case(True, None, RELATION_ANSWER),            # no local player
        Case(False, None, RELATION_ANSWER),
        Case(True, MASK32, OTHER_RELATION),           # an id read as negative
        Case(True, 0x2A00, MASK32 - 1),               # a relation word of its own bits
    )


def random_case(rng):
    local_id = rng.choice((None, 0, rng.getrandbits(32) | 1, rng.getrandbits(32)))
    relation = rng.choice((0, 1, 8, rng.getrandbits(32), MASK32))
    return Case(rng.choice((True, False)), local_id, relation)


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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} "
          f"roster_other_hostile_to_local")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()