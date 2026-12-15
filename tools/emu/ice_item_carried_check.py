# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's ice item carried check, FUN_0058a2a0.

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u ice_item_carried_check.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 0058a2a0

quests.md:263 reads the `ice ` key as a carried item for a5q3, Prison of Ice,
and the queue cites Quests/a5q3.cpp for this function. It arrives with the quest
record in EDI and the unit in EBX. It first asks `FUN_00558110` (ECX = record
+0x4, EDX the unit, the key on the stack, `RET 4`) whether the unit holds the
item and answers 1 when it does. Otherwise it reads the player block at record
+0x18, asks `FUN_00554630` (ECX the unit, no stack word) for the unit's party
word and answers 0 on 0xffff. With a party word it clears the byte at player
+0xe2, walks the party through `FUN_00540510` (ECX = record +0x4, the callback
0x58a270 and 0 on the stack) and answers whether that byte is set.

The oracle builds the record and the player block in the heap and hooks the three
callees as recorders; the walk hook also scripts the byte the real callback would
leave. It checks the recorded calls in order, the answer, the stack the plain
`RET` takes and the preserved EBX/ESI/EDI/EBP.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EBX, UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x58A2A0
CARRIED = 0x558110                        # the unit's item scan, RET 4, one stack word
PARTY = 0x554630                          # the unit's party word, no stack word
WALK = 0x540510                           # the party walk, two stack words
KEY = 0x20656369                          # the four characters `ice `
CALLBACK = 0x58A270                       # the callback the walk runs per member
RECORD_SIZE = 0x40
RECORD_LIST_OFF = 0x4                      # what the two scans get in ECX
RECORD_PLAYER_OFF = 0x18                   # the block whose +0xe2 is the found flag
PLAYER_SIZE = 0x100
FLAG_OFF = 0xE2
NO_PARTY = 0xFFFF
EBX_IN, ESI_IN, EDI_IN, EBP_IN = 0x5150, 0x8182, 0x9192, 0x41424344
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


class Case:
    """One call: the record, the unit and what the three callees answer."""

    def __init__(self, list_, unit, carried, party, flag_before, flag_after):
        self.list = list_                 # record +0x4
        self.unit = unit                  # EBX
        self.carried = carried            # what the item scan answers
        self.party = party                # the party word, 0xffff for none
        self.flag_before = flag_before    # the byte the record's player holds on entry
        self.flag_after = flag_after      # the byte the walk leaves
        self.record = 0                   # where the rig puts the record
        self.player = 0                   # and the player block


