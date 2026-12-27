# SPDX-License-Identifier: GPL-3.0-or-later
"""Which unit a quest death event names as the killer, by game.exe's FUN_00543a30.

    export D2_MPQ_DIR=/path/to/d2
    uv run python quest_death_killer.py [--mutation-check]

FUN_00543a30 (game, dead unit, killer) runs for real; its dispatcher
(FUN_005439a0) is hooked to read the event's +0xc, and the unit lookup
(FUN_00552f60), the SuperUnique test (FUN_005a0180) and the single player's
client and unit (FUN_00539070, FUN_00537860) are hooked. The owner reader
FUN_0058f090 runs for real on a monster's data (+0x14) +0x28: flag +0x28,
owner id +0x2c, owner type +0x30.
"""
import argparse

import emu

PLAYER, MONSTER, CLIENT_UNIT, GONE = "player", "pet's owner", "client's player", "nobody"
PLAYER_ID = 7
# killer: (unit type, owner's (type, id) or None), game type (+0x6a) -> who +0xc names
CASES = {
    "a player": ((0, None), 1, PLAYER),
    "a player's pet or mercenary": ((1, (0, PLAYER_ID)), 1, MONSTER),
    "a pet whose owner left": ((1, (0, 99)), 1, GONE),
    "a monster's minion": ((1, (1, PLAYER_ID)), 1, GONE),
    "a monster": ((1, None), 1, GONE),
    "a missile": ((3, None), 1, GONE),
    "no unit, multiplayer": (None, 1, GONE),
    "no unit, single player": (None, 3, CLIENT_UNIT),
    "a monster, single player": ((1, None), 3, GONE),
}


def answers(exe=None, mutant=None):
    """Who each case's event names."""
    e = emu.Emu(exe=exe)
    game, victim, quests = e.alloc(0x2000), e.alloc(0x100), e.alloc(16)
    killer, data, owner_record = e.alloc(0x100), e.alloc(0x100), e.alloc(0x40)
    player, owner, client_unit, client = e.alloc(0x100), e.alloc(0x100), e.alloc(0x100), e.alloc(0x200)
    seen = []

    def dispatch(e):
        """FUN_005439a0: the event in EDI."""
        seen.append(e.r32(e.mu.reg_read(emu.UC_X86_REG_EDI) + 0xC))
        return 0

    def find(e):
        """FUN_00552f60 (game, type, id)."""
        return owner if (e.mu.reg_read(emu.UC_X86_REG_EDX), e.arg(0)) == (0, PLAYER_ID) else 0

    e.hook(0x5439A0, dispatch, 1)
    e.hook(0x552F60, find, 1)
    e.hook(0x5A0180, lambda e: 0, 0)
    e.hook(0x539070, lambda e: client, 0)
    e.hook(0x537860, lambda e: client_unit, 2)
    got = {}
    for name, (unit, game_type, _) in CASES.items():
        e.w32(victim + 0x74, quests)
        e.mu.mem_write(game + 0x6A, bytes([1 if mutant == "no_single_player" else game_type]))
        given = 0
        if unit is not None:
            kind, owned = unit
            given = player if kind == 0 else killer
            e.mu.mem_write(given, bytes(0x100))
            e.w32(given, kind)
            e.w32(given + 0x14, data)
            e.w32(data + 0x28, owner_record)
            e.mu.mem_write(owner_record, bytes(0x40))
            if owned and mutant != "owner_ignored":
                e.w32(owner_record + 0x28, 1)
                e.w32(owner_record + 0x2C, owned[1])
                e.w32(owner_record + 0x30, owned[0])
        seen.clear()
        e.call(0x543A30, given, ecx=game, edx=victim)
        got[name] = {player: PLAYER, owner: MONSTER, client_unit: CLIENT_UNIT, 0: GONE}[seen[0]]
    return got


def check(exe=None, mutant=None):
    """The cases that don't answer as written."""
    got = answers(exe, mutant)
    return {name: got[name] for name, (_, _, want) in CASES.items() if got[name] != want}


def main():
    """Run the cases, or each mutant."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--exe", help="game.exe 1.14d")
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    wrong = check(options.exe)
    if wrong:
        raise SystemExit(f"quest_death_killer: {wrong}")
    print(f"ok: {len(CASES)} killers")
    if options.mutation_check:
        for mutant in ("no_single_player", "owner_ignored"):
            caught = check(options.exe, mutant)
            if not caught:
                raise SystemExit(f"quest_death_killer: mutant {mutant} was not caught")
            print(f"caught: {mutant}: {len(caught)} cases")


if __name__ == "__main__":
    main()
