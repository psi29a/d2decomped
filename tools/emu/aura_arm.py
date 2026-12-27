# SPDX-License-Identifier: GPL-3.0-or-later
"""An aura's next pulse, by game.exe's own FUN_0056ce70 and FUN_0056cda0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python aura_arm.py gen 20000 1 > cases.tsv
    uv run python aura_arm.py game cases.tsv > g.txt      # `seq next` per case
    ../../build/tests/test_aura_next_frame --cases cases.tsv | diff g.txt -
    uv run python aura_arm.py inc 400 1 > ../../tests/aura_arm_cases.inc   # the test's fixture
    uv run python aura_arm.py --mutation-check

Both functions run for real on a planted Skills row, FUN_00646ca0 (the perdelay
calc), FUN_00540e60 (drop the unit's event) and FUN_005417d0 (file one) hooked.
Each case also checks, against the reading (a mismatch stops the run): the gate
(a skill id in range and row flag bit 5 or 6 at +4, else 0 and nothing called),
the calc asked for (+0x128, skill, level, unit), the event dropped (8, or 9 for
FUN_0056ce70 without its last argument) and the event filed with its frame and
arguments. A case line is `seq fn frame perdelay`; only the frame goes to d2d
(rules::aura_next_frame), which has neither the gate nor the events.
"""
import random
import sys

import emu

ITEM, AURA = 0x56CE70, 0x56CDA0      # event 9 / 8's and event 8's arming
DATA_TABLE = 0x744304
ROW_SIZE = 0x23C
MUTANTS = ("floor_six", "no_plus_one", "from_this_frame", "no_gate")


def gen(count, seed):
    """`seq fn frame perdelay`: frames and periods small, at multiples and large; never past 2^30."""
    rng = random.Random(seed)
    for seq in range(count):
        fn = rng.choice(("aura", "item"))
        perdelay = rng.choice((-100, -1, 0, 1, 4, 5, 6, 7, 25, 50, rng.randrange(-50, 400), rng.randrange(1 << 30)))
        period = max(perdelay, 5)
        frame = rng.choice((0, 1, rng.randrange(0, 2000), rng.randrange(0, 1 << 30),
                            rng.randrange(0, 1000) * period % (1 << 30) + rng.choice((0, 1, 2))))
        yield f"{seq} {fn} {frame} {perdelay}"


def expected_next(frame, perdelay, mutant=None):
    """The reading's frame (C division, toward zero)."""
    period = 6 if mutant == "floor_six" and perdelay < 6 else perdelay if perdelay > 5 else 5
    base = frame + period - (0 if mutant == "from_this_frame" else 1)
    return int(base / period) * period + (0 if mutant == "no_plus_one" else 1)


