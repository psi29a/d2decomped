# SPDX-License-Identifier: GPL-3.0-or-later
r"""packet_saved_item_to_cursor against game.exe (FUN_004c20b0).

    cd tools/emu
    (ulimit -v 8000000; timeout 300 .venv/bin/python -u packet_saved_item_to_cursor.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004c20b0

FUN_004c20b0 (items.md "Remaining UNIT/Item.cpp routines": it "parses a
saved-item packet, requires the local player and inventory, creates an item
with `004c0f20`, assigns it as the cursor item ... asserts at lines `0xb0c` /
`0xb13`") is __fastcall on ECX a record whose +2 byte is a size and whose +4
dword is a unit id; plain RET, no stack words of its own. Its one caller is
FUN_0045eb10 (game-calls.tsv).

Flow from the disassembly (0x4c20b0..0x4c214e):

- saved_item_header_60 FUN_0062e410 runs with four words - the +8 data block,
  the size byte minus 8 as a 32-bit value, 0 and the frame buffer - and pops
  its own words (ret 0x10); its answer is not read.
- client_player FUN_00463dd0 answers the local player; zero takes the abort
  trio (FUN_00408090 line 0xb0c, FUN_00408a60 over DAT_006cc837, then
  exit(-1) and no return).
- client_unit_find FUN_00463990 (ECX the id, EDX 4); a non-zero answer makes
  unit_remove_table_a FUN_00465ee0 run with the same two registers, dropping
  any earlier unit of that id.
- The item is created by FUN_004c0f20 (EAX the buffer, three zero stack words,
  ret 0xc). A null inventory - [player + 0x60] - takes the same trio at line
  0xb13 after the creation; otherwise inv_set_cursor_item FUN_0063c180 puts
  the new item on that inventory's cursor (ret 8).
- The tail re-sets the cursor: the getter FUN_0063c1e0 (one word, the
  inventory) feeds thiscall FUN_00468070 in ECX.

Every callee is replaced and records its call: the stack words at each hook
plus the register inputs (ECX/EDX on the fastcalls, EAX into the item
constructor, EBX the packet record into that constructor, ECX into the cursor
store). machine.call pushes RET_MAGIC and
clears EBP, so the frame sits at a fixed place on every run and the buffer
address is a known constant; the observables are that event list, the final
EAX, ESP and EIP, and the untouched record and player blocks. Ten mutants -
`size_word_wrong`, `data_pointer_off`, `player_lookup_dropped`,
`remove_type_wrong`, `remove_gate_inverted`, `create_word_set`,
`cursor_args_swapped`, `store_word_wrong`, `inv_null_test_inverted` and
`line_constants_swapped` - each diverge on a fixed case (the self-check proves
it) and are caught at the default count and at `--count 1`. Checks game.exe
only: d2d has no counterpart of this handler yet.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4C20B0                  # __fastcall on the record, plain RET
HEADER = 0x62E410                # saved_item_header_60: four words, ret 0x10
CLIENT_PLAYER = 0x463DD0         # the local player getter, no stack words
UNIT_FIND = 0x463990             # client_unit_find: ECX id, EDX type
TABLE_REMOVE = 0x465EE0          # unit_remove_table_a: ECX id, EDX type
ITEM_CREATE = 0x4C0F20           # the item constructor: EAX a buffer, three words, ret 0xc
SET_CURSOR = 0x63C180            # inv_set_cursor_item: inventory and item, ret 8
CURSOR_GET = 0x63C1E0            # the cursor getter: one word, ret 4
CURSOR_STORE = 0x468070          # thiscall on ECX: re-sets the client's cursor item
ASSERT_CALLER = 0x408090         # hands back its call site; the line word stays for the caller
DIAGNOSTIC = 0x408A60            # the internal-error report, plain RET
EXIT = 0x681E09                  # exit(-1), does not return

LINE_PLAYER_NULL = 0xB0C         # Item.cpp asserts when client_player() is null
LINE_INVENTORY_NULL = 0xB13      # ... and when the player has no inventory (+0x60)
EMPTY_STRING = 0x6CC837          # DAT_006cc837, a single NUL byte

HEADER_ANSWER = 0x5A5AA5A5       # what the header stub answers (never read back)
CALLER_RETURN = 0xF00DBEEF       # what the caller-address stub answers
STORE_ANSWER = 0xF00DCAFE        # what the cursor-store stub answers; the final EAX

SIZE_OFFSET = 0x2                # the record's size byte
ID_OFFSET = 0x4                  # the record's unit id
INVENTORY_OFFSET = 0x60          # player +0x60, its inventory pointer
DATA_OFFSET = 0x8                # the saved-item data starts at record +8
REC_BLOCK = 0x10                 # the record block the oracle builds
PLAYER_BLOCK = 0x80              # the fake player block
KEEP = 0xA5A5A5A5                # the preset of the blocks' other words
MASK = 0xFFFFFFFF

# call() writes RET_MAGIC at BASE - 4 and clears EBP, so FUN_004c20b0's frame
# lands at a fixed place: PUSH EBP puts EBP at BASE - 8 and the buffer is
# [EBP - 0x18]. The model predicts that exact address as a stack word.
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
BUFFER = BASE - 0x20             # &[EBP - 0x18] inside FUN_004c20b0's frame
ENTRY_SP = BASE - 4              # the return word, no argument


class CaseFailure(Exception):
    pass


class Aborted(Exception):
    """The exit(-1) an assert arm ends on: game.exe does not come back from it."""


class Rig:
    """Hooks every callee of FUN_004c20b0; each hook records its call."""

    def __init__(self, machine):
        self.events = []
        self.case = {}
        self.player = None
        machine.hook(HEADER, self.header, 4)
        machine.hook(CLIENT_PLAYER, self.client_player, 0)
        machine.hook(UNIT_FIND, self.find, 0)
        machine.hook(TABLE_REMOVE, self.remove, 0)
        machine.hook(ITEM_CREATE, self.create, 3)
        machine.hook(SET_CURSOR, self.set_cursor, 2)
        machine.hook(CURSOR_GET, self.cursor_get, 1)
        machine.hook(CURSOR_STORE, self.cursor_store, 0)
        machine.hook(ASSERT_CALLER, self.assert_caller, 0)
        machine.hook(DIAGNOSTIC, self.diagnostic, 0)
        machine.hook(EXIT, self.exit_run, 1)

    def header(self, machine):
        self.events.append(("header", machine.arg(0), machine.arg(1),
                            machine.arg(2), machine.arg(3)))
        return HEADER_ANSWER

    def client_player(self, machine):
        self.events.append(("player",))
        return self.player if self.player is not None else 0

    def find(self, machine):
        self.events.append(("find", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.case["find"] & MASK

    def remove(self, machine):
        self.events.append(("remove", machine.mu.reg_read(UC_X86_REG_ECX),
                            machine.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def create(self, machine):
        self.events.append(("create", machine.mu.reg_read(UC_X86_REG_EAX),
                            machine.mu.reg_read(UC_X86_REG_EBX),
                            machine.arg(0), machine.arg(1), machine.arg(2)))
        return self.case["item"] & MASK

    def set_cursor(self, machine):
        self.events.append(("cursor_set", machine.arg(0), machine.arg(1)))
        return 0

    def cursor_get(self, machine):
        self.events.append(("cursor_get", machine.arg(0)))
        return self.case["cursor"] & MASK

    def cursor_store(self, machine):
        self.events.append(("store", machine.mu.reg_read(UC_X86_REG_ECX)))
        return STORE_ANSWER

    def assert_caller(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return CALLER_RETURN

    def diagnostic(self, machine):
        self.events.append(("report", machine.arg(0), machine.arg(1), machine.arg(2)))
        return 0

    def exit_run(self, machine):
        self.events.append(("exit", machine.arg(0)))
        raise Aborted(machine.arg(0))


def fatal(line):
    """The abort trio of runtime-support.md "The internal-error path"."""
    return [("assert", line), ("report", EMPTY_STRING, CALLER_RETURN, line),
            ("exit", (-1) & MASK)]


def parse(case, ctx, mutation=None):
    """The event list and the final EAX; None when the run ends on exit(-1)."""
    size_word = (case["size"] - 8) & MASK
    data_word = ctx["rec"] + DATA_OFFSET
    if mutation == "size_word_wrong":
        size_word = case["size"] & MASK
    if mutation == "data_pointer_off":
        data_word += 4
    events = [("header", data_word, size_word, 0, BUFFER)]
    if mutation != "player_lookup_dropped":
        events.append(("player",))
    if not case["player"]:
        return events + fatal(LINE_PLAYER_NULL), None
    unit_id = case["id"] & MASK
    events.append(("find", unit_id, 4))
    remove_type = 1 if mutation == "remove_type_wrong" else 4
    if case["find"] or mutation == "remove_gate_inverted":
        events.append(("remove", unit_id, remove_type))
    create_words = (0, 1, 0) if mutation == "create_word_set" else (0, 0, 0)
    events.append(("create", BUFFER, ctx["rec"], *create_words))
    inventory = case["inventory"] & MASK
    if inventory == 0 and mutation != "inv_null_test_inverted":
        line = LINE_PLAYER_NULL if mutation == "line_constants_swapped" else LINE_INVENTORY_NULL
        return events + fatal(line), None
    if inventory == 0:
        # The inverted model treats the null inventory as usable.
        events.append(("cursor_set", 0, case["item"] & MASK))
        events.append(("cursor_get", 0))
        events.append(("store", case["cursor"] & MASK))
        return events, STORE_ANSWER
    cursor_set = ("cursor_set", inventory, case["item"] & MASK)
    if mutation == "cursor_args_swapped":
        cursor_set = ("cursor_set", case["item"] & MASK, inventory)
    events.append(cursor_set)
    events.append(("cursor_get", inventory))
    store_word = 0 if mutation == "store_word_wrong" else case["cursor"] & MASK
    events.append(("store", store_word))
    return events, STORE_ANSWER


def fixed_cases():
    """(size, id, player, inventory, find answer, item, cursor): the full path with a
    removal, the same without one, both assert lines and both size-wrap edges."""
    return [
        {"size": 0x20, "id": 0x5A5A0001, "player": True, "inventory": 0x400010,
         "find": 0xFACE0000, "item": 0x1DEADC0C, "cursor": 0x2BADF00D},
        {"size": 0x10, "id": 0, "player": True, "inventory": 0x400020,
         "find": 0, "item": 0x1DEADC1C, "cursor": 0x5A5AA5A5},
        {"size": 0x03, "id": 0x80000000, "player": False, "inventory": 0,
         "find": 0, "item": 0, "cursor": 0},
        {"size": 0x08, "id": 7, "player": True, "inventory": 0,
         "find": 0xF00DF00D, "item": 0x1DEADC2C, "cursor": 0xF00DBEEF},
        {"size": 0x00, "id": 1, "player": True, "inventory": 0x400030,
         "find": 0xFFFFFFFF, "item": 0x1DEADC3C, "cursor": 1},
    ]


def random_case(rng):
    player = rng.random() < 0.7
    inventory = 0 if (player and rng.random() < 0.3) else rng.choice(
        [rng.getrandbits(32), 0x400000, rng.getrandbits(32) | 1])
    return {
        "size": rng.getrandbits(8),
        "id": rng.choice([0, 1, 0x7F, 0x80, 0xFFFFFFFE, rng.getrandbits(32)]),
        "player": player,
        "inventory": inventory,
        "find": rng.choice([0, 1, rng.getrandbits(32)]),
        "item": rng.choice([0, 1, 0x1DEADC4C, rng.getrandbits(32)]),
        "cursor": rng.choice([0, 1, 0x2BADF00D, rng.getrandbits(32)]),
    }


def describe(case):
    return (f"size={case['size'] & 0xFF:#04x} id={case['id'] & MASK:#x} "
            f"player={case['player']} inventory={case['inventory'] & MASK:#x}")


def build_blocks(machine, case):
    """The preset record (size byte and id planted) and, for a present player,
    the fake player block with its +0x60 word; both come back as baseline bytes."""
    rec = machine.alloc(REC_BLOCK)
    preset = KEEP.to_bytes(4, "little") * (REC_BLOCK // 4)
    machine.mu.mem_write(rec, preset)
    machine.mu.mem_write(rec + SIZE_OFFSET, bytes([case["size"] & 0xFF]))
    machine.w32(rec + ID_OFFSET, case["id"] & MASK)
    rec_before = machine.read(rec, REC_BLOCK)
    player = None
    player_before = b""
    if case["player"]:
        player = machine.alloc(PLAYER_BLOCK)
        machine.mu.mem_write(player, KEEP.to_bytes(4, "little") * (PLAYER_BLOCK // 4))
        machine.w32(player + INVENTORY_OFFSET, case["inventory"] & MASK)
        player_before = machine.read(player, PLAYER_BLOCK)
    return rec, rec_before, player, player_before


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when a claim is given."""
    rig.events = []
    rec, rec_before, player, player_before = build_blocks(machine, case)
    rig.case = case
    rig.player = player
    label = describe(case) + (f" [{mutation}]" if mutation else "")
    want = parse(case, {"rec": rec}, mutation)
    try:
        eax = machine.call(FUNC, ecx=rec, limit=500)
        ended = None
    except Aborted as stop:
        eax, ended = None, stop.args[0]
    if rig.events != want[0]:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want[0]}")
    if want[1] is None:
        if ended != (-1) & MASK:
            raise CaseFailure(f"{label}: the run ended on {ended}, the model says exit(-1)")
    else:
        if ended is not None:
            raise CaseFailure(f"{label}: the run ended on exit({ended:#x}), the model returns")
        if eax != want[1]:
            raise CaseFailure(f"{label}: EAX {eax:#x}, model says {want[1]:#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"{label}: the call did not return")
        sp = machine.mu.reg_read(UC_X86_REG_ESP)
        if sp != ENTRY_SP + 4:
            raise CaseFailure(f"{label}: ESP {sp:#x}, the plain RET wants {ENTRY_SP + 4:#x}")
    if machine.read(rec, REC_BLOCK) != rec_before:
        raise CaseFailure(f"{label}: the record block changed")
    if player is not None and machine.read(player, PLAYER_BLOCK) != player_before:
        raise CaseFailure(f"{label}: the player block changed")


CLAIMS = (
    "size_word_wrong",
    "data_pointer_off",
    "player_lookup_dropped",
    "remove_type_wrong",
    "remove_gate_inverted",
    "create_word_set",
    "cursor_args_swapped",
    "store_word_wrong",
    "inv_null_test_inverted",
    "line_constants_swapped",
)


def main():
    parser = argparse.ArgumentParser(description="the saved-item packet's cursor placement")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} packet_saved_item_to_cursor")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()