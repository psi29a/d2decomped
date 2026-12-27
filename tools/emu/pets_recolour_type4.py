# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00478fa0 (pets_recolour_type4) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pets_recolour_type4.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00478fa0

FUN_00478fa0 takes no stack word and returns plainly. It reads the roster-pet list head
`DAT_007bb5bc` into EBX, calls `client_playerno` (0x463dd0) before it looks at that head
— so the lookup runs on an empty list too — stores its answer over the saved ECX slot
at `[EBP-4]`, and returns as soon as the head is null, two registers left unsaved. With
a head it pushes ESI and EDI, walks the chain through `+0x30` to a null link, passing
over any node whose PetType word at `+0x4` is not 4 without stopping the walk, asks
`client_unit_find(ECX = [node+8], EDX = 1)` (0x463990) for each of those, and passes a
zero answer's node over as well. For a unit it knows it calls FUN_00478e70 (`ECX` the
client's player, `EDX` the unit), turns that answer into a flag with `NEG`/`SBB`/`ADD`
(1 when the answer is 0) and gives the flag as EDX to `unit_gfx_set_34` (0x463e20) and
then to `unit_gfx_set_38` (0x463e80), both with ECX = the unit. Nothing else of the node
is read, nothing is written to the list, and EAX at the return is whatever the last call
answered.

The one call site is 0x47a88d in FUN_0047a850, the S->C 0x75 roster change (XrefsTo
00478fa0, 2026-12-22): it fills `[EAX+0x20]`, `[EAX+0x22]` and `[EAX+0x30]` of a roster
record, calls this, then makes two more calls before its `RET 0xc`.

The oracle plants one fake roster record per node (a pattern everywhere except the row
at `+0x4`, the id at `+0x8`, the link at `+0x30` and the empty word at `+0x34`), points
the list head at the first of them, hooks the five callees — each answers a marker of its
own, the unit lookup with nothing at all for an id of 0, and the colouring gate with the
low bit of that unit's id so an odd id refuses — and runs a model of the body. The
comparables: the calls in order with ECX and EDX and a snapshot of the frame, the list
head and every record at each moment, then the nine registers at the return (EAX says
which call ran last) and the list left as it was found. Twelve bends of
`--mutation-check` each move one decision:
`the_roster_lookup_is_skipped_on_an_empty_list`,
`the_row_check_reads_the_id_word`, `the_row_wanted_is_five`,
`the_walk_stops_at_the_first_node_of_another_row`,
`the_unit_that_is_not_found_still_takes_the_colouring`,
`the_colour_gate_reads_the_roster_rather_than_the_unit`, `the_flag_is_inverted`,
`the_two_gfx_calls_change_order`, `only_one_gfx_call_runs`,
`the_next_link_is_read_four_bytes_further_on`,
`the_saved_ecx_slot_keeps_the_register` and `the_empty_list_takes_the_other_epilogue`.

The walk is followed to a null link: no case loops the list back on itself, so nothing
here bounds how long it may run. d2d is not compared.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x478FA0
LIST_HEAD = 0x7BB5BC              # DAT_007bb5bc, the client's roster-pet list head
ROW_WORD = 0x4                    # +0x4, the PetType row of a record
ID_WORD = 0x8                     # +0x8, the pet id it carries
LINK_WORD = 0x30                  # +0x30, the next record; the word at +0x34 stays empty
PAST_LINK_WORD = 0x34
ROSTER_SITE = 0x478FAB            # the CALL to the client's own player lookup
ROW_WANTED = 4                    # CMP [EBX+4],4
NODE_SIZE = 0x38                  # a planted record: fields up to the link and past it
FRAME_WORDS = 5                   # the five words under the frame a hook reads
LIMIT = 2000

ROSTER = 0x463DD0                 # client_playerno, the client's own player
FIND = 0x463990                   # client_unit_find(ECX id, EDX type)
OWNERSHIP = 0x478E70              # whether the pet takes the viewer's colouring
TINT_A = 0x463E20                 # unit_gfx_set_34
TINT_B = 0x463E80                 # unit_gfx_set_38
CALLEES = ((ROSTER, "roster"), (FIND, "find"), (OWNERSHIP, "own"), (TINT_A, "gfx_34"),
           (TINT_B, "gfx_38"))

ROSTER_ANSWER = 0xD1CE0001        # what the client's own player lookup answers
FOUND_BASE = 0xF1000000           # a marker per unit id; an id of 0 finds nothing
TINT_A_ANSWER = 0xA3A3A3A3
TINT_B_ANSWER = 0xB5B5B5B5
FILL_MARK = 0xF11E0000            # the markers under the frame before anything is pushed
NODE_PATTERN = 0xC0DE             # a record's pattern, differing per field and per record

ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4    # where its return word sits
FINAL_ESP = ENTRY_ESP + 4                           # a plain RET pops that word
KEEP = {"eax": 0xA11FA11F, "ebx": 0xEB3EB3EB, "ecx": 0xC0FFEE00, "edx": 0xD12ED12E,
        "esi": 0xE51E51E5, "edi": 0xED1ED1ED, "ebp": 0xBB11BB11}
