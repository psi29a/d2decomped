# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004c5910 (party_pair_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python party_pair_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004c5910

FUN_004c5910 answers EAX (74 bytes, 0x4c5910..0x4c595a); its only caller
is FUN_004c5960 (game-calls.tsv). Measured body:

1. The incoming EAX is dead: both paths overwrite it (`OR EAX,-1` when the
   EDX record is null, `MOV EAX,[EDX+0xc]` otherwise) before any use.
2. With a record in EDX: type word `[EDX] == 1` resolves the id through
   `FUN_00479150([EDX+0xc])` (the owner lookup); an answer of -1 signed
   returns 0 at once, anything else is the second pair id. Any other type
   word uses `[EDX+0xc]` directly. With EDX null the second id is -1.
3. The first pair id is `[ECX+0xc]`, or -1 when ECX is null. Then
   `roster_same_party_pair(A, P)` (FUN_0047a520: both roster records exist,
   their `+0x22` words equal and not 0xffff) is normalised to 0/1 by
   NEG/SBB/NEG.

## The oracle

Each case plants the two input records and a roster; `FUN_004792e0`
(roster_find) resolves ids through the planted dict and `FUN_00479150`
answers the planted owner id, so FUN_004c5910 and FUN_0047a520 run natively.
The observations are EAX, EIP and ESP against a model written from the
disassembly; ids -1 and 0 carry fixed roster records so the null-path
mutants differ from a plain zero. Mutants `null_edx_as_zero`,
`null_ecx_as_zero`, `owner_skipped`, `type_one_test_wrong`,
`owner_minus_one_continues`, `party_word_dword_compare` and
`answer_inverted` plant model faults; each is caught at the default count
and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x4C5910
NAME = "party_pair_check"
ROSTER_FIND = 0x4792E0        # roster_find: the pair resolves ids through it
OWNER_LOOKUP = 0x479150       # FUN_00479150: owner id for a type-1 unit
RECORD_SIZE = 0x40            # the +0x22 party word is all a record needs
BUF_COUNT = 24                # more ids than any case can name at once
PARTY_AT_NEG1 = 9             # the permanent records for ids -1 and 0 ...
PARTY_AT_ZERO = 4             # ... which make zero differ from null
LIMIT = 600                   # the pair is a dozen instructions plus stubs
STOCK = ("85d2" "56" "8bf1" "7519" "83c8ff" "85f6" "752a" "83c9ff" "8bd0"
         "e8f84bfbff" "f7d8" "1bc0" "f7d8" "5ec3" "833a01" "8b420c" "75e2"
         "8bc8" "e81138fbff" "83f8ff" "75d6" "33c0" "5ec3" "8b4e0c" "8bd0"
         "e8ce4bfbff" "f7d8" "1bc0" "f7d8" "5ec3")


def stock_bytes(machine):
    """The body the model rebuilds, so a patched exe claims nothing."""
    want = bytes.fromhex(STOCK)
    got = bytes(machine.read(ADDR, len(want)))
    if got != want:
        raise SystemExit(f"FUN_{ADDR:08x} does not carry the {len(want)} body this oracle "
                         f"reads: {got.hex()}")


def planted(case):
    """The roster a case plants: u32 id keys to the dwords at record +0x22.

    A `None` party leaves that id without a record. Ids -1 and 0 always carry
    records so an accidental zero cannot imitate a null.
    """
    (_, _ecx_null, a_id, party_a, _edx_null, _edx_type, p_id, party_p, owner,
     party_o) = case
    roster = {0xFFFFFFFF: PARTY_AT_NEG1, 0: PARTY_AT_ZERO}
    for key, party in ((a_id, party_a), (p_id, party_p), (owner, party_o)):
        if party is not None:
            roster[key & 0xFFFFFFFF] = party
    return roster


