# SPDX-License-Identifier: GPL-3.0-or-later
"""Which cel files the automap loads, by game.exe's own FUN_0045a2b0.

    export D2_MPQ_DIR=/path/to/d2
    uv run python automap_cel_files.py --mutation-check

The function runs for every size option, expansion answer and set of files already held. Hooked: its sprintf
(FUN_006823fd, one or no %s here), the cel loader (FUN_004788b0: the name kept), the frame count (FUN_006019f0),
the free (FUN_00478a00) and the expansion test (FUN_00408f20). d2d's loader (load.cpp) isn't run.
"""
# gaps-runs: FUN_0045a2b0
import sys

import checked_emu
from unicorn.x86_const import UC_X86_REG_ECX

HANDLES, COUNTS = 0x7A5168, 0x7A5178
NAMES = ("MaxiMap", "Act2Map", "Act4Map", "ExTnMap")
MUTANTS = ("classic_loads_extnmap", "mini_needs_expansion", "full_names_when_mini", "keeps_old")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"automap_cel_files: {what}")


class Game:
    """game.exe with the loader's calls hooked."""

    def __init__(self, exe=None):
        """Hook what FUN_0045a2b0 calls."""
        e = self.e = checked_emu.CheckedEmu(exe=exe)
        self.freed, self.loaded, self.expansion = [], [], 0

        def sprintf(e):
            """FUN_006823fd(buffer, format, argument), cdecl."""
            text = e.cstr(e.arg(1)).replace("%s", e.cstr(e.arg(2)))
            e.mu.mem_write(e.arg(0), text.encode("latin-1") + b"\0")
            return len(text)

        def load(e):
            """FUN_004788b0: the file named in ECX."""
            self.loaded.append(e.cstr(e.mu.reg_read(UC_X86_REG_ECX)))
            return 0x2000 + len(self.loaded)

        e.hook(0x6823FD, sprintf, 0)
        e.hook(0x4788B0, load, 0)
        e.hook(0x6019F0, lambda e: e.arg(0) + 0x100, 1)
        e.hook(0x478A00, lambda e: self.freed.append(e.mu.reg_read(UC_X86_REG_ECX)), 0)
        e.hook(0x408F20, lambda e: self.expansion, 0)

    def run(self, size, expansion, held):
        """What one call frees, loads and leaves in the handles and counts."""
        e = self.e
        self.freed, self.loaded, self.expansion = [], [], expansion
        e.w32(0x7A5150, size)
        for at in range(4):
            e.w32(HANDLES + 4 * at, 0x1000 + at if held >> at & 1 else 0)
            e.w32(COUNTS + 4 * at, 0x999)
        e.call(0x45A2B0)
        return (self.freed, self.loaded, [e.r32(HANDLES + 4 * at) for at in range(4)], [e.r32(COUNTS + 4 * at) for at in range(4)])


def model(size, expansion, held, mutant=None):
    """The reading: the witness the mutation check compares."""
    freed = [] if mutant == "keeps_old" else [0x1000 + at for at in range(4) if held >> at & 1]
    mini = size == 1
    suffix = "S" if mini and mutant != "full_names_when_mini" else ""
    fourth = expansion or (mini and mutant != "mini_needs_expansion") or mutant == "classic_loads_extnmap"
    loaded = [f"DATA\\GLOBAL\\UI\\AutoMap\\{name}{suffix}" for name in NAMES[:4 if fourth else 3]]
    handles = [0x2001 + at for at in range(len(loaded))] + [0] * (4 - len(loaded))
    return freed, loaded, handles, [h + 0x100 if h else 0 for h in handles]


def mutation_check(exe=None):
    """A baseline run against the reading, then each mutant must be caught."""
    game = Game(exe)
    cases = [(size, expansion, held) for size in (0, 1, 2) for expansion in (0, 1) for held in range(16)]
    got = [game.run(*case) for case in cases]
    wrong = [(c, g, model(*c)) for c, g in zip(cases, got) if g != model(*c)]
    need(not wrong, f"game.exe differs from the reading ({len(wrong)}): {wrong[:2]}")
    print(f"ok: {len(cases)} automap cel file loads")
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
