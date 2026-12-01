# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_005a0180, FUN_005c09e0, FUN_005c0ad0
"""Item reanimate on kill oracle: FUN_005c09e0 (item event 31, stat 155).

Executes stock Game.exe routines natively in Unicorn:
  - FUN_005c09e0 (0x5c09e0..0x5c0a86): reanimate-on-kill handler (boss mask 0xc,
    stat 155 lookup, unit-seed roll, owner-chain walk up to player, event 0xd hook).
  - FUN_005a0180 (0x5a0180..0x5a01a1): victim monster_data+0x16 flag test.
  - FUN_0045c3e0: unit-seed LCG roll rand(100) on [attacker + 0x20].
  - FUN_005c0ad0 (0x5c0ad0..0x5c0b48): event 0xd node prepend onto [victim + 0x90].

Simulated callee hooks:
  - FUN_00625500: returns the attacker's summed stat 155 value for the requested param.
  - FUN_0058f0d0: walks the test fixture's owner link (merc -> player, pet -> merc ->
    player, unowned monster -> 0).
  - FUN_0040b430: returns a zeroed 32-byte event node from the test arena.

Modes:
    emu-python item_reanimate_kill.py                   # verify Game.exe vs Python model
    emu-python item_reanimate_kill.py --mutation-check  # prove mutations break the diff
    emu-python item_reanimate_kill.py --inc             # emit tests/item_reanimate_kill_cases.inc
"""
import argparse
import random
import sys

from unicorn.x86_const import UC_X86_REG_ECX

from emu import Emu

FN_REANIMATE_KILL = 0x5C09E0
FN_REANIMATE_RISE_CB = 0x5C07A0
STAT_REANIMATE = 155

# Victim boss kinds (mirroring d2d::rules::Boss and monster_data +0x16 flags):
# none=0 (flags 0x00), champion=1 (0x04), unique=2 (0x08), superunique=3 (0x0a: 2|8), minion=4 (0x10).
BOSS_NONE = 0
BOSS_CHAMPION = 1
BOSS_UNIQUE = 2
BOSS_SUPERUNIQUE = 3
BOSS_MINION = 4

BOSS_FLAGS = {
    BOSS_NONE: 0x00,
    BOSS_CHAMPION: 0x04,
    BOSS_UNIQUE: 0x08,
    BOSS_SUPERUNIQUE: 0x0A,
    BOSS_MINION: 0x10,
}

# Attacker kinds:
# 0 = player (type 0, self-owned)
# 1 = merc (type 1, owner -> player)
# 2 = pet-of-merc (type 1, owner -> merc -> player; tests multi-hop FUN_0058f0d0 loop)
# 3 = unowned monster (type 1, owner -> 0)
ATK_PLAYER = 0
ATK_MERC = 1
ATK_PET_OF_MERC = 2
ATK_UNOWNED = 3


def rng_100(low, high):
    prod = low * 0x6AC690C5 + high
    low = prod & 0xFFFFFFFF
    high = (prod >> 32) & 0xFFFFFFFF
    return (low % 100, low, high)


def sum_by_param(props):
    """Deduplicate (stat=155, param) in first-seen order and sum values (FUN_0055b800 + FUN_00625500)."""
    order = []
    totals = {}
    for param, value in props:
        if param not in totals:
            order.append(param)
            totals[param] = 0
        totals[param] += value
    return [(param, totals[param]) for param in order]


