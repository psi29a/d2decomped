# SPDX-License-Identifier: GPL-3.0-or-later
"""The missiles a charge release makes, and a nova's velocity, by game.exe's own code.

    export D2_MPQ_DIR=/path/to/d2 D2_PATCH_INSTALLER=/path/to/LODPatch_114d.exe
    uv run python release_missiles.py --mutation-check
    uv run python release_missiles.py inc > ../../tests/release_missiles_cases.inc

srvdofunc 36 (FUN_005d4db0), 37 (FUN_005d4e70 -> FUN_005d4150), 39
(FUN_005d3f90), 41 (FUN_005d5080), 143 (FUN_005d4f40 -> FUN_005d4870) and, for
the velocity it shares with 36, do 22 (FUN_005c9b50) run for real on 1.14d's
tables, with FUN_005d3cf0 (the count's missile), FUN_005d3da0 (the count's
prgcalc), FUN_00663270 (a missile's velocity), FUN_004efc20 (skill 280's
Param2) and the seed code.

Hooked: the target (FUN_00553540) and its spot (FUN_0056d2c0), the state's
list and count (FUN_006256b0, FUN_00625d00), the calc FUN_00646ca0 (the case's
value for the field asked), the missile's make FUN_0059fa30 (its params noted),
the data writes FUN_0064a710 / FUN_0064a760, the room finds FUN_00620bb0 /
FUN_00463740 (every point is in a room) and the nova FUN_0056d400 (its
arguments noted; its ring is not run).

Not covered: what FUN_0059fa30 makes of its params, the path callbacks
(tools/emu/ring_range.py, wobble_route.py), points off the map.

A case line is `func skill lvl count target seed calc1 calc2 calc3 aurarange
calc138 param2`; an answer is `seed_low seed_high velocity` and then
`missile:x:y:dx:dy:data` for each missile made (x, y and data from the target;
velocity -1 when no nova was asked for).
"""
# gaps-runs: 0x5d4db0 0x5d4150 0x5d4870 0x5d3f90 0x5d5080
import random
import sys

from unicorn.x86_const import UC_X86_REG_EDX

import drlg

FUNCS = {22: 0x5C9B50, 36: 0x5D4DB0, 37: 0x5D4E70, 39: 0x5D3F90, 41: 0x5D5080, 143: 0x5D4F40}
NOVA_SKILLS = (48, 130)          # Nova and Howl, the latter's calc1 a velocity adder
SPOT = (700, 900)
MULTIPLIER = 0x6AC690C5
M32 = 0xFFFFFFFF
MUTANTS = ("ring_step_one", "no_hop_plus_one", "hops_on_every_143", "spread_zero_kept", "scatter_swapped",
           "scatter_no_circle", "no_velocity_adder", "spread_no_step")
# FUN_005d4150 / FUN_005d4870's offsets, read off the run at step 1 and checked against the circle below.
RING = None


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"release_missiles: {what}")


def signed(value, bits=32):
    """A field as the game reads it."""
    value &= (1 << bits) - 1
    return value - (1 << bits) if value >> (bits - 1) else value


def step(low, high):
    """One step of a unit seed."""
    product = low * MULTIPLIER + high
    return product & M32, product >> 32


def roll(seed, span):
    """FUN_0045c390: a draw under `span`, none when it isn't positive."""
    if span <= 0:
        return seed, 0
    seed = step(*seed)
    return seed, (seed[0] & (span - 1) if span & (span - 1) == 0 else seed[0] % span)


