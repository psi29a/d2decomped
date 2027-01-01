# SPDX-License-Identifier: GPL-3.0-or-later
"""The potion handlers, game.exe 1.14d: FUN_005be3f0 (pSpell 3, healing and mana), FUN_005beac0
(pSpell 5, rejuvenation), FUN_005bef90 and FUN_005beda0 (pSpell 6, a state: antidote, thawing).

    export D2_MPQ_DIR=/path/to/data                        # its bin/game.exe
    uv run python potion_drink.py                          # game.exe against this file's model
    uv run python potion_drink.py --mutation-check         # and the mutants of the model it catches
    uv run python potion_drink.py --dump > ../../tests/potion_drink_cases.inc   # what d2d replays

# gaps-runs: 005be3f0, 005beac0, 005beda0, 005bef90
# gaps-runs: 0044be50, 0045c390, 0045c3e0, 00483360, 0062a5d0, 0062a620

Run natively: the four handlers, the class bonuses FUN_0062a5d0 / FUN_0062a620, the seed rolls
FUN_0045c3e0 / FUN_0045c390, FUN_00483360 (MulDiv) and FUN_0044be50 (the unit's type).
Hooked: the item's row (FUN_006335f0, a made Misc.txt record) and its calcs (FUN_00627c20, answered
per case), the unit's stats (FUN_00625480 reads, FUN_00627260 / FUN_006272b0 writes), the stat lists
(FUN_006256b0 find, FUN_006251f0 new, FUN_006252d0 its state, FUN_00626090 / FUN_006260b0 its expiry,
FUN_00625d00 / FUN_00627150 its stats, FUN_006277e0 / FUN_00626cd0 off), the state bits
(FUN_00639df0 / FUN_00639db0), the golem's share FUN_005c6870 (its own claim; identity here), the
events, the client's life bar and the rest, which answer 0.

Case lines (tests/game/test_potion_drink_cases.cpp):
    H unit cls vit ene kind calc len old left lo hi | rate frames lo hi
        unit p (player) or m (hireling), kind l (life) or m (mana), old / left the state already on
        (its stat per frame and its frames, 0 0 none)
    R unit cls life max_life mana max_mana pct_life pct_mana | life mana   (all 256ths)
    S self other ends len v1 v2 v3 stamina max_stamina | states | stamina
"""
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX

HEAL, REJUV, PUT, CLEAR = 0x5BE3F0, 0x5BEAC0, 0x5BEDA0, 0x5BEF90
TABLES_PTR = 0x744304
N_STATES, N_STATS = 200, 359
FRAME = 5000
# The state the potion puts on, and the other one its cstate may name.
OWN_STATE, OTHER_STATE = 100, 101
# The pSpell 6 potion's three stats: velocitypercent, hpregen, staminarecoverybonus.
POTION_STATS = (67, 74, 28)
# ItemStatCost rows this needs: ValShift and maxstat.
ROWS = {6: (8, 7), 7: (8, 0xFFFF), 8: (8, 9), 9: (8, 0xFFFF), 10: (8, 11), 11: (8, 0xFFFF),
        26: (0, 0xFFFF), 28: (0, 0xFFFF), 67: (0, 0xFFFF), 74: (0, 0xFFFF)}

MUTANTS = ("no_class_bonus", "barbarian_mana", "double_ge", "rate_rounds_up", "old_rate_dropped",
           "rejuv_int64", "cstate_kept", "zero_calc_sets", "stamina_at_max")