def model_reanimate_kill(
    attacker_kind,
    victim_type,
    victim_boss,
    player_id,
    merc_id,
    seed_lo,
    seed_hi,
    attacker_props,
    bug=None,
):
    """Python model of FUN_005c09e0 across all distinct stat-155 params on the attacker."""
    lo, hi = seed_lo & 0xFFFFFFFF, seed_hi & 0xFFFFFFFF
    if bug == "skip_merc" and attacker_kind == ATK_MERC:
        return (-1, -1, lo, hi, 0)

    flags = BOSS_FLAGS[victim_boss]
    if bug == "allow_superunique":
        blocked = victim_boss in (BOSS_CHAMPION, BOSS_UNIQUE)
    elif bug == "allow_champion":
        blocked = bool(flags & 0x08)
    else:
        blocked = bool(flags & 0x0C)

    if victim_type != 1 or blocked:
        return (-1, -1, lo, hi, 0)

    entries = list(attacker_props) if bug == "split_dup_param" else sum_by_param(attacker_props)
    risen_row = -1
    risen_for = -1
    hooked_count = 0

    for param, total in entries:
        if total <= 0:
            continue
        if bug == "merc_uses_player_seed" and attacker_kind == ATK_MERC:
            roll, _, _ = rng_100(0x11111111, 666)
        else:
            roll, lo, hi = rng_100(lo, hi)
        if roll >= total:
            continue
        if attacker_kind == ATK_UNOWNED:
            continue
        owner_id = merc_id if (bug == "wrong_owner_id" and attacker_kind == ATK_MERC) else player_id
        hooked_count += 1
        if risen_row < 0:
            risen_row = param & 0xFFFF
            risen_for = owner_id

    return (risen_row, risen_for, lo, hi, hooked_count)


