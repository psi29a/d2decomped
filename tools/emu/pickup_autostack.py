# SPDX-License-Identifier: GPL-3.0-or-later
# gaps-runs: FUN_0055d0d0, FUN_006295b0, FUN_0062a2f0, FUN_0062c850, FUN_0063c200, FUN_0063c2f0
"""Auto-stack on pickup oracle: FUN_0055d0d0, FUN_0063c2f0, FUN_0063c200, FUN_0062c850, FUN_006295b0.

Executes seven stock Game.exe routines natively in Unicorn:
  - FUN_0055d0d0 (0x55d0d0..0x55d360): auto-stack pickup loop (quiver -> equipped first,
    then inventory; non-quiver -> inventory only; partial fill vs full absorb + lower
    durability transfer on stat 0x48).
  - FUN_0063c2f0 (0x63c2f0..0x63c3aa): equipped body grid (grid 0) matching-stack walk.
  - FUN_0063c200 (0x63c200..0x63c2e0): inventory grid (grid 2) matching-stack walk.
  - FUN_0062c850 (0x62c850..0x62c9ec): stack-compatibility test (class, quality, qsub,
    stackable, ethereal, plain quality, damage stats 0x15..0x18 / 0x9f / 0xa0, 0 sockets).
  - FUN_00627e70 / FUN_0062a2f0: quality getter and plain-quality gate.
  - FUN_006295b0 (0x6295b0..0x629613): max stack size (base maxstack + stat 254, cap 511).

Hooks are pure table/field accessors (stat read/write, item flags, grid list heads) and
network/free no-ops; none of the stacking, matching, or cap rules are replicated in hooks.

Modes:
    emu-python pickup_autostack.py                   # verify Game.exe vs Python model
    emu-python pickup_autostack.py --mutation-check  # prove mutations break the diff
    emu-python pickup_autostack.py --inc             # emit tests/pickup_autostack_cases.inc
"""
import argparse
import copy
import random
import sys

from unicorn.x86_const import UC_X86_REG_EAX

from emu import Emu

FN_AUTOSTACK_PICKUP = 0x55D0D0
INV_MAGIC = 0x01020304

STAT_MIN_DMG = 0x15
STAT_MAX_DMG = 0x16
STAT_SEC_MIN = 0x17
STAT_SEC_MAX = 0x18
STAT_QTY = 0x46
STAT_DUR = 0x48
STAT_THROW_MIN = 0x9F
STAT_THROW_MAX = 0xA0
STAT_EXTRA_STACK = 0xFE

DAMAGE_STATS = (
    STAT_MIN_DMG,
    STAT_MAX_DMG,
    STAT_SEC_MIN,
    STAT_SEC_MAX,
    STAT_THROW_MIN,
    STAT_THROW_MAX,
)


def make_item(
    item_id,
    class_id=1,
    quality=2,
    qsub=0,
    ethereal=0,
    sockets=0,
    stackable=1,
    autostack=1,
    is_quiver=0,
    base_max=250,
    extra_stack=0,
    qty=10,
    has_dur=0,
    dur=0,
    dmg=(0, 0, 0, 0, 0, 0),
):
    return {
        "id": item_id,
        "class_id": class_id,
        "quality": quality,
        "qsub": qsub,
        "ethereal": ethereal,
        "sockets": sockets,
        "stackable": stackable,
        "autostack": autostack,
        "is_quiver": is_quiver,
        "base_max": base_max,
        "extra_stack": extra_stack,
        "qty": qty,
        "has_dur": has_dur,
        "dur": dur,
        "dmg": tuple(dmg),
    }


def model_stack_most(it, bug=None):
    if bug == "ignore_extra_stack":
        return it["base_max"]
    if bug == "no_511_cap":
        return it["base_max"] + it["extra_stack"]
    return min(it["base_max"] + it["extra_stack"], 0x1FF)


def model_stacks_with(a, b, bug=None):
    def plain(q):
        return q != 0 and (q < 4 or q > 9)
    if (
        a["class_id"] != b["class_id"]
        or a["quality"] != b["quality"]
        or a["qsub"] != b["qsub"]
        or not a["stackable"]
        or a["ethereal"] != b["ethereal"]
        or not plain(a["quality"])
        or not plain(b["quality"])
    ):
        return False
    if bug != "ignore_damage_stats" and a["dmg"] != b["dmg"]:
        return False
    if a["sockets"] > 0 or b["sockets"] > 0:
        return False
    return True


