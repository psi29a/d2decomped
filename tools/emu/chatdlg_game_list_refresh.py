# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00442C20 (chatdlg_game_list_refresh) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_game_list_refresh.py \
        --exe /path/to/game.exe --mutation-check

# gaps-runs: 00442c20

FUN_00442C20 (`0x442c20..0x442dc5`) redraws the game-list box of the chat
dialog from a snapshot of the published-games table (chatdlg.md's status-0x33
redraw): it keeps the selected name and the top row, shows each game's name in
the list and, on a realm only, its player count in column 1.

The control at `DAT_00798bc0` (a kind-4 text box), a second box at
`DAT_00798bc4`, the entry count at `DAT_00798ccc` and its mirror
`DAT_00798cc8`, the source table at `0x77bdc8` (0x3b-byte entries: name at
+1, description at +0x11, player count word at +0x31; chatdlg.md) and the
snapshot at `0x78a440` are all read from game.exe data.

    control = [DAT_00798bc0]; a null control returns at once, touching nothing
    saved = FUN_004fbb30(control)      ; the kept selected line's wide text or 0
    if saved: FUN_00526f70 runs for real — narrows at most 0xff words of the
              wide text into a 256-byte frame buffer, ret 4, self-contained
    top = FUN_004fb950(control)        ; the kept top row, stored in the frame
    FUN_004fb6a0 runs for control then for [DAT_00798bc4]   ; clear both lists
    count = [DAT_00798ccc]; [DAT_00798cc8] = count; a zero count returns —
    no set_top at all on that path
    FUN_00449b30 (realm_peer_name) answers R; the off-realm flag is (R == 0)
    memcpy(0x78a440, 0x77bdc8, count*0x3b) runs for real via 0x6829c0
    per entry: FUN_004fcf80(box, name); row = FUN_004fbd20(box); and on a
    realm only, __itoa(count word at +0x31 movzx'd — unsigned) into the frame
    then FUN_004fcd40(box, digits, line=row, col=1)
    with no saved name: FUN_004fba30(box, 0) restores row 0 and returns
    else every snapshot name is compared byte-pair-wise (plain string equality)
    with the narrowed kept text; the FIRST equal entry selects it through
    FUN_004fb9d0(box, i), then FUN_004fba30(box, top); a miss falls to the
    same set_top

## The oracle

Each case plants the globals, the source entries (names NUL-terminated within
their 0x3b bytes, filler after, the count word at +0x31) and the kept wide text
at an allocated address. Every helper is hooked and logs its control word, the
C text it was handed and its stack arguments; realm_peer_name answers a scripted
word so the on/off-realm branch is data. The narrowing helper (0x526f70), the
memcpy (0x6829c0) and __itoa (0x687605 over 0x6875c5) run for real — all three
are self-contained CRT code; their results are read back through the hooked
calls and the snapshot memory. Twelve fixed cases cover the null control
(touches nothing), a zero count (no set_top), the count mirror word, a null
kept text (set_top 0 instead of searching), the realm branch inverted, a player
count above 0x7fff (unsigned digits), a 0x40 stride where 0x3b belongs, two
equal names (the first is selected), a match at entry 0 only (the search does
start at 0), the kept top dropped after a select, the second box not cleared
and the row re-derived from the loop index instead of FUN_004fbd20; random
padding varies every input. The comparison is the ordered event log, the post
call ESP, `DAT_00798cc8` and the copied snapshot bytes. Each defect diverges on
a fixed case. d2d ports this redraw in components/game/ui/chatdlg code.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, \
    UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x442C20
BOX_MAIN = 0x798BC0               # DAT_00798bc0, the game-list box (kind 4)
BOX_EXTRA = 0x798BC4              # a second box cleared beside it
CNT_COPY = 0x798CC8               # the count mirror the redraw writes
CNT_SRC = 0x798CCC                # the published-entry count
SRC_TABLE = 0x77BDC8              # the published entries, 0x3b bytes each
SNAPSHOT = 0x78A440               # where they are copied for the redraw
STRIDE = 0x3B
NAME_OFF = 1                      # the name starts at +1 (chatdlg.md)
COUNTS_OFF = 0x31                 # the player-count word (chatdlg.md)

SAVED_Q = 0x4FBB30                # kept line's wide text, or 0; register call
TOP_GET = 0x4FB950                # the kept top row of the box
LINE_CLEAR = 0x4FB6A0             # clear a kind-4 box's lines
REALM_Q = 0x449B30                # realm_peer_name; nonzero answers = on realm
ADD_ROW = 0x4FCF80                # textlist add: (box control, C name)
LAST_ROW = 0x4FBD20               # the last row's index of a box
SET_NARROW = 0x4FCD40             # (box control, C text, line, col), ret 8
SELECT = 0x4FB9D0                 # set the selected row: (box, index)
SET_TOP = 0x4FBA30                # set the top row: (box, value)

CALL_LIMIT = 60000
MASK = 0xFFFFFFFF
OLD_COUNT = 0x00E7E7F1            # the stale mirror word before a run
REALM_ON = 0x006DCC90             # a nonzero realm answer: a peer name exists
BOX4_WORD = 0x005A0004            # the second box's planted control word
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
TEXT_CAP = 80                     # how far a hooked call reads for its C text

CLAIMS = ("null_control_touches_state", "count_zero_sets_top",
          "count_copy_skipped", "saved_null_keeps_top", "realm_flag_inverted",
          "player_count_signed", "wrong_stride_0x40",
          "select_last_match_not_first", "match_search_starts_at_one",
          "top_dropped_on_restore", "second_box_not_cleared",
          "narrow_line_is_loop_index")

mutation = None


class CaseFailure(Exception):
    pass


def entry_blob(name, counts_word):
    """The planted 0x3b bytes of one entry: a NUL-terminated name at +1, a
    filler pattern after it and the player-count word at +0x31."""
    blob = bytearray(STRIDE)
    blob[NAME_OFF:NAME_OFF + len(name)] = name
    for off in range(NAME_OFF + len(name) + 1, COUNTS_OFF):
        blob[off] = 0x50 + (off & 0xF)
    blob[COUNTS_OFF] = counts_word & 0xFF
    blob[COUNTS_OFF + 1] = (counts_word >> 8) & 0xFF
    return bytes(blob)


def cstring_at(data, start):
    """The C text at start in a byte string, up to its NUL or the end."""
    end = data.find(b"\x00", start)
    if end < 0:
        return data[start:]
    return data[start:end]


def narrow_model(text):
    """What FUN_00526f70 leaves in the frame buffer for a planted text: at most
    n-1 = 0xff words copied while they are nonzero, NUL-terminated."""
    out = bytearray()
    for byte in text:
        if len(out) >= STRIDE - 1:
            break
        out.append(byte)
    return bytes(out)


def fixed_specs():
    """The twelve shapes, each diverging on one planted defect."""
    return [
        {"control": 0, "box4": BOX4_WORD, "count": 2, "names": [b"GameA", b"GameB"],
         "counts": [3, 4], "saved": b"GameA", "top": 2, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 0, "names": [], "counts": [],
         "saved": b"Ghost", "top": 2, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 1, "names": [b"Alone"],
         "counts": [5], "saved": b"Nope", "top": 3, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"X1", b"X2"],
         "counts": [1, 2], "saved": None, "top": 3, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 1, "names": [b"Solo"],
         "counts": [7], "saved": b"Solo", "top": 1, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"P1", b"P2"],
         "counts": [0xC0DE, 0x8000], "saved": None, "top": 2, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"Alpha", b"Beta"],
         "counts": [11, 12], "saved": b"Gamma", "top": 1, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"Dup", b"Dup"],
         "counts": [1, 1], "saved": b"Dup", "top": 4, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"First", b"Second"],
         "counts": [1, 2], "saved": b"First", "top": 2, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"Only", b"Keep"],
         "counts": [3, 4], "saved": b"Only", "top": 5, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 1, "names": [b"One"],
         "counts": [9], "saved": None, "top": 1, "realm": REALM_ON},
        {"control": None, "box4": BOX4_WORD, "count": 2, "names": [b"A", b"B"],
         "counts": [0, 0xFFFF], "saved": None, "top": 0, "realm": REALM_ON,
         "rows": [7, 2]},
    ]


