# SPDX-License-Identifier: GPL-3.0-or-later
"""The Countess's chest opened, by game.exe's own FUN_00585e00.

    export D2_MPQ_DIR=/path/to/d2
    uv run python countess_chest.py [--mutation-check]
    uv run python countess_chest.py inc > ../../tests/game/countess_chest_cases.inc

`inc` prints the C++ test's frozen cases.

FUN_00585e00 and the potion codes FUN_00558450 / FUN_005584c0 (game.exe's
tables) run for real. Hooked, their arguments checked: the record FUN_00640e90,
the chest round FUN_00585b90 (quality 4), the coded drop FUN_00559a30 (its code
at object +0xb8), the chest's level and act (FUN_0061a1b0, FUN_006427f0), the
mode FUN_00624690 and the event FUN_005417d0. Over modes, difficulties, acts
and objects.txt +0x140: the calls in order and the object's flags.
"""
# gaps-runs: 0x585e00 0x558450 0x5584c0
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

CHEST = 0x585E00
MUTANTS = ("mode_ignored", "one_potion", "normal_potions", "always_mode_2")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"countess_chest: {what}")


def observe(exe=None):
    """Each case (mode, difficulty, act, operating flag) with game.exe's (calls, flags after)."""
    e = emu.Emu(exe=exe)
    game, body, ctx, record, room = (e.alloc(0x200) for _ in range(5))
    e.w32(ctx, game)
    e.w32(ctx + 4, body)
    e.w32(ctx + 0x10, 77)
    now, log = {}, []

    def round_(e):
        """FUN_00585b90(context, quality)."""
        need(e.mu.reg_read(UC_X86_REG_ECX) == ctx, "round context")
        log.append(("round", e.mu.reg_read(UC_X86_REG_EDX)))
        return 1

    def drop(e):
        """FUN_00559a30(game, chest, 2, &level, 0, -1, 1)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)) == (game, body), "drop args")
        need((e.arg(0), e.arg(2), e.arg(3), e.arg(4)) == (2, 0, 0xFFFFFFFF, 1), "drop flags")
        log.append(("drop", e.read(body + 0xB8, 4).decode("latin-1").strip()))
        return 1

    def mode(e):
        """FUN_00624690(chest, mode)."""
        need(e.arg(0) == body, "mode unit")
        log.append(("mode", e.arg(1)))
        return 0

    def event(e):
        """FUN_005417d0(game, chest, type, frame, 0, 0)."""
        log.append(("event", e.arg(0), e.arg(1)))
        return 0

    e.hook(0x640E90, lambda e: record, 1)
    e.hook(0x620870, lambda e: 0, 2)
    e.hook(0x585B90, round_, 0)
    e.hook(0x559A30, drop, 5)
    e.hook(0x620BB0, lambda e: room, 1)
    e.hook(0x61A1B0, lambda e: 25, 1)
    e.hook(0x6427F0, lambda e: now["act"], 1)
    e.hook(0x554010, lambda e: game, 0)
    e.hook(0x624690, mode, 2)
    e.hook(0x5417D0, event, 4)

    for was, difficulty, act, operates in itertools.product((0, 1, 2), (0, 1, 2), (0, 1, 2, 3, 4), (0, 1)):
        now.update(act=act)
        log.clear()
        e.mu.mem_write(body, bytes(0x200))
        e.w32(body + 0x10, was)
        e.w32(body + 0xC4, 0xFFFFFFFF)
        e.mu.mem_write(game + 0x6D, bytes([difficulty]))
        e.w32(game + 0xA8, 100)
        e.w32(record + 0xDC, 12 << 8)
        e.mu.mem_write(record + 0x140, bytes([operates]))
        e.call(CHEST, ecx=ctx)
        yield (was, difficulty, act, operates), (list(log), e.r32(body + 0xC4))


def model(case, mutant=None):
    """The reading, line for line."""
    was, difficulty, act, operates = case
    if was and mutant != "mode_ignored":
        return [], 0xFFFFFFFF
    tier = act + (2 if difficulty and mutant != "normal_potions" else 0)
    grade = tier + 1 if tier < 4 else 4
    count = 1 if mutant == "one_potion" else 2
    calls = [("round", 4)] * 3 + [("drop", f"hp{grade}")] * count + [("drop", f"mp{grade}")] * count
    if operates and mutant != "always_mode_2":
        calls += [("mode", 1), ("event", 1, 113)]
    else:
        calls.append(("mode", 2))
    return calls, 0xFFFFFFFD


def inc(exe=None):
    """Print the act 1 cases tests/game/test_object_oracles.cpp freezes: the potions asked."""
    print("// game.exe's FUN_00585e00 (tools/emu/countess_chest.py inc), act 1: the chest's mode before,")
    print("// the difficulty, and the potion codes it drops in order.")
    for (was, difficulty, act, operates), (calls, _flags) in observe(exe):
        if act == 0 and operates == 0:
            codes = " ".join(call[1] for call in calls if call[0] == "drop")
            print(f'    {{ {was}, {difficulty}, "{codes}" }},')

def main():
    """Run the check, with --mutation-check the mutants too."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        exe = args[at + 1]
        del args[at:at + 2]
    if args == ["inc"]:
        inc(exe)
        return
    if args not in ([], ["--mutation-check"]):
        sys.exit(__doc__)
    seen = list(observe(exe))
    wrong = [(case, got, model(case)) for case, got in seen if got != model(case)]
    need(not wrong, f"game.exe differs from the reading: {wrong[:3]}")
    print(f"ok: {len(seen)} Countess chest cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