def model_autostack(equipped, inventory, ground, bug=None):
    """Python model of FUN_0055d0d0 + FUN_0063c2f0 + FUN_0063c200 + FUN_0062c850 + FUN_006295b0."""
    eq = copy.deepcopy(equipped)
    inv = copy.deepcopy(inventory)
    g = copy.deepcopy(ground)

    if g["qty"] <= 0 or not g["autostack"]:
        return (0, g["qty"], [(x["id"], x["qty"], x["dur"]) for x in eq], [(x["id"], x["qty"], x["dur"]) for x in inv])

    if bug == "skip_equipped_quiver":
        lists = [inv]
    elif bug == "equipped_for_non_quiver":
        lists = [eq, inv]
    else:
        lists = [eq, inv] if g["is_quiver"] else [inv]

    absorbed = 0
    for container in lists:
        for target in container:
            if g["qty"] <= 0:
                break
            if not model_stacks_with(target, g, bug=bug):
                continue
            cap = model_stack_most(target, bug=bug)
            if target["qty"] >= cap:
                continue
            total = target["qty"] + g["qty"]
            if total > cap:
                moved = cap - target["qty"]
                target["qty"] = cap
                g["qty"] -= moved
            else:
                if bug != "skip_lower_durability" and g["has_dur"] and g["dur"] < target["dur"]:
                    target["dur"] = g["dur"]
                target["qty"] = total
                g["qty"] = 0
                absorbed = 1
                break
        if absorbed:
            break

    return (
        absorbed,
        g["qty"],
        [(x["id"], x["qty"], x["dur"]) for x in eq],
        [(x["id"], x["qty"], x["dur"]) for x in inv],
    )


class AutoStackOracle:
    """Runs Game.exe FUN_0055d0d0 + 6 callees natively in Unicorn."""

    def __init__(self):
        self.e = Emu()
        e = self.e
        self.game = e.alloc(0x40)
        self.player = e.alloc(0x100)
        self.inv = e.alloc(0x40)
        e.w32(self.player + 0x60, self.inv)
        e.w32(self.inv + 0x00, INV_MAGIC)
        e.w32(self.inv + 0x08, 0)  # null owner -> FUN_0063c200 skips player quest lookup
        self.grid_head_eq = e.alloc(0x10)
        self.grid_head_inv = e.alloc(0x10)
        self.item_units = [e.alloc(0x100) for _ in range(24)]
        self.item_datas = [e.alloc(0x100) for _ in range(24)]
        self.state = {}
        self._install_hooks()

    def _install_hooks(self):
        e = self.e

        # FUN_0063add0(eax=grid_idx, [esp+4]=dims) -> &grid_head (1 stack arg)
        def h_grid_head(em):
            idx = em.mu.reg_read(UC_X86_REG_EAX)
            if idx == 0:
                return self.grid_head_eq
            if idx == 2:
                return self.grid_head_inv
            return 0

        # FUN_00629570(class_id) -> base max_stack (1 stack arg)
        def h_base_max(em):
            return self.state["class_max"].get(em.arg(0), 0)

        # FUN_00625480(item, stat, param) -> stat value (3 stack args)
        def h_get_stat(em):
            ptr, stat = em.arg(0), em.arg(1)
            it = self.state["items"][ptr]
            if stat == STAT_QTY:
                return it["qty"]
            if stat == STAT_DUR:
                return it["dur"]
            if stat == STAT_EXTRA_STACK:
                return it["extra_stack"]
            if stat in DAMAGE_STATS:
                return it["dmg"][DAMAGE_STATS.index(stat)]
            return 0

        # FUN_00627260(item, stat, val, param) -> 0 (4 stack args)
        def h_set_stat(em):
            ptr, stat, val = em.arg(0), em.arg(1), em.arg(2)
            it = self.state["items"][ptr]
            if stat == STAT_QTY:
                it["qty"] = val
            elif stat == STAT_DUR:
                it["dur"] = val
            return 0

        e.hook(0x63ADD0, h_grid_head, 1)
        e.hook(0x629570, h_base_max, 1)
        e.hook(0x625480, h_get_stat, 3)
        e.hook(0x627260, h_set_stat, 4)
        e.hook(0x629DA0, lambda em: self.state["items"][em.arg(0)]["qsub"], 1)
        e.hook(0x6289F0, lambda em: self.state["items"][em.arg(0)]["stackable"], 1)
        e.hook(0x62A8D0, lambda em: self.state["items"][em.arg(0)]["ethereal"], 1)
        e.hook(0x6299B0, lambda em: self.state["items"][em.arg(0)]["sockets"], 1)
        e.hook(0x62E790, lambda em: self.state["items"][em.arg(0)]["autostack"], 1)
        e.hook(0x62E740, lambda em: self.state["items"][em.arg(0)]["is_quiver"], 1)
        e.hook(0x629930, lambda em: self.state["items"][em.arg(0)]["has_dur"], 1)
        e.hook(0x62B400, lambda _em: 0, 1)  # not tome (0x12)

        e.stub(0, {
            0x5531C0: 1,
            0x53D130: 4,
            0x620BB0: 1,
            0x557FD0: 0,
            0x63C180: 2,
        })

    def _populate_list(self, items, pool_start):
        e = self.e
        ptrs = []
        idx = pool_start
        for spec in items:
            unit = self.item_units[idx]
            data = self.item_datas[idx]
            idx += 1
            e.w32(unit + 0x00, 4)
            e.w32(unit + 0x04, spec["class_id"])
            e.w32(unit + 0x0C, spec["id"])
            e.w32(unit + 0x14, data)
            e.w32(unit + 0xC4, 0)
            e.w32(data + 0x00, spec["quality"])
            e.w32(data + 0x70, 0)  # +0x5c + 0x14 next pointer
            self.state["items"][unit] = copy.deepcopy(spec)
            self.state["class_max"][spec["class_id"]] = spec["base_max"]
            ptrs.append(unit)
        for k in range(len(ptrs) - 1):
            data = e.r32(ptrs[k] + 0x14)
            e.w32(data + 0x70, ptrs[k + 1])
        return ptrs, idx

    def run(self, equipped, inventory, ground):
        e = self.e
        self.state = {"items": {}, "class_max": {}}
        eq_ptrs, nxt = self._populate_list(equipped, 0)
        inv_ptrs, nxt = self._populate_list(inventory, nxt)
        g_ptrs, _ = self._populate_list([ground], nxt)
        g_ptr = g_ptrs[0]

        e.w32(self.grid_head_eq, eq_ptrs[0] if eq_ptrs else 0)
        e.w32(self.grid_head_inv, inv_ptrs[0] if inv_ptrs else 0)

        # FUN_0055d0d0: ebx=ground_item, [esp+4]=game, [esp+8]=player (ret 8)
        ret = e.call(
            FN_AUTOSTACK_PICKUP,
            self.game,
            self.player,
            regs={"ebx": g_ptr},
            limit=200000,
        )
        g_out = self.state["items"][g_ptr]["qty"]
        eq_out = [(self.state["items"][p]["id"], self.state["items"][p]["qty"], self.state["items"][p]["dur"]) for p in eq_ptrs]
        inv_out = [(self.state["items"][p]["id"], self.state["items"][p]["qty"], self.state["items"][p]["dur"]) for p in inv_ptrs]
        return (ret, g_out, eq_out, inv_out)


