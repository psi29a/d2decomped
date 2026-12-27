# SPDX-License-Identifier: GPL-3.0-or-later
"""Nine of PlrMsg.cpp's command handlers (and their gates) in game.exe.

    export D2_MPQ_DIR=/path/to/d2
    uv run python plrmsg_verbs.py
    uv run python plrmsg_verbs.py --mutation-check
    uv run python plrmsg_verbs.py --freeze ../../tests/plrmsg_verbs_cases.inc

FUN_0054a420 (the chat's third party), 0054b930 (talk start, 0x2f), 0054bac0
(buy, 0x32), 0054bd10 (stat point, 0x3a), 0054bd90 (skill point, 0x3b),
0054be70 (select skill, 0x3c), 0054bf60 (read scroll, 0x3e), 0054c800 (drop
gold, 0x50) and 0054ce70 (weapon switch, 0x60) run, with made-up units and
tables. Each run of a handler below says what runs for real; every other
callee is hooked and its arguments are checked or logged, so its work is not
claimed. No MPQ data is read. --freeze writes the answers
tests/game/test_plrmsg_verbs.cpp checks d2d against.
"""
# gaps-runs: 0x54a420 0x54b930 0x54bac0 0x54bd10 0x54bd90 0x54be70 0x54bf60 0x54c800 0x54ce70
import itertools
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

LIMIT = 100000
MUTANTS = ("third_party_self", "talk_far", "buy_tab", "stat_count", "skill_level", "select_zero",
           "scroll_ground", "gold_cap", "swap_mid_skill")


def need(cond, what):
    """Stop the run on something the reading doesn't expect (python -O keeps it)."""
    if not cond:
        raise SystemExit(f"plrmsg_verbs: {what}")


def u32(value):
    """A Python int as game.exe's dword."""
    return value & 0xFFFFFFFF


