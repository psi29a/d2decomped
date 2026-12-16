# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x567400 trade item move reset of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python trade_item_move_reset.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00567400

`FUN_00567400` (475 bytes, 0x567400..0x5675db) takes the game in `ECX`, a
player in `EDX` and one stack word (`RET 0x4`):

    00567400  PUSH EBP
    00567408  MOV ESI,ECX                      ; the game
    00567411  MOV EDI,EDX                      ; the player
    0056740d  PUSH EAX                         ; &out1   ([EBP-4])
    00567413  PUSH ECX                         ; &out2   ([EBP-8])
    00567414  PUSH EDI                         ; the player
    00567418  CALL 0x00554100                  ; the pair fields of the player
    0056741d  TEST EAX,EAX
    0056741f  JZ 0x00567449                    ; no pair flag: carry on
    00567421  CMP dword ptr [EBP + -0x8],0x0
    00567425  JZ 0x00567449                    ; no pair record: carry on
    00567427  PUSH 0xcdc                       ; PlrTrade.cpp line
    0056742c  MOV EDX,0x6e11d8                 ; ".\\PLAYER\\PlrTrade.cpp"
    00567431  MOV ECX,EDI
    00567433  CALL 0x005531c0                  ; the player's connection
    00567438  MOV DL,0xc                       ; 0x77 cancelled
    0056743c  CALL 0x0053cab0
    00567446  RET 0x4
    00567449  MOV EDX,dword ptr [EBP + -0x4]   ; the pair id
    0056744d  PUSH EDX
    0056744e  XOR EDX,EDX                      ; the player list
    00567450  MOV ECX,ESI
    00567452  CALL 0x00552f60                  ; the unit with that id
    00567459  TEST EBX,EBX
    0056745b  JNZ 0x00567480
    0056745d  PUSH 0xce4                       ; the same 0x77 0xc, next line
    ...
    00567480  MOV EAX,dword ptr [EBP + 0x8]    ; the stack word
    00567485  JNZ 0x0056748c
    00567487  OR ESI,0xffffffff                ; none: the key is -1
    0056748c  MOV ESI,dword ptr [EAX + 0xc]    ; else its +0xc
    00567495  CALL 0x005673c0                  ; trade_backup_find(player, key, &out)
    0056749a  TEST AL,AL
    0056749c  JZ 0x005674db
    005674a1  PUSH 0x1                         ; allow occupied
    005674a3  PUSH 0x0                         ; no inventory override
    005674a5  PUSH 0x1                         ; the 0x20 request
    005674a7  PUSH 0x1                         ; the mode flag
    005674a9  LEA ECX,[EBP + 0x8]              ; a scratch output cell
    005674b0  PUSH EDX                         ; the saved copy's id
    005674b3  CALL 0x00560420                  ; c2s_19_to_cursor(game, partner, ...)
    005674bd  CALL 0x006221a0                  ; player_data(player), then the
    005674cd  MOV EAX,dword ptr [EAX + 0x5c]   ; backup chain at +8, walked to its
    005674d4  MOV EAX,dword ptr [EAX + 0x8]    ; last node (no store on the way)
    005674db  PUSH EDI
    005674dc  CALL 0x006221a0                  ; player_data(player)
    005674e4  CALL 0x006221a0                  ; player_data(partner)
    005674f8  CALL dword ptr [0x006cc260]      ; the clock
    00567504  ADD EAX,0x2710                   ; ten seconds
    00567509  MOV dword ptr [ECX + 0x14],EAX   ; both backups
    0056750c  MOV dword ptr [EDX + 0x14],EAX
    0056750f  PUSH 0xcf9                       ; 0x77 0xe to the player ...
    00567529  PUSH 0xcfa                       ; ... then to the partner
    00567548  CMP dword ptr [ESI + 0x50],EAX   ; state 4 ...
    00567553  JNZ 0x005675d2                   ; ... or the partner's state 4
    00567557  PUSH 0xcff                       ; 0x79 0 and 0x79 1 to the player
    00567573  PUSH 0xd00
    0056758f  PUSH 0xd01                       ; 0x79 0 and 0x79 1 to the partner
    005675ab  PUSH 0xd02
    005675cb  MOV ECX,EDI
    005675cd  CALL 0x00567020                  ; both trade states become 3
    005675d8  RET 0x4

