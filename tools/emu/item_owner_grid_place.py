# SPDX-License-Identifier: GPL-3.0-or-later
"""Oracle for FUN_004C4990 (item_owner_grid_place), the S->C 0x9d action 0x13 handler.

    cd tools/emu && .venv/bin/python item_owner_grid_place.py --exe <game.exe> --mutation-check

# gaps-runs: 004c4990

Fastcall, one argument in ECX: the packet record (net-packets.md "0x9d item
owned by a unit"; the dispatcher FUN_0045ec70 sends action byte 0x13 here).
It parses the saved-item header of the record's +0xd bitstream through
FUN_0062e410, finds the owner by ([rec+9], [rec+8]) with client_unit_find
(FUN_00463990) and stops when there is none; then looks the item up by
([rec+4], type 4), applies the header to it (FUN_004c1910 plus FUN_00628280
with the byte at parsed +0x10) or builds it from the parsed header
(FUN_004c0ff0); inserts it into the owner's inventory ([owner+0x60], fatal
line 0xb34 when missing, FUN_0063b210 with 1). On a nonzero answer it checks
parsed +0xc against 8 (FUN_006287a0 is that AND); when zero it clears the
local player's cursor (client_player FUN_00463dd0, [player+0x60] fatal at
line 0xb3a, FUN_0063c180 then FUN_0063c1e0/FUN_00468070), runs the item
update apply (FUN_004c0d20 with 0) and finishes through FUN_004c2180 on the
item. The assert trio (FUN_00408090, FUN_00408a60, the exit at FUN_00681e09)
ends a run with the FatalStop marker instead of returning. Every callee is
hooked and answers from this script -- checked against game.exe only; the
real header parse, unit table and inventory stay out of scope. The header
buffer travels in EAX to FUN_004c0ff0 and is validated there against the
bytes written by FUN_0062e410; EBX is recorded as the packet record.
"""

import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

CLAIMS = (
    "owner_find_args_swapped",
    "item_lookup_type_wrong",
    "owner_absent_continues",
    "existing_ignored",
    "set_loc_args_swapped",
    "stamp_byte_wrong",
    "owner_inv_assert_skipped",
    "player_inv_assert_skipped",
    "stat_mask_wrong",
    "cursor_clear_inverted",
    "update_apply_dropped",
    "finalize_missing",
)

FUNC = 0x4C4990                 # fastcall ECX the record; plain ret, no return value claimed
NAME = "item_owner_grid_place"
PARSE = 0x62E410                # saved_item_header_60; nstack 4, writes the header to its output buffer
FIND = 0x463990                 # client_unit_find; fastcall ECX id, EDX type
CONSTRUCT = 0x4C0FF0            # builds an item from the parsed header; nstack 3
SET_LOC = 0x4C1910              # applies the header's placement words; nstack 4
STAMP = 0x628280                # stores the byte at parsed +0x10 on a type-4 unit; nstack 2
INSERT = 0x63B210               # puts an item into an inventory; nstack 3
STAT_CHECK = 0x6287A0           # returns its first argument AND the second (its whole body)
CLIENT_PLAYER = 0x463DD0        # no arguments: the client's own player
SET_CURSOR = 0x63C180           # inventory +0x20, item data +0x5c; nstack 2
CURSOR_GET = 0x63C1E0           # reads an inventory's cursor; nstack 1
UI_STORE = 0x468070             # keeps the value ECX holds in its globals; plain ret
UPDATE_APPLY = 0x4C0D20         # item_update_apply; nstack 1, EDI/ESI registers feed it
FINALIZE = 0x4C2180             # the tail on the item; fastcall ECX, plain ret
ASSERT_LINE = 0x408090          # assert_caller_address: takes the line, returns its own address
APP_ERROR = 0x408A60            # AppError("", ...) with the string at 0x6cc837
FATAL_EXIT = 0x681E09           # the exit; hooked to end the run with a marker

