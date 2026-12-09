# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00468f00 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slot8_item_panel.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00468f00

The client player's slot 8, that slot's item, its ItemTypes row, then a panel.
`FUN_00468f00` (0x468f00..0x468f34, 52 bytes, the 19 instructions the Ghidra
disassembly of 2026-12-05 decoded), read there:

    CALL 0x463dd0                    ; client_player: no argument, a plain RET
    TEST EAX,EAX; JZ ret
    MOV EAX,dword ptr [EAX + 0x60]   ; the player's inventory pointer
    PUSH 0x8; PUSH EAX; CALL 0x63bde0        ; the item of that slot, ret 8
    TEST EAX,EAX; JZ ret
    PUSH 0x13; PUSH EAX; CALL 0x629bb0       ; that item's ItemTypes row 0x13, ret 8
    TEST EAX,EAX; JZ ret
    MOV EDX,0x2; PUSH 0x0; LEA ECX,[EDX + 0x1d]; CALL 0x455f20
    ret:                                 ; ECX 0x1f, EDX 2, one stack word, ret 4
    RET

The slot call and the type call each push two words that their callee pops, and
the panel call pushes one word that its callee pops, so the caller cleans nothing:
the function has no frame of its own (no `PUSH`, no `EBP`, no `SUB ESP`) and the
`TEST`/`JZ` after each call is the only test. Watched memory is the 0x20 bytes
from `entry ESP - 0x10` to `entry ESP + 0x10`, planted as a sentinel pattern.
Each call's callee pops the words its caller pushed, so ESP is back at the entry
ESP between the calls, and what is left below it is: with no player, `0x468f05`
(the return address of the first `CALL`) at entry ESP − 4; with an empty slot,
`0x468f14`, the inventory word and `8` at entry ESP − 0xc, − 8 and − 4; with a
failing type test, `0x468f20`, the item and `0x13` in those three words; on the
panel path, the stale `0x468f20`, `0x468f33` and the panel's stack word `0` in
those three words. Entry ESP − 0x10 keeps its sentinel, the entry ESP holds
`RET_MAGIC` and the words above it keep what the case planted. Three player blocks
are planted, each
0x68 bytes with its inventory word at `+0x60` and the sentinel elsewhere, and
`0x463dd0` answers one of them (or 0), which the function reads `+0x60` from; all
three blocks are read back after the call, so a write into a player is caught. The
registers kept are `EBX`, `ESI`, `EDI` and `EBP`, which nothing touches, and
`EAX`, the answer of the last call the path ran: 0 when a step returns 0 and stops
the function, the panel's answer when the path reaches the end. Four callees are
hooked: `0x463dd0` with the 0 stack words it pops, `0x63bde0` with the 2 it pops,
`0x629bb0` with the 2 it pops and `0x455f20` with the 1 it pops, and each records
the return address it is entered with with the arguments and `ECX`/`EDX` it is
entered with, so a call entered at another site, given another slot, another
ItemTypes row or another panel is a different event. Each answers one word of the
case. `--mutation-check` plants one defect at a time in the model. `d2d` has no
counterpart of this function.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_EDX, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
TARGET = 0x468F00
PLAYER = 0x463DD0             # client_player: no argument, a plain RET
SLOT_ITEM = 0x63BDE0          # the item of an inventory slot: (inventory, slot), ret 8
ITEM_TYPE = 0x629BB0          # an item's ItemTypes row: (item, row), ret 8
UI_PANEL = 0x455F20           # ECX the panel, EDX its mode, one stack word, ret 4
SLOT = 8                      # the slot word the function pushes
TYPE_ROW = 0x13               # the ItemTypes row the function pushes
PANEL_ID = 0x1F               # LEA ECX,[EDX + 0x1d] with EDX 2
PANEL_MODE = 2
SITES = (0x468F05, 0x468F14, 0x468F20, 0x468F33)   # the return address of each call
SENTINEL = 0x5A5A5A5A
CALL_LIMIT = 100000
BLOCK_WORDS = 0x68 // 4       # the player block: +0x60 the inventory word
INVENTORY_SLOT = 0x60 // 4
INVENTORY = (0x11111114, 0x22222226, 0x33333338)   # the planted blocks' words
NULL = 3                      # the case index that means "no player"
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4       # no stack word of its own: the entry ESP holds RET_MAGIC
FRAME_LOW = ENTRY_ESP - 0x10
FRAME_WORDS = 0x20 // 4
I_STALE = (0x10 - 0x0C) // 4  # the word the last CALL leaves its return address in
I_ARG1 = (0x10 - 8) // 4      # the second word of the last call's pushes
I_ARG0 = (0x10 - 4) // 4      # the last word pushed
I_RET = 0x10 // 4
SAVED_EBP = 0x44444444
SAVED_EBX = 0x33333333
SAVED_ESI = 0x22222222
SAVED_EDI = 0x55555555
IN_ECX = 0x99999999
IN_EDX = 0x88888888
IN_EAX = 0x12345678