def curated_cases():
    """Curated cases matching rules::pick_up / rules::stacks_with differential C++ tests."""
    # Class IDs: 1=arrows (quiver, max 350), 2=bolts (quiver, max 250), 3=keys (non-quiver, max 12),
    # 4=javelins (non-quiver throwing weapon with durability, max 60).
    return [
        (
            "quiver_refills_equipped_before_inventory",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, qty=300)],
            [make_item(2, class_id=1, is_quiver=1, base_max=350, qty=100)],
            make_item(9, class_id=1, is_quiver=1, base_max=350, qty=40),
        ),
        (
            "quiver_overflows_equipped_into_inventory",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, qty=320)],
            [make_item(2, class_id=1, is_quiver=1, base_max=350, qty=200)],
            make_item(9, class_id=1, is_quiver=1, base_max=350, qty=80),
        ),
        (
            "quiver_overflows_both_leaves_remainder",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, qty=340)],
            [make_item(2, class_id=1, is_quiver=1, base_max=350, qty=330)],
            make_item(9, class_id=1, is_quiver=1, base_max=350, qty=50),
        ),
        (
            "quiver_equipped_already_full_fills_inventory",
            [make_item(1, class_id=2, is_quiver=1, base_max=250, qty=250)],
            [make_item(2, class_id=2, is_quiver=1, base_max=250, qty=200)],
            make_item(9, class_id=2, is_quiver=1, base_max=250, qty=30),
        ),
        (
            "quiver_mismatched_type_does_not_stack",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, qty=100)],
            [make_item(2, class_id=2, is_quiver=1, base_max=250, qty=100)],
            make_item(9, class_id=2, is_quiver=1, base_max=250, qty=50),
        ),
        (
            "non_quiver_skips_equipped_fills_inventory_only",
            [make_item(1, class_id=4, is_quiver=0, base_max=60, qty=20, has_dur=1, dur=10)],
            [make_item(2, class_id=4, is_quiver=0, base_max=60, qty=20, has_dur=1, dur=10)],
            make_item(9, class_id=4, is_quiver=0, base_max=60, qty=15, has_dur=1, dur=10),
        ),
        (
            "extra_stack_stat_254_raises_cap",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, extra_stack=60, qty=350)],
            [],
            make_item(9, class_id=1, is_quiver=1, base_max=350, qty=40),
        ),
        (
            "extra_stack_stat_254_caps_at_511",
            [make_item(1, class_id=1, is_quiver=1, base_max=350, extra_stack=300, qty=500)],
            [],
            make_item(9, class_id=1, is_quiver=1, base_max=350, qty=30),
        ),
        (
            "damage_stat_mismatch_blocks_stacking",
            [],
            [make_item(1, class_id=4, is_quiver=0, quality=3, base_max=60, qty=20, dmg=(0, 2, 0, 0, 0, 0))],
            make_item(9, class_id=4, is_quiver=0, quality=3, base_max=60, qty=15, dmg=(0, 1, 0, 0, 0, 0)),
        ),
        (
            "throw_damage_stat_mismatch_blocks_stacking",
            [],
            [make_item(1, class_id=4, is_quiver=0, quality=3, base_max=60, qty=20, dmg=(0, 0, 0, 0, 1, 3))],
            make_item(9, class_id=4, is_quiver=0, quality=3, base_max=60, qty=15, dmg=(0, 0, 0, 0, 1, 2)),
        ),
        (
            "damage_stat_equal_allows_stacking",
            [],
            [make_item(1, class_id=4, is_quiver=0, quality=3, base_max=60, qty=20, dmg=(1, 2, 0, 0, 1, 3))],
            make_item(9, class_id=4, is_quiver=0, quality=3, base_max=60, qty=15, dmg=(1, 2, 0, 0, 1, 3)),
        ),
        (
            "magic_quality_blocks_stacking",
            [],
            [make_item(1, class_id=4, is_quiver=0, quality=4, base_max=60, qty=20)],
            make_item(9, class_id=4, is_quiver=0, quality=4, base_max=60, qty=15),
        ),
        (
            "ethereal_mismatch_blocks_stacking",
            [],
            [make_item(1, class_id=4, is_quiver=0, ethereal=1, base_max=60, qty=20)],
            make_item(9, class_id=4, is_quiver=0, ethereal=0, base_max=60, qty=15),
        ),
        (
            "full_absorb_takes_lower_durability",
            [],
            [make_item(1, class_id=4, is_quiver=0, base_max=60, qty=20, has_dur=1, dur=12)],
            make_item(9, class_id=4, is_quiver=0, base_max=60, qty=15, has_dur=1, dur=7),
        ),
        (
            "partial_fill_keeps_target_durability",
            [],
            [make_item(1, class_id=4, is_quiver=0, base_max=60, qty=55, has_dur=1, dur=12)],
            make_item(9, class_id=4, is_quiver=0, base_max=60, qty=15, has_dur=1, dur=4),
        ),
    ]


