# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's collision-cell clear FUN_0064caa0 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python coll_cell_clear.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 0064caa0

    0064caa0  PUSH EBP
    0064caa1  MOV EBP,ESP
    0064caa3  PUSH ESI
    0064caa4  MOV ESI,[EBP + 0x8]        ; the one stack word: a subtile x
    0064caa7  PUSH EDI
    0064caa8  PUSH ESI
    0064caa9  MOV EDX,EBX                ; y arrives in EBX ...
    0064caab  MOV EDI,EAX                ; ... and the mask comes in AX
    0064caad  CALL 0x00463740            ; ECX the room, EDX y, x on the stack; RET 0x4
    0064cab2  TEST EAX,EAX
    0064cab4  JZ 0x0064cadc              ; no cell: that null is the answer
    0064cab6  MOV ECX,EAX
    0064cab8  CALL 0x0061a010            ; fastcall on the cell; its own body is `MOV EAX,[ECX+0x20]`
    0064cabd  TEST EAX,EAX
    0064cabf  JZ 0x0064cadc              ; no grid record: that null is the answer
    0064cac1  MOV ECX,[EAX + 0x20]       ; its cell array ...
    0064cac4  TEST ECX,ECX
    0064cac6  JZ 0x0064cadc              ; ... missing: that record is the answer
    0064cac8  SUB ESI,[EAX + 0x4]        ; x - its origin ...
    0064cacb  NOT EDI
    0064cacd  IMUL ESI,[EAX + 0x8]       ; ... times the stride ...
    0064cad1  SUB ESI,[EAX]              ; ... less its base ...
    0064cad3  ADD ESI,EBX                ; ... plus y
    0064cad5  AND word ptr [ECX + ESI*2],DI    ; the mask's complement out of that one word
    0064cad9  LEA EAX,[ECX + ESI*2]      ; and the cell's address is the answer
    0064cadc  POP EDI
    0064cadd  POP ESI
    0064cade  POP EBP
    0064cadf  RET 0x4

(`Disasm 0064CAA0..0064CB00`, 37 instructions, read on 2026-12-21. Both callees were read the same
day: `FUN_00463740` returns with `RET 0x4` at 0x463759 and 0x4637e7, so it takes ECX plus one word
and cleans it, and its own head guards a null ECX; `FUN_0061a010` is the six-byte tail of an assert
wrapper ending `MOV EAX,[ECX + 0x20] / RET`, so it takes no word and answers that cell's field. No
bounds check: a bad index lands wherever it goes. The one caller is `FUN_0064dc00` at 0x64dc2b, which
passes its own record in ECX, `[ebp+0xc]` in EBX, `[ebp+0x10]` as the word and `[ebp+0x1c]` as the
mask. `XrefsTo 0064caa0` lists no reference outside it.)