class Game:
    """game.exe with a game, a player, one other unit and the tables the handlers read."""

    ROW = 0x23C                                          # a Skills row

    def __init__(self, exe=None):
        """Plant the structures and hook the callees every handler shares."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.other = e.alloc(0x2000), e.alloc(0x200), e.alloc(0x200)
        self.pdata, self.inv, self.pkt = e.alloc(0x100), e.alloc(0x40), e.alloc(0x40)
        self.path, self.mondata, self.sklist = e.alloc(0x40), e.alloc(0x40), e.alloc(0x40)
        self.node, self.entry, self.itemrow = e.alloc(0x40), e.alloc(0x40), e.alloc(0x100)
        self.nodes, self.caps = e.alloc(8 * 0x40), e.alloc(7 * 4)
        self.tables, self.skills, self.chars = e.alloc(0x1000), e.alloc(8 * self.ROW), e.alloc(7 * 0xC4)
        e.w32(0x744304, self.tables)
        e.w32(self.tables + 0xB98, self.skills)
        e.w32(self.tables + 0xBA0, 8)
        e.w32(self.tables + 0xBC4, self.chars)
        e.w32(self.tables + 0xBC8, 7)
        self.stats, self.units, self.log, self.where, self.hooked = {}, {}, [], {}, {}
        reg = e.mu.reg_read
        self.ecx, self.edx = (lambda: reg(UC_X86_REG_ECX)), (lambda: reg(UC_X86_REG_EDX))
        e.hook(0x552F60, lambda _: self.units.get((self.edx(), e.arg(0)), 0), 1)
        e.hook(0x625480, lambda _: u32(self.stats.get(e.arg(1), 0)), 3)    # stat read
        e.hook(0x6253B0, lambda _: u32(self.stats.get(e.arg(1), 0)), 3)    # the base stat
        e.hook(0x6272B0, self.add_stat, 4)
        e.hook(0x627260, self.set_stat, 4)
        e.hook(0x620BB0, lambda _: e.arg(0), 1)                            # a unit's room: the unit
        e.hook(0x61A1B0, lambda _: e.arg(0), 1)                            # the room's level: the same
        e.hook(0x6427F0, lambda _: self.where[e.arg(0)][2], 1)             # its act
        e.hook(0x45ADF0, lambda _: self.where[self.ecx()][0], 0)
        e.hook(0x45AE20, lambda _: self.where[self.ecx()][1], 0)
        e.hook(0x6488C0, lambda _: self.by_path(e.arg(0))[0], 1)
        e.hook(0x648900, lambda _: self.by_path(e.arg(0))[1], 1)

    def hook(self, addr, fn, nstack):
        """Set a callee's hook for this case: one patch per address, so the stubs don't run out."""
        if addr not in self.hooked:
            self.e.hook(addr, lambda e: self.hooked[addr](e), nstack)
        self.hooked[addr] = fn

    def by_path(self, path):
        """The position of the unit whose path this is."""
        for unit in (self.player, self.other):
            if self.e.r32(unit + 0x2C) == path:
                return self.where[unit]
        raise SystemExit("plrmsg_verbs: unknown path")

    def add_stat(self, _):
        """FUN_006272b0(unit, stat, delta, layer)."""
        need(self.e.arg(0) == self.player and self.e.arg(3) == 0, "stat add args")
        stat = self.e.arg(1)
        delta = struct.unpack("<i", struct.pack("<I", self.e.arg(2)))[0]
        self.stats[stat] = self.stats.get(stat, 0) + delta
        return 0

    def set_stat(self, _):
        """FUN_00627260(unit, stat, value, layer)."""
        self.stats[self.e.arg(1)] = self.e.arg(2)
        return 0

    def note(self, name, *values, ret=0):
        """A hooked callee's line in the log, and its answer."""
        self.log.append((name,) + values)
        return ret

    def reset(self):
        """Fresh units: a player at (100, 100) and another unit beside it, both in act 0."""
        e = self.e
        for unit in (self.player, self.other):
            e.mu.mem_write(unit, b"\0" * 0x200)
        self.stats, self.units, self.log = {}, {}, []
        self.where = {self.player: (100, 100, 0), self.other: (100, 100, 0)}
        e.w32(self.player + 0xC, 1)
        e.w32(self.other + 0xC, 2)
        e.w32(self.player + 0x14, self.pdata)
        e.w32(self.player + 0x60, self.inv)
        e.w32(self.player + 0x2C, self.path)
        e.w32(self.other + 0x2C, self.path + 0x20)
        e.mu.mem_write(self.pdata, b"\0" * 0x100)
        e.mu.mem_write(self.inv, b"\0" * 0x40)
        e.w32(self.inv, 0x01020304)                      # FUN_0063c1e0's magic
        e.w32(self.game + 0x70, 1)

    def packet(self, data, call_size=None):
        """Put a packet in place: its address and the size the dispatcher passes."""
        self.e.mu.mem_write(self.pkt, data)
        return self.pkt, len(data) if call_size is None else call_size

    def handler(self, addr, data, size=None):
        """A handler as the dispatcher calls it: ECX game, EDX player, (packet, size)."""
        return self.e.call(addr, *self.packet(data, size), ecx=self.game, edx=self.player, limit=LIMIT)

    # ---- the handlers -------------------------------------------------
    def third_party(self, case):
        """FUN_0054a420(game, other) with the player in EDX; 00554100 real."""
        self.reset()
        kind, interacting, found = case["kind"], case["interacting"], case["found"]
        self.e.w32(self.player + 0x64, 2 if found else 9)
        self.e.w32(self.player + 0x68, kind)
        self.e.w32(self.player + 0x6C, int(interacting))
        self.units = {(0, 2): self.other}
        asked = self.other if case["same"] else self.player
        return self.e.call(0x54A420, self.game, asked, edx=self.player, limit=LIMIT)

    def talk(self, case):
        """FUN_0054b930; FUN_00548a80 and FUN_00548ef0 real, the chat hooked."""
        self.reset()
        e = self.e
        self.hook(0x572E60, lambda _: self.note("chat", self.ecx() == self.game, self.edx() == self.player,
                                              e.arg(0) == self.other, e.arg(1)), 2)
        if case["found"]:
            self.units = {(1, 7): self.other}
        e.w32(self.other, 1 if case["monster"] else 0)
        e.w32(self.other + 0x14, self.mondata)
        e.w32(self.mondata + 0x30, 0x55 if case["control"] else 0)
        self.where[self.other] = (100 + case["dx"], 100 + case["dy"], case["act"])
        got = self.handler(0x54B930, struct.pack("<BII", 0x2F, 1, 7), case["size"])
        return got, list(self.log)

    def buy(self, case):
        """FUN_0054bac0; the buy itself (FUN_00577f30) hooked."""
        self.reset()
        e = self.e
        self.hook(0x577F30, lambda _: self.note("buy", self.ecx() == self.game, self.edx() == self.player,
                                              *(e.arg(i) for i in range(6)), ret=0x77), 6)
        data = struct.pack("<BIIII", 0x32, 11, 22, case["word"], 3000)
        return self.handler(0x54BAC0, data, case["size"]), list(self.log)

    def stat_point(self, case):
        """FUN_0054bd10; FUN_00570d60, FUN_00570a80 and FUN_00570b60 real, FUN_0064c040 hooked."""
        self.reset()
        e = self.e
        self.hook(0x64C040, lambda _: 0, 1)
        row = self.chars + 3 * 0xC4
        life, stamina, mana = case["gains"]
        e.mu.mem_write(row + 0x46, bytes((life, stamina, mana)))
        e.w32(self.player + 4, 3)
        self.stats = dict(case["stats"])
        data = struct.pack("<BBB", 0x3A, case["stat"], case["extra"])
        got = self.handler(0x54BD10, data, case["size"])
        return got, dict(self.stats)

    def skill_point(self, case):
        """FUN_0054bd90; FUN_00549490, 0056c700, 006447d0, 00644920, 00644750, 006442a0,
        004aa8b0 and FUN_00570080 real; the skill list, the grant and its messages hooked."""
        self.reset()
        e, row = self.e, self.skills + 3 * self.ROW
        e.mu.mem_write(self.skills, b"\0" * (8 * self.ROW))
        for i in range(8):
            e.w32(self.skills + i * self.ROW + 0x170, 0xFFFFFFFF)      # skpoints: none
        e.mu.mem_write(row + 0xC, bytes((case["charclass"],)))
        e.mu.mem_write(row + 5, bytes((4 if case["in_game"] else 0,)))
        strength, energy, dexterity, vitality = case["req_stat"]        # reqlevel, reqstr, reqdex, reqint, reqvit
        e.mu.mem_write(row + 0x174, struct.pack("<5h", case["reqlevel"], strength, dexterity, energy, vitality))
        e.mu.mem_write(row + 0x12C, struct.pack("<h", case["maxlvl"]))
        e.mu.mem_write(row + 0x17E, struct.pack("<3h", *case["req"]))
        caps = self.caps
        e.w32(caps, 99)
        e.w32(0x96C8A8, caps)                                          # FUN_00611830's level caps
        e.w32(self.player + 4, 1)
        levels = case["levels"]                                        # skill id -> base level
        nodes = {}
        for skill_id in set(levels) | {3}:
            node = self.nodes + 0x40 * len(nodes)
            e.mu.mem_write(node, b"\0" * 0x40)
            e.w32(node + 0x28, levels.get(skill_id, 0))
            e.w32(node + 0x34, 0xFFFFFFFF)
            e.w32(node, self.skills + skill_id * self.ROW)             # its row, FUN_006446c0's key
            nodes[skill_id] = node
        owned = [nodes[i] for i in sorted(nodes) if levels.get(i, 0) or i == 3 and case["listed"]]
        for node, after in zip(owned, owned[1:]):
            e.w32(node + 4, after)
        self.stats = {12: case["clvl"], 5: case["points"], **dict(zip((0, 1, 2, 3), case["attributes"]))}
        self.hook(0x6439B0, lambda _: nodes.get(self.edx(), 0) if levels.get(self.edx(), 0) or self.edx() == 3 and case["listed"] else 0, 1)
        self.hook(0x620150, lambda _: owned[0] if owned else self.node, 1)
        self.hook(0x644180, lambda _: 0, 1)                               # no item bonuses
        self.hook(0x647110, lambda _: self.note("grant", self.edx(), ret=nodes[3]), 0)
        for addr, nstack in ((0x646F20, 1), (0x554010, 0), (0x575900, 0), (0x53C4A0, 3), (0x639DB0, 3),
                             (0x646D60, 2), (0x56DE40, 0), (0x5531C0, 1)):
            self.hook(addr, lambda _: 0, nstack)
        self.hook(0x643690, lambda _: 0, 1)
        got = self.handler(0x54BD90, struct.pack("<BH", 0x3B, case["skill"]), case["size"])
        return got, self.stats[5], [entry for entry in self.log if entry[0] == "grant"]

    def select(self, case):
        """FUN_0054be70; the entry, its level (FUN_006442a0), the set and the remembering hooked."""
        self.reset()
        e = self.e

        def entry(_):
            """FUN_006439b0(unit, id in EDX, item guid)."""
            need((self.ecx(), e.arg(0)) == (self.player, 0x99), "entry args")
            return self.entry if case["listed"] else 0

        def level(_):
            """FUN_006442a0(unit, entry, 1)."""
            need((e.arg(0), e.arg(1), e.arg(2)) == (self.player, self.entry, 1), "level args")
            return case["level"]

        self.hook(0x6439B0, entry, 1)
        self.hook(0x6442A0, level, 3)
        self.hook(0x5701B0, lambda _: self.note("set", self.ecx() == self.player, self.edx(), e.arg(0), e.arg(1)), 2)
        self.hook(0x622EA0, lambda _: self.note("keep_right", e.arg(0) == self.player), 1)
        self.hook(0x622F10, lambda _: self.note("keep_left", e.arg(0) == self.player), 1)
        word = case["skill"] | (0x80000000 if case["left"] else 0)
        got = self.handler(0x54BE70, struct.pack("<BII", 0x3C, word, 0x99), case["size"])
        return got, list(self.log)

    def scroll(self, case):
        """FUN_0054bf60 and FUN_00544840 real, with FUN_00557ff0, 00548ef0; the item's
        inventory walk, its row and the two quest senders hooked."""
        self.reset()
        e = self.e
        if case["found"]:
            self.units = {(4, 40): self.other}
        e.w32(self.other, 4)
        self.where[self.other] = (100 + case["dx"], 100, case["act"])
        path = e.r32(self.other + 0x2C)
        e.w32(path + 0xC, 100 + case["dx"])
        e.w32(path + 0x10, 100)
        e.w32(self.other + 4, 77)
        e.w32(self.inv + 0x20, self.other if case["where"] == "cursor" else 0)
        self.hook(0x63B2C0, lambda _: self.node if case["where"] == "inventory" else 0, 1)
        self.hook(0x63DFD0, lambda _: self.other, 1)
        self.hook(0x63DFA0, lambda _: 0, 1)
        e.mu.mem_write(self.itemrow + 0x80, case["code"])
        self.hook(0x6335F0, lambda _: self.itemrow, 1)
        self.hook(0x593CB0, lambda _: self.note("inifuss", self.ecx() == self.game, self.edx() == self.player), 0)
        self.hook(0x59D6A0, lambda _: self.note("trs", self.ecx() == self.game), 0)
        got = self.handler(0x54BF60, struct.pack("<BI", 0x3E, 40), case["size"])
        return got, list(self.log)

    def gold(self, case):
        """FUN_0054c800, FUN_00535060, FUN_005678a0, FUN_00535510 and FUN_00622e70 real;
        the position and the piles' maker (FUN_0055a090) hooked."""
        self.reset()
        e = self.e
        self.stats = {14: case["carried"], 12: case["level"]}
        self.units = {(0, 1): self.player, (0, 2): self.other}
        if case["interacting"]:
            e.w32(self.player + 0x64, 2)
            e.w32(self.player + 0x6C, 1)
        self.hook(0x620870, lambda _: 0, 2)
        self.hook(0x55A090, lambda _: self.note("piles", e.arg(0)), 4)
        data = struct.pack("<BII", 0x50, case["unit"], case["amount"] & 0xFFFFFFFF)
        got = self.handler(0x54C800, data, case["size"])
        return got, list(self.log)

    def swap(self, case):
        """FUN_0054ce70, FUN_00620250, FUN_006439a0 and FUN_005541b0 real; the switch hooked."""
        self.reset()
        e = self.e
        e.w32(self.game + 0x70, int(case["expansion"]))
        e.w32(self.player + 0x10, case["mode"])
        e.w32(self.player + 0xA8, self.sklist)
        e.w32(self.sklist + 0x10, self.node if case["skill"] else 0)

        def switch(_):
            """FUN_005616a0(game, player, out)."""
            need((self.ecx(), self.edx()) == (self.game, self.player), "switch args")
            e.w32(e.arg(0), case["failed"])
            return self.note("switch", ret=case["result"])

        self.hook(0x5616A0, switch, 1)
        return e.call(0x54CE70, self.pkt, case["size"], ecx=self.game, edx=self.player, limit=LIMIT), len(self.log)