def random_spec(rnd):
    """Random redraws: null or real controls, zero to six entries, names from a
    small pool with duplicates and empties now and then, kept texts that match,
    miss or are empty, on- and off-realm answers."""
    pool = [b"Arena", b"Game", b"Trap", b"Chaos", b"", b"N", b"Sanctuary"]
    count = rnd.choice([0, 1, 1, 2, 2, 3, rnd.randrange(0, 7)])
    names = [rnd.choice(pool + [bytes([rnd.randrange(65, 91)]) * 2])]
    for _ in range(count - 1):
        names.append(rnd.choice(pool))
    if count == 0:
        names = []
    counts = [rnd.choice([rnd.randrange(0, 100), rnd.randrange(0, 0x10000),
                          rnd.randrange(0x8000, 0x10000)]) for _ in range(count)]
    saved = None
    pick = rnd.random()
    if pick < 0.5 and names:
        saved = rnd.choice(names)
    elif pick < 0.6:
        saved = b""
    top = rnd.choice([rnd.randrange(0, 8), -1, 0])
    return {"control": None if rnd.random() < 0.85 else 0,
            "box4": rnd.choice([BOX4_WORD, BOX4_WORD, 0]),
            "count": count, "names": names, "counts": counts, "saved": saved,
            "top": top & MASK,
            "realm": rnd.choice([REALM_ON, REALM_ON, 0]),
            "rows": None if rnd.random() < 0.5 else
                    [rnd.randrange(0, 9) for _ in range(count)]}


