# SPDX-License-Identifier: GPL-3.0-or-later
"""Check item flag 1 in FUN_00562590 (an item identified), in stock game.exe 1.14d.

Run: export D2_MPQ_DIR=<MPQ folder> D2_PATCH_INSTALLER=<LODPatch_114d.exe>
     .venv/bin/python item_identify_flag.py [--mutation-check]

FUN_00562590 (ECX game, EDX owner unit, stack item unit) runs for real, with
the flag getters and setter (FUN_006280a0, FUN_00628140, FUN_006280d0) real
too; FUN_0055fe00 (identify proper), FUN_0063cc70, FUN_00621000 and
FUN_00553380 are hooked and their arguments checked. The claim, for 600 item
flag words, owners with and without an inventory (unit +0x60) and items with
and without transient bit 0x100000 (item data +0x14, read by FUN_00628140):
  - transient bit set, with the item not yet 0x10 and an inventory: the assert
    path runs (FUN_00408090(0x1383), FUN_00408a60, then the fatal exit
    FUN_00681e09, which the real code never returns from) before any flag is
    touched, and the flag word is as it was; with the item 0x10 or no
    inventory the transient word is never read and nothing runs;
  - an item already flagged 0x10, or an owner with no inventory: nothing runs,
    the flag word is as it was;
  - otherwise, the calls run in order FUN_0055fe00, FUN_0063cc70 (inventory,
    item), FUN_00621000 (owner, 1), FUN_00553380 (owner), and the flag word
    comes out with bit 1 on and 0x4000 off, every other bit as it was
    (FUN_0055fe00's own 0x10 is hooked out here);
  - bit 1 is in the transient flag table FUN_005979b0 clears (8 entries at
    0x738c4c, count at 0x738c6c): running FUN_005979b0 on the item for real
    leaves bit 1 off. Item flag 1 is the InvMode.cpp "item changed" bit
    (FUN_006280a0(item, 1, 0xd3, ".\\INVENTORY\\InvMode.cpp") sends packet 0x15
    through FUN_0053d420), not a state that stays.
d2d sets no flag 1: it has no per-item changed packets (a host sends each
client its View), so the bit has no reader there. It does clear the table's
flags from a loaded save, as the join's pass: CLEARED below is its mask
(components/game/world/setup.cpp), checked against FUN_005979b0 on a word of
all ones.
"""
import argparse
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

import emu

EXIT = 0x681E09
MESSAGE = 0x5EC0DE
TARGET = 0x562590
CLEAR = 0x5979B0
MUT = set()
CLEARED = 0x20 | 0x2 | 0x8 | 0x80 | 0x40 | 0x1 | 0x200 | 0x40000     # d2d's kTransientItemFlags