class Game:
    """game.exe with its tables loaded, a unit, and the hooks."""

    def __init__(self):
        """Read the rows and plant the hooks."""
        e = self.e = drlg.boot()
        tables = e.r32(0x744304)
        self.table, count = e.r32(tables + 0xB98), e.r32(tables + 0xBA0)
        missiles = e.r32(0x96C794)
        self.rows = {}
        for skill in range(count):
            row = self.table + skill * 0x23C
            state = signed(e.r16(row + 0x80), 16)
            if (122 <= state <= 127 and e.r32(row + 4) & 4) or skill in NOVA_SKILLS:
                ids = [signed(e.r16(row + 0x48 + 2 * k), 16) for k in range(3)]
                self.rows[skill] = {
                    "stat": signed(e.r16(row + 0x54), 16), "state": state, "missiles": ids, "charge": skill not in NOVA_SKILLS,
                    "vel": {m: (e.mu.mem_read(missiles + m * 0x1A4 + 0x9A, 1)[0], e.mu.mem_read(missiles + m * 0x1A4 + 0x9B, 1)[0])
                            for m in ids if m > 0},
                    "calcs": [e.r32(row + 0x38 + 4 * k) for k in range(3)], "range": e.r32(row + 0x64), "calc1": e.r32(row + 0x138)}
        need(len(self.rows) == 8, f"six charge-ups and two novas: {sorted(self.rows)}")
        self.game, self.unit, self.target, self.missile = (e.alloc(0x200) for _ in range(4))
        self.now = {}
        self._hooks()

    def _hooks(self):
        """Plant the stand-ins the module docstring lists."""
        e = self.e

        def target(e):
            """FUN_00553540: the unit's target."""
            return self.target if self.now["target"] else 0

        def spot(e):
            """FUN_0056d2c0: the target's spot."""
            if not self.now["target"]:
                return 0
            e.w32(e.arg(0), SPOT[0])
            e.w32(e.arg(1), SPOT[1])
            return 1

        def list_of(e):
            """FUN_006256b0: the state's list."""
            return 0x10000 if self.now["count"] else 0

        def stat(e):
            """FUN_00625d00: the charges held."""
            return self.now["count"]

        def calc(e):
            """FUN_00646ca0: the case's value for the field asked."""
            need((e.arg(0), e.arg(2), e.arg(3)) == (self.unit, self.now["skill"], self.now["lvl"]), "calc args")
            row, field = self.rows[self.now["skill"]], e.arg(1)
            if field == M32:
                return 0
            if field == row["calc1"]:
                return self.now["calc138"] & M32
            if field in row["calcs"]:
                return self.now["calcs"][row["calcs"].index(field)] & M32
            need(field == row["range"], f"calc offset {field:x}")
            return self.now["calcs"][3] & M32

        def make(e):
            """FUN_0059fa30: the params' flags, owner, row, spot, offset, skill and level."""
            at = e.mu.reg_read(UC_X86_REG_EDX)
            flags, owner, row = e.r32(at), e.r32(at + 4), e.r32(at + 0x10)
            need(owner == self.unit and e.r32(at + 0x2C) == self.now["skill"] and e.r32(at + 0x30) == self.now["lvl"], "make args")
            need(flags == (1 if self.now["func"] == 39 else 3), f"make flags {flags}")
            self.now["made"].append([row, signed(e.r32(at + 0x14)) - SPOT[0], signed(e.r32(at + 0x18)) - SPOT[1],
                                     signed(e.r32(at + 0x1C)) if flags & 2 else 0, signed(e.r32(at + 0x20)) if flags & 2 else 0, 0])
            return self.missile

        def data28(e):
            """FUN_0064a710: the missile's data +0x28."""
            need(e.arg(0) == self.missile, "data missile")
            self.now["made"][-1][5] = e.arg(1)               # 37 / 143: the hops; 41: its seed
            return 0

        def data2c(e):
            """FUN_0064a760: 41's way, y << 16 + x."""
            made = self.now["made"][-1]
            need(e.arg(1) == ((made[4] & 0xFFFF) << 16) + (made[3] & 0xFFFF) & M32, "way word")
            return 0

        def nova(e):
            """FUN_0056d400: the ring's missile and velocity."""
            need(e.arg(2) == self.now["skill"] and e.arg(3) == self.now["lvl"], "nova args")
            need(e.arg(0) == (self.unit if self.now["func"] == 22 else self.target), "nova round")
            self.now["made"].append([e.arg(1), 0, 0, 0, 0, 0])
            self.now["velocity"] = signed(e.arg(4))
            return 0

        e.hook(0x553540, target, 2)
        e.hook(0x56D2C0, spot, 2)
        e.hook(0x6256B0, list_of, 2)
        e.hook(0x625D00, stat, 3)
        e.hook(0x646CA0, calc, 4)
        e.hook(0x59FA30, make, 0)
        e.hook(0x64A710, data28, 2)
        e.hook(0x64A760, data2c, 2)
        e.hook(0x620BB0, lambda e: 1, 1)
        e.hook(0x463740, lambda e: 1, 1)
        e.hook(0x56D400, nova, 5)

    def answer(self, line):
        """One release on a case line."""
        func, skill, lvl, count, target, seed, c1, c2, c3, aura, calc138, param2 = map(int, line.split())
        e = self.e
        self.now = {"func": func, "skill": skill, "lvl": lvl, "count": count, "target": target, "calcs": [c1, c2, c3, aura],
                    "calc138": calc138, "made": [], "velocity": -1}
        e.w32(self.table + 280 * 0x23C + 0x14C, param2)
        e.w32(self.unit + 0x20, seed)
        e.w32(self.unit + 0x24, 0x29A)
        e.call(FUNCS[func], skill, lvl, ecx=self.game, edx=self.unit)
        made = " ".join(":".join(map(str, m)) for m in self.now["made"])
        return f"{e.r32(self.unit + 0x20)} {e.r32(self.unit + 0x24)} {self.now['velocity']} {made}".strip()


