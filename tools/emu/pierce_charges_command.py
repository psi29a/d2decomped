# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004cd420 (pierce_charges_command) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pierce_charges_command.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004cd420

1. FUN_004cd420 (0x4cd420..0x4cd534) takes an owner unit in EAX and one missile
   on the stack, and gives that missile its pierce charges. missiles.md's Pierce
   section describes the job; its twin FUN_0059f940 runs from FUN_0059fa30 for
   the missiles a player casts, and this body is the variant the command path
   FUN_004cd540 tail-calls at 0x4cda63.
2. The owner passes when it is null or its type word `+0` is 0 (a player) or
   1 (a monster); any other type returns. The row index comes from
   `FUN_0064a3e0` (a type 3 missile gives its `+4`, any other missile gives 0),
   read against the tables header DAT_00744304 whose rows of 0x1a4 sit at
   `[+0xb64]` with the count at `[+0xb6c]`. The row's byte `+4` must carry the
   mask at DAT_006ce270, which is 4, the Pierce flag of the column list
   FUN_00661b20 walks. An index outside the count leaves the row at 0 and the
   flag test reads address 4; the one call site cannot reach that.
3. The chance is skill_pierce (`FUN_00625480`, stat 0xa6) plus item_pierce
   (`FUN_00625500`, stat 0x9c); a sum of 0 stops before any roll.
4. An owner that is a player and *not* the client's own player (`FUN_00463dd0`,
   names.tsv client_player) takes a flat chance of 100 and a seed of 0. The rest
   seed from the owner's stat 0x148 (`FUN_006253b0`, pierce_idx).
   `FUN_00650e40` writes that seed and 666 into the two state words.
5. Up to four draws come from the state: the low word times 0x6ac690c5 plus the
   high word becomes the new state, its low word times 0x51eb851f gives a value
   the high word's top 27 bits times 100 is subtracted from, and a value signed
   under the chance draws again. The count goes to the missile's own stat 0x148
   through `FUN_00627260`.

## The oracle

The tables header is memory the body walks itself: each case writes
`[DAT_00744304]`, a header with the row count at `+0xb6c` and two rows of 0x1a4
at `+0xb64`, each row carrying its own Pierce byte. The three stat getters, the
client-player lookup and the stat setter are hooked; `FUN_0064a3e0` and
`FUN_00650e40` run as game.exe wrote them.

Each case checks the ordered call trace, which carries the stat values read and
the charges handed to the setter, against a Python model. The fixed cases cover
a null owner, a player and a monster owner, owners of type 2 and 4, a missile
whose type sends the row lookup to row 0, rows with and without the Pierce
byte, a chance of 0, a negative chance, the largest chance, the client's own
player and another player's, and seeds that stop on the first draw and ones
that run to the fourth. Nineteen planted bugs are checked: the owner type gate
dropped and a null owner returning, the row byte test dropped and its mask 8,
the missile's row index ignored, the two pierce stats dropped one at a time, a
zero chance still rolling, the client-player test inverted with its flat chance
kept, the remote player reading the owner index anyway, three and five draws,
the seed read from the missile instead of the owner, the state's 666 dropped
and its multiplier changed, the setter's stat moved and the setter dropped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CD420
NAME = "pierce_charges_command"