REGISTERS = {name: getattr(x86_const, f"UC_X86_REG_{name.upper()}") for name in
             ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp", "esp", "eip")}
LABELS = {"roster": "the client's own player lookup", "find": "the unit lookup",
          "own": "the colouring gate", "gfx_34": "unit_gfx_set_34", "gfx_38": "unit_gfx_set_38"}


def found_marker(unit_id):
    """What the harness answers for an id: a marker per id, and nothing at all for 0."""
    return 0 if unit_id == 0 else (FOUND_BASE + 4 * unit_id) & 0xFFFFFFFF


def ownership_answer(unit):
    """What the colouring gate answers for that unit: its id's low bit, so an odd one refuses."""
    return ((unit - FOUND_BASE) // 4) & 1


def flag_of(unit):
    """The word game.exe makes from that answer: 1 when the gate answers 0."""
    return 0 if ownership_answer(unit) else 1


class Rig:
    """Hooks the five callees; records each call with what game.exe holds at that moment."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.case = None
        for addr, label in CALLEES:
            machine.hook(addr, lambda mu, take=label: self.on_call(mu, take), 0)

    def begin(self, case):
        self.events = []
        self.case = case

    def on_call(self, machine, label):
        """Record the call, then hand back that callee's answer; ECX and EDX stay as they came."""
        ecx = machine.mu.reg_read(x86_const.UC_X86_REG_ECX)
        edx = machine.mu.reg_read(x86_const.UC_X86_REG_EDX)
        self.events.append((label, ecx, edx, self.hook_watch(machine)))
        if label == "find":
            return found_marker(ecx)
        if label == "own":
            return ownership_answer(edx)
        return {"roster": ROSTER_ANSWER, "gfx_34": TINT_A_ANSWER, "gfx_38": TINT_B_ANSWER}[label]

    def hook_watch(self, machine):
        """The frame from EBP and the list as it stands: nothing of either is written here."""
        frame_base = machine.mu.reg_read(x86_const.UC_X86_REG_EBP)
        return (("the frame", machine.read(frame_base - (FRAME_WORDS - 1) * 4, FRAME_WORDS * 4)),
                *self.list_watch(machine))

    def list_watch(self, machine):
        """The list head and every planted record read back from game.exe's memory."""
        records = tuple((f"record {index}", bytes(machine.read(base, NODE_SIZE)))
                        for index, base in enumerate(self.case["record_addrs"]))
        return (("the list head", machine.r32(LIST_HEAD)), *records)


class World:
    """Plants fake records and points the list head at the first of them."""

    def __init__(self, machine):
        self.machine = machine

    def plant(self, nodes):
        """One record per node; the model works from `nodes`, this from what it writes."""
        machine = self.machine
        words_per_record = NODE_SIZE // 4
        bases = [machine.alloc(NODE_SIZE) for _ in nodes]
        records = []
        for index, (row, unit_id, nxt) in enumerate(nodes):
            words = [(NODE_PATTERN + index * 0x100 + offset) & 0xFFFFFFFF
                     for offset in range(0, NODE_SIZE, 4)]
            words[ROW_WORD // 4] = row
            words[ID_WORD // 4] = unit_id
            words[LINK_WORD // 4] = bases[nxt] if nxt is not None else 0
            words[PAST_LINK_WORD // 4] = 0       # the word beside the link stays empty
            machine.mu.mem_write(bases[index], struct.pack(f"<{words_per_record}I", *words))
            records.append((f"record {index}", struct.pack(f"<{words_per_record}I", *words)))
        head = bases[0] if bases else 0
        machine.w32(LIST_HEAD, head)
        return {"nodes": nodes, "head": head, "records": tuple(records),
                "record_addrs": tuple(bases)}


def frame_words(store, bend=None):
    """The five words under the frame a hook reads, before its store or after it.

    The client's own player lookup runs before PUSH ESI and PUSH EDI: at that call the word
    where ESI would be saved is still the return address its own CALL pushed (ROSTER_SITE)
    and the word below it keeps its marker. Every later call finds both registers saved,
    the saved ECX slot holding that lookup's answer, and its own return word below them.
    """
    if store is None:
        return struct.pack(f"<{FRAME_WORDS}I", FILL_MARK + 3, ROSTER_SITE + 5, KEEP["ebx"],
                           KEEP["ecx"], KEEP["ebp"])
    saved = KEEP["ecx"] if bend == "the_saved_ecx_slot_keeps_the_register" else store
    return struct.pack(f"<{FRAME_WORDS}I", KEEP["edi"], KEEP["esi"], KEEP["ebx"], saved,
                       KEEP["ebp"])


def expected_watch(case, store, bend=None):
    """What a hook sees on the model's reading: that frame and the list as it was planted."""
    return (("the frame", frame_words(store, bend)), ("the list head", case["head"]), *case["records"])


def expected_of(case, bend=None):
    """What this call leaves: its calls in order with what each hook saw, then the registers.

    The model reads the records from the case's own words, the way game.exe reads them
    from memory; `bend` moves one decision of that reading.
    """
    nodes = case["nodes"]
    lookup_runs = bool(nodes) or bend != "the_roster_lookup_is_skipped_on_an_empty_list"
    events = [("roster", KEEP["ecx"], KEEP["edx"], expected_watch(case, None, bend))
              ] if lookup_runs else []
    # EAX keeps whatever the last call it made answered: the unit lookup's own answer is a
    # marker per id and nothing at all for an id of 0, so that shows in EAX too.
    ecx, edx = KEEP["ecx"], KEEP["edx"]
    answered = ROSTER_ANSWER if lookup_runs else KEEP["eax"]
    index = 0 if nodes else None

    while index is not None:
        row, unit_id, nxt = nodes[index]
        if bend == "the_next_link_is_read_four_bytes_further_on":
            nxt = None      # the word four bytes past that link is empty in a planted record
        gate_word = unit_id if bend == "the_row_check_reads_the_id_word" else row
        wanted = 5 if bend == "the_row_wanted_is_five" else ROW_WANTED
        if gate_word != wanted:
            index = None if bend == "the_walk_stops_at_the_first_node_of_another_row" else nxt
            continue

        ecx, edx = unit_id, 1
        events.append(("find", unit_id, 1, expected_watch(case, ROSTER_ANSWER, bend)))
        unit = found_marker(unit_id)
        answered = unit
        if unit == 0 and bend != "the_unit_that_is_not_found_still_takes_the_colouring":
            index = nxt
            continue

        asked = ROSTER_ANSWER if bend == "the_colour_gate_reads_the_roster_rather_than_the_unit" else unit
        events.append(("own", ROSTER_ANSWER, asked, expected_watch(case, ROSTER_ANSWER, bend)))
        flag = flag_of(unit)
        if bend == "the_flag_is_inverted":
            flag = 1 - flag

        calls = (("gfx_34", TINT_A), ("gfx_38", TINT_B))
        if bend == "the_two_gfx_calls_change_order":
            calls = calls[::-1]
        for label, _addr in (calls if bend != "only_one_gfx_call_runs" else calls[:1]):
            events.append((label, unit, flag, expected_watch(case, ROSTER_ANSWER, bend)))
        ecx, edx = unit, flag
        answered = TINT_B_ANSWER
        index = nxt

    registers = {"eax": answered, "ebx": KEEP["ebx"], "ecx": ecx, "edx": edx, "esi": KEEP["esi"],
                 "edi": KEEP["edi"], "ebp": KEEP["ebp"], "esp": FINAL_ESP, "eip": emu.RET_MAGIC}
    if not nodes and bend == "the_empty_list_takes_the_other_epilogue":
        # That reading pops on the empty list too, so each of them takes the word below it.
        registers["edi"] = KEEP["ebx"]
        registers["esi"] = KEEP["ecx"]
        registers["ebx"] = KEEP["ebp"]
    return events, registers


MUTATIONS = {
    "the_roster_lookup_is_skipped_on_an_empty_list": "the client's own player lookup only runs once the list has a head",
    "the_row_check_reads_the_id_word": "the row check reads a record's id rather than its PetType row",
    "the_row_wanted_is_five": "PetType row 5 is wanted rather than row 4",
    "the_walk_stops_at_the_first_node_of_another_row": "a record of another row ends the walk instead of passing it over",
    "the_unit_that_is_not_found_still_takes_the_colouring": "an id that finds no unit still reaches the colouring gate",
    "the_colour_gate_reads_the_roster_rather_than_the_unit": "the colouring gate is given the client's own player as its unit",
    "the_flag_is_inverted": "the flag is 1 when the colouring gate answers a value rather than nothing",
    "the_two_gfx_calls_change_order": "unit_gfx_set_38 runs before unit_gfx_set_34",
    "only_one_gfx_call_runs": "only one of the two gfx calls runs",
    "the_next_link_is_read_four_bytes_further_on": "the next record is taken from +0x34 rather than +0x30",
    "the_saved_ecx_slot_keeps_the_register": "the saved ECX slot keeps its register instead of that lookup's answer",
    "the_empty_list_takes_the_other_epilogue": "an empty list runs the pops of ESI and EDI as well",
}


def make_case(rng):
    """A short chain: records of mixed rows, ids that may find nothing, links to a later one."""
    count = rng.randrange(4)
    ids = rng.sample(range(0x4000), count)
    if count and rng.randrange(4) == 0:
        ids[rng.randrange(count)] = 0            # an id that finds no unit now and then
    nodes = []
    for index in range(count):
        row = rng.choice([ROW_WANTED, ROW_WANTED, 5, 7, 1])
        nxt = rng.randrange(index + 1, count) if index + 1 < count else None
        nodes.append([row, ids[index], nxt])
    return nodes


def fixed_cases():
    """One case per path and per interesting word; the ids are the row's own and find something."""
    return [
        [],                                                 # an empty list: only the player lookup
        [[4, 6, None]],                                     # a record of row 4 whose unit takes it: flag 1
        [[4, 9, None]],                                     # one that refuses: flag 0
        [[7, 3, None]],                                     # another PetType row: the record is passed over
        [[5, 8, None]],                                     # a row-5 record for that other reading
        [[4, 0, None]],                                     # an id that finds no unit
        [[7, 4, 1], [4, 9, None]],                          # a record whose id word is 4 and does not run
        [[4, 6, 1], [5, 7, None]],                          # row 4 then row 5: the second is passed over
        [[7, 3, 1], [4, 8, None]],                          # a record passed over before one that runs
        [[4, 6, 1], [4, 9, 2], [4, 12, None]],              # three of them, two flags and both answers
    ]


def run(machine):
    """One call over a marked frame; the registers where it ends, or that it faulted."""
    for step in range(FRAME_WORDS - 1):
        machine.w32(ENTRY_ESP - 8 - 4 * step, FILL_MARK + step)
    try:
        machine.call(FUNC, limit=LIMIT, regs=dict(KEEP), ecx=KEEP["ecx"], edx=KEEP["edx"])
    except RuntimeError as fault:
        return {"fault": str(fault)}
    got = {name: machine.mu.reg_read(register) for name, register in REGISTERS.items()}
    got["fault"] = ""
    return got


def describe(event):
    """One recorded call as words a reader can compare."""
    return f"{LABELS[event[0]]} with ECX {event[1]:#x} and EDX {event[2]:#x}"


def watch_notes(got, want):
    """Which of the watched items differ between two snapshots."""
    got_map, want_map = dict(got), dict(want)
    return [name for name in sorted(set(got_map) | set(want_map))
            if got_map.get(name) != want_map.get(name)]


def compare(case, rig, events, registers, machine, got):
    """Every observable that differs from the model."""
    diffs = []
    if got["fault"]:
        return [f"the call faults: {got['fault'][:120]}"]
    for index, (got_event, want_event) in enumerate(zip(rig.events, events, strict=False)):
        if got_event[:3] != want_event[:3]:
            diffs.append(f"the {index + 1}th call is {describe(got_event)}, want {describe(want_event)}")
        elif got_event[3] != want_event[3]:
            notes = watch_notes(got_event[3], want_event[3])
            diffs.append(f"the memory at the {index + 1}th call differs in {notes}")
    if len(rig.events) != len(events):
        diffs.append(f"{len(rig.events)} calls recorded, {len(events)} expected")
    for name, value in registers.items():
        if got[name] != value:
            diffs.append(f"{name.upper()} came back {got[name]:#010x}, want {value:#010x}")
    moved = watch_notes(rig.list_watch(machine), (("the list head", case["head"]), *case["records"]))
    diffs.extend(f"the list changed: {name}" for name in moved)
    return diffs


def attempt(world, rig, machine, nodes, bend=None):
    """Plant, work out the model's expectation and run the real thing."""
    case = world.plant(nodes)
    events, registers = expected_of(case, bend)
    rig.begin(case)
    got = run(machine)
    return compare(case, rig, events, registers, machine, got)


def mutated_check(world, rig, machine, nodes, bend):
    """One bent expectation against the real function; None when it matches."""
    diffs = attempt(world, rig, machine, nodes, bend)
    return "; ".join(diffs) if diffs else None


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
    world = World(machine)
    rig = Rig(machine)
    fixed = fixed_cases()
    cases = list(fixed)
    rng = random.Random(args.seed)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    empty = 0
    for index, nodes in enumerate(cases):
        try:
            diffs = attempt(world, rig, machine, nodes)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
        empty += not nodes
        if diffs:
            raise SystemExit(f"case {index}: {'; '.join(diffs)}")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} pets_recolour_type4 "
          f"({len(fixed)} of them fixed, {empty} over an empty list)")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, nodes in enumerate(cases[:len(fixed)]):
            problem = mutated_check(world, rig, machine, nodes, name)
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
