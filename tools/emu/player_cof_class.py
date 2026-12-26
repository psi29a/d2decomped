# SPDX-License-Identifier: GPL-3.0-or-later
"""Compare d2d's player COF weapon class with game.exe's FUN_0064f5b0 (the unit draw's COF name).

    $D2_BUILD/tests/test_player_cof_class --dump | .venv/bin/python player_cof_class.py [--mutation-check]

# gaps-runs: 0064f5b0

The in-game unit's COF is named by FUN_0046e740 -> FUN_0064fa00 -> FUN_0064f5b0 with `special` set (compcode.md "The
COF name"), the weapon class from the unit's resolver (FUN_0064f060), not from the look bytes (FUN_00504af0, the
char-select and roster previews). This runs game.exe's own FUN_0064f5b0 for a player (type 0, special 1) with the
resolver hooked to answer each of the fourteen class tokens in every mode 0..19 (composit_cof.py's rig), reads the
weapon-class token off the name it builds, and requires rules::player_cof_class (read from stdin: "token mode answer"
lines) to agree on every row. `--mutation-check` bends d2d's table three ways (death keeps the class, a throw keeps
every class, a throw keeps nothing) and requires each to differ from game.exe. No MPQs are read.
"""
import argparse
import hashlib
import sys
from pathlib import Path

import composit_cof as cof
import emu

CLASSES = ["hth", "1ht", "2ht", "1hs", "2hs", "bow", "xbw", "stf", "1js", "1jt", "1ss", "1st", "ht1", "ht2"]
MODES = range(20)
ONE_HAND = {"1hs", "1ht", "1js", "1jt", "1ss", "1st"}


class Rig(cof.World):
    """composit_cof's emulated game.exe with the resolver answering one chosen token."""

    answer = b"hth "

    def resolve(self, current):
        """The resolver: log, write an index, answer the chosen class token."""
        args = tuple(current.arg(i) for i in range(6))
        self.log.append(("resolve",) + args)
        current.w32(args[5], 1)
        return cof.word(self.answer)


def game_class(rig, token, mode):
    """The weapon class game.exe's FUN_0064f5b0 puts in a player's COF name (full 0, special 1)."""
    m = rig.m
    out, cell = m.alloc(cof.OUT_SIZE), m.alloc(8)
    m.mu.mem_write(out, b"\xaa" * cof.OUT_SIZE)
    m.w32(cell, cof.HTH)
    rig.answer = (token + " ").encode("ascii")
    rig.script = {"flag": 0}
    rig.run(cof.BUILD_COF, 1, 1, mode, 0, 2, out, cell, 0, 1)
    name = m.read(out, cof.OUT_SIZE).split(b"\0")[0].decode("latin-1")
    return name[-3:]


def read_d2d(lines):
    """d2d's answers: {(token, mode): class} from "token mode answer" lines."""
    table = {}
    for line in lines:
        parts = line.split()
        if len(parts) == 3 and parts[0] in CLASSES and parts[1].isdigit():
            table[(parts[0], int(parts[1]))] = parts[2]
    return table


def main():
    """Compare every (class, mode) with game.exe; with --mutation-check require three bent tables to differ."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != cof.GAME_SHA256:
        sys.exit("requires stock game.exe 1.14d (1.14.3.71)")
    d2d = read_d2d(sys.stdin.read().splitlines())
    if len(d2d) != len(CLASSES) * len(MODES):
        sys.exit(f"stdin holds {len(d2d)} rows, want {len(CLASSES) * len(MODES)} (pipe test_player_cof_class --dump)")
    rig = Rig(str(exe))
    real = {(token, mode): game_class(rig, token, mode) for token in CLASSES for mode in MODES}
    wrong = [(key, d2d[key], real[key]) for key in real if d2d[key] != real[key]]
    if wrong:
        sys.exit(f"d2d differs from game.exe: {wrong[:5]}")
    print(f"ok: {len(real)} (class, mode) rows match FUN_0064f5b0, e.g. 1hs/mode 11 -> {real[('1hs', 11)]}, bow/mode 11 -> {real[('bow', 11)]}")
    if options.mutation_check:
        bends = {
            "death-keeps-class": lambda token, mode, answer: token if mode in (0, 0x11) else answer,
            "throw-keeps-all": lambda token, mode, answer: token if mode == 0xB else answer,
            "throw-keeps-none": lambda token, mode, answer: "hth" if mode == 0xB else answer,
        }
        for name, bend in bends.items():
            bent = {key: bend(key[0], key[1], answer) for key, answer in d2d.items()}
            if bent == real:
                sys.exit(f"NOT caught: {name}")
            print(f"caught: {name}")
        print(f"ok: {len(bends)} deliberate defects all caught")


if __name__ == "__main__":
    main()
