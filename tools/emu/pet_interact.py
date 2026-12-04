# SPDX-License-Identifier: GPL-3.0-or-later
"""Check FUN_00465c60 with a pet target against d2d's client::pet_interact.

Run from tools/emu after setting D2_MPQ_DIR:
    uv run python pet_interact.py --mutation-check

The local unit is a live player (type 0, id 101); the target a live monster
(type 1, id 303) that the client's owner list (FUN_00479150, ECX the id) gives
to player 101 (ours), to 202 (another player's) or to none (not a pet). The
room getters (FUN_00620bb0, FUN_0061ab00: town or not), FUN_00464ec0 (TargetPet
and ours), FUN_004dc440 (the hostile flag toward the owner; EDX must be the
owner) and the monster arm's FUN_004638a0 / FUN_00650d70 are hooked; FUN_00465c60
runs natively. The model is near_players.hpp's pet_interact for a pet; a
monster that is no pet goes to the monster arm, which the pet cases never reach.
"""
import argparse
import itertools

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

INTERACT = 0x465C60
LIMIT = 4000
LOCAL, OTHER, PET = 101, 202, 303


def pet_interact(town, own, owner_hostile, target_pet, mutation=None):
    """near_players.hpp's pet_interact, with the mutants the check must catch."""
    if mutation == "town_any_pet":
        return town and target_pet
    if mutation == "own_outside_town":
        return town and own and target_pet or not town and owner_hostile
    return own and target_pet if town else not own and owner_hostile


class Game:
    """FUN_00465c60 over one player and one monster, the helpers hooked."""

    def __init__(self):
        """Lay out the two units and hook the getters the scenario sets."""
        self.machine = machine = emu.Emu()
        self.local = machine.alloc(0x200)
        self.pet = machine.alloc(0x200)
        self.room = machine.alloc(0x100)
        machine.w32(self.local, 0)
        machine.w32(self.local + 0xC, LOCAL)
        machine.w32(self.local + 0x10, 1)
        machine.w32(self.pet, 1)
        machine.w32(self.pet + 4, 5)            # its MonStats row, for the monster arm's getters
        machine.w32(self.pet + 0xC, PET)
        machine.w32(self.pet + 0x10, 1)
        self.case = {}
        self.calls = []
        machine.hook(0x620BB0, lambda current: self.room, 1)
        machine.hook(0x61AB00, lambda current: int(self.case["town"]), 1)
        machine.hook(0x479150, self.owner, 0)
        machine.hook(0x464EC0, lambda current: int(self.case["target_pet"] and self.case["owner"] == LOCAL), 0)
        machine.hook(0x4DC440, self.hostile, 1)
        machine.hook(0x4638A0, self.monster_flag, 0)
        machine.hook(0x650D70, self.friends, 2)

    def owner(self, current):
        """FUN_00479150: the owner of the id in ECX, -1 for none."""
        unit_id = current.mu.reg_read(UC_X86_REG_ECX)
        return self.case["owner"] if unit_id == PET else 0xFFFFFFFF

    def hostile(self, current):
        """FUN_004dc440(ECX local, EDX other, 8): the hostile bit toward the owner."""
        self.calls.append(("hostile", current.mu.reg_read(UC_X86_REG_ECX), current.mu.reg_read(UC_X86_REG_EDX), current.arg(0)))
        return 8 if self.case["hostile"] else 0

    def monster_flag(self, current):
        """FUN_004638a0: MonStats2 alSel / noSel, both clear."""
        self.calls.append(("monster_flag",))
        return 0

    def friends(self, current):
        """FUN_00650d70: not friends."""
        self.calls.append(("friends",))
        return 0

    def run(self, case):
        """FUN_00465c60(local, pet)'s answer and the hooked calls it made."""
        self.case = case
        self.calls = []
        answer = self.machine.call(INTERACT, ecx=self.local, edx=self.pet, limit=LIMIT)
        if self.machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit("FAIL: FUN_00465c60 did not return")
        return answer, self.calls


def check(game, mutation=None):
    """Every town / owner / hostile / TargetPet case; the cases that differ."""
    differ = []
    for town, owner, hostile, target_pet in itertools.product((False, True), (LOCAL, OTHER, 0xFFFFFFFF), (False, True), (False, True)):
        answer, calls = game.run({"town": town, "owner": owner, "hostile": hostile, "target_pet": target_pet})
        if owner == 0xFFFFFFFF:
            # Not a pet: town yes; elsewhere the monster arm (alSel, noSel, then friends).
            if answer == 0 or (not town and ("friends",) not in calls):
                differ.append((town, "none", hostile, target_pet, answer, calls))
            continue
        want = pet_interact(town, owner == LOCAL, hostile, target_pet, mutation)
        if int(answer != 0) != int(want):
            differ.append((town, owner, hostile, target_pet, answer, calls))
        hostile_calls = [call for call in calls if call[0] == "hostile"]
        if not town and owner == OTHER and hostile_calls != [("hostile", LOCAL, OTHER, 8)]:
            differ.append((town, owner, "hostile call", hostile_calls))
        if any(call[0] in ("monster_flag", "friends") for call in calls):
            differ.append((town, owner, "reached the monster arm", calls))
    return differ


def main():
    """Run the cases, then (--mutation-check) require each mutant to be caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    game = Game()
    differ = check(game)
    if differ:
        raise SystemExit(f"FAIL: {len(differ)} cases differ, first {differ[0]}")
    print("ok: 24 FUN_00465c60 pet / monster cases match pet_interact")
    if args.mutation_check:
        for mutation in ("town_any_pet", "own_outside_town"):
            caught = check(game, mutation)
            if not caught:
                raise SystemExit(f"mutation {mutation}: NOT caught")
            print(f"mutation {mutation}: caught ({len(caught)} differ)")


if __name__ == "__main__":
    main()
