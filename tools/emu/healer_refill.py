# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's healer talk (FUN_00578d30, called from FUN_00578e70 for Akara, Malah, Atma, Fara, Jamella, Ormus) as the oracle for the life, mana and stamina a player has after the visit.

    python healer_refill.py gen [N [SEED]] > cases.tsv
    python healer_refill.py game cases.tsv > game.tsv
    test_healer_refill --heal-stats cases.tsv | grep -E '^[A-Za-z_]\\w* -?[0-9]+( -?[0-9]+){5}$' > d2d.tsv
    diff game.tsv d2d.tsv          # no output: every case agrees

A case is `id life maxlife mana maxmana stamina maxstamina`, each in 256ths: the stats
when the player talks to the healer. `game` prints `id life mana stamina maxlife maxmana maxstamina`.

What runs for real: FUN_00578d30 at its entry (ecx = the NPC record, edx = the player unit,
one stack argument = the NPC unit id the owner check compares). In it the maxima come from
FUN_00625d10 / FUN_00625d60 / FUN_00625db0 (stats 7, 9, 0xb through the full stat list
getter), the current values from FUN_00625480 and the sets from the real setter FUN_00627260
(0x578d74, 0x578da4, 0x578dd6), each only when the current value is below the maximum
(jae at 0x578d6c, 0x578d9c, 0x578dce, unsigned). Hooked (not the claim): the owner check
FUN_00554d00 (returns the case's NPC id), the client update FUN_00548520 (recorded), the
poison/freeze state getter FUN_006256b0 (no state), the curse removal FUN_00578c20 (none),
the unit walker for merc and pets FUN_00574de0 (none), and the NPC feedback FUN_00553380,
which runs only when something changed (0x578e48; counted). The unit's stats other than the six are zero, so no item adds to a maximum.
"""
import random
import sys

import skill_tips
from unicorn.x86_const import UC_X86_REG_EDX

STAT = {"life": 6, "maxlife": 7, "mana": 8, "maxmana": 9, "stamina": 10, "maxstamina": 11}
ORDER = ("life", "maxlife", "mana", "maxmana", "stamina", "maxstamina")
HEAL = 0x578d30
NPC_ID = 0x1234


class Oracle:
    def __init__(self):
        self.e = e = skill_tips.boot()
        self.unit = e.alloc(0x200)                          # dword 0 = 0: a player
        self.stat_list = e.alloc(0x100)
        e.w32(self.unit + 0x5C, self.stat_list)
        self.npc = e.alloc(0x200)
        self.sent = []
        self.replies = 0
        e.hook(0x554d00, lambda e: NPC_ID, 0)
        e.hook(0x548520, self.send, 2)                      # ecx = unit, edx = stat id, (value, unit) on the stack
        e.hook(0x6256b0, lambda e: 0, 2)
        e.hook(0x578c20, lambda e: 0, 0)
        e.hook(0x574de0, lambda e: 0, 2)
        e.hook(0x553380, self.feedback, 1)
        self.reset()

    def send(self, e):
        self.sent.append((e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def feedback(self, e):
        self.replies += 1
        return 0

    def reset(self):
        self.e.mu.mem_write(self.stat_list, bytes(0x100))
        self.e.w32(self.stat_list + 0x10, 0x80000000)       # a base list
        self.sent.clear(); self.replies = 0

    def get(self, stat): return self.e.call(0x625480, self.unit, stat, 0) & 0xFFFFFFFF

    def put(self, stat, value): self.e.call(0x627260, self.unit, stat, value, 0)

    def vector(self): return [self.get(STAT[n]) for n in ("life", "mana", "stamina", "maxlife", "maxmana", "maxstamina")]

    def run(self, vals):
        self.reset()
        for name in ORDER: self.put(STAT[name], vals[name])
        self.e.call(HEAL, NPC_ID, ecx=self.npc, edx=self.unit)
        return self.vector()


def cases(path):
    for line in open(path):
        f = line.split()
        if f: yield f[0], dict(zip(ORDER, map(int, f[1:7])))


def gen(n=20000, seed=1):
    r = random.Random(seed)
    rows = [  # id life maxlife mana maxmana stamina maxstamina
        ("full", 23296, 23296, 11520, 11520, 26112, 26112),
        ("stamina_low", 23296, 23296, 11520, 11520, 3 * 256, 26112),
        ("all_low", 5 * 256, 23296, 0, 11520, 0, 26112),
        ("frac", 1, 23296 + 77, 1, 11520 + 99, 1, 26112 + 13),
        ("above_max", 30000, 23296, 12000, 11520, 27000, 26112),
        ("max_zero", 5000, 0, 5000, 0, 5000, 0),
    ]
    for i in range(n):
        ml, mm, ms = r.randrange(256, 1 << 20), r.randrange(0, 1 << 18), r.randrange(256, 1 << 18)
        pick = lambda m: r.choice((0, m, r.randrange(0, m + 1), r.randrange(0, m + 1) & ~0xff, min(m + r.randrange(1, 4000), (1 << 21) - 1)))
        rows.append((f"r{i}", pick(ml), ml, pick(mm), mm, pick(ms), ms))
    for row in rows: print(*row)


def main():
    a = [x for x in sys.argv[1:] if x != "-v"]
    if a and a[0] == "gen":
        if len(a) > 3 or not all(arg.lstrip("-").isdigit() for arg in a[1:]): sys.exit(__doc__)
        return gen(*map(int, a[1:]))
    if len(a) != 2 or a[0] != "game": sys.exit(__doc__)
    o = Oracle()
    for cid, vals in cases(a[1]):
        print(cid, *o.run(vals))
        if "-v" in sys.argv: print(cid, "sent", o.sent, "feedback", o.replies, file=sys.stderr)


if __name__ == "__main__":
    main()
