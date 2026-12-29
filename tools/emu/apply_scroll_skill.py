# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00576e40 (apply_scroll_skill) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python apply_scroll_skill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00576e40

FUN_00576e40 takes a scroll or tome skill off a unit and tells that unit's client. Fastcall ECX the unit, EDX
the skill, one stack word (how many are used) and `RET 4`, no assert (`Disasm 0x576e40..0x576ec1`,
2026-12-22):

* A negative skill does nothing at all. Otherwise `FUN_006439f0` (fastcall, plain `RET`) names the unit's node
  for that skill with the unit in ECX and the skill still in EDX, and a null node leaves through the short
  epilogue with EAX holding it. With a node its count comes from `FUN_006450f0` (the node pushed) and the
  quantity is subtracted from that; while the signed result stays above zero that value is the one stored. At
  zero or below `FUN_006201d0` (the unit pushed, its right-hand skill) equal to the node asks `FUN_005701b0`
  with the unit in ECX, EDX zero and the words 0 then -1, and the stored value goes to zero. Either way
  `FUN_00645120(node, that value)` stores it.
* Then a null unit sends owner -1 (`OR EAX,0xffffffff`) with type 6 (`LEA EBX,[EDI+6]`); any other reads
  `[unit+0xc]` and `[unit]`. The client comes from `FUN_005531c0` (ECX the unit, EDX the string at 0x6e15f0,
  ".\\UNIT\\SUNITNPC.CPP") with the line 0x40b pushed — that word is all it pops (`RET 0x4`) — and the three words still standing are the packet's:
 `MOV DL,BL` puts the type over the low byte of whatever EDX held, here that string pointer, and
 `FUN_0053c520` takes the client in ECX with owner as a dword, the skill as a word and the count as a byte
 (`Disasm 0x53c520..0x53c580`), sending S->C 0x22.

EBX, ESI, EDI and EBP come back what they were given on every path; EAX is whatever the last callee answered,
so a null node answers zero there. ECX and EDX leave holding exactly what the packet was handed, or the entry
unit and skill where no packet goes out. One call site reaches it (`XrefsTo 0x576e40`, 2026-12-22):
`FUN_00579510` at 0x57993f, which collision.md names ApplyScrollSkill.

The oracle plants the unit's owner and type words with a decoy beside them and every planted answer, hooks all
seven callees at the word counts their own `RET`s take, and records what each is handed. Seven fixed cases
cover a count that covers the quantity, one level, one short without a match, one short whose right-hand skill
is the node itself, a null node, a negative skill and a null unit; twelve bends of `--mutation-check` each
move one decision: `a_negative_skill_still_looks_up_a_node`, `a_null_node_still_counts_its_slots`,
`the_quantity_is_subtracted_the_other_way`, `a_short_count_is_not_clamped_to_zero`,
`the_reselect_happens_without_the_right_skill_match`, `the_reselect_takes_another_pair_of_words`,
`the_owner_word_is_read_at_another_offset`, `the_type_byte_never_lands_on_the_tag`,
`the_owner_and_the_skill_change_places`, `the_packet_is_handed_the_unit_rather_than_the_client`,
`the_line_word_of_the_lookup_is_another_number` and `esp_comes_back_where_it_was_found`.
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
FUNC = 0x576E40

BY_ID = 0x6439F0                 # (unit in ECX, skill in EDX) -> the unit's node; plain RET
NODE_COUNT = 0x6450F0            # the node pushed: its +0x30 count; RET 4
RIGHT_SKILL = 0x6201D0           # the unit pushed: its right-hand skill; RET 4
RESELECT = 0x5701B0              # (unit, EDX zero) and the words 0 then -1; RET 8
SKILL_SET = 0x645120             # stdcall (node, value), two words
CLIENT_OF = 0x5531C0             # the unit and a file string; one word popped; its +0x9c data
PACKET = 0x53C520                # the client in ECX, the type in EDX and three words; S->C 0x22

