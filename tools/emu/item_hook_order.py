#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""The order a striker's event 5 / 6 item hooks run in (FUN_005c0c30), by game.exe's own code: the oracle for
rules::roll_hit_hooks (components/rules/items/item_events.cpp) and tests/test_item_hook_order.cpp.

    uv run python item_hook_order.py game [--exe game.exe]        # each case line + game.exe's answer
    uv run python item_hook_order.py inc [--exe game.exe] > ../../tests/item_hook_order_cases.inc
    uv run python item_hook_order.py inc --casting [--exe game.exe] > ../../tests/item_hook_cast_cases.inc
    uv run python item_hook_order.py --mutation-check [--exe game.exe]

FUN_005c0c30 (the dispatcher) runs for real over a list of event nodes hung at the striker's +0x90 (head first, as
FUN_005c0ad0 links them: the key filed last at the head), each node's handler game.exe's own: Crushing Blow
FUN_005bffc0 (stat 136), Open Wounds FUN_005bfe60 (135), freeze FUN_005bfc60 (134), Howl FUN_005bfa10 (112) and skill
on hit FUN_005c0470 (198), each on the striker's seed (+0x20 / +0x24), which runs for real with FUN_00472210 and the
FUN_005bfda0 level bracket. Hooked: the stat reads (FUN_00625500 the key's value, FUN_00625480 life and level), the
stat write (FUN_00627260), the state put (FUN_0056e970), the hit (FUN_0057c6c0: the record's freeze +0x34 kept), the
boss mask (FUN_005a0180), the hireling / boss tests, the overlay, Howl's run (FUN_005ddd00), the skill row
(FUN_0045c4b0) and the cast helpers (FUN_005fdca0, FUN_005fdd60). The tables' shift and mask for a layer's skill and
level are set as item_events.py sets them.

A case line is `low event special striker_level other_level count` then six `stat layer value` triples (head first,
unused ones 0), then `|` and `seed_low_after crush wounds freeze_length howl skill_casts` (skill_casts: bit i the
hook at place i cast; a skill hook's layer is skill << 6 | place + 1).

With --casting the cast helpers' hook stands for a cast that draws and hurts: place + 1 steps of the striker's seed, and
the struck unit's life halved. FUN_005c0470 calls the helper itself, so the older hooks draw after those steps and
Crushing Blow reads the life left. `crush` is then the life FUN_005bffc0 writes (256ths, 0 none).
"""
import argparse
import hashlib
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import emu  # noqa: E402

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
GAME = 0x1000
HIGH = 666
LIFE = 100 << 8
CASES = 3000
SKILL_ROWS = 357
DISPATCH = 0x5C0C30
HANDLER = {136: 0x5BFFC0, 135: 0x5BFE60, 134: 0x5BFC60, 112: 0x5BFA10, 198: 0x5C0470}


def signed(value):
    """A 32-bit word as a signed int."""
    value &= 0xFFFFFFFF
    return value - (1 << 32) if value >> 31 else value


def rig(machine):
    """Memory, hooks and the unit pair the handlers read; returns them and the shared state."""
    striker, other, record = machine.alloc(0x100), machine.alloc(0x100), machine.alloc(0x80)
    row, tables, node_base = machine.alloc(0x40), machine.alloc(0x1000), machine.alloc(0x400)
    machine.w32(0x744304, tables)
    machine.w32(tables + 0xC6C, 6)
    machine.w32(tables + 0xC70, 0x3F)
    machine.w32(tables + 0xB98, machine.alloc(0x40))
    machine.w32(tables + 0xBA0, SKILL_ROWS)
    machine.w32(row + 4, 0)
    state = {}

    def step(count):
        """`count` steps of the striker's seed (FUN_005c0470's own, 0x6ac690c5)."""
        for _ in range(count):
            grown = machine.r32(striker + 0x20) * 0x6AC690C5 + machine.r32(striker + 0x24)
            machine.w32(striker + 0x20, grown & 0xFFFFFFFF)
            machine.w32(striker + 0x24, grown >> 32)

    state["step"] = step

    def value(current):
        """FUN_00625500 hook: the key's value."""
        return state["values"].get(current.arg(2) & 0xFFFFFFFF, 0) & 0xFFFFFFFF

    def stat(current):
        """FUN_00625480 hook: the unit's stat."""
        return state["stats"].get((current.arg(0), current.arg(1)), 0) & 0xFFFFFFFF

    def write(current):
        """FUN_00627260 hook: notes a crush's life write."""
        if current.arg(0) == other and current.arg(1) == 6:
            state["crush"] = signed(current.arg(2)) if state["casting"] else 1
        return 0

    def put_state(current):
        """FUN_0056e970 hook: notes Open Wounds' state."""
        state["wounds"] = 1
        return 1

    def hit(current):
        """FUN_0057c6c0 hook: keeps the freeze length."""
        state["freeze"] = signed(machine.r32(current.arg(2) + 0x34))
        return 0

    def run_away(current):
        """FUN_005ddd00 hook: notes Howl."""
        state["howl"] = 1
        return 0

    def cast(current):
        """Cast helper hook: sets the hook's place bit; with --casting, the cast's draws and its hurt."""
        place = (current.arg(0) & 0x3F) - 1   # the cast's level is its hook's place
        state["mask"] |= 1 << place
        if state["casting"]:
            if state["late"]:
                state["owed"] += place + 1
            else:
                step(place + 1)
            state["stats"][other, 6] //= 2
        return 1

    machine.hook(0x625500, value, 3)
    machine.hook(0x625480, stat, 3)
    machine.hook(0x627260, write, 4)
    machine.hook(0x56E970, put_state, 0)
    machine.hook(0x57C6C0, hit, 3)
    machine.hook(0x5A0180, lambda current: state["special"], 0)
    machine.hook(0x63EE90, lambda current: 0, 1)
    machine.hook(0x63E9F0, lambda current: 0, 2)
    machine.hook(0x5738F0, lambda current: 0, 0)
    machine.hook(0x621E40, lambda current: 0, 3)
    machine.hook(0x5DDD00, run_away, 4)
    machine.hook(0x45C4B0, lambda current: row, 0)
    machine.hook(0x5FDCA0, cast, 3)
    machine.hook(0x5FDD60, cast, 4)
    machine.hook(0x648A00, lambda current: 0x1234, 1)
    machine.hook(0x648A10, lambda current: 0x5678, 1)
    machine.w32(other, 1)
    machine.w32(record, 0x20)
    return striker, other, record, node_base, state


def hang(machine, striker, node_base, event, hooks, state, reverse):
    """Link one node per hook at the striker's +0x90, `hooks` head first (the walk's order)."""
    order = list(reversed(hooks)) if reverse else list(hooks)
    nodes = [node_base + 0x40 * index for index in range(len(order))]
    for index, (node, (stat, layer, value)) in enumerate(zip(nodes, order)):
        machine.mu.mem_write(node, bytes(0x20))
        machine.mu.mem_write(node, bytes([event]))
        key = stat << 16 | layer
        machine.w32(node + 4, 2)                                   # owner kind: an item's (not freed after the call)
        machine.w32(node + 0xC, key)
        machine.w32(node + 0x14, HANDLER[stat])
        machine.w32(node + 0x18, nodes[index - 1] if index else 0)
        machine.w32(node + 0x1C, nodes[index + 1] if index + 1 < len(nodes) else 0)
        state["values"][key] = value
    machine.w32(striker + 0x90, nodes[0] if nodes else 0)


def run_case(machine, parts, case, mutation=None, casting=False):
    """One walk of the dispatcher over the case's hooks: the outcomes and the seed after."""
    striker, other, record, node_base, state = parts
    low, event, special, striker_level, other_level, hooks = case
    state.update(values={}, stats={(striker, 12): striker_level, (other, 12): other_level, (other, 6): LIFE}, special=special,
                 casting=casting, late=mutation == "late", owed=0,
                 crush=0, wounds=0, freeze=0, howl=0, mask=0)
    machine.w32(striker + 0x20, low)
    machine.w32(striker + 0x24, HIGH)
    hang(machine, striker, node_base, 6 if mutation == "event" else event, hooks, state, mutation == "reverse")
    machine.call(DISPATCH, striker, other, record, ecx=GAME, edx=event)
    state["step"](state["owed"])
    return (machine.r32(striker + 0x20), state["crush"], state["wounds"], state["freeze"], state["howl"], state["mask"])


def cases(count, seed):
    """Random hook lists, head first: each of the five stats at most once (skill on hit once or twice, its level the
    hook's place in the list so a cast names its hook), the seed and the unit's levels random."""
    rng = random.Random(seed)
    out = []
    for _ in range(count):
        picked = rng.sample([136, 135, 134, 112], rng.randrange(0, 5))
        picked.extend([198] * rng.choice((0, 1, 1, 2)))
        rng.shuffle(picked)
        hooks = []
        for place, stat in enumerate(picked):
            value = {136: rng.randrange(1, 101), 135: rng.randrange(1, 101), 134: rng.randrange(1, 12), 112: rng.randrange(1, 128),
                     198: rng.randrange(1, 101)}[stat]
            layer = rng.randrange(1, 300) << 6 | (place + 1) if stat == 198 else 0
            hooks.append((stat, layer, value))
        out.append((rng.randrange(1 << 32), rng.choice((5, 6)), rng.choice((0, 0, 0, 4, 8)), rng.randrange(1, 100), rng.randrange(1, 100), hooks))
    return out


def evaluate(machine, mutation=None, casting=False):
    """Every case's (case, outcome) under the optional negative control."""
    parts = rig(machine)
    return [(case, run_case(machine, parts, case, mutation, casting)) for case in cases(CASES, 7)]


def line(case, result):
    """One case and its outcome as input and output columns."""
    low, event, special, striker_level, other_level, hooks = case
    triples = [(*hook,) for hook in hooks] + [(0, 0, 0)] * (6 - len(hooks))
    flat = [value for triple in triples for value in triple]
    return [signed(low), event, special, striker_level, other_level, len(hooks)] + flat, [signed(result[0]), result[1], result[2], result[3], result[4], result[5]]


def main():
    """Run the oracle's modes."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("game", "inc"), nargs="?")
    parser.add_argument("--exe", type=Path)
    parser.add_argument("--casting", action="store_true")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    machine = emu.Emu(str(exe))
    rows = evaluate(machine, casting=args.casting)
    if args.mutation_check:
        casts = evaluate(emu.Emu(str(exe)), casting=True)
        for mutation in ("reverse", "event", "late"):
            casting = mutation == "late"   # the casts' draws put after the whole walk
            mutant = evaluate(emu.Emu(str(exe)), mutation, casting)
            changed = sum(1 for (_, result), (_, base) in zip(mutant, casts if casting else rows, strict=True) if result != base)
            if not changed:
                raise SystemExit(f"mutation {mutation} not caught")
            print(f"caught: {mutation} ({changed} of {len(rows)} cases differ)")
        print("mutation check ok")
        return
    if args.mode == "inc":
        print(f"// Stock game.exe 1.14d; generated by tools/emu/item_hook_order.py inc{' --casting' if args.casting else ''} ({CASES} cases, seed 7).")
        print("// low, event, special, wearer level, other level, count, 6 x (stat, layer, value) | seed low after, crush, wounds, freeze, howl, skill casts (bit i: the hook at place i)")
    for case, result in rows:
        ins, outs = line(case, result)
        if args.mode == "game":
            print(*ins, "|", *outs)
        else:
            print("    { { %s }, { %s } }," % (", ".join(map(str, ins)), ", ".join(map(str, outs))))


if __name__ == "__main__":
    main()
