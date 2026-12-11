# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004a9690 (skill_button_cell_draw) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python skill_button_cell_draw.py --exe /path/to/game.exe [--count N] [--mutation-check]

# gaps-runs: FUN_004a9690

FUN_004a9690 draws one skill-button cell of the client's HUD. EDX is a record whose +0 word is a
Skills.txt index (re-read as a type for dispatch), ECX is saved and later blitted into the cell,
and six stack words come in: p1 label-helper argument, p2 fallback count, p3 mode source, p4 icon x,
p5 icon y (the bottom edge) and p6 the left-label flag. A negative or out-of-range index ends the
body with no call at all; past those guards the Skills row (+0x194 word) indexes SkillDesc.txt
(base +0xb8c, count +0xb94, stride 0x120), whose entry +7 byte is the icon cel. Inside the cursor
window [p4, p4+0x30] x [p5-0x30, p5], signed and inclusive, the mode quantises from p3 (0 keeps 0,
1 keeps 1, 4 keeps 4, anything else -> 1); outside it the raw p3 is used. The frame's 0x48-byte cell
record is zero-filled through the FUN_00681ef0 thunk, gets {the cel byte at +0, the saved ECX at
+0x34, a zero at +0x40} and goes to the cel renderer FUN_004f64b0 as (&record, x, y, -1, 5, mode).
The hotkey-label helper FUN_004a8ed0 (left) or FUN_004a9300 (right) takes p1. Then the client's
player (FUN_00463dd0) contributes a charge count: type 2 reads its wielded item via FUN_0063bef0,
type 4 compares that answer against both hands' items (FUN_0063bde0 over slots 4 and 5) and keeps
the other hand when they match; either path then needs the item_type test (FUN_00629bb0 with 0x2d),
throwable (FUN_0062ba80) and stackable (FUN_006289f0) truthy before reading stat 0x46 through
FUN_00625480. When any gate fails the tail FUN_004a9260 draws p2 instead; it takes (p4, p5) on the
stack and the count in ECX either way. The function's own EAX at RET is dead (epilogue only pops).
Only call site FUN_00496be0 (which skill_buttons_draw FUN_00496cf0 runs per ui-module-frontier.md);
docs/research/re/skill-button-cell-draw.md. Without --exe, $D2_MPQ_DIR/bin/game.exe. `--count N`
runs the first N cases (case 0 is a full left-label type-4 success chain whose values distinguish
every mutant); `--mutation-check` breaks the model one defect at a time and requires each to fail.
"""
import argparse
import hashlib
import os
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUN = 0x4A9690
CURSOR_X_GET, CURSOR_Y_GET = 0x468730, 0x468740    # no args; each returns one cursor word
ZERO_FILL = 0x681EF0               # bare RET thunk; the caller adds 0xc (nstack 0), the stub fills
RENDERER = 0x4F64B0                # cel renderer: (&record, x, y, -1, 5, mode), nstack 6
LABEL_LEFT, LABEL_RIGHT = 0x4A8ED0, 0x4A9300      # hotkey-label helpers, one stack word each (ret 4)
CLIENT_PLAYER = 0x463DD0           # no args; returns the client's own player ([0x7a6a70])
WIELD_LOOKUP = 0x63BEF0            # inv -> its wielded item, or 0; one stack word
SLOT_ITEM = 0x63BDE0               # (inv, slot) -> the item there, or 0; two stack words
ITEM_TYPE = 0x629BB0               # (item, type) -> a truthy answer when the kind matches
THROWABLE, STACKABLE = 0x62BA80, 0x6289F0         # (item), one stack word each
UNIT_STAT = 0x625480               # unit_stat_value(unit, id, layer): three stack words
NUM_DRAW = 0x4A9260                # draws the count (ECX) at (stack x, stack y); ret 8
TABLES = 0x744304                  # sgptDataTables: one fake struct feeds both lookups
SKILL_BASE, SKILL_COUNT = 0xB98, 0xBA0            # Skills.txt rows and count
SD_BASE, SD_COUNT = 0xB8C, 0xB94                  # SkillDesc.txt rows and count
SKILL_STRIDE, SD_STRIDE = 0x23C, 0x120            # row strides (the body's idx*9<<5 for SkillDesc)
FILL_BYTES = 0x48                   # the cell record the body zeroes on its frame
WINDOW = 0x30                       # icon hit box [p4, p4+0x30] x [p5-0x30, p5], signed inclusive
CURSOR_X_RET, CURSOR_Y_RET = 0x1234, 0x5678       # the scripted cursor reads
ECX_ARG = 0xAABBCCDD                # the saved entry ECX: the cell's +0x34 word when blitted
STAT_ID, ITEM_TYPE_ID = 0x46, 0x2D                 # the charge stat and the usable-type test id
MUTATIONS = ("label-side-inverted", "mode-raw-always", "count-fallback-only", "hand-pick-swapped", "xy-swapped")
mutation = None


def quantised(m):
    """The mode the body picks from p3 inside the window: 0, 1 and 4 keep; anything else -> 1."""
    if m in (0, 1, 4):
        return m & 0xFFFFFFFF
    return 1


def inside_window(case):
    """The cursor test at 0x4a970d..0x4a9727: signed and inclusive on both edges."""
    p4, p5 = case["p4"], case["p5"]
    return (p4 <= CURSOR_X_RET <= p4 + WINDOW) and (p5 - WINDOW <= CURSOR_Y_RET <= p5)


def mode_for(case):
    m = case["m"] & 0xFFFFFFFF
    if mutation == "mode-raw-always":
        return m                                       # the mutant skips the quantisation entirely
    return quantised(m) if inside_window(case) else m


def icon_row_ok(case, skill_count, sd_count):
    """The guards at 0x4a96a1..0x4a96f4: signed index, both bounds; None marks an early bail."""
    ident = case["id"] & 0xFFFFFFFF
    if ident >= 0x80000000 or ident >= skill_count:
        return None                                    # MOVSX sign test and the Skills bound
    if case["desc"] < 0 or case["desc"] >= sd_count:
        return None                                    # the SkillDesc index guards
    return ident


def hand_pick(case, wielded, s4, s5):
    """The type-4 pick at 0x4a97de..0x4a9826: slot 5's answer when slot 4 matches the wielded."""
    if mutation == "hand-pick-swapped":
        return s4 if wielded == s4 else s5
    return s5 if wielded == s4 else s4


