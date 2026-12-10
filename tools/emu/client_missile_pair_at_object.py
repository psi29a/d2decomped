# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0046b4a0 on game.exe 1.14d, against a model from its disassembly.

Run: cd tools/emu && .venv/bin/python client_missile_pair_at_object.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0046b4a0

`FUN_0046b4a0` (`0x46b4a0..0x46b519`, 121 bytes, 41 instructions, read
2026-12-08) takes nothing in: no stack word is read and `EAX` is not, and the
frame is `PUSH EBP` / `MOV EBP,ESP` with one local at `[ebp-4]` (the bytes from
`DumpBytes 0x46b4a0 0x46b519`, 2026-12-08):

    PUSH EBP                       ; 55
    MOV EBP,ESP                    ; 8b ec
    PUSH ECX                       ; 51          the slot [ebp-4] is reserved here
    CALL 0x00463dd0                ; e8 27 89 ff ff  client_player, a plain RET
    TEST EAX,EAX                   ; 85 c0
    MOV dword ptr [EBP-0x4],EAX    ; 89 45 fc     the client player, over ECX
    JZ 0x0046b515                  ; 74 65        no client player: leave
    PUSH EAX                       ; 50
    CALL 0x00620bb0                ; e8 fa 56 1b 00  the player's room, RET 0x4
    TEST EAX,EAX                   ; 85 c0
    JZ 0x0046b515                  ; 74 5b        no room: leave
    PUSH ESI                       ; 56
    PUSH 0x20e                     ; 68 0e 02 00 00  the class asked for
    PUSH 0x1                       ; 6a 01        the type asked for
    PUSH EAX                       ; 50           the room
    CALL 0x0065a620                ; e8 58 f1 1e 00  RET 0xc, the room's near list
    MOV ESI,EAX                    ; 8b f0        the entry found
    TEST ESI,ESI                   ; 85 f6
    JZ 0x0046b514                  ; 74 46        nothing found: leave
    PUSH EBX                       ; 53
    PUSH EDI                       ; 57
    MOV ECX,ESI                    ; 8b ce
    CALL 0x0045adf0                ; e8 19 f9 fe ff  the entry's x, a plain RET
    MOV ECX,ESI                    ; 8b ce
    MOV EDI,EAX                    ; 8b f8        EDI takes x
    CALL 0x0045ae20                ; e8 40 f9 fe ff  the entry's y, a plain RET
    MOV ECX,[EBP-0x4]              ; 8b 4d fc     the client player again
    PUSH 0x1                       ; 6a 01        level
    PUSH 0x0                       ; 6a 00        skill
    MOV EBX,EAX                    ; 8b d8        EBX takes y
    PUSH EBX                       ; 53
    PUSH EDI                       ; 57
    MOV EDX,0x25e                  ; ba 5e 02 00 00
    CALL 0x004cdb40                ; e8 4b 26 06 00  the missile maker, RET 0x10
    MOV ECX,[EBP-0x4]              ; 8b 4d fc
    PUSH 0x1; PUSH 0x0; PUSH EBX; PUSH EDI       the same four words again
    MOV EDX,0x25b                  ; ba 5b 02 00 00
    CALL 0x004cdb40                ; e8 38 26 06 00  the maker again
    OR dword ptr [ESI+0xc8],0x40000 ; 81 8e c8 00 00 00 00 00 04 00
    POP EDI; POP EBX               ; 5f 5b
    POP ESI                        ; 5e           the JZ at 0x46b4cc lands here
    MOV ESP,EBP                    ; 8b e5
    POP EBP                        ; 5d
    RET                            ; c3           nothing cleaned here

