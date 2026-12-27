# SPDX-License-Identifier: GPL-3.0-or-later
"""Switching the automap's layer and leaving the game, by game.exe's own FUN_00458d40 and FUN_0045a5c0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_layers.py --mutation-check

FUN_00458d40 takes the layer id in EDI; FUN_0045a5c0 takes nothing. Hooked, each recorded with the current map at
the call: the save FUN_004584c0, the trees' free FUN_00458680, the load FUN_00458750, a cel file's free
FUN_00478a00, the allocator FUN_0040b380 and the free FUN_0040b3c0. d2d isn't run (automap-verified.md).

A case is a run of layer ids, then leaving with some of the four cel files loaded.
"""
# gaps-runs: FUN_00458d40 FUN_0045a5c0
import random
import sys

import checked_emu
from unicorn.x86_const import UC_X86_REG_ECX

CURRENT, HEAD, FILES = 0x7A5164, 0x7A5160, (0x7A5168, 0x7A516C, 0x7A5170, 0x7A5174)
MUTANTS = ("reload_same", "new_each_time", "load_before_save", "keep_files", "keep_maps")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_layers: {what}")


def gen(count, seed):
    """Short walks over a few layers, then which cel files are loaded."""
    rng = random.Random(seed)
    for _ in range(count):
        walk = [rng.randrange(rng.choice((2, 4, 100))) for _ in range(rng.randrange(1, 12))]
        yield walk, [rng.random() < 0.7 for _ in range(4)]


class Game:
    """game.exe with the hooked calls."""

    def __init__(self, exe=None):
        """Hook what the two call out to."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.log, self.maps = [], {}

        def current():
            """The layer id of the current map, -1 none."""
            at = e.r32(CURRENT)
            return e.r32(at) if at else -1

        def alloc(e):
            """FUN_0040b380: a layer map (0x1c bytes), its words dirty."""
            need(e.mu.reg_read(UC_X86_REG_ECX) == 0x1C, "the map's size")
            at = e.alloc(0x1C)
            e.mu.mem_write(at, b"\xaa" * 0x1C)
            self.log.append("new")
            return at

        e.hook(0x40B380, alloc, 2)
        e.hook(0x4584C0, lambda e: self.log.append(f"save {current()}"), 0)
        e.hook(0x458680, lambda e: self.log.append(f"clear {current()}"), 0)
        e.hook(0x458750, lambda e: self.log.append(f"load {current()}"), 0)
        e.hook(0x478A00, lambda e: self.log.append(f"cels {e.mu.reg_read(UC_X86_REG_ECX):#x}"), 0)
        e.hook(0x40B3C0, lambda e: self.log.append("free"), 2)

    def answer(self, walk, loaded):
        """The calls a walk and the leave make, in order."""
        e = self.e
        self.log, made = [], []
        e.w32(HEAD, 0)
        e.w32(CURRENT, 0)
        for index, address in enumerate(FILES):
            e.w32(address, 0x1000 + index if loaded[index] else 0)
        for layer in walk:
            at = e.call(0x458D40, regs={"edi": layer})
            need(e.r32(at) == layer and e.r32(CURRENT) == at, "the current map")
            if at not in made:
                made.append(at)
                words = [e.r32(at + o) for o in range(4, 0x18, 4)]
                need(words == [0] * 5, f"a new map's words {words}")
        chain, node = [], e.r32(HEAD)
        while node:
            chain.append(node)
            node = e.r32(node + 0x18)
        need(chain == made[::-1], "the maps' chain")
        e.call(0x45A5C0)
        need(e.r32(HEAD) == 0 and e.r32(CURRENT) == 0 and all(e.r32(a) == 0 for a in FILES), "what leaving zeroes")
        return self.log


def model(walk, loaded, mutant=None):
    """The reading: the witness the mutation check compares."""
    out, known, current = [], [], -1
    for layer in walk:
        if layer not in known or mutant == "new_each_time":
            known.append(layer)
            out.append("new")
        if layer != current or mutant == "reload_same":
            if mutant == "load_before_save":
                out += [f"load {layer}", f"save {current}", f"clear {current}"]
            else:
                out += [f"save {current}", f"clear {current}", f"load {layer}"]
            current = layer
    out += [f"save {current}", f"clear {current}"]
    if mutant != "keep_files":
        # FUN_0045a5c0 hands each loaded file to FUN_00478a00 in slot order
        out += ["cels" for is_loaded in loaded if is_loaded]
    if mutant != "keep_maps":
        out += ["free"] * len(known)
    return out


def shape(log):
    """A log with the cel frees' register left out."""
    return ["cels" if entry.startswith("cels") else entry for entry in log]


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = list(gen(500, 3))
    got = [shape(game.answer(*case)) for case in cases]
    wrong = [(c, g, model(*c)) for c, g in zip(cases, got) if g != model(*c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap layer walks")
    for mutant in MUTANTS:
        caught = sum(g != model(*c, mutant=mutant) for g, c in zip(got, cases))
        need(caught, f"mutant {mutant} was not caught")
        print(f"caught: {mutant}: {caught} cases")


def main():
    """--mutation-check, with --exe for another game.exe."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args != ["--mutation-check"]:
        sys.exit(__doc__)
    mutation_check(exe)


if __name__ == "__main__":
    main()
