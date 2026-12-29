# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005717c0 (unit_msg_skill_target) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_msg_skill_target.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005717c0

FUN_005717c0 queues the 0x99 "a skill on a unit" item on one unit's message list. ECX the unit, EDX a word
that goes into the record at +8, and four stack words — the first two each by their low byte, the third as a
dword, the fourth by its low byte; `RET 0x10`, no assert on any path (`Disasm 0x5717c0..0x571840` and the
one call site at 0x5fdd34..0x5fdd40, 2026-12-22):

* `FUN_0040b430` (alloc_checked) takes 0x14 bytes for the pool at `[unit+8]` — the owner word is loaded only
  when the unit is not null, so a null one would allocate for itself — tagged with the string at 0x6e1534
  (`.\\UNIT\\SUnitMsg.cpp`) at line 0x284 and flag 0. The record that comes back gets +4 the opcode byte
  0x99, +8 the word from EDX, +0xa the first stack word's low byte, +0xb the second's, +0xc the third as a
  dword, +0x10 the fourth's low byte and +0 the zero dword. The bytes at +5..+7 and +0x11..+0x13 are never
  written, so they keep whatever the allocator left there.
* The record joins the unit's list: the head at +0xec only while it is still null, the block the old tail at
  +0xf0 points at takes the record in its first dword, and +0xf0 takes the record. A null unit faults on the
  head read, which is why no case here has one.
* `FUN_0064c040` runs with the unit pushed, and its answer is what comes back in EAX.

The registers pin the order of those stores: EDX comes back holding the fourth stack word's low byte — both
`MOV DL` instructions leave it there — and ECX holds the old tail word, the last thing loaded before that
call. EBX, ESI, EDI and EBP come back what they were given.

One call site reaches it (`XrefsTo 0x5717c0`, 2026-12-22): `FUN_005fdca0` at 0x5fdd40, the cast-at-a-target
helper of guarded-skill-cast.md:16. net-packets.md:337 lists this builder's packet fields; unnamed-frontier.md
carries its row.

The oracle plants a unit block with its pool word and both list ends, hands back a record poisoned with 0xCC
so every untouched byte shows, and records what the allocator and the notify call were given. Seven fixed
cases cover an empty list, a head-only list, a list with both ends, an oversized id word, oversized third and
fourth words, a null pool and zeroed fields; random cases re-roll them. Twelve bends of `--mutation-check`
each move one decision: `the_pool_of_the_unit_is_not_the_owner`, `the_alloc_line_is_another_number`,
`the_opcode_byte_is_another_one`, `the_id_word_is_written_as_a_dword`, `the_two_bytes_change_places`,
`the_third_word_keeps_only_its_low_half`, `the_last_byte_is_written_as_a_word`,
`the_record_link_is_left_alone`, `the_head_is_set_even_when_the_queue_has_one`,
`the_old_tail_link_is_not_written`, `the_notify_call_is_dropped` and
`esp_comes_back_where_it_was_found`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5717C0

ALLOC = 0x40B430                 # alloc_checked(owner, size, file, line, flag): three stack words
NOTIFY = 0x64C040                # the update-list link, one stack word (the unit); its answer is returned
FILE_TAG = 0x6E1534              # the .\UNIT\SUnitMsg.cpp string it is tagged with
LINE = 0x284                     # and the line of this builder; its sibling at 0x571840 uses 0x29b
OPCODE = 0x99                    # the byte it writes at +4

MASK = 0xFFFFFFFF
LIMIT = 200
RECORD_SIZE = 0x14               # the record this builder takes and fills
NODE_SIZE = 8                    # a record already on the list
POISON = 0xCC                    # what the handed-back record starts as, so untouched bytes show
POOL_WORD = 0x3344_0001          # the pool word of a planted unit
KEEP = {"ebx": 0x1234_5678, "esi": 0x9ABC_DEF0, "edi": 0x5152_5354, "ebp": 0xBB11_BB11}

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4 * 5                       # the return address and this function's four words
FINAL_ESP = BASE                               # RET 0x10 hands back past those four words
UNIT_HEAD_OFF = 0xEC                           # the unit's message list head, and its tail at +0xf0
UNIT_TAIL_OFF = 0xF0
POOL_OFF = 0x08                               # the unit's allocator pool


def _u32(value):
    return value & MASK