def fuzz_cases(count=250, seed=55000):
    rng = random.Random(seed)
    cases = []
    for idx in range(count):
        is_quiver = rng.choice([0, 1])
        class_id = rng.choice([1, 2]) if is_quiver else rng.choice([3, 4])
        base_max = {1: 350, 2: 250, 3: 12, 4: 60}[class_id]
        has_dur = 1 if class_id == 4 else 0

        def rand_stack(iid):
            cid = rng.choice([1, 2]) if is_quiver else rng.choice([3, 4])
            bmax = {1: 350, 2: 250, 3: 12, 4: 60}[cid]
            extra = rng.choice([0, 0, 20, 60, 250])
            cap = min(bmax + extra, 511)
            q = rng.choice([1, 2, 2, 3, 4])
            dmg = (0, rng.choice([0, 1, 2]), 0, 0, 0, rng.choice([0, 1])) if cid == 4 else (0, 0, 0, 0, 0, 0)
            return make_item(
                iid,
                class_id=cid,
                quality=q,
                qsub=rng.choice([0, 0, 1]),
                ethereal=rng.choice([0, 0, 1]),
                sockets=rng.choice([0, 0, 0, 1]),
                is_quiver=1 if cid in (1, 2) else 0,
                base_max=bmax,
                extra_stack=extra,
                qty=rng.randint(1, cap),
                has_dur=1 if cid == 4 else 0,
                dur=rng.randint(1, 15) if cid == 4 else 0,
                dmg=dmg,
            )

        eq = [rand_stack(i + 1) for i in range(rng.randint(0, 2))]
        inv = [rand_stack(10 + i) for i in range(rng.randint(0, 3))]
        g_dmg = (0, rng.choice([0, 1, 2]), 0, 0, 0, rng.choice([0, 1])) if class_id == 4 else (0, 0, 0, 0, 0, 0)
        g = make_item(
            99,
            class_id=class_id,
            quality=rng.choice([1, 2, 2, 3, 4]),
            qsub=rng.choice([0, 0, 1]),
            ethereal=rng.choice([0, 0, 1]),
            is_quiver=is_quiver,
            base_max=base_max,
            qty=rng.randint(1, min(base_max, 120)),
            has_dur=has_dur,
            dur=rng.randint(1, 15) if has_dur else 0,
            dmg=g_dmg,
        )
        cases.append((f"fuzz_{idx}", eq, inv, g))
    return cases


