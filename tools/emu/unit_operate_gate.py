# SPDX-License-Identifier: GPL-3.0-or-later
"""A unit operating an object, the gate by game.exe's own FUN_00584540.

    export D2_MPQ_DIR=/path/to/d2
    uv run python unit_operate_gate.py [--mutation-check]
    uv run python unit_operate_gate.py inc > ../../tests/game/unit_operate_gate_cases.inc

`inc` prints the C++ test's frozen cases.

Every call is hooked, its arguments checked: the object FUN_00552f60, its record
FUN_00640e90, the reach FUN_00623660 and the operate dispatch FUN_00584420 (its
result word, set to 1 first). Over no object, no unit, a player or a monster,
MonsterOK, the reach and the dispatch's answer: the calls made and EAX.
"""
# gaps-runs: 0x584540
import itertools
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GATE = 0x584540
MUTANTS = ("monster_ok_for_all", "reach_ignored", "refused_fails", "answer_kept")


def need(cond, what):
    """Stop the run on something the reading doesn't expect."""
    if not cond:
        raise SystemExit(f"unit_operate_gate: {what}")


def observe(exe=None):
    """Each case (object, unit type or None, MonsterOK, reach, answer) with game.exe's (EAX, operated)."""
    e = emu.Emu(exe=exe)
    game, body, unit, record = (e.alloc(0x200) for _ in range(4))
    e.w32(body + 4, 77)
    now, log = {}, []

    def find(e):
        """FUN_00552f60(game, 2, id)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)) == (game, 2, 0x55), "object args")
        return body if now["object"] else 0

    def row(e):
        """FUN_00640e90(class)."""
        need(e.arg(0) == 77, "record of another class")
        return record

    def reach(e):
        """FUN_00623660(unit, object)."""
        need((e.arg(0), e.arg(1)) == (unit, body), "reach args")
        return now["reach"]

    def dispatch(e):
        """FUN_00584420(game, unit, type, id, &result)."""
        need((e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1)) == (game, 2, 0x55), "dispatch args")
        need(e.r32(e.arg(2)) == 1, "the result word not set to 1")
        e.w32(e.arg(2), now["answer"])
        log.append("operate")
        return 0

    e.hook(0x552F60, find, 1)
    e.hook(0x640E90, row, 1)
    e.hook(0x623660, reach, 2)
    e.hook(0x584420, dispatch, 3)
    for has, kind, ok, reaches, answer in itertools.product((0, 1), (None, 0, 1), (0, 1), (0, 1), (0, 1)):
        now.update(object=has, reach=reaches, answer=answer)
        log.clear()
        e.mu.mem_write(record + 0x16D, bytes([ok]))
        if kind is not None:
            e.w32(unit, kind)
        eax = e.call(GATE, 2, 0x55, ecx=game, edx=unit if kind is not None else 0) & 0xFFFFFFFF
        yield (has, kind, ok, reaches, answer), (eax, list(log))


def model(case, mutant=None):
    """The reading, line for line."""
    has, kind, ok, reaches, answer = case
    if not has:
        return 0, []
    refused = 0 if mutant == "refused_fails" else 1
    if kind is not None:
        if (kind == 1 or mutant == "monster_ok_for_all") and not ok:
            return refused, []
        if not reaches and mutant != "reach_ignored":
            return refused, []
    return 1 if mutant == "answer_kept" else answer, ["operate"]


def inc(exe=None):
    """Print the monster cases tests/game/test_object_oracles.cpp freezes: whether the dispatch runs."""
    print("// game.exe's FUN_00584540 (tools/emu/unit_operate_gate.py inc), a monster: object there, its")
    print("// MonsterOK, in reach; then whether it's operated.")
    for (has, kind, ok, reaches, answer), (_eax, log) in observe(exe):
        if kind == 1 and answer == 0:
            print(f"    {{ {has}, {ok}, {reaches}, {int('operate' in log)} }},")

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
    print(f"ok: {len(seen)} operate gate cases")
    if args:
        for mutant in MUTANTS:
            caught = sum(got != model(case, mutant) for case, got in seen)
            need(caught, f"mutant {mutant} was not caught")
            print(f"caught: {mutant}: {caught} cases")


if __name__ == "__main__":
    main()