def fixed_cases():
    """Each of the four paths on the planted blocks, with 0 and 1 at the bottom of
    the dword range and its signed ends above each TEST, enumerated before the
    random cases."""
    return ((NULL, 0x12345678, 0x9abcdef0, 0x7fffffff),
            (0, 0, 0x12345678, 0x9abcdef0),
            (1, 0, 0x12345678, 0x9abcdef0),
            (2, 0, 0, 0),
            (0, 1, 0, 0x9abcdef0),
            (1, 0xFFFFFFFF, 0, 0x9abcdef0),
            (2, 0x80000000, 1, 0),
            (0, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF),
            (1, 1, 1, 0xFFFFFFFF),
            (2, 0xFFFFFFFF, 0x7FFFFFFF, 0x7FFFFFFF),
            (0, 0x12345678, 0x5A5A5A5A, 0x11223344),
            (1, 0xDEADBEEF, 0xCAFEBABE, 0x55555555),
            (2, 1, 0x12345678, 0))


def random_case(rng):
    """One case in four has no player, one item in four is absent and one type test
    in four fails, so each arm is reached; the rest run over the whole dword."""
    index = rng.choice((NULL, NULL, 0, 1, 2))
    return (index,
            0 if rng.getrandbits(2) == 0 else rng.getrandbits(32),
            0 if rng.getrandbits(2) == 0 else rng.getrandbits(32),
            rng.getrandbits(32))


