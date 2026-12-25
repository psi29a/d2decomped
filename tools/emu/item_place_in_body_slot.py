# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's item-to-body-slot helper FUN_004c1c50 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python item_place_in_body_slot.py --exe /path/to/game.exe
--mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004c1c50

    004c1c50  PUSH EBP
    004c1c51  MOV EBP,ESP
    004c1c53  PUSH EBX
    004c1c54  MOV EBX,EDX                  ; the item
    004c1c56  TEST EBX,EBX
    004c1c58  PUSH ESI                     ; interleaved with that test ...
    004c1c59  MOV ESI,ECX                  ; ... and the inventory
    004c1c5b  JNZ 0x004c1c65               ; no item: answer nothing
    004c1c5d  POP ESI
    004c1c5e  XOR EAX,EAX
    004c1c60  POP EBX
    004c1c61  POP EBP
    004c1c62  RET 0x4                      ; EDI is never saved or restored on this path
5→    004c1c65  PUSH EDI
    004c1c66  MOV EDI,[EBP + 0x8]          ; the one stack word, a body slot
    004c1c69  PUSH EDI
    004c1c6a  PUSH ESI
    004c1c6b  CALL 0x0063bde0              ; (inventory, slot): RET 0x8 on every one of its exits
    004c1c70  TEST EAX,EAX
    004c1c72  JZ 0x004c1c7b                ; nothing in that slot: skip the stub
    004c1c74  PUSH EDI
    004c1c75  PUSH ESI
    004c1c76  CALL 0x0063be30              ; a bare RET 0x8, so it clears nothing
10→   004c1c7b  PUSH EDI
    004c1c7c  PUSH EBX
    004c1c7d  PUSH ESI
    004c1c7e  CALL 0x0063bdb0              ; (inventory, item, slot): RET 0xc on both its exits
    004c1c83  NEG EAX                      ; the 1-or-nothing idiom: any nonzero result answers 1
    004c1c85  POP EDI
    004c1c86  SBB EAX,EAX
    004c1c88  POP ESI
    004c1c89  NEG EAX
15→   004c1c8b  POP EBX
    004c1c8c  POP EBP
    004c1c8d  RET 0x4

(`Disasm 004C1C50..004C1CA0`, 37 instructions, read on 2026-12-21; the next function starts at
0x4c1c90. Its three callees were read the same day: FUN_0063bde0 ends `RET 0x8` at 0x63bdef, 0x63be16
and 0x63be22, FUN_0063be30 is a bare `RET 0x8`, and FUN_0063bdb0 ends `RET 0xc` at 0x63bdd4 and
0x63bdda — each cleans its own words, so none leaves anything for this caller.) collision.md:4158
carries the name (batch 25) and names.tsv has no row for it; `XrefsTo 004c1c50` on 2026-12-21 lists
five call sites, 0x4c2f97 in FUN_004c2e90, 0x4c32dd in FUN_004c3070, 0x4c3702 in FUN_004c35f0,
0x4c4c29 in FUN_004c4aa0 and 0x4c4f26 in FUN_004c4c70.

The three callees are hooked, each with the words it pops itself, so the claim here is their argument
lists, the two tests that gate them and the shape of the answer rather than their bodies: a `lookup`
event is FUN_0063bde0 (what is in that body slot now), a `stub` event FUN_0063be30, called with the
same two words only when that lookup answered something, and a `place` event FUN_0063bdb0. Every word
a call pushes stays below the entry `ESP` after it returns, so those leftovers are compared too.
Observables: those three logs, EAX, EBX, ESI, EDI, EBP, `ESP` and both stack windows either side of
the entry `ESP`. Fixed cases walk a null item, an item whose lookup answers nothing, one whose place
answers nothing and one whose place answers 5, then slots of 0 and 12. `--mutation-check` plants one
defect at a time in the model: `null_item_test_inverted`, `slot_read_one_offset_up`,
`slot_read_one_offset_down`, `lookup_arguments_swapped`, `place_inventory_dropped`,
`place_item_is_the_slot`, `stub_arguments_use_the_item`, `stub_skipped_when_the_slot_is_empty`,
`stub_always_made`, `answer_is_the_result_raw`, `answer_inverted`, `ebx_not_restored`,
`esi_not_restored`, `edi_not_restored`, `ebp_not_restored`, `leftover_words_missing` and
`esp_left_one_word_down`.