REC_LENGTH_FIELD = 0x2          # the total length byte; the bitstream starts at +0xd
REC_ITEM_ID_FIELD = 0x4         # the item unit id, looked up under type 4
REC_OWNER_TYPE_FIELD = 0x8      # the owner's unit type
REC_OWNER_ID_FIELD = 0x9        # the owner's id, an unaligned dword
REC_DATA_FIELD = 0xD            # where the saved-item bitstream starts
HEADER_SIZE = 0x12              # what this function reads back of the parsed header
W4_OFFSET = 0x4                 # the two placement words and one byte it passes on
W6_OFFSET = 0x6
B8_OFFSET = 0x8
DWORD_OFFSET = 0xC              # ANDed with 8: zero runs the cursor clear
BYTE10_OFFSET = 0x10            # the stamp byte handed to FUN_00628280
OWNER_INV_FIELD = 0x60          # the owner's inventory
PLAYER_INV_FIELD = 0x60         # the local player's inventory
ASSERT_OWNER_INVENTORY = 0XB34
ASSERT_PLAYER_INVENTORY = 0XB3A
STAT_MASK = 8                   # what FUN_006287a0 ANDs parsed +0xc with on this path
STR_EMPTY = 0x6CC837            # AppError's string, and the empty string elsewhere
ASSERT_RETURNS = 0xA55A0001     # what assert_caller_address answers here; never dereferenced


def base():
    """The stack top machine.call starts at; the plain ret lands back on it."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


class CaseFailure(Exception):
    pass


class FatalStop(Exception):
    """FUN_00681e09's exit: the run ended in the assert trio, not at a ret."""


class Case:
    """One run: the record's fields and every hooked helper's answers."""

    def __init__(self, length=0x1F, item_id=0x77, owner_type=6, owner_id=0x1234,
                 header=b"\0" * HEADER_SIZE, has_owner=True, has_existing=True,
                 has_constructed=True, insert_result=1, owner_inv=0xA001,
                 player_inv=0xB001, cursor_value=0xC001):
        self.length = length
        self.item_id = item_id
        self.owner_type = owner_type
        self.owner_id = owner_id
        self.header = bytes(header[:HEADER_SIZE].ljust(HEADER_SIZE, b"\0"))
        self.has_owner = has_owner          # what the owner find answers
        self.has_existing = has_existing    # whether the item lookup finds one
        self.has_constructed = has_constructed
        self.insert_result = insert_result  # what FUN_0063b210 answers
        self.owner_inv = owner_inv          # [owner+0x60]; zero takes the fatal at 0xb34
        self.player_inv = player_inv        # [player+0x60]; zero takes the fatal at 0xb3a
        self.cursor_value = cursor_value    # what FUN_0063c1e0 answers
        self.record = 0
        self.header_addr = 0
        self.owner = 0
        self.existing = 0
        self.constructed = 0
        self.player = 0

    def plant(self, machine):
        self.record = machine.alloc(0x40)
        machine.mu.mem_write(self.record, b"\0" * 0x40)
        machine.w32(self.record + REC_ITEM_ID_FIELD, self.item_id)
        machine.mu.mem_write(self.record + REC_OWNER_TYPE_FIELD, bytes([self.owner_type]))
        machine.w32(self.record + REC_OWNER_ID_FIELD, self.owner_id)
        machine.mu.mem_write(self.record + REC_LENGTH_FIELD, bytes([self.length]))
        if self.has_owner:
            self.owner = machine.alloc(0x80)
            machine.w32(self.owner + OWNER_INV_FIELD, self.owner_inv)
        if self.has_existing:
            self.existing = machine.alloc(0x80)
        if self.has_constructed:
            self.constructed = machine.alloc(0x80)
        self.player = machine.alloc(0x80)
        machine.w32(self.player + PLAYER_INV_FIELD, self.player_inv)