names.tsv gives `FUN_005673c0` as `trade_backup_find` (the player's trade
backup chain at player data `+0x5c`, the node whose `+0` is the key, `*out`
its `+4`), `FUN_006221a0` as the player data getter (`*[unit + 0x14]`) and
`FUN_00560420` as `c2s_19_to_cursor` (game in `ECX`, owner in `EDX`, six
stack words). net-packets.md:651 and :692 list the S->C 0x77 button action
(0xc cancelled) and the 0x79 trade gold pair (1 ours, 0 theirs); the file
string at 0x6e11d8 is ".\\PLAYER\\PlrTrade.cpp" and the pushed dwords are its
line numbers, handed to `FUN_005531c0`, which keeps only the unit. XrefsTo
0x567400 (measured 2026-12-15) gives one caller, `FUN_00560420` at 0x56063f,
taken while that handler's sixth stack word is 1 and it passes the item it is
moving as this function's stack word.

So the function refuses a move while the player's pair flag (`+0x6c`) and pair
record (`+0x68`) are both set, and again when the player list lookup of the
pair id (`+0x64`) finds nobody: both refusals send 0x77 0xc to the player and
return. Past them the item's id (`+0xc`, or -1 for a null stack word) is
looked up in the player's trade backup and the saved copy goes to the cursor
through `c2s_19_to_cursor` with the words 1, 1, 0 and 1; a successful move
walks the backup chain without storing. Both players' backups (`player data
+0x5c`) then take the clock plus 0x2710 at `+0x14`, both get 0x77 0xe, and
when either player data `+0x50` reads 4 both gold offers are cleared (0x79 0
then 0x79 1 to each) before `FUN_00567020` sends 0x77 6 to each and sets both
states to 3.

## The oracle

The pair field getter and the player data getter run as game.exe wrote them;
the list lookup, the connection getter, the two packet builders, the backup
find, the cursor move and the clock are hooked with their own stack word
counts and answer from case values, so a swap of any two of them shows up.
The observables are the ordered calls with their words and four dwords of
memory: the two trade states and the two backup deadlines. `--mutation-check`
plants one defect at a time in the model and requires each of them to be
caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESI)

import emu

FUNC = 0x567400
NAME = "trade_item_move_reset"
PAIR_GET = 0x554100                              # the player's pair fields (runs)
FIND = 0x552F60                                  # the unit list, one word
CONN = 0x5531C0                                  # the player's connection, one word
SEND77 = 0x53CAB0                                # S->C 0x77, no word
SEND79 = 0x53CBE0                                # S->C 0x79, one word
BACKUP_FIND = 0x5673C0                           # trade_backup_find, one word
TO_CURSOR = 0x560420                             # c2s_19_to_cursor, six words
PLAYER_DATA = 0x6221A0                           # player_data (runs)
CLOCK_PTR = 0x6CC260                             # the import slot the clock runs through
TRADE_FINAL = 0x567020                           # both states become 3 (runs)

UNIT_TYPE = 0x0                                  # a player unit reads 0 here
UNIT_PLAYER_DATA = 0x14                          # *[unit + 0x14]
UNIT_ID = 0x64                                   # the pair id
UNIT_RECORD = 0x68                               # the pair record
UNIT_FLAG = 0x6C                                 # the pair flag byte
ITEM_ID = 0xC                                    # the stack word's key
STATE_FIELD = 0x50                               # player data: the trade state
BACKUP_FIELD = 0x5C                              # player data: the backup record
LINK_FIELD = 0x8                                 # a backup record's next node
DEADLINE_FIELD = 0x14                            # a backup record's deadline

LINE_BUSY = 0xCDC                                # the refusal while a pair is up
LINE_NO_UNIT = 0xCE4                             # the refusal with nobody to trade
LINE_OFFER = 0xCF9                               # 0x77 0xe to the player
LINE_OFFER_PARTNER = 0xCFA                       # 0x77 0xe to the partner
LINE_GOLD_ONE = 0xCFF                            # 0x79 0 to the player
LINE_GOLD_TWO = 0xD00                            # 0x79 1 to the player
LINE_GOLD_THREE = 0xD01                          # 0x79 0 to the partner
LINE_GOLD_FOUR = 0xD02                           # 0x79 1 to the partner
LINE_FINAL_PLAYER = 0x976                        # FUN_00567020's own two lines
LINE_FINAL_PARTNER = 0x977

CODE_CANCEL = 0xC                                # 0x77 cancelled
CODE_OFFER = 0xE                                 # 0x77 the offer changed
CODE_OPEN = 6                                    # 0x77 the window opens
GOLD_THEIRS = 0
GOLD_MINE = 1
STATE_READY = 4                                  # the state that opens it again
STATE_OPEN = 3                                   # what FUN_00567020 leaves
DEADLINE_SPAN = 0x2710                           # ten seconds
MODE_FLAG = 1
FLAG_0X20 = 1
OVERRIDE = 0
ALLOW_OCCUPIED = 1
CALL_LIMIT = 200000
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

GAME = emu.HEAP + 0x1000                         # the incoming ECX
PLAYER = emu.HEAP + 0x2000                       # the incoming EDX
PARTNER = emu.HEAP + 0x3000                      # what the list lookup answers
ITEM = emu.HEAP + 0x4000                         # the stack word
PD_A = emu.HEAP + 0x5000                         # the player's player data
PD_B = emu.HEAP + 0x6000                         # the partner's player data
BK_A = emu.HEAP + 0x7000                         # the player's backup record
BK_B = emu.HEAP + 0x8000                         # the partner's backup record
NODE_A = (emu.HEAP + 0x9000, emu.HEAP + 0x9800)  # the player's backup chain
NODE_B = (emu.HEAP + 0xA000, emu.HEAP + 0xA800)  # the partner's backup chain
ENTRY_SP = emu.STACK + emu.STACK_SIZE - 0x1004   # the stack word slot, [EBP+8]
FRAME_EBP = ENTRY_SP - 8                         # PUSH EBP starts the frame
OUT_SLOT = FRAME_EBP - 4                         # [EBP-4]: the pair id, then the copy
SCRATCH_SLOT = ENTRY_SP                          # [EBP+8]: the word, then the cell


def _u32(value):
    return value & 0xFFFFFFFF


def _reg(e, name):
    constant = {"EAX": UC_X86_REG_EAX, "ECX": UC_X86_REG_ECX,
                "EDX": UC_X86_REG_EDX, "ESI": UC_X86_REG_ESI}[name]
    return _u32(e.mu.reg_read(constant))


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}
        machine.mu.mem_write(GAME, b"\0" * 0x1000)
        machine.mu.mem_write(PLAYER, b"\0" * 0x1000)
        machine.mu.mem_write(PARTNER, b"\0" * 0x1000)
        machine.mu.mem_write(ITEM, b"\0" * 0x100)
        machine.mu.mem_write(PD_A, b"\0" * 0x100)
        machine.mu.mem_write(PD_B, b"\0" * 0x100)
        for record, chain in ((BK_A, NODE_A), (BK_B, NODE_B)):
            machine.mu.mem_write(record, b"\0" * 0x100)
            machine.w32(record + LINK_FIELD, chain[0])
            machine.w32(chain[0] + LINK_FIELD, chain[1])
            machine.w32(chain[1] + LINK_FIELD, 0)

    def install(self):
        m = self.machine
        m.hook(FIND, self.find, 1)
        m.hook(CONN, self.conn, 1)
        m.hook(SEND77, self.send77, 0)
        m.hook(SEND79, self.send79, 1)
        m.hook(BACKUP_FIND, self.backup_find, 1)
        m.hook(TO_CURSOR, self.to_cursor, 6)
        for addr, (name, _handler) in list(m.slots.items()):
            if name == "GetTickCount":
                m.slots[addr] = (name, self.tick)
                m.w32(CLOCK_PTR, addr)

    def find(self, e):
        self.trace.append(("find", _reg(e, "ECX"), _reg(e, "EDX"), _u32(e.arg(0))))
        return self.answers["partner"]

    def conn(self, e):
        """The connection stands for the unit, so a message names its player."""
        self.trace.append(("conn", _reg(e, "ECX"), _u32(e.arg(0))))
        return _reg(e, "ECX")

    def send77(self, e):
        self.trace.append(("send77", _reg(e, "ECX"), _reg(e, "EDX") & 0xFF))
        return 0

    def send79(self, e):
        self.trace.append(("send79", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)) & 0xFF))
        return 0

    def backup_find(self, e):
        out = _u32(e.arg(0))
        self.trace.append(("backup_find", _reg(e, "EAX"), _reg(e, "ESI"), out))
        e.w32(out, self.answers["found_value"])
        return self.answers["found"]

    def to_cursor(self, e):
        self.trace.append(("to_cursor", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                           _u32(e.arg(3)), _u32(e.arg(4)), _u32(e.arg(5))))
        return self.answers["to_cursor"]

    def tick(self, e):
        """The clock behind [0x6cc260]; the import slot answers with the case."""
        self.trace.append(("clock",))
        return self.answers["tick"], 0

    def prepare(self, cfg):
        m = self.machine
        m.w32(PLAYER + UNIT_TYPE, 0)
        m.w32(PLAYER + UNIT_PLAYER_DATA, PD_A)
        m.w32(PLAYER + UNIT_ID, cfg["pair_id"])
        m.w32(PLAYER + UNIT_RECORD, cfg["pair_record"])
        m.w32(PLAYER + UNIT_FLAG, cfg["pair_flag"] & 0xFF)
        m.w32(PARTNER + UNIT_TYPE, 0)
        m.w32(PARTNER + UNIT_PLAYER_DATA, PD_B)
        m.w32(ITEM + ITEM_ID, cfg["item_id"])
        m.w32(PD_A + STATE_FIELD, cfg["state_a"])
        m.w32(PD_A + BACKUP_FIELD, BK_A)
        m.w32(PD_B + STATE_FIELD, cfg["state_b"])
        m.w32(PD_B + BACKUP_FIELD, BK_B)
        m.w32(BK_A + DEADLINE_FIELD, cfg["deadline_a"])
        m.w32(BK_B + DEADLINE_FIELD, cfg["deadline_b"])

    def fields(self):
        m = self.machine
        return {"p_state": m.r32(PD_A + STATE_FIELD),
                "q_state": m.r32(PD_B + STATE_FIELD),
                "p_deadline": m.r32(BK_A + DEADLINE_FIELD),
                "q_deadline": m.r32(BK_B + DEADLINE_FIELD)}

    def run(self, cfg):
        """The events and the four dwords the run leaves behind."""
        machine = self.machine
        self.trace = []
        self.answers = {"partner": cfg["partner"], "found": cfg["found"],
                        "found_value": cfg["found_value"],
                        "to_cursor": cfg["to_cursor"], "tick": cfg["tick"]}
        self.prepare(cfg)
        machine.call(FUNC, cfg["item"], ecx=cfg["game"], edx=cfg["player"],
                     limit=CALL_LIMIT)
        return {"events": tuple(self.trace), "fields": self.fields()}


class CaseFailure(Exception):
    """One case that does not match the model."""


def build(machine, seed, **overrides):
    """A case: the pair fields, the answers and the two trade states."""
    rng = random.Random(seed)
    cfg = {"seed": seed, "game": GAME, "player": PLAYER, "item": ITEM}
    cfg.update(overrides)
    cfg.setdefault("pair_id", rng.getrandbits(7))
    cfg.setdefault("pair_record", rng.choice([0, 0, GAME + 0x400, rng.getrandbits(31)]))
    cfg.setdefault("pair_flag", rng.choice([0, 0, 0, 1, rng.getrandbits(8)]))
    cfg.setdefault("partner", rng.choice([PARTNER, PARTNER, PARTNER, 0]))
    cfg.setdefault("item_id", rng.getrandbits(31))
    cfg.setdefault("found", rng.choice([0, 1, 1]))
    cfg.setdefault("found_value", rng.getrandbits(31))
    cfg.setdefault("to_cursor", rng.choice([0, 1, rng.getrandbits(31)]))
    cfg.setdefault("tick", rng.getrandbits(32))
    cfg.setdefault("state_a", rng.choice([STATE_READY, STATE_READY, STATE_OPEN, 5, 9]))
    cfg.setdefault("state_b", rng.choice([STATE_READY, STATE_OPEN, 5, 9]))
    cfg.setdefault("deadline_a", rng.getrandbits(32))
    cfg.setdefault("deadline_b", rng.getrandbits(32))
    return cfg


def model(cfg, claim=None):
    """The events and the four dwords the run should leave; a claim plants one
    wrong rule the real code has to break."""
    events = []
    player = cfg["player"]
    partner = cfg["partner"]
    state_a = cfg["state_a"]
    # a partner that is the player reads the same player data twice: the reopen
    # test sees PD_A, while PD_B keeps its own word untouched
    shared = partner == PLAYER
    state_b = state_a if shared else cfg["state_b"]
    state_b_field = cfg["state_b"]
    deadline_a = cfg["deadline_a"]
    deadline_b = cfg["deadline_b"]

    # the pair guard
    flag = cfg["pair_flag"]
    record = cfg["pair_record"]
    if claim == "guard_flag_ignored":
        busy = record != 0
    elif claim == "guard_record_ignored":
        busy = flag != 0
    elif claim == "guard_either_test_dropped":
        busy = True
    elif claim == "guard_both_tests_added":
        busy = flag != 0 and record != 0 and cfg["item_id"] != 0
    else:
        busy = flag != 0 and record != 0
    if busy:
        unit = player
        line = LINE_BUSY
        code = CODE_CANCEL
        if claim == "guard_message_line_wrong":
            line = LINE_BUSY + 1
        if claim == "guard_message_code_wrong":
            code = CODE_OFFER
        if claim == "guard_message_unit_wrong":
            unit = cfg["game"]
        if claim not in ("guard_message_dropped", "guard_returns_dropped"):
            events.append(("conn", unit, line))
            events.append(("send77", unit, code))
        if claim != "guard_returns_dropped":
            return events, _fields(state_a, state_b_field, deadline_a, deadline_b)

    # the partner lookup
    if claim != "find_leg_dropped":
        base = cfg["game"] if claim != "find_base_wrong" else player
        index = 1 if claim == "find_index_wrong" else 0
        ident = record if claim == "find_id_wrong" else cfg["pair_id"]
        events.append(("find", base, index, ident))
    if partner == 0 and claim != "find_null_test_dropped":
        unit = player
        line = LINE_NO_UNIT
        code = CODE_CANCEL
        if claim == "find_message_line_wrong":
            line = LINE_NO_UNIT + 1
        if claim == "find_message_code_wrong":
            code = CODE_OFFER
        if claim not in ("find_message_dropped", "find_returns_dropped"):
            events.append(("conn", unit, line))
            events.append(("send77", unit, code))
        if claim != "find_returns_dropped":
            return events, _fields(state_a, state_b_field, deadline_a, deadline_b)

    # the saved copy to the cursor
    key = _u32(cfg["item_id"]) if cfg["item"] else 0xFFFFFFFF
    if claim == "backup_key_dropped":
        key = -1
    elif claim == "backup_key_wrong":
        key = _u32(cfg["item_id"] + 1)
    events.append(("backup_find", player, key, OUT_SLOT))
    found = cfg["found"]
    if claim == "backup_result_ignored":
        found = 1
    elif claim == "backup_result_dropped":
        found = 0
    if found:
        if claim != "to_cursor_dropped":
            owner = player if claim == "to_cursor_owner_wrong" else partner
            ident = key if claim == "to_cursor_id_wrong" else cfg["found_value"]
            cell = cfg["item"] if claim == "to_cursor_cell_wrong" else SCRATCH_SLOT
            words = (MODE_FLAG, FLAG_0X20, OVERRIDE, ALLOW_OCCUPIED)
            if claim == "to_cursor_flags_wrong":
                words = (0, FLAG_0X20, OVERRIDE, ALLOW_OCCUPIED)
            if claim == "to_cursor_order_swapped":
                words = (words[0], words[1], words[3], words[2])
            game = player if claim == "to_cursor_game_wrong" else cfg["game"]
            events.append(("to_cursor", game, owner, ident, cell) + words)

    # the two deadlines and the two 0x77 0xe
    tick = 0 if claim == "clock_dropped" else cfg["tick"]
    events.append(("clock",))
    span = DEADLINE_SPAN + 1 if claim == "deadline_span_wrong" else DEADLINE_SPAN
    stamp = _u32(tick + span)
    if claim != "deadline_first_store_dropped":
        deadline_a = stamp
    if not shared and claim != "deadline_second_store_dropped":
        deadline_b = stamp
    offer_unit_a = player
    offer_unit_b = partner if claim != "offer_message_unit_wrong" else player
    if claim == "offer_message_order_swapped":
        offer_unit_a, offer_unit_b = offer_unit_b, offer_unit_a
    if claim != "offer_messages_dropped":
        code = CODE_CANCEL if claim == "offer_message_code_wrong" else CODE_OFFER
        for unit, line in ((offer_unit_a, LINE_OFFER), (offer_unit_b, LINE_OFFER_PARTNER)):
            events.append(("conn", unit, line))
            events.append(("send77", unit, code))

    # the gold offers and the reopened trade
    if claim == "final_state_number_wrong":
        opens = state_a == 5 or state_b == 5
    elif claim == "final_first_test_dropped":
        opens = state_b == STATE_READY
    elif claim == "final_second_test_dropped":
        opens = state_a == STATE_READY
    elif claim == "final_and_instead_of_or":
        opens = state_a == STATE_READY and state_b == STATE_READY
    elif claim == "final_test_dropped":
        opens = True
    else:
        opens = state_a == STATE_READY or state_b == STATE_READY
    if opens:
        pairs = ((player, LINE_GOLD_ONE, LINE_GOLD_TWO),
                 (partner, LINE_GOLD_THREE, LINE_GOLD_FOUR))
        if claim == "final_order_swapped":
            pairs = (pairs[1], pairs[0])
        if claim == "final_unit_wrong":
            pairs = ((player, pairs[0][1], pairs[0][2]),
                     (player, pairs[1][1], pairs[1][2]))
        for unit, first, second in pairs:
            if claim == "final_pair_dropped":
                continue
            bytes_ = (GOLD_MINE, GOLD_THEIRS) if claim == "final_byte_order_swapped" \
                else (GOLD_THEIRS, GOLD_MINE)
            value = 1 if claim == "final_value_wrong" else 0
            for line, which in ((first, bytes_[0]), (second, bytes_[1])):
                events.append(("conn", unit, line))
                events.append(("send79", unit, value, which))
        if claim != "final_call_dropped":
            # FUN_00567020 runs for real: 0x77 6 to each, then both states 3
            first, second = player, partner
            if claim == "final_call_player_wrong":
                first, second = partner, player
            events.append(("conn", first, LINE_FINAL_PLAYER))
            events.append(("send77", first, CODE_OPEN))
            events.append(("conn", second, LINE_FINAL_PARTNER))
            events.append(("send77", second, CODE_OPEN))
            state_a = STATE_OPEN
            if shared:
                state_b = STATE_OPEN
            elif claim != "final_call_argument_wrong":
                state_b = STATE_OPEN
                state_b_field = STATE_OPEN
    return events, _fields(state_a, state_b_field, deadline_a, deadline_b)


def _fields(state_a, state_b, deadline_a, deadline_b):
    return {"p_state": _u32(state_a), "q_state": _u32(state_b),
            "p_deadline": _u32(deadline_a), "q_deadline": _u32(deadline_b)}


def verify(rig, cfg, machine, claim=None):
    events, fields = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        at = next((i for i, (a, b) in enumerate(zip(got["events"], events, strict=False)) if a != b),
                  min(len(got["events"]), len(events)))
        raise CaseFailure(f"event {at} got {list(got['events'])[at] if at < len(got['events']) else None} "
                          f"want {list(events)[at] if at < len(events) else None}")
    for name in ("p_state", "q_state", "p_deadline", "q_deadline"):
        if got["fields"][name] != fields[name]:
            raise CaseFailure(f"{name} got=0x{got['fields'][name]:08x} "
                              f"want=0x{fields[name]:08x}")


FIXED = (
    ("pair_busy", dict(pair_flag=1, pair_record=GAME + 0x400, partner=PARTNER, item_id=0)),
    ("pair_flag_clear", dict(pair_flag=0, pair_record=GAME + 0x400, partner=PARTNER)),
    ("pair_record_null", dict(pair_flag=3, pair_record=0, partner=PARTNER)),
    ("nobody_to_trade", dict(pair_flag=0, pair_record=0, partner=0)),
    ("saved_copy_missing", dict(pair_flag=0, pair_record=0, partner=PARTNER, found=0)),
    ("saved_copy_moved", dict(pair_flag=0, pair_record=0, partner=PARTNER, found=1,
                              to_cursor=1)),
    ("cursor_move_refused", dict(pair_flag=0, pair_record=0, partner=PARTNER, found=1,
                                 to_cursor=0)),
    ("null_item", dict(pair_flag=0, pair_record=0, partner=PARTNER, item=0, found=1)),
    ("state_ready_both", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                              state_a=STATE_READY, state_b=STATE_READY)),
    ("state_ready_first", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                               state_a=STATE_READY, state_b=STATE_OPEN)),
    ("state_ready_second", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                                state_a=STATE_OPEN, state_b=STATE_READY)),
    ("state_open_both", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                             state_a=STATE_OPEN, state_b=STATE_OPEN)),
    ("state_five_both", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                             state_a=5, state_b=5)),
    ("zero_tick", dict(pair_flag=0, pair_record=0, partner=PARTNER, tick=0)),
    ("wrapping_tick", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                           tick=0xFFFFFFFF)),
    ("zero_saved_id", dict(pair_flag=0, pair_record=0, partner=PARTNER, found=1,
                           found_value=0)),
    ("partner_is_player", dict(pair_flag=0, pair_record=0, partner=PLAYER)),
    ("long_deadlines", dict(pair_flag=0, pair_record=0, partner=PARTNER,
                            deadline_a=0xFFFFFFF0, deadline_b=1)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("guard_flag_ignored", "guard_record_ignored",
                  "guard_either_test_dropped", "guard_both_tests_added",
                  "guard_message_dropped", "guard_message_code_wrong",
                  "guard_message_line_wrong", "guard_message_unit_wrong",
                  "guard_returns_dropped", "find_leg_dropped", "find_index_wrong",
                  "find_id_wrong", "find_base_wrong", "find_null_test_dropped",
                  "find_message_dropped", "find_message_code_wrong",
                  "find_message_line_wrong", "find_returns_dropped",
                  "backup_key_dropped", "backup_key_wrong", "backup_result_ignored",
                  "backup_result_dropped", "to_cursor_dropped",
                  "to_cursor_owner_wrong", "to_cursor_id_wrong",
                  "to_cursor_cell_wrong", "to_cursor_flags_wrong",
                  "to_cursor_order_swapped", "to_cursor_game_wrong",
                  "clock_dropped", "deadline_span_wrong",
                  "deadline_first_store_dropped", "deadline_second_store_dropped",
                  "offer_messages_dropped",
                  "offer_message_code_wrong", "offer_message_unit_wrong",
                  "offer_message_order_swapped", "final_test_dropped",
                  "final_state_number_wrong", "final_first_test_dropped",
                  "final_second_test_dropped", "final_and_instead_of_or",
                  "final_pair_dropped", "final_byte_order_swapped",
                  "final_value_wrong", "final_order_swapped", "final_unit_wrong",
                  "final_call_dropped", "final_call_player_wrong",
                  "final_call_argument_wrong")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine)
                except CaseFailure as err:
                    raise SystemExit(f"fixed case {_label} baseline failed "
                                     f"(seed {args.seed + 900000 + index}): {err}") from None
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine)
                except CaseFailure as err:
                    raise SystemExit(f"baseline probe failed (seed {args.seed + 9000 + probe}): "
                                     f"{err}") from None
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()