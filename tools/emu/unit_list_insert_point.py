# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00553060 (unit_list_insert_point) in stock game.exe 1.14d.

    cd tools/emu && ./.venv/bin/python unit_list_insert_point.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00553060

FUN_00553060 splices a unit into its type's hash chain inside the game record. Fastcall ECX the unit, EDX the
game, no stack word and a bare `RET` (`Disasm 0x553060..0x5530e8`, 2026-12-22):

* `[unit]` picks the bucket: type five takes the fixed offset `game + 0x1b20` (the tile chain of
  frontier-ring.md), types zero to four take `game + table[type] + (id & 0x7f) * 4` with the bases at
  `0x6e10e0`, and any type above four leaves that pointer at zero, which the next instruction reads through.
* The bucket's chain is walked while a node's own id at `+0xc` stays above this unit's: each such node becomes
  the remembered predecessor and its successor at `+0xe4` the next. At the first node whose id is not above, a
  lower one goes on to the splice and an equal one reports line 0x355 through `FUN_00408090`, `FUN_00408a60`
  and `FUN_00681e09`; under those hooks the body carries on to put the unit at the bucket head without ever
  writing its own successor word, so a duplicate leaves that word as it found it.
* Otherwise the unit takes the stop node — or nothing, at the end of a chain — as its successor, and the link
  is made either behind the remembered predecessor or, with none, into the bucket head itself. `EAX` answers
  with the successor it linked to, and on the duplicate path with whatever that last stand-in answered instead.

So the unit's three words, both fields of every node and the head word are readable afterwards, and EDI comes
back what it was given — except on the duplicate path, whose `POP ESI` takes the word its own `PUSH EDI`
stored, so ESI answers with that and the function returns through it with EDI still holding the id. The oracle
gives ESI an address inside its own stub page so that return lands on a `RET` and the run can be read. One
call site reaches it (`XrefsTo 0x553060`, 2026-12-22):
`FUN_00554850` at 0x5549e3, whose caller frontier-ring.md's hash-chain section describes.

The oracle plants the unit's type and id with a sentinel in its successor word, a chain of nodes with ids of
their own and content in two neighbouring buckets so a wrong slot shows; it reads the five bases from the image
once and hooks the assert trio at the word counts the call site takes. The observables are every planted word
after the call, the six registers and the assert. Ten fixed cases cover an empty bucket, a mid-chain splice, a
duplicate at the head, one deeper down, an id below them all, an id past the mask, a tile unit, a type above
four and two unsorted chains; twelve bends of `--mutation-check` each move one decision:
`the_tile_type_goes_through_the_table`, `the_type_above_four_still_gets_a_bucket`, `the_id_mask_is_wider`,
`the_bucket_index_is_not_scaled`, `the_type_base_is_left_out_of_the_slot`, `the_game_pointer_is_left_out_of_the_slot`,
`the_walk_starts_behind_the_head`, `the_chain_is_walked_while_the_ids_are_lower`, `the_previous_node_is_not_remembered`,
`a_duplicate_id_does_not_assert`, `the_splice_goes_through_the_successor_rather_than_the_previous` and
`the_bucket_head_is_left_alone_when_nothing_precedes_it`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x553060

TABLE = 0x6E10E0                # the five chain bases by unit type (DumpBytes 0x6e10e0, 2026-12-22)
TYPES_WITH_A_BASE = 5           # zero to four; anything above reads through a null slot
TILE_TYPE = 5                   # and its chain sits at this fixed offset instead of a table base
TILE_OFFSET = 0x1B20
TYPE_OFF = 0x0                  # a unit's own type word
ID_OFF = 0xC                    # its id: it picks the bucket and orders its chain
NEXT_OFF = 0xE4                 # and links to the next unit of that chain
SENTINEL = 0xDEAD_BEEF          # what sits in a successor word until the call writes it

HASH_MASK = 0x7F                # the bucket is id & this, scaled by four
NEIGHBOURS = (4, 8)             # two other buckets a wrong slot can land on
GAME_SIZE = 0x2000              # room for every base and slot the code can reach

LINE_DUPLICATE = 0x355          # what an id already in the chain reports
SOURCE_FILE = 0x6C_C837         # the string that diagnostic is given
ASSERT_ADDRESS = 0x408090       # hands back its call site; the pushed line is not read here
REPORT = 0x408A60               # the diagnostic, cleaned by the caller's own ADD ESP,0xc
FATAL_EXIT = 0x681E09           # the exit(-1)