class ReanimateOracle:
    """Runs Game.exe's FUN_005c09e0, FUN_005a0180, FUN_0045c3e0, and FUN_005c0ad0 natively."""

    def __init__(self):
        self.e = Emu()
        e = self.e
        self.game = e.alloc(0x40)
        self.pool = e.alloc(0x20)
        e.w32(self.game + 0x1C, self.pool)
        self.player = e.alloc(0x100)
        self.merc = e.alloc(0x100)
        self.pet = e.alloc(0x100)
        self.wild = e.alloc(0x100)
        self.victim = e.alloc(0x100)
        self.victim_data = e.alloc(0x40)
        self.event_arena = e.alloc(0x1000)
        self.state = {}
        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        # FUN_00625500(unit, stat, param) -> summed stat value (3 stack args)
        def h_get_stat(em):
            unit, stat, param = em.arg(0), em.arg(1), em.arg(2)
            if unit != self.state["attacker_ptr"] or stat != STAT_REANIMATE:
                return 0
            return self.state["stat_totals"].get(param & 0xFFFF, 0)

        # FUN_0058f0d0(ecx=unit) -> owner unit ptr or 0 (0 stack args)
        def h_get_owner(em):
            unit = em.mu.reg_read(UC_X86_REG_ECX)
            return self.state["owners"].get(unit, 0)

        # FUN_0040b430(ecx=pool, edx=size, file, line, zero) -> allocated ptr (3 stack args)
        def h_alloc(_em):
            ptr = self.event_arena + self.state["arena_off"]
            self.state["arena_off"] += 0x20
            for off in range(0, 0x20, 4):
                self.e.w32(ptr + off, 0)
            return ptr

        e.hook(0x625500, h_get_stat, 3)
        e.hook(0x58F0D0, h_get_owner, 0)
        e.hook(0x40B430, h_alloc, 3)

    def run(
        self,
        attacker_kind,
        victim_type,
        victim_boss,
        player_id,
        merc_id,
        seed_lo,
        seed_hi,
        attacker_props,
    ):
        e = self.e
        # Unit layouts: +0 type, +0xc id, +0x14 data, +0x20 seed.lo, +0x24 seed.hi, +0x90 event list.
        e.w32(self.player + 0x00, 0)
        e.w32(self.player + 0x0C, player_id)
        e.w32(self.merc + 0x00, 1)
        e.w32(self.merc + 0x0C, merc_id)
        e.w32(self.pet + 0x00, 1)
        e.w32(self.pet + 0x0C, merc_id + 1)
        e.w32(self.wild + 0x00, 1)
        e.w32(self.wild + 0x0C, 9999)

        attacker_ptr = {
            ATK_PLAYER: self.player,
            ATK_MERC: self.merc,
            ATK_PET_OF_MERC: self.pet,
            ATK_UNOWNED: self.wild,
        }[attacker_kind]

        e.w32(attacker_ptr + 0x20, seed_lo & 0xFFFFFFFF)
        e.w32(attacker_ptr + 0x24, seed_hi & 0xFFFFFFFF)

        e.w32(self.victim + 0x00, victim_type)
        e.w32(self.victim + 0x0C, 5000)
        e.w32(self.victim + 0x14, self.victim_data)
        e.w32(self.victim + 0x90, 0)
        e.w32(self.victim_data + 0x14, (BOSS_FLAGS[victim_boss] & 0xFFFF) << 16)

        dedup = sum_by_param(attacker_props)
        self.state = {
            "attacker_ptr": attacker_ptr,
            "stat_totals": dict(dedup),
            "owners": {
                self.merc: self.player,
                self.pet: self.merc,
                self.wild: 0,
            },
            "arena_off": 0,
        }

        # FUN_0055b800 attaches one event node per distinct (stat=155, param) by prepending
        # onto attacker->+0x90, so on kill the list fires in reverse equip order and each
        # passing FUN_005c0ad0 prepends onto victim->+0x90 (restoring first-equipped at head).
        # To test seed progression deterministically in equip order, call FUN_005c09e0 per
        # distinct param in equip order and take the earliest passing node (tail of victim->+0x90).
        hooked_count = 0
        for param, _total in dedup:
            packed = (STAT_REANIMATE << 16) | (param & 0xFFFF)
            ret = e.call(
                FN_REANIMATE_KILL,
                attacker_ptr,
                self.victim,
                0,
                packed,
                0,
                ecx=self.game,
                edx=0,
                limit=50000,
            )
            assert ret in (0, 1), f"unexpected return {ret}"
            hooked_count += ret

        # Walk victim->+0x90 event list written natively by FUN_005c0ad0 and validate every node.
        nodes = []
        node = e.r32(self.victim + 0x90)
        while node:
            ev_type = e.r32(node + 0x00) & 0xFF
            owner_kind = e.r32(node + 0x04)
            key_owner = e.r32(node + 0x08)
            row = e.r32(node + 0x0C)
            ev_owner = e.r32(node + 0x10)
            cb = e.r32(node + 0x14)
            assert ev_type == 0x0D, f"bad event type {ev_type:#x}"
            assert owner_kind == 0, f"bad owner kind {owner_kind}"
            assert cb == FN_REANIMATE_RISE_CB, f"bad callback {cb:#x}"
            assert key_owner == ev_owner == player_id, f"bad owner {key_owner}/{ev_owner} != {player_id}"
            nodes.append((row, ev_owner))
            node = e.r32(node + 0x1C)

        assert len(nodes) == hooked_count, f"node count {len(nodes)} != hooked_count {hooked_count}"
        # Since FUN_005c0ad0 prepends, the first passing param is at the tail (nodes[-1]).
        risen_row, risen_for = nodes[-1] if nodes else (-1, -1)
        out_lo = e.r32(attacker_ptr + 0x20)
        out_hi = e.r32(attacker_ptr + 0x24)
        return (risen_row, risen_for, out_lo, out_hi, hooked_count)