d2d has no counterpart of this helper compared here (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x4C1C50                          # the helper: ECX an inventory, EDX an item, one stack word
LOOKUP = 0x63BDE0                        # (inventory, slot), RET 0x8 on every one of its exits
STUB = 0x63BE30                          # a bare RET 0x8
PLACE = 0x63BDB0                         # (inventory, item, slot), RET 0xc on both its exits

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the harness's return word and the one argument
ESP_AFTER_RET = ENTRY_ESP + 8            # RET 4 pops both of them
STACK_DEPTH = 0x30                       # deep enough for every word this function pushes below it
INVENTORY = emu.HEAP + 0x50000           # an address this function only passes along
ITEM = emu.HEAP + 0x60000
OCCUPIED = emu.HEAP + 0x70000            # what a lookup answers when something is in that slot
SAVED = ("ebp", "ebx", "esi")            # the order its frame saves them, then EDI
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read signed."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def incoming_of(seed):
    """The registers a caller leaves behind apart from the two its arguments come in; this function
    saves and restores four of them."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def call_registers(seed):
    """Those registers with the two arguments where this function reads them."""
    return dict(incoming_of(seed), ecx=INVENTORY)


class Case:
    """An item this function is handed, a body slot and the two answers of its callees."""

    def __init__(self, item=ITEM, seed=1, slot=4, occupied=OCCUPIED, placed=5):
        self.item = mask(item)
        self.seed = seed
        self.slot = mask(slot)
        self.occupied = mask(occupied)
        self.placed = mask(placed)

    def __repr__(self):
        item = "no item" if self.item == 0 else f"{signed(self.item):#x}"
        return (f"item {item} seed {self.seed} slot {signed(self.slot)} "
                f"occupied {self.occupied:#x} placed {signed(self.placed)}")


def fixed_cases():
    """A null item, an item whose lookup answers nothing, one whose place answers nothing and one
    that answers 5, then slots of 0 and 12."""
    return (Case(0, 1), Case(ITEM, 2, occupied=0), Case(ITEM, 3, placed=0), Case(ITEM, 4),
            Case(ITEM, 5, slot=0), Case(ITEM, 6, slot=12))


def random_case(rng):
    """An item that may not be there, slots at the edges and answers of either shape."""
    item = ITEM if rng.random() > 0.2 else 0
    return Case(item, rng.getrandbits(24), rng.choice((0, 1, 4, 5, 12, 13, rng.getrandbits(8))),
                OCCUPIED if rng.random() > 0.3 else 0,
                rng.choice((0, 1, 5, 0x80000001, MASK32, rng.getrandbits(32))))


def word_at(body, offset):
    """The dword at that offset of a window this oracle builds."""
    assert len(body[offset: offset + 4]) == 4
    return int.from_bytes(body[offset: offset + 4], "little")


def write_word(window, offset, value):
    window[offset: offset + 4] = mask(value).to_bytes(4, "little")


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word and that one argument."""
    above = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    write_word(above, 4, case.slot)
    return above


def slot_word(case, mutation=None):
    """The word this implementation takes as the body slot: [EBP + 0x8] of its own frame."""
    offsets = {"slot_read_one_offset_up": 8, "slot_read_one_offset_down": 0}
    return word_at(above_window(case), offsets.get(mutation, 4))


def calls_of(case, mutation=None):
    """The three logs as this implementation reads them.

    `null_item_test_inverted` runs the body for a null item and `stub_always_made` makes the stub's
    test answer nonzero whatever that lookup found; `place_inventory_dropped` and
    `place_item_is_the_slot` change what the last call is handed.
    """
    inventory = INVENTORY
    slot = slot_word(case, mutation)
    events = ()
    if case.item or mutation == "null_item_test_inverted":
        first = (slot, mask(inventory)) if mutation == "lookup_arguments_swapped" \
            else (mask(inventory), mask(slot))
        events += (("lookup",) + first,)
        occupied = 0 if mutation == "stub_always_made" else case.occupied
        if occupied or mutation == "stub_skipped_when_the_slot_is_empty":
            second = case.item if mutation == "stub_arguments_use_the_item" else slot
            events += (("stub", mask(inventory), mask(second)),)
    if case.item:
        place_item = slot if mutation == "place_item_is_the_slot" else case.item
        placed_inventory = 0 if mutation == "place_inventory_dropped" else inventory
        events += (("place", mask(placed_inventory), mask(place_item), mask(slot)),)
    return events


def answer_of(case, mutation=None):
    """What that helper answers: the place result through a 1-or-nothing idiom."""
    if not case.item or mutation == "null_item_test_inverted":
        return 0
    if mutation == "answer_is_the_result_raw":
        return case.placed
    answer = 1 if case.placed else 0
    return (0 if answer else 1) if mutation == "answer_inverted" else answer


def registers_of(case, mutation=None):
    """The registers it leaves: the two arguments where they came in, the four saved ones restored
    and EAX that answer."""
    incoming = call_registers(case.seed).copy()
    incoming["edx"] = case.item
    if not case.item and mutation != "null_item_test_inverted":
        return dict(incoming, eax=0)                      # a null item touches nothing else

    registers = dict(incoming, eax=answer_of(case, mutation))
    for name in SAVED + ("edi",):
        if mutation == name + "_not_restored":
            registers[name] = 0x11000000 + (case.seed & 0xFFFF)
    return registers


def below_window(case, mutation=None):
    """The stack below the entry `ESP`: the saved registers, then each call's leftover words."""
    incoming = incoming_of(case.seed)
    below = bytearray(pattern(STACK_DEPTH, mask(case.seed)))
    goes = bool(case.item) or mutation == "null_item_test_inverted"
    saved = SAVED + ("edi",) if goes else SAVED           # EDI is never saved on the null path

    for index, name in enumerate(saved):
        write_word(below, STACK_DEPTH - 4 - index * 4, incoming[name])
    if not goes or mutation == "leftover_words_missing":
        return bytes(below)

    # The last call always pushes the slot, the item and the inventory in that order, whatever the
    # tests before it did, and its return word is the next one down.
    write_word(below, STACK_DEPTH - 20, slot_word(case, mutation))
    write_word(below, STACK_DEPTH - 24, case.item)
    write_word(below, STACK_DEPTH - 28, INVENTORY)
    write_word(below, STACK_DEPTH - 32, 0x4C1C83)         # the instruction after that call
    return bytes(below)


def model(case, mutation=None):
    """The observables for that item."""
    return {"events": calls_of(case, mutation), "below": below_window(case, mutation),
            "above": bytes(above_window(case)), "registers": registers_of(case, mutation),
            "esp": ESP_AFTER_RET - (4 if mutation == "esp_left_one_word_down" else 0)}


MUTATIONS = ("null_item_test_inverted", "slot_read_one_offset_up", "slot_read_one_offset_down",
             "lookup_arguments_swapped", "place_inventory_dropped", "place_item_is_the_slot",
             "stub_arguments_use_the_item", "stub_skipped_when_the_slot_is_empty",
             "stub_always_made", "answer_is_the_result_raw", "answer_inverted", "ebx_not_restored",
             "esi_not_restored", "edi_not_restored", "ebp_not_restored", "leftover_words_missing",
             "esp_left_one_word_down")


class Rig:
    """One emulator; the three callees hooked with the words each one pops itself."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        self.occupied = 0
        self.placed = 5
        machine.hook(LOOKUP, lambda current: self.on_lookup(current), 2)
        machine.hook(STUB, lambda current: self.on_stub(current), 2)
        machine.hook(PLACE, lambda current: self.on_place(current), 3)

    def on_lookup(self, machine):
        """What is in that body slot now."""
        self.events += (("lookup", mask(machine.arg(0)), mask(machine.arg(1))),)
        return self.occupied

    def on_stub(self, machine):
        """The same two words again."""
        self.events += (("stub", mask(machine.arg(0)), mask(machine.arg(1))),)
        return 0

    def on_place(self, machine):
        """The inventory, the item and the slot."""
        self.events += (("place", mask(machine.arg(0)), mask(machine.arg(1)), mask(machine.arg(2))),)
        return self.placed

    def run(self, case):
        """Plant the two stack windows for that case, then call with nothing but its argument."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.occupied = case.occupied
        self.placed = case.placed
        mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, mask(case.seed)))
        mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, mask(case.seed)))

        machine.call(FUNC, case.slot, ecx=INVENTORY, edx=case.item, regs=incoming_of(case.seed))
        return {"events": self.events,
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "events":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={want}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "below", "above", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} item_place_in_body_slot "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()