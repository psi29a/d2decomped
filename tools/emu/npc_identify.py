# SPDX-License-Identifier: GPL-3.0-or-later
"""Cain's identify, by game.exe's own FUN_00578460 (FUN_0062a530 and FUN_00576d90 under it).

    export D2_MPQ_DIR=/path/to/d2
    uv run python npc_identify.py --mutation-check
    uv run python npc_identify.py gen 20000 1 > cases.txt
    uv run python npc_identify.py game cases.txt > g.txt
    ../../build/tests/test_npc_identify --cases cases.txt > d.txt && sed "s/ code=[^ ]*//" g.txt | diff - d.txt
    uv run python npc_identify.py inc 120 1 > ../../tests/npc_identify_cases.inc   # test_npc_identify's fixture

Hooked, each answering from the case and with its arguments checked: the talked
NPC FUN_00554d00 and the unit lookup FUN_00552f60, the player data FUN_006221a0
and the quest bit FUN_0065c310, the inventory walk FUN_0063b2c0 / FUN_0063dfa0 /
FUN_0063dfd0 / FUN_0063e020, the gold reads and writes (FUN_00625480,
FUN_0053ff00, FUN_00627260, FUN_006272b0, FUN_00623460), the identify
FUN_00562590, the client lookup FUN_005531c0 and the reply FUN_0053d740.
FUN_0062a530, FUN_00576d90, FUN_006280a0 and FUN_00628250 run for real.

A case line is `seq talk class q0 q1 gold stash n item...`: talk 1 when the guid
is the talked NPC (0: another unit, 2: no unit), q0 / q1 quest 4's bits, an item
`where:identified` with where inv, cube, stash, worn or belt. An answer is
`seq code=C gold=G stash=S ids=BITS` (code: S->C 0x2a's, `-` for none; ids: each
item identified after).
"""
# gaps-runs: 0x578460 0x62a530 0x576d90
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

IDENTIFY = 0x578460
CAINS = (0xF4, 0xF5, 0xF6, 0x109, 0x208)
CLASSES = CAINS + (0x93, 0x96, 0xF3, 0xF7, 0x10A, 0x207, 0x209)
NODES = {"inv": (1, 0), "cube": (1, 3), "stash": (1, 4), "worn": (3, 0xFF), "belt": (2, 0)}
MUTANTS = ("stash_identified", "no_free_on_reward_due", "stash_gold_unused", "charge_when_nothing", "any_class")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"npc_identify: {what}")


