# SPDX-License-Identifier: GPL-3.0-or-later
"""Curse, Attract and Taunt target gates in game.exe 1.14d, against a model.

Run: uv run python curse_gates.py [--exe /path/to/game.exe] [--mutation-check] [--inc]

# gaps-runs: FUN_005c3420 FUN_005c31f0 FUN_005d8510

Three server-side monster target gates from Skills/SkillNec.cpp and SkillBar.cpp:
  * FUN_005c3420 (called by FUN_005c35c0 for srvdofunc 30 curses and srvdofunc 71
    Taunt, plus srvdofunc 111 FUN_005ce670): for type-1 monsters requires
    FUN_0046c140(class, 2) (MonStats2 mWL) nonzero and FUN_005a0180(unit, 0x20)
    (Possessed champion flag, monster data +0x16 bit 0x20 from FUN_005a1230)
    zero; for all unit types requires unit +0xc4 bits 1, 2, 3, FUN_005541b0
    (dead/dying) zero, and FUN_00554200 (hostile) nonzero.
  * FUN_005c31f0 (called by FUN_005c3b90, srvdofunc 59 Attract): requires
    FUN_006259b0 == 0 (evil alignment), FUN_0056e2f0(unit, 0x13) nonzero
    (ai_swappable), FUN_005541b0 == 0 (alive), FUN_0061ab00(FUN_00620bb0(unit))
    == 0 (not in town), and FUN_00554200 nonzero (hostile).
  * FUN_005d8510 (called by FUN_005d8570, srvdofunc 71 Taunt): requires a
    type-1 unit, FUN_0056e2f0(unit, 0xc) nonzero (ai_swappable), FUN_005541b0
    == 0 (alive), and FUN_0058f090 not reporting a player owner
    (owner_id == -1 or owner_type != 0).

Each function runs natively inside game.exe with its direct callees hooked to
scripted answers; exact return values, short-circuit call orders, arguments and
clean stacks are checked. `--mutation-check` plants defects in the model and
requires each to be caught.
"""
import argparse
import hashlib
import itertools
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CURSE_GATE = 0x5C3420
ATTRACT_GATE = 0x5C31F0
TAUNT_GATE = 0x5D8510
GAME_PTR = 0x11110000
CASTER_PTR = 0x22220000
ROOM_PTR = 0x33330000
MONSTER_CLASS = 42


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.base = emu.STACK + emu.STACK_SIZE - 0x1000
        self.unit = self.machine.alloc(0x100)
        self.answers = {}
        self.owner = (-1, 0)
        self.log = []
        e = self.machine
        e.hook(0x46C140, self._rec_reg(0x46C140), 0)
        e.hook(0x5A0180, self._rec_reg(0x5A0180), 0)
        e.hook(0x5541B0, self._rec_ecx(0x5541B0), 0)
        e.hook(0x554200, self._rec_hostile, 1)
        e.hook(0x6259B0, self._rec_stack1(0x6259B0), 1)
        e.hook(0x56E2F0, self._rec_reg(0x56E2F0), 0)
        e.hook(0x620BB0, self._rec_stack1(0x620BB0), 1)
        e.hook(0x61AB00, self._rec_stack1(0x61AB00), 1)
        e.hook(0x58F090, self._rec_owner, 1)

    def _rec_ecx(self, addr):
        def fn(e):
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            self.log.append((addr, ecx))
            return self.answers[addr]
        return fn

    def _rec_reg(self, addr):
        def fn(e):
            ecx = e.mu.reg_read(UC_X86_REG_ECX)
            edx = e.mu.reg_read(UC_X86_REG_EDX)
            self.log.append((addr, ecx, edx))
            return self.answers[addr]
        return fn

    def _rec_stack1(self, addr):
        def fn(e):
            arg0 = e.arg(0)
            self.log.append((addr, arg0))
            return self.answers[addr]
        return fn

    def _rec_hostile(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        arg0 = e.arg(0)
        self.log.append((0x554200, ecx, edx, arg0))
        return self.answers[0x554200]

    def _rec_owner(self, e):
        ecx = e.mu.reg_read(UC_X86_REG_ECX)
        edx = e.mu.reg_read(UC_X86_REG_EDX)
        arg0 = e.arg(0)
        self.log.append((0x58F090, ecx))
        owner_id, owner_type = self.owner
        e.w32(edx, owner_id & 0xFFFFFFFF)
        e.w32(arg0, owner_type & 0xFFFFFFFF)
        return 0

    def run(self, addr, *args, ecx=0, edx=0):
        self.log = []
        result = self.machine.call(addr, *args, ecx=ecx, edx=edx, limit=100_000)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{addr:08x} did not return within budget")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != self.base:
            raise SystemExit(f"FUN_{addr:08x} left stack dirty: {esp:08x} (want {self.base:08x})")
        return result


def check_curse_gate(rig, mutation=None):
    view = rig.machine.view("unit", rig.unit)
    view["class"] = MONSTER_CLASS
    cases = 0
    for present, kind, flags, can_walk, possessed, dead, hostile in itertools.product(
        (False, True), (0, 1, 2), (0x0, 0x6, 0xA, 0xC, 0xE, 0xF), (0, 1), (0, 1), (0, 1), (0, 1)
    ):
        view.type = kind
        view.flags = flags
        rig.answers = {0x46C140: can_walk, 0x5A0180: possessed, 0x5541B0: dead, 0x554200: hostile}
        got = rig.run(CURSE_GATE, rig.unit if present else 0, ecx=GAME_PTR, edx=CASTER_PTR)
        expected_log = []
        if present:
            monster_ok = True
            if kind == 1:
                expected_log.append((0x46C140, MONSTER_CLASS, 2))
                if not can_walk:
                    monster_ok = False
                else:
                    expected_log.append((0x5A0180, rig.unit, 0x20))
                    if possessed:
                        monster_ok = False
            if mutation == "ignore_can_walk" and kind == 1 and not can_walk:
                monster_ok = not possessed
            if mutation == "ignore_possessed" and kind == 1 and can_walk and possessed:
                monster_ok = True
            flags_ok = (flags & 0xE) == 0xE
            if mutation == "drop_flag_bit":
                flags_ok = (flags & 0x6) == 0x6
            if monster_ok and flags_ok:
                expected_log.append((0x5541B0, rig.unit))
                if not dead:
                    expected_log.append((0x554200, GAME_PTR, CASTER_PTR, rig.unit))
        want = int(bool(expected_log and expected_log[-1][0] == 0x554200 and hostile))
        if got != want or (mutation is None and rig.log != expected_log):
            return (
                f"FUN_005c3420 present={present} kind={kind} flags={flags:#x} "
                f"walk={can_walk} poss={possessed} dead={dead} hostile={hostile}: "
                f"got={got} want={want} log={rig.log}"
            )
        cases += 1
    return cases


def check_attract_gate(rig, mutation=None):
    cases = 0
    for present, align, swappable, dead, town, hostile in itertools.product(
        (False, True), (0, 1, 2), (0, 1), (0, 1), (0, 1), (0, 1)
    ):
        rig.answers = {
            0x6259B0: align,
            0x56E2F0: swappable,
            0x5541B0: dead,
            0x620BB0: ROOM_PTR,
            0x61AB00: town,
            0x554200: hostile,
        }
        got = rig.run(ATTRACT_GATE, rig.unit if present else 0, ecx=GAME_PTR, edx=CASTER_PTR)
        expected_log = []
        if present:
            expected_log.append((0x6259B0, rig.unit))
            if align == 0:
                expected_log.append((0x56E2F0, rig.unit, 0x13))
                swap_ok = bool(swappable) or mutation == "attract_ignore_swappable"
                if swap_ok:
                    expected_log.append((0x5541B0, rig.unit))
                    if not dead:
                        expected_log.append((0x620BB0, rig.unit))
                        expected_log.append((0x61AB00, ROOM_PTR))
                        town_ok = (town == 0) or mutation == "attract_ignore_town"
                        if town_ok:
                            expected_log.append((0x554200, GAME_PTR, CASTER_PTR, rig.unit))
        want = int(bool(expected_log and expected_log[-1][0] == 0x554200 and hostile))
        if got != want or (mutation is None and rig.log != expected_log):
            return (
                f"FUN_005c31f0 present={present} align={align} swap={swappable} "
                f"dead={dead} town={town} hostile={hostile}: got={got} want={want} log={rig.log}"
            )
        cases += 1
    return cases


def check_taunt_gate(rig, mutation=None):
    view = rig.machine.view("unit", rig.unit)
    cases = 0
    for present, kind, swappable, dead, owner in itertools.product(
        (False, True), (0, 1, 2), (0, 1), (0, 1), ((-1, 0), (-1, 1), (7, 0), (7, 1))
    ):
        view.type = kind
        rig.answers = {0x56E2F0: swappable, 0x5541B0: dead}
        rig.owner = owner
        got = rig.run(TAUNT_GATE, ecx=GAME_PTR, edx=rig.unit if present else 0)
        expected_log = []
        want = 0
        if present and kind == 1:
            expected_log.append((0x56E2F0, rig.unit, 0xC))
            swap_ok = bool(swappable) or mutation == "taunt_ignore_swappable"
            if swap_ok:
                expected_log.append((0x5541B0, rig.unit))
                if not dead:
                    expected_log.append((0x58F090, rig.unit))
                    owner_id, owner_type = owner
                    player_owned = owner_id != -1 and owner_type == 0
                    if mutation == "taunt_allow_player_pet":
                        player_owned = False
                    want = int(not player_owned)
        if got != want or (mutation is None and rig.log != expected_log):
            return (
                f"FUN_005d8510 present={present} kind={kind} swap={swappable} "
                f"dead={dead} owner={owner}: got={got} want={want} log={rig.log}"
            )
        cases += 1
    return cases


def emit_inc(rig):
    """Emit C++ initializer rows from stock game.exe for tests/curse_gates_cases.inc."""
    print("// Stock game.exe 1.14d, FUN_005c3420 / FUN_005c31f0 / FUN_005d8510; generated by tools/emu/curse_gates.py --inc.")
    print("// { gate (0=curse 1=attract 2=taunt), can_walk, possessed, targetable, dead, hostile, align, swappable, taken }")
    view = rig.machine.view("unit", rig.unit)
    view["class"] = MONSTER_CLASS

    # Gate 0: FUN_005c3420 on a type-1 monster.
    for can_walk, possessed, targetable, dead, hostile in itertools.product((0, 1), repeat=5):
        view.type = 1
        view.flags = 0xE if targetable else 0x0
        rig.answers = {0x46C140: can_walk, 0x5A0180: possessed, 0x5541B0: dead, 0x554200: hostile}
        got = int(rig.run(CURSE_GATE, rig.unit, ecx=GAME_PTR, edx=CASTER_PTR) != 0)
        align = 0 if hostile else 2
        print(f"    {{ 0, {can_walk}, {possessed}, {targetable}, {dead}, {hostile}, {align}, 1, {got} }},")

    # Gate 1: FUN_005c31f0 (Attract) outside town.
    for align, swappable, dead in itertools.product((0, 1, 2), (0, 1), (0, 1)):
        hostile = int(align != 2)
        rig.answers = {
            0x6259B0: align,
            0x56E2F0: swappable,
            0x5541B0: dead,
            0x620BB0: ROOM_PTR,
            0x61AB00: 0,
            0x554200: hostile,
        }
        got = int(rig.run(ATTRACT_GATE, rig.unit, ecx=GAME_PTR, edx=CASTER_PTR) != 0)
        print(f"    {{ 1, 1, 0, 1, {dead}, {hostile}, {align}, {swappable}, {got} }},")

    # Gate 2: FUN_005d8510 + FUN_005c3420 (Taunt) on a wild type-1 monster.
    for can_walk, targetable, dead, hostile, swappable in itertools.product((0, 1), repeat=5):
        view.type = 1
        view.flags = 0xE if targetable else 0x0
        rig.answers = {0x56E2F0: swappable, 0x5541B0: dead}
        rig.owner = (-1, 0)
        taunt_ok = rig.run(TAUNT_GATE, ecx=GAME_PTR, edx=rig.unit) != 0
        rig.answers = {0x46C140: can_walk, 0x5A0180: 0, 0x5541B0: dead, 0x554200: hostile}
        curse_ok = rig.run(CURSE_GATE, rig.unit, ecx=GAME_PTR, edx=CASTER_PTR) != 0
        got = int(taunt_ok and curse_ok)
        align = 0 if hostile else 2
        print(f"    {{ 2, {can_walk}, 0, {targetable}, {dead}, {hostile}, {align}, {swappable}, {got} }},")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("--inc", action="store_true", help="emit C++ oracle table for tests/curse_gates_cases.inc")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    if args.inc:
        emit_inc(rig)
        return
    counts = []
    for name, fn in (("FUN_005c3420", check_curse_gate), ("FUN_005c31f0", check_attract_gate), ("FUN_005d8510", check_taunt_gate)):
        res = fn(rig)
        if isinstance(res, str):
            raise SystemExit(f"FAIL {res}")
        counts.append(f"{name}: {res}")
    print("ok: " + ", ".join(counts))
    if args.mutation_check:
        mutants = (
            ("ignore_can_walk", check_curse_gate),
            ("ignore_possessed", check_curse_gate),
            ("drop_flag_bit", check_curse_gate),
            ("attract_ignore_swappable", check_attract_gate),
            ("attract_ignore_town", check_attract_gate),
            ("taunt_ignore_swappable", check_taunt_gate),
            ("taunt_allow_player_pet", check_taunt_gate),
        )
        for label, fn in mutants:
            caught = fn(rig, label)
            if not isinstance(caught, str):
                raise SystemExit(f"FAIL mutation {label} not caught")
            print(f"caught {label}: {caught[:140]}")


if __name__ == "__main__":
    main()