class Rig:
    """Every helper answers from the case; each call is recorded with its arguments."""

    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.find_calls = 0
        machine.hook(PARSE, self.on_parse, 4)
        machine.hook(FIND, self.on_find, 0)
        machine.hook(CONSTRUCT, self.on_construct, 3)
        machine.hook(SET_LOC, self.on_set_loc, 4)
        machine.hook(STAMP, self.on_stamp, 2)
        machine.hook(INSERT, self.on_insert, 3)
        machine.hook(STAT_CHECK, self.on_stat_check, 2)
        machine.hook(CLIENT_PLAYER, self.on_client_player, 0)
        machine.hook(SET_CURSOR, self.on_set_cursor, 2)
        machine.hook(CURSOR_GET, self.on_cursor_get, 1)
        machine.hook(UI_STORE, self.on_ui_store, 0)
        machine.hook(UPDATE_APPLY, self.on_update_apply, 1)
        machine.hook(FINALIZE, self.on_finalize, 0)
        machine.hook(ASSERT_LINE, self.on_assert_line, 0)
        machine.hook(APP_ERROR, self.on_app_error, 0)
        machine.hook(FATAL_EXIT, self.on_fatal, 1)

    def arm(self, case):
        self.case = case
        self.find_calls = 0

    @staticmethod
    def args(machine, count):
        return tuple(machine.arg(index) for index in range(count))

    def on_parse(self, machine):
        data, size, _zero, out = self.args(machine, 4)
        self.events.append(("parse_header", data, size))
        machine.mu.mem_write(out, self.case.header)
        self.case.header_addr = out & 0xFFFFFFFF
        return 0

    def on_find(self, machine):
        ident = machine.mu.reg_read(UC_X86_REG_ECX)
        kind = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("find", ident, kind))
        self.find_calls += 1
        if self.find_calls == 1:
            return self.case.owner if self.case.has_owner else 0
        return self.case.existing if self.case.has_existing else 0

    def on_construct(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        eax = machine.mu.reg_read(UC_X86_REG_EAX)
        ebx = machine.mu.reg_read(UC_X86_REG_EBX)
        if eax != self.case.header_addr or machine.read(eax, HEADER_SIZE) != self.case.header:
            raise CaseFailure(f"construct EAX {eax:#x} does not hold the parsed header")
        self.events.append(("construct", ecx, edx, ebx, *self.args(machine, 3)))
        return self.case.constructed if self.case.has_constructed else 0

    def on_set_loc(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        edx = machine.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("set_loc", ecx, edx, *self.args(machine, 4)))
        return 0

    def on_stamp(self, machine):
        self.events.append(("stamp", *self.args(machine, 2)))
        return 0

    def on_insert(self, machine):
        self.events.append(("insert", *self.args(machine, 3)))
        return self.case.insert_result

    def on_stat_check(self, machine):
        first, second = self.args(machine, 2)
        self.events.append(("stat_check", first, second))
        return (first & second) & 0xFFFFFFFF      # FUN_006287a0's whole body

    def on_client_player(self, machine):
        self.events.append(("client_player",))
        return self.case.player

    def on_set_cursor(self, machine):
        self.events.append(("set_cursor", *self.args(machine, 2)))
        return 0

    def on_cursor_get(self, machine):
        self.events.append(("cursor_get", *self.args(machine, 1)))
        return self.case.cursor_value

    def on_ui_store(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("ui_store", ecx))
        return 0

    def on_update_apply(self, machine):
        edi = machine.mu.reg_read(UC_X86_REG_EDI)
        esi = machine.mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("update_apply", edi, esi, *self.args(machine, 1)))
        return 0

    def on_finalize(self, machine):
        ecx = machine.mu.reg_read(UC_X86_REG_ECX)
        self.events.append(("finalize", ecx))
        return 0

    def on_assert_line(self, machine):
        self.events.append(("assert_line", *self.args(machine, 1)))
        return ASSERT_RETURNS

    def on_app_error(self, machine):
        self.events.append(("app_error", *self.args(machine, 2)))
        return 0

    def on_fatal(self, machine):
        self.events.append(("fatal", *self.args(machine, 1)))
        raise FatalStop