WORD_MASK = 0xFFFF_FFFF
LIMIT = 2000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000     # machine.call's stack base
ENTRY_ESP = BASE - 4                           # its return marker, this call taking no word
FINAL_ESP = ENTRY_ESP + 4                      # what a bare RET leaves behind it
EXIT_ANSWER = 0x4B4B_4B4B                      # what FUN_00681e09's stand-in answers, and so EAX there

KEEP = {"esi": emu.RET_MAGIC - 4, "edi": 0xED1ED1ED}   # ESI a RET of its own: the duplicate path returns into it
REGISTERS = {"eax": UC_X86_REG_EAX, "ecx": UC_X86_REG_ECX, "edx": UC_X86_REG_EDX,
             "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI, "esp": UC_X86_REG_ESP}


def _u32(value):
    return value & WORD_MASK


def read_bases(machine):
    """The chain bases the image carries at 0x6e10e0."""
    return [machine.r32(TABLE + 4 * index) for index in range(TYPES_WITH_A_BASE + 1)]


class Rig:
    """Hooks the assert trio; each call records what it was handed."""

    def __init__(self, machine):
        self.machine = machine
        self.asserts = []
        machine.hook(ASSERT_ADDRESS, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 1)

    def begin(self):
        self.asserts = []

    def on_address(self, machine):
        """The line number the call site pushed."""
        self.asserts.append(("line", machine.arg(0)))
        return LINE_DUPLICATE

    def on_report(self, machine):
        """The line again and the source string."""
        self.asserts.append(("report", machine.arg(0), machine.arg(1)))
        return 0

    def on_exit(self, machine):
        """The exit code."""
        self.asserts.append(("exit", machine.arg(0)))
        return EXIT_ANSWER


def slot_of(unit_type, unit_id, game, bases, bend=None):
    """Where this unit's bucket head word lives; None when the code leaves it null."""
    if unit_type > TILE_TYPE and bend != "the_type_above_four_still_gets_a_bucket":
        return None                                    # the null slot the next instruction reads through
    if unit_type == TILE_TYPE and bend != "the_tile_type_goes_through_the_table":
        return game + TILE_OFFSET
    index = unit_id & (0xFF if bend == "the_id_mask_is_wider" else HASH_MASK)
    scale = 1 if bend == "the_bucket_index_is_not_scaled" else 4
    base = 0 if bend == "the_type_base_is_left_out_of_the_slot" else bases[min(unit_type, TYPES_WITH_A_BASE)]
    slot = game + base + index * scale
    return slot if bend != "the_game_pointer_is_left_out_of_the_slot" else base + index * scale


NO_PREDECESSOR = -1


def walk(ids, unit_id, start, bend):
    """The predecessor's position — `NO_PREDECESSOR` with none — and the one it stops at; `len(ids)` is the end."""
    predecessor = NO_PREDECESSOR if start == 0 else start - 1   # a walk that skips the head starts behind it
    position = start
    while position < len(ids):
        key = ids[position]
        above = key > unit_id if bend != "the_chain_is_walked_while_the_ids_are_lower" else key < unit_id
        stops = key < unit_id if bend == "a_duplicate_id_does_not_assert" else not above
        if stops:
            return predecessor, position
        predecessor = NO_PREDECESSOR if bend == "the_previous_node_is_not_remembered" else position
        position += 1
    return predecessor, len(ids)





def plan(case, bases, bend=None):
    """Every store the call makes and the registers it leaves, from the planted words."""
    unit, unit_type, unit_id = _u32(case["unit"]), _u32(case["unit_type"]), _u32(case["unit_id"])
    game, nodes, ids = _u32(case["game"]), case["nodes"], list(case["ids"])

    slot = slot_of(unit_type, unit_id, game, bases, bend)
    if slot is None:
        return {"slot": None, "writes": {}, "registers": {}, "faults": True, "duplicate": False, "asserts": []}

    start = 1 if bend == "the_walk_starts_behind_the_head" and nodes else 0
    predecessor_index, stop_index = walk(ids, unit_id, start, bend)
    duplicate = stop_index < len(ids) and ids[stop_index] == unit_id
    stop = nodes[stop_index] if stop_index < len(ids) else 0
    writes = {}
    asserts = []

    if duplicate:
        writes[slot] = unit                            # the body carries on past the hooked assert, and
        asserts = [("line", LINE_DUPLICATE), ("report", SOURCE_FILE, LINE_DUPLICATE), ("exit", _u32(-1))]
    else:
        writes[unit + NEXT_OFF] = stop                 # and otherwise its successor word takes that node
        target = nodes[predecessor_index] if predecessor_index >= 0 else 0
        if bend == "the_splice_goes_through_the_successor_rather_than_the_previous":
            target = stop
        if target:
            writes[target + NEXT_OFF] = unit
        elif bend != "the_bucket_head_is_left_alone_when_nothing_precedes_it":
            writes[slot] = unit

    # the duplicate path never pops EDI: POP ESI takes the word that PUSH EDI stored, and RET goes through it
    registers = {"ecx": unit, "edx": slot, "esp": FINAL_ESP}
    registers["eax"] = EXIT_ANSWER if duplicate else stop
    registers["esi"] = KEEP["edi"] if duplicate else KEEP["esi"]
    registers["edi"] = unit_id if duplicate else KEEP["edi"]
    return {"slot": slot, "writes": writes, "registers": registers, "faults": False,
            "duplicate": duplicate, "asserts": asserts}


def plant(machine, case):
    """The unit, its chain and two neighbouring buckets; returns the words to read afterwards."""
    unit_type, unit_id = _u32(case["unit_type"]), _u32(case["unit_id"])
    game, nodes, ids = _u32(case["game"]), case["nodes"], case["ids"]
    machine.w32(case["unit"] + TYPE_OFF, unit_type)
    machine.w32(case["unit"] + ID_OFF, unit_id)
    machine.w32(case["unit"] + NEXT_OFF, SENTINEL)
    for position, node in enumerate(nodes):
        machine.w32(node + ID_OFF, _u32(ids[position]))
        following = _u32(nodes[position + 1]) if position + 1 < len(nodes) else 0
        machine.w32(node + NEXT_OFF, following)

    slot = slot_of(unit_type, unit_id, game, case["bases"])
    planted = {case["unit"] + TYPE_OFF: unit_type, case["unit"] + ID_OFF: unit_id,
               case["unit"] + NEXT_OFF: SENTINEL}
    for position, node in enumerate(nodes):
        planted[node + ID_OFF] = _u32(ids[position])
        planted[node + NEXT_OFF] = (_u32(nodes[position + 1]) if position + 1 < len(nodes) else 0)
    if slot is not None:
        for offset in NEIGHBOURS:
            machine.w32(slot + offset, _u32(case["neighbour"]))
            planted[slot + offset] = _u32(case["neighbour"])
        head = _u32(nodes[0]) if nodes else 0
        machine.w32(slot, head)
        planted[slot] = head
    return planted


def compare(expectation, planted, observed, rig):
    """Every observable that differs: the words, the registers and the assert."""
    if expectation["faults"]:
        return [] if observed["fault"] else ["the read of the null slot did not fault"]
    if observed["fault"]:
        return [f"the call faults: {observed['fault'][:160]}"]

    diffs = []
    expected_words = {**planted, **{address: _u32(value) for address, value in expectation["writes"].items()}}
    for address, value in expected_words.items():
        found = observed["words"].get(address)
        if found is not None and found != value:
            diffs.append(f"the word at {address:#010x} is {found:#010x}, want {value:#010x}")
    for name, value in expectation["registers"].items():
        if observed[name] != _u32(value):
            diffs.append(f"{name.upper()} came back {observed[name]:#010x}, want {_u32(value):#010x}")
    found = [tuple(event) for event in rig.asserts]
    if found != expectation["asserts"]:
        diffs.append(f"the assert recorded {found}, want {expectation['asserts']}")
    return diffs


def observe(machine, addresses):
    """Every one of those words, or None where the address is not mapped at all."""
    words = {}
    for address in addresses:
        try:
            words[address] = machine.r32(address)
        except emu.UcError:
            words[address] = None
    return words


def run(machine, case, planted, written):
    """One call: the words it left and the registers after it."""
    try:
        machine.call(FUNC, ecx=case["unit"], edx=case["game"], limit=LIMIT, regs=dict(KEEP))
    except RuntimeError as stop:
        return {"fault": str(stop), "words": observe(machine, set(planted) | set(written))}
    observed = {name: _u32(machine.mu.reg_read(register)) for name, register in REGISTERS.items()}
    observed["words"] = observe(machine, set(planted) | set(written))
    observed["fault"] = ""
    return observed


def attempt(machine, rig, case, bend=None):
    """Work out the model's expectation, plant the case and run the real thing."""
    expectation = plan(case, case["bases"], bend)
    rig.begin()
    planted = plant(machine, case)
    observed = run(machine, case, planted, expectation["writes"])
    return compare(expectation, planted, observed, rig)


def mutated_check(machine, rig, case, bend):
    """One bent expectation against the real function; None when it matches."""
    return "; ".join(attempt(machine, rig, case, bend)) or None


MUTATIONS = {
    "the_tile_type_goes_through_the_table": "a tile unit's bucket comes from the table instead of its offset",
    "the_type_above_four_still_gets_a_bucket": "a type above four keeps a slot instead of a null one",
    "the_id_mask_is_wider": "the bucket takes more than seven bits of the id",
    "the_bucket_index_is_not_scaled": "the bucket index is used as it stands, without its times four",
    "the_type_base_is_left_out_of_the_slot": "the slot loses the base of the unit's type",
    "the_game_pointer_is_left_out_of_the_slot": "the slot loses the game pointer",
    "the_walk_starts_behind_the_head": "the walk skips the first node of the chain",
    "the_chain_is_walked_while_the_ids_are_lower": "the walk steps while a node's id stays below this unit's",
    "the_previous_node_is_not_remembered": "the predecessor is never kept, so the head takes the unit",
    "a_duplicate_id_does_not_assert": "an id already in the chain is walked past instead of reported",
    "the_splice_goes_through_the_successor_rather_than_the_previous": "the link is made through the successor",
    "the_bucket_head_is_left_alone_when_nothing_precedes_it": "a unit with no predecessor leaves the head alone",
}


def make_case(machine, rng, bases):
    """A type's bucket, a chain in it or beside it, and a unit to splice in."""
    count = rng.randrange(4)
    ids = sorted((rng.randrange(0x1_0000) for _ in range(count)), reverse=True) if rng.randrange(2) else \
        [rng.randrange(0x1_0000) for _ in range(count)]
    return {"unit": machine.alloc(0x100), "game": machine.alloc(GAME_SIZE), "neighbour": machine.alloc(0x100),
            "bases": bases, "unit_type": rng.choice((0, 1, 2, 3, 4, 5)),
            "unit_id": rng.choice(ids) if ids else rng.randrange(0x200),
            "nodes": [machine.alloc(0x100) for _ in ids], "ids": list(ids)}


def fixed_cases(machine, bases):
    """One case per shape worth pinning."""
    def case(unit_type, unit_id, ids):
        return {"unit": machine.alloc(0x100), "game": machine.alloc(GAME_SIZE), "neighbour": machine.alloc(0x100),
                "bases": bases, "unit_type": unit_type, "unit_id": unit_id,
                "nodes": [machine.alloc(0x100) for _ in ids], "ids": list(ids)}

    return [
        case(2, 0x90, ()),                             # an empty bucket
        case(1, 0x75, (0x100, 0x80, 0x40)),            # a splice in the middle of a chain
        case(3, 0x200, (0x200, 0x1F0, 0x100)),         # a duplicate at the head
        case(0, 0x300, (0x900, 0x300, 0x100)),         # and one deeper down
        case(4, 0x10, (0x900, 0x800, 0x700)),          # an id below them all
        case(0, 0x85, (0x85,)),                        # an id past the seven-bit mask
        case(5, 0x10, (0x4000,)),                      # a tile unit, whose bucket ignores its id
        case(6, 0x40, (0x100,)),                       # a type above four: the null slot
        case(2, 0x10, (0x900, 0x40, 0x800)),           # an unsorted chain stops on the first lower id
        case(5, 0x7F, (0x80, 0x7F)),                   # a tile chain holding its own duplicate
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
    bases = read_bases(machine)
    fixed = fixed_cases(machine, bases)
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(machine, rng, bases))

    for index, case in enumerate(cases):
        try:
            diffs = attempt(machine, rig, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} unit_list_insert_point ({len(fixed)} of them fixed)")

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