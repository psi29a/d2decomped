# SPDX-License-Identifier: GPL-3.0-or-later
"""A player's scroll and tome counts, as the oracle (rules/items/tome_count.hpp).

    uv run python tome_count.py game [--exe game.exe]   # each case line + game.exe's answer
    uv run python tome_count.py inc [--exe game.exe] > ../../tests/tome_count_cases.inc

Six functions run for real, each on 400 generated cases (seed 1), their
callees hooked: the skill lookup (0x55bff0), stat 0x46 (0x625480), the
type test (0x629bb0), the player's skill entry (0x6439b0) and its count
(0x6450f0 / 0x645120), the hands (0x620190 / 0x6201d0 / 0x5701b0), the
client lookup and send (0x5531c0, 0x53c520), the affix slots (0x627ec0,
0x627f80, 0x627f20) and the inventory's walk (0x63b2c0, 0x63dfa0,
0x63dfd0, 0x628250, with the item's mode at +0x10 in memory).

A row is `function, inputs[16], outputs[4]`:
  0 FUN_0055c110: skill (-1 none), quantity, book, add, entry, count, left,
    right -> result, count, left cleared, right cleared
  1 FUN_0055c070: skill, entry, count, delta -> count, sent
  2 FUN_0055f9c0: skill, count -> count, sent
  3 FUN_0055e0d0: count, right -> count, right cleared
  4 FUN_0055f5d0: the stack item's 3 prefixes, 3 suffixes, automagic, then
    EDI's -> result
  5 FUN_0055fa40: n, 6 modes, 6 pages -> items zeroed (FUN_0055f9c0),
    items added (FUN_0055c110), as bit masks by list place
A removal with no entry (fatal 0x230), FUN_0055f9c0 or FUN_0055e0d0 with
none (FUN_00645120 / fatal 0xfc4 on a null entry) and the learn path's
stat 5 (0x55c176) aren't run.
"""
import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EDX

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CASES = 400


def rig(machine):
    player, item, other, node, client = (machine.alloc(0x100) for _ in range(5))
    machine.view("unit", player).type = 0
    machine.view("unit", player).id = 0x87654321
    state = {}

    def count_of(current):
        return state["count"] & 0xFFFFFFFF

    def set_count(current):
        state["count"] = current.arg(1)
        state["set"] = True
        return 0

    def lookup(current):
        state["lookups"] += 1
        return node if state["entry"] or state["lookups"] > 1 else 0

    def hand(current, side):
        return node if state[side] else 0

    def clear(current):
        state["cleared"].add(current.mu.reg_read(UC_X86_REG_EDX))
        return 0

    def send(current):
        state["sent"] = True
        return 0

    machine.hook(0x55BFF0, lambda current: state["skill"] & 0xFFFFFFFF, 0)
    machine.hook(0x625480, lambda current: state["quantity"] & 0xFFFFFFFF, 3)
    machine.hook(0x629BB0, lambda current: state["book"], 2)
    machine.hook(0x6439B0, lookup, 1)
    machine.hook(0x6272B0, lambda current: 0, 4)
    machine.hook(0x570080, lambda current: 0, 0)
    machine.hook(0x6450F0, count_of, 1)
    machine.hook(0x645120, set_count, 2)
    machine.hook(0x5531C0, lambda current: client, 1)
    machine.hook(0x53C520, send, 3)
    machine.hook(0x620190, lambda current: hand(current, "left"), 1)
    machine.hook(0x6201D0, lambda current: hand(current, "right"), 1)
    machine.hook(0x5701B0, clear, 2)
    machine.hook(0x627EC0, lambda current: state["words"][current.arg(0) == other][current.arg(1)], 2)
    machine.hook(0x627F80, lambda current: state["words"][current.arg(0) == other][3 + current.arg(1)], 2)
    machine.hook(0x627F20, lambda current: state["words"][current.arg(0) == other][6], 1)
    return player, item, other, state


def signed(value):
    return value - (1 << 32) if value >> 31 else value


def reset(state, **values):
    state.update(skill=-1, quantity=0, book=0, entry=1, count=0, left=0, right=0, lookups=0,
                 cleared=set(), set=False, sent=False, words=([0] * 7, [0] * 7))
    state.update(values)


def run(machine):
    player, item, other, state = rig(machine)
    rng = random.Random(1)
    for _ in range(CASES):   # FUN_0055c110
        skill = rng.choice((-1, rng.randrange(0, 400)))
        quantity, book, add = rng.choice((0, 0, rng.randrange(1, 40))), rng.randrange(2), rng.randrange(2)
        entry = 1 if not add else rng.randrange(2)
        count, left, right = rng.choice((0, rng.randrange(0, 60))), rng.randrange(2), rng.randrange(2)
        reset(state, skill=skill, quantity=quantity, book=book, entry=entry, count=count, left=left, right=right)
        result = machine.call(0x55C110, add, regs={"eax": item, "edi": player}, limit=2000)
        yield 0, (skill, quantity, book, add, entry, count, left, right), (result, signed(state["count"]), int(1 in state["cleared"]), int(0 in state["cleared"]))
    for _ in range(CASES):   # FUN_0055c070
        skill, entry = rng.choice((-1, rng.randrange(0, 400))), rng.randrange(2)
        count, delta = rng.randrange(0, 60), rng.randrange(-60, 60)
        reset(state, skill=skill, entry=entry, count=count)
        machine.call(0x55C070, delta & 0xFFFFFFFF, regs={"eax": item, "edi": player}, limit=2000)
        yield 1, (skill, entry, count, delta), (signed(state["count"]), int(state["sent"]))
    for _ in range(CASES):   # FUN_0055f9c0
        skill, count = rng.choice((-1, rng.randrange(0, 400))), rng.randrange(0, 60)
        reset(state, skill=skill, count=count)
        machine.call(0x55F9C0, ecx=player, edx=item, limit=2000)
        yield 2, (skill, count), (signed(state["count"]), int(state["sent"]))
    for _ in range(CASES):   # FUN_0055e0d0
        count, right = rng.choice((0, 1, 2, rng.randrange(0, 60))), rng.randrange(2)
        reset(state, count=count, right=right)
        machine.call(0x55E0D0, 219, regs={"edi": player}, limit=2000)
        yield 3, (count, right), (signed(state["count"]), int(0 in state["cleared"]))
    for _ in range(CASES):   # FUN_0055f5d0
        first = [rng.choice((0, rng.randrange(0, 0x7FFFFFFF))) for _ in range(7)]
        second = list(first)
        for _ in range(rng.choice((0, 0, 1, 2))):
            slot = rng.randrange(7)
            second[slot] = rng.choice((first[slot] ^ 0x10000, rng.randrange(0, 0x7FFFFFFF)))   # a high bit only: still the same
        reset(state, words=(first, second))
        result = machine.call(0x55F5D0, item, regs={"edi": other}, limit=2000)
        yield 4, (*first, *second), (result & 1,)
    inventory = machine.alloc(0x40)
    machine.w32(player + 0x60, inventory)
    units = [machine.alloc(0x40) for _ in range(6)]
    walk = {}
    zeroed, added = [], []
    machine.hook(0x63B2C0, lambda current: walk["first"], 1)
    machine.hook(0x63DFA0, lambda current: walk["next"].get(current.arg(0), 0), 1)
    machine.hook(0x63DFD0, lambda current: current.arg(0), 1)
    machine.hook(0x628250, lambda current: walk["page"][current.arg(0)], 1)
    machine.hook(0x55F9C0, lambda current: zeroed.append(units.index(current.mu.reg_read(UC_X86_REG_EDX))) or 0, 0)
    machine.hook(0x55C110, lambda current: added.append(units.index(current.mu.reg_read(UC_X86_REG_EAX))) or 0, 1)
    for _ in range(CASES):   # FUN_0055fa40
        count = rng.randrange(0, 7)
        modes = [rng.choice((0, 0, 0, 1, 2)) for _ in range(6)]
        pages = [rng.choice((0, 0, 3, 4)) if modes[place] == 0 else 0xFF for place in range(6)]
        for place, unit in enumerate(units):
            machine.w32(unit + 0x10, modes[place])
        walk.update(first=units[0] if count else 0, next={units[place]: units[place + 1] for place in range(count - 1)},
                    page={units[place]: pages[place] for place in range(6)})
        zeroed.clear()
        added.clear()
        machine.call(0x55FA40, ecx=0x1000, edx=player, limit=20000)
        yield 5, (count, *modes, *pages), (sum(1 << place for place in zeroed), sum(1 << place for place in added))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", choices=("game", "inc"))
    parser.add_argument("--exe", type=Path)
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit("requires stock game.exe 1.14d (1.14.3.71)")
    machine = emu.Emu(str(exe))
    if args.mode == "inc":
        print(f"// Stock game.exe 1.14d; generated by tools/emu/tome_count.py inc ({CASES} cases a function, seed 1).")
        print("// function, inputs[16], outputs[4] (tools/emu/tome_count.py has each function's columns).")
    for fn, inputs, outputs in run(machine):
        ins = list(inputs) + [0] * (16 - len(inputs))
        outs = list(outputs) + [0] * (4 - len(outputs))
        if args.mode == "game":
            print(fn, *inputs, "|", *outputs)
        else:
            print("    { %d, { %s }, { %s } }," % (fn, ", ".join(map(str, ins)), ", ".join(map(str, outs))))


if __name__ == "__main__":
    main()