def model_flags(flags, owner_inv):
    """The claim: identify sets bit 1 and clears 0x4000, unless it does nothing."""
    if (flags & 0x10) or not owner_inv:
        return flags
    out = flags & ~0x4000 & 0xFFFFFFFF
    if "no_set" not in MUT:
        out |= 1
    if "keep4000" in MUT:
        out |= flags & 0x4000
    return out


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code never returns from."""


class Identify:
    """FUN_00562590 over a hooked machine."""

    def __init__(self):
        """Map game.exe, build the item, owner and inventory, hook the callees."""
        e = self.e = emu.Emu(real=(0x6280A0, 0x628140, 0x6280D0, 0x628170))
        self.game, self.owner, self.inv, self.item, self.data = (e.alloc(0x200) for _ in range(5))
        self.calls = []
        e.w32(self.item, 4)
        e.w32(self.item + 0x14, self.data)

        def log(name, args):
            """A hook that records (name, args) and returns 0."""
            def hooked(h):
                """Log one call of the hooked callee."""
                self.calls.append((name, args(h)))
                return 0
            return hooked

        def regs(h):
            """The fastcall pair (ECX, EDX) of the call being hooked."""
            return (h.mu.reg_read(UC_X86_REG_ECX), h.mu.reg_read(UC_X86_REG_EDX))

        e.hook(0x55FE00, log("identify", lambda h: (regs(h), h.arg(0))), 1)
        e.hook(0x63CC70, log("inv_add", lambda h: (h.arg(0), h.arg(1))), 2)
        e.hook(0x621000, log("owner_dirty", lambda h: (h.arg(0), h.arg(1))), 2)
        e.hook(0x553380, log("notify", lambda h: (regs(h), h.arg(0))), 1)
        def msg_id(h):
            """FUN_00408090: log the string id and return a sentinel for FUN_00408a60 to receive."""
            self.calls.append(("msg_id", (h.arg(0),)))
            return MESSAGE

        e.hook(0x408090, msg_id, 1)
        e.hook(0x408A60, log("report", lambda h: (h.arg(0) == 0x6CC837, h.arg(1))), 2)

        def on_exit(h):
            """FUN_00681e09: the fatal exit; end the run here."""
            self.calls.append(("exit", (h.arg(0),)))
            raise Fatal(h.arg(0))

        e.hook(EXIT, on_exit, 1)

    def run(self, flags, transient, with_inv):
        """Run FUN_00562590 on an item with these flag words; (flag word after, calls)."""
        e = self.e
        e.w32(self.data + 0x18, flags)
        e.w32(self.data + 0x14, transient)
        e.w32(self.owner + 0x60, self.inv if with_inv else 0)
        self.calls = []
        try:
            e.call(TARGET, self.item, ecx=self.game, edx=self.owner, limit=10000)
        except Fatal:
            pass
        return e.r32(self.data + 0x18), self.calls

    def cleared(self, flags):
        """Flag word after FUN_005979b0 (the InvMode pass) runs for real on the item."""
        e = self.e
        e.w32(self.data + 0x18, flags)
        e.call(CLEAR, edx=self.item, limit=10000)
        return e.r32(self.data + 0x18)


def expected(game, flags, with_inv, transient=0):
    """The calls the claim lists for the run."""
    if (flags & 0x10) or not with_inv:
        return []
    if transient & 0x100000:
        return [("msg_id", (0x1383,)), ("report", (True, MESSAGE)), ("exit", (0xFFFFFFFF,))]
    return [("identify", ((game.game, game.item), game.owner)), ("inv_add", (game.inv, game.item)),
            ("owner_dirty", (game.owner, 1)), ("notify", ((game.owner, 6), game.owner))]


def case_ok(game, flags, transient, with_inv):
    """Run one case against the claim; (matches, flag word after, calls)."""
    got, calls = game.run(flags, transient, with_inv)
    want_calls = expected(game, flags, with_inv, transient)
    model = flags if transient & 0x100000 and not (flags & 0x10) and with_inv else model_flags(flags, with_inv)
    names = [c[0] for c in calls] == [c[0] for c in want_calls]
    same = all(w[1] == c[1] for w, c in zip(want_calls, calls, strict=False))
    return got == model and names and same, got, calls


def run(mutation):
    """Return (failures, cases)."""
    MUT.clear()
    MUT.update(mutation)
    game = Identify()
    rng = random.Random(11)
    bad = cases = 0
    table = [game.e.r32(0x738C4C + 4 * i) for i in range(game.e.r32(0x738C6C))]
    if 1 not in table:
        print(f"flag 1 is not in the transient table {table}")
        bad += 1
    cleared = CLEARED & ~0x200 if "keep_repaired" in MUT else CLEARED
    left = game.cleared(0xFFFFFFFF)
    if left != 0xFFFFFFFF & ~cleared:
        print(f"FUN_005979b0 of all ones leaves {left:#x}, d2d's mask leaves {0xFFFFFFFF & ~cleared:#x}")
        bad += 1
    for case in range(600):
        flags = rng.choice((0, 1, 0x10, 0x4000, 0xFFFFFFFF)) if case < 5 else rng.randrange(1 << 32)
        with_inv = bool(case & 1)
        transient = rng.choice((0, 0x100000, 0x100000 | rng.randrange(1 << 32), rng.randrange(1 << 32) & ~0x100000))
        matches, got, calls = case_ok(game, flags, transient, with_inv)
        cases += 1
        if not matches:
            bad += 1
            if bad < 6:
                print(f"flags {flags:#x} transient {transient:#x} inv {with_inv}: game {got:#x} calls {[c[0] for c in calls]}")
        if game.cleared(got) & 1:
            bad += 1
            print(f"flags {got:#x}: FUN_005979b0 left bit 1 on")
    return bad, cases


def main():
    """Run the oracle; --mutation-check proves a wrong flag rule is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    bad, cases = run(())
    if bad:
        print(f"FAIL: {bad} of {cases} differ", file=sys.stderr)
        sys.exit(1)
    print(f"ok: {cases} FUN_00562590 cases (flag words, owner with and without an inventory; bit 1 cleared by FUN_005979b0)")
    if args.mutation_check:
        for name in ("no_set", "keep4000", "keep_repaired"):
            bad, _ = run((name,))
            print(f"mutant {name}: {'caught' if bad else 'NOT CAUGHT'} ({bad})")
            if not bad:
                sys.exit(1)
        print("mutation check ok")


if __name__ == "__main__":
    main()