class Machine:
    """game.exe with a made unit, item row and stat lists."""

    def __init__(self):
        """Map the tables, game and unit the handlers read (FUN_005be3f0 and the rest)."""
        e = self.e = emu.Emu()
        tables = e.alloc(0x1000)
        rows = e.alloc(N_STATS * 0x144)
        for stat in range(N_STATS):
            shift, most = ROWS.get(stat, (0, 0xFFFF))
            e.mu.mem_write(rows + stat * 0x144 + 0x18, bytes((shift,)))
            e.mu.mem_write(rows + stat * 0x144 + 0x32, struct.pack("<H", most))
        e.w32(tables + 0xC4, N_STATES)
        e.w32(tables + 0xBD4, N_STATS)
        e.w32(tables + 0xBCC, rows)
        e.w32(TABLES_PTR, tables)
        self.rows = rows
        self.row = e.alloc(0x200)
        self.item = e.alloc(0x40)
        self.game = e.alloc(0x200)
        e.w32(self.game + 0xA8, FRAME)
        self.unit = e.alloc(0x100)
        self.hooks()

    def hooks(self):
        """Stand in for the stats, stat lists and state bits around the handlers."""
        e = self.e

        def new_list(em):
            """FUN_006251f0: a new stat list."""
            handle = self.next_handle
            self.next_handle += 1
            self.handles[handle] = {"expire": em.arg(2), "stats": {}}
            return handle

        def set_state(em):
            """FUN_006252d0: the list goes on as its state's."""
            self.lists[em.arg(1)] = self.handles[em.arg(0)]
            return 0

        def find(em):
            """FUN_006256b0: the state's list, 0 for none."""
            state = em.arg(1)
            if state not in self.lists:
                return 0
            return next(h for h, v in self.handles.items() if v is self.lists[state])

        def off(em):
            """FUN_006277e0: the list comes off."""
            gone = self.handles[em.arg(1)]
            self.lists = {k: v for k, v in self.lists.items() if v is not gone}
            return 0

        def expire_set(em):
            """FUN_006260b0: the list's expiry."""
            self.handles[em.arg(0)]["expire"] = em.arg(1)
            return 0

        def list_set(em):
            """FUN_00627150: a stat of the list."""
            self.handles[em.arg(0)]["stats"][em.arg(1)] = signed32(em.arg(2))
            return 0

        def unit_read(em):
            """FUN_00625480: the unit's stat."""
            return self.stats.get(em.arg(1), 0) & 0xFFFFFFFF

        def unit_set(em):
            """FUN_00627260: the stat set."""
            self.stats[em.arg(1)] = signed32(em.arg(2))
            return 0

        def unit_add(em):
            """FUN_006272b0: the stat added to."""
            self.stats[em.arg(1)] = self.stats.get(em.arg(1), 0) + signed32(em.arg(2))
            return 0

        e.hook(0x6335F0, lambda em: self.row, 1)
        e.hook(0x627C20, lambda em: self.calcs[em.arg(2)] & 0xFFFFFFFF, 3)
        e.hook(0x625480, unit_read, 3)
        e.hook(0x627260, unit_set, 4)
        e.hook(0x6272B0, unit_add, 4)
        e.hook(0x6256B0, find, 2)
        e.hook(0x6251F0, new_list, 5)
        e.hook(0x6252D0, set_state, 2)
        e.hook(0x626090, lambda em: self.handles[em.arg(0)]["expire"], 1)
        e.hook(0x6260B0, expire_set, 2)
        e.hook(0x625D00, lambda em: self.handles[em.arg(0)]["stats"].get(em.arg(1), 0) & 0xFFFFFFFF, 3)
        e.hook(0x627150, list_set, 4)
        e.hook(0x6277E0, off, 2)
        e.hook(0x626CD0, lambda em: 0, 1)
        e.hook(0x639DF0, lambda em: int(em.arg(1) in self.lists), 2)
        e.hook(0x45C4F0, lambda em: self.rows + em.mu.reg_read(UC_X86_REG_ECX) * 0x144, 0)
        e.hook(0x5C6870, lambda em: em.arg(0), 1)
        for address, nstack in {0x56C740: 1, 0x639DB0: 3, 0x625CE0: 2, 0x626E10: 3, 0x540E60: 2, 0x5417D0: 4,
                                0x451F50: 0, 0x571A10: 0}.items():
            e.hook(address, lambda em: 0, nstack)
        e.hook(0x5805D0, lambda em: 0x80, 0)

    def reset(self, unit, cls, stats, seed=(1, 666), lists=None):
        """A fresh unit with these stats, seed and state lists."""
        e = self.e
        e.mu.mem_write(self.unit, bytes(0x100))
        e.w32(self.unit, 0 if unit == "p" else 1)
        e.w32(self.unit + 4, cls)
        e.w32(self.unit + 0x20, seed[0])
        e.w32(self.unit + 0x24, seed[1])
        self.stats = dict(stats)
        self.handles, self.lists, self.next_handle = {}, {}, 1
        for state, (expire, values) in (lists or {}).items():
            handle = self.next_handle
            self.next_handle += 1
            self.handles[handle] = self.lists[state] = {"expire": expire, "stats": dict(values)}

    def item_row(self, state, ends, stats, calcs, length):
        """The Misc.txt record FUN_006335f0 answers."""
        e = self.e
        e.mu.mem_write(self.row, bytes(0x200))
        e.mu.mem_write(self.row + 0x98, struct.pack("<3h", state, *ends))
        e.mu.mem_write(self.row + 0x9E, struct.pack("<3h", *stats))
        e.mu.mem_write(self.row + 0xA4, struct.pack("<3I", 1, 2, 3))
        e.w32(self.row + 0xB0, 4)
        self.calcs = {1: calcs[0], 2: calcs[1], 3: calcs[2], 4: length}

    def call(self, address):
        """One handler on the unit and item."""
        return self.e.call(address, self.item, 0, 0, 0, 0, ecx=self.game, edx=self.unit)

    def seed(self):
        """The drinker's seed after."""
        return self.e.r32(self.unit + 0x20), self.e.r32(self.unit + 0x24)


