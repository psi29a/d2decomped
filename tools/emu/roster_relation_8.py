# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's roster hostility check FUN_00479ce0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python roster_relation_8.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: 00479ce0

    00479ce0  PUSH ESI
    00479ce1  MOV ESI,ECX                    ; the record
    00479ce3  TEST ESI,ESI
    00479ce5  JZ 0x00479d0f                  ; no record: 0, and nothing else runs
    00479ce7  CALL 0x00463dd0                ; the local player's unit pointer
    00479cec  TEST EAX,EAX
    00479cee  JNZ 0x00479cf5
    00479cf0  OR EAX,0xffffffff              ; no local player: its id is -1
    00479cf3  JMP 0x00479cf8                 ; and the question is still asked
    00479cf5  MOV EAX,dword ptr [EAX + 0xc]  ; otherwise that unit's id
    00479cf8  MOV EDX,dword ptr [ESI + 0x10] ; the record's id, into EDX
    00479cfb  PUSH 0x8                       ; the hostile bit
    00479cfd  MOV ECX,EAX                    ; and the local id in ECX: this way round
    00479cff  CALL 0x004dc440
    00479d04  TEST EAX,EAX
    00479d06  JZ 0x00479d0f
    00479d08  MOV EAX,0x1                    ; a set bit answers exactly 1
    00479d0d  POP ESI
    00479d0e  RET
    00479d0f  XOR EAX,EAX
    00479d11  POP ESI
    00479d12  RET

(`Disasm 00479CE0..00479D30`, 80 bytes, read on 2026-12-21; this function ends at the `RET` of
0x479d12 and 0x479d20 starts the next one.) Fastcall ECX a roster record. It answers exactly 0 or
1 and writes nothing. A null record gives up before any other work; with a record it asks about
the hostile bit of the local player's own relation list, keyed by the record — the order
`FUN_0047a5b0` has the other way round — and with no local player at all it asks anyway, passing
-1 where that unit's id would go.

`FUN_00463dd0` is `MOV EAX,[0x7a6a70]; RET`, so the local unit's pointer comes from that global on
every call; its own code runs here. `FUN_004dc440` takes its mask on the stack and ends
`POP EDI; POP ESI; POP EBP; RET 0x4` (`Disasm 004DC440..004DC4A0`, reading `[EBP + 0x8]`), so it
consumes one stack word: it looks up the first id's relation list and answers that entry's word
masked, or 0.

names.tsv:943 and party.md:442 name this `roster_relation_8`, the hostile bit from the local
player to a record; `XrefsTo 00479ce0` puts its three callers at 0x49a0c6 in `FUN_0049a090`,
0x49b5c5 in `FUN_0049b330` and 0x49b9b9 in `FUN_0049b990`.

A case lays out a record block and a local unit block, both pattern-filled with their id words in
place, plants the global at 0x7a6a70 and calls with ECX the record. `FUN_004dc440` is hooked and
records the registers it was entered in and the word behind the return address. The observables
are that log, EAX at the end, ESP there, ECX/EDX back at whatever was passed on, EBX/ESI/EDI/EBP
back at what came in, EIP == emu.RET_MAGIC, every byte of both blocks and the planted global.
`--mutation-check` plants one defect at a time in the model: `null_record_not_tested`,
`no_local_player_skips_the_call`, `missing_local_id_zeroed`, `ids_swapped`,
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
FUNC = 0x479CE0
LOCAL_UNIT_GLOBAL = 0x7A6A70          # DAT_007a6a70, read by FUN_00463dd0 on every call
RELATION = 0x4DC440                   # (ECX id, EDX id, one stack word the mask); RET 0x4
RECORD_ID_OFF = 0x10                  # the record's id
LOCAL_ID_OFF = 0xC                    # the local unit's id
WRONG_RECORD_OFF = 0x8                # a neighbour of it, never read here
MASK = 8                              # PUSH 0x8: the hostile bit
LOOT_MASK = 1                         # what its sibling FUN_00479c20 pushes instead
NO_LOCAL_ID = 0xFFFFFFFF              # OR EAX,0xffffffff for a player that is not there
BLOCK_SIZE = 0x60

