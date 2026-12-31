# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: 005d8570 005b0e00 005c35c0 005c34b0
# gaps-runs: 005b15d0 00620c10 00648b90
"""What Taunt (srvdofunc 71, FUN_005d8570) leaves on the monster it takes in stock game.exe 1.14d: its AI (special 12 when
the put takes it), its next think and its path target.

    export D2_MPQ_DIR=/path/to/data                                  # its bin/game.exe and the MPQs
    uv run python taunt_after.py gen 20000 1 > cases.txt             # `align prior held level pending chase w1 w2 w3`
    uv run python taunt_after.py game < cases.txt > game.txt         # each case and `| special think path frames w1 w2 w3`
    ../../build/tests/test_taunt_after --taunt-after < cases.txt > d2d.txt
    uv run python taunt_after.py compare game.txt d2d.txt            # `N cases, M differ`; exit 1 on a difference
    uv run python taunt_after.py inc 160 7 > ../../tests/taunt_after_cases.inc

A case is the one monster the player casts Taunt at (a Zombie: MonAI row 3, no other think), its alignment (0 evil, 1
neutral: confused or attracted), what it carries before (`prior`: 0 nothing, its own think; 10 Dim Vision's state at level
`held`, special AI 10; 11 Howl's Terror (skill 77 level 1, no end callback), special 11; 12 Taunt's own state at level `held`,
special 12), Taunt's level, the frames to its queued think (`pending`, 1..60), its path target (`chase` 0 none, 1 the merc)
and its AI words (AI control +0x14..+0x1c). Each line ends with what the do leaves: the AI control's special (+0) and think
(+4: `own` the MonAI row's, `sN` special row N's), the path target (path +0x58: `caster`, `merc` or `-`), the frames to its
next think and the three words.
FUN_005d8570 (ECX game, EDX caster; skill 137, level) runs for real from its entry to its return: the put FUN_005c35c0
(+8 set, 0x5d8655: the neutral refusal 0x5c35e4, the special by the record's +0x4c), FUN_005c34b0 (special by the Skills
row's +0x82: 0x1b -> 12, 0x5c34fc), the AI toggle FUN_005b0e00 and its row FUN_005b15d0 (the special table 0x73d358, the
MonAI table 0x73ca18), then 0x5d8728 FUN_00540e60(unit, 2, 0), 0x5d8741 FUN_005417d0(unit, 2, frame + 1) and 0x5d874b
FUN_00620c10(unit, caster) -> FUN_00648b90 (path +0x58 / +0x5c / +0x60).
The Skills row is a fake table behind 0x744304 with +0x82 the taunt state's States.txt row (read from the MPQs) and no
aurastats. Hooked (inputs and side effects, not the claim): FUN_00553540 (the monster), FUN_005d8510 and FUN_00554200 (it
takes it: taunt_pick.py's claim), FUN_00646ca0 (0), FUN_006259b0 (the case's alignment), FUN_0056e2f0, FUN_005c3420 and
FUN_00623470 (pass: the monster walks with SwitchAI), FUN_00639df0 (no state 0x36), FUN_0058ede0 (the command list),
FUN_005b0d70 (no-op), FUN_005dd330 (taunt_leader.py's), FUN_00540e60 and FUN_005417d0 (each records its call: the event
list itself isn't modelled). FUN_0056e970, the state put, answers as curse_put.py checks it: the same Taunt level runs
longer (taken), a higher one held refuses it, anything else comes off (taken); when what comes off is Dim Vision's or a
lower Taunt's (put with FUN_005c3370), its end callback's toggle FUN_005b0e00(ctrl, 0) runs for real before the do (nothing
between the do's entry and the put reads the AI control).
d2d's side: Fight::spot with Taunt in a World, the monster as attack_mon with the case's state, special and words; after it
Monster::special / other, chase (0 the player's foe, 1 the merc's), next_act and ai_state .. ai_state3.
"""
import random
import sys

import emu

USAGE = "usage: taunt_after.py gen N SEED | game < CASES | compare GAME D2D | inc N SEED"
GLOBAL, SKILL, ROW = 0x744304, 137, 0x23C
ZOMBIE_AI = 3                            # MonAI.txt row 3 (Zombie): 0x73ca18 + 3 x 16 = {1, 0, 0x5efe20, 0}
SPECIALS, MONAI = 0x73D358, 0x73CA18
FRAME = 1000                             # the game's frame ([game + 0xa8])
PRIORS = (0, 10, 11, 12)


def gen_case(rng):
    """One case: `align prior held level pending chase w1 w2 w3`."""
    align = 1 if rng.random() < 0.2 else 0
    prior = rng.choice(PRIORS)
    level = rng.randint(1, 20)
    held = rng.choice((level, max(level - 1, 1), level + 1, rng.randint(1, 20)))
    words = [rng.choice((0, 0, 1, rng.randint(1, 60))) for _ in range(3)]
    return align, prior, held, level, rng.randint(1, 60), rng.randint(0, 1), *words


def gen(count, seed):
    rng = random.Random(seed)
    for _ in range(count):
        print(*gen_case(rng))


