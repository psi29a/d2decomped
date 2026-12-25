# SPDX-License-Identifier: GPL-3.0-or-later
"""game.exe's gate on the monster bar's unique label, FUN_00452580, against d2d's rules::unique_label_made.

Run (from tools/emu, with D2_MPQ_DIR, D2_BUILD set and test_unique_label_gate built):
    $D2_BUILD/tests/test_unique_label_gate --oracle > answers.txt && .venv/bin/python monster_label_gate.py answers.txt --mutation-check

FUN_00452580 runs for real: it reads the side-panel state FUN_0045ae90 (DAT_007a5210) and the talk flag
FUN_004b3230 (DAT_007c0d29, its id out through ECX from DAT_007c0d25), both game.exe's own code over memory
this script sets. Only FUN_004ae360 / FUN_004ae380 (the unique and champion flags: both 1 here) and
FUN_004adea0 (the label builder, recorded) are hooked. A return of 1 means the label was made (the builder
ran); 0 means the plain Demon / Undead + DescStr label shows. Each "state talk made" line of d2d's answers
must equal game.exe's on all 8 inputs; --mutation-check flips the talk gate, then the state gate.
"""
import sys

import emu

SIDE_STATE = 0x7A5210      # FUN_0045ae90 returns it
TALK_ON = 0x7C0D29         # FUN_004b3230 returns it
TALK_ID = 0x7C0D25         # and writes it through ECX
GATE = 0x452580
FLAG_UNIQUE, FLAG_CHAMPION, BUILDER = 0x4AE360, 0x4AE380, 0x4ADEA0


def game_answers(machine):
    """Return {(state, talk): made} from FUN_00452580 run on game.exe."""
    built = []
    machine.hook(FLAG_UNIQUE, lambda e: 1, 0)
    machine.hook(FLAG_CHAMPION, lambda e: 1, 0)
    machine.hook(BUILDER, lambda e: built.append(1) or 0, 2)
    answers = {}
    scratch = machine.alloc(16)
    for state in range(4):
        for talk in (0, 1):
            machine.w32(SIDE_STATE, state)
            machine.w32(TALK_ON, talk)
            machine.w32(TALK_ID, 0x1234)
            built.clear()
            result = machine.call(GATE, ecx=scratch, edx=scratch)
            if result != int(bool(built)):
                raise SystemExit(f"state {state} talk {talk}: returned {result} but the builder ran {len(built)}x")
            answers[(state, talk)] = result
    return answers


def read_answers(path):
    """Parse d2d's "state talk made" lines."""
    answers = {}
    for line in open(path):
        state, talk, made = (int(word) for word in line.split())
        answers[(state, talk)] = made
    return answers


def diff(game, d2d):
    """The inputs where the two disagree."""
    return [key for key in sorted(game) if game[key] != d2d.get(key)]


def main():
    """Compare d2d's answers file with FUN_00452580 on game.exe, then run the mutants if asked."""
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    d2d = read_answers(sys.argv[1])
    game = game_answers(emu.Emu())
    bad = diff(game, d2d)
    if bad or len(d2d) != len(game):
        raise SystemExit(f"d2d differs from game.exe at {bad}")
    print(f"ok: {len(game)} FUN_00452580 gate cases match rules::unique_label_made")
    if "--mutation-check" in sys.argv:
        for name, fn in (("ignores the talk flag", lambda k, v: int(k[0] != 3)),
                         ("ignores the panel state", lambda k, v: int(not k[1]))):
            mutant = {k: fn(k, v) for k, v in d2d.items()}
            if not diff(game, mutant):
                raise SystemExit(f"mutant {name} was not caught")
            print(f"mutant {name}: caught at {diff(game, mutant)}")
        print("mutants ok")


if __name__ == "__main__":
    main()
