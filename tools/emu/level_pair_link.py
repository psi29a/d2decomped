# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0066b030 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python level_pair_link.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0066b030

`FUN_0066b030` (`0x66b030..0x66b1ee`, 432 bytes, `Disasm 0x66b030 0x66b1f8`,
2026-12-09). thiscall (ECX an act, EDX a kind byte) with two stack words and
`RET 0x8`: it links two levels of the act by walking the entries the two words
pick, up to eight times. No xrefs and no dword in the image holds the address.

    0066b03e  CALL FUN_00678ad0            ; the act's kind dispatcher, result unused
    0066b048  CALL FUN_00642bb0            ; the level for word 1, and for word 2
    0066b057  CALL FUN_006424a0            ; seeds a level that has no rooms yet
    ; then, while the counter is below 8:
    0066b08b  CALL FUN_0066c040            ; the act's Vis list for word 1, and 2
    ; each list is scanned for the other word; the scan keeps the index of the
    ; (counter+1)-th entry equal to it, or -1 when the list holds fewer than
    ; counter + 1 entries equal to it. -1 in either index ends the loop.
    0066b103  CALL FUN_0066aec0            ; once per level, with [+0x1b4] and [+0x1d0]
    ; a room of level 1 whose [+0x28] carries the bit 1 << (index + 4) becomes
    ; the room, 0 when the chain holds none; the same for level 2 with its own
    ; index. FUN_0061b730 brings both up, then FUN_0066bfa0 hands out the preset
    ; units of each and a chain of them whose [+0x14] is 5 ends the walk.
    0066b1b8  JL 0x66b080                  ; the counter, stored at [EBP-0x4]

The rig writes fake act, level, room, Vis list and preset unit blocks and hooks
the seven callees, so the run shows the order of the calls with their ECX, EDX
and stack words, the eight frame words under the entry ESP (the saved `EDI`,
`ESI`, `EBX`, the level for word 1, the act, the level for word 2, the counter
and the saved `EBP`), `EAX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBX`, `EBP` and the
ESP the `RET 0x8` leaves, with `EIP == emu.RET_MAGIC`. The two preset unit
walks at 0x66b186 and 0x66b1a0 read the chain and store nothing, so no
observable changes with them and no defect is planted inside them.

Two details the model follows. `XOR CL,CL` and `ADD CL,1` touch one byte, so
the ECX a bail exit leaves holds the high bytes of the pointer the second
`FUN_0066c040` answered with; the rig's stub for it puts that pointer in ECX
before returning. And the two words pick the same level block when they are
equal, so the seeds and both room walks follow the block, not the word.

`--mutation-check` plants one defect at a time in the model: the level seeding
(`seed_level_never_called`, `seed_level_called_when_it_has_rooms`), the Vis
lists (`vis_table_swapped`, `scan_takes_the_first_match`, `scan_bound_is_nine`),
the bail-out (`not_found_is_zero`, `bail_on_index_zero`), the level link
(`link_called_once`, `link_called_with_the_other_level`), the room pick
(`mask_shift_ignores_the_index`, `room_walk_skips_the_first`,
`not_found_room_is_the_head`), the loop (`bring_up_order_swapped`,
`loop_bound_is_nine`, `counter_stored_at_the_wrong_offset`), the answer
(`answer_is_zero_at_the_end`, `saved_edi_word_missing`, `esp_off_by_four`).