class World:
    """The rig: the record and player block, the three callees as recorders."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(CARRIED, self._carried, 1)
        machine.hook(PARTY, self._party, 0)
        machine.hook(WALK, self._walk, 2)

    def build(self, case):
        """Write the record and its player block and answer the two pointers."""
        record = self.machine.alloc(RECORD_SIZE)
        player = self.machine.alloc(PLAYER_SIZE)
        case.record = record
        case.player = player
        self.machine.w32(record + RECORD_LIST_OFF, case.list)
        self.machine.w32(record + RECORD_PLAYER_OFF, player)
        self.machine.mu.mem_write(player + FLAG_OFF, struct.pack("<B", case.flag_before))
        return record, player

    def _carried(self, machine):
        self.events.append(("carried", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF))
        return self.case.carried

    def _party(self, machine):
        self.events.append(("party", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return self.case.party

    def _walk(self, machine):
        entry_flag = self.machine.mu.mem_read(self.case.player + FLAG_OFF, 1)[0]
        self.events.append(("walk", machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF,
                            machine.arg(0) & 0xFFFFFFFF, machine.arg(1) & 0xFFFFFFFF,
                            entry_flag))
        self.machine.mu.mem_write(self.case.player + FLAG_OFF,
                                  struct.pack("<B", self.case.flag_after))
        return 0


def entry_stack():
    """The ESP machine.call starts FUN_0058a2a0 at: one return word, the record in EDI."""
    return emu.STACK + emu.STACK_SIZE - 0x1000 - 4


def model(case, claim=None):
    """(events, the answer) from the case alone."""
    list_ = case.list
    if claim == "first_argument_not_the_record":
        list_ = case.record
    unit = case.unit
    if claim == "unit_argument_dropped":
        unit = 0
    key = KEY
    if claim == "carry_key_wrong":
        key = KEY - 1

    events = [("carried", list_, unit, key)]
    carried = case.carried
    if claim == "carry_result_ignored":
        carried = 0
    if carried and claim != "carry_result_ignored":
        answer = 0 if claim == "carry_returns_zero" else 1
        return events, answer

    if claim != "party_call_skipped":
        events.append(("party", case.unit))
    party = case.party
    if claim == "party_word_not_masked":
        missing = party == NO_PARTY
    else:
        missing = (party & 0xFFFF) == NO_PARTY
    if claim == "party_test_inverted":
        missing = not missing
    if missing:
        return events, 0

    if claim != "walk_skipped":
        callback, second = CALLBACK, 0
        if claim == "callback_address_wrong":
            callback = CALLBACK + 4
        if claim == "walk_second_word_not_zero":
            second = 1
        if claim == "walk_words_swapped":
            callback, second = second, callback
        entry_flag = case.flag_before if claim == "flag_not_cleared_before_walk" else 0
        events.append(("walk", case.list, callback, second, entry_flag))
    flag = case.flag_before if claim == "flag_read_before_the_walk" else case.flag_after
    answer = flag if claim == "answer_is_the_flag_byte" else (1 if flag else 0)
    return events, answer


CLAIMS = (
    "carry_result_ignored",
    "carry_returns_zero",
    "carry_key_wrong",
    "first_argument_not_the_record",
    "unit_argument_dropped",
    "party_word_not_masked",
    "party_test_inverted",
    "party_call_skipped",
    "walk_skipped",
    "flag_read_before_the_walk",
    "flag_not_cleared_before_walk",
    "answer_is_the_flag_byte",
    "callback_address_wrong",
    "walk_second_word_not_zero",
    "walk_words_swapped",
)


def fixed_cases():
    """(name, Case): the three answers, then the legs one by one."""
    return [
        ("carried_directly", Case(0x30000, 0x20000, 1, NO_PARTY, 0, 0)),
        ("no_party_word", Case(0x30000, 0x20000, 0, NO_PARTY, 0, 0)),
        ("party_without_the_item", Case(0x30000, 0x20000, 0, 3, 0, 0)),
        ("party_with_the_item", Case(0x30000, 0x20000, 0, 3, 0, 1)),
        ("flag_already_set", Case(0x30000, 0x20000, 0, 3, 1, 0)),
        ("party_word_high_half", Case(0x30000, 0x20000, 0, 0x1FFFF, 0, 0)),
        ("flag_byte_above_one", Case(0x30000, 0x20000, 0, 1, 0, 2)),
        ("carried_and_a_party", Case(0x31000, 0x21000, 1, 0, 1, 1)),
    ]


def random_cases(rng, count):
    cases = []
    for _ in range(count):
        party = NO_PARTY if rng.randrange(2) else rng.getrandbits(32)
        cases.append(("random", Case(rng.getrandbits(31) | 0x1000, rng.getrandbits(31) | 0x1000,
                                     rng.randrange(2), party, rng.randrange(3) == 0,
                                     rng.randrange(3))))
    return cases


def describe(case):
    return (f"list={case.list:#x} unit={case.unit:#x} carried={case.carried} "
            f"party={case.party:#x} flag={case.flag_before}->{case.flag_after}")


def verify(machine, world, case, claim=None):
    """One real call against the model, or against a bent model when a claim is given."""
    world.case = case
    world.events = []
    record, player = world.build(case)
    sp = entry_stack()
    want_events, want_answer = model(case, claim)
    answer = machine.call(ADDR, limit=CALL_LIMIT,
                          regs={"edi": record, "ebx": case.unit, "esi": ESI_IN, "ebp": EBP_IN})
    diffs = []
    got = list(world.events)
    if got != want_events:
        raise CaseFailure(f"{describe(case)}: the check recorded {got}, the model wants "
                          f"{want_events}")
    if answer != (want_answer & 0xFFFFFFFF):
        diffs.append(f"the call answered {answer:#x}, the model wants {want_answer & 0xFFFFFFFF:#x}")
    left = machine.mu.reg_read(UC_X86_REG_ESP)
    if left != sp + 4:
        diffs.append(f"ESP left at {left:#x}, the model wants {sp + 4:#x}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    for register, want in ((UC_X86_REG_EBX, case.unit), (UC_X86_REG_ESI, ESI_IN),
                           (UC_X86_REG_EDI, record), (UC_X86_REG_EBP, EBP_IN)):
        if machine.mu.reg_read(register) != want:
            diffs.append(f"register moved (wanted {want:#x})")
    if diffs:
        raise CaseFailure(f"{describe(case)}: " + "; ".join(diffs))
    return 0


def main():
    parser = argparse.ArgumentParser(description="the ice item carried check of game.exe")
    parser.add_argument("--exe", default="../../../deps/bin/game.exe")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = Path(args.exe)
    if not exe.exists():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    world = World(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases()
    cases += random_cases(rng, max(0, args.count - len(cases)))

    for number, (name, case) in enumerate(cases):
        try:
            verify(machine, world, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_0058a2a0 ice_item_carried_check")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, (name, case) in enumerate(cases):
                try:
                    verify(machine, world, case, claim)
                except CaseFailure as err:
                    found = (number, name, str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, name, note = found
            print(f"caught FUN_0058a2a0.{claim} — case {number} {name}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()