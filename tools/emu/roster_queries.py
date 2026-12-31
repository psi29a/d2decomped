# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify the client's party roster queries, clicks and portraits in stock game.exe 1.14d.

    cd tools/emu && D2_MPQ_DIR=/path/to/data .venv/bin/python roster_queries.py [--mutation-check | --inc]

# gaps-runs: 00479b80 00479bb0 00479bc0 00479c00 00479c20 00479c60 00479ca0 00479ce0 00479d20 00479eb0 00479fc0 0047a0d0 0047a150 00493b50

GAME\\Roster.cpp's records hang from 0x7bb5c0 (next +0x80): +0x10 id, +0x14 life, +0x18 sort key,
+0x1c class, +0x22 party (0xffff none), +0x24 area, +0x30 the party button's state, +0x34 a cell
heading the relation nodes (id, mask, next), +0x38 a second id list, +0x66 the name. The local
player unit is at 0x7a6a70. Random rosters; every function runs as stock, checked against the model
below (return value or fatal line, the roster block byte for byte, the hooked calls):

- the readers 00479b80, 00479bb0, 00479bc0 (ECX record), 00479c00 (ECX unit), 00479c20 / c60 / ca0 /
  ce0 (the relation from the local player), 00479d20, 0047a150;
- the party button 00479eb0 for every state (and two above 4) and LEAVE 00479fc0, down to the six
  bytes FUN_00478350 gets;