def plan(case, mutation=None):
    """The events game.exe's own code produces; one expectation bends per claim.

    Mirrors 0x4c4990..0x4c4a93: the owner find gates everything, its missing
    inventory and the local player's take the assert trio, parsed +0xc AND 8
    picks between the cursor clear and a straight run to the item update
    apply, and the tail runs on every path past the insert.
    """
    events = []
    word4 = struct.unpack_from("<H", case.header, W4_OFFSET)[0]
    word6 = struct.unpack_from("<H", case.header, W6_OFFSET)[0]
    byte8 = case.header[B8_OFFSET]
    dword = struct.unpack_from("<I", case.header, DWORD_OFFSET)[0]
    byte10 = case.header[BYTE10_OFFSET]

    events.append(("parse_header", case.record + REC_DATA_FIELD,
                   (case.length - REC_DATA_FIELD) & 0xFF))

    find_id, find_type = case.owner_id, case.owner_type
    if mutation == "owner_find_args_swapped":
        find_id, find_type = find_type, find_id
    events.append(("find", find_id, find_type))
    if not case.has_owner and mutation != "owner_absent_continues":
        return events, {"fatal": None}

    lookup_type = 0 if mutation == "item_lookup_type_wrong" else 4
    events.append(("find", case.item_id, lookup_type))
    existing = case.existing if (case.has_existing and mutation != "existing_ignored") else 0

    if existing == 0:                                # no such unit yet: build it from the header
        events.append(("construct", case.item_id, 4, case.record, 0, 0, 0))
        item = case.constructed if case.has_constructed else 0
    else:                                            # or re-place the one that exists
        item = existing
        first, second = word4, word6
        if mutation == "set_loc_args_swapped":
            first, second = second, first
        events.append(("set_loc", item, 0, first, second, byte8, 0))
        stamp_byte = byte8 if mutation == "stamp_byte_wrong" else byte10
        events.append(("stamp", item, stamp_byte))

    owner_inv = case.owner_inv
    assert_owner = owner_inv == 0 and mutation != "owner_inv_assert_skipped"
    if assert_owner:
        events.extend([("assert_line", ASSERT_OWNER_INVENTORY),
                       ("app_error", STR_EMPTY, ASSERT_RETURNS), ("fatal", 0xFFFFFFFF)])
        return events, {"fatal": ASSERT_OWNER_INVENTORY}
    events.append(("insert", owner_inv, item, 1))

    if case.insert_result != 0:
        mask = 4 if mutation == "stat_mask_wrong" else STAT_MASK
        runs = ((dword & mask) == 0)
        if mutation == "cursor_clear_inverted":
            runs = not runs
        events.append(("stat_check", dword, STAT_MASK))
        if runs:                                     # clear the local player's cursor first
            events.append(("client_player",))
            assert_player = case.player_inv == 0 and mutation != "player_inv_assert_skipped"
            if assert_player:
                events.extend([("assert_line", ASSERT_PLAYER_INVENTORY),
                               ("app_error", STR_EMPTY, ASSERT_RETURNS), ("fatal", 0xFFFFFFFF)])
                return events, {"fatal": ASSERT_PLAYER_INVENTORY}
            events.append(("set_cursor", case.player_inv, 0))
            events.append(("cursor_get", case.player_inv))
            events.append(("ui_store", case.cursor_value))
        owner_pointer = case.owner if case.has_owner else 0
        if mutation != "update_apply_dropped":
            events.append(("update_apply", owner_pointer, item, 0))

    if mutation != "finalize_missing":
        events.append(("finalize", item))
    return events, {"fatal": None}


def show(events):
    def word(value):
        if isinstance(value, str):
            return value
        return f"{value & 0xFFFFFFFF:#x}"
    return "[" + ", ".join("(" + ", ".join(word(item) for item in event) + ")"
                           for event in events) + "]"