def taunt_state(e):
    """The taunt state's row in States.txt (FUN_005c34b0 compares the Skills row's +0x82 with it)."""
    text = e.mpq_file("data\\global\\excel\\States.txt").decode("latin-1").splitlines()
    head = text[0].split("\t")
    names = [dict(zip(head, line.split("\t"))).get("state") for line in text[1:]]
    return [name for name in names if name].index("taunt")


class Rig:
    """game.exe with the do's inputs hooked once; the caster, the monster and the merc."""

    def __init__(self):
        self.e = e = emu.Emu()
        self.game, self.caster, self.unit, self.merc = (e.alloc(0x200) for _ in range(4))
        self.data, self.ctrl, self.path, self.monstats = (e.alloc(0x200) for _ in range(4))
        table = e.alloc(0x1000)
        rows = e.alloc(ROW * (SKILL + 1))
        e.w32(GLOBAL, table)
        e.w32(table + 0xB98, rows)
        e.w32(table + 0xBA0, SKILL + 1)
        e.w32(table + 0xC4, 200)                 # States rows
        e.w32(table + 0xBD4, 400)                # ItemStatCost rows
        e.w32(table + 0xA80, 1000)               # MonStats rows (FUN_005b0e00 0x5b0e62)
        row = rows + SKILL * ROW
        self.state = taunt_state(e)
        e.mu.mem_write(row + 0x82, self.state.to_bytes(2, "little"))
        e.mu.mem_write(row + 0x54, (0xFFFF).to_bytes(2, "little"))   # no aurastats
        e.w32(self.game + 0xA8, FRAME)
        e.w32(self.caster, 0)                    # a player
        e.w32(self.caster + 0xC, 7)              # its id
        e.w32(self.merc, 1)
        e.w32(self.merc + 0xC, 8)
        e.w32(self.unit, 1)                      # the monster: class 0, its data and path
        e.w32(self.unit + 0xC, 9)
        e.w32(self.unit + 0x14, self.data)
        e.w32(self.unit + 0x2C, self.path)
        e.w32(self.data, self.monstats)
        e.w32(self.data + 0x28, self.ctrl)
        e.mu.mem_write(self.monstats + 0x1E, ZOMBIE_AI.to_bytes(2, "little"))
        self.thinks = {e.r32(MONAI + 16 * ZOMBIE_AI + 8): "own"}
        for special in (10, 11, 12):
            self.thinks[e.r32(SPECIALS + 16 * special + 8)] = f"s{special}"
        assert e.r32(MONAI + 16 * ZOMBIE_AI + 4) == 0 and e.r32(MONAI + 16 * ZOMBIE_AI + 0xC) == 0
        self.align, self.taken, self.calls = 0, True, []
        hooks = ((0x553540, lambda e: self.unit, 2), (0x5D8510, lambda e: 1, 0), (0x554200, lambda e: 1, 1),
                 (0x646CA0, lambda e: 0, 4), (0x6259B0, self.alignment, 1), (0x56E2F0, lambda e: 1, 0),
                 (0x5C3420, lambda e: 1, 1), (0x56E970, self.put, 0), (0x639DF0, self.state36, 2),
                 (0x623470, lambda e: 1, 0), (0x58EDE0, self.commands, 0), (0x5B0D70, lambda e: 0, 2),
                 (0x5DD330, self.record("leader"), 0), (0x540E60, self.record("drop"), 2),
                 (0x5417D0, self.record("file"), 4))
        for addr, fn, nstack in hooks:
            e.hook(addr, fn, nstack)

    def reg(self, name):
        return self.e.mu.reg_read(getattr(emu, "UC_X86_REG_" + name))

    def alignment(self, e):
        """FUN_006259b0(unit): its alignment (stat 0xac)."""
        assert e.arg(0) == self.unit
        return self.align

    def put(self, e):
        """FUN_0056e970(ECX record): the timed state put; nonzero (a node) when taken."""
        record = self.reg("ECX")
        assert e.r32(record + 4) == self.unit and e.r32(record + 0x1C) == self.state, hex(e.r32(record + 0x1C))
        self.calls.append(("put",))
        return self.unit if self.taken else 0

    def state36(self, e):
        """FUN_00639df0(unit, 0x36): the uninterruptable state, never on here."""
        assert e.arg(0) == self.unit and e.arg(1) == 0x36
        return 0

    def commands(self, e):
        """FUN_0058ede0(ECX game, EDX unit): its AI command list freed."""
        assert self.reg("EDX") == self.unit
        self.calls.append(("commands",))
        return 0

    def record(self, name):
        """A call recorded with ECX, EDX and its stack arguments."""
        def hook(e):
            assert self.reg("EDX") == self.unit if name != "leader" else self.reg("ECX") == self.unit
            self.calls.append((name, *(e.arg(k) for k in range({"leader": 0, "drop": 2, "file": 4}[name]))))
            return 0
        return hook

    def run(self, case):
        """The do on one case: (special, think, path target, frames to its next think, words)."""
        e = self.e
        align, prior, held, level, pending, chase, *words = case
        think = {0: MONAI + 16 * ZOMBIE_AI, 10: SPECIALS + 160, 11: SPECIALS + 176, 12: SPECIALS + 192}[prior]
        e.w32(self.ctrl, prior)
        e.w32(self.ctrl + 4, e.r32(think + 8))
        for k, word in enumerate(words):
            e.w32(self.ctrl + 0x14 + 4 * k, word)
        e.w32(self.path + 0x58, self.merc if chase else 0)
        self.align, self.calls = align, []
        # FUN_0056e970 (curse_put.py): a held Taunt of a higher level stays, the same one runs longer, else it comes off.
        self.taken = not (prior == 12 and held > level)
        if align != 1 and (prior == 10 or prior == 12 and held < level):   # FUN_005c3370's toggle as it comes off
            e.call(0x5B0E00, self.ctrl, 0, ecx=self.game, edx=self.unit, limit=100000)
        done = e.call(0x5D8570, SKILL, level, ecx=self.game, edx=self.caster, limit=400000)
        assert done == 1, done
        names = [call[0] for call in self.calls]
        drop, file = names.index("drop"), names.index("file")
        assert names[-3:] == ["leader", "drop", "file"] and drop + 1 == file, names
        assert self.calls[drop][1:] == (2, 0) and self.calls[file][1:] == (2, FRAME + 1, 0, 0), self.calls
        assert ("put" in names) == (align != 1)
        target = e.r32(self.path + 0x58)
        assert target != self.caster or (e.r32(self.path + 0x5C), e.r32(self.path + 0x60)) == (0, 7)
        path = {self.caster: "caster", self.merc: "merc", 0: "-"}[target]
        frames = self.calls[file][2] - FRAME
        return (e.r32(self.ctrl), self.thinks[e.r32(self.ctrl + 4)], path, frames,
                *(e.r32(self.ctrl + 0x14 + 4 * k) for k in range(3)))