def model(case, answers):
    """FUN_004a9690's event list; answers carries the resolved player/inventory/hand pointers."""
    inv = answers["inv"]
    if icon_row_ok(case, SKILL_COUNT, SD_COUNT) is None:
        return []                                      # every guard jumps to the epilogue; no call yet
    events = [("fill", 0, FILL_BYTES)]                 # the thunk zeroes the frame cell; stub fills it
    render_xy = (case["p5"], case["p4"]) if mutation == "xy-swapped" else (case["p4"], case["p5"])
    events.append(("render", case["cel"], ECX_ARG & 0xFFFFFFFF, render_xy[0], render_xy[1], mode_for(case)))
    label_side = ("label_left", case["p1"]) if case["left"] else ("label_right", case["p1"])
    if mutation == "label-side-inverted":              # the mutant picks the other side's drawer
        label_side = ("label_right", case["p1"]) if case["left"] else ("label_left", case["p1"])
    events.append(label_side)
    count = None                                       # the charge count; None keeps the tail on p2
    if answers["player"] and case["inv"]:
        ident = case["id"] & 0xFFFFFFFF
        wielded = answers["wield"] & 0xFFFFFFFF
        s4, s5 = answers["slots"][4], answers["slots"][5]
        if ident == 4:                                 # 0x4a97d5: compare both hands before picking
            events += [("wield", inv, wielded), ("slot_item", inv, 4, s4), ("slot_item", inv, 5, s5)]
            item = hand_pick(case, wielded, s4, s5)
            if item:
                kind_ok = case["kind_ans"] & 0xFFFFFFFF
                events.append(("item_type", item, ITEM_TYPE_ID, kind_ok))
                throws_ok = case["throwable_ans"] & 0xFFFFFFFF
                if kind_ok:
                    events.append(("throwable", item, throws_ok))
                    stacks_ok = case["stackable_ans"] & 0xFFFFFFFF
                    if throws_ok:                      # a falsy throwable test skips the stackable read too
                        events.append(("stackable", item, stacks_ok))
                        if stacks_ok:
                            count = case["stat_ans"] & 0xFFFFFFFF
                            events.append(("stat_value", item, STAT_ID, 0, count))
        elif ident == 2:                               # 0x4a9828: the wielded item alone (no kind test)
            events.append(("wield", inv, wielded))     # the lookup runs before its null test
            if wielded:
                throws_ok = case["throwable_ans"] & 0xFFFFFFFF
                events.append(("throwable", wielded, throws_ok))
                stacks_ok = case["stackable_ans"] & 0xFFFFFFFF
                if throws_ok:                          # a falsy throwable test skips the stackable read too
                    events.append(("stackable", wielded, stacks_ok))
                    if stacks_ok:
                        count = case["stat_ans"] & 0xFFFFFFFF
                        events.append(("stat_value", wielded, STAT_ID, 0, count))
    if mutation == "count-fallback-only":
        count = None                                   # the mutant always draws the fallback word
    used = case["p2"] & 0xFFFFFFFF if count is None else count
    events.append(("numdraw", case["p4"] & 0xFFFFFFFF, case["p5"] & 0xFFFFFFFF, used))
    return events