# ---- the readings -----------------------------------------------------
def third_party_model(case, mutant):
    """1 while interacting with a player that exists and isn't the one asked."""
    same = case["same"] and mutant != "third_party_self"
    return int(case["interacting"] and case["kind"] == 0 and case["found"] and not same)


def talk_model(case, mutant):
    """Size 9; the monster exists (else 1), has an NPC control (3), shares the act (2)
    and is within 10 subtiles on each axis (1), then the chat starts."""
    if case["size"] != 9:
        return 3, []
    if not case["found"]:
        return 1, []
    if not (case["monster"] and case["control"]):
        return 3, []
    if case["act"]:
        return 2, []
    reach = 30 if mutant == "talk_far" else 10
    if abs(case["dx"]) > reach or abs(case["dy"]) > reach:
        return 1, []
    return 0, [("chat", True, True, True, 0x55)]


def buy_model(case, mutant):
    """Size 17; npc, item, the word's bits 16..30, its low 31, the cost, its bit 31."""
    if case["size"] != 17:
        return 3, []
    low = case["word"] & 0x7FFFFFFF
    tab = low >> 16 if mutant != "buy_tab" else case["word"] >> 16
    return 0x77, [("buy", True, True, 11, 22, tab, low, 3000, case["word"] & 0x80000000)]


