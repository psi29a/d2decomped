# SPDX-License-Identifier: GPL-3.0-or-later
"""The Council's flail and cube rounds from game.exe's own code: FUN_00543a30 (a monster died) walking the Blackened
Temple record's death slot FUN_005bbc00, with its per-player callback LAB_005bb7b0, on the real 1.14d tables.

    uv run python council_rounds.py [--exe PATH] --expect > council_rounds.expect
    uv run python council_rounds.py [--exe PATH] [--mode all|closed|noland]      # the unsorted lines, with the extra fields

What runs for real (nothing of it is the claim's input): the quest-record factory FUN_00545d80 builds every record of the
quest table (kind, open byte +9), the first join FUN_00546270, the closer FUN_00544410 (mode closed), the maker's call
FUN_005bb550 and the attach FUN_005436b0 on each leader, FUN_00543a30 on each death, the death slot FUN_005bbc00, the
per-player walk FUN_005537d0, LAB_005bb7b0, the record lookup FUN_00543640, the carry test FUN_00558110 (over a real
inventory: header 0x1020304, cursor +0x20, the item list +0xc linked through item data +0x64, items of the real item classes
from FUN_006335f0), the superunique test FUN_005a0180 and the objects.txt row lookup FUN_00640e90.
Hooked (infrastructure, not the claim): the bit test / set FUN_0065c310 / FUN_0065c360 (a Python set, the quest bits of the
player's per-difficulty flag block), unit to player data FUN_006221a0, unit lookup FUN_00552f60, room and level of a unit
FUN_00620bb0 / FUN_0061a1b0, mode set FUN_00624690, event add FUN_005417d0, party walk FUN_00540510 and party id FUN_00554630
(solo), the log / client / packet senders. The drop FUN_00559a30 is a recorded call that answers "landed" (1), or "no room"
(0) in mode noland: its answer is given, not computed from a room.

Line (`all`): `NEED_A NEED_B LEVEL OPEN D1 D2 D3 aN`, each D `CODE:DROPS:FE` (the code of the item the leader's death asked for,
how many drops, then the record's flail-done and cube-done bytes +0xd / +0xe). The players' states: needs (needs the
Flail), flail, will (Khalim's Will held), khalim (the Act 3 quest word's bit 0 for the difficulty), box (Cube held),
flail+box, needs>box (picks up the Cube after the first death), cursor-flail (the Flail in hand).

Struct fields (docs/research/re/structs.tsv; the rows cite this block). V read in the 1.14d disassembly of game.exe:
  game +0x10f4 quest_state: FUN_00543640 0x543642 loads it; +0 head record, +0xc buffer, +8 started flag (quests.md:173, :597).
  game +0x1120 player_buckets: FUN_005537d0 0x55380e takes its address (the 128 buckets of the game's players, quests.md:309);
    the walk follows unit +0xe4 (0x55387d). The harness fills bucket 0 only: a one-chain list.
  quest_record +0 kind (FUN_00543640 0x543670), +0xf4 next (0x543674), +0x18 data (FUN_005bbc00 0x5bbc27), +9 open and +0xc
    state (quests.md:185, :456; the state is written by the hooked FUN_00544350).
  council_data (the Temple record's data) +0xd flail done, +0xe cube done (FUN_005bbc00 0x5bbc52, 0x5bbcc9, 0x5bbced), +0x3c
    flails wanted, +0x40 cubes wanted (LAB_005bb7b0 0x5bb82c, 0x5bb842; zeroed at 0x5bbc61).
  player_data +0x10, +0x14, +0x18 quest flag block handle by difficulty: LAB_005bb7b0 0x5bb7f6 reads [pdata + diff*4 + 0x10]
    (the stride and the three difficulties give the other two: I).
  inventory +0 header 0x1020304 (FUN_0063c1e0 0x63c1f0), +0xc first item (FUN_0063b2c0 0x63b2d8), +0x20 cursor item
    (0x63c1f8); item data +0x64 the next item (FUN_0063dfa0 0x63dfbe..0x63dfc3: item data + 0x5c, then +8).
  unit +0xe4 the next player of the chain (0x55387d); unit +0xb8 on a monster: the code FUN_005bbc00 stores before the drop
    (0x5bbc7b, 0x5bbcfa); monster_data +0x26 the superunique id (FUN_005a01e0 0x5a01f5, called at 0x543acc).
Not registered, bare offsets kept in the code with a comment: unit +8 (the harness copies the id there; U, no read traced),
quest_record +0xa (printed as `aN`: the doc calls +9 and +0xa both "open", quests.md:116 and :185; U which byte means what).
"""
import argparse
import itertools
import os
import struct
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
os.chdir(HERE)
import emu  # noqa: E402
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX  # noqa: E402