def ordered_cases():
    """Case 0 first (full left-label type-4 success); then the sweeps and the gates."""
    base = {"id": 4, "desc": 3, "cel": 0xC1, "left": 1, "m": 7, "p1": 0x3333, "p2": 9,
            "p4": 0x1210, "p5": 0x56A0,                # the default cursor (0x1234, 0x5678) is inside
            "player": True, "inv": True, "wield": None, "s4": None, "s5": None,
            "kind_ans": 1, "throwable_ans": 1, "stackable_ans": 1, "stat_ans": 3}
    base.update({"wield": "item_s4", "s4": "item_s4", "s5": "item_s5"})   # case 0: a == s4 keeps slot 5's item
    cases = [dict(base)]                               # 0: a == s4 keeps slot 5's item, stat != p2
    for m in (0, 1, 4, 2):                             # the quantisation table inside the window
        cases.append(dict(base, m=m))
    cases += [
        dict(base, p4=CURSOR_X_RET),                   # x on the left edge: still inside
        dict(base, p5=CURSOR_Y_RET),                   # cursor y on the bottom edge: still inside
        dict(base, p4=0x1000),                         # x past the right edge: raw mode outside
        dict(base, p5=CURSOR_Y_RET - 1),               # y above the window's top edge: raw too
        dict(base, left=0),                            # the right label helper instead
        dict(base, id=-1),                             # the signed guard bails with no calls
        dict(base, id=SKILL_COUNT + 3),                # the Skills bound bails
        dict(base, desc=-1),                           # a negative SkillDesc index bails
        dict(base, desc=SD_COUNT),                     # the SkillDesc bound bails
        dict(base, id=7),                              # a valid icon but neither type: fallback count
        dict(base, player=False),                      # no client player: fallback count
        dict(base, inv=False),                         # player without an inventory: fallback count
        dict(base, wield="item_w"),                    # a != s4 keeps slot 4's item
        dict(base, wield=None, s4=None, s5=None),      # all hand answers null: the pick is null
        dict(base, wield="item_w", s4=None),           # the picked slot (4) holds nothing
        dict(base, kind_ans=0),                        # the type test fails before throwable
        dict(base, throwable_ans=0),                   # not throwable: no stackable/stat reads
        dict(base, stackable_ans=0),                   # not stackable: no stat read
        dict(base, id=2),                              # the wielded-item path: success chain
        dict(base, id=2, wield=None),                  # type 2 with a null item: fallback
        dict(base, id=2, throwable_ans=0),             # type 2 not throwable: fallback
        dict(base, id=2, stackable_ans=0),             # type 2 not stackable: fallback
    ]
    return cases