def stat_model(case, mutant):
    """Size 3; stat under 16, 1..100 points, one at a time while stat 4 lasts."""
    stats = dict(case["stats"])
    count = case["extra"] + 1
    if case["size"] != 3 or case["stat"] >= 16 or count > 100:
        return 3, stats
    life, stamina, mana = case["gains"]
    for _ in range(1 if mutant == "stat_count" else count):
        if not stats[4] or case["stat"] > 3:
            return 2, stats
        stats[4] -= 1
        stats[case["stat"]] += 1
        if case["stat"] == 1:
            stats[8] += mana * 64
            stats[9] += mana * 64
        if case["stat"] == 3:
            for quarters, now, most in ((life, 6, 7), (stamina, 10, 11)):
                stats[most] += quarters * 64
                stats[now] += quarters * 64
    return 0, stats


def skill_model(case, mutant):
    """Size 3; the class's skill, in game, level and stats enough, every prerequisite
    learned, under maxlvl (20 when under 1), and a point to spend."""
    points = case["points"]
    refuse = (lambda code: (code, points, []))
    if case["size"] != 3:
        return refuse(3)
    if case["skill"] >= 8:
        return refuse(2)
    if case["skill"] != 3 or case["charclass"] != 1:
        return refuse(3)
    have = case["levels"].get(3, 0)
    if case["clvl"] < case["reqlevel"] + (0 if mutant == "skill_level" else have):
        return refuse(3)
    if any(req >= 0 and not case["levels"].get(req, 0) for req in case["req"]):
        return refuse(3)
    if not case["in_game"] or any(a < r for a, r in zip(case["attributes"], case["req_stat"])):
        return refuse(3)
    if have >= (case["maxlvl"] if case["maxlvl"] >= 1 else 20) and case["listed"]:
        return refuse(2)
    if points < 1:
        return refuse(2)
    return 0, points - 1, [("grant", 3)]