def heal(m, case):
    """FUN_005be3f0 on one case: the rate, frames and seed."""
    unit, cls, vit, ene, kind, calc, length, old, left, lo, hi = case
    stat = 74 if kind == "l" else 26
    m.reset(unit, cls, {3: vit, 1: ene}, (lo, hi), {OWN_STATE: (FRAME + left, {stat: old})} if left else None)
    m.item_row(OWN_STATE, (-1, -1), (stat, -1, -1), (calc, 0, 0), length)
    m.call(HEAL)
    on = m.lists[OWN_STATE]
    return (on["stats"][stat], on["expire"] - FRAME, *m.seed())


def rejuv(m, case):
    """FUN_005beac0 on one case: life and mana after."""
    unit, cls, life, max_life, mana, max_mana, pct_life, pct_mana = case
    m.reset(unit, cls, {6: life, 7: max_life, 8: mana, 9: max_mana})
    m.item_row(-1, (-1, -1), (6, 8, -1), (pct_life, pct_mana, 0), 0)
    m.call(REJUV)
    return m.stats[6], m.stats[8]


def state_text(lists):
    """`state:frames:stat=value,...` per state on, `-` for none."""
    out = []
    for state in sorted(lists):
        on = lists[state]
        values = ",".join(f"{k}={v}" for k, v in sorted(on["stats"].items()))
        out.append(f"{state}:{on['expire'] - FRAME}:{values or '-'}")
    return " ".join(out) or "-"


def state_drink(m, case):
    """FUN_005bef90 on one case: the states and stamina after."""
    mine, other, ends, length, v1, v2, v3, stamina, max_stamina = case
    lists = {}
    if mine:
        lists[OWN_STATE] = (FRAME + mine, {67: 9, 74: 9})
    if other:
        lists[OTHER_STATE] = (FRAME + other, {74: 3})
    m.reset("p", 1, {10: stamina, 11: max_stamina}, lists=lists)
    m.item_row(OWN_STATE, (OWN_STATE if ends & 1 else -1, OTHER_STATE if ends & 2 else -1), POTION_STATS,
               (v1, v2, v3), length)
    m.call(CLEAR)
    return state_text(m.lists), m.stats[10]


def signed32(value):
    """A 32-bit word as signed."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value & 0x80000000 else value


def cdiv(a, b):
    """C's division: toward zero."""
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


def mul_div(value, times, over):
    """FUN_00483360."""
    if value < 0x100001:
        if times < 0x10001:
            return cdiv(signed32(value * times), over)
        if over <= times >> 4:
            return cdiv(times, over) * value
    elif over <= value >> 4:
        return cdiv(value, over) * times
    return cdiv(value * times, over)