class Rig:
    """One emulator with the player blocks and the sentinel frame planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.blocks = ()
        for inventory in INVENTORY:
            block = self.machine.alloc(4 * BLOCK_WORDS)
            self.machine.mu.mem_write(block, planted_image(inventory))
            self.blocks += (block,)
        self.events = ()
        self.answers = ()
        self.n = 0
        self.machine.hook(PLAYER, self.on_player, 0)
        self.machine.hook(SLOT_ITEM, self.on_slot_item, 2)
        self.machine.hook(ITEM_TYPE, self.on_item_type, 2)
        self.machine.hook(UI_PANEL, self.on_ui_panel, 1)

    def answer(self):
        value = self.answers[self.n]
        self.n += 1
        return value

    def on_player(self, e):
        """0x463dd0: the return address it is entered with, then the block the case
        picked (or 0)."""
        self.events += (("player", e.r32(e.mu.reg_read(UC_X86_REG_ESP))),)
        return self.answer()

    def on_slot_item(self, e):
        """0x63bde0: the site, the inventory pointer and the slot it is entered with."""
        self.events += ((("slot", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.arg(0), e.arg(1))),)
        return self.answer()

    def on_item_type(self, e):
        """0x629bb0: the site, the item and the ItemTypes row it is entered with."""
        self.events += ((("type", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.arg(0), e.arg(1))),)
        return self.answer()

    def on_ui_panel(self, e):
        """0x455f20: the site, ECX, EDX and the stack word it is entered with."""
        self.events += ((("panel", e.r32(e.mu.reg_read(UC_X86_REG_ESP)),
                         e.mu.reg_read(UC_X86_REG_ECX),
                         e.mu.reg_read(UC_X86_REG_EDX), e.arg(0))),)
        return self.answer()

    def run(self, case):
        """Plant the frame, call the traced function once and return what it wrote
        and left behind."""
        machine = self.machine
        frame = [SENTINEL] * FRAME_WORDS
        frame[I_RET] = emu.RET_MAGIC
        machine.mu.mem_write(FRAME_LOW, struct.pack("<%dI" % FRAME_WORDS, *frame))
        self.events = ()
        self.n = 0
        self.answers = (0 if case[0] == NULL else self.blocks[case[0]],) + case[1:]
        machine.call(TARGET, ecx=IN_ECX, edx=IN_EDX,
                     regs=dict(ebp=SAVED_EBP, ebx=SAVED_EBX, esi=SAVED_ESI,
                               edi=SAVED_EDI, eax=IN_EAX),
                     limit=CALL_LIMIT)
        return {
            "frame": machine.read(FRAME_LOW, FRAME_WORDS * 4),
            "players": tuple(machine.read(b, 4 * BLOCK_WORDS) for b in self.blocks),
            "events": self.events,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP),
            "esp": machine.mu.reg_read(UC_X86_REG_ESP),
            "eax": machine.mu.reg_read(UC_X86_REG_EAX),
            "ebp": machine.mu.reg_read(UC_X86_REG_EBP),
            "ebx": machine.mu.reg_read(UC_X86_REG_EBX),
            "esi": machine.mu.reg_read(UC_X86_REG_ESI),
            "edi": machine.mu.reg_read(UC_X86_REG_EDI),
        }


def planted_image(inventory, touched=False):
    """A player block as the case plants it: the sentinel pattern with the
    inventory word at +0x60 (and its first word changed when `touched`)."""
    words = [SENTINEL] * BLOCK_WORDS
    words[INVENTORY_SLOT] = inventory
    if touched:
        words[0] = 0xDEADBEEF
    return struct.pack("<%dI" % BLOCK_WORDS, *words)


def plan(case, mutation=None):
    """What the function should do and leave behind, from the disassembly and the
    case's inputs alone, before any call runs."""
    index, item, kind, panel = case
    events = [("player", SITES[0])]
    # the words left at entry ESP -0xc, -8 and -4 when the path stops
    below = (SENTINEL, SENTINEL, SITES[0])
    eax = 0
    if index != NULL:
        events += [("slot", SITES[1], INVENTORY[index], SLOT)]
        below = (SITES[1], INVENTORY[index], SLOT)
        eax = item
        if item != 0:
            events += [("type", SITES[2], item, TYPE_ROW)]
            below = (SITES[2], item, TYPE_ROW)
            eax = kind
            if kind != 0:
                events += [("panel", SITES[3], PANEL_ID, PANEL_MODE, 0)]
                below = (SITES[2], SITES[3], 0)   # the type site stays, then the panel
                eax = panel
    if mutation == "slot_word_sibling":
        events = tuple(("slot", e[1], e[2], 7) if e[0] == "slot" else e
                       for e in events)
    elif mutation == "type_row_sibling":
        events = tuple(("type", e[1], e[2], 0x33) if e[0] == "type" else e
                       for e in events)
    elif mutation == "panel_id_sibling":
        events = tuple(("panel", e[1], 0x1E, e[3], e[4]) if e[0] == "panel" else e
                       for e in events)
    elif mutation == "panel_mode_sibling":
        events = tuple(("panel", e[1], e[2], 1, e[4]) if e[0] == "panel" else e
                       for e in events)
    elif mutation == "panel_stack_word":
        events = tuple(("panel", e[1], e[2], e[3], 1) if e[0] == "panel" else e
                       for e in events)
    elif mutation == "inventory_offset_sibling":
        events = tuple(("slot", e[1], e[2] ^ 8, e[3]) if e[0] == "slot" else e
                       for e in events)
    elif mutation == "inventory_from_sibling":
        events = tuple(("slot", e[1], INVENTORY[(index + 1) % len(INVENTORY)], e[3])
                       if e[0] == "slot" else e for e in events)
    elif mutation == "panel_call_predicted":
        if not any(e[0] == "panel" for e in events):
            events += [("panel", SITES[3], PANEL_ID, PANEL_MODE, 0)]
    elif mutation == "type_call_predicted":
        if any(e[0] == "slot" for e in events) and not any(e[0] == "type" for e in events):
            slot = next(e for e in events if e[0] == "slot")
            events += [("type", SITES[2], slot[2], TYPE_ROW)]
    elif mutation == "slot_call_predicted":
        if index == NULL:
            events += [("slot", SITES[1], INVENTORY[0], SLOT)]
    frame = [SENTINEL] * FRAME_WORDS
    frame[I_STALE], frame[I_ARG1], frame[I_ARG0] = below
    if mutation == "site_sibling" and below[0] in SITES:
        frame[I_STALE] = SITES[(SITES.index(below[0]) + 1) % len(SITES)]
    elif mutation == "stale_site_dropped":
        frame[I_STALE] = SENTINEL
    elif mutation == "pushed_word_dropped":
        frame[I_ARG0] = SENTINEL
    elif mutation == "pushed_word_wrong":
        frame[I_ARG0] = 1
    elif mutation == "pushed_word_sibling":
        frame[I_ARG1] = below[2]
    elif mutation == "frame_word_written":
        frame[0] = item
    frame[I_RET] = emu.RET_MAGIC
    esp = ENTRY_ESP + 4
    if mutation == "esp_plain":
        esp = ENTRY_ESP
    elif mutation == "esp_cleans":
        esp = ENTRY_ESP + 8
    players = tuple(planted_image(inventory) for inventory in INVENTORY)
    if mutation == "player_written":
        players = tuple(planted_image(inventory, touched=True)
                        for inventory in INVENTORY)
    if mutation == "returned_zero":
        eax = 0
    elif mutation == "returned_incoming":
        eax = IN_EAX
    elif mutation == "returned_item":
        eax = item
    elif mutation == "returned_type":
        eax = kind
    return {
        "frame": struct.pack("<%dI" % FRAME_WORDS, *frame),
        "players": players,
        "events": tuple(events),
        "esp": esp,
        "eax": eax,
        "ebp": 0 if mutation == "ebp_not_kept" else SAVED_EBP,
        "ebx": 0 if mutation == "ebx_not_kept" else SAVED_EBX,
        "esi": 0 if mutation == "esi_not_kept" else SAVED_ESI,
        "edi": 0 if mutation == "edi_not_kept" else SAVED_EDI,
    }