MASK32 = 0xFFFFFFFF
NULL_READ = 0                         # a word read through a null pointer, as one dropped test reads
RELATION_ANSWER = 8                   # the hostile bit of its own
NO_RELATION = 0                       # no such relation
OTHER_RELATION = 0x800                # set and not one, so an answer of it shows
# Registers a caller leaves behind. This function saves ESI itself and never touches EBX, EDI or
# EBP, so all four come back as they went in; ECX and EDX carry what it passes on.
INCOMING_EBX = 0x0B1EBAAD
INCOMING_EDX = 0xD2EDA5B
INCOMING_ESI = 0x479CE0A              # not the record's address, so a missing pop shows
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
        """Lay out the two blocks, plant the global and call FUN_00479ce0 with the record."""
        machine = self.machine
        record = machine.alloc(BLOCK_SIZE + 16)
        local = machine.alloc(BLOCK_SIZE + 16)
        machine.mu.mem_write(record, bytes(fill(BLOCK_SIZE, 0x2A)))
        filled = bytearray(fill(BLOCK_SIZE, 0x5B))
        if case.local_id is not None:
            filled[LOCAL_ID_OFF:LOCAL_ID_OFF + 4] = (case.local_id & MASK32).to_bytes(4, "little")
        machine.mu.mem_write(local, bytes(filled))
        machine.w32(LOCAL_UNIT_GLOBAL, local if case.local_id is not None else 0)

        self.calls = ()
        self.answer = case.relation
        record_before = bytes(machine.read(record, BLOCK_SIZE))
        local_before = bytes(machine.read(local, BLOCK_SIZE))
        global_before = machine.r32(LOCAL_UNIT_GLOBAL)
        returned = machine.call(FUNC, ecx=record if case.has_record else 0, edx=INCOMING_EDX,
                                limit=1000, regs={"ebx": INCOMING_EBX, "esi": INCOMING_ESI,
                                                  "edi": INCOMING_EDI, "ebp": INCOMING_EBP})
        read = machine.mu.reg_read
        return {
            "record": record,
            "local": local,
            "record_before": record_before,
            "local_before": local_before,
            "global_before": global_before,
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
        }


def word(block, offset):
    """One word of a block as the emulator holds it."""
    return int.from_bytes(block[offset:offset + 4], "little")


# Removing its own word and returning leaves the stack where it was found.
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1000


def model(case, got, mutation=None):
    """What it does: a null record gives up at once; otherwise it takes the local unit's id — -1
    when there is no local player — and answers 1 when FUN_004dc440 of the two ids under mask 8 is
    nonzero. ESI goes back as it came in and nothing is written."""
    # The blocks exist whatever the case; a dropped test still reads through its null pointer, so
    # that word answers 0 rather than the block's own.
    record_id = word(got["record_before"], RECORD_ID_OFF) if case.has_record else NULL_READ
    local_word = (word(got["local_before"], LOCAL_ID_OFF) if case.local_id is not None
                  else NO_LOCAL_ID)

    asked = True
    if not case.has_record and mutation != "null_record_not_tested":
        asked = False                                 # a port that gives up on no record at all
    if case.local_id is None and mutation == "no_local_player_skips_the_call":
        asked = False                                 # one that stops when there is nobody local

    if mutation == "ids_swapped":                     # the order FUN_0047a5b0 has
        passed = (record_id, local_word)
    elif mutation == "local_id_not_dereferenced":     # its block instead of its id
        passed = (got["local"], record_id)
    else:
        wrong_record = word(got["record_before"], WRONG_RECORD_OFF) \
            if mutation == "record_id_offset_wrong" else record_id
        missing_zero = 0 if mutation == "missing_local_id_zeroed" and case.local_id is None \
            else local_word
        passed = (missing_zero, wrong_record)

    nonzero = case.relation != 0
    tested = not nonzero if mutation == "relation_test_inverted" else nonzero
    if not asked:
        answer = 0                                    # XOR EAX,EAX on either way out
    elif mutation == "answer_is_the_relation":         # the relation word handed back
        answer = case.relation
    else:
        answer = 1 if tested else 0

    left = mutation == "esi_not_restored"             # ESI not put back
    return {
        "calls": ((passed[0], passed[1], (LOOT_MASK if mutation == "mask_is_loot_mask"
                                         else MASK,)),) if asked else (),
        "eax": answer,
        "ecx": passed[0] if asked else (got["record"] if case.has_record else 0),
        # EDX carries the record's id only into the call this function makes
        "edx": passed[1] if asked else INCOMING_EDX,
        "ebx": INCOMING_EBX,
        "esi": (got["record"] if case.has_record else 0) if left else INCOMING_ESI,
        "edi": INCOMING_EDI,
        "ebp": INCOMING_EBP,
        "esp": ENTRY_SP + (4 if mutation == "ret_leaves_a_word" else 0),
        "eip": emu.RET_MAGIC,
        "record_after": got["record_before"],
        "local_after": got["local_before"],
        "global_after": got["global_before"],
    }


MUTATIONS = (
    "null_record_not_tested", "no_local_player_skips_the_call", "missing_local_id_zeroed",
    "ids_swapped", "local_id_not_dereferenced", "record_id_offset_wrong", "mask_is_loot_mask",
    "answer_is_the_relation", "relation_test_inverted", "esi_not_restored", "ret_leaves_a_word",
)

KEYS = ("calls", "eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "eip",
        "record_after", "local_after", "global_after")


def fixed_cases():
    """The hostile bit set, absent and set without being one, a null record with and without a
    local player, no local player at all and ids that read as addresses or negative."""
    return (
        Case(True, 0x2A00, RELATION_ANSWER),
        Case(True, 0x2A00, NO_RELATION),
        Case(True, 0x2A00, OTHER_RELATION),           # set and not one
        Case(False, 0x2A00, RELATION_ANSWER),         # no record: nothing runs at all
        Case(False, None, RELATION_ANSWER),
        Case(True, None, RELATION_ANSWER),            # no local player: it asks with -1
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} roster_relation_8")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()