class Rig:
    """One emulator; per case it plants the records and the two hooks' answers."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        stock_bytes(machine)
        self.ecx_record = machine.alloc(RECORD_SIZE)
        self.edx_record = machine.alloc(RECORD_SIZE)
        self.record_pool = [machine.alloc(RECORD_SIZE) for _ in range(BUF_COUNT)]
        self.roster = {}
        self.owner_id = 0
        machine.hook(ROSTER_FIND, lambda current: self.roster.get(
            current.mu.reg_read(UC_X86_REG_EDX), 0), 0)
        machine.hook(OWNER_LOOKUP, lambda current: self.owner_id, 0)

    def run(self, case):
        (seed, ecx_null, a_id, _party_a, edx_null, edx_type, p_id, _party_p,
         owner, _party_o) = case
        machine = self.machine
        self.roster = {}
        for index, (unit_id, party) in enumerate(sorted(planted(case).items())):
            buffer = self.record_pool[index]
            machine.w32(buffer + 0x22, party & 0xFFFFFFFF)
            self.roster[unit_id] = buffer
        machine.w32(self.ecx_record + 0xC, a_id & 0xFFFFFFFF)
        machine.w32(self.edx_record, edx_type & 0xFFFFFFFF)
        machine.w32(self.edx_record + 0xC, p_id & 0xFFFFFFFF)
        self.owner_id = owner & 0xFFFFFFFF
        result = machine.call(ADDR, ecx=0 if ecx_null else self.ecx_record,
                              edx=0 if edx_null else self.edx_record, limit=LIMIT)
        return {"eax": result,
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def pair_answer(roster, unit_id_a, unit_id_b, mutation=None):
    """roster_same_party_pair over the planted dict: both records exist, their
    +0x22 words equal and not 0xffff. The mutant compares whole dwords."""
    word_a, word_b = roster.get(unit_id_a), roster.get(unit_id_b)
    if word_a is None or word_b is None:
        return 0
    if mutation == "party_word_dword_compare":
        return int(word_a == word_b and (word_a & 0xFFFF) != 0xFFFF)
    return int((word_a & 0xFFFF) == (word_b & 0xFFFF) and (word_a & 0xFFFF) != 0xFFFF)


def model(rig, case, mutation=None):
    """What FUN_004c5910 should answer, from the disassembly and the case."""
    (_, ecx_null, a_id, party_a, edx_null, edx_type, p_id, _party_p, owner,
     _party_o) = case
    roster = planted(case)
    owner_path = (edx_type == 1) if mutation != "type_one_test_wrong" \
        else edx_type in (1, 2)
    if not edx_null and owner_path and mutation != "owner_skipped":
        signed_owner = owner - (0x100000000 if owner >= 0x80000000 else 0)
        if signed_owner == -1 and mutation != "owner_minus_one_continues":
            return {"eax": 0, "eip": emu.RET_MAGIC,
                    "esp": emu.STACK + emu.STACK_SIZE - 0x1000}
        second_id = owner & 0xFFFFFFFF
    elif not edx_null:
        second_id = p_id & 0xFFFFFFFF
    elif mutation == "null_edx_as_zero":
        second_id = 0
    else:
        second_id = 0xFFFFFFFF
    if ecx_null and mutation == "null_ecx_as_zero":
        first_id = 0
    elif ecx_null:
        first_id = 0xFFFFFFFF
    else:
        first_id = a_id & 0xFFFFFFFF
    answer = pair_answer(roster, first_id, second_id, mutation)
    if mutation == "answer_inverted":
        answer ^= 1
    return {"eax": answer,
            "eip": emu.RET_MAGIC,
            # PUSH ESI and the plain RET balance; ESP ends at the call base.
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000}


def fixed_cases():
    """(seed, ecx_null, a_id, party_a, edx_null, type, p_id, party_p, owner, party_o).

    A None party leaves that id without a roster record; each mutant has a
    fixed case whose truth answer differs from the planted fault.
    """
    return [
        (0, 0, 101, 3, 0, 0, 202, 3, 777, None),         # equal party: hit
        (1, 0, 101, 3, 0, 0, 202, 4, 777, None),         # party mismatch
        (2, 0, 101, 0xFFFF, 0, 0, 202, 0xFFFF, 777, None),  # both 0xffff: miss
        (3, 0, 101, None, 0, 0, 202, 3, 777, None),      # first record absent
        (4, 1, 101, None, 1, 0, 202, None, 777, None),   # both sides null: -1/-1 hit
        (5, 0, 101, 9, 1, 0, 202, None, 777, None),      # EDX null: -1 record hit
        (6, 0, 101, 3, 0, 1, 202, None, 55, 3),          # owner path: its party matches
        (7, 0, 101, 3, 0, 2, 202, 3, 55, 9),             # type 2 uses its own id
        (8, 0, 101, 9, 0, 1, 202, None, -1, None),       # owner -1 answers 0 at once
        (9, 0, 101, 0x40009, 0, 0, 202, 9, 777, None),   # equal words, different dwords
    ]


def random_case(rng):
    def party():
        return rng.choice((3, 4, 9, 0xFFFF, 0x40009, rng.getrandbits(16)))
    case_id = rng.choice((101, 202, -1, 0, 55, rng.getrandbits(8)))
    second = rng.choice((101, 202, 0, 55, rng.getrandbits(8)))
    owner = rng.choice((-1, 55, 101, 202, rng.getrandbits(8) - 0x80))
    return (rng.getrandbits(16),
            rng.choice((0, 1)), case_id, party() if rng.random() < 0.9 else None,
            rng.choice((0, 1)), rng.choice((0, 1, 2, 0xFFFF)), second,
            party() if rng.random() < 0.8 else None, owner,
            party() if rng.random() < 0.7 else None)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    rig.cases_run = len(cases)
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(rig, case, mutation)
        for key in ("eax", "eip", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


MUTATIONS = ("null_edx_as_zero", "null_ecx_as_zero", "owner_skipped",
             "type_one_test_wrong", "owner_minus_one_continues",
             "party_word_dword_compare", "answer_inverted")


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
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{ADDR:08x} {NAME}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()