def roll(lo, hi, bound):
    """FUN_0045c3e0: a seed step and its remainder."""
    if bound <= 0:
        return 0, lo, hi
    product = lo * 0x6AC690C5 + hi
    lo, hi = product & 0xFFFFFFFF, product >> 32
    return lo % bound, lo, hi


def model_heal(case, mutant):
    """The reading of FUN_005be3f0, with a mutant."""
    unit, cls, vit, ene, kind, calc, length, old, left, lo, hi = case
    amount = calc << 8
    half = amount + (amount >> 1)
    if mutant != "no_class_bonus":
        if unit == "m":
            amount = amount * 2 if kind == "l" else amount
        elif cls in (0, 3, 6):
            amount = half
        elif kind == "l":
            amount = amount * 2 if cls == 4 else amount
        else:
            amount = amount * 2 if cls in (1, 2, 5) or (cls == 4 and mutant == "barbarian_mana") else amount
    stat = vit if kind == "l" else ene
    if stat > 0:
        draw, lo, hi = roll(lo, hi, stat)
        chance, lo, hi = roll(lo, hi, 100)
        if chance < draw >> 1 or (mutant == "double_ge" and chance == draw >> 1):
            amount *= 2
    if mutant == "old_rate_dropped":
        old = 0
    total = old * left + amount
    rate = cdiv(total, left + length)
    if mutant == "rate_rounds_up" and total % (left + length):
        rate += 1
    return rate, left + length, lo, hi