def flow(spec, ctrl):
    """The model's ordered events and end state for a valid control value."""
    blobs = [entry_blob(name, word)
             for name, word in zip(spec["names"], spec["counts"], strict=True)]
    snap = b"".join(blobs)
    names = [cstring_at(blob, NAME_OFF) for blob in blobs]
    rows = spec.get("rows") or list(range(len(names)))
    count = spec["count"]
    top = spec["top"] & MASK
    events = [("saved_query", ctrl), ("top_get", ctrl), ("line_clear", ctrl)]
    if mutation != "second_box_not_cleared":
        events.append(("line_clear", spec["box4"] & MASK))
    end = {"count_word": OLD_COUNT if mutation == "count_copy_skipped" else count,
           "snapshot": snap}
    if count == 0:
        if mutation == "count_zero_sets_top":
            events.append(("set_top", ctrl, top))
        return events, end
    events.append(("realm",))
    on_realm = spec["realm"] != 0
    if mutation == "realm_flag_inverted":
        on_realm = not on_realm
    for index in range(count):
        name = names[index]
        if mutation == "wrong_stride_0x40":
            name = cstring_at(snap, index * 0x40 + NAME_OFF)
        events.append(("add_row", ctrl, name))
        line = index if mutation == "narrow_line_is_loop_index" else rows[index]
        if on_realm:
            word = spec["counts"][index] & 0xFFFF
            digits = str(word)
            if mutation == "player_count_signed":
                digits = str(word - 0x10000 if word >= 0x8000 else word)
            events.append(("set_narrow", ctrl, digits.encode(), line & MASK, 1))
    saved = spec["saved"]
    if saved is None:
        value = top if mutation == "saved_null_keeps_top" else 0
        return events + [("set_top", ctrl, value)], end
    kept = narrow_model(saved)
    first = 1 if mutation == "match_search_starts_at_one" else 0
    matches = [index for index in range(first, count) if names[index] == kept]
    last_first = mutation == "select_last_match_not_first"
    if matches:
        selected = matches[-1] if last_first else matches[0]
        events.append(("select", ctrl, selected & MASK))
        value = 0 if mutation == "top_dropped_on_restore" else top
    else:
        value = top
    return events + [("set_top", ctrl, value)], end


def plan(spec, control):
    """The full expectation for one resolved control word under the mutation."""
    control &= MASK
    if control == 0 and mutation != "null_control_touches_state":
        return [], {"count_word": OLD_COUNT,
                    "snapshot": b"\x00" * (spec["count"] * STRIDE)}
    return flow(spec, control)