def verify(machine, rig, case, claim=None):
    """One real run against the model, or against a bent model when claimed."""
    rig.events.clear()
    case.plant(machine)
    rig.arm(case)
    want_events, want_end = plan(case, claim)
    stopped = False
    try:
        machine.call(FUNC, ecx=case.record, limit=400000)
    except FatalStop:
        stopped = True
    diffs = []
    if stopped != (want_end["fatal"] is not None):
        want = ("line %x" % want_end["fatal"]) if want_end["fatal"] else "a plain return"
        diffs.append(f"the run ended {'in the assert trio' if stopped else 'normally'}, "
                     f"the model wants {want}")
    if rig.events != want_events:
        diffs.append(f"the calls were {show(rig.events)}, the model wants {show(want_events)}")
    if not stopped:
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            diffs.append(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != base():
            diffs.append(f"ESP left at {esp:#x}, the model wants {base():#x}")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def fixed_cases():
    """The cases that pin each part of the reading."""
    header = bytearray(HEADER_SIZE)
    struct.pack_into("<H", header, W4_OFFSET, 0x0102)
    struct.pack_into("<H", header, W6_OFFSET, 0x0304)
    header[B8_OFFSET] = 0xAA
    struct.pack_into("<I", header, DWORD_OFFSET, 0)
    header[BYTE10_OFFSET] = 0xBB
    plain = bytes(header)

    skip_header = bytearray(plain)
    struct.pack_into("<I", skip_header, DWORD_OFFSET, 9)      # AND 8 nonzero: no cursor clear

    return [
        Case(header=plain),                                   # a full placement, cursor cleared
        Case(has_owner=False),                                # no owner: the record stops here
        Case(has_existing=False),                             # nothing found yet: it is built
        Case(owner_inv=0, header=plain),                      # the owner's inventory is gone
        Case(header=skip_header),                             # parsed +0xc says skip the cursor
        Case(player_inv=0, header=plain),                     # the local player's is gone
        Case(insert_result=0),                                # the insert failed: tail only
    ]


def random_cases(rng, count):
    """Record fields and helper answers of their own."""
    cases = []
    for _ in range(count):
        header = bytearray(rng.getrandbits(8) for _ in range(HEADER_SIZE))
        struct.pack_into("<I", header, DWORD_OFFSET, rng.getrandbits(16))
        cases.append(Case(length=0xD + HEADER_SIZE, item_id=rng.getrandbits(24),
                          owner_type=rng.randrange(7), owner_id=rng.getrandbits(24),
                          header=bytes(header), has_owner=rng.randrange(4) != 0,
                          has_existing=rng.randrange(2) == 1, has_constructed=rng.randrange(8) != 0,
                          insert_result=rng.randrange(2),
                          player_inv=rng.choice((0, 0xB001, 0xB002)),
                          cursor_value=rng.getrandbits(24)))
    return cases[:count]


def describe(case):
    """One line naming the case, for a failure message."""
    owner = "an owner" if case.has_owner else "no owner"
    existing = "found" if case.has_existing else "not found"
    return (f"item {case.item_id:#x}, {owner} ({case.owner_type}/{case.owner_id:#x}), "
            f"item {existing}, insert {case.insert_result}, player inv {case.player_inv:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    cases = fixed_cases()
    cases += random_cases(random.Random(args.seed), max(0, args.count - len(cases)))
    for index, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except (CaseFailure, RuntimeError) as exc:
            raise SystemExit(f"case {index} failed: {describe(case)}: {exc}") from None
        if args.count <= 20:
            print(f"case {index} ok")
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = None
            for index, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except (CaseFailure, RuntimeError) as exc:
                    caught = f"case {index}: {exc}"
                    break
            if caught is None:
                raise SystemExit(f"UNCATCHED FUN_{FUNC:08x}.{claim}")
            print(f"caught FUN_{FUNC:08x}.{claim} — {caught}"[:190])
        print("mutants ok")


if __name__ == "__main__":
    main()