TAG = 0x6E15F0                   # the file string it hands the lookup (DumpBytes 0x6e15f0)
LINE_WORD = 0x40B                # pushed for that lookup, and all of it that one pops
OWNER_OFF = 0xC                  # [unit+0xc] is the owner word of the packet
TYPE_OFF = 0x0                   # and [unit] its type
DECOY_OFF = 0x10                 # a word beside the owner, so an offset error shows
UNIT_SIZE = 0x40

NULL_OWNER = 0xFFFF_FFFF         # what a null unit sends instead of an owner
NULL_TYPE = 6                    # and this type in its place
RESELECT_WORDS = (0, 0xFFFF_FFFF)   # the two words that reselects the default attack

def words_swapped():
    """Those two words in the other order."""
    return RESELECT_WORDS[::-1]

MASK = 0xFFFFFFFF
SIGN = 0x8000_0000
LIMIT = 400

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 8                           # the return marker, plus the word this takes
FINAL_ESP = BASE                               # and where RET 4 leaves it past that

ENTRY_ECX = 0x0C0FFEE0                         # values of their own where nothing writes them
ENTRY_EDX = 0x5A5A_1234
KEEP = {"eax": 0xC0FFEE01, "ebx": 0xEB3EB3EB, "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
             "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
             "ebp": UC_X86_REG_EBP, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & MASK


def _signed(value):
    value &= MASK
    return value - 0x1_0000_0000 if value & SIGN else value


class Rig:
    """Hooks all seven callees; each records what it is handed and answers what the case plants."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        machine.hook(BY_ID, self.on_by_id, 0)
        machine.hook(NODE_COUNT, lambda mu: self.on_one_word(mu, "count"), 1)
        machine.hook(RIGHT_SKILL, lambda mu: self.on_one_word(mu, "right"), 1)
        machine.hook(RESELECT, self.on_reselect, 2)
        machine.hook(SKILL_SET, self.on_skill_set, 2)
        machine.hook(CLIENT_OF, self.on_client_of, 1)
        machine.hook(PACKET, self.on_packet, 3)

    def begin(self, case):
        self.events = []
        self.case = case

    def record(self, label, *fields):
        self.events.append((label, *fields))

    @staticmethod
    def _reg(machine, register):
        return _u32(machine.mu.reg_read(register))

    def on_by_id(self, machine):
        """The unit and the skill it is asked about, then the planted node."""
        self.record("by_id", self._reg(machine, UC_X86_REG_ECX), self._reg(machine, UC_X86_REG_EDX))
        return _u32(self.case["node"])

    def on_one_word(self, machine, label):
        """A callee that takes one pushed word: which one it was, then the planted answer."""
        self.record(label, machine.arg(0))
        return _u32(self.case["count" if label == "count" else "right"])

    def on_reselect(self, machine):
        """The unit and EDX with it, then both words behind them."""
        self.record("reselect", self._reg(machine, UC_X86_REG_ECX), self._reg(machine, UC_X86_REG_EDX),
                    machine.arg(0), machine.arg(1))
        return _u32(self.case["answer"])

    def on_skill_set(self, machine):
        """The node and the value stored in it."""
        self.record("set", machine.arg(0), machine.arg(1))
        return _u32(self.case["answer"])

    def on_client_of(self, machine):
        """The unit, the string pointer and the line word, then the planted client."""
        self.record("client_of", self._reg(machine, UC_X86_REG_ECX), self._reg(machine, UC_X86_REG_EDX),
                    machine.arg(0))
        return _u32(self.case["client"])

    def on_packet(self, machine):
        """The client it is handed, EDX with the type in its low byte, and the three words."""
        self.record("packet", self._reg(machine, UC_X86_REG_ECX), self._reg(machine, UC_X86_REG_EDX),
                    machine.arg(0), machine.arg(1), machine.arg(2))
        return _u32(self.case["answer"])


def plant(machine, spec):
    """The unit's owner and type words and a decoy beside them; nothing to read with no unit."""
    if spec["unit"]:
        machine.w32(spec["unit"] + OWNER_OFF, _u32(spec["owner"]))
        machine.w32(spec["unit"] + TYPE_OFF, _u32(spec["type"]))
        machine.w32(spec["unit"] + DECOY_OFF, _u32(spec["decoy"]))


def expected_of(case, bend=None):
    """What the call leaves: its calls in order and the eight registers after it."""
    unit, skill = _u32(case["unit"]), _u32(case["skill"])
    node, count = _u32(case["node"]), _u32(case["count"])

    def finish(eax, ecx, edx):
        return {**KEEP, "eax": _u32(eax), "ecx": _u32(ecx), "edx": _u32(edx),
                "esp": ENTRY_ESP if bend == "esp_comes_back_where_it_was_found" else FINAL_ESP}

    events = []
    if skill & SIGN and bend != "a_negative_skill_still_looks_up_a_node":
        return events, finish(KEEP["eax"], unit, skill)          # nothing runs; EAX is what it was given

    events.append(("by_id", unit, skill))
    if node == 0 and bend != "a_null_node_still_counts_its_slots":
        return events, finish(node, unit, skill)                 # EAX still holds the null node

    events.append(("count", node))

    if bend == "the_quantity_is_subtracted_the_other_way":
        remaining = (_u32(case["quantity"]) - count) & MASK
    else:
        remaining = (count - _u32(case["quantity"])) & MASK

    if _signed(remaining) > 0:
        stored = remaining                                       # the count covers the quantity
    else:
        events.append(("right", unit))
        matches = (_u32(case["right"]) == node
                   or bend == "the_reselect_happens_without_the_right_skill_match")
        if matches:
            words = RESELECT_WORDS if bend != "the_reselect_takes_another_pair_of_words" else words_swapped()
            events.append(("reselect", unit, 0, words[0], words[1]))
        stored = remaining if bend == "a_short_count_is_not_clamped_to_zero" else 0
    events.append(("set", node, stored))

    owner_off = DECOY_OFF if bend == "the_owner_word_is_read_at_another_offset" else OWNER_OFF
    if unit:
        owner = _u32(case["decoy"] if owner_off == DECOY_OFF else case["owner"])
        kind = _u32(case["type"])
    else:
        owner, kind = NULL_OWNER, NULL_TYPE

    line = LINE_WORD + 1 if bend == "the_line_word_of_the_lookup_is_another_number" else LINE_WORD
    events.append(("client_of", unit, TAG, line))
    client = _u32(case["client"])
    tag_with_type = TAG if bend == "the_type_byte_never_lands_on_the_tag" else (TAG & ~0xFF) | (_u32(kind) & 0xFF)

    owner_word, skill_word = (skill, owner) if bend == "the_owner_and_the_skill_change_places" else (owner, skill)
    events.append(("packet", client, tag_with_type, owner_word, skill_word, stored))

    handed = unit if bend == "the_packet_is_handed_the_unit_rather_than_the_client" else client
    return events, finish(case["answer"], handed, tag_with_type)


def compare(rig, expectation, got):
    """Every observable that differs: its calls and the eight registers."""
    if got["fault"]:
        return [f"the call faults: {got['fault'][:160]}"]
    want_events, want_registers = expectation
    diffs = []
    found = [tuple(event) for event in rig.events]
    if len(found) != len(want_events):
        shown = "; ".join(str(event[0]) for event in found) or "nothing recorded"
        wanted = "; ".join(str(event[0]) for event in want_events)
        diffs.append(f"the calls are [{shown}], want [{wanted}]")
    for index, (found_event, want_event) in enumerate(zip(found, want_events)):
        if found_event != want_event:
            diffs.append(f"call {index} is {found_event!r}, want {want_event!r}")
    for name, value in want_registers.items():
        if got[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {_u32(value):#010x}")
    return diffs


def run(machine, case):
    """Plant the unit, then one call: what it asked and the registers after it."""
    plant(machine, case)
    try:
        machine.call(FUNC, _u32(case["quantity"]), ecx=case["unit"], edx=case["skill"], limit=LIMIT,
                     regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop)}
    got = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    got["fault"] = ""
    return got


def attempt(machine, rig, spec, bend=None):
    """Work out the model's expectation and run the real thing."""
    case = dict(spec)
    rig.begin(case)
    return compare(rig, expected_of(case, bend), run(machine, case))


def mutated_check(machine, rig, spec, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(machine, rig, spec, bend)
    return "; ".join(diffs) if diffs else None


MUTATIONS = {
    "a_negative_skill_still_looks_up_a_node": "a negative skill is looked up rather than returning at once",
    "a_null_node_still_counts_its_slots": "a unit with no node for the skill goes on to count it anyway",
    "the_quantity_is_subtracted_the_other_way": "the quantity is taken from the count the other way round",
    "a_short_count_is_not_clamped_to_zero": "a remainder at or below zero is stored rather than cleared",
    "the_reselect_happens_without_the_right_skill_match": "the default attack is reselected whatever that skill is",
    "the_reselect_takes_another_pair_of_words": "those two words go in the other order",
    "the_owner_word_is_read_at_another_offset": "the packet's owner comes from a word beside it",
    "the_type_byte_never_lands_on_the_tag": "the string pointer reaches the packet with no type byte over it",
    "the_owner_and_the_skill_change_places": "the packet's two leading words swap",
    "the_packet_is_handed_the_unit_rather_than_the_client": "the packet takes the unit instead of the client",
    "the_line_word_of_the_lookup_is_another_number": "the lookup is asked under another line number",
    "esp_comes_back_where_it_was_found": "ESP comes back where it was found rather than past the return",
}


def make_case(machine, rng):
    """A unit with words of its own, a node or none, and planted answers."""
    unit = machine.alloc(UNIT_SIZE) if rng.randrange(4) else 0
    node = machine.alloc(0x20) if rng.randrange(4) else 0
    return {"unit": _u32(unit), "skill": rng.choice((1, 7, 0xB8, 0x40)), "quantity": rng.choice((0, 1, 5)),
            "node": node, "count": rng.choice((0, 3, 10, 0xFFFF)), "right": rng.choice((node, node + 4, 0)),
            "owner": rng.choice((0x77, 0, 0xABCD)), "type": rng.choice((0, 2, 6)), "decoy": 0x999,
            "client": machine.alloc(0x20), "answer": rng.choice((0, 1, 0x2A00_0007))}


def fixed_cases(machine):
    """One case per shape worth pinning."""
    node = machine.alloc(0x20)

    def case(**overrides):
        block = {"unit": _u32(machine.alloc(UNIT_SIZE)), "skill": 0xB8, "quantity": 3, "node": node,
                 "count": 10, "right": node + 4, "owner": 0x77, "type": 2, "decoy": 0x999,
                 "client": machine.alloc(0x20), "answer": 0x2A00_0007}
        block.update(overrides)
        return block

    return [
        case(),                                     # the count covers the quantity
        case(count=3),                              # level: nothing is left over
        case(count=2, right=node + 4),              # short, and the right-hand skill is another's
        case(count=2, right=node),                  # short, and it is the node itself
        case(node=0),                               # no node for that skill
        case(skill=-1),                             # a negative skill does nothing
        case(unit=0, count=0),                      # no unit at all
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
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} apply_scroll_skill ({len(fixed)} of them fixed)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(cases):
            problem = mutated_check(machine, rig, case, name)
            if problem is not None:
                caught_at = f"case {index} ({reason}): {problem}"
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