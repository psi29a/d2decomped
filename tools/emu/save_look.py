# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the save's look (FUN_0063e510) in game.exe 1.14d against d2d's rule, the player's mode included.

    D2_MPQ_DIR=<MPQ folder> uv run python save_look.py [--mutation-check]

# gaps-runs: 0063e510

FUN_0063e510 (unit, codes, tints) walks the inventory's list and, for each worn item (unit type 4, mode 1) on body
location 1, 4 or 5 that isn't a circlet (ItemTypes 0x4b), runs FUN_0063da70; that writes the item's look index and
tint and, for a hand item, FUN_0063d930's crossbow fix-up, which asks FUN_0064f380 (unit, inventory, &index, -1, 1).
Mode -1 is the unit's own (FUN_00621190), so FUN_0064f060 answers the class's +0x4c in DT (0) and DD (0x11).

A shapeshifted player (unit +0xc8 bit 3) is asked as FUN_00645270 turns it: the first held state of the data
tables' list (+0x17c, count +0x180) whose States row (+0xbc, stride 0x3c, gfxtype +0x2d, gfxclass +0x2e) is gfxtype 1
becomes a monster (type 1) of class gfxclass in the mode FUN_00645190 picks from the MonStats2 row's mode bits (+0xf0),
and FUN_0064f060 answers that row's BaseW (+0x10), hth in MonMode 0 and 0xc unless its flag (+6 bit 0) is set; gfxtype 2
keeps the player's own mode and class. The cases fake those tables and hold FUN_00639df0 (the unit has a state).

