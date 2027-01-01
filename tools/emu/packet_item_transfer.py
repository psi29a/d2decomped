# SPDX-License-Identifier: GPL-3.0-or-later
r"""packet_item_transfer against game.exe (FUN_004c3c00).

    cd tools/emu
    (timeout 300 .venv/bin/python -u packet_item_transfer.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004c3c00

FUN_004c3c00 (items.md's routine table, line `FUN_004c3c00`: "handles item
transfer between inventories ... a packet subtype with byte +1 == 12 takes
the direct trade/transfer branch") is __fastcall on ECX a record whose +1
byte is a subtype, whose +2 byte is a size and whose +4 dword is a unit id;
plain RET. Its sole caller is FUN_0045eb10 (game-calls.tsv).

Flow from the disassembly (0x4c3c00..0x4c3df3):

- saved_item_header_60 FUN_0062e410 parses the +8 data block into a frame
  buffer (the +8 pointer, the size byte minus 8 as a 32-bit value, 0 and the
  buffer address; ret 0x10). A 0xff location byte at buffer +0x10 exits at
  once.
- FUN_004b3230 runs for real: it copies DAT_007c0d25 into the frame and
  answers DAT_007c0d29; a zero answer exits. client_unit_find
  FUN_00463990 (that id, type 1) must answer non-zero, then its +0x60 word -
  the destination inventory - must be non-null or the call ends with that
  player pointer as its EAX.
- A second client_unit_find looks the record's +4 id up at type 4. Subtype
  12 takes the trade branch: npc_menu_open FUN_004b2e20 runs for real over
  DAT_007c0c6b and a non-zero answer calls unnamed FUN_00487990; the pair
  FUN_0063ad90 (inventory take, ret 8) and FUN_00628250 (slot read) then run,
  a 0xff slot byte exits, and the tail sends a diagnostic through the thunk
  FUN_0063bcf0 (line 0x81b), refreshes FUN_00453b00, drops the record's unit
  from table A and calls cursor_item_gone FUN_004b2a80.
- Any other subtype re-tests the location byte; with no located unit it
  builds one through saved_item_create FUN_004c0f20 (three zero words, EAX
  the buffer). With a located unit FUN_0063ad50 hands it over and thiscall
  FUN_006287a0 - which runs for real, `and`ing the destination word with 1 -
  decides: bit set removes the table-A unit, recreates the item and requires
  a slot byte equal to the location; bit clear pages the item through
  FUN_004c1910 (ret 0x10) in place. Both survivors notify the slot twice
  through FUN_00628280, sync through FUN_00621050 (is_expansion
  FUN_0044dcc0 runs for real over DAT_007a04f4), transfer through
  FUN_0063b9d0 (ret 0x20 over the frame's stale locals) and place through
  FUN_004c2970, then set_7bcc0c FUN_004b2640 and finish through
  FUN_004c2180.

Every callee except the four above is replaced and records its call; the
observables are that event list, the final EAX, ESP and EIP, and the untouched
record and player blocks. The frame's upper bytes come from a fixed pre-fill
pattern (the function reads dwords over bytes it wrote alone), so sequential
cases in one emulator stay deterministic. Ten mutants - `subtype_test_wants_13`,
`entry_loc_gate_0xfe`, `second_loc_gate_0xfe`, `trade_slot_gate_0xfe`,
`header_size_minus4`, `destination_reads_plus5c`, `unit_find_type5`,
`player_find_type2`, `diag_line_0x81c` and `slot_check_reads_destination` -
each diverge on a fixed case (the self-check proves it) and are caught at the
default count and at `--count 1`. Checks game.exe only: d2d has no counterpart
of this handler yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import pefile

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C3C00                  # __fastcall on the record, plain RET
STOCK_HEAD = bytes.fromhex("558BEC83EC2C53")   # its first six bytes

HEADER = 0x62E410                # saved_item_header_60: four words, ret 0x10
TALK_COPY = 0x4B3230             # the talk getter pair; runs for real
UNIT_FIND = 0x463990             # client_unit_find: ECX id, EDX type
NPC_MENU = 0x4B2E20              # npc_menu_open over DAT_007c0c6b; real
UI_CALL = 0x487990               # the unnamed follow-up of an open menu
INV_TAKE = 0x63AD90              # inventory take: unit and inventory, ret 8
SLOT_GET = 0x628250              # the item's slot byte; one word, ret 4
IS_EXPANSION = 0x44DCC0          # DAT_007a04f4; runs for real
SYNC = 0x621050                  # unit sync: player, slot-or-location word, expansion
DIAG = 0x63BCF0                  # the diagnostic thunk: eight words, ret 0x20
MOUSE_REFRESH = 0x453B00         # ui_mouse_move_refresh, plain RET
TABLE_REMOVE = 0x465EE0          # unit_remove_table_a: ECX id, EDX type
CURSOR_GONE = 0x4B2A80           # cursor_item_gone: ECX the unit id
INV_GIVE = 0x63AD50              # inventory hand-over: unit and inventory, ret 8
BIT_TEST = 0x6287A0              # `and [ebp+8], [ebp+0xc]`, ret 8; runs for real
ITEM_CREATE = 0x4C0F20           # saved_item_create: EAX the buffer, three words
PAGE_SET = 0x4C1910              # the in-place page write: ECX the item, four words
NOTIFY = 0x628280                # the slot notification: unit and word, ret 8
TRANSFER = 0x63B9D0              # the inventory transfer: eight words, ret 0x20
PLACE = 0x4C2970                 # item placement: ECX the item, AX x, three words
SET_FLAG = 0x4B2640              # set_7bcc0c thunk through FUN_00487b70
FINISH = 0x4C2180                # the item's final client refresh

G_TALK_ID = 0x7C0D25             # the id FUN_004b3230 copies into the frame
G_TALK_TARGET = 0x7C0D29         # its answer: zero exits the handler
G_EXPANSION = 0x7A04F4           # is_expansion's flag
G_MENU = 0x7C0C6B                # npc_menu_open's flag

TALK_ID = 0x0052ABCD             # what the oracle plants at DAT_007c0d25

DIAG_STRING = 0x6DAB78           # the trade diagnostic's text
DIAG_LINE = 0x81B                # ... and its source line

HEADER_ANSWER = 0x62E4A5A5       # what the header stub answers; the 0xff exit's EAX
UI_ANSWER = 0xF00DBEEF           # the unnamed call's answer, never read back
DIAG_ANSWER = 0x63BCF00D         # the thunk's answer, never read back
GIVE_ANSWER = 0x63AD50A5         # the hand-over's answer, never read back
NOTIFY_ANSWER = 0x6282805A       # both notifications' answers, never read back
PAGE_ANSWER = 0x4C1910A5         # the page write's answer, never read back
PLACE_ANSWER = 0x4C2970A5        # the placement's answer, never read back
SET_FLAG_ANSWER = 0x4B2640A5     # set_7bcc0c's answer, never read back

INVENTORY_OFFSET = 0x60          # player +0x60, its inventory pointer
ALT_INVENTORY = 0x1DEA5CC0       # the plant at +0x5c, so a wrong displacement shows
DATA_OFFSET = 0x8                # the packet data starts at record +8
REC_BLOCK = 0x40                 # the record block the oracle builds
PLAYER_BLOCK = 0x80              # the fake player block
KEEP = 0xA5A5A5A5                # the preset of the blocks' other words
STACK_PATTERN = 0x5A             # the frame pre-fill: every byte, every case
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
BUFFER = BASE - 0x34             # the frame buffer at [EBP-0x2c]; EBP is BASE-8
LOC_BYTE = BUFFER + 0x10         # the location byte the header writes
STALE_ADDRESS_LOW = BASE - 0x1C  # &[-0x14], a word the transfer call receives
STALE_ADDRESS_HIGH = BASE - 0x18  # &[-0x10], likewise
ENTRY_ESP = BASE                 # the plain RET leaves ESP here


def _u32(value):
    return value & MASK


# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("subtype_test_wants_13", 0x4C3C6F, 0x0C, 0x0D),        # the trade test wants 13
    ("entry_loc_gate_0xfe", 0x4C3C23, 0xFF, 0xFE),          # the entry gate leaves 0xff out too
    ("second_loc_gate_0xfe", 0x4C3D03, 0xFF, 0xFE),         # and so does the second one
    ("trade_slot_gate_0xfe", 0x4C3CA4, 0xFF, 0xFE),         # the trade slot test wants 0xfe
    ("header_size_minus4", 0x4C3C15, 0x08, 0x04),           # the header's size word minus 4
    ("destination_reads_plus5c", 0x4C3C55, 0x60, 0x5C),     # the inventory read at +0x5c
    ("unit_find_type5", 0x4C3C63, 0x04, 0x05),              # the second find asks type 5
    ("player_find_type2", 0x4C3C3E, 0x01, 0x02),            # the first find asks type 2
    ("diag_line_0x81c", 0x4C3CD1, 0x1B, 0x1C),              # the diagnostic line becomes 0x81c
    ("slot_check_reads_destination", 0x4C3D63, 0xE4, 0xE0),  # the slot check reads [-0x20]
]


class CaseFailure(Exception):
    pass


def stale_word(low_byte):
    """The dword over a frame byte the function wrote alone: its three upper
    bytes are the fixed pre-fill pattern."""
    return (low_byte & 0xFF) | (STACK_PATTERN << 8) | \
        (STACK_PATTERN << 16) | (STACK_PATTERN << 24)


class Rig:
    """Hooks every replaced callee of FUN_004c3c00; each hook records its call.
    The four getters and the bit test run for real over planted globals."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK_HEAD))) != STOCK_HEAD:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK_HEAD)} "
                             f"head bytes the oracle reads")
        machine.hook(HEADER, self._header, 4)
        machine.hook(UNIT_FIND, self._find, 0)
        machine.hook(UI_CALL, self._ui_call, 0)
        machine.hook(INV_TAKE, self._inv_take, 2)
        machine.hook(SLOT_GET, self._slot_get, 1)
        machine.hook(SYNC, self._sync, 3)
        machine.hook(DIAG, self._diag, 8)
        machine.hook(MOUSE_REFRESH, self._mouse_refresh, 0)
        machine.hook(TABLE_REMOVE, self._table_remove, 0)
        machine.hook(CURSOR_GONE, self._cursor_gone, 0)
        machine.hook(INV_GIVE, self._inv_give, 2)
        machine.hook(ITEM_CREATE, self._create, 3)
        machine.hook(PAGE_SET, self._page_set, 4)
        machine.hook(NOTIFY, self._notify, 2)
        machine.hook(TRANSFER, self._transfer, 8)
        machine.hook(PLACE, self._place, 3)
        machine.hook(SET_FLAG, self._set_flag, 0)
        machine.hook(FINISH, self._finish, 0)

    def _header(self, machine):
        """saved_item_header_60: records the four words and scripts the buffer
        fields the handler reads back (x at +4, y at +6, destination at +0xc,
        location byte at +0x10)."""
        cfg = self.cfg
        args = [_u32(machine.arg(index)) for index in range(4)]
        self.log.append(("header", *args))
        machine.mu.mem_write(BUFFER + 4, (cfg["x"] & 0xFFFF).to_bytes(2, "little"))
        machine.mu.mem_write(BUFFER + 6, (cfg["y"] & 0xFFFF).to_bytes(2, "little"))
        machine.w32(BUFFER + 0xC, _u32(cfg["dest"]))
        machine.mu.mem_write(LOC_BYTE, bytes([cfg["loc"] & 0xFF]))
        return HEADER_ANSWER

    def _find(self, machine):
        """client_unit_find: type 1 answers the player block (or nothing when
        the case suppresses it), type 4 the located unit or nothing; any other
        type - what a mutated immediate asks for - answers nothing."""
        unit_id = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        find_type = _u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("find", unit_id, find_type))
        answers = {1: 0 if self.cfg["find1_null"] else self.cfg["pblock"],
                   4: _u32(self.cfg["item"])}
        return answers.get(find_type, 0)

    def _ui_call(self, machine):
        self.log.append(("ui_call",))
        return UI_ANSWER

    def _inv_take(self, machine):
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("inv_take", *args))
        return _u32(self.cfg["take"])

    def _slot_get(self, machine):
        self.log.append(("slot_of", _u32(machine.arg(0))))
        return self.cfg["slot"] & 0xFF

    def _sync(self, machine):
        args = [_u32(machine.arg(index)) for index in range(3)]
        self.log.append(("sync", *args))
        return _u32(self.cfg["syncans"])

    def _diag(self, machine):
        args = [_u32(machine.arg(index)) for index in range(8)]
        self.log.append(("diag", *args))
        return DIAG_ANSWER

    def _mouse_refresh(self, machine):
        self.log.append(("mouse_refresh",))
        return 0

    def _table_remove(self, machine):
        unit_id = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        remove_type = _u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("remove", unit_id, remove_type))
        return 0

    def _cursor_gone(self, machine):
        self.log.append(("cursor_gone", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["goneans"])

    def _inv_give(self, machine):
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("give", *args))
        return GIVE_ANSWER

    def _create(self, machine):
        buffer = _u32(machine.mu.reg_read(UC_X86_REG_EAX))
        args = [_u32(machine.arg(index)) for index in range(3)]
        self.log.append(("create", buffer, *args))
        return _u32(self.cfg["created"])

    def _page_set(self, machine):
        unit = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        args = [_u32(machine.arg(index)) for index in range(4)]
        self.log.append(("page_set", unit, *args))
        return PAGE_ANSWER

    def _notify(self, machine):
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("notify", *args))
        return NOTIFY_ANSWER

    def _transfer(self, machine):
        args = [_u32(machine.arg(index)) for index in range(8)]
        self.log.append(("transfer", *args))
        return _u32(self.cfg["transferans"])

    def _place(self, machine):
        unit = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        coord = _u32(machine.mu.reg_read(UC_X86_REG_EAX))
        args = [_u32(machine.arg(index)) for index in range(3)]
        self.log.append(("place", unit, coord, *args))
        return PLACE_ANSWER

    def _set_flag(self, machine):
        self.log.append(("set_flag", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return SET_FLAG_ANSWER

    def _finish(self, machine):
        self.log.append(("finish", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["finishans"])


def expected(cfg):
    """The event list and the final EAX: a transcription of the disassembly.
    The record's +1 byte picks the trade branch; every early exit hands back
    the last callee's answer, which is what its EAX holds at the RET."""
    log = []
    size_word = (cfg["size"] - 8) & MASK
    log.append(("header", cfg["rec"] + DATA_OFFSET, size_word, 0, BUFFER))
    location = cfg["loc"] & 0xFF
    if location == 0xFF:
        return {"log": log, "eax": HEADER_ANSWER}
    # FUN_004b3230 (real) copies DAT_007c0d25 into the frame and answers
    # DAT_007c0d29; zero ends the call with EAX 0.
    if not cfg["talk"]:
        return {"log": log, "eax": 0}
    log.append(("find", TALK_ID, 1))
    pblock = 0 if cfg["find1_null"] else cfg["pblock"]
    if pblock == 0:
        return {"log": log, "eax": 0}
    inventory = _u32(cfg["inv"]) if cfg["inv_present"] else 0
    if inventory == 0:
        # the null-inventory exit hands back the player pointer in EAX
        return {"log": log, "eax": pblock}
    located = _u32(cfg["item"])
    log.append(("find", _u32(cfg["rec_id"]), 4))
    if cfg["subtype"] & 0xFF == 0x0C:
        if located == 0:
            return {"log": log, "eax": 0}
        if cfg["menu"]:
            log.append(("ui_call",))
        log.append(("inv_take", inventory, located))
        take = _u32(cfg["take"])
        if take == 0:
            return {"log": log, "eax": take}
        slot = cfg["slot"] & 0xFF
        log.append(("slot_of", located))
        if slot == 0xFF:
            return {"log": log, "eax": slot}
        expansion = _u32(cfg["expansion"])
        slot_word = stale_word(slot)
        sync_answer = _u32(cfg["syncans"])
        log.append(("sync", pblock, slot_word, expansion))
        coord_x = cfg["x"] & 0xFFFF
        coord_y = cfg["y"] & 0xFFFF
        log.append(("diag", DIAG_STRING, DIAG_LINE, inventory, coord_x, coord_y,
                    sync_answer, 1, slot_word))
        log.append(("mouse_refresh",))
        log.append(("remove", _u32(cfg["rec_id"]), 4))
        gone = _u32(cfg["goneans"])
        log.append(("cursor_gone", _u32(cfg["rec_id"])))
        return {"log": log, "eax": gone}
    # every other subtype re-tests the location byte and then branches on the
    # located unit
    first_notify = True
    if located == 0:
        # no located unit: build one from the buffer; a null answer still runs
        # the tail with EAX-less zero as its item
        created = _u32(cfg["created"])
        log.append(("create", BUFFER, 0, 0, 0))
        located = created
    else:
        log.append(("give", inventory, located))
        destination = _u32(cfg["dest"])
        if destination & 1:
            # bit set: drop the table-A unit, recreate, and require a slot byte
            # equal to the location byte or leave
            log.append(("remove", _u32(cfg["rec_id"]), 4))
            created = _u32(cfg["created"])
            log.append(("create", BUFFER, 0, 0, 0))
            located = created
            if created == 0:
                return {"log": log, "eax": created}
            slot = cfg["slot"] & 0xFF
            log.append(("slot_of", located))
            if location != slot:
                return {"log": log, "eax": slot}
            first_notify = False
        else:
            # bit clear: page the item in place; the frame's location byte is
            # copied into the slot word first
            log.append(("page_set", located, 0, 0, 0, 0))
    location_word = stale_word(location)
    if first_notify:
        log.append(("notify", located, location_word))
    expansion = _u32(cfg["expansion"])
    sync_answer = _u32(cfg["syncans"])
    log.append(("notify", located, location_word))
    log.append(("sync", pblock, location_word, expansion))
    coord_x = cfg["x"] & 0xFFFF
    coord_y = cfg["y"] & 0xFFFF
    transfer_answer = _u32(cfg["transferans"])
    log.append(("transfer", inventory, located, coord_x, coord_y, sync_answer,
                STALE_ADDRESS_LOW, STALE_ADDRESS_HIGH, location_word))
    if transfer_answer == 0:
        return {"log": log, "eax": transfer_answer}
    # the placement reads whole dwords across the buffer's words: x's dword
    # carries y's word in its upper half, and y's carries the pre-fill above it
    coord_dword = (coord_x | (coord_y << 16)) & MASK
    dest_dword = (coord_y | (STACK_PATTERN << 16) | (STACK_PATTERN << 24)) & MASK
    log.append(("place", located, coord_dword, dest_dword, location_word, pblock))
    log.append(("set_flag", pblock))
    finish_answer = _u32(cfg["finishans"])
    log.append(("finish", located))
    return {"log": log, "eax": finish_answer}


DEFAULTS = {
    "subtype": 0, "size": 0x20, "rec_id": 0x5A5A0001, "talk": True,
    "find1_null": False, "inv_present": True, "inv": 0x400010,
    "item": 0x1DEADC0C, "menu": 1, "take": 0xFACE0000, "slot": 0x33,
    "expansion": 1, "syncans": 0x5A11CE55, "created": 0x1DEADC1C,
    "transferans": 1, "finishans": 0xF1E55ED0,
    "goneans": 0xC0FFEE11, "x": 0x1234, "y": 0x5678, "dest": 0x2BADF00C,
    "loc": 0x07,
}


def build(machine, over):
    """Plant the globals and pre-fill the frame, then build the record and the
    player block; returns the config the model reads."""
    cfg = dict(DEFAULTS)
    cfg.update(over)
    rec = machine.alloc(REC_BLOCK)
    machine.mu.mem_write(rec, KEEP.to_bytes(4, "little") * (REC_BLOCK // 4))
    machine.mu.mem_write(rec + 1, bytes([cfg["subtype"] & 0xFF]))
    machine.mu.mem_write(rec + 2, bytes([cfg["size"] & 0xFF]))
    machine.w32(rec + 4, _u32(cfg["rec_id"]))
    player = machine.alloc(PLAYER_BLOCK)
    machine.mu.mem_write(player, KEEP.to_bytes(4, "little") * (PLAYER_BLOCK // 4))
    machine.w32(player + 0x5C, ALT_INVENTORY)
    machine.w32(player + INVENTORY_OFFSET,
                _u32(cfg["inv"]) if cfg["inv_present"] else 0)
    machine.w32(G_TALK_ID, TALK_ID)
    machine.w32(G_TALK_TARGET, TALK_ID if cfg["talk"] else 0)
    machine.w32(G_EXPANSION, _u32(cfg["expansion"]))
    machine.w32(G_MENU, 1 if cfg["menu"] else 0)
    machine.mu.mem_write(BASE - 0x40, bytes([STACK_PATTERN]) * 0x40)
    cfg["rec"] = rec
    cfg["pblock"] = player
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    rig.cfg = cfg
    rec_before = machine.read(cfg["rec"], REC_BLOCK)
    player_before = machine.read(cfg["pblock"], PLAYER_BLOCK)
    want = expected(cfg)
    eax = machine.call(FUNC, ecx=cfg["rec"], limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != ENTRY_ESP:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {ENTRY_ESP:#x}")
    if _u32(eax) != want["eax"]:
        raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.read(cfg["rec"], REC_BLOCK) != rec_before:
        raise CaseFailure("the record block changed")
    if machine.read(cfg["pblock"], PLAYER_BLOCK) != player_before:
        raise CaseFailure("the player block changed")
    return cfg


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:08x} — the mutation table is stale")


# One case per branch and early exit: both trade tails, the trade's three
# exits, the create-from-buffer tail, the in-place page tail, both slot-check
# outcomes of the bit-set path and its null recreation, the 0xff entry gate,
# the 0xfe second gate (the mutants' neighbourhood), a closed talk target, a
# missing player find and a missing destination inventory.
FIXED = [
    ("trade_full_path", {"subtype": 0x0C}),
    ("trade_slot_ff_exit", {"subtype": 0x0C, "slot": 0xFF}),
    ("trade_menu_closed", {"subtype": 0x0C, "menu": 0}),
    ("trade_no_located_unit", {"subtype": 0x0C, "item": 0}),
    ("trade_take_refused", {"subtype": 0x0C, "take": 0}),
    ("create_from_buffer_tail_fails", {"subtype": 1, "item": 0,
                                       "transferans": 0}),
    ("give_in_place_full_path", {"subtype": 2, "dest": 0xF00D0024}),
    ("bit_set_slot_matches", {"subtype": 3, "dest": 0x10000123, "slot": 0x09,
                              "loc": 0x09}),
    ("bit_set_slot_mismatch_exit", {"subtype": 4, "dest": 0xF00D0023,
                                    "slot": 0x23, "loc": 0x07}),
    ("bit_set_recreation_null", {"subtype": 5, "dest": 0x89ABCDEF,
                                 "created": 0}),
    ("entry_loc_0xff_gate", {"loc": 0xFF}),
    ("second_loc_0xfe_neighbourhood", {"subtype": 6, "loc": 0xFE,
                                       "dest": 0x24680002}),
    ("talk_target_closed", {"talk": False}),
    ("player_find_answered_zero", {"find1_null": True}),
    ("no_destination_inventory", {"inv_present": False}),
]


def random_case(rng):
    """A packet with edges everywhere: both gate bytes, both find outcomes,
    every branch's inputs and a destination whose low byte sometimes equals the
    slot answer."""
    destination = rng.choice([rng.getrandbits(32), rng.getrandbits(31) | 1,
                              rng.getrandbits(31) << 1])
    slot = rng.choice([0, 1, 0x7F, 0xFE, 0xFF, rng.getrandbits(8)])
    if rng.random() < 0.3:
        destination = (destination & ~0xFF) | slot   # feeds the slot check
    return {
        "subtype": rng.choice([0, 1, 2, 3, 4, 5, 0x0B, 0x0C, 0x0D,
                               rng.getrandbits(8)]),
        "size": rng.choice([rng.getrandbits(8), 8, 7, 0xFF]),
        "rec_id": rng.choice([0, 1, 0x5A5A0001, rng.getrandbits(32)]),
        "talk": rng.random() < 0.7,
        "find1_null": rng.random() < 0.1,
        "inv_present": rng.random() < 0.75,
        "inv": rng.choice([rng.getrandbits(32) | 1, 0x400010]),
        "item": rng.choice([0, 1, 0x1DEADC0C, rng.getrandbits(32)]),
        "menu": rng.choice([0, 1]),
        "take": rng.choice([0, 1, rng.getrandbits(32)]),
        "slot": slot,
        "expansion": rng.choice([0, 1, rng.getrandbits(32)]),
        "syncans": rng.choice([0, 0x5A11CE55, rng.getrandbits(32)]),
        "created": rng.choice([0, 1, 0x1DEADC1C, rng.getrandbits(32)]),
        "transferans": rng.choice([0, 1, rng.getrandbits(32)]),
        "finishans": rng.choice([0, 0xF1E55ED0, rng.getrandbits(32)]),
        "goneans": rng.choice([0, 0xC0FFEE11, rng.getrandbits(32)]),
        "x": rng.choice([rng.getrandbits(16), 0, 0xFFFF]),
        "y": rng.choice([rng.getrandbits(16), 0, 0xFFFF]),
        "dest": destination,
        "loc": rng.choice([rng.getrandbits(8), 0, 1, 0xFE, 0xFF]),
    }


def probe(exe, address, broken, over):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. Its emulators die on return, so only ever two are alive."""
    mutant = emu.Emu(str(exe))
    mrig = Rig(mutant)
    mutant.mu.mem_write(address, bytes([broken]))
    cfg = build(mutant, over)
    try:
        verify(mutant, mrig, cfg)
        return False
    except CaseFailure:
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    for _name, over in FIXED:
        cfg = build(machine, over)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {_name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        cfg = build(machine, random_case(rng))
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} packet_item_transfer")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:               # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:      # no fixed case sees it; random probes must
                index = len(FIXED)
                while not caught and index < len(FIXED) + 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + 9000 + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} was not caught")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()