def model_rejuv(case, mutant):
    """The reading of FUN_005beac0, with a mutant."""
    _, _, life, max_life, mana, max_mana, pct_life, pct_mana = case
    out = []
    for value, most, pct in ((life, max_life, pct_life), (mana, max_mana, pct_mana)):
        if pct <= 0:
            out.append(value)
            continue
        add = most if pct == 100 else (most * pct // 100 if mutant == "rejuv_int64" else mul_div(most, pct, 100))
        out.append(most if most < value + add else value + add)
    return tuple(out)


def model_state(case, mutant):
    """The reading of FUN_005bef90 / FUN_005beda0, with a mutant."""
    mine, other, ends, length, v1, v2, v3, stamina, max_stamina = case
    lists = {}
    if mine and not (ends & 1 and mutant != "cstate_kept"):
        lists[OWN_STATE] = {"expire": FRAME + mine, "stats": {67: 9, 74: 9}}
    if other and not (ends & 2 and mutant != "cstate_kept"):
        lists[OTHER_STATE] = {"expire": FRAME + other, "stats": {74: 3}}
    if length >= 1:
        on = lists.get(OWN_STATE)
        left = on["expire"] - FRAME if on else 0
        on = on or {"expire": 0, "stats": {}}
        lists[OWN_STATE] = on
        on["expire"] = FRAME + left + length
        for stat, value in zip(POTION_STATS, (v1, v2, v3)):
            if value == 0 and mutant != "zero_calc_sets":
                continue
            on["stats"][stat] = value
            if stat == 28 and value > 0 and (stamina < max_stamina or mutant == "stamina_at_max" and stamina == max_stamina):
                stamina = max_stamina + 0x100
    return state_text(lists), stamina


def build_cases(seed=20261231):
    """The heal, rejuvenation and state cases."""
    rng = random.Random(seed)
    heals, rejuvs, states = [], [], []
    # Misc.txt's calc1 and len, hp1..hp5 and mp1..mp5.
    potions = [("l", 30, 192), ("l", 60, 160), ("l", 100, 171), ("l", 180, 192), ("l", 320, 256),
               ("m", 20, 128), ("m", 40, 128), ("m", 80, 128), ("m", 150, 128), ("m", 250, 128)]
    for cls in range(7):
        for kind, calc, length in potions:
            heals.append(("p", cls, 0, 0, kind, calc, length, 0, 0, rng.randrange(1, 1 << 32), 666))
    for _ in range(140):
        kind, calc, length = rng.choice(potions)
        stat = rng.choice((1, 2, 5, 40, 150, 199, 200, 201, 500))
        left = rng.choice((0, 1, rng.randrange(1, 300)))
        heals.append(("p", rng.randrange(7), stat, stat, kind, calc, length, rng.randrange(1, 900) if left else 0, left,
                      rng.randrange(1, 1 << 32), rng.randrange(0, 1 << 32)))
    for life, max_life in ((0, 100 << 8), (50 << 8, 100 << 8), (99 << 8, 100 << 8), (100 << 8, 100 << 8),
                           (1234, 777 * 256 + 3), (1, 0x100000), (1, 0x100001), (1, 0x12345F), (1 << 8, 9000 * 256 + 255)):
        for pct in ((35, 35), (100, 100), (0, 35), (35, 0)):
            max_mana = max_life // 3 + 7
            rejuvs.append(("p", rng.randrange(7), life, max_life, min(life // 2, max_mana), max_mana, *pct))
    for _ in range(60):
        max_life, max_mana = rng.randrange(1, 12000 * 256), rng.randrange(1, 6000 * 256)
        rejuvs.append(("p", rng.randrange(7), rng.randrange(max_life + 1), max_life, rng.randrange(max_mana + 1), max_mana,
                       rng.choice((35, 100)), rng.choice((35, 100))))
    # A hireling: its class id is its MonStats row; no vitality of its own.
    for kind, calc, length in potions[:5]:
        for left in (0, 77):
            heals.append(("m", 338, 0, 0, kind, calc, length, 61 if left else 0, left, rng.randrange(1, 1 << 32), 666))
    # A hireling's maximum is whole life here; it has no mana.
    for max_life in (100, 401, 4097, 9001):
        for life in (0, 1, max_life * 128 + 77, max_life * 256):
            for pct in (35, 100):
                rejuvs.append(("m", 338, life, max_life * 256, 0, 0, pct, pct))
    for ends in range(4):
        for mine, other in ((0, 0), (300, 0), (0, 200), (300, 200)):
            states.append((mine, other, ends, 750, -15, 50, 0, 100, 500))
    for length in (0, 1, 750):
        for values in ((0, 0, 0), (50, 0, 10), (-5, 7, 0)):
            states.append((120, 0, 0, length, *values, 100, 500))
    for stamina in (499, 500, 501):
        states.append((0, 0, 0, 25, 0, 0, 50, stamina, 500))
        states.append((0, 0, 0, 25, 0, 0, -50, stamina, 500))
    return heals, rejuvs, states


def check(m, mutant, heals, rejuvs, states):
    """Cases where game.exe and the model differ, and each case's line."""
    differ, lines = 0, []
    for case in heals:
        got = heal(m, case)
        differ += got != model_heal(case, mutant)
        lines.append("H " + " ".join(map(str, case)) + " | " + " ".join(map(str, got)))
    for case in rejuvs:
        got = rejuv(m, case)
        differ += got != model_rejuv(case, mutant)
        lines.append("R " + " ".join(map(str, case)) + " | " + " ".join(map(str, got)))
    for case in states:
        got = state_drink(m, case)
        differ += got != model_state(case, mutant)
        lines.append("S " + " ".join(map(str, case)) + f" | {got[0]} | {got[1]}")
    return differ, lines


def main():
    """Check, mutation-check or dump the cases."""
    m = Machine()
    cases = build_cases()
    total = sum(map(len, cases))
    differ, lines = check(m, None, *cases)
    if differ:
        print(f"{differ} of {total} cases differ", file=sys.stderr)
        return 1
    if "--dump" in sys.argv:
        print("// Made by tools/emu/potion_drink.py --dump (game.exe 1.14d). Do not edit.")
        for line in lines:
            print(f'"{line}",')
        return 0
    if "--mutation-check" in sys.argv:
        survivors = []
        for mutant in MUTANTS:
            caught, _ = check(m, mutant, *cases)
            print(f"{'caught' if caught else 'SURVIVED'}: {mutant}: {caught} cases")
            survivors += [] if caught else [mutant]
        if survivors:
            return 1
    print(f"ok: {total} cases of FUN_005be3f0 / FUN_005beac0 / FUN_005bef90 (FUN_005beda0), 0 differ")
    return 0


if __name__ == "__main__":
    sys.exit(main())