def curated_cases():
    """Curated cases matching Fight::reanimate_roll differential C++ tests."""
    # (name, attacker_kind, victim_type, victim_boss, player_id, merc_id, seed_lo, seed_hi, attacker_props)
    # Note: seed (1, 666) -> first rand(100) = 53; seed (4, 666) -> first rand(100) = 18;
    # seed (7, 666) -> first rand(100) = 12; seed (2, 666) -> first rand(100) = 88.
    return [
        ("player_kill_normal_100pct", ATK_PLAYER, 1, BOSS_NONE, 10, 200, 1, 666, [(5, 100)]),
        ("player_kill_minion_allowed", ATK_PLAYER, 1, BOSS_MINION, 10, 200, 1, 666, [(5, 100)]),
        ("player_kill_champion_blocked", ATK_PLAYER, 1, BOSS_CHAMPION, 10, 200, 1, 666, [(5, 100)]),
        ("player_kill_unique_blocked", ATK_PLAYER, 1, BOSS_UNIQUE, 10, 200, 1, 666, [(5, 100)]),
        ("player_kill_superunique_blocked", ATK_PLAYER, 1, BOSS_SUPERUNIQUE, 10, 200, 1, 666, [(5, 100)]),
        ("merc_kill_normal_100pct_owned_by_player", ATK_MERC, 1, BOSS_NONE, 42, 200, 1, 666, [(5, 100)]),
        ("merc_kill_minion_allowed", ATK_MERC, 1, BOSS_MINION, 42, 200, 1, 666, [(7, 100)]),
        ("merc_kill_champion_blocked", ATK_MERC, 1, BOSS_CHAMPION, 42, 200, 1, 666, [(5, 100)]),
        ("merc_kill_unique_blocked", ATK_MERC, 1, BOSS_UNIQUE, 42, 200, 1, 666, [(5, 100)]),
        ("merc_kill_superunique_blocked", ATK_MERC, 1, BOSS_SUPERUNIQUE, 42, 200, 1, 666, [(5, 100)]),
        # Seed (4, 666) draws r1=10, r2=63: 6+5=11 passes summed (10 < 11), fails if split (10 >= 6, 63 >= 5).
        ("player_duplicate_param_summed_passes", ATK_PLAYER, 1, BOSS_NONE, 10, 200, 4, 666, [(5, 6), (5, 5)]),
        ("merc_duplicate_param_summed_passes", ATK_MERC, 1, BOSS_NONE, 42, 200, 4, 666, [(5, 6), (5, 5)]),
        # Seed (4, 666) draws r1=10: 5+5=10 fails strict `<` (10 < 10 is false).
        ("merc_duplicate_param_boundary_eq_fails", ATK_MERC, 1, BOSS_NONE, 42, 200, 4, 666, [(5, 5), (5, 5)]),
        # Seed (8, 666) draws r1=58, r2=5: param 5 (10%) fails, param 7 (10%) passes.
        ("merc_two_distinct_params_second_wins", ATK_MERC, 1, BOSS_NONE, 42, 200, 8, 666, [(5, 10), (7, 10)]),
        # Seed (8, 666) draws r1=58, r2=5: both pass (58 < 60 and 5 < 10); first wins, seed steps twice.
        ("merc_two_distinct_params_first_wins", ATK_MERC, 1, BOSS_NONE, 42, 200, 8, 666, [(5, 60), (7, 10)]),
        # Zero / negative chance does not roll seed.
        ("zero_chance_skips_roll", ATK_MERC, 1, BOSS_NONE, 42, 200, 1, 666, [(5, 0)]),
        # Multi-hop owner chain (pet -> merc -> player) still resolves to player_id in Game.exe.
        ("multi_hop_owner_chain_resolves_player", ATK_PET_OF_MERC, 1, BOSS_NONE, 77, 200, 1, 666, [(5, 100)]),
        # Unowned monster killer: rolls seed, walks FUN_0058f0d0 -> 0, hooks nothing.
        ("unowned_monster_hooks_nothing", ATK_UNOWNED, 1, BOSS_NONE, 77, 200, 1, 666, [(5, 100)]),
        # Non-monster victim (type 0 player): rejected immediately before seed roll.
        ("non_monster_victim_rejected", ATK_PLAYER, 0, BOSS_NONE, 10, 200, 1, 666, [(5, 100)]),
    ]