def game(lines, exe=None, mutant=None):
    """Run each case on game.exe; yields `seq next`. Raises on any call the reading doesn't expect."""
    e = emu.Emu(exe=exe)
    game_struct, unit, table, rows = e.alloc(0x100), e.alloc(0x100), e.alloc(0x1000), e.alloc(4 * ROW_SIZE)
    e.w32(DATA_TABLE, table)
    e.w32(table + 0xB98, rows)
    e.w32(table + 0xBA0, 4)
    now, calls = {}, []
    reg = e.mu.reg_read

    def calc(e):
        """FUN_00646ca0: record the call, answer the case's perdelay."""
        calls.append(("calc", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return now["perdelay"] & 0xFFFFFFFF

    def drop(e):
        """FUN_00540e60: record the dropped event."""
        calls.append(("drop", reg(emu.UC_X86_REG_ECX), reg(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1)))
        return 0

    def file(e):
        """FUN_005417d0: record the filed event."""
        calls.append(("file", reg(emu.UC_X86_REG_ECX), reg(emu.UC_X86_REG_EDX), e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    e.hook(0x646CA0, calc, 4)
    e.hook(0x540E60, drop, 2)
    e.hook(0x5417D0, file, 4)
    rng = random.Random(7)                                  # the gate's inputs, not part of the d2d diff
    gates = 0
    for text in lines:
        seq, fn, frame, perdelay = text.split()
        frame, now["perdelay"] = int(frame), int(perdelay)
        e.w32(game_struct + 0xA8, frame)
        flag = rng.choice((0x20, 0x40, 0x60, 0xFF))
        skill, level = rng.randrange(4), rng.randrange(1, 100)
        third, keyed = rng.randrange(1, 1000), rng.randrange(2)
        calc_offset = 0x1000 + rng.randrange(1000)
        for row in range(4):
            e.w32(rows + row * ROW_SIZE + 4, flag if row == skill else 0)
            e.w32(rows + row * ROW_SIZE + 0x128, calc_offset if row == skill else 0)

        def call(skill_id, fn=fn, third=third, level=level, keyed=keyed):
            """Arm with `skill_id` by the case's function."""
            calls.clear()
            if fn == "item":                                # (ECX game, EDX unit, stack, skill, level, last)
                return e.call(ITEM, third, skill_id & 0xFFFFFFFF, level, keyed, ecx=game_struct, edx=unit)
            return e.call(AURA, skill_id & 0xFFFFFFFF, level, keyed, ecx=game_struct, edx=unit)

        # the gate: ids out of range and a row with neither flag bit do nothing
        e.w32(rows + skill * ROW_SIZE + 4, rng.choice((0, 0x1F, 0x80, 0x9F)))
        closed = (skill, -1, 4, 0x7FFFFFFF)[gates % 4]
        gates += 1
        if call(closed) != 0 or calls:
            raise SystemExit(f"aura_arm: case {seq}: the gate let skill {closed} through: {calls}")
        e.w32(rows + skill * ROW_SIZE + 4, flag)
        if mutant == "no_gate" and call(-1) != 1:
            raise SystemExit(f"aura_arm: case {seq}: an id of -1 armed nothing")
        if call(skill) != 1:
            raise SystemExit(f"aura_arm: case {seq}: not armed")
        frame_next = expected_next(frame, now["perdelay"], mutant)
        if fn == "item":
            event = 8 if keyed else 9
            dropped = 0xFFFFFFFF if keyed else third
            filed = (event, frame_next, 0xFFFFFFFF, 0) if keyed else (event, frame_next, third, skill)
        else:
            event = 8
            dropped = 0xFFFFFFFF if keyed else skill
            filed = (8, frame_next, 0xFFFFFFFF, 0) if keyed else (8, frame_next, skill, level)
        want = [("calc", unit, calc_offset, skill, level), ("drop", game_struct, unit, event, dropped),
                ("file", game_struct, unit, *[value & 0xFFFFFFFF for value in filed])]
        if calls != want:
            raise SystemExit(f"aura_arm: case {seq}: calls {calls}, the reading says {want}")
        yield f"{seq} {frame_next}"


def inc(count, seed, exe=None):
    """The test's fixture: { frame, perdelay, next }."""
    cases = list(gen(count, seed))
    answers = list(game(cases, exe))
    print(f"// game.exe's FUN_0056cda0 / FUN_0056ce70 (tools/emu/aura_arm.py inc {count} {seed}): frame, perdelay, next.")
    for case, answer in zip(cases, answers):
        _, _, frame, perdelay = case.split()
        print(f"    {{ {frame}, {perdelay}, {answer.split()[1]} }},")


def mutation_check(exe=None):
    """Each mutant of the reading must be refused by game.exe."""
    cases = list(gen(200, 3))
    list(game(cases, exe))
    print("ok: 200 FUN_0056cda0 / FUN_0056ce70 cases")
    for mutant in MUTANTS:
        try:
            list(game(cases, exe, mutant))
        except SystemExit as refused:
            print(f"caught: {mutant}: {str(refused)[:80]}")
        else:
            raise SystemExit(f"aura_arm: mutant {mutant} was not caught")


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
        print("\n".join(gen(int(args[1]), int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in game(file, exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        inc(int(args[1]), int(args[2]), exe)
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