DEATH, FACTORY, MADE, ATTACH, JOIN, CLOSER = 0x543A30, 0x545D80, 0x5BB550, 0x5436B0, 0x546270, 0x544410
COUNCIL_DEATH = 0x5BBC00
TRAV, A3TOWN, A2TOWN = 83, 75, 40
FRAME = 5000
Q_ACT3 = 0x12
STATES = {
    "needs": dict(held=()), "flail": dict(held=("qf1",)), "will": dict(held=("qf2",)),
    "khalim": dict(held=(), khalim=True), "box": dict(held=("box",)), "flail+box": dict(held=("qf1", "box")),
    "needs>box": dict(held=(), later=("box",)),
    "cursor-flail": dict(held=(), cursor="qf1"),
}


class Rig:
    def __init__(self, exe):
        # game.exe's own FUN_00558110 (carry test), FUN_005a0180 (superunique test) and FUN_00640e90 (objects.txt row) run
        e = self.e = emu.Emu(exe, real=(0x558110, 0x5A0180, 0x640E90))
        emu.serve_files(e)
        e.crt_init()                                 # the string tables too (FUN_005259c0)
        e.w32(0x7A04F4, 1)                           # an expansion game (FUN_0044DCC0)
        if e.call(0x619300, 0, 1, 1) != 0:
            raise SystemExit("council_rounds: data tables failed to load")
        self.log = []
        self.bits = {}                    # (flags handle, word, bit) -> 1
        self.pdata, self.room_of, self.level_of, self.units = {}, {}, {}, {}
        self.next_handle, self.nextid, self.land = 0x1000, 0x9000, 1
        self.inv = {}
        self.cls = {}
        for c in range(e.r32(0x96CA58)):             # item class by its 4-letter code, from the game's own table
            rec = e.call(0x6335F0, c)
            self.cls.setdefault(e.read(rec + 0x80, 4).decode("latin1").strip(), c)
        h = e.hook
        h(0x6221A0, lambda c: self.pdata[c.arg(0)], 1)
        h(0x65C310, lambda c: int((c.arg(0), c.arg(1), c.arg(2)) in self.bits), 3)
        h(0x65C360, self.bit_set, 3)
        h(0x620BB0, lambda c: self.room_of.get(c.arg(0), 0), 1)
        h(0x61A1B0, lambda c: self.level_of.get(c.arg(0), 0xFFFFFFFF), 1)
        h(0x552F60, lambda c: self.units.get((c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)), 0), 1)
        h(0x624690, self.set_mode, 2)
        h(0x5417D0, lambda c: self.rec("event", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0), c.arg(1)), 4)
        h(0x559A30, self.drop, 5)
        h(0x5531C0, lambda c: self.rec("client", c.arg(0)) or (c.arg(0) | 0x100000), 1)
        h(0x538680, lambda c: self.rec("progress", c.mu.reg_read(UC_X86_REG_ECX), c.mu.reg_read(UC_X86_REG_EDX)), 0)
        h(0x544350, self.set_state, 2)
        h(0x544070, lambda c: 0, 2)
        h(0x639DF0, lambda c: 0, 2)
        h(0x545760, lambda c: self.rec("sweepflag", c.mu.reg_read(UC_X86_REG_EDX) & 0xFF), 0)
        h(0x540510, lambda c: self.rec("partycb", c.mu.reg_read(UC_X86_REG_ECX), c.arg(0)), 2)
        h(0x554630, lambda c: 0xFFFF, 0)
        h(0x553380, lambda c: self.rec("cue", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)), 1)
        h(0x545920, lambda c: self.rec("log", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)), 1)
        h(0x543F10, lambda c: self.rec("timer", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)), 1)
        h(0x546AC0, lambda c: self.rec("transfer", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0), c.arg(1)), 2)
        h(0x53AEC0, lambda c: self.rec("moveto", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0), c.arg(1)), 2)
        h(0x660E00, lambda c: 0, 2)
        h(0x544160, lambda c: self.rec("take", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)), 1)
        h(0x5DDFC0, lambda c: self.rec("kill", c.mu.reg_read(UC_X86_REG_EDX)), 3)
        h(0x5DFEE0, lambda c: self.rec("mist_from", c.mu.reg_read(UC_X86_REG_EDX)), 0)
        h(0x581F60, lambda c: self.rec("warp_use"), 0)
        h(0x61AED0, lambda c: self.rec("roomflag", c.arg(1)), 2)
        for a in (0x5BAE20, 0x5BB6C0, 0x5BB710, 0x5BB770, 0x5BAF70):   # the last-death marks, logged only
            h(a, lambda c, a=a: self.rec("lastdeath_cb", a), 1)
        h(0x40B430, lambda c: e.alloc(max(c.mu.reg_read(UC_X86_REG_EDX), 0x10)), 3)
        h(0x681EF0, lambda c: (e.mu.mem_write(c.arg(0), bytes([c.arg(1) & 0xFF]) * c.arg(2)), c.arg(0))[1], 0)
        h(0x544300, lambda c: self.rec("send", c.mu.reg_read(UC_X86_REG_EDX)), 3)
        h(0x544760, lambda c: 0, 1)
        h(0x53D670, lambda c: self.rec("flagpkt"), 4)
        h(0x53B280, lambda c: self.rec("pkt", 0x53B280), 2)
        self.game = e.alloc(0x2000)
        g = self.g = e.view("game", self.game)
        g.quest_state = e.alloc(0x20)
        qs = e.view("quest_state", g.quest_state)
        qs.started, qs.buffer = 1, e.alloc(0x10)
        g.frame = FRAME

    def rec(self, *a):
        self.log.append(a)
        return 0

    def bit_set(self, c):
        self.bits[(c.arg(0), c.arg(1), c.arg(2))] = 1
        return self.rec("bitset", c.arg(0), c.arg(1), c.arg(2))

    def set_mode(self, c):
        u, m = c.arg(0), c.arg(1)
        self.e.view("unit", u).mode = m
        return self.rec("mode", u, m)

    def drop(self, c):
        self.log.append(("drop", c.mu.reg_read(UC_X86_REG_EDX), c.arg(0)))
        return self.land

    def set_state(self, c):
        rec, st = c.mu.reg_read(UC_X86_REG_ECX), c.mu.reg_read(UC_X86_REG_EDX) & 0xFF
        self.e.view("quest_record", rec).state = st
        return self.rec("state", st)

    def reset(self):
        """A fresh case on the same booted rig: clear the Python side (the game's own tables stay)."""
        for d in (self.log, self.bits, self.pdata, self.room_of, self.level_of, self.units, self.inv):
            d.clear()
        self.g.player_buckets = 0
        self.g.frame = FRAME

    def handle(self):
        self.next_handle += 0x10
        return self.next_handle

    def player(self, pid, level, flags):
        """A player unit in `level`; `flags` {difficulty: [(word, bit)]} are quest bits already set."""
        e = self.e
        u = e.alloc(0x200)
        e.view("unit", u).id = pid
        pd = e.alloc(0x100)
        pdv = e.view("player_data", pd)
        for d in range(3):
            h = self.handle()
            pdv[f"quest_flags_{d}"] = h
            for w, b in flags.get(d, ()):
                self.bits[(h, w, b)] = 1
        self.pdata[u] = pd
        room = self.handle()
        self.room_of[u] = room
        self.level_of[room] = level
        self.units[(0, pid)] = u
        return u

    def link_players(self, players):
        e = self.e
        prev = 0
        for u in players:
            e.view("unit", u).player_next = 0
            if prev:
                e.view("unit", prev).player_next = u
            prev = u
        self.g.player_buckets = players[0] if players else 0

    def item(self, code):
        e = self.e
        u = e.alloc(0x40)
        v = e.view("unit", u)
        v.type, v["class"] = 4, self.cls[code]
        self.nextid += 1
        v.id, v.data = self.nextid, e.alloc(0x80)     # data: the item data
        return u

    def append_item(self, p, code):
        e = self.e
        inv, last = self.inv[p]
        it = self.item(code)
        if last:
            e.view("item_data", e.view("unit", last).data).next = it
        else:
            e.view("inventory", inv).first_item = it
        self.inv[p] = (inv, it)

    def give_inventory(self, p, codes, cursor=None):
        e = self.e
        inv = e.alloc(0x40)
        e.view("inventory", inv).magic = 0x1020304
        self.inv[p] = (inv, 0)
        for code in codes:
            self.append_item(p, code)
        if cursor:
            e.view("inventory", inv).cursor = self.item(cursor)
        e.view("unit", p).inventory = inv

    def monster_unit(self, cls):
        e = self.e
        m = e.alloc(0x200)
        v = e.view("unit", m)
        v.type, v["class"] = 1, cls
        self.nextid += 1
        v.id = self.nextid
        e.w32(m + 8, self.nextid)                    # bare: the harness copies the id to unit +8 (U, no read traced)
        room = self.handle()
        self.room_of[m] = room
        self.level_of[room] = TRAV
        self.units[(1, self.nextid)] = m
        return m


