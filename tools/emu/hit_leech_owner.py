# SPDX-License-Identifier: GPL-3.0-or-later
"""Hit function 31 (FUN_005abd70, firehead) heals the owner whatever its mode: the oracle for Fight::leech_shooter.

    D2_MPQ_DIR=<dir> uv run python hit_leech_owner.py [--mutation-check]

FUN_005abd70 runs for real (ECX a game, EDX a firehead missile, Missiles.txt row 277), with FUN_00552fd0 and
FUN_00552f60 for real too: the missile's owner is found by its unit type (+0x94) and id (+0x98) in the game's hash
(its bucket in the table at 0x6e10e0, the chain through +0xe4, the id at +0xc), when the missile's flags (+0xc8)
have bit 10. Neither reads the owner's mode (+0x10), so an owner in DT (0) or DD (8) takes the life as one in NU (1) does.
Hooked (inputs and side effects, not the claim): the damage roll FUN_005a8c70 (the case's), the life getter
FUN_00625480, the max life FUN_00625d10 and the setter FUN_00627260 (recorded).
Each case: owner mode, the owner's place in its bucket (0 first, 1 behind another unit), flag bit 10 (0 / 1),
roll, life, max; the result is the return and the life set (-1: none). The model: the owner is found when it is in
the hash and the flag is set, whatever its mode; its life becomes min(life + max(roll, 0), max), the return 2.
--mutation-check: each wrong model (a dead or dying owner left, no cap, a negative roll taken, only the bucket's
first unit, the flag ignored) must differ from game.exe on some case.
"""
import sys

import skill_tips

FIREHEAD = 277                       # Missiles.txt 1.14d row id
DYING, NORMAL, DEAD = 0, 1, 8        # unit modes DT, NU, DD
DEFECTS = ("skip_dead", "skip_dying", "no_cap", "negative_taken", "first_only", "ignore_flag")


def model(case, defect=None):
    """The return and the life set (-1: none) for a case, as the claim reads it; `defect` is one wrong reading."""
    mode, place, flag, roll, life, top = case
    found = (flag == 1 or defect == "ignore_flag") and (place == 0 or defect != "first_only")
    if defect == "skip_dead" and mode == DEAD or defect == "skip_dying" and mode == DYING:
        found = False
    if not found:
        return 1, -1
    taken = roll if defect == "negative_taken" else max(roll, 0)
    new = life + taken
    return 2, new if defect == "no_cap" else min(new, top)


def cases():
    """Every combination of the owner's mode, place, flag and a spread of rolls, lives and maxes."""
    out = []
    for mode in (DYING, NORMAL, DEAD, 14):
        for place in (0, 1):
            for flag in (0, 1):
                for roll in (-30, 0, 1, 50, 299, 500):
                    for life, top in ((0, 400), (100, 400), (399, 400), (400, 400), (500, 400)):
                        out.append((mode, place, flag, roll, life, top))
    return out


def main():
    """Run every case through FUN_005abd70 and compare with the model; with --mutation-check, reject each wrong model."""
    check = "--mutation-check" in sys.argv[1:]
    if [a for a in sys.argv[1:] if a != "--mutation-check"]:
        sys.exit(__doc__)
    e = skill_tips.boot()
    tables = e.r32(0x744304)
    records = e.r32(tables + 0xB64)
    row = records + FIREHEAD * 0x1A4
    assert e.r16(row + 0xE) == 31
    monster_hash = e.r32(0x6E10E0 + 4)                       # type 1's bucket array, as FUN_00552f60 indexes it
    game = e.alloc(monster_hash + 0x200 * 4 + 0x1B40)
    missile, target, owner, other = (e.alloc(0x100) for _ in range(4))
    owner_id = 0x1234
    bucket = game + monster_hash + (owner_id & 0x7F) * 4
    e.w32(missile + 4, FIREHEAD)
    e.w32(missile + 0x94, 1)
    e.w32(missile + 0x98, owner_id)
    e.w32(owner + 0xC, owner_id)
    e.w32(other + 0xC, owner_id + 0x80)                      # the same bucket, another id
    state = {"roll": 0, "life": 0, "max": 0, "set": []}

    def stat(h):
        """FUN_00625480 hooked: the owner's life (stat 6) of the case."""
        assert (h.arg(0), h.arg(1)) == (owner, 6)
        return state["life"] & 0xFFFFFFFF

    def set_stat(h):
        """FUN_00627260 hooked: record the stat written (unit, index, value, 0)."""
        state["set"].append((h.arg(0), h.arg(1), h.arg(2) - (1 << 32) if h.arg(2) & 0x80000000 else h.arg(2), h.arg(3)))
        return 0

    e.hook(0x5A8C70, lambda h: state["roll"] & 0xFFFFFFFF, 2)
    e.hook(0x625480, stat, 3)
    e.hook(0x625D10, lambda h: state["max"] & 0xFFFFFFFF, 1)
    e.hook(0x627260, set_stat, 4)

    seen = []
    for case in cases():
        mode, place, flag, roll, life, top = case
        e.w32(owner + 0x10, mode)
        e.w32(owner + 0xE4, 0)
        e.w32(other + 0xE4, owner if place else 0)
        e.w32(bucket, other if place else owner)
        e.w32(missile + 0xC8, flag << 10)
        state.update(roll=roll, life=life, max=top, set=[])
        ret = e.call(0x5ABD70, target, ecx=game, edx=missile)
        assert len(state["set"]) <= 1 and all(s[0] == owner and s[1] == 6 and s[3] == 0 for s in state["set"])
        got = (ret, state["set"][0][2] if state["set"] else -1)
        want = model(case)
        kill = e.mu.mem_read(row + 0x186, 1)[0] != 0       # CollideKill: 3 where the unit is found, else 2
        assert got == (want[0] + (want[0] == 2 and kill), want[1]), f"{case}: game {got}, model {want}"
        seen.append((case, got))
    if check:
        for defect in DEFECTS:
            assert any(got[1] != model(case, defect)[1] or (got[0] != 1) != (model(case, defect)[0] != 1) for case, got in seen), f"mutation not caught: {defect}"
    print(f"ok: {len(seen)} cases, hit 31 heals an owner in DT, NU or DD alike" + (f"; {len(DEFECTS)} mutations rejected" if check else ""))


if __name__ == "__main__":
    main()