class Rig:
    """Hooks the allocator and the notify call; the record block starts poisoned."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(ALLOC, self.on_alloc, 3)
        machine.hook(NOTIFY, self.on_notify, 1)

    def begin(self, case):
        """A fresh unit, record and list for every case."""
        self.events = []
        self.case = case
        machine = self.machine
        machine.w32(case["unit"] + POOL_OFF, _u32(case["pool"]))
        machine.w32(case["unit"] + UNIT_HEAD_OFF, _u32(case["head"]))
        machine.w32(case["unit"] + UNIT_TAIL_OFF, _u32(case["tail"]))
        if case["head"]:
            machine.w32(case["head"], 0x1111_1111)
        if case["tail"]:
            machine.w32(case["tail"], 0x2222_2222)
        machine.mu.mem_write(case["record"], bytes((POISON,)) * RECORD_SIZE)

    def on_alloc(self, machine):
        """The allocation: its owner, the size and the three words it is tagged with."""
        self.events.append(("alloc", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                            _u32(machine.mu.reg_read(UC_X86_REG_EDX)), machine.arg(0), machine.arg(1),
                            machine.arg(2)))
        return _u32(self.case["record"])

    def on_notify(self, machine):
        """The update-list link: the word it was pushed, then the planted answer."""
        self.events.append(("notify", machine.arg(0)))
        return _u32(self.case["answer"])


def record_bytes(case, bend=None):
    """The record as it is left, byte by byte; a bend moves one of its stores."""
    block = bytearray(bytes((POISON,)) * RECORD_SIZE)
    ident = _u32(case["ident"])
    first, second, third, fourth = (_u32(case[name]) for name in ("first", "second", "third", "fourth"))

    def put(offset, value, size):
        block[offset:offset + size] = (value & ((1 << (8 * size)) - 1)).to_bytes(size, "little")

    put(4, OPCODE if bend != "the_opcode_byte_is_another_one" else 0x9A, 1)
    left, right = first & 0xFF, second & 0xFF
    if bend == "the_two_bytes_change_places":
        left, right = right, left
    put(0xA, left, 1)
    put(0xB, right, 1)
    # the id store comes after those two bytes, so a dword there would cover them again
    put(8, ident, 4 if bend == "the_id_word_is_written_as_a_dword" else 2)
    if bend == "the_third_word_keeps_only_its_low_half":
        put(0xC, third, 2)
    else:
        put(0xC, third, 4)
    if bend == "the_last_byte_is_written_as_a_word":
        put(0x10, fourth, 2)                   # and its second byte lands on +0x11
    else:
        put(0x10, fourth & 0xFF, 1)
    if bend != "the_record_link_is_left_alone":
        put(0, 0, 4)
    return bytes(block)


def expected_of(case, bend=None):
    """What the call leaves: its calls in order, the record, both list ends and the registers."""
    unit = _u32(case["unit"])
    owner = 0 if bend == "the_pool_of_the_unit_is_not_the_owner" else _u32(case["pool"])
    line = LINE + 1 if bend == "the_alloc_line_is_another_number" else LINE
    events = [("alloc", owner, RECORD_SIZE, FILE_TAG, line, 0)]

    head = _u32(case["head"])
    tail = _u32(case["tail"])
    record = _u32(case["record"])
    if head == 0 or bend == "the_head_is_set_even_when_the_queue_has_one":
        head = record
    old_tail_link = None
    if tail:
        old_tail_link = record if bend != "the_old_tail_link_is_not_written" else 0x2222_2222
    if bend != "the_notify_call_is_dropped":
        events.append(("notify", unit))

    registers = {"eax": _u32(case["answer"]), "ecx": tail, "edx": _u32(case["fourth"]) & 0xFF, **KEEP,
                 "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}
    return events, record_bytes(case, bend), head, record, old_tail_link, registers


def compare(case, rig, expectation, got):
    """Every observable that differs: its calls, the record, both ends and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    want_events, want_record, want_head, want_tail, want_link, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if found != want_events:
        shown = "; ".join(f"{event[0]} with {event[1:]}" for event in found) or "nothing recorded"
        diffs.append(f"the calls are [{shown}], want {want_events}")
    if got["record"] != want_record:
        diffs.append(f"the record is {got['record'].hex()}, want {want_record.hex()}")
    if got["head"] != _u32(want_head):
        diffs.append(f"the list head is {got['head']:#010x}, want {_u32(want_head):#010x}")
    if got["tail"] != _u32(want_tail):
        diffs.append(f"the list tail is {got['tail']:#010x}, want {_u32(want_tail):#010x}")
    if want_link is not None and got["old_tail"] != _u32(want_link):
        diffs.append(f"the old tail's first word is {got['old_tail']:#010x}, want {_u32(want_link):#010x}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """One queue item; what it called, the record and list afterwards and the registers."""
    try:
        machine.call(FUNC, case["first"], case["second"], case["third"], case["fourth"],
                     ecx=case["unit"], edx=case["ident"], limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop), "record": b"", "head": 0, "tail": 0, "old_tail": 0}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got.update({"record": machine.read(case["record"], RECORD_SIZE),
                "head": _u32(machine.r32(case["unit"] + UNIT_HEAD_OFF)),
                "tail": _u32(machine.r32(case["unit"] + UNIT_TAIL_OFF)),
                "old_tail": _u32(machine.r32(case["tail"])) if case["tail"] else 0,
                "fault": ""})
    return got


def attempt(machine, rig, spec, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = dict(spec)
    rig.begin(case)
    got = run(machine, case)
    return compare(case, rig, expected_of(case, bend), got)


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}

MUTATIONS = {
    "the_pool_of_the_unit_is_not_the_owner": "the allocation is asked for the null rather than the unit's pool",
    "the_alloc_line_is_another_number": "the allocation is tagged with line 0x285",
    "the_opcode_byte_is_another_one": "the record carries its sibling's opcode 0x9a",
    "the_id_word_is_written_as_a_dword": "the id is written as a dword, over the two bytes beside it",
    "the_two_bytes_change_places": "the two byte fields take each other's value",
    "the_third_word_keeps_only_its_low_half": "the third field is written as a word rather than a dword",
    "the_last_byte_is_written_as_a_word": "the last field is written as a word, over the byte beside it",
    "the_record_link_is_left_alone": "the record's own next link keeps what the allocator left",
    "the_head_is_set_even_when_the_queue_has_one": "the head is replaced on a queue that already has one",
    "the_old_tail_link_is_not_written": "the record it replaces is not linked to it",
    "the_notify_call_is_dropped": "the update-list link never runs",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past its words",
}


def make_case(machine, rng):
    """A unit, a record and a list state, with four words of any size."""
    wide = (0xFFFF, 0x1_0000, 0xFFFF_FFFF, 0xABCD_EF01)
    head = machine.alloc(NODE_SIZE) if rng.randrange(2) else 0
    tail = machine.alloc(NODE_SIZE) if head and rng.randrange(2) else 0
    return {"unit": machine.alloc(0xF8), "record": machine.alloc(RECORD_SIZE + 16),
            "head": head, "tail": tail, "pool": rng.choice((POOL_WORD, 0x5A5A_0002, 0)),
            "ident": rng.choice(wide), "first": rng.randrange(1 << 9), "second": rng.randrange(1 << 9),
            "third": rng.choice(wide), "fourth": rng.choice(wide + (0, 1, 0xFF)),
            "answer": rng.randint(2, MASK)}


def fixed_cases(machine):
    """One case per shape worth pinning."""
    def block(index):
        return {"unit": machine.alloc(0xF8), "record": machine.alloc(RECORD_SIZE + 16),
                "head": 0, "tail": 0, "pool": POOL_WORD, "ident": 0x5678, "first": 3, "second": 4,
                "third": 0xDEAD_BEEF, "fourth": 7, "answer": 0x33}

    head_only = block(0)
    head_only["head"] = machine.alloc(NODE_SIZE)
    both = block(1)
    both["head"] = machine.alloc(NODE_SIZE)
    both["tail"] = machine.alloc(NODE_SIZE)
    return [
        block(2),                                                        # an empty list
        head_only,                                                       # a list with only its head set
        both,                                                            # and one with both ends
        {**block(3), "ident": 0xFFFF_ABCD},                              # an id wider than the field
        {**block(4), "third": 0x1_0000_0001, "fourth": 0x12_3400},      # words wider than their fields
        {**block(5), "pool": 0},                                        # a unit with no pool
        {**block(6), "first": 0, "second": 0, "third": 0, "fourth": 0},  # every field zeroed
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    fixed = fixed_cases(machine)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_msg_skill_target "
          f"({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases[:len(fixed)]):
            problem = mutated_check(machine, rig, case, name)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at[:200]}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()