Run for real: FUN_0063e510, FUN_0063da70, FUN_0063d930, FUN_0064f380, FUN_00621190, FUN_00645270, FUN_00645190,
FUN_00451fe0 and FUN_0064f060 (and its FUN_0064f020). Hooked, answering from each case: FUN_006335f0 (an item's record: code +0x80, alternategfx +0x90,
type +0x11e), FUN_00627d40 (body location), FUN_00629b50 (a circlet), FUN_00628660 (component), FUN_0063c050
(the component-5 and -6 items), FUN_0063d900 (the look index, by ESI / EDI), FUN_0062c100 (the tint byte),
FUN_00633640 (no `lit ` row, as 1.14d), FUN_0063bde0 (the hand cells), FUN_0062a4e0 (usable), FUN_0063d340 and
FUN_00628500 / FUN_00628530 (the item's weapon class, xbw or 1hs). The class table at 0x744304 is a fake whose rows
answer "hth ". The torso branch (body location 3) is not run: composit_layers.py covers its layers.

The model is a Python copy of d2d's rules: rules::unit_weapon_class for the crossbow (the hand cell, the mode gate)
and compcode::save_look for the bytes (one pass in list order; a FUN_0063d900 miss sets its component's code and
tint to 0xff), with unlisted and extra head and hand items off 1.14d's data, as no stock item misses with a layer.
Classes are drawn from Amazon, Sorceress, Necromancer, Paladin and Druid: the Barbarian's and Assassin's two-weapon
branches never answer xbw (weapon_class_resolve.py checks them).
`--mutation-check` breaks the model each way in MUTATIONS and requires every one to be caught.
"""
import argparse
import random

from unicorn.x86_const import UC_X86_REG_EDI, UC_X86_REG_EIP, UC_X86_REG_ESI

import emu

MAGIC = 0x1020304
HTH = 0x20687468             # "hth "
XBW = 0x20776278             # "xbw "
ONE_HS = 0x20736831          # "1hs "
CLASS_TABLE = 0x744304
CLASSES = (0, 1, 2, 3, 5)
DEATH_MODES = (0, 0x11)
MODES = (0, 0x11, 0, 0x11, 1, 2, 3, 4, 7, 0xC)
CASES = 2000
LIMIT = 400000               # instructions per FUN_0063e510 call
STATE_ROWS, MONSTERS = 4, 4
BASE_W = (HTH, XBW, ONE_HS)
MONSTER_TWIN = (0, 1, 2, 15, 3, 1, 2, 4, 5, 6, 7, 4, 11, 8, 9, 10, 11, 12, 14, 13, 1)   # 0x6eb348 by player mode
MUTATIONS = ("no mode gate", "only DT", "no fix-up", "fix-up ignores usable", "no miss clear", "fix-up at the end",
             "sprite's left-hand rule", "form ignored", "form mode unmapped", "form death ignores compositeDeath")
mutation = None


class Item:
    """One fake item: where it's worn, what the hooks answer for it."""

    def __init__(self, serial):
        """A worn helm-like item with listed code and alternategfx words unique to serial."""
        self.serial = serial
        self.worn = True          # unit mode 1 (in a body cell)
        self.loc = 1              # FUN_00627d40
        self.comp = 0             # FUN_00628660
        self.index = 1            # FUN_0063d900
        self.tint = None          # FUN_0062c100's byte, None for none
        self.circlet = False      # FUN_00629b50 (type, 0x4b)
        self.usable = True        # FUN_0062a4e0
        self.xbw = False          # FUN_00628500 / FUN_00628530
        self.hand = 0             # 5 or 6 when FUN_0063c050 names it
        self.code = 0x61000000 | serial
        self.alt = 0x62000000 | serial
        self.unit = 0


class Case:
    """A player (class, mode) and its items in inventory-list order."""

    def __init__(self, rng):
        """A random player and worn list drawn from rng."""
        self.cls = rng.choice(CLASSES)
        self.mode = rng.choice(MODES)
        self.items = []
        serial = 1

        def add():
            """A new item appended to the list."""
            nonlocal serial
            item = Item(serial)
            serial += 1
            self.items.append(item)
            return item

        if rng.random() < 0.7:     # a head item: a helm or a necromancer's head (component 10), maybe a circlet
            head = add()
            head.comp = rng.choice((0, 0, 10))
            head.circlet = rng.random() < 0.15
        hands = rng.choice(("crossbow", "crossbow", "crossbow", "two", "one", "shield", "none"))
        cells = [4, 5]
        rng.shuffle(cells)
        if hands == "crossbow":    # component 5, xbw; bolts (component 16) in the other hand
            bow = add()
            bow.loc, bow.comp, bow.xbw, bow.hand = cells[0], 5, True, 5
            if rng.random() < 0.7:
                bolts = add()
                bolts.loc, bolts.comp = cells[1], 16
        elif hands == "two":       # two one-hand weapons: the wielded one is 5, the other 6
            first, second = add(), add()
            first.loc, first.comp, first.hand = cells[0], 5, 5
            second.loc, second.comp, second.hand = cells[1], 5, 6
            first.xbw = rng.random() < 0.3     # a weapon class the fixture says is xbw: the gate is the hand's
        elif hands == "one":
            only = add()
            only.loc, only.comp, only.hand = cells[0], rng.choice((5, 6)), 0
            only.hand = only.comp
            only.xbw = rng.random() < 0.5
        elif hands == "shield":
            weapon, shield = add(), add()
            weapon.loc, weapon.comp, weapon.hand, weapon.xbw = cells[0], 5, 5, rng.random() < 0.3
            shield.loc, shield.comp = cells[1], 7
        for _ in range(rng.randint(0, 3)):     # rings, an amulet, a belt: no look
            other = add()
            other.loc, other.comp = rng.choice((2, 6, 7, 8, 9, 10)), 16
        if rng.random() < 0.2:                 # an item in the list but not worn
            loose = add()
            loose.worn, loose.loc, loose.comp = False, rng.choice((1, 4, 5)), rng.choice((0, 5, 6))
        for _ in range(rng.choice((0, 0, 1, 2))):   # off 1.14d's data: more head and hand items, some unlisted
            stray = add()
            stray.loc, stray.comp = rng.choice((1, 4, 5)), rng.choice((0, 5, 6, 7, 10))
        for item in self.items:
            item.index = 0 if rng.random() < 0.2 else rng.randint(1, 0xFE)
            item.tint = rng.choice((None, rng.randint(0, 0xFE)))
            item.usable = rng.random() < 0.85
        rng.shuffle(self.items)
        # the shapeshift: States rows (gfxtype, gfxclass), MonStats classes (MonStats2 row or -1), MonStats2 rows (mode bits,
        # BaseW, compositeDeath), the disguise list (state ids, 4 is no row) and which of them the player holds
        self.states = [(rng.choice((0, 1, 1, 2)), rng.randint(0, MONSTERS - 1) if rng.random() < 0.8 else rng.randint(0, 6))
                       for _ in range(STATE_ROWS)]
        self.mons = [rng.choice((-1, 0, 1, 2, 3)) for _ in range(MONSTERS)]
        self.rows2 = [(rng.choice((0xFFFF, rng.getrandbits(16))), rng.choice(BASE_W), rng.random() < 0.4) for _ in range(MONSTERS)]
        self.list = [rng.randint(0, STATE_ROWS) for _ in range(rng.randint(0, 3))]
        self.held = {state for state in self.list if rng.random() < 0.45}

    def cell(self, loc):
        """The worn item in body cell loc, or None."""
        return next((item for item in self.items if item.worn and item.loc == loc), None)

    def by_hand(self, hand):
        """FUN_0063c050's answer for component 5 or 6."""
        return next((item for item in self.items if item.worn and item.hand == hand), None)


class Rig:
    """game.exe with the case's leaf answers hooked."""

    def __init__(self):
        """Load game.exe, fake the class table at 0x744304 and hook the leaves."""
        self.e = e = emu.Emu()
        self.case = None
        self.by_unit = {}
        self.by_class = {}
        self.records = {}
        rows = e.alloc(0xC4 * 8)
        for row in range(8):
            e.w32(rows + 0xC4 * row + 0x4C, HTH)
        table = e.alloc(0xC00)
        e.w32(table + 0xBC4, rows)
        e.w32(table + 0xBC8, 8)
        e.w32(CLASS_TABLE, table)
        self.table = table
        e.hook(0x639DF0, lambda x: int(x.arg(1) in self.case.held), 2)
        e.hook(0x6335F0, self.record, 1)
        e.hook(0x627D40, lambda x: self.item(x.arg(0)).loc, 1)
        e.hook(0x629B50, self.circlet, 2)
        e.hook(0x628660, lambda x: self.item(x.arg(0)).comp, 1)
        e.hook(0x63C050, self.worn_by, 2)
        e.hook(0x63D900, self.look_index, 0)
        e.hook(0x62C100, self.tint, 4)
        e.hook(0x633640, lambda x: 0, 2)
        e.hook(0x63BDE0, self.hand_cell, 2)
        e.hook(0x62A4E0, lambda x: int(x.arg(0) != 0 and self.item(x.arg(0)).usable), 1)   # FUN_0064f060 asks a null too
        e.hook(0x63D340, lambda x: 1, 2)
        e.hook(0x628500, self.wclass, 1)
        e.hook(0x628530, self.wclass, 1)

    def item(self, unit):
        """The case item behind a fake item unit."""
        return self.by_unit[unit]

    def record(self, e):
        """FUN_006335f0 (class): the item's record."""
        return self.records[e.arg(0)]

    def circlet(self, e):
        """FUN_00629b50 (type, 0x4b): the record's type word is the item's serial."""
        assert e.arg(1) == 0x4B, f"FUN_00629b50 asked for type {e.arg(1):#x}"
        return int(self.by_class[e.arg(0)].circlet)

    def worn_by(self, e):
        """FUN_0063c050 (inventory, component)."""
        found = self.case.by_hand(e.arg(1))
        return found.unit if found else 0

    def look_index(self, e):
        """FUN_0063d900 (ESI alternategfx, EDI code)."""
        alt, code = e.mu.reg_read(UC_X86_REG_ESI), e.mu.reg_read(UC_X86_REG_EDI)
        found = next(item for item in self.case.items if item.alt == alt and item.code == code)
        return found.index

    def tint(self, e):
        """FUN_0062c100 (unit, item, &tint, 0): the item's byte, whether it has one."""
        found = self.item(e.arg(1))
        if found.tint is None:
            return 0
        e.mu.mem_write(e.arg(2), bytes([found.tint]))
        return 1

    def hand_cell(self, e):
        """FUN_0063bde0 (inventory, slot): the item in body cell 4 or 5."""
        found = self.case.cell(e.arg(1))
        return found.unit if found else 0

    def wclass(self, e):
        """FUN_00628500 / FUN_00628530 (item): its weapon-class token."""
        return XBW if self.item(e.arg(0)).xbw else ONE_HS

    def fake_tables(self, case):
        """The data tables FUN_00645270 / FUN_00645190 / FUN_00451fe0 read, from the case."""
        e, table = self.e, self.table
        states = e.alloc(0x3C * STATE_ROWS)
        for row, (gfx_type, gfx_class) in enumerate(case.states):
            e.mu.mem_write(states + 0x3C * row + 0x2D, bytes([gfx_type]) + gfx_class.to_bytes(2, "little"))
        e.w32(table + 0xBC, states)
        e.w32(table + 0xC4, STATE_ROWS)
        listing = e.alloc(8)
        for k, state in enumerate(case.list):
            e.mu.mem_write(listing + 2 * k, state.to_bytes(2, "little"))
        e.w32(table + 0x17C, listing)
        e.mu.mem_write(table + 0x180, len(case.list).to_bytes(2, "little"))
        stats, stats2 = e.alloc(0x1A8 * MONSTERS), e.alloc(0x134 * MONSTERS)
        for k, row2 in enumerate(case.mons):
            e.mu.mem_write(stats + 0x1A8 * k + 0x18, row2.to_bytes(2, "little", signed=True))
        for k, (modes, base_w, flag) in enumerate(case.rows2):
            e.w32(stats2 + 0x134 * k + 0x10, base_w)
            e.mu.mem_write(stats2 + 0x134 * k + 6, bytes([int(flag)]))
            e.mu.mem_write(stats2 + 0x134 * k + 0xF0, modes.to_bytes(4, "little"))
        e.w32(table + 0xA78, stats)
        e.w32(table + 0xA80, MONSTERS)
        e.w32(table + 0xA90, stats2)
        e.w32(table + 0xA98, MONSTERS)

    def run(self, case):
        """FUN_0063e510 on the case's player: its 16 codes and 16 tints."""
        e = self.e
        self.case = case
        self.by_unit.clear()
        self.by_class.clear()
        self.records.clear()
        inventory = e.alloc(0x40)
        e.w32(inventory, MAGIC)
        previous = 0
        for item in case.items:
            unit, data = e.alloc(0x60), e.alloc(0x80)
            record = e.alloc(0x200)
            klass = 0x100 + item.serial
            e.w32(unit, 4)
            e.w32(unit + 4, klass)
            e.w32(unit + 0x10, 1 if item.worn else 0)
            e.w32(unit + 0x14, data)
            e.w32(record + 0x80, item.code)
            e.w32(record + 0x90, item.alt)
            e.mu.mem_write(record + 0x11E, item.serial.to_bytes(2, "little"))
            item.unit = unit
            self.by_unit[unit] = item
            self.by_class[item.serial] = item
            self.records[klass] = record
            if previous:
                e.w32(e.r32(previous + 0x14) + 0x64, unit)
            else:
                e.w32(inventory + 0xC, unit)
            previous = unit
        self.fake_tables(case)
        player = e.alloc(0x100)
        e.w32(player + 0xC8, 8 if case.held else 0)
        e.w32(player, 0)
        e.w32(player + 4, case.cls)
        e.w32(player + 0x10, case.mode)
        e.w32(player + 0x60, inventory)
        codes, tints = e.alloc(16), e.alloc(16)
        e.mu.mem_write(codes, b"\xff" * 16)
        e.mu.mem_write(tints, b"\xff" * 16)
        e.call(0x63E510, player, codes, tints, limit=LIMIT)
        if e.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FAIL: FUN_0063e510 stopped at {e.mu.reg_read(UC_X86_REG_EIP):#x} without returning")
        return list(e.read(codes, 16)), list(e.read(tints, 16))


def monster_mode(player_mode, bits):
    """FUN_00645190: the player mode's MonMode twin, or the next of the fallback chain the class's mode bits have."""
    mode = MONSTER_TWIN[player_mode] if player_mode < len(MONSTER_TWIN) else 1
    while not (bits is not None and bits >> mode & 1):
        if mode == 1:
            break
        mode = {5: 4, 7: 4, 6: 3, 9: 8, 10: 8, 11: 8, 15: 2}.get(mode, 1)
    return mode


def shifted_crossbow(case):
    """FUN_00645270 then FUN_0064f060: None for the player's own answer, else whether the form's weapon class is xbw."""
    if mutated("form ignored") or not case.held:
        return None
    for state in case.list:
        if state not in case.held or state >= STATE_ROWS or case.states[state][0] not in (1, 2):
            continue
        gfx_type, gfx_class = case.states[state]
        if gfx_type == 2:
            return None     # a player of that class in the unit's own mode: the class's own answer (never xbw by class)
        row2 = case.mons[gfx_class] if 0 <= gfx_class < MONSTERS else -1
        bits, base_w, flag = case.rows2[row2] if row2 >= 0 else (None, HTH, False)
        mode = case.mode if mutated("form mode unmapped") else monster_mode(case.mode, bits)
        if row2 < 0:
            return False
        gate = mode not in (0, 12) or (flag and not mutated("form death ignores compositeDeath"))
        return gate and base_w == XBW
    return None


def crossbow(case):
    """The unit's weapon class == "xbw". A shapeshifted player answers as its form (shifted_crossbow: FUN_0064f060
    reads no item then); otherwise rules::unit_weapon_class: cell 4's usable item when component 5 or 6, else cell 5's
    usable item; the class's hth in DT and DD, with no such item, or one of another component."""
    form = shifted_crossbow(case)
    if form is not None:
        return form
    def usable(loc):
        """The worn item in body cell loc when FUN_0062a4e0 passes it."""
        found = case.cell(loc)
        return found if found and (found.usable or mutated("fix-up ignores usable")) else None

    right, left = usable(4), usable(5)
    hand = right if right and right.comp in (5, 6) else left
    gate = () if mutated("no mode gate") else (0,) if mutated("only DT") else DEATH_MODES
    if case.mode in gate or not hand or hand.comp not in (5, 6):
        return False
    return hand.xbw


def mutated(name):
    """Whether the model runs with this deliberate defect."""
    return mutation == name


def model(case):
    """d2d: compcode::save_look over the worn items in list order."""
    codes, tints = [0xFF] * 16, [0xFF] * 16
    right = case.by_hand(5)
    xbw = crossbow(case)
    for item in case.items:
        if not item.worn or item.loc not in (1, 3, 4, 5) or item.circlet or item.comp >= 16:
            continue
        if item.index == 0 and not mutated("no miss clear"):
            codes[item.comp] = tints[item.comp] = 0xFF
            continue
        layer = item.hand or item.comp
        if mutated("sprite's left-hand rule") and not item.hand and item.comp == 5 and item.loc == 5:
            layer = 6
        codes[layer] = item.index or 0xFF
        if xbw and right and item.loc in (4, 5) and item.comp in (5, 6) and not mutated("no fix-up") and not mutated("fix-up at the end"):
            codes[6] = right.index or 0xFF
            if right.index == 0:
                tints[6] = 0xFF
        tints[layer] = 0xFF if item.tint is None else (item.tint + 1) & 0xFF
    if xbw and right and mutated("fix-up at the end"):
        codes[6] = right.index or 0xFF
    return codes, tints


def check(rig, seed):
    """Every case's game.exe bytes against the model's; the coverage counts."""
    rng = random.Random(seed)
    seen = {"death mode": 0, "death mode crossbow": 0, "live crossbow copied": 0, "unusable crossbow": 0, "miss": 0,
            "unlisted crossbow copied": 0, "form xbw": 0, "form hth over a crossbow": 0, "form class state": 0}
    for number in range(CASES):
        case = Case(rng)
        game = rig.run(case)
        want = model(case)
        if game != want:
            return f"case {number} (class {case.cls}, mode {case.mode:#x}): game.exe {game}, d2d {want}"
        bow = next((item for item in case.items if item.worn and item.xbw and item.hand == 5), None)
        seen["death mode"] += case.mode in DEATH_MODES
        seen["death mode crossbow"] += bool(bow and bow.usable and case.mode in DEATH_MODES)
        seen["live crossbow copied"] += bool(bow and game[0][6] == bow.index and game[0][5] == bow.index)
        seen["unusable crossbow"] += bool(bow and not bow.usable)
        seen["miss"] += any(item.worn and item.index == 0 and item.comp < 16 and item.loc in (1, 4, 5) for item in case.items)
        form = shifted_crossbow(case)
        seen["form xbw"] += bool(form and bow and game[0][6] == bow.index and game[0][5] == bow.index and bow.index)
        seen["form hth over a crossbow"] += bool(form is False and bow and bow.usable and case.mode not in DEATH_MODES)
        seen["form class state"] += bool(case.held and form is None)
        seen["unlisted crossbow copied"] += bool(bow and bow.index == 0 and crossbow(case) and case.by_hand(6))
    missing = [name for name, count in seen.items() if not count]
    if missing:
        raise SystemExit(f"FAIL: the cases never reached: {missing}")
    return seen


def main():
    """Verify, or with --mutation-check require each deliberate model defect to be caught."""
    global mutation
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true", help="require every deliberate model defect to fail")
    options = parser.parse_args()
    rig = Rig()
    result = check(rig, 0x5A7E)
    if isinstance(result, str):
        raise SystemExit(f"FAIL: {result}")
    print(f"ok: {CASES} FUN_0063e510 save-look cases, {result}")
    if options.mutation_check:
        for name in MUTATIONS:
            mutation = name
            caught = check(rig, 0x5A7E)
            mutation = None
            if not isinstance(caught, str):
                raise SystemExit(f"FAIL: the defect {name!r} was not caught")
            print(f"caught {name!r}: {caught}")
        print(f"ok: {len(MUTATIONS)} deliberate model defects all caught")


if __name__ == "__main__":
    main()