def build(rig, pid, level, state):
    spec = STATES[state]
    p = rig.player(pid, level, {0: [(Q_ACT3, 0)]} if spec.get("khalim") else {})
    rig.give_inventory(p, spec["held"], spec.get("cursor"))
    return p


def run(rig, people_spec, close=False):
    rig.reset()
    e = rig.e
    people = [build(rig, i + 1, lv, st) for i, (st, lv) in enumerate(people_spec)]
    rig.link_players(people)
    e.call(FACTORY, ecx=rig.game, limit=20000000)    # every record of the quest table, made by the game
    rec, r = 0, e.view("quest_state", rig.g.quest_state).records
    while r:
        q = e.view("quest_record", r)
        if q.kind == 0x13:
            rec = r
        r = q.next
    e.call(JOIN, 1, ecx=rig.game, edx=people[0], limit=20000000)   # the first player's join (0x532673 pushes 1)
    if close:                                        # the game's own closer, as the join path 0x54631e calls it
        e.call(CLOSER, ecx=0x13, regs={"eax": rig.game}, limit=100000)
    qr = e.view("quest_record", rec)
    d = e.view("council_data", qr.data)
    leaders = [rig.monster_unit(c) for c in (345, 346, 345)]
    for m, su in zip(leaders, (26, 27, 29)):         # monster data: flag 2 = superunique (+0x16), its id (+0x26)
        md = e.alloc(0x100)
        mdv = e.view("monster_data", md)
        mdv.flags, mdv.superunique = 2, su
        e.view("unit", m).data = md
    for m in leaders:
        e.call(ATTACH, 0x13, ecx=rig.game, edx=m, limit=600000)
        e.call(MADE, ecx=rig.game, edx=m, limit=600000)
    out = []
    for i, m in enumerate(leaders):
        if i == 1:
            for p, (st, _lv) in zip(people, people_spec):
                for code in STATES[st].get("later", ()):
                    rig.append_item(p, code)
        n0 = len(rig.log)
        e.call(DEATH, people[0], ecx=rig.game, edx=m, limit=2000000)
        drops = [x for x in rig.log[n0:] if x[0] == "drop"]
        code = struct.pack("<I", e.view("unit", m).death_item_code).decode("latin1").strip() if drops else "-"
        out.append(f"{code}:{len(drops)}:{d.flail_done}{d.cube_done}")
    out.append(f"a{e.read(rec + 0xA, 1)[0]}")      # bare: quest_record +0xa, which byte means what is U (see the header)
    return qr.open, out