def select_model(case, mutant):
    """Size 9; a skill in the table, on the list, at a level above 0, then set and remembered."""
    if case["size"] != 9 or case["skill"] >= 8 or not case["listed"] or (not case["level"] and mutant != "select_zero"):
        return 3, []
    left = int(case["left"])
    return 0, [("set", True, left, case["skill"], 0x99), ("keep_left" if left else "keep_right", True)]


def scroll_model(case, mutant):
    """Size 5; the item exists (1); one not in the inventory or on the cursor must be in the
    act (2) and within 10 (1) and then does nothing; bkd and trs send their quest's answer."""
    if case["size"] != 5:
        return 3, []
    if not case["found"]:
        return 1, []
    mine = case["where"] != "ground"
    if not mine:
        if case["act"]:
            return 2, []
        if abs(case["dx"]) > 10:
            return 1, []
        if mutant != "scroll_ground":
            return 0, []
    name = {b"bkd ": "inifuss", b"trs ": "trs"}.get(case["code"])
    if not name:
        return 0, []
    return 0, [("inifuss", True, True)] if name == "inifuss" else [("trs", True)]


def gold_model(case, mutant):
    """Size 9; not while trading with a player; the player's own id, 0 <= amount <=
    carried and <= level x 10000; 0 does nothing."""
    if case["size"] != 9 or case["interacting"]:
        return 3, []
    amount = case["amount"]
    most = case["level"] * 10000
    if case["unit"] != 1 or not 0 <= amount <= case["carried"] or (amount > most and mutant != "gold_cap"):
        return 3, []
    return 0, [("piles", amount)] if amount else []