def parse(line):
    """A case line's fields, or None when malformed."""
    try:
        v = tuple(int(x) for x in line.split())
    except ValueError:
        return None
    if len(v) != 9:
        return None
    align, prior, held, level, pending, chase, *words = v
    if align not in (0, 1) or prior not in PRIORS or not 1 <= held <= 99 or not 1 <= level <= 99 or not 1 <= pending <= 60:
        return None
    if chase not in (0, 1) or not all(0 <= w <= 1000 for w in words):
        return None
    return v


def game():
    """Each case of stdin with what game.exe's do leaves."""
    rig = Rig()
    for line in sys.stdin:
        if not line.strip():
            continue
        case = parse(line)
        if case is None:
            sys.exit(f"bad case: {line.strip()}")
        print(line.strip(), "|", *rig.run(case))


def inc(count, seed):
    """tests/taunt_after_cases.inc: each case with game.exe's answer, as the test's initializers."""
    print("// Stock game.exe 1.14d, FUN_005d8570 (Taunt) on one monster; generated by tools/emu/taunt_after.py inc.\n"
          "// align, prior, held, level, pending, chase, w1, w2, w3, then the special, the think (0 own, else the special row),"
          " the path target (0 none, 1 the merc, 2 the caster), the frames to its next think, the words")
    rig, rng = Rig(), random.Random(seed)
    for _ in range(count):
        case = gen_case(rng)
        special, think, path, frames, *words = rig.run(case)
        think_row = 0 if think == "own" else int(think[1:])
        print(f"    {{ {{ {', '.join(map(str, case[:6]))}, {{ {', '.join(map(str, case[6:]))} }} }},"
              f" {{ {special}, {think_row}, {('-', 'merc', 'caster').index(path)}, {frames}, {{ {', '.join(map(str, words))} }} }} }},")


def compare(game_path, d2d_path):
    """Line-for-line: `N cases, M differ`; exit 1 on a difference or a bad input."""
    def read(path):
        records = []
        for number, line in enumerate(open(path), 1):
            if not line.strip():
                continue
            case, sep, after = line.strip().partition(" | ")
            fields = after.split()
            if not sep or parse(case) is None or len(fields) != 7 or fields[2] not in ("caster", "merc", "-"):
                sys.exit(f"bad record, {path}:{number}: {line.strip()}")
            records.append(line.strip())
        return records
    ours, theirs = read(game_path), read(d2d_path)
    if not ours or len(ours) != len(theirs):
        sys.exit(f"bad input: {len(ours)} game lines, {len(theirs)} d2d lines")
    differ = [(a, b) for a, b in zip(ours, theirs) if a != b]
    for a, b in differ[:10]:
        print(f"game {a}\nd2d  {b}")
    print(f"{len(ours)} cases, {len(differ)} differ")
    sys.exit(1 if differ else 0)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] in ("gen", "inc"):
        (gen if sys.argv[1] == "gen" else inc)(int(sys.argv[2]), int(sys.argv[3]))
    elif len(sys.argv) == 2 and sys.argv[1] == "game":
        game()
    elif len(sys.argv) == 4 and sys.argv[1] == "compare":
        compare(sys.argv[2], sys.argv[3])
    else:
        sys.exit(USAGE)