- 0047a0d0 (S->C 0x7f's store), then the party portraits FUN_00493b50 with their life bars
  (FUN_00493a00) run on the result.

Hooked (their work is not claimed): the fatal report, FUN_00478350 (the send, EDI bytes), the
regroup FUN_00479ab0 and the redraw FUN_0049a640, and in the portraits the name draw FUN_004930a0,
the rectangle FUN_004f6300 and the cel FUN_004f6480. The bar's three colours are preset, so
FUN_004fb180 does not run.

`--inc` writes tests/roster_queries_cases.inc for tests/test_roster_queries.cpp.
`--mutation-check` breaks the model one defect at a time and requires each to be caught.
"""
import random
import sys

import _monster_world as mw
from _game_world import ANY, Arena, Rig, require, verify

HEAD, PLAYER, HIDDEN = 0x7B_B5C0, 0x7A_6A70, 0x7B_EECC
ICONS = (0x7B_EEB0, 0x7B_EEB4, 0x7B_EEC0, 0x7B_EEBC, 0x7B_EEB8, 0x7B_EEC8, 0x7B_EEC4)   # by class (jump table 0x493cc4)
COLOURS_SET, COLOURS = 0x7B_EED3, 0x7B_EED0
NONE = 0xFFFF
MUTATIONS = (
    "find-ignores-second-list", "party-of-one-counts", "party-none-counts", "unit-party-zero-without-record",
    "relation-swapped", "relation-8-returns-mask", "relationship-null-zero", "invite-keeps-state", "accept-sends-9",
    "cancel-goes-to-1", "button-above-4-silent", "leave-sends-7", "life-absent-minus1", "heard-area-dword",
    "portrait-includes-self", "portrait-party-of-none", "bar-not-capped", "bar-zero-drawn", "bar-threshold-26",
)
mutation = None
ENTRY, NODES, CELLS, RELS, UNIT = 0x100, 0x1000, 0x1800, 0x1A00, 0x2800


def mut(name):
    """True while the model carries this deliberate defect."""
    return mutation == name


class Machine(Rig):
    """The rig with the send, the redraws and the portrait draw calls hooked."""

    def __init__(self):
        """Hook the callees; the log starts empty."""
        super().__init__()
        self.arena = None
        self.m.hook(0x47_8350, self.send, 1)
        self.logger(0x47_9AB0, 0, "regroup", regs=())
        self.logger(0x49_A640, 0, "redraw", regs=())
        self.logger(0x49_30A0, 2, "name", regs=("edx",))
        self.logger(0x4F_6300, 6, "rect", regs=())
        self.logger(0x4F_6480, 6, "cel", regs=())

    def send(self, current):
        """FUN_00478350 (EDI the size, the stack the packet): log the bytes."""
        size = current.mu.reg_read(mw.REGISTERS["edi"])
        self.log.append(("send", bytes(current.read(current.arg(0), size)).hex()))
        return 0


class Roster:
    """A random roster in emulator memory and the model's copy."""

    def __init__(self, rig, rng):
        """Records, their id and relation lists, the local player unit and the globals."""
        self.rig, self.rng, self.log = rig, rng, []
        self.a = a = Arena(rig, rng)
        rig.arena = a
        count = rng.randint(0, 7)
        self.ids = rng.sample(range(1, 40), count)
        self.entries = [a.at(ENTRY * k) for k in range(count)]
        node_at, rel_at = NODES, RELS
        for k, entry in enumerate(self.entries):
            a.put(entry + 0x10, self.ids[k])
            a.put(entry + 0x80, self.entries[k + 1] if k + 1 < count else 0)
            a.put(entry + 0x14, rng.choice([0, 1, 24, 25, 49, 50, 99, 100, 101, 128, 0xFFFF_FFFF]))
            a.put(entry + 0x1C, rng.choice([0, 1, 2, 3, 4, 5, 6, 7]))
            a.put(entry + 0x22, rng.choice([NONE, NONE, 1, 1, 2, 2, 3, 0x101]), 2)
            a.put(entry + 0x30, rng.choice([0, 1, 2, 3, 4]))
            a.put(entry + 0x34, a.at(CELLS + 0x10 * k) if rng.random() < 0.9 else 0)
            alt = 0
            for _ in range(rng.choice([0, 0, 0, 1])):
                node = a.at(node_at)
                a.put(node, rng.choice([40, 41]))
                a.put(node + 4, alt)
                alt, node_at = node, node_at + 8
            a.put(entry + 0x38, alt)
            a.put(entry + 0x66, 0)
            prev = 0
            for _ in range(rng.choice([0, 1, 2, 4])):
                node = a.at(rel_at)
                a.put(node, rng.choice(self.ids + [40, 41, 99]))
                a.put(node + 4, rng.getrandbits(4))
                a.put(node + 8, prev)
                prev, rel_at = node, rel_at + 16
            a.put(a.at(CELLS + 0x10 * k), prev)
        self.head = self.entries[0] if count else 0
        self.m32(HEAD, self.head)
        self.unit = a.at(UNIT)
        a.put(self.unit, 0)
        a.put(self.unit + 0xC, rng.choice(self.ids + [99]) if count and rng.random() < 0.9 else 99)
        self.player = self.unit if rng.random() < 0.95 else 0
        self.m32(PLAYER, self.player)
        a.sync_pool()

    def m32(self, address, value):
        """Write a game global."""
        self.rig.m.w32(address, value)

    # --- the model -------------------------------------------------------------------------------
    def walk(self):
        """The records in list order."""
        entry = self.head
        while entry:
            yield entry
            entry = self.a.r32(entry + 0x80)

    def my_id(self):
        """The local unit's id, -1 without one."""
        return self.a.r32(self.player + 0xC) if self.player else 0xFFFF_FFFF

    def find(self, uid):
        """FUN_004792e0: by +0x10 or the +0x38 list; -1 finds nothing."""
        if uid == 0xFFFF_FFFF:
            return 0
        for entry in self.walk():
            if self.a.r32(entry + 0x10) == uid:
                return entry
            node = 0 if mut("find-ignores-second-list") else self.a.r32(entry + 0x38)
            while node:
                if self.a.r32(node) == uid:
                    return entry
                node = self.a.r32(node + 4)
        return 0

    def party_of(self, entry):
        """FUN_00479bc0: the record's party word when at least two records carry it, else 0xffff."""
        if not entry:
            return NONE
        word = self.a.r16(entry + 0x22)
        if word == NONE and mut("party-none-counts"):
            return 1
        count = sum(self.a.r16(other + 0x22) == word for other in self.walk())
        return word if count > (0 if mut("party-of-one-counts") else 1) else NONE

    def unit_party(self, unit):
        """FUN_00479c00: the party word of the record of the unit's id, else 0xffff."""
        entry = self.find(self.a.r32(unit + 0xC)) if unit else 0
        if not entry:
            return 0 if mut("unit-party-zero-without-record") else NONE
        return self.a.r16(entry + 0x22)

    def relation(self, entry, mask):
        """FUN_004dc440 from the local player to the record."""
        if not entry:
            return 0
        mine, other = self.my_id(), self.a.r32(entry + 0x10)
        if mut("relation-swapped"):
            mine, other = other, mine
        record = self.find(mine)
        cell = self.a.r32(record + 0x34) if record else 0
        if not cell or mine == other:
            return 0
        node = self.a.r32(cell)
        while node:
            if self.a.r32(node) == other:
                return self.a.r32(node + 4) & mask
            node = self.a.r32(node + 8)
        return 0

    def hostile_flag(self, entry):
        """FUN_00479ce0: 1 or 0."""
        value = self.relation(entry, 8)
        return value if mut("relation-8-returns-mask") else int(value != 0)

    def relationship(self, entry):
        """FUN_00479d20: +0x30, 1 without a record."""
        if not entry:
            return 0 if mut("relationship-null-zero") else 1
        return self.a.r32(entry + 0x30)

    def life(self, uid):
        """FUN_0047a150: +0x14, 0 without a record."""
        entry = self.find(uid)
        return self.a.r32(entry + 0x14) if entry else (0xFFFF_FFFF if mut("life-absent-minus1") else 0)

    def send_party(self, action, uid):
        """FUN_00478780: 5e, the action, the id."""
        self.log.append(("send", bytes([0x5E, action]).hex() + uid.to_bytes(4, "little").hex()))

    def button(self, entry):
        """FUN_00479eb0: the next state, the 0x5e action, then the regroup and the redraw."""
        if not entry:
            return ("ret", ANY)
        state, uid = self.a.r32(entry + 0x30), self.a.r32(entry + 0x10)
        if state == 1:
            return ("halt", 0x4C7)
        steps = {0: (4, 6), 2: (1, 8), 3: (1, 9), 4: (0, 7)}
        if mut("invite-keeps-state"):
            steps[0] = (0, 6)
        if mut("accept-sends-9"):
            steps[2] = (1, 9)
        if mut("cancel-goes-to-1"):
            steps[4] = (1, 7)
        if state in steps:
            after, action = steps[state]
            self.a.w(entry + 0x30, after)
        elif mut("button-above-4-silent"):
            return ("ret", ANY)
        else:
            action = 0                                  # ECX was cleared by the null test at 0x479eb2
        self.send_party(action, uid)
        self.log += [("regroup",), ("redraw",)]
        return ("ret", ANY)

    def leave(self):
        """FUN_00479fc0: FUN_00479f60 on the local record, then 0x5e 9 with its id."""
        own = self.find(self.my_id())
        if not own:
            return ("halt", 0x4ED)
        self.a.w(own + 0x22, NONE, 2)
        self.a.w(own + 0x30, 1)
        self.log += [("regroup",), ("redraw",)]
        self.send_party(7 if mut("leave-sends-7") else 9, self.a.r32(own + 0x10))
        return ("ret", ANY)

    def heard(self, uid, life, area):
        """FUN_0047a0d0: +0x14 := EDX, +0x24 := the stack word, then the regroup and the redraw."""
        entry = self.find(uid)
        if not entry:
            return
        self.a.w(entry + 0x14, life)
        self.a.w(entry + 0x24, area & 0xFFFF, 2 if mut("heard-area-dword") else 4)
        self.log += [("regroup",), ("redraw",)]

    def bar(self, life):
        """FUN_00493a00's width and colour slot, None when it draws nothing."""
        if life == 0 and not mut("bar-zero-drawn"):
            return None
        signed = life - (1 << 32) if life & 0x8000_0000 else life
        value = max(signed, 0)
        if not mut("bar-not-capped"):
            value = min(value, 100)
        colour = 0x22 if value < (26 if mut("bar-threshold-26") else 25) else 0x21 if value < 50 else 0x20
        return value * 0x2E // 100, colour

    def shown(self):
        """FUN_00493b50: the records it draws, in list order."""
        if not self.head or not self.player:            # no local unit: FUN_00465400 answers 0xffff
            return []
        party = self.unit_party(self.unit)
        if party == NONE and not mut("portrait-party-of-none"):
            return []
        out = []
        for entry in self.walk():
            if self.party_of(entry) != party:
                continue
            if self.a.r32(entry + 0x10) == self.my_id() and not mut("portrait-includes-self"):
                continue
            if self.a.r32(entry + 0x1C) <= 6:
                out.append(entry)
        return out


def check_readers(rig, roster, rng):
    """Every reader on every record, on no record and on ids that are absent."""
    a, checks = roster.a, 0
    for entry in roster.entries + [0]:
        party = roster.party_of(entry)
        for label, address, value, mask in (
                ("00479b80", 0x47_9B80, a.r32(entry + 0x18) if entry else 0, None),
                ("00479bc0", 0x47_9BC0, party, 0xFFFF),
                ("00479c20", 0x47_9C20, roster.relation(entry, 1), None),
                ("00479c60", 0x47_9C60, roster.relation(entry, 2), None),
                ("00479ca0", 0x47_9CA0, roster.relation(entry, 4), None),
                ("00479ce0", 0x47_9CE0, roster.hostile_flag(entry), None),
                ("00479d20", 0x47_9D20, roster.relationship(entry), None)):
            checks += verify(rig, roster, label, address, ("ret", value), ecx=entry, mask=mask)
    for uid in roster.ids + [40, 41, 98, 0xFFFF_FFFF]:
        checks += verify(rig, roster, "00479bb0", 0x47_9BB0, ("ret", roster.find(uid)), ecx=uid)
        checks += verify(rig, roster, "0047a150", 0x47_A150, ("ret", roster.life(uid)), ecx=uid)
    stranger = a.at(UNIT + 0x40)
    a.put(stranger + 0xC, rng.choice(roster.ids + [40, 98]))
    for unit in (roster.unit, stranger, 0):
        checks += verify(rig, roster, "00479c00", 0x47_9C00, ("ret", roster.unit_party(unit)), ecx=unit, mask=0xFFFF)
    return checks


def check_clicks(rig, rng):
    """The party button on a record in each state and LEAVE; the frozen click rows."""
    checks, rows = 0, []
    for state in (0, 1, 2, 3, 4, 5, 7, None):
        roster = Roster(rig, random.Random(rng.getrandbits(32)))
        entry = rng.choice(roster.entries) if roster.entries and state is not None else 0
        if state is not None and not entry:
            continue
        if entry:
            roster.a.put(entry + 0x30, state)
        want = roster.button(entry)
        sent = next((item[1] for item in roster.log if item[0] == "send"), "")
        checks += verify(rig, roster, f"00479eb0 state {state}", 0x47_9EB0, want, ecx=entry)
        if entry and state in (0, 2, 3, 4):
            rows.append(("button", state, roster.a.r32(entry + 0x10), roster.a.r32(entry + 0x30), sent))
    roster = Roster(rig, random.Random(rng.getrandbits(32)))
    want = roster.leave()
    sent = next((item[1] for item in roster.log if item[0] == "send"), "")
    checks += verify(rig, roster, "00479fc0", 0x47_9FC0, want, fatal_from=(0x47_9F60,))
    if want[0] == "ret":
        rows.append(("leave", 0, roster.my_id(), 1, sent))
    return checks, rows


def check_portraits(rig, roster, rng):
    """FUN_0047a0d0 on some ids, then FUN_00493b50 and its bars against the model; the frozen case."""
    checks, heard = 0, []
    for _ in range(rng.choice([0, 1, 3])):
        uid = rng.choice(roster.ids + [40, 98])
        life = rng.choice([0, 1, 24, 25, 26, 49, 50, 99, 100, 101, 128])
        area = rng.choice([0, 1, 40, 0xFFFF])
        roster.heard(uid, life, area)
        checks += verify(rig, roster, "0047a0d0", 0x47_A0D0, ("ret", ANY), args=(area,), ecx=uid, edx=life)
        heard.append((uid, life))
    for index, address in enumerate(ICONS):
        rig.m.w32(address, 0x500 + index)
    rig.m.w32(HIDDEN, 0)
    rig.write(COLOURS, bytes([0x20, 0x21, 0x22, 1]))
    require(COLOURS_SET == COLOURS + 3, "the colours' set flag sits after them")
    point = roster.a.at(UNIT + 0x80)                    # ESI the icon's x; the stack: the name's y, its step
    roster.a.put(point, 15)
    roster.a.put(point + 4, 0x48)
    roster.a.put(point + 8, 0)
    want_log, x, name_y, step, drawn = [], 15, 0x48, 0, []
    for entry in roster.shown():
        bar = roster.bar(roster.life(roster.a.r32(entry + 0x10)))
        if bar:
            width, colour = bar
            want_log += [("rect", x, 0xE, x + width, 0x13, colour, 5), ("rect", x + width, 0xE, x + 0x2E, 0x13, 0, 5)]
        want_log.append(("name", entry + 0x66, x, name_y))
        if step:
            name_y, step = name_y - step, 0
        else:
            name_y, step = name_y + 10, 10
        want_log.append(("cel", x, 0x3C))
        x += 0x38
        drawn.append((roster.a.r32(entry + 0x10), roster.a.r32(entry + 0x1C), bar[0] if bar else -1))
    rig.log.clear()
    got = rig.go(0x49_3B50, point + 4, point + 8, regs={"eax": roster.player, "esi": point}, keep=("ebx", "edi"))
    require(got == ("ret", int(bool(drawn))), f"00493b50: {got!r}, model draws {len(drawn)}")
    # A cel's arguments are a scratch record, x, y, -1, 1, 0: only x and y are compared.
    seen = [("cel", item[2], item[3]) if item[0] == "cel" else item for item in rig.log]
    require(seen == want_log, f"00493b50: log {seen!r}, model {want_log!r}")
    roster.a.w(point, x)
    roster.a.w(point + 4, name_y)
    roster.a.w(point + 8, step)
    roster.a.check("00493b50")
    records = []
    for entry in roster.walk():
        records.append((roster.a.r32(entry + 0x10), roster.a.r32(entry + 0x1C), roster.a.r16(entry + 0x22),
                        roster.a.r32(entry + 0x14)))
    return checks + 1, (records, roster.my_id(), drawn)


def run_all(rig=None):
    """Every case from one seed: (number of checks, the frozen click rows, the frozen portrait cases)."""
    rig = rig or Machine()
    rng = random.Random(20261227)
    checks, clicks, portraits = 0, [], []
    for _ in range(600):
        roster = Roster(rig, rng)
        checks += check_readers(rig, roster, rng)
        done, case = check_portraits(rig, roster, rng)
        checks += done
        # d2d's records carry no second id list and no life above 16 bits, and FUN_00493b50 needs a local record.
        records, own, _ = case
        if any(r[0] == own for r in records) and all(r[1] <= 6 and r[3] <= 0xFFFF for r in records) and len(portraits) < 120:
            portraits.append(case)
    for _ in range(200):
        done, rows = check_clicks(rig, rng)
        checks += done
        clicks += rows[:max(0, 40 - len(clicks))]
    return checks, clicks, portraits


def inc():
    """The C++ fixture: the clicks' packets and the portraits drawn from a roster."""
    _, clicks, portraits = run_all()
    print("// Generated from stock game.exe 1.14d by tools/emu/roster_queries.py --inc.")
    print("// clicks: leave, state, the record's id, its state after, FUN_00478350's bytes")
    print("constexpr ClickCase kClicks[] = {")
    for kind, state, uid, after, sent in clicks:
        print(f'    {{ {"true" if kind == "leave" else "false"}, {state}, {uid}, {after}, "{sent}" }},')
    print("};")
    print("// portraits: our id; the records in list order { id, class, party, life }; what FUN_00493b50 draws { id, class, bar }")
    print("const PortraitCase kPortraits[] = {")
    for records, own, drawn in portraits:
        inner = ", ".join(f"{{ {i}, {c}, {p}, {l} }}" for i, c, p, l in records)
        shown = ", ".join(f"{{ {i}, {c}, {b} }}" for i, c, b in drawn)
        print(f"    {{ {own}U, {{ {inner} }}, {{ {shown} }} }},")
    print("};")


def main():
    """Run, write the fixture or check that every mutant is caught."""
    global mutation
    if "--inc" in sys.argv:
        inc()
        return
    if "--mutation-check" in sys.argv:
        rig = Machine()
        run_all(rig)
        for name in MUTATIONS:
            mutation = name
            try:
                run_all(Machine())
            except mw.Mismatch:
                print(f"caught: {name}")
                continue
            sys.exit(f"NOT caught: {name}")
        print(f"ok: {len(MUTATIONS)} deliberate model defects all caught")
        return
    print(f"ok: {run_all()[0]} roster query, click and portrait checks")


if __name__ == "__main__":
    main()