def swap_model(case, mutant):
    """An expansion game and size 1; nothing while a skill's current, dying or dead."""
    if case["size"] != 1 or not case["expansion"]:
        return 3, 0
    if (case["skill"] and mutant != "swap_mid_skill") or case["mode"] in (0, 0x11):
        return 0, 0
    return (3, 1) if not case["result"] and case["failed"] else (0, 1)


# ---- the cases --------------------------------------------------------
def product(**axes):
    """Every combination of the axes, as dicts."""
    for values in itertools.product(*axes.values()):
        yield dict(zip(axes, values))


def cases():
    """(name, model, case) for every handler."""
    yield from (("third_party", third_party_model, c) for c in
                product(kind=(0, 1), interacting=(False, True), found=(False, True), same=(False, True)))
    base = dict(size=9, found=True, monster=True, control=True, act=0, dx=0, dy=0)
    for change in ({}, {"size": 5}, {"found": False}, {"monster": False}, {"control": False}, {"act": 1},
                   {"dx": 10}, {"dx": -11}, {"dy": 11}, {"dy": -10}, {"dx": 20}, {"act": 1, "dx": 20}):
        yield "talk", talk_model, {**base, **change}
    yield from (("buy", buy_model, c) for c in
                product(size=(16, 17), word=(0, 2, 0x10001, 0x80000000, 0x80030002, 0x7FFFFFFF, 0xFFFFFFFF)))
    for stat, extra, left, gains in itertools.product((0, 1, 2, 3, 4, 15, 16, 255), (0, 1, 4, 99, 100), (0, 1, 3, 200),
                                                      ((8, 4, 8), (12, 4, 4))):
        stats = {0: 20, 1: 25, 2: 20, 3: 15, 4: left, 6: 10240, 7: 12800, 8: 2560, 9: 3840, 10: 20480, 11: 21760}
        yield "stat_point", stat_model, dict(size=3, stat=stat, extra=extra, gains=gains, stats=stats)
    yield "stat_point", stat_model, dict(size=4, stat=0, extra=0, gains=(8, 4, 8), stats=stats)
    plain = dict(size=3, skill=3, charclass=1, in_game=True, reqlevel=6, maxlvl=20, req=(-1, -1, -1),
                 req_stat=(0, 0, 0, 0), attributes=(30, 30, 30, 30), clvl=30, points=1, levels={}, listed=False)
    changes = [{}, {"size": 5}, {"skill": 8}, {"skill": 2}, {"charclass": 2}, {"in_game": False}, {"points": 0},
               {"clvl": 5}, {"clvl": 6}, {"levels": {3: 1}, "clvl": 6, "listed": True},
               {"levels": {3: 1}, "clvl": 7, "listed": True}, {"levels": {3: 20}, "clvl": 40, "listed": True},
               {"levels": {3: 19}, "clvl": 40, "listed": True}, {"levels": {3: 20}, "clvl": 40, "listed": True, "maxlvl": 0},
               {"levels": {3: 1}, "maxlvl": 1, "listed": True}, {"req": (1, -1, -1)}, {"req": (1, -1, -1), "levels": {1: 1}},
               {"req": (1, 2, -1), "levels": {1: 1}}, {"req": (1, 2, 4), "levels": {1: 1, 2: 1, 4: 1}},
               {"req": (-1, 2, -1)}, {"req": (-1, -1, 4)}]
    changes += [{"req_stat": tuple(31 if i == stat else 0 for i in range(4))} for stat in range(4)]
    changes += [{"req_stat": (30, 30, 30, 30)}]
    yield from (("skill_point", skill_model, {**plain, **change}) for change in changes)
    yield from (("select", select_model, c) for c in
                product(size=(9, 5), skill=(0, 5, 7, 8), left=(False, True), listed=(False, True), level=(0, 3)))
    base = dict(size=5, found=True, where="inventory", act=0, dx=0, code=b"bkd ")
    for change in ({}, {"size": 9}, {"found": False}, {"where": "cursor"}, {"where": "ground"}, {"where": "ground", "act": 1},
                   {"where": "ground", "dx": 10}, {"where": "ground", "dx": 11}, {"act": 1}, {"dx": 50},
                   {"code": b"trs "}, {"code": b"bks "}, {"code": b"tr1 "}):
        yield "scroll", scroll_model, {**base, **change}
    for size, unit, amount, carried, level, interacting in itertools.product(
            (9,), (1, 2), (-1, 0, 1, 500, 10000, 10001, 20000), (0, 500, 20000), (1, 2), (False, True)):
        yield "gold", gold_model, dict(size=size, unit=unit, amount=amount, carried=carried, level=level, interacting=interacting)
    yield "gold", gold_model, dict(size=5, unit=1, amount=1, carried=1, level=1, interacting=False)
    yield from (("swap", swap_model, c) for c in
                product(size=(1, 3), expansion=(False, True), skill=(False, True), mode=(0, 1, 5, 7, 0x11),
                        result=(0, 1), failed=(0, 1)))