TABLES = 0x744304             # PTR_DAT_00744304: the data tables header
MISSILE_ROWS = 0xB64          # the Missiles.txt rows, 0x1a4 each
ROW_COUNT = 0xB6C
ROW_FLAG = 0x4                # the row's byte +4, the Pierce flag
PIERCE_MASK = 0x6CE270        # DAT_006ce270: the mask the row's +4 is tested against
ROW_INDEX = 0x4               # a type 3 missile's row index
MISSILE = 3                   # the unit type whose row index the lookup returns
PLAYER = 0
MONSTER = 1
STAT_SKILL = 0xA6             # ItemStatCost skill_pierce
STAT_ITEM = 0x9C              # ItemStatCost item_pierce
STAT_IDX = 0x148              # pierce_idx
STAT_GET = 0x625480           # names.tsv unit_stat_value (unit, stat, layer)
STAT_ITEM_GET = 0x625500      # the item_pierce getter, same shape
STAT_IDX_GET = 0x6253B0       # the pierce_idx getter, same shape
CLIENT_PLAYER = 0x463DD0     # names.tsv client_player: no arguments
STAT_SET = 0x627260           # (unit, stat, value, layer)
OTHER_PLAYER_CHANCE = 100     # the flat chance for a player that is not the client's
STATE_HIGH = 666              # FUN_00650e40 writes it beside the seed
ROLLS = 4
STATE_MAGIC = 0x6AC690C5
DRAW_MAGIC = 0x51EB851F
DRAW_SCALE = 100
ROW_STRIDE = 0x1A4
ROWS = 2
CALL_LIMIT = 20000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    """One emulator for many runs: the hooks read the per-case config off the
    rig at call time, so each run only swaps the config."""

    def __init__(self, machine):
        self.machine = machine
        self.cfg = {}
        self.trace = []

    def install(self):
        m = self.machine
        rig = self

        def stat_get(e):
            rig.trace.append(("skill_pierce", _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(rig.cfg["stats"].get(_u32(e.arg(1)), 0))

        def item_get(e):
            rig.trace.append(("item_pierce", _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(rig.cfg["stats"].get(_u32(e.arg(1)), 0))

        def idx_get(e):
            rig.trace.append(("pierce_idx", _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(rig.cfg["stats"].get(_u32(e.arg(1)), 0))

        def client_player(e):
            rig.trace.append(("client_player",))
            return rig.cfg["client_player"]

        def stat_set(e):
            rig.trace.append(("set", _u32(e.arg(0)), _u32(e.arg(1)), _s32(e.arg(2))))
            return 0

        m.hook(STAT_GET, stat_get, 3)
        m.hook(STAT_ITEM_GET, item_get, 3)
        m.hook(STAT_IDX_GET, idx_get, 3)
        m.hook(CLIENT_PLAYER, client_player, 0)
        m.hook(STAT_SET, stat_set, 4)

    def run(self, cfg):
        self.cfg = cfg
        del self.trace[:]
        self.machine.call(FUNC, cfg["missile"], regs={"eax": cfg["owner"]},
                          limit=CALL_LIMIT)
        return list(self.trace)


def build(machine, seed, **overrides):
    """A tables header with two rows, an owner and a missile."""
    rng = random.Random(seed)
    cfg = dict(
        null_owner=rng.choice((False, False, True)),
        kind=rng.choice((PLAYER, PLAYER, MONSTER, 2, 4)),
        missile_type=rng.choice((MISSILE, MISSILE, MISSILE, 0, 2)),
        row=rng.randrange(ROWS),
        row_flag=rng.choice((ROW_FLAG, ROW_FLAG, ROW_FLAG, 0, 1, 2, 8)),
        row_flag_one=rng.choice((ROW_FLAG, ROW_FLAG, 0, 0, 1, 8)),
        skill=rng.choice((0, 0, 1, 30, 100, -5, 200)),
        item=rng.choice((0, 0, 1, 20, 60)),
        idx=rng.choice((0, 1, 7, 666, 0x7FFFFFFF, 0xFFFFFFFF)),
        client_player=rng.choice((True, True, False)),
    )
    cfg.update(overrides)

    header = _u32(machine.alloc(0xC00))
    rows = _u32(machine.alloc(ROWS * ROW_STRIDE))
    for i, flag in enumerate((cfg["row_flag"], cfg["row_flag_one"])):
        machine.mu.mem_write(rows + i * ROW_STRIDE + ROW_FLAG, bytes([flag & 0xFF]))
    machine.w32(header + MISSILE_ROWS, rows)
    machine.view("data_tables", header).missile_count = ROWS
    machine.w32(TABLES, header)

    if cfg["null_owner"]:
        owner = 0
    else:
        owner = _u32(machine.alloc(0x100))
        machine.view("unit", owner).type = cfg["kind"]

    missile = _u32(machine.alloc(0x100))
    missile_view = machine.view("unit", missile)
    missile_view.type = cfg["missile_type"]
    missile_view["class"] = cfg["row"]

    cfg["owner"] = owner
    cfg["missile"] = missile
    cfg["client_player"] = owner if cfg["client_player"] else _u32(machine.alloc(0x40))
    cfg["stats"] = {STAT_SKILL: cfg["skill"], STAT_ITEM: cfg["item"],
                    STAT_IDX: cfg["idx"]}
    cfg["row_flags"] = (cfg["row_flag"], cfg["row_flag_one"])
    return cfg


def _draws(seed, chance, claim=None):
    """How many draws the body makes before the value reaches the chance."""
    low = _u32(seed)
    high = 0 if claim == "seed_word_dropped" else STATE_HIGH
    magic = 0x6AC690C6 if claim == "state_magic" else STATE_MAGIC
    limit = 5 if claim == "rolls_five" else (3 if claim == "rolls_three" else ROLLS)
    target = _s32(_u32(chance))
    made = 0
    while made < limit:
        product = low * magic
        total = (product & 0xFFFFFFFF) + high
        carry = 1 if total > 0xFFFFFFFF else 0
        low = _u32(total)
        high = _u32((product >> 32) + carry)
        scaled = _u32((((low * DRAW_MAGIC) >> 32) >> 5) * DRAW_SCALE)
        value = _s32(_u32(low - scaled))
        if value >= target:
            return made
        made += 1
    return made


def model(cfg, claim=None):
    """The trace the run should produce; a claim plants one wrong rule the real
    code has to break."""
    trace = []
    owner = cfg["owner"]
    kind = cfg["kind"]

    if claim != "owner_type_gate_dropped":
        if owner != 0 and kind not in (PLAYER, MONSTER):
            return trace
    if claim == "null_owner_returns" and owner == 0:
        return trace

    index = cfg["row"] if cfg["missile_type"] == MISSILE else 0
    if claim == "missile_row_ignored":
        index = cfg["row"]
    flag = cfg["row_flags"][index]
    mask = 8 if claim == "row_mask_eight" else ROW_FLAG
    if claim != "row_flag_dropped" and not (flag & mask):
        return trace

    stats = cfg["stats"]
    trace.append(("skill_pierce", owner, STAT_SKILL))
    skill = _u32(stats[STAT_SKILL])
    trace.append(("item_pierce", owner, STAT_ITEM))
    item = _u32(stats[STAT_ITEM])

    if claim == "skill_pierce_dropped":
        chance = item
    elif claim == "item_pierce_dropped":
        chance = skill
    elif claim == "chance_minimum":
        chance = _u32(min(_s32(skill), _s32(item)))
    else:
        chance = _u32(skill + item)

    if chance == 0 and claim != "chance_zero_rolls":
        return trace

    remote = False
    if owner != 0 and kind == PLAYER:
        trace.append(("client_player",))
        remote = cfg["client_player"] != owner
        if claim == "client_player_inverted":
            remote = not remote

    if remote:
        chance = 0 if claim == "client_player_keeps_chance" else OTHER_PLAYER_CHANCE
        seed = 0
        if claim == "remote_reads_idx":
            trace.append(("pierce_idx", owner, STAT_IDX))
    else:
        unit = cfg["missile"] if claim == "seed_from_missile" else owner
        trace.append(("pierce_idx", unit, STAT_IDX))
        seed = _u32(stats[STAT_IDX])

    made = _draws(seed, chance, claim)
    stat = 0x149 if claim == "set_stat_other" else STAT_IDX
    if claim != "set_dropped":
        trace.append(("set", cfg["missile"], stat, made))
    return trace


def verify(rig, cfg, claim=None):
    want = model(cfg, claim)
    got = rig.run(cfg)
    if got != want:
        raise CaseFailure(f"trace {got!r} want {want!r}")


FIXED = (
    ("player_own", dict(null_owner=False, kind=PLAYER, missile_type=MISSILE, row=0,
                        row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=20, item=10, idx=7,
                        client_player=True)),
    ("player_remote", dict(null_owner=False, kind=PLAYER, missile_type=MISSILE, row=0,
                           row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=20, item=10, idx=7,
                           client_player=False)),
    ("monster_owner", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                           row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=0, item=30, idx=666,
                           client_player=True)),
    ("null_owner", dict(null_owner=True, kind=PLAYER, missile_type=MISSILE, row=0,
                        row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=5, item=5, idx=1,
                        client_player=True)),
    ("owner_type_two", dict(null_owner=False, kind=2, missile_type=MISSILE, row=0,
                            row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=5, item=5, idx=1)),
    ("owner_type_four", dict(null_owner=False, kind=4, missile_type=MISSILE, row=0,
                             row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=5, item=5, idx=1)),
    ("row_without_pierce", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                                row_flag=0, row_flag_one=ROW_FLAG, skill=20, item=10, idx=7)),
    ("row_other_flag", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                            row_flag=8, row_flag_one=ROW_FLAG, skill=20, item=10, idx=7)),
    ("missile_not_type_three", dict(null_owner=False, kind=MONSTER, missile_type=2, row=1,
                                    row_flag=0, row_flag_one=ROW_FLAG, skill=12, item=8, idx=9)),
    ("missile_row_one", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=1,
                             row_flag=0, row_flag_one=ROW_FLAG, skill=12, item=8, idx=9)),
    ("chance_zero", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                         row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=0, item=0, idx=7)),
    ("chance_negative", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                             row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=-30, item=10,
                             idx=7)),
    ("chance_one", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                        row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=1, item=0, idx=0)),
    ("chance_max", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                        row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=0x7FFFFFFF, item=0,
                        idx=0x11)),
    ("seed_zero", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                       row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=50, item=50, idx=0)),
    ("seed_large", dict(null_owner=False, kind=MONSTER, missile_type=MISSILE, row=0,
                        row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=50, item=50,
                        idx=0x7FFFFFFF)),
    ("remote_big_chance", dict(null_owner=False, kind=PLAYER, missile_type=MISSILE, row=0,
                               row_flag=ROW_FLAG, row_flag_one=ROW_FLAG, skill=90, item=90,
                               idx=3, client_player=False)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    if machine.read(PIERCE_MASK, 1)[0] != ROW_FLAG:
        raise SystemExit(f"DAT_{PIERCE_MASK:08x} is not the Pierce flag {ROW_FLAG}")
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("owner_type_gate_dropped", "null_owner_returns", "row_flag_dropped",
                  "row_mask_eight", "missile_row_ignored", "skill_pierce_dropped",
                  "item_pierce_dropped", "chance_minimum", "chance_zero_rolls",
                  "client_player_inverted", "client_player_keeps_chance",
                  "remote_reads_idx", "rolls_three", "rolls_five",
                  "seed_from_missile", "seed_word_dropped", "state_magic",
                  "set_stat_other", "set_dropped")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()