def rows(rig, mode):
    """(line, expect_line) for a mode; expect_line is the test's input form."""
    if mode == "all":
        for k in STATES:
            ob, out = run(rig, [(k, TRAV)])
            yield [k, "-", 0, ob, *out]
        for k, s, lv in itertools.product(STATES, STATES, (TRAV, A3TOWN, A2TOWN)):
            ob, out = run(rig, [(k, TRAV), (s, lv)])
            yield [k, s, lv, ob, *out]
    elif mode == "closed":
        for k in STATES:
            ob, out = run(rig, [(k, TRAV)], close=True)
            yield [k, "-", 0, ob, *out]
    else:
        rig.land = 0
        for k, s in (("needs", None), ("needs", "needs"), ("box", None)):
            ob, out = run(rig, [(k, TRAV)] + ([(s, TRAV)] if s else []))
            yield ["noland", k, s, *out]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--exe", help="game.exe 1.14d (default: <data dir>/bin/game.exe)")
    ap.add_argument("--mode", default="all", choices=["all", "closed", "noland"])
    ap.add_argument("--expect", action="store_true", help="all three modes, sorted, as tests/council_rounds.expect")
    a = ap.parse_args()
    rig = Rig(a.exe)
    if not a.expect:
        for r in rows(rig, a.mode):
            print(*r)
        return
    lines = []
    for mode in ("all", "closed", "noland"):
        rig = rig if mode == "all" else Rig(a.exe)    # a fresh rig per mode: noland sets the drop's answer
        lines += [" ".join(str(x) for x in r[:6 if mode == "noland" else 7]) for r in rows(rig, mode)]
    print("\n".join(sorted(lines)))


if __name__ == "__main__":
    main()