The six callees. `0x463dd0` is `client_player` (names.tsv: `MOV EAX,[0x7a6a70]`
on a plain `RET`). `0x620bb0` is `unit_roomtype` (names.tsv: the player's room,
one stack word, `ret 0x4`, a null player asserts on line 0x896). `0x65a620`
(`FUN_0065a620`, three stack words, `ret 0xc`) walks the room's near list for the
type it reads at its `[ebp+0xc]` and the class at its `[ebp+0x10]`, the reading
missiles.md gives for `FUN_0065a620(FUN_00620bb0(unit), 2, class)`.
`0x45adf0` and `0x45ae20` (`FUN_0045adf0` / `FUN_0045ae20`) take `ECX` a unit and
return on a plain `RET`: the types 2, 4 and 5 read the block at `+0x2c` (the
words `+0xc` and `+0x10`), any other type reads that block through `path_get_x`
(`0x6488c0`) and `path_get_y` (`0x648900`), 0 for a null block. `0x4cdb40`
(`FUN_004cdb40`) is the missile maker (missiles.md: `ECX` a unit, `EDX` the
missile id, four stack words it pops, `ret 0x10`). The four last have no
names.tsv row and are cited by address.

So the reading: the client player, its room, the room's near-list entry of type 1
and class `0x20e`, that entry's two position words through the two getters, and
then the same maker twice at that spot for the client player, with the id `0x25e`
and the id `0x25b`, skill 0 and level 1, followed by bit 18 (`0x40000`) set in the
dword at `+0xc8` of the entry found. A null player, a null room or no entry ends
the function before the two maker calls and the `OR`, and `EAX` then still holds
the zero answer the failing call gave; on the far path `EAX` holds the second
maker's answer. `ECX` is pushed once, at the frame's first instruction, into the
slot the client player is stored over. `EBX`, `ESI`, `EDI` and `EBP` come back
from the `POP`s as they went in, and the plain `RET` leaves the entry ESP + 4.

`XrefsTo 0x46b4a0` (2026-12-08) lists no reference to it.

The observables of one case: the hook events in order (the callee's name, the ESP
it is entered at against the entry ESP, the return address it reads from the
stack, `ECX`, `EDX` and the stack words it is entered with), `EAX`, `EBX`,
`ESI`, `EDI`, `EBP`, the ESP the `RET` leaves, `EIP == emu.RET_MAGIC`, the `0x40`
bytes from the entry ESP - 0x30 (the pushed words, the saved registers, the
return sites and the argument words of the path taken), a `0x20`-byte band under
that frame, the block of the entry found (`0x200` bytes, the dword at its
`+0xc8` with bit 18 set on the far path), and three blocks nothing may write:
the client player's, the room's and a heap block. The six callees answer one
fresh word of the case each and the two maker calls answer two that differ, the
second hook picking its word by the id it reads in `EDX`, so the model has to
give back the second one. The three pointers are the block bases plus the case's
own offsets, and the flag starts on 0, on `0x40000` and on words with bit 18
clear and other bits set, so a dropped `OR`, an assign instead of an `OR` and a
write at another offset each differ.

The fixed cases put each of the three answers on 0 (the three short paths), then
the far path with the offsets at 0 and at their ends, with `x` and `y` distinct
and equal, with the two maker answers distinct and with the second one 0, and
with the flag at 0, `0x3ffff`, `0x40000` and `0xffffffff`. The random cases take
the three pointers found four times out of five and one of them null a time in
six, and draw the flag with bit 18 clear four times in five, which puts the
missile path first.