class Rig:
    """One emulator with every helper hooked; the three CRT helpers stay real."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.rows = [0]
        self.saved_ptr = 0
        self.top_ret = 0
        self.realm_ret = 0
        machine.hook(SAVED_Q, self.saved_q, 0)
        machine.hook(TOP_GET, self.top_get, 0)
        machine.hook(LINE_CLEAR, self.line_clear, 0)
        machine.hook(REALM_Q, self.realm_q, 0)
        machine.hook(ADD_ROW, self.add_row, 0)
        machine.hook(LAST_ROW, self.last_row, 0)
        machine.hook(SET_NARROW, self.set_narrow, 2)
        machine.hook(SELECT, self.select, 0)
        machine.hook(SET_TOP, self.set_top, 0)

    def text_at(self, address):
        data = self.machine.mu.mem_read(address, TEXT_CAP)
        return cstring_at(bytes(data), 0)

    def saved_q(self, machine):
        self.log.append(("saved_query", machine.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.saved_ptr

    def top_get(self, machine):
        self.log.append(("top_get", machine.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return self.top_ret

    def line_clear(self, machine):
        self.log.append(("line_clear", machine.mu.reg_read(UC_X86_REG_ECX) & MASK))
        return 0

    def realm_q(self, machine):
        self.log.append(("realm",))
        return self.realm_ret

    def add_row(self, machine):
        text = self.text_at(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("add_row", machine.mu.reg_read(UC_X86_REG_ECX) & MASK, text))
        return 0

    def last_row(self, machine):
        # the add for this entry is already logged: the queried index is one less
        index = sum(1 for event in self.log if event[0] == "add_row") - 1
        return self.rows[max(index, 0)] & MASK

    def set_narrow(self, machine):
        text = self.text_at(machine.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("set_narrow", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                         text, machine.arg(0) & MASK, machine.arg(1) & MASK))
        return 0

    def select(self, machine):
        self.log.append(("select", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                         machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0

    def set_top(self, machine):
        self.log.append(("set_top", machine.mu.reg_read(UC_X86_REG_ECX) & MASK,
                         machine.mu.reg_read(UC_X86_REG_EDX) & MASK))
        return 0


def check_one(machine, rig, spec):
    """Plant one case, run the redraw and compare log, ESP, words and memory."""
    mu = machine.mu
    control = 0 if spec["control"] == 0 else machine.alloc(0x100)
    blobs = b"".join(entry_blob(name, word)
                     for name, word in zip(spec["names"], spec["counts"], strict=True))
    rig.log = []
    rig.rows = spec.get("rows") or list(range(spec["count"]))
    rig.saved_ptr = 0
    if spec["saved"] is not None:
        rig.saved_ptr = machine.alloc(4 * len(spec["saved"]) + 8)
        wide = b"".join(bytes([byte, 0]) for byte in spec["saved"])
        mu.mem_write(rig.saved_ptr, wide + b"\x00\x00")
    rig.top_ret = spec["top"] & MASK
    rig.realm_ret = spec["realm"] & MASK
    machine.w32(BOX_MAIN, control)
    machine.w32(BOX_EXTRA, spec["box4"] & MASK)
    machine.w32(CNT_SRC, spec["count"] & MASK)
    machine.w32(CNT_COPY, OLD_COUNT)
    mu.mem_write(SRC_TABLE, blobs)
    mu.mem_write(SNAPSHOT, b"\x00" * max(len(blobs), 1))
    machine.call(FUNC, limit=CALL_LIMIT)

    events, end = plan(spec, control)
    if tuple(rig.log) != tuple(events):
        raise CaseFailure(f"log {rig.log}, expected {events}")
    esp = mu.reg_read(UC_X86_REG_ESP)
    if esp != SP_INIT:
        raise CaseFailure(f"post-call ESP {esp:#x}, expected {SP_INIT:#x}")
    got = machine.r32(CNT_COPY)
    if got != end["count_word"]:
        raise CaseFailure(f"{CNT_COPY:#x} is {got:#x}, expected {end['count_word']:#x}")
    length = len(end["snapshot"])
    if length and bytes(mu.mem_read(SNAPSHOT, length)) != end["snapshot"]:
        raise CaseFailure("the snapshot memory holds different bytes")


def check(machine, count, seed):
    """Run the fixed specs and random padding up to count on one rig."""
    state = {"rig": Rig(machine), "rnd": random.Random(seed)}
    specs = fixed_specs()
    while len(specs) < count:
        specs.append(random_spec(state["rnd"]))
    for spec in specs:
        check_one(machine, state["rig"], spec)
    return len(specs)


def main():
    """Parse the arguments, verify the exe and run (with --mutation-check, then
    each planted defect on a fresh machine)."""
    global mutation
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.exe is None:
        env = os.environ.get("D2_GAME_EXE")
        args.exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    count = max(args.count, len(fixed_specs()))
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {check(emu.Emu(str(args.exe)), count, args.seed)} cases "
          "for FUN_00442C20 chatdlg_game_list_refresh")
    if args.mutation_check:
        for name in CLAIMS:
            mutation = name
            try:
                check(emu.Emu(str(args.exe)), count, args.seed)
            except CaseFailure as err:
                print(f"caught: {name} ({err})")
            else:
                print(f"NOT CAUGHT: {name}")
                raise SystemExit(1)


if __name__ == "__main__":
    main()