def fuzz_cases(count=250, seed=50900):
    rng = random.Random(seed)
    cases = []
    for idx in range(count):
        atk = rng.choice([ATK_PLAYER, ATK_MERC, ATK_PET_OF_MERC, ATK_UNOWNED])
        vtype = 0 if rng.random() < 0.08 else 1
        vboss = rng.choice([BOSS_NONE, BOSS_CHAMPION, BOSS_UNIQUE, BOSS_SUPERUNIQUE, BOSS_MINION])
        pid = rng.randint(1, 500)
        mid = rng.randint(501, 999)
        slo = rng.getrandbits(32)
        shi = rng.choice([666, rng.getrandbits(32)])
        props = [(rng.choice([5, 7, 11]), rng.choice([0, 5, 10, 15, 25, 50, 100])) for _ in range(rng.randint(1, 4))]
        cases.append((f"fuzz_{idx}", atk, vtype, vboss, pid, mid, slo, shi, props))
    return cases


def emit_inc(oracle):
    """Emit frozen Game.exe outcomes for Fight::reanimate_roll differential testing."""
    print("// Generated by tools/emu/item_reanimate_kill.py --inc from Game.exe FUN_005c09e0 (0x5c09e0).")
    print("// Do not edit by hand; re-run the generator to refresh.")
    print("// Each entry: name, merc_blow, boss, player_id, seed_lo, seed_hi, props {param, value},")
    print("//             expected_row, expected_for, expected_seed_lo, expected_seed_hi.")
    for case in curated_cases():
        name, atk, vtype, vboss, pid, mid, slo, shi, props = case
        if atk not in (ATK_PLAYER, ATK_MERC) or vtype != 1:
            continue
        got = oracle.run(atk, vtype, vboss, pid, mid, slo, shi, props)
        exp = model_reanimate_kill(atk, vtype, vboss, pid, mid, slo, shi, props)
        assert got == exp, f"{name}: game={got} model={exp}"
        row, owner, out_lo, out_hi, _cnt = got
        props_s = ", ".join(f"{{{p}, {v}}}" for p, v in props)
        merc_blow = 1 if atk == ATK_MERC else 0
        print(
            f'{{"{name}", {merc_blow}, {vboss}, {pid}, {slo}u, {shi}u, {{{props_s}}}, '
            f'{row}, {owner}, {out_lo}u, {out_hi}u}},'
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--inc", action="store_true")
    args = ap.parse_args()

    oracle = ReanimateOracle()
    if args.inc:
        emit_inc(oracle)
        return

    all_cases = curated_cases() + fuzz_cases()
    results = []
    for case in all_cases:
        name, atk, vtype, vboss, pid, mid, slo, shi, props = case
        got = oracle.run(atk, vtype, vboss, pid, mid, slo, shi, props)
        exp = model_reanimate_kill(atk, vtype, vboss, pid, mid, slo, shi, props)
        if got != exp:
            print(f"FAIL {name}: game={got} model={exp}", file=sys.stderr)
            sys.exit(1)
        results.append((case, got))
    print(
        f"PASS {len(results)}/{len(results)} cases "
        "(native: FUN_005c09e0 + FUN_005a0180 + FUN_0045c3e0 + FUN_005c0ad0; "
        "hooked: FUN_00625500/0058f0d0/0040b430)"
    )

    if args.mutation_check:
        mutations = [
            "skip_merc",
            "allow_superunique",
            "allow_champion",
            "split_dup_param",
            "merc_uses_player_seed",
            "wrong_owner_id",
        ]
        for mut in mutations:
            caught = 0
            for case, got in results:
                _, atk, vtype, vboss, pid, mid, slo, shi, props = case
                bad = model_reanimate_kill(atk, vtype, vboss, pid, mid, slo, shi, props, bug=mut)
                if bad != got:
                    caught += 1
            if caught == 0:
                print(f"MUTATION SURVIVED: {mut}", file=sys.stderr)
                sys.exit(1)
            print(f"  mutation {mut}: caught by {caught}/{len(results)} cases")
        print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")


if __name__ == "__main__":
    main()