`--mutation-check` runs the function and plants one defect at a time in the
model: the three null tests (`player_test_inverted`, `room_test_inverted`,
`object_test_inverted`), the calls (`player_call_missing`, `room_call_missing`,
`near_call_missing`, `pos_x_call_missing`, `pos_y_call_missing`,
`missile_first_missing`, `missile_second_missing`), the arguments and registers
the hooks see (`room_arg_is_zero`, `near_type_and_class_swapped`,
`near_site_is_pos_site`, `missile_ids_swapped`, `missile_words_swapped`,
`missile_skill_level_swapped`, `missile_ecx_is_entry`, `pos_ecx_is_player`), the
answer (`return_is_zero`, `return_is_first_missile`), the registers and the ESP
(`ebx_not_kept`, `esi_not_kept`, `edi_not_kept`, `ebp_not_restored`,
`esp_off_by_four`), the frame (`local_slot_not_written`, `local_slot_is_ecx`,
`saved_frame_not_written`, `esi_save_missing`, `call_site_missing`,
`argument_word_missing`, `skill_word_is_one`, `level_word_is_zero`), the flag
(`flag_or_dropped`, `flag_or_is_assign`, `flag_bit_is_0x20000`,
`flag_offset_is_0xc4`, `flag_at_block_start`) and the four blocks nothing may
write (`heap_written`, `player_block_written`, `room_block_written`,
`band_written`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x46B4A0
NAME = "client_missile_pair_at_object_20e"
STOCK = bytes.fromhex(
    "558bec51e82789ffff85c08945fc746550e8fa561b0085c0"
    "745b56680e0200006a0150e858f11e008bf085f674465357"
    "8bcee819f9feff8bce8bf8e840f9feff8b4dfc6a016a008b"
    "d85357ba5e020000e84b2606008b4dfc6a016a005357ba5b"
    "020000e838260600818ec8000000000004005f5b5e8be55d"
    "c3")
CLIENT_PLAYER = 0x463DD0         # client_player: a plain RET, no stack word
ROOM_OF = 0x620BB0               # unit_roomtype: the room, RET 0x4
NEAR_FIND = 0x65A620             # FUN_0065a620: the room's near list, RET 0xc
POS_X = 0x45ADF0                 # FUN_0045adf0: the x word, a plain RET
POS_Y = 0x45AE20                 # FUN_0045ae20: the y word, a plain RET
MAKER = 0x4CDB40                 # FUN_004cdb40: ECX a unit, EDX an id, RET 0x10
SITE_PLAYER, SITE_ROOM, SITE_NEAR = FUNC + 0x09, FUNC + 0x16, FUNC + 0x28
SITE_POS_X, SITE_POS_Y = FUNC + 0x37, FUNC + 0x40
SITE_MISSILE_1, SITE_MISSILE_2 = FUNC + 0x55, FUNC + 0x68
TYPE_NEAR, CLASS_NEAR = 1, 0x20E
ID_FIRST, ID_SECOND = 0x25E, 0x25B
SKILL, LEVEL = 0, 1
FLAG, FLAG_OFFSET = 0x40000, 0xC8
OBJECT_OFF_MAX = 0x100          # the entry's offset in its block, +0xc8 inside
PLAYER_BYTES, ROOM_BYTES, OBJECT_BYTES, HEAP_BYTES = 0x40, 0x40, 0x200, 0x40
PLAYER_AT = emu.HEAP             # the four blocks the Rig plants, in this order
ROOM_AT = PLAYER_AT + PLAYER_BYTES
OBJECT_AT = ROOM_AT + ROOM_BYTES
HEAP_AT = OBJECT_AT + OBJECT_BYTES
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.call starts
ENTRY_ESP = SP_INIT - 4           # emu.call pushes RET_MAGIC and no argument
ESP_AFTER_RET = ENTRY_ESP + 4     # the plain RET over that return word
FRAME_LOW = ENTRY_ESP - 0x30      # the deepest word is a maker call's site, -0x28
FRAME, BELOW = 0x40, 0x20
BELOW_LOW = FRAME_LOW - BELOW
# the slots of the far path, from FRAME_LOW: the maker's return site, its four
# words, then the three saved registers, the local, the saved EBP and the return
OFF_SITE_LAST, OFF_ARG_X, OFF_ARG_Y = 0x08, 0x0C, 0x10
OFF_SKILL, OFF_LEVEL = 0x14, 0x18
OFF_EDI, OFF_EBX, OFF_ESI = 0x1C, 0x20, 0x24
OFF_LOCAL, OFF_EBP, OFF_RET = 0x28, 0x2C, 0x30
ESP_PLAYER, ESP_ROOM, ESP_NEAR, ESP_POS, ESP_MISSILE = -12, -16, -28, -24, -40


FIELDS = ("player", "room", "entry", "flag0", "x", "y", "first", "second",
          "edx_in", "ebx_in", "esi_in", "edi_in", "ebp_in", "ecx_in", "seed")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def fields(case):
    """One case by name; the order of the tuple is written here once."""
    return dict(zip(FIELDS, case, strict=True))


def fixed_cases():
    """(player, room, entry, flag0, x, y, first, second, edx, ebx, esi, edi, ebp,
    ecx, seed): the three short paths with the other two answers found, then the
    far path with the offsets at 0 and at their ends, the two position words
    distinct and equal, the two maker answers distinct and the second one 0, and
    the flag at 0, 0x3ffff, 0x40000 and 0xffffffff."""
    rows = (
        (0, ROOM_AT + 0x20, OBJECT_AT + 0x40, 0x12345678, 0x1111, 0x2222,
         0x33333333, 0x44444444),                  # no client player
        (PLAYER_AT + 0x08, 0, OBJECT_AT + 0x40, 0x00000000, 0x1111, 0x2222,
         0x33333333, 0x44444444),                  # no room
        (PLAYER_AT + 0x10, ROOM_AT + 0x28, 0, 0x0003FFFF, 0x1111, 0x2222,
         0x33333333, 0x44444444),                  # nothing found
        (PLAYER_AT, ROOM_AT, OBJECT_AT, 0x00000000, 0x00000000, 0x00000001,
         0x00000002, 0x00000003),                  # the offsets at 0
        (PLAYER_AT + 0x3C, ROOM_AT + 0x3C, OBJECT_AT + 0x100, 0x0003FFFF,
         0x7FFFFFFF, 0x80000000, 0x01010101, 0x80000000),   # the offsets at their end
        (PLAYER_AT + 0x04, ROOM_AT + 0x04, OBJECT_AT + 0x08, 0x00040000,
         0x00001234, 0x00001234, 0x00005678, 0x00009ABC),   # x equal to y
        (PLAYER_AT + 0x0C, ROOM_AT + 0x14, OBJECT_AT + 0x7C, 0xFFFFFFFF,
         0x11111111, 0x22222222, 0x33333333, 0x00000000),   # the second answer 0
        (PLAYER_AT + 0x38, ROOM_AT + 0x30, OBJECT_AT + 0xFC, 0x0000AAAA,
         0xFFFFFFFF, 0x00000000, 0x7FFFFFFF, 0x00000001),
    )
    return [(player, room, entry, flag0, x, y, first, second, 0x5A5A0000 + index,
             0x0B000000 + index, 0x0C000000 + index, 0x0D000000 + index,
             0x0E000000 + index, 0x0F000000 + index, index)
            for index, (player, room, entry, flag0, x, y, first, second)
            in enumerate(rows)]


def random_case(rng):
    """One half of the time none of the three pointers is null, and one of them
    is null a time in six, so the three short paths are reached too; the flag
    starts with bit 18 clear eleven times in twelve, so the OR shows."""
    null = rng.randrange(6)
    player = 0 if null == 0 else PLAYER_AT + 4 * rng.randrange(PLAYER_BYTES // 4)
    room = 0 if null == 1 else ROOM_AT + 4 * rng.randrange(ROOM_BYTES // 4)
    entry = 0 if null == 2 else OBJECT_AT + 4 * rng.randrange(OBJECT_OFF_MAX // 4)
    flag0 = (rng.choice((0x00000000, FLAG, MASK)) if rng.getrandbits(3) == 0
             else rng.getrandbits(32) & ~FLAG)
    x, y = rng.getrandbits(32), rng.getrandbits(32)
    if x == y:
        y = (y + 1) & MASK
    return (player, room, entry, flag0, x, y, rng.getrandbits(32),
            rng.getrandbits(31) + 1, rng.getrandbits(32), rng.getrandbits(31) + 1,
            rng.getrandbits(31) + 1, rng.getrandbits(31) + 1,
            rng.getrandbits(31) + 1, rng.getrandbits(31) + 1,
            rng.getrandbits(8))


class Rig:
    """One emulator with the six callees hooked and four blocks planted; each case
    refills them and answers the callees with the case's own words."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} is not the {len(STOCK)} bytes "
                             "the oracle rebuilds")
        self.player = machine.alloc(PLAYER_BYTES, zero=False)
        self.room = machine.alloc(ROOM_BYTES, zero=False)
        self.object = machine.alloc(OBJECT_BYTES, zero=False)
        self.heap = machine.alloc(HEAP_BYTES, zero=False)
        if (self.player, self.room, self.object, self.heap) != (
                PLAYER_AT, ROOM_AT, OBJECT_AT, HEAP_AT):
            raise SystemExit("the planted blocks are not where the model claims")
        self.events = ()
        self.answers = ()
        machine.hook(CLIENT_PLAYER, self.on_player, 0)     # a plain RET
        machine.hook(ROOM_OF, self.on_room, 1)              # RET 0x4
        machine.hook(NEAR_FIND, self.on_near, 3)            # RET 0xc
        machine.hook(POS_X, self.on_pos_x, 0)               # a plain RET
        machine.hook(POS_Y, self.on_pos_y, 0)               # a plain RET
        machine.hook(MAKER, self.on_missile, 4)             # RET 0x10

    def _enter(self, e, name, args):
        """One event: the callee's name, the ESP it is entered at against the entry
        ESP, the return address it reads from the stack, ECX, EDX, and the stack
        words it is entered with."""
        mu = e.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += ((name, esp - ENTRY_ESP, e.r32(esp),
                         mu.reg_read(UC_X86_REG_ECX),
                         mu.reg_read(UC_X86_REG_EDX)) + args,)

    def on_player(self, e):
        self._enter(e, "player", ())
        return self.answers[0]

    def on_room(self, e):
        self._enter(e, "room", (e.arg(0),))
        return self.answers[1]

    def on_near(self, e):
        self._enter(e, "near", (e.arg(0), e.arg(1), e.arg(2)))
        return self.answers[2]

    def on_pos_x(self, e):
        self._enter(e, "pos_x", ())
        return self.answers[3]

    def on_pos_y(self, e):
        self._enter(e, "pos_y", ())
        return self.answers[4]

    def on_missile(self, e):
        """0x4cdb40: the word of the case this id asks for, so the two calls
        answer two distinct words and the second one is the model's EAX."""
        self._enter(e, "missile", (e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return self.answers[5 if self.events[-1][4] == ID_FIRST else 6]

    def run(self, case):
        """(player, room, entry, flag0, x, y, first, second, edx, ebx, esi, edi,
        ebp, ecx, seed): plant the four blocks and the frame, call the function
        with the case's registers and no stack word, and return what it left."""
        (player, room, entry, flag0, x, y, first, second, edx_in, ebx_in, esi_in,
         edi_in, ebp_in, ecx_in, seed) = case
        machine = self.machine
        mu = machine.mu
        self.answers = (player, room, entry, x, y, first, second)
        self.events = ()
        machine.mu.mem_write(self.player, pattern(PLAYER_BYTES, seed & 0x7F))
        machine.mu.mem_write(self.room, pattern(ROOM_BYTES, (seed + 1) & 0x7F))
        machine.mu.mem_write(self.object, object_plant(case))
        machine.mu.mem_write(self.heap, pattern(HEAP_BYTES, (seed + 2) & 0x7F))
        machine.mu.mem_write(FRAME_LOW, pattern(FRAME, (seed + 3) & 0x7F))
        machine.mu.mem_write(BELOW_LOW, pattern(BELOW, (seed + 4) & 0x7F))
        machine.call(FUNC, ecx=ecx_in, edx=edx_in,
                     regs={"ebx": ebx_in, "esi": esi_in, "edi": edi_in,
                           "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(FRAME_LOW, FRAME)),
            "band": bytes(machine.read(BELOW_LOW, BELOW)),
            "object": bytes(machine.read(self.object, OBJECT_BYTES)),
            "player": bytes(machine.read(self.player, PLAYER_BYTES)),
            "room": bytes(machine.read(self.room, ROOM_BYTES)),
            "heap": bytes(machine.read(self.heap, HEAP_BYTES)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def object_plant(case):
    """The block of the entry found as the case plants it: the pattern with the
    flag word at the entry's +0xc8."""
    case = fields(case)
    data = bytearray(pattern(OBJECT_BYTES, case["seed"] & 0x7F))
    if case["entry"]:
        at = case["entry"] - OBJECT_AT + FLAG_OFFSET
        data[at:at + 4] = dword(case["flag0"])
    return bytes(data)


def calls(case, mutation=None):
    """The events the disassembly predicts, from the case's words only: the client
    player, then the room when there is one, then the near-list entry, then the
    two position reads and the two maker calls."""
    case = fields(case)
    player, room, entry = case["player"], case["room"], case["entry"]
    if not player or mutation == "player_test_inverted":
        path = "player"
    elif not room or mutation == "room_test_inverted":
        path = "room"
    elif not entry or mutation == "object_test_inverted":
        path = "object"
    else:
        path = "missiles"
    events = [("player", ESP_PLAYER, SITE_PLAYER, case["ecx_in"], case["edx_in"])]
    if path != "player":
        events.append(("room", ESP_ROOM, SITE_ROOM, case["ecx_in"], case["edx_in"],
                       player))
    if path in ("object", "missiles"):
        events.append(("near", ESP_NEAR, SITE_NEAR, case["ecx_in"], case["edx_in"],
                       room, TYPE_NEAR, CLASS_NEAR))
    if path == "missiles":
        events.append(("pos_x", ESP_POS, SITE_POS_X, entry, case["edx_in"]))
        events.append(("pos_y", ESP_POS, SITE_POS_Y, entry, case["edx_in"]))
        for site, ident in ((SITE_MISSILE_1, ID_FIRST), (SITE_MISSILE_2, ID_SECOND)):
            events.append(("missile", ESP_MISSILE, site, player, ident, case["x"],
                           case["y"], SKILL, LEVEL))
    return events


def edit(events, case, mutation):
    """The planted defects that change what the model expects the hooks to
    record."""
    case = fields(case)
    player, entry = case["player"], case["entry"]
    rows = [list(event) for event in events]
    makers = [row for row in rows if row[0] == "missile"]
    if mutation == "room_arg_is_zero" and len(rows) > 1:
        rows[1][5] = 0                                   # bug: no argument
    elif mutation == "near_type_and_class_swapped" and len(rows) > 2:
        rows[2][6], rows[2][7] = rows[2][7], rows[2][6]   # bug: swapped
    elif mutation == "near_site_is_pos_site" and len(rows) > 2:
        rows[2][2] = SITE_POS_X                           # bug: another site
    elif mutation == "missile_ids_swapped" and len(makers) > 1:
        makers[0][4], makers[1][4] = makers[1][4], makers[0][4]
    elif mutation == "missile_words_swapped":
        for row in makers:
            row[5], row[6] = row[6], row[5]               # bug: y and x swapped
    elif mutation == "missile_skill_level_swapped":
        for row in makers:
            row[7], row[8] = row[8], row[7]
    elif mutation == "missile_ecx_is_entry":
        for row in makers:
            row[3] = entry                                # bug: the wrong unit
    elif mutation == "pos_ecx_is_player":
        for row in rows:
            if row[0] in ("pos_x", "pos_y"):
                row[3] = player                           # bug: the wrong unit
    dropped = {"player_call_missing": ("player", 1),
               "room_call_missing": ("room", 1),
               "near_call_missing": ("near", 1),
               "pos_x_call_missing": ("pos_x", 1),
               "pos_y_call_missing": ("pos_y", 1),
               "missile_first_missing": ("missile", 1),
               "missile_second_missing": ("missile", 2)}
    if mutation in dropped:
        name, which = dropped[mutation]
        seen = 0
        kept = []
        for row in rows:
            if row[0] == name:
                seen += 1
                if seen == which:
                    continue
            kept.append(row)
        rows = kept
    return tuple(tuple(row) for row in rows)


def frame_image(case, mutation=None):
    """The stack region as the call should leave it, from the case's words and the
    path the three null tests take: the pattern with the pushed words, the saved
    registers, the return sites and the argument words of that path."""
    case = fields(case)
    player, room, entry = case["player"], case["room"], case["entry"]
    data = bytearray(pattern(FRAME, (case["seed"] + 3) & 0x7F))
    writes = [(OFF_RET, emu.RET_MAGIC), (OFF_EBP, case["ebp_in"]),
              (OFF_LOCAL, player)]
    if not player:
        # the client player call only: its return site is the lowest word left
        writes.append((OFF_ESI, SITE_PLAYER))
    elif not room:
        # the pushed player, then the room call's return site
        writes += [(OFF_ESI, player), (OFF_EBX, SITE_ROOM)]
    elif not entry:
        # the near call's four pushes (ESI, the class, the type, the room) with
        # its return site below them, the ESI push over the pushed player
        writes += [(OFF_ESI, case["esi_in"]), (OFF_EBX, CLASS_NEAR),
                   (OFF_EDI, LEVEL), (OFF_LEVEL, room), (OFF_SKILL, SITE_NEAR)]
    else:
        # the three saved registers, then the skill and level and the entry's two
        # position words of the second maker call, its return site at the bottom
        writes += [(OFF_ESI, case["esi_in"]), (OFF_EBX, case["ebx_in"]),
                   (OFF_EDI, case["edi_in"]), (OFF_LEVEL, LEVEL),
                   (OFF_SKILL, SKILL), (OFF_ARG_Y, case["y"]),
                   (OFF_ARG_X, case["x"]), (OFF_SITE_LAST, SITE_MISSILE_2)]
    if mutation == "local_slot_not_written":
        writes = [w for w in writes if w[0] != OFF_LOCAL]
    elif mutation == "local_slot_is_ecx":
        writes = [(OFF_LOCAL, case["ecx_in"]) if w[0] == OFF_LOCAL else w
                  for w in writes]
    elif mutation == "saved_frame_not_written":
        writes = [w for w in writes if w[0] != OFF_EBP]
    elif mutation == "esi_save_missing":
        writes = [w for w in writes if w[0] != OFF_ESI]
    elif mutation == "call_site_missing":
        writes = [w for w in writes if w[0] != OFF_SITE_LAST]
    elif mutation == "argument_word_missing":
        writes = [w for w in writes if w[0] != OFF_ARG_Y]
    elif mutation == "skill_word_is_one":
        writes = [(OFF_SKILL, LEVEL) if w[0] == OFF_SKILL else w for w in writes]
    elif mutation == "level_word_is_zero":
        writes = [(OFF_LEVEL, SKILL) if w[0] == OFF_LEVEL else w for w in writes]
    for offset, value in writes:
        data[offset:offset + 4] = dword(value)
    return bytes(data)


def object_image(case, mutation=None):
    """The block of the entry found as the call should leave it: the planted bytes
    with bit 18 set in the dword at the entry's +0xc8 on the path that reaches
    the OR."""
    named = fields(case)
    player, room = named["player"], named["room"]
    entry, flag0 = named["entry"], named["flag0"]
    data = bytearray(object_plant(case))
    at = entry - OBJECT_AT + FLAG_OFFSET
    if not (player and room and entry):
        return bytes(data)
    if mutation == "flag_or_dropped":
        return bytes(data)                               # bug: the OR left out
    elif mutation == "flag_or_is_assign":
        data[at:at + 4] = dword(FLAG)                     # bug: an assign
    elif mutation == "flag_bit_is_0x20000":
        data[at:at + 4] = dword(flag0 | 0x20000)          # bug: another bit
    elif mutation == "flag_offset_is_0xc4":
        data[at - 4:at] = dword(flag0 | FLAG)             # bug: another offset
    elif mutation == "flag_at_block_start":
        data[FLAG_OFFSET:FLAG_OFFSET + 4] = dword(flag0 | FLAG)   # bug: no offset
    else:
        data[at:at + 4] = dword(flag0 | FLAG)
    return bytes(data)


def wrote(image, offset):
    """A mutant that writes a block nothing may touch: one word changed."""
    return image[:offset] + dword(0xDEADBEEF) + image[offset + 4:]


def plan(case, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's words only, before any call runs."""
    named = fields(case)
    player, room, entry = named["player"], named["room"], named["entry"]
    x, y, first, second = named["x"], named["y"], named["first"], named["second"]
    seed = named["seed"]
    events = edit(calls(case, mutation), case, mutation)
    if not player:
        eax = player                     # the zero answer the call gave back
    elif not room:
        eax = room
    elif not entry:
        eax = entry
    else:
        eax = second                     # the second maker call's answer
    if mutation == "return_is_zero":
        eax = 0                                              # bug: a returned 0
    elif mutation == "return_is_first_missile":
        eax = first                                          # bug: the wrong call
    ebx = y if mutation == "ebx_not_kept" else named["ebx_in"]
    esi = entry if mutation == "esi_not_kept" else named["esi_in"]
    edi = x if mutation == "edi_not_kept" else named["edi_in"]
    ebp = (ENTRY_ESP - 4 if mutation == "ebp_not_restored"
           else named["ebp_in"])
    heap = pattern(HEAP_BYTES, (seed + 2) & 0x7F)
    player_block = pattern(PLAYER_BYTES, seed & 0x7F)
    room_block = pattern(ROOM_BYTES, (seed + 1) & 0x7F)
    band = pattern(BELOW, (seed + 4) & 0x7F)
    if mutation == "heap_written":
        heap = wrote(heap, 0x10)
    elif mutation == "player_block_written":
        player_block = wrote(player_block, 8)
    elif mutation == "room_block_written":
        room_block = wrote(room_block, 0x18)
    elif mutation == "band_written":
        band = wrote(band, 0x10)
    return {
        "events": events,
        "frame": frame_image(case, mutation),
        "band": band,
        "object": object_image(case, mutation),
        "player": player_block,
        "room": room_block,
        "heap": heap,
        "eax": eax,
        "ebx": ebx,
        "esi": esi,
        "edi": edi,
        "ebp": ebp,
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("events", "frame", "band", "object", "player", "room", "heap",
               "eax", "ebx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("player_test_inverted", "room_test_inverted", "object_test_inverted",
             "player_call_missing", "room_call_missing", "near_call_missing",
             "pos_x_call_missing", "pos_y_call_missing", "missile_first_missing",
             "missile_second_missing", "room_arg_is_zero",
             "near_type_and_class_swapped", "near_site_is_pos_site",
             "missile_ids_swapped", "missile_words_swapped",
             "missile_skill_level_swapped", "missile_ecx_is_entry",
             "pos_ecx_is_player", "return_is_zero", "return_is_first_missile",
             "ebx_not_kept", "esi_not_kept", "edi_not_kept", "ebp_not_restored",
             "esp_off_by_four", "local_slot_not_written", "local_slot_is_ecx",
             "saved_frame_not_written", "esi_save_missing", "call_site_missing",
             "argument_word_missing", "skill_word_is_one", "level_word_is_zero",
             "flag_or_dropped", "flag_or_is_assign", "flag_bit_is_0x20000",
             "flag_offset_is_0xc4", "flag_at_block_start", "heap_written",
             "player_block_written", "room_block_written", "band_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "band", "object", "player", "room", "heap"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"{key}[{i}]: got=0x{got[i]:02x} want=0x{want[i]:02x} "
                        f"(length {len(got)}/{len(want)})")
        return f"{key} length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"events[{i}]: got={left!r} want={right!r}"
        return f"events count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {NAME} inputs={case!r} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} {NAME} did not return: "
                    f"eip={got['eip']:08x}")
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} {NAME} left "
                    f"esp={got['esp']:08x} want={ESP_AFTER_RET:08x}")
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
    if not exe.exists():
        raise SystemExit(f"{exe} does not exist")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()