def emit_inc(oracle):
    """Emit frozen Game.exe outcomes for rules::pick_up / stacks_with differential testing."""
    print("// Generated by tools/emu/pickup_autostack.py --inc from Game.exe FUN_0055d0d0 / FUN_0062c850 / FUN_006295b0.")
    print("// Do not edit by hand; re-run the generator to refresh.")
    print("// ItemSpec: {id, class_id, quality, qsub, ethereal, sockets, extra_stack, qty, dur, {min,max,smin,smax,tmin,tmax}}.")
    print("// Entry: name, absorbed, rem_qty, equipped, inventory, ground, expected_eq {id,qty,dur}, expected_inv {id,qty,dur}.")

    def fmt_item(it):
        d = ", ".join(str(x) for x in it["dmg"])
        return (
            f"{{{it['id']}, {it['class_id']}, {it['quality']}, {it['qsub']}, {it['ethereal']}, "
            f"{it['sockets']}, {it['extra_stack']}, {it['qty']}, {it['dur']}, {{{d}}}}}"
        )

    def fmt_out(lst):
        return ", ".join(f"{{{i}, {q}, {d}}}" for i, q, d in lst)

    for name, eq, inv, g in curated_cases():
        got = oracle.run(eq, inv, g)
        exp = model_autostack(eq, inv, g)
        assert got == exp, f"{name}: game={got} model={exp}"
        absorbed, rem_qty, eq_out, inv_out = got
        eq_s = ", ".join(fmt_item(x) for x in eq)
        inv_s = ", ".join(fmt_item(x) for x in inv)
        print(
            f'{{"{name}", {absorbed}, {rem_qty}, {{{eq_s}}}, {{{inv_s}}}, {fmt_item(g)}, '
            f'{{{fmt_out(eq_out)}}}, {{{fmt_out(inv_out)}}}}},'
        )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--mutation-check", action="store_true")
    ap.add_argument("--inc", action="store_true")
    args = ap.parse_args()

    oracle = AutoStackOracle()
    if args.inc:
        emit_inc(oracle)
        return

    all_cases = curated_cases() + fuzz_cases()
    results = []
    for case in all_cases:
        name, eq, inv, g = case
        got = oracle.run(eq, inv, g)
        exp = model_autostack(eq, inv, g)
        if got != exp:
            print(f"FAIL {name}: game={got} model={exp}", file=sys.stderr)
            sys.exit(1)
        results.append((case, got))
    print(
        f"PASS {len(results)}/{len(results)} cases "
        "(native: FUN_0055d0d0 + FUN_0063c2f0 + FUN_0063c200 + FUN_0062c850 + FUN_00627e70 + FUN_0062a2f0 + FUN_006295b0)"
    )

    if args.mutation_check:
        mutations = [
            "skip_equipped_quiver",
            "equipped_for_non_quiver",
            "ignore_extra_stack",
            "no_511_cap",
            "ignore_damage_stats",
            "skip_lower_durability",
        ]
        for mut in mutations:
            caught = 0
            for case, got in results:
                _, eq, inv, g = case
                bad = model_autostack(eq, inv, g, bug=mut)
                if bad != got:
                    caught += 1
            if caught == 0:
                print(f"MUTATION SURVIVED: {mut}", file=sys.stderr)
                sys.exit(1)
            print(f"  mutation {mut}: caught by {caught}/{len(results)} cases")
        print(f"MUTATION PASS {len(mutations)}/{len(mutations)}")


if __name__ == "__main__":
    main()