MUTATIONS = (
    "slot_call_predicted", "type_call_predicted", "panel_call_predicted",
    "slot_word_sibling", "type_row_sibling", "panel_id_sibling",
    "panel_mode_sibling", "panel_stack_word", "inventory_offset_sibling",
    "inventory_from_sibling", "returned_zero", "returned_incoming",
    "returned_item", "returned_type", "site_sibling", "stale_site_dropped",
    "pushed_word_dropped", "pushed_word_wrong", "pushed_word_sibling",
    "frame_word_written", "player_written", "esp_plain", "esp_cleans",
    "ebp_not_kept", "ebx_not_kept", "esi_not_kept", "edi_not_kept",
)
KEYS = ("frame", "players", "events", "esp", "eax", "ebp", "ebx", "esi", "edi")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = plan(case, mutation)
        for key in KEYS:
            if got[key] != want[key]:
                return (f"case {number} FUN_00468f00 slot8_item_panel "
                        f"inputs={case!r} {key}: got={short(got[key])!r} "
                        f"want={short(want[key])!r}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_00468f00 slot8_item_panel did not "
                    f"return: eip={got['eip']:08x}")
    return None


def short(value):
    """An image is too long to print: show the dwords that differ from the
    sentinel."""
    if isinstance(value, bytes):
        words = struct.unpack("<%dI" % (len(value) // 4), value)
        return tuple(f"{i}:{w:08x}" for i, w in enumerate(words) if w != SENTINEL)
    if isinstance(value, tuple) and value and isinstance(value[0], bytes):
        return tuple(short(part) for part in value)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    ran = max(args.count, len(fixed_cases()))
    print(f"ok: {ran} cases for FUN_00468f00 slot8_item_panel")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00468f00.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()