def run(exe, count):
    """FUN_004a9690 over the case list; returns the number of cases run."""
    machine = emu.Emu(exe)
    obj = machine.alloc(0x10)                          # the record: its +0 word is the index/type
    player = machine.alloc(0x80)                      # +0x60 points at the inventory, or null
    inv = machine.alloc(0x40)                         # opaque; the hooks answer from scripts
    items = {4: machine.alloc(0x10), 5: machine.alloc(0x10)}   # slot 4/5 answers (the pick compares)
    wielded_item = machine.alloc(0x10)                # the FUN_0063bef0 answer when scripted apart
    tables = machine.alloc(0xC000, zero=True)         # one fake struct for both table lookups
    machine.w32(TABLES, tables)
    machine.w32(tables + SKILL_COUNT, 16)             # counts: the body range-checks both indices
    machine.w32(tables + SD_COUNT, 16)
    skill_rows = tables + 0x4000                      # row arrays kept away from the struct's fields
    sd_rows = skill_rows + 16 * SKILL_STRIDE
    machine.w32(tables + SKILL_BASE, skill_rows)
    machine.w32(tables + SD_BASE, sd_rows)
    script = {}                                       # per-case scripted answers for the hooks
    events = []                                       # the hook closures append to this list

    def resolve(case, name):
        """A case field like "item_s4" becomes its fake pointer, or None -> 0."""
        return {"item_w": wielded_item, "item_s4": items[4], "item_s5": items[5]}.get(name, 0)

    def cursor_x(current):
        """FUN_00468730: scripted cursor x; the real one reads DAT_0x7a6ab0."""
        return CURSOR_X_RET & 0xFFFFFFFF

    def cursor_y(current):
        """FUN_00468740: scripted cursor y; the real one reads DAT_0x7a6aac."""
        return CURSOR_Y_RET & 0xFFFFFFFF

    def zero_fill(current):
        """FUN_00681ef0 zeroes dst..dst+n; bare RET, so the caller's ADD ESP keeps the balance."""
        if current.arg(1) != 0 or current.arg(2) != FILL_BYTES:
            raise AssertionError("the fill thunk got unexpected val/n")
        events.append(("fill", current.arg(1), current.arg(2)))
        machine.mu.mem_write(current.arg(0), b"\0" * FILL_BYTES)   # the stub performs the fill in Python
        return 0

    def render(current):
        """FUN_004f64b0: (&record, x, y, -1, 5, mode); reads the filled cell back."""
        if (current.arg(3), current.arg(4)) != (0xFFFFFFFF, 5):
            raise AssertionError("the renderer got unexpected constant words")
        rec = current.arg(0)
        cel = struct.unpack("<B", machine.read(rec, 1))[0]
        events.append(("render", cel, machine.r32(rec + 0x34), current.arg(1), current.arg(2), current.arg(5)))
        return 1

    def label_left(current):
        """FUN_004a8ed0: one stack word (p1); the left hotkey-label drawer."""
        if current.arg(0) != script["p1"]:
            raise AssertionError("the left label call got unexpected arguments")
        events.append(("label_left", current.arg(0)))
        return 1

    def label_right(current):
        """FUN_004a9300: one stack word (p1); the right hotkey-label drawer."""
        if current.arg(0) != script["p1"]:
            raise AssertionError("the right label call got unexpected arguments")
        events.append(("label_right", current.arg(0)))
        return 1

    def client_player(current):
        """FUN_00463dd0: no args; the scripted player (a null one takes the fallback tail)."""
        return script["player"]

    def wield_lookup(current):
        """FUN_0063bef0(inv): the case's wielded answer, or 0."""
        if current.arg(0) != inv:
            raise AssertionError("the wield lookup not on the fake inventory")
        events.append(("wield", inv, script["wield"]))
        return script["wield"]

    def slot_item(current):
        """FUN_0063bde0(inv, slot): the case's item in that hand, or 0."""
        if current.arg(0) != inv:
            raise AssertionError("the slot get not on the fake inventory")
        events.append(("slot_item", inv, current.arg(1), script["slots"][current.arg(1)]))
        return script["slots"][current.arg(1)]

    def item_type(current):
        """FUN_00629bb0(item, 0x2d): the case's type-test answer."""
        if current.arg(1) != ITEM_TYPE_ID:
            raise AssertionError("the type test got unexpected id")
        events.append(("item_type", current.arg(0), current.arg(1), script["kind"]))
        return script["kind"]

    def throwable(current):
        """FUN_0062ba80(item): the case's throwable answer."""
        events.append(("throwable", current.arg(0), script["throws"]))
        return script["throws"]

    def stackable(current):
        """FUN_006289f0(item): the case's stackable answer."""
        events.append(("stackable", current.arg(0), script["stacks"]))
        return script["stacks"]

    def unit_stat(current):
        """unit_stat_value(unit, 0x46, 0): the scripted count."""
        if (current.arg(1), current.arg(2)) != (STAT_ID, 0):
            raise AssertionError("the stat read got unexpected id/layer")
        events.append(("stat_value", current.arg(0), STAT_ID, 0, script["stat"]))
        return script["stat"]

    def num_draw(current):
        """FUN_004a9260: (stack x, stack y) plus the count in ECX."""
        events.append(("numdraw", current.arg(0), current.arg(1),
                       machine.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF))
        return 1

    machine.hook(CURSOR_X_GET, cursor_x, 0)
    machine.hook(CURSOR_Y_GET, cursor_y, 0)
    machine.hook(ZERO_FILL, zero_fill, 0)
    machine.hook(RENDERER, render, 6)
    machine.hook(LABEL_LEFT, label_left, 1)
    machine.hook(LABEL_RIGHT, label_right, 1)
    machine.hook(CLIENT_PLAYER, client_player, 0)
    machine.hook(WIELD_LOOKUP, wield_lookup, 1)
    machine.hook(SLOT_ITEM, slot_item, 2)
    machine.hook(ITEM_TYPE, item_type, 2)
    machine.hook(THROWABLE, throwable, 1)
    machine.hook(STACKABLE, stackable, 1)
    machine.hook(UNIT_STAT, unit_stat, 3)
    machine.hook(NUM_DRAW, num_draw, 2)

    run_count = 0
    for case in ordered_cases()[:count or None]:
        events.clear()
        script.update({"p1": case["p1"] & 0xFFFFFFFF, "player": player if case["player"] else 0,
                       "wield": resolve(case, case["wield"]),
                       "slots": {4: resolve(case, case["s4"]), 5: resolve(case, case["s5"])},
                       "kind": case["kind_ans"] & 0xFFFFFFFF, "throws": case["throwable_ans"] & 0xFFFFFFFF,
                       "stacks": case["stackable_ans"] & 0xFFFFFFFF, "stat": case["stat_ans"] & 0xFFFFFFFF})
        machine.w32(obj, case["id"] & 0xFFFFFFFF)
        machine.w32(player + 0x60, inv if case["inv"] else 0)   # the player's inventory slot
        ident = case["id"] & 0xFFFFFFFF
        desc = case["desc"] & 0xFFFFFFFF
        if 0 <= ident < SKILL_COUNT:                       # rewrite every case: bail cases must not read stale rows
            machine.w32(skill_rows + ident * SKILL_STRIDE + 0x194, desc)
            if 0 <= desc < SD_COUNT:
                machine.mu.mem_write(sd_rows + desc * SD_STRIDE + 7, bytes([case["cel"] & 0xFF]))
        seen = machine.call(FUN, case["p1"], case["p2"], case["m"], case["p4"], case["p5"],
                            case["left"], ecx=ECX_ARG, edx=obj, limit=400000)
        want = model(case, {"player": script["player"], "inv": inv, "wield": script["wield"], "slots": script["slots"]})
        if list(events) != want:
            raise AssertionError(f"FUN_004a9690 {case}: events game.exe {list(events)}, model {want}")
        run_count += 1
    return run_count


def main():
    """Parse the arguments, verify game.exe, run and optionally run the mutations."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", type=Path, default=Path(os.environ.get("D2_MPQ_DIR", ".")) / "bin" / "game.exe")
    parser.add_argument("--count", type=int, default=0, help="run only the first N cases (0: all)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if hashlib.sha256(args.exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    print(f"ok: {run(str(args.exe), args.count)} FUN_004a9690 cases")
    if args.mutation_check:
        for name in MUTATIONS:
            mutation = name
            try:
                run(str(args.exe), args.count)
            except AssertionError:
                print(f"caught: {name}")
            else:
                print(f"NOT CAUGHT: {name}")
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())