Both callees are hooked, so the claim is their argument lists, the three stops above, the index
expression and what this function hands back: that cell's address when the write runs, the null of
whichever lookup came back empty in the first two stops and the grid record's own pointer at the
third. Observables: those two logs with every word each call was given, the cell array whole, the
room, cell and grid records whole, the stack below and above the entry `ESP` (the five words this
function's frame leaves there), seven registers and `ESP`. Fixed cases walk a cell whose word changes,
one carrying junk above its mask word, one with no room, one with no grid record, one with a grid
record that has no array and one over a stride that wraps. `--mutation-check` plants one defect at a
time in the model: `null_room_still_looks_up`, `point_lookup_word_is_the_y`, `grid_get_takes_the_cell`,
`xy_roles_swapped`, `origin_added_not_subtracted`, `stride_read_one_offset_up`, `index_uses_no_stride`,
`and_writes_a_whole_dword`, `mask_not_inverted`, `cell_scale_ignored`, `index_one_cell_high`,
`answer_is_the_base`, `answer_normalised_to_one`, `base_null_answers_zero`, `grid_null_answers_the_cell`,
`base_read_one_offset_up`, `esi_left_as_the_index`, `edx_left_as_it_came`, `ecx_left_as_entry_room`,
`edi_lost_its_complement`, `ebp_touched`, `room_written`, `cell_record_written`, `grid_record_written`,
`frame_words_wrong` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x64CAA0                          # ECX the room, EDX anything (it is overwritten), AX the mask,
                                         # EBX y and one stack word: the subtile x
POINT_LOOKUP = 0x463740                  # ECX the room, EDX y, x on the stack; it pops that word
GRID_GET = 0x61A010                      # fastcall on the cell record; takes no word
LOOKUP_RETURNS_TO = 0x64CAB2             # where each of those two calls leaves its return address
GRID_RETURNS_TO = 0x64CABD               # and its own call overwrites the word the first left there
ROOM = emu.HEAP + 0x50000                # the room these cases pass
CELL = emu.HEAP + 0x60000                # the cell record the point lookup answers
GRID = emu.HEAP + 0x70000                # the grid record that lookup's cell holds at +0x20
ARRAY = emu.HEAP + 0x80000               # its cell array: 16-bit words
ROOM_SIZE = 0x60
CELL_SIZE = 0x30
GRID_SIZE = 0x30                         # room for a one-word-high read of that array field
GRID_ORIGIN_OFF = 0x4                    # what the x subtracts
GRID_STRIDE_OFF = 0x8                    # what it multiplies by
GRID_BASE_OFF = 0x0                      # and what the product subtracts
GRID_ARRAY_OFF = 0x20                    # the array behind them all
CELL_WORDS = 256
STACK_DEPTH = 0x30                       # deep enough for every word this function pushes below it
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                  # the harness's return word plus this function's one word
ESP_AFTER_RET = SP_INIT                  # its RET 0x4 pops the return word and its own argument
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def wrap32(value):
    return value & MASK32


def signed(value):
    """That word read as the game reads it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers a caller leaves behind; this function saves EBP, ESI and EDI."""
    low = case["seed"] & 0xFFFF
    return {"eax": case["mask"], "ebx": wrap32(case["y"]), "ecx": case["room"], "edx": 0x3D000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def room_bytes(case):
    """The planted room: pattern everywhere; this function never reads it."""
    return pattern(ROOM_SIZE, mask(case["seed"]))


def cell_bytes(case):
    """The planted cell record: pattern everywhere; only its +0x20 is read, and by the hook."""
    body = bytearray(pattern(CELL_SIZE, mask(case["seed"] + CELL)))
    body[GRID_ARRAY_OFF: GRID_ARRAY_OFF + 4] = dword(GRID)
    return bytes(body)


def grid_bytes(case):
    """The planted grid record: pattern everywhere but the four fields this function reads."""
    body = bytearray(pattern(GRID_SIZE, mask(case["seed"] + GRID)))
    body[GRID_BASE_OFF: GRID_BASE_OFF + 4] = dword(case["grid_base"])
    body[GRID_ORIGIN_OFF: GRID_ORIGIN_OFF + 4] = dword(case["grid_origin"])
    body[GRID_STRIDE_OFF: GRID_STRIDE_OFF + 4] = dword(case["grid_stride"])
    body[GRID_ARRAY_OFF: GRID_ARRAY_OFF + 4] = (dword(ARRAY) if case["has_array"] else dword(0))
    return bytes(body)


def grid_dword(image, offset):
    assert len(image[offset: offset + 4]) == 4
    return int.from_bytes(image[offset: offset + 4], "little")


def flow_of(case, mutation=None):
    """Where the case stops and what each lookup answers, as this implementation reads it."""
    point = case["cell"] if case["use_cell"] else 0
    if case["room"] == 0 and mutation != "null_room_still_looks_up":
        point = 0                                        # that callee's own null guard
    grid_record = case["grid"] if (point and case["use_grid"]) else 0
    image = grid_bytes(case)
    offset = GRID_ARRAY_OFF + (4 if mutation == "base_read_one_offset_up" else 0)
    array = grid_dword(image, offset) if grid_record else 0
    return {"point": point, "grid": grid_record, "array": array,
            "writes": bool(point and grid_record and array)}


def index_of(case, mutation=None):
    """The cell's word number: (x - origin) * stride - base + y, in 32 bits."""
    image = grid_bytes(case)
    origin_offset = GRID_ORIGIN_OFF
    stride_offset = {"stride_read_one_offset_up": 4}.get(mutation, GRID_STRIDE_OFF)
    origin = grid_dword(image, origin_offset)
    stride = grid_dword(image, stride_offset)
    base = grid_dword(image, GRID_BASE_OFF)
    x, y = wrap32(case["x"]), wrap32(case["y"])
    if mutation == "xy_roles_swapped":                   # the roles of those two subtile words
        product, addend = (y - origin) * stride, x
    elif mutation == "index_uses_no_stride":
        product, addend = x - origin, y
    else:
        product, addend = (x - origin) * stride, y
    value = product + addend
    return wrap32(value + base if mutation == "origin_added_not_subtracted" else value - base)


def cell_image(case, mutation=None):
    """The whole array after the call; a defect only moves or changes that one write."""
    image = bytearray()
    for word in case["words"]:
        image += (word & 0xFFFF).to_bytes(2, "little")
    if not flow_of(case, mutation)["writes"]:
        return bytes(image)

    index = index_of(case, mutation)
    at = index if mutation == "cell_scale_ignored" else index * 2
    at += 2 if mutation == "index_one_cell_high" else 0
    width = 4 if mutation == "and_writes_a_whole_dword" else 2
    if at + width > len(image):                          # a bent write may land past the array
        return bytes(image)
    if mutation == "mask_not_inverted":
        value = case["words"][index % CELL_WORDS] & (case["mask"] & 0xFFFF)
    else:
        old = int.from_bytes(image[at:at + width], "little")
        complement = (~case["mask"]) & 0xFFFFFFFF if width == 4 else (~case["mask"]) & 0xFFFF
        value = old & complement
    image[at:at + width] = (value & ((1 << (width * 8)) - 1)).to_bytes(width, "little")
    return bytes(image)


def answer_of(case, mutation=None):
    """What this function answers: the cell's address on a write and whichever lookup was empty."""
    flow = flow_of(case, mutation)
    if not flow["point"]:
        return 0
    if mutation == "grid_null_answers_the_cell" and not flow["grid"]:
        return flow["point"]
    if not flow["grid"]:
        return 0
    if not flow["array"]:
        if mutation == "base_null_answers_zero":
            return 0
        return flow["grid"]                              # the grid record is still in EAX there
    address = wrap32(flow["array"] + 2 * index_of(case, mutation))
    if mutation == "answer_is_the_base":
        return flow["array"]
    if mutation == "answer_normalised_to_one":
        return 1
    return mask(address)


def registers_of(case, mutation=None):
    """The registers it leaves: EBP, ESI and EDI come back out of its own frame and the rest are set
    by its own code."""
    incoming = incoming_of(case)
    flow = flow_of(case, mutation)
    outgoing = dict(incoming)
    outgoing["eax"] = answer_of(case, mutation)
    outgoing["edx"] = wrap32(incoming["ebx"])            # `MOV EDX,EBX`; nothing reads it after
    if mutation == "esi_left_as_the_index":              # its POP restores the word its frame holds
        outgoing["esi"] = (index_of(case, mutation) if flow["writes"] else wrap32(case["x"]))
    if flow["point"]:
        outgoing["ecx"] = flow["point"]                  # `MOV ECX,EAX` before the second call ...
        if flow["grid"]:
            outgoing["ecx"] = flow["array"]              # ... then that record's array field
    else:
        outgoing["ecx"] = incoming["ecx"]                # and only its own MOV on the first stop

    if mutation == "esi_left_as_the_x":
        outgoing["esi"] = wrap32(case["x"])
    if mutation == "edx_left_as_it_came":
        outgoing["edx"] = incoming["edx"]
    if mutation == "ecx_left_as_entry_room":
        outgoing["ecx"] = incoming["ecx"]
    if mutation == "edi_lost_its_complement":
        outgoing["edi"] = wrap32(incoming["edi"] ^ case["mask"])
    if mutation == "ebp_touched":
        outgoing["ebp"] = ENTRY_ESP - 4
    return {name: outgoing[name] for name in REGISTERS}


def events_of(case, mutation=None):
    """The two logs as this implementation reads them: the room, y and x for the first and the cell
    record for the second."""
    flow = flow_of(case, mutation)
    point = (("point", (mask(case["room"]), wrap32(case["y"]),
                        wrap32(case["x"]) if mutation != "point_lookup_word_is_the_y"
                        else wrap32(case["y"]))),)
    if not flow["point"]:
        return point
    given = case["room"] if mutation == "grid_get_takes_the_room" else flow["point"]
    return point + (("grid", (mask(given),)),)


def below_window(case, mutation=None):
    """The stack below the entry `ESP`: its three saved registers, the word it pushed for that first
    call and the second call's return address over it."""
    incoming = incoming_of(case)
    flow = flow_of(case, mutation)
    below = bytearray(pattern(STACK_DEPTH, mask(case["seed"])))
    below[STACK_DEPTH - 4: STACK_DEPTH] = dword(incoming["ebp"])           # POP EBP restores these ...
    below[STACK_DEPTH - 8: STACK_DEPTH - 4] = dword(incoming["esi"])       # ... and PUSH ESI/EDI leave
    below[STACK_DEPTH - 12: STACK_DEPTH - 8] = dword(incoming["edi"])
    if mutation != "return_word_missing":
        below[STACK_DEPTH - 20: STACK_DEPTH - 16] = dword(LOOKUP_RETURNS_TO)   # that call's return ...
    if flow["point"]:                                                        # ... then overwritten by the
        slot, value = STACK_DEPTH - 16, GRID_RETURNS_TO                      # second call's own
    else:
        word = wrap32(case["y"]) if mutation == "frame_word_is_the_y" else wrap32(case["x"])
        slot, value = STACK_DEPTH - 16, word                                  # or left where it was pushed
    below[slot: slot + 4] = dword(value)
    return bytes(below)


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word and this function's own word."""
    above = bytearray(pattern(STACK_DEPTH, mask(case["seed"])))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    above[4:8] = dword(wrap32(case["x"]))
    return bytes(above)


def block_of(key, case, mutation=None):
    """One planted block, with a defect that writes where the code writes nothing."""
    body = {"room": room_bytes, "cell_record": cell_bytes, "grid_record": grid_bytes}[key](case)
    if mutation == key + "_written":
        return b"\x00\x00\x00\x00" + body[4:]
    return body


def model(case, mutation=None):
    """The observables for that case."""
    return {"events": events_of(case, mutation),
            "array": cell_image(case, mutation),
            "room": block_of("room", case, mutation),
            "cell_record": block_of("cell_record", case, mutation),
            "grid_record": block_of("grid_record", case, mutation),
            "below": below_window(case, mutation),
            "above": above_window(case),
            "registers": registers_of(case, mutation),
            "esp": ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0)}


MUTATIONS = ("null_room_still_looks_up", "point_lookup_word_is_the_y", "grid_get_takes_the_room",
             "xy_roles_swapped", "origin_added_not_subtracted", "stride_read_one_offset_up",
             "index_uses_no_stride", "and_writes_a_whole_dword", "mask_not_inverted",
             "cell_scale_ignored", "index_one_cell_high", "answer_is_the_base",
             "answer_normalised_to_one", "base_null_answers_zero", "grid_null_answers_the_cell",
             "base_read_one_offset_up", "esi_left_as_the_index", "edx_left_as_it_came",
             "ecx_left_as_entry_room", "edi_lost_its_complement", "ebp_touched", "room_written",
             "cell_record_written", "grid_record_written", "frame_word_is_the_y",
             "return_word_missing", "esp_off_by_four")


class Rig:
    """One emulator; both callees hooked with the words each one pops itself."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.hook(POINT_LOOKUP, lambda current: self.on_lookup(current), 1)
        machine.hook(GRID_GET, lambda current: self.on_grid(current), 0)

    def on_lookup(self, machine):
        """The room in ECX, y in EDX and the subtile x it was given as its word."""
        mu = machine.mu
        words = (mask(mu.reg_read(x86_const.UC_X86_REG_ECX)),
                 mask(mu.reg_read(x86_const.UC_X86_REG_EDX)),
                 mask(machine.arg(0)))
        self.events += (("point", words),)
        if words[0] == 0:
            return 0                                     # that callee's own null-ECX guard
        return self.planted["cell"]

    def on_grid(self, machine):
        """The cell record this function hands it."""
        mu = machine.mu
        self.events += (("grid", (mask(mu.reg_read(x86_const.UC_X86_REG_ECX)),)),)
        return self.planted["grid"]

    def plant(self, case):
        self.planted = {"cell": case["cell"] if case["use_cell"] else 0,
                        "grid": case["grid"] if case["use_grid"] else 0}
        self.machine.mu.mem_write(ROOM, room_bytes(case))
        self.machine.mu.mem_write(CELL, cell_bytes(case))
        self.machine.mu.mem_write(GRID, grid_bytes(case))
        self.machine.mu.mem_write(ARRAY, b"".join(
            (word & 0xFFFF).to_bytes(2, "little") for word in case["words"]))
        seed = mask(case["seed"])
        self.machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, seed))
        self.machine.mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, seed))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.plant(case)
        incoming = incoming_of(case)
        machine.call(FUNC, wrap32(case["x"]), ecx=mask(incoming["ecx"]), edx=mask(incoming["edx"]),
                     limit=CALL_LIMIT,
                     regs={name: mask(incoming[name]) for name in ("eax", "ebx", "esi", "edi", "ebp")})
        return {"events": self.events,
                "array": bytes(mu.mem_read(ARRAY, 2 * CELL_WORDS)),
                "room": bytes(mu.mem_read(ROOM, ROOM_SIZE)),
                "cell_record": bytes(mu.mem_read(CELL, CELL_SIZE)),
                "grid_record": bytes(mu.mem_read(GRID, GRID_SIZE)),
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
        return "the registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def base_case(**overrides):
    """A room, a cell and its grid record, with an array of zeros unless words are given."""
    case = {"seed": 1, "room": ROOM, "cell": CELL, "grid": GRID, "x": 9, "y": 2, "mask": 0x40,
            "words": [0] * CELL_WORDS, "use_cell": True, "use_grid": True, "has_array": True,
            "grid_origin": -5, "grid_stride": 1, "grid_base": 10}
    case.update(overrides)
    return case


def fixed_cases():
    """A write that lands mid-array, junk above the mask word, no room, no grid record, a grid
    record with no array and a stride whose product wraps."""
    cases = (base_case(),
             base_case(seed=2, x=7, y=0, mask=0xDEAD003F, grid_base=0, words=[0] * CELL_WORDS),
             base_case(seed=3, room=0),
             base_case(seed=4, use_grid=False),
             base_case(seed=5, has_array=False),
             base_case(seed=6, x=-2, y=6, grid_origin=0, grid_stride=0x4000_0000,
                       grid_base=wrap32(0x8000_0000 + 6 - 16)))
    cases[0]["words"][index_of(cases[0])] = 0xFFBE       # bit 6 set so clearing it shows
    cases[1]["words"][index_of(cases[1])] = 0xFFFF       # and its neighbour is not zero either
    cases[1]["words"][index_of(cases[1]) + 1] = 0x1234
    for case in cases:
        assert 0 <= index_of(case) < CELL_WORDS - 1, case   # keep every write inside the array
    return cases


def random_case(rng):
    """Subtile words of either sign; the grid's base is drawn so that the cell stays inside."""
    target = rng.randrange(CELL_WORDS - 1)
    x, y = rng.randrange(-64, 64), rng.randrange(-16, 16)
    origin = rng.randrange(-32, 8)
    stride = rng.choice((1, 2, 64, rng.getrandbits(32)))
    product = wrap32((x - origin) * stride)
    case = base_case(seed=rng.getrandbits(24), x=x, y=y, grid_origin=origin, grid_stride=stride,
                     grid_base=wrap32(product + y - target),
                     mask=rng.choice((0x40, 0xDEAD003F, rng.getrandbits(16), rng.getrandbits(32))),
                     words=[rng.getrandbits(16) for _ in range(CELL_WORDS)])
    roll = rng.random()
    if roll < 0.12:
        case["use_cell"] = False
    elif roll < 0.20:
        case["use_grid"] = False
    elif roll < 0.26:
        case["has_array"] = False
    elif roll < 0.32:
        case["room"] = 0
    if flow_of(case)["writes"]:
        word = index_of(case)
        case["words"][word] ^= rng.getrandbits(16)       # make the clear observable one way or another
    return case


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "array", "room", "cell_record", "grid_record", "below", "above",
                    "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe_key(case)} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def describe_key(case):
    """One line naming the case's own inputs."""
    flow = flow_of(case)
    return (f"x={signed(wrap32(case['x']))} y={signed(wrap32(case['y']))} mask={case['mask']:#x} "
            f"origin={signed(case['grid_origin'])} stride={signed(case['grid_stride'])} "
            f"base={signed(case['grid_base'])} stops at {flow['point']}/{flow['grid']}/"
            f"{flow['array']} and writes {flow['writes']}")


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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} coll_cell_clear "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()