def run(game, mutant=""):
    """Every case against its reading: the count per handler."""
    counts = {}
    for name, model, case in cases():
        got, want = getattr(game, name)(case), model(case, mutant)
        need(got == want, f"{name} {case}: game {got}, reading {want}")
        counts[name] = counts.get(name, 0) + 1
    return counts


# ---- the frozen cases -------------------------------------------------
def freeze(game, path):
    """game.exe's answers as C++ rows, for the tests that run without it."""
    lines = ["// Made by tools/emu/plrmsg_verbs.py --freeze: game.exe's answers.",
             "// kStatRows: stat, points sent, stat points had; strength, energy, dexterity, vitality,",
             "// stat points, life, max life, mana, max mana, stamina, max stamina after FUN_0054bd10."]
    rows = []
    for stat, count, left in itertools.product((0, 1, 2, 3, 4), (1, 2, 5, 100), (0, 1, 3, 200)):
        stats = {0: 20, 1: 25, 2: 20, 3: 15, 4: left, 6: 10240, 7: 12800, 8: 2560, 9: 3840, 10: 20480, 11: 21760}
        _, after = game.stat_point(dict(size=3, stat=stat, extra=count - 1, gains=(12, 4, 6), stats=stats))
        rows.append([stat, count, left] + [after[i] for i in (0, 1, 2, 3, 4, 6, 7, 8, 9, 10, 11)])
    lines.append("inline constexpr int kStatRows[][14] = {")
    lines += ["    { " + ", ".join(map(str, row)) + " }," for row in rows]
    lines += ["};", "// kSkillRows: reqlevel, maxlvl, the skill's level, character level, points, strength had,",
              "// reqstr, prerequisite (-1 none), its level, InGame; learned (FUN_0054bd90 answered 0).",
              "inline constexpr int kSkillRows[][11] = {"]
    for reqlevel, maxlvl, have, clvl, points, strength, reqstr, req, req_level, in_game in itertools.product(
            (1, 6), (0, 2, 20), (0, 1, 2, 20), (6, 7, 40), (0, 1), (30,), (0, 31), (-1, 1), (0, 1), (True, False)):
        # keep the rows a short list: the gates one at a time on top of a few levels
        if sum((not in_game, reqstr > strength, req >= 0, not points)) > 1 or (req < 0 and req_level):
            continue
        levels = {k: v for k, v in ((3, have), (1, req_level)) if v}
        case = dict(size=3, skill=3, charclass=1, in_game=in_game, reqlevel=reqlevel, maxlvl=maxlvl, req=(req, -1, -1),
                    req_stat=(reqstr, 0, 0, 0), attributes=(strength, 30, 30, 30), clvl=clvl, points=points,
                    levels=levels, listed=bool(have))
        got, _, _ = game.skill_point(case)
        lines.append("    { " + ", ".join(map(str, (reqlevel, maxlvl, have, clvl, points, strength, reqstr, req,
                                                    req_level, int(in_game), int(got == 0)))) + " },")
    lines += ["};", "// kGoldRows: amount, carried, character level; the gold dropped (FUN_0054c800).",
              "inline constexpr int kGoldRows[][4] = {"]
    for amount, carried, level in itertools.product((0, 1, 500, 10000, 10001, 20000), (0, 500, 10000, 20000), (1, 2)):
        if carried > level * 10000:                                # a purse past its cap: the subtraction isn't run here
            continue
        _, log = game.gold(dict(size=9, unit=1, amount=amount, carried=carried, level=level, interacting=False))
        lines.append(f"    {{ {amount}, {carried}, {level}, {log[0][1] if log else 0} }},")
    lines.append("};")
    with open(path, "w", encoding="utf-8") as out:
        out.write("\n".join(lines) + "\n")


def main():
    """Run the readings against game.exe, the mutants against it, or freeze the answers."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    game = Game(exe)
    if args[:1] == ["--freeze"] and len(args) == 2:
        freeze(game, args[1])
    elif args == ["--mutation-check"]:
        print(f"ok: {sum(run(game).values())} cases")
        for mutant in MUTANTS:
            try:
                run(game, mutant)
            except SystemExit:
                print(f"caught: {mutant}")
                continue
            raise SystemExit(f"plrmsg_verbs: mutant {mutant} was not caught")
    elif not args:
        print(f"ok: {sum(run(game).values())} cases, game.exe as read")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