def gen(count, seed):
    """Talked NPC, class, quest bits, gold around the fee and short item lists."""
    rng = random.Random(seed)
    for seq in range(count):
        items = [f"{rng.choice(list(NODES))}:{int(rng.random() < 0.3)}" for _ in range(rng.randrange(0, 7))]
        fee = 100 * sum(1 for i in items if i.split(":")[0] in ("inv", "cube", "worn") and i[-1] == "0")
        total = max(0, fee + rng.choice((-100, -1, 0, 1, 50, 100000)))
        gold = rng.choice((0, total, total // 2, rng.randrange(0, total + 1)))
        talk = rng.choice((1,) * 10 + (0, 2))
        cls = rng.choice(CAINS) if rng.random() < 0.8 else rng.choice(CLASSES)
        yield " ".join([str(seq), str(talk), str(cls), str(int(rng.random() < 0.15)), str(int(rng.random() < 0.15)),
                        str(gold), str(total - gold), str(len(items))] + items)


class Game:
    """game.exe with a player, an NPC and the hooked calls."""

    def __init__(self, exe=None):
        """Plant game, player, NPC and quest buffers and hook what FUN_00578460 calls out to."""
        e = self.e = emu.Emu(exe=exe)
        self.game, self.player, self.npc, self.other = (e.alloc(0x200) for _ in range(4))
        self.inventory, self.pdata, self.client = e.alloc(0x40), e.alloc(0x80), e.alloc(0x10)
        self.quests = [e.alloc(0x10) for _ in range(3)]
        e.w32(self.player + 0x60, self.inventory)
        for at, quest in enumerate(self.quests):
            e.w32(self.pdata + 0x10 + 4 * at, quest)
        self.now = {}

        def regs(e):
            """The call's ECX and EDX."""
            return e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)

        def talked(e):
            """FUN_00554d00: the NPC the player talks to."""
            need(regs(e) == (self.game, self.player), "talk args")
            return self.npc

        def unit(e):
            """FUN_00552f60: the case's unit for the guid."""
            need(regs(e) == (self.game, 1) and e.arg(0) == 0x1234, "lookup args")
            return {0: self.other, 1: self.npc, 2: 0}[self.now["talk"]]

        def bit(e):
            """FUN_0065c310: quest 4's bit on the difficulty's record."""
            need(e.arg(0) == self.quests[self.now["diff"]] and e.arg(1) == 4 and e.arg(2) in (0, 1), "quest args")
            return self.now["bits"][e.arg(2)]

        def walk_from(e, after):
            """The inventory node after `after` (None: the first), else 0."""
            at = 0 if after is None else self.now["nodes"].index(after) + 1
            return self.now["nodes"][at] if at < len(self.now["nodes"]) else 0

        def first(e):
            """FUN_0063b2c0: the first inventory node."""
            need(e.arg(0) == self.inventory, "walk inventory")
            return walk_from(e, None)

        def gold(e):
            """FUN_00625480: the carried (0xe) or stashed (0xf) gold."""
            need(e.arg(0) == self.player and e.arg(1) in (0xE, 0xF) and e.arg(2) == 0, "gold args")
            return self.now["gold"][e.arg(1)]

        def add(e):
            """FUN_0053ff00: gold added, floored at 0."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == self.player, "add unit")
            stat = e.mu.reg_read(UC_X86_REG_EDX)
            self.now["gold"][stat] = max(0, self.now["gold"][stat] + e.s32(e.mu.reg_read(emu.UC_X86_REG_ESP) + 4))
            return 0

        def put(e):
            """FUN_00627260: a stat written."""
            need(e.arg(0) == self.player, "set unit")
            self.now["gold"][e.arg(1)] = e.arg(2)
            return 0

        def bank(e):
            """FUN_006272b0: gold added to the stash."""
            need(e.arg(0) == self.player and e.arg(1) == 0xF, "bank add")
            self.now["gold"][0xF] += e.s32(e.mu.reg_read(emu.UC_X86_REG_ESP) + 12)
            return 0

        def identify(e):
            """FUN_00562590: the item identified, recorded."""
            need(regs(e) == (self.game, self.player), "identify args")
            self.now["done"].append(e.arg(0))
            data = e.r32(e.arg(0) + 0x14)
            e.w32(data + 0x18, e.r32(data + 0x18) | 0x10)
            return 0

        def reply(e):
            """FUN_0053d740: the S->C 0x2a reply, its code kept."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == self.client and e.mu.reg_read(UC_X86_REG_EDX) & 0xFF == 0x2A, "reply client")
            need(e.arg(2) == 0xFFFFFFFF and e.arg(1) == self.now["gold"][0xE], f"reply args {e.arg(1)} {e.arg(2)}")
            self.now["codes"].append(e.arg(0))
            return 0

        e.hook(0x554D00, talked, 0)
        e.hook(0x552F60, unit, 1)
        e.hook(0x6221A0, lambda e: self.pdata, 1)
        e.hook(0x65C310, bit, 3)
        e.hook(0x63B2C0, first, 1)
        e.hook(0x63DFA0, lambda e: walk_from(e, e.arg(0)), 1)
        e.hook(0x63DFD0, lambda e: e.arg(0), 1)
        e.hook(0x63E020, lambda e: self.now["types"][e.arg(0)], 1)
        e.hook(0x625480, gold, 3)
        e.hook(0x53FF00, add, 1)
        e.hook(0x627260, put, 4)
        e.hook(0x6272B0, bank, 4)
        e.hook(0x623460, lambda e: 0x7FFFFFFF, 1)
        e.hook(0x562590, identify, 1)
        e.hook(0x5531C0, lambda e: self.client, 1)
        e.hook(0x53D740, reply, 4)

    def answer(self, line):
        """One FUN_00578460 on a case line."""
        seq, talk, cls, q0, q1, gold, stash, count, *items = line.split()
        need(int(count) == len(items), "a malformed case")
        e = self.e
        brk = e.brk
        nodes, types = [], {}
        for at, text in enumerate(items):
            where, identified = text.split(":")
            item, data = e.alloc(0x40), e.alloc(0x80)
            e.w32(item, 4)
            e.w32(item + 4, at)
            e.w32(item + 0x14, data)
            e.w32(data + 0x18, 0x10 if identified == "1" else 0)
            e.mu.mem_write(data + 0x45, bytes([NODES[where][1]]))
            nodes.append(item)
            types[item] = NODES[where][0]
        diff = int(seq) % 3
        e.mu.mem_write(self.game + 0x6D, bytes([diff]))
        e.w32(self.npc + 4, int(cls))
        e.w32(self.other + 4, int(cls))
        self.now = {"talk": int(talk), "bits": (int(q0), int(q1)), "diff": diff, "nodes": nodes, "types": types,
                    "gold": {0xE: int(gold), 0xF: int(stash)}, "done": [], "codes": []}
        now = self.now
        e.call(IDENTIFY, 0x1234, ecx=self.game, edx=self.player)
        need(len(now["codes"]) <= 1, "two replies")
        ids = "".join("1" if e.r32(e.r32(item + 0x14) + 0x18) & 0x10 else "0" for item in nodes)
        e.brk = brk
        code = now["codes"][0] if now["codes"] else "-"
        return f"{seq} code={code} gold={now['gold'][0xE]} stash={now['gold'][0xF]} ids={ids or '-'}"


def model(line, mutant=None):
    """The reading, line for line: the witness the mutation check compares."""
    seq, talk, cls, q0, q1, gold, stash, _count, *items = line.split()
    gold, stash = int(gold), int(stash)
    split = [t.split(":") for t in items]
    ids = [identified == "1" for _, identified in split]
    where = ("inv", "cube", "worn") + (("stash",) if mutant == "stash_identified" else ())
    todo = [at for at, (place, _) in enumerate(split) if place in where and not ids[at]]
    code = None
    if talk != "1":
        code = 9
    elif int(cls) not in CAINS and mutant != "any_class":
        code = "-"
    elif not todo and mutant != "charge_when_nothing":
        code = 9
    if code is None:
        free = q0 == "1" or (q1 == "1" and mutant != "no_free_on_reward_due")
        fee = 0 if free else 100 * len(todo)
        have = gold if mutant == "stash_gold_unused" else gold + stash
        if have < fee:
            code = 12
        else:
            paid = min(gold, fee)
            gold, stash = gold - paid, stash - (fee - paid)
            for at in todo:
                ids[at] = True
            code = 3
    bits = "".join("1" if i else "0" for i in ids) or "-"
    return f"{seq} code={code} gold={gold} stash={stash} ids={bits}"


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(4000, 3))
    got = [game.answer(case) for case in cases]
    wrong = [(c, g, model(c)) for c, g in zip(cases, got) if g != model(c)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(cases)} identify cases")
    for mutant in MUTANTS:
        caught = sum(g != model(c, mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def comparable(count, seed):
    """The cases d2d's command takes: the talked NPC a Cain."""
    return [c for c in gen(count * 3, seed) if c.split()[1] == "1" and int(c.split()[2]) in CAINS][:count]


def inc(count, seed, exe=None):
    """Print the test's fixture: the cases d2d's command takes (the talked NPC a Cain) and game.exe's answers."""
    game = Game(exe)
    cases = comparable(count, seed)
    print(f"// game.exe's FUN_00578460 (tools/emu/npc_identify.py inc {count} {seed}): a case line, then its answer.")
    for case in cases:
        print(f'    {{ "{case}", "{game.answer(case)}" }},')


def main():
    """Run the command line's verb (the module docstring lists them)."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["--mutation-check"]:
        mutation_check(exe)
    elif len(args) == 3 and args[0] == "gen":
        print("\n".join(comparable(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        game = Game(exe)
        with open(args[1], encoding="ascii") as file:
            for case in file:
                print(game.answer(case.strip()))
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