`d2d` has no counterpart of this helper (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x66B030
NAME = "level_pair_link"
STOCK = ((FUNC, "558bec83ec1053", "head"),
         (FUNC + 0x18E, "5f5e5b8be55dc20800", "tail"))
DISPATCH = 0x678AD0                   # FUN_00678ad0(act, kind), RET with no word
GET_LEVEL = 0x642BB0                  # FUN_00642bb0(act, id), RET 0x8
SEED_LEVEL = 0x6424A0                 # FUN_006424a0(level), RET 0x4
VIS_TABLE = 0x66C040                  # FUN_0066c040(act, id), RET with no word
LINK = 0x66AEC0                       # FUN_0066aec0(seed, high), RET with no word
BRING_UP = 0x61B730                   # FUN_0061b730(room), RET with no word
UNITS = 0x66BFA0                      # FUN_0066bfa0(room), RET with no word
ARGC = 2
M32 = 0xFFFFFFFF
CALL_LIMIT = 400000
WINDOW = 0x20                         # EDI, ESI, EBX, four locals and EBP
NODES = 8                             # the scan bound and the slots of a list
DISPATCH_ANSWER = 0x12340000
SEED_ANSWER = 0x56780000
LINK_ANSWER = 0x9ABC0000
BRING_UP_ANSWER = 0
UNIT_TYPE = 5
ACT = 0x24000000                      # the object ECX gets
LEVEL_A = 0x24100000                  # the level for word 1
LEVEL_B = 0x24101000                  # the level for word 2
LEVEL_SIZE = 0x1D8
ROOM_A = 0x24200000                   # eight room blocks of level 1
ROOM_B = 0x24300000                   # eight room blocks of level 2
ROOM_STRIDE = 0x30
LIST_A = 0x24400000                   # the Vis list for word 1, NODES+1 dwords
LIST_B = 0x24400040
EXTRA = 0x5A5A0000                    # the dword past the end of a list
UNIT_A = 0x24500000                   # eight preset unit blocks of level 1
UNIT_B = 0x24501000                   # eight preset unit blocks of level 2
UNIT_STRIDE = 0x18
UNIT_NODES = 8
ROOM_FIELD = 0x10                                         # the level's room chain head, and its
SEED_LOW = 0x1B4                      # "has rooms" test
SEED_HIGH = 0x1D0
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the words
ESP_AFTER_RET = SP_INIT               # RET 0x8 pops the return word and the two words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
CALLEES = (("dispatch", DISPATCH), ("get_level", GET_LEVEL),
           ("seed_level", SEED_LEVEL), ("vis_table", VIS_TABLE),
           ("link", LINK), ("bring_up", BRING_UP), ("units", UNITS))
NAMES = dict(CALLEES)


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "ecx": ACT, "edx": 0, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def level_image(case, which, seed):
    """A level block: the room chain head, and the two words FUN_0066aec0 gets."""
    chain = case["chain_a"] if which == "a" else case["chain_b"]
    block = bytearray(LEVEL_SIZE)
    block[ROOM_FIELD:ROOM_FIELD + 4] = dword(
        (ROOM_A if which == "a" else ROOM_B) if chain else 0)
    block[SEED_LOW:SEED_LOW + 4] = dword(seed + (0x100 if which == "a" else 0x300))
    block[SEED_HIGH:SEED_HIGH + 4] = dword(seed + (0x200 if which == "a" else 0x400))
    return bytes(block)


def memory_image(case):
    """The (address, bytes) pairs the rig writes for a case."""
    seed = case["seed"]
    image = [(ACT, pattern(0x40, seed)),
             (LEVEL_A, level_image(case, "a", seed)),
             (LEVEL_B, level_image(case, "b", seed))]
    for base, chain in ((ROOM_A, case["chain_a"]), (ROOM_B, case["chain_b"])):
        for index, mask in enumerate(chain):
            block = bytearray(pattern(ROOM_STRIDE, seed))
            block[0x24:0x28] = dword(base + (index + 1) * ROOM_STRIDE
                                     if index + 1 < len(chain) else 0)
            block[0x28:0x2C] = dword(mask)
            image.append((base + index * ROOM_STRIDE, bytes(block)))
    for base, units in ((UNIT_A, case["units_a"]), (UNIT_B, case["units_b"])):
        for index, kind in enumerate(units):
            block = bytearray(pattern(UNIT_STRIDE, seed))
            block[0x0C:0x10] = dword(base + (index + 1) * UNIT_STRIDE
                                     if index + 1 < len(units) else 0)
            block[0x14:0x18] = dword(kind)
            image.append((base + index * UNIT_STRIDE, bytes(block)))
    for base, values in ((LIST_A, case["list_a"]), (LIST_B, case["list_b"])):
        block = bytearray(pattern(4 * (NODES + 1), seed))
        for index, value in enumerate(values):
            block[4 * index:4 * index + 4] = dword(value)
        block[4 * NODES:4 * NODES + 4] = dword(EXTRA)
        image.append((base, bytes(block)))
    return image


def slot(values, index):
    """An entry of a list; the dword past the end is the one EXTRA holds."""
    return values[index] if index < NODES else EXTRA


def room_base(room):
    """Which of the two room bases a room pointer falls in."""
    span = NODES * ROOM_STRIDE
    if ROOM_A <= room < ROOM_A + span:
        return ROOM_A
    if ROOM_B <= room < ROOM_B + span:
        return ROOM_B
    return 0


def unit_head(room):
    """The preset unit chain a room hands out, 0 when it is not one of ours."""
    base = room_base(room)
    if not base:
        return 0
    return UNIT_A if base == ROOM_A else UNIT_B


def level_for(word, case):
    """The level FUN_00642bb0 answers with for a word."""
    return LEVEL_A if word == case["w1"] else LEVEL_B


def list_for(word, case, mutation=None):
    """The Vis list FUN_0066c040 answers with for a word."""
    if mutation == "vis_table_swapped":
        word = case["w1"] if word == case["w2"] else case["w2"]
    return LIST_A if word == case["w1"] else LIST_B


def seed_words(block, case):
    """The two words FUN_0066aec0 gets from a level block."""
    low = 0x100 if block == LEVEL_A else 0x300
    return case["seed"] + low, case["seed"] + low + 0x100


def rooms_of(block, case):
    """The room chain a level block heads and the base its rooms live at."""
    if block == LEVEL_A:
        return case["chain_a"], ROOM_A
    return case["chain_b"], ROOM_B


def vis_call(word, case, mutation=None):
    """The entries and the pointer FUN_0066c040 answers with for a word."""
    base = list_for(word, case, mutation)
    return (case["list_b"] if base == LIST_B else case["list_a"]), base


def scan(values, want, counter, mutation=None):
    """The index, the low byte of ECX and EDX a scan of a list leaves.

    The scan walks the list looking for entries equal to `want` and keeps the
    index of the (counter+1)-th one; when the list holds fewer than counter + 1
    entries equal to `want` it returns the not-found value with the index byte at the bound and EDX at the
    count.  `XOR CL,CL` and `ADD CL,1` only touch the low byte, so ECX keeps the
    high bytes of the pointer FUN_0066c040 answered with."""
    bound = NODES + 1 if mutation == "scan_bound_is_nine" else NODES
    missing = 0 if mutation == "not_found_is_zero" else -1
    found = 0
    for index in range(bound):
        if slot(values, index) == want:
            if found == counter or mutation == "scan_takes_the_first_match":
                return index, index, found
            found += 1
    return missing, bound, found


def walk(chain, mask, base, mutation=None):
    """The first room of a chain carrying the bit, 0 when the chain holds none."""
    start = 1 if mutation == "room_walk_skips_the_first" else 0
    for index in range(start, len(chain)):
        if chain[index] & mask:
            return base + index * ROOM_STRIDE
    if mutation == "not_found_room_is_the_head" and chain:
        return base
    return 0


def mask_of(index, mutation=None):
    """The bit a room of the level must carry for its index."""
    return 1 << (4 if mutation == "mask_shift_ignores_the_index" else index + 4)


def simulate(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    counter = 0
    bound = NODES + 1 if mutation == "loop_bound_is_nine" else NODES
    kind = case["kind"]
    # The two words pick the same level block when they are equal, so the seeds
    # and the "has rooms" test follow the block FUN_00642bb0 answered with.
    level_a, level_b = level_for(case["w1"], case), level_for(case["w2"], case)
    seed_low_a, seed_high_a = seed_words(level_a, case)
    seed_low_b, seed_high_b = seed_words(level_b, case)
    calls.append(("dispatch", ACT, kind, ()))
    for word, level in ((case["w1"], level_a), (case["w2"], level_b)):
        chain, _base = rooms_of(level, case)
        calls.append(("get_level", ACT, kind, (ACT, word)))
        if not chain or mutation == "seed_level_called_when_it_has_rooms":
            if mutation != "seed_level_never_called":
                calls.append(("seed_level", ACT, kind, (level,)))
    while True:
        first_entries, base_first = vis_call(case["w1"], case, mutation)
        second_entries, base_second = vis_call(case["w2"], case, mutation)
        first = scan(first_entries, case["w2"], counter, mutation)
        second = scan(second_entries, case["w1"], counter, mutation)
        calls.append(("vis_table", ACT, case["w1"], ()))
        calls.append(("vis_table", ACT, case["w2"], ()))
        index_a, ecx_a, edx_a = first
        index_b, ecx_b, edx_b = second
        missing = 0 if mutation == "not_found_is_zero" else -1
        first_hit = mutation == "bail_on_index_zero" and index_a == 0
        second_hit = mutation == "bail_on_index_zero" and index_b == 0
        if index_a == missing or index_b == missing or first_hit or second_hit:
            # Both scans ran, so ECX and EDX are the second scan's: its index
            # byte over the pointer the second FUN_0066c040 call answered with.
            ecx = (base_second & 0xFFFFFF00) | (ecx_b & 0xFF)
            return finish(case, mutation, calls, base_second, ecx, edx_b, counter)
        if mutation == "link_called_once":
            calls.append(("link", seed_low_a, seed_high_a, ()))
        else:
            if mutation == "link_called_with_the_other_level":
                calls.append(("link", seed_low_b, seed_high_b, ()))
            calls.append(("link", seed_low_a, seed_high_a, ()))
            if mutation != "link_called_with_the_other_level":
                calls.append(("link", seed_low_b, seed_high_b, ()))
        chain_a, base_a = rooms_of(level_a, case)
        chain_b, base_b = rooms_of(level_b, case)
        room_a = walk(chain_a, mask_of(index_a, mutation), base_a, mutation)
        room_b = walk(chain_b, mask_of(index_b), base_b, mutation)
        mask_b = mask_of(index_b)
        if mutation == "bring_up_order_swapped":
            calls.append(("bring_up", room_b, mask_b, ()))
            calls.append(("bring_up", room_a, mask_b, ()))
        else:
            calls.append(("bring_up", room_a, mask_b, ()))
            calls.append(("bring_up", room_b, mask_b, ()))
        calls.append(("units", room_a, mask_b, ()))
        calls.append(("units", room_b, mask_b, ()))
        counter += 1
        if counter < bound:
            continue
        # The bound exit falls out of the body, with ECX and ESI on the second
        # room and EDX on its mask.
        return finish(case, mutation, calls, counter, room_b, mask_b, counter)


def finish(case, mutation, calls, answer, ecx, edx, counter):
    """The registers and the frame the run should end with.

    The epilogue pops the saved `EDI`, `ESI` and `EBX`, so those three are back
    to what the call brought in; ECX and EDX are the only ones the body leaves."""
    incoming = incoming_of(case["seed"])
    words = [incoming["edi"], incoming["esi"], incoming["ebx"],
             level_for(case["w1"], case), ACT, level_for(case["w2"], case),
             counter, incoming["ebp"]]
    if mutation == "counter_stored_at_the_wrong_offset":
        words[3] = counter
        words[6] = None
    if mutation == "saved_edi_word_missing":
        words[0] = None
    frame = bytearray(pattern(WINDOW, case["seed"]))
    for index, value in enumerate(words):
        if value is not None:
            frame[4 * index:4 * index + 4] = dword(value)
    return {
        "calls": tuple(calls),
        "frame": bytes(frame),
        "above": dword(emu.RET_MAGIC) + dword(case["w1"]) + dword(case["w2"]),
        "eax": 0 if mutation == "answer_is_zero_at_the_end" else answer & M32,
        "ebx": incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": incoming["esi"],
        "edi": incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


def show(value):
    """ An int as hex, anything else as its repr."""
    return f"0x{value:x}" if isinstance(value, int) else repr(value)


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("seed_level_never_called", "seed_level_called_when_it_has_rooms",
             "vis_table_swapped", "scan_takes_the_first_match",
             "scan_bound_is_nine", "not_found_is_zero", "bail_on_index_zero",
             "link_called_once", "link_called_with_the_other_level",
             "mask_shift_ignores_the_index", "room_walk_skips_the_first",
             "not_found_room_is_the_head", "bring_up_order_swapped",
             "loop_bound_is_nine", "counter_stored_at_the_wrong_offset",
             "answer_is_zero_at_the_end", "saved_edi_word_missing",
             "esp_off_by_four")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        if len(got) == len(want):
            for i in range(len(got)):
                if isinstance(got[i], (bytes, tuple)):
                    if got[i] != want[i]:
                        return describe(f"{key}[{i}]", got[i], want[i])
                elif got[i] != want[i]:
                    return (f"{key}[{i}]: got={show(got[i])} want={show(want[i])}"
                            if key.startswith("calls") else
                            f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                            f"want=0x{want[i]:02x}")
        return f"{key}: length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"{key}: got=0x{got:08x} want=0x{want:08x}"
    return f"{key}: got={show(got)} want={show(want)}"


class Rig:
    """One emulator; each case refills the fake blocks and hooks the callees."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.case = None
        self.calls = []
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        machine.hook(DISPATCH, self.on_dispatch, 0)
        machine.hook(GET_LEVEL, self.on_get_level, 2)
        machine.hook(SEED_LEVEL, self.on_seed_level, 1)
        machine.hook(VIS_TABLE, self.on_vis_table, 0)
        machine.hook(LINK, self.on_link, 0)
        machine.hook(BRING_UP, self.on_bring_up, 0)
        machine.hook(UNITS, self.on_units, 0)

    def note(self, name, ecx, edx, args=()):
        """One entry of the call list."""
        self.calls.append((name, ecx, edx, args))

    def on_dispatch(self, machine):
        mu = machine.mu
        self.note("dispatch", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX))
        return DISPATCH_ANSWER

    def on_get_level(self, machine):
        mu = machine.mu
        word = machine.arg(1)
        self.note("get_level", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX), (machine.arg(0), word))
        return level_for(word, self.case)

    def on_seed_level(self, machine):
        mu = machine.mu
        self.note("seed_level", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX), (machine.arg(0),))
        return SEED_ANSWER

    def on_vis_table(self, machine):
        mu = machine.mu
        self.note("vis_table", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX))
        answer = list_for(mu.reg_read(UC_X86_REG_EDX), self.case)
        # The scans start from `XOR CL,CL`, which touches one byte, so the high
        # bytes of ECX at the bail exit are whatever this callee left there.
        mu.reg_write(UC_X86_REG_ECX, answer)
        return answer

    def on_link(self, machine):
        mu = machine.mu
        self.note("link", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX))
        return LINK_ANSWER

    def on_bring_up(self, machine):
        mu = machine.mu
        self.note("bring_up", mu.reg_read(UC_X86_REG_ECX),
                  mu.reg_read(UC_X86_REG_EDX))
        return BRING_UP_ANSWER

    def unit_side(self, room):
        """The units the current case planted for the room's side, empty when none."""
        if not self.case:
            return ()
        return self.case["units_a"] if room_base(room) == ROOM_A else self.case["units_b"]

    def on_units(self, machine):
        mu = machine.mu
        room = mu.reg_read(UC_X86_REG_ECX)
        self.note("units", room, mu.reg_read(UC_X86_REG_EDX))
        head = unit_head(room)
        if head and not self.unit_side(room):
            return 0                       # this case plants no units on that side
        return head

    def run(self, case):
        """A case dict: call the function and read back what it left."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.calls = []
        for address, block in memory_image(case):
            mu.mem_write(address, block)
        for base, chain in ((ROOM_A, case["chain_a"]), (ROOM_B, case["chain_b"])):
            for index, mask in enumerate(chain):
                room = machine.view("room", base + index * ROOM_STRIDE)
                room.next = (base + (index + 1) * ROOM_STRIDE
                             if index + 1 < len(chain) else 0)
                room.mask = mask
        for base, units in ((UNIT_A, case["units_a"]), (UNIT_B, case["units_b"])):
            for index, kind in enumerate(units):
                unit = machine.view("preset_unit", base + index * UNIT_STRIDE)
                unit.next = (base + (index + 1) * UNIT_STRIDE
                             if index + 1 < len(units) else 0)
                unit.kind = kind
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        incoming = incoming_of(case["seed"])
        incoming["edx"] = case["kind"]
        machine.call(FUNC, case["w1"], case["w2"], ecx=ACT, edx=case["kind"],
                     regs=incoming, limit=CALL_LIMIT)
        result = {"calls": tuple(self.calls),
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                          "UC_X86_REG_" + name.upper()))) for name in REGISTERS))
        return result


def fixed_cases():
    """The shapes enumerated before the random ones: a bail on each index, an
    empty chain, several matches per list, chains that miss the bit and unit
    chains that do and do not hold the type."""
    return (
        {"kind": 0, "w1": 3, "w2": 7, "list_a": (7, 1, 7, 7, 2, 7, 0, 1),
         "list_b": (3, 3, 9, 0, 3, 4, 5, 6), "chain_a": (0x10, 0x40, 0),
         "chain_b": (0x100,), "units_a": (5,), "units_b": (1, 5), "seed": 0},
        {"kind": 1, "w1": 5, "w2": 5, "list_a": (5,) * 8, "list_b": (5,) * 8,
         "chain_a": (0x1000,), "chain_b": (0x20,), "units_a": (1, 2, 5),
         "units_b": (), "seed": 1},
        {"kind": 2, "w1": 1, "w2": 2, "list_a": (9, 9, 9, 9, 9, 9, 9, 9),
         "list_b": (9,) * 8, "chain_a": (), "chain_b": (), "units_a": (),
         "units_b": (), "seed": 2},
        {"kind": 3, "w1": 4, "w2": 6, "list_a": (6, 6, 6, 4, 4, 4, 6, 6),
         "list_b": (4, 6, 4, 6, 4, 6, 4, 6), "chain_a": (0x10000, 0x200000),
         "chain_b": (0x8000000,), "units_a": (1, 2, 3, 4), "units_b": (5,),
         "seed": 3},
        {"kind": 4, "w1": 0, "w2": 0, "list_a": (0, 1, 0, 2, 0, 3, 0, 4),
         "list_b": (0,) * 8, "chain_a": (0x10, 0x20, 0x40, 0x80, 0x100, 0x200,
                                         0x400, 0x800),
         "chain_b": (0x10, 0x20), "units_a": (5,) * 8, "units_b": (9, 9, 9),
         "seed": 4},
        {"kind": 5, "w1": 2, "w2": 2, "list_a": (2, 2, 2, 2, 8, 2, 2, 2),
         "list_b": (2, 2, 2, 2, 2, 2, 2, 2), "chain_a": (0x2000, 0x40000),
         "chain_b": (0x100000,), "units_a": (7, 7), "units_b": (5, 5),
         "seed": 5},
    )


def random_case(rng):
    """A kind, two words, two lists, two room chains and two unit chains."""
    first = rng.choice((rng.randrange(0, 8), rng.randrange(0, 4)))
    second = rng.choice((rng.randrange(0, 8), rng.randrange(0, 4)))
    return {"kind": rng.randrange(0, 6), "w1": first, "w2": second,
            "list_a": tuple(rng.choice((first, second, rng.randrange(0, 9)))
                            for _ in range(NODES)),
            "list_b": tuple(rng.choice((first, second, rng.randrange(0, 9)))
                            for _ in range(NODES)),
            "chain_a": tuple(rng.randrange(0, 1 << 12)
                             for _ in range(rng.randrange(0, NODES))),
            "chain_b": tuple(rng.randrange(0, 1 << 12)
                             for _ in range(rng.randrange(0, NODES))),
            "units_a": tuple(rng.choice((1, 2, UNIT_TYPE, UNIT_TYPE))
                             for _ in range(rng.randrange(0, UNIT_NODES))),
            "units_b": tuple(rng.choice((1, 3, UNIT_TYPE))
                             for _ in range(rng.randrange(0, UNIT_NODES))),
            "seed": rng.getrandbits(8)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = simulate(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case['seed']:02x} "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()