def model(line, rows, mutant=None):
    """The reading of the six functions."""
    func, skill, lvl, count, target, low, c1, c2, c3, aura, calc138, param2 = map(int, line.split())
    row = rows[skill]
    seed = (low, 0x29A)
    held = min(max(count, 1), 3) if row["charge"] else 1
    missile = row["missiles"][held - 1]
    calcs = (c1, c2, c3)
    own = calcs[held - 1] if row["calcs"][held - 1] != M32 else 0
    reach = own or (aura if row["range"] != M32 else 0)
    spread_seed = None
    if func in (37, 143):
        seed = step(*seed)
    if func == 39:
        seed = step(*seed)
        scatter = (seed[0], 0x29A)
    if func == 41:
        if mutant != "spread_no_step":
            seed = step(*seed)
        spread_seed = (seed[0], 0x29A)
    out = []
    velocity = -1

    def answer():
        """The line `Game.answer` gives."""
        made = " ".join(":".join(map(str, m)) for m in out)
        return f"{seed[0]} {seed[1]} {velocity} {made}".strip()

    if not target and func != 22:
        return answer()
    if func == 36 and lvl <= 0:
        return answer()
    if missile <= 0:
        return answer()
    if func in (22, 36):
        vel, per_level = row["vel"][missile]
        adder = calc138 if row["calc1"] != M32 and mutant != "no_velocity_adder" else 0
        velocity = vel + per_level * lvl // 8 + adder
        out.append([missile, 0, 0, 0, 0, 0])
        return answer()
    if func == 39:
        if reach:
            for _ in range(signed(reach * reach)):
                scatter, first = roll(scatter, 2 * reach)
                scatter, second = roll(scatter, 2 * reach)
                dx, dy = reach - first, reach - second
                if mutant == "scatter_swapped":
                    dx, dy = dy, dx
                if dx * dx + dy * dy <= reach * reach or mutant == "scatter_no_circle":
                    out.append([missile, dx, dy, 0, 0, 0])
        return answer()
    if func == 41:
        for _ in range(own):
            spread_seed = step(*spread_seed)
            dx = spread_seed[0] % 0x28 - 0x14
            spread_seed = step(*spread_seed)
            dy = spread_seed[0] % 0x28 - 0x14
            if (dx, dy) == (0, 0) and mutant != "spread_zero_kept":
                dx = 0x14
            out.append([missile, 0, 0, dx, dy, spread_seed[0]])
        return answer()
    stride = 1 if mutant == "ring_step_one" else reach
    hops = param2 + (0 if mutant == "no_hop_plus_one" else 1)
    for index in range(0, 64, max(stride, 1)):
        dx, dy = RING[index]
        data = hops if func == 37 or missile == 0x238 or mutant == "hops_on_every_143" else 0
        out.append([missile, 0, 0, dx, dy, data])
    return answer()


def read_ring(game):
    """The 64 offsets, from a step-1 release of each ring function: both lists, one circle."""
    global RING
    skill = next(s for s, row in game.rows.items() if row["charge"] and row["missiles"][0] > 0)
    lists = []
    for func in (37, 143):
        game.answer(f"{func} {skill} 1 1 1 5 1 1 1 1 0 0")
        lists.append([(made[3], made[4]) for made in game.now["made"]])
    need(len(lists[0]) == 64 and lists[0] == lists[1], "both ring lists hold the same 64 offsets")
    need(all(800 <= dx * dx + dy * dy <= 950 for dx, dy in lists[0]) and len(set(lists[0])) == 64, f"a circle of 30: {lists[0]}")
    RING = lists[0]


def gen(rows, count, seed):
    """Every func on the rows it can take; counts past both ends, no target, empty and large calcs."""
    rng = random.Random(seed)
    charges = sorted(s for s, row in rows.items() if row["charge"])
    for _ in range(count):
        func = rng.choice((22, 36, 37, 39, 41, 143))
        skill = rng.choice(NOVA_SKILLS) if func == 22 or (func == 36 and rng.random() < 0.5) else rng.choice(charges)
        lvl = rng.choice((0, 1, 7, 8, 20, 25, 60))
        count_held = rng.randrange(1, 4)
        if func == 39:
            calcs = [rng.choice((0, 1, 3, 4, 8)) for _ in range(4)]
        elif func == 41:
            calcs = [rng.choice((0, 1, 4, 9, 40)) for _ in range(4)]
        else:
            calcs = [rng.choice((0, 2, 4, 5, 16, 64)) for _ in range(4)]
        if func in (37, 143) and not (calcs[min(count_held, 3) - 1] and rows[skill]["calcs"][count_held - 1] != M32) \
                and not (calcs[3] and rows[skill]["range"] != M32):
            continue                      # a step of 0: game.exe's ring loop would not end, and no 1.14d row has one
        yield " ".join(map(str, [func, skill, lvl, count_held, int(rng.random() < 0.9), rng.getrandbits(32)]
                           + calcs + [rng.choice((0, 2, 18, 40)), rng.randrange(0, 5)]))


def effective(line, rows):
    """The case with 0 for the calc fields its row leaves empty, which game.exe never asks for."""
    fields = line.split()
    row = rows[int(fields[1])]
    for at, empty in zip(range(6, 11), [c == M32 for c in row["calcs"]] + [row["range"] == M32, row["calc1"] == M32]):
        if empty:
            fields[at] = "0"
    return " ".join(fields)


def inc(count, seed):
    """The C++ test's frozen rows and answers, a spread of each function."""
    game = Game()
    read_ring(game)
    print("// Stock game.exe 1.14d's answers (tools/emu/release_missiles.py inc): the rows' missiles")
    print("// { skill, { a, b, c }, { vel, per level of each } }, then case lines and answers (the module docstring")
    print("// gives both).")
    print("constexpr ReleaseRow kReleaseRows[] = {")
    for skill, row in sorted(game.rows.items()):
        ids = row["missiles"]
        speeds = [row["vel"].get(m, (0, 0)) for m in ids]
        print(f"    {{ {skill}, {{ {', '.join(map(str, ids))} }}, "
              f"{{ {', '.join(f'{{ {v}, {p} }}' for v, p in speeds)} }} }},")
    print("};")
    print("constexpr ReleaseCase kReleaseCases[] = {")
    seen = {}
    for line in gen(game.rows, 6000, seed):
        fields = line.split()
        func, lvl, target = int(fields[0]), int(fields[2]), int(fields[4])
        if seen.get(func, 0) >= count or lvl == 0 or not target:
            continue
        line = effective(line, game.rows)
        answer = game.answer(line)
        if len(answer) > 900:
            continue
        seen[func] = seen.get(func, 0) + 1
        print(f'    {{ "{line}",\n      "{answer}" }},')
    print("};")


def mutation_check():
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game()
    read_ring(game)
    cases = list(gen(game.rows, 3000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c, game.rows)) for c, g in zip(cases, got) if g != model(c, game.rows)]
    need(not wrong, f"{len(wrong)} differ from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} releases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, game.rows, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """Run the command line's verb (the module docstring lists them)."""
    if sys.argv[1:] == ["--mutation-check"]:
        mutation_check()
    elif sys.argv[1:] == ["inc"]:
        inc(16, 9)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
