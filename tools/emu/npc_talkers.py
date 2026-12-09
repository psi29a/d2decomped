# SPDX-License-Identifier: GPL-3.0-or-later
"""An NPC's talker list as one stream of operations, the cases d2d's
rules::NpcTalkers replays (tests/test_npc_talkers.cpp).

    uv run python npc_talkers.py > cases.tmp && mv cases.tmp ../../tests/npc_talkers_cases.inc

The list is a chain of 12-byte nodes {+0 talker, +4 state, +8 next} behind a
head cell (monster.md, monster_talk.py). One chain from a fixed seed takes,
in game.exe's own code:

  0 add     FUN_00572c10 (EAX npc, EBX talker, stack game, cell, arg): the
            gates scripted per case (the six inputs below), a new node
            pushed on the head in state 0.
  1 mark    FUN_00572e60 (EDX talker, stack arg, cell): state 0 becomes 1.
  2 end     FUN_00572f20 (ECX game, EDX talker, stack npc, cell, `ret 8`):
            the talk's end (C->S 0x30, FUN_0054b9f0). The first node of
            the talker in state 1 or more is unlinked, its interaction reset
            when 0x55_4100 says it is one (input 0), and with the chain then
            empty the gamble list goes (0x53_7190); one in state 0 is
            unlinked without that. Answer: bit 0 reset, bit 1 gamble freed.
  3 remove  FUN_00572e00 (ECX game, EDX talker, stack cell, `ret 4`).
  4 count   FUN_00572da0 (ECX cell): the nodes with a non-zero talker.
  5 any     FUN_00572dc0 (ECX cell): 1 when a node has a non-zero talker.
  6 has     FUN_00572de0 (ECX cell, EDX talker).
  7 clear   FUN_00573180 (ECX game, EDX npc unit, stack callback 0, flag 0):
            every node's talker reset, the nodes released, the cell zeroed.
            Answer: the number of resets.

add's inputs: 0 the NPC's mode (+0x10; 0 and 0xc refuse), 1 the talker busy
(0x53_5060's answer; only 1 refuses), 2 the NPC talks (0x45_7490(class, 9);
0 answers 1 without adding), 3 the NPC is class 0x92 (Cain), 4 0x59_4610's
answer (Cain held: no add), 5 0x55_4d00's answer (non-zero refuses).
The callees are hooked, not claimed. Prints one
`{op, talker, {six inputs}, answer, count, hash}` line per operation, the
hash FNV-1a over each node's talker and state from the head.
"""
import random
import struct

import _monster_world as mw

ADD, MARK, END, REMOVE, COUNT, ANY, HAS, CLEAR = range(8)
CASES = 3000
SEED = 0x572F20
CAIN = 0x92


def fnv(words):
    """FNV-1a 32 over each word's four little-endian bytes."""
    value = 0x811C9DC5
    for byte in b"".join(struct.pack("<I", word & 0xFFFFFFFF) for word in words):
        value = ((value ^ byte) * 0x01000193) & 0xFFFFFFFF
    return value


def nodes(world, cell):
    """(talker, state) of each node from the head."""
    out = []
    node = world.m.r32(cell)
    while node and len(out) < 64:
        talker, state, nxt = world.read_words(node, 3)
        out.append((talker, state))
        node = nxt
    return out


def hook_callees(world, calls):
    """Every callee of the eight functions, scripted from world.script; `calls` counts the claimed ones."""
    script = world.script

    def count(name, ret=0):
        """A hook body that counts the call and returns `ret` (a value or a script key)."""
        def body(_current):
            calls[name] = calls.get(name, 0) + 1
            return script[ret] if isinstance(ret, str) else ret
        return body
    hooks = (
        (0x55_4D00, 0, count("frozen", "frozen")), (0x53_5060, 0, count("busy", "busy")),
        (0x45_7490, 0, count("kind", "kind")), (0x59_4610, 0, count("held", "held")),
        (0x55_31C0, 1, count("unit-of", 0x1111)), (0x53_87C0, 0, count("begin", 0x2222)),
        (0x57_6770, 2, count("attach")), (0x55_4120, 3, count("notice")), (0x66_1240, 1, count("scratch", 0x3333)),
        (0x54_3D10, 2, count("pair")), (0x66_1480, 2, count("encode")), (0x66_12A0, 1, count("scratch-end")),
        (0x54_4520, 0, count("register")), (0x54_3520, 0, count("owner", 0x4444)), (0x53_C8D0, 0, count("msg")),
        (0x53_D670, 4, count("announce")), (0x57_8E70, 1, count("marked")), (0x54_3D50, 1, count("closed")),
        (0x55_4190, 1, count("reset")), (0x53_7190, 1, count("gambles")), (0x45_1F50, 0, count("id", 0x777)),
        (0x53_D6D0, 3, count("tell")))
    for address, nstack, body in hooks:
        world.m.hook(address, body, nstack)

    def query(current):
        """0x55_4100 (talker, &kind, &id): kind 1 when the talker's interaction is with an NPC."""
        calls["query"] = calls.get("query", 0) + 1
        current.w32(current.arg(1), script["interacting"])
        current.w32(current.arg(2), 0x777)
        return 1
    world.m.hook(0x55_4100, query, 3)


def main():
    """Run the stream and print the cases."""
    world = mw.World()
    machine = world.m
    calls = {}
    hook_callees(world, calls)
    game = machine.alloc(0x40)
    machine.w32(game + 0x1C, 0x5000)
    cell = machine.alloc(4)
    npc = machine.alloc(0x40)
    data = machine.alloc(0x80)
    machine.w32(data + 0x30, cell)
    rng = random.Random(SEED)
    print("// tools/emu/npc_talkers.py: {op (0 add, 1 mark, 2 end, 3 remove, 4 count, 5 any, 6 has, 7 clear), "
          "talker, {inputs}, answer, count, FNV-1a of (talker, state) from the head}")
    for _ in range(CASES):
        roll = rng.random()
        op = (ADD if roll < 0.30 else MARK if roll < 0.48 else END if roll < 0.70 else REMOVE if roll < 0.75
              else COUNT if roll < 0.81 else ANY if roll < 0.86 else HAS if roll < 0.96 else CLEAR)
        talker = rng.randrange(1, 9)
        listed = [node_talker for node_talker, _ in nodes(world, cell)]
        if op in (MARK, END, REMOVE, HAS) and listed and rng.random() < 0.75:
            talker = rng.choice(listed)   # mostly one in the chain, so ends empty it often
        inputs = [0] * 6
        calls.clear()
        if op == ADD:
            inputs = [rng.choice((1, 1, 1, 2, 3, 0, 0xC, 0xD)), rng.choice((0, 0, 0, 0, 1, 2)), rng.choice((1, 1, 1, 1, 0, 7)),
                      int(rng.random() < 0.15), rng.choice((0, 0, 1)), int(rng.random() < 0.05)]
            world.script.update(busy=inputs[1], kind=inputs[2], held=inputs[4], frozen=inputs[5])
            world.put_words(npc, [1, CAIN if inputs[3] else 0x9A, 0, 0x777, inputs[0], data])
            answer = world.run(0x572C10, game, cell, 0, regs={"eax": npc, "ebx": talker}, nstack=3)
        elif op == MARK:
            world.run(0x572E60, 0, cell, edx=talker, nstack=2)
            answer = calls.get("marked", 0)
        elif op == END:
            inputs[0] = rng.choice((1, 1, 1, 0))
            world.script["interacting"] = inputs[0]
            world.run(0x572F20, npc, cell, ecx=game, edx=talker, nstack=2)
            answer = calls.get("reset", 0) | calls.get("gambles", 0) << 1
        elif op == REMOVE:
            world.run(0x572E00, cell, ecx=game, edx=talker, nstack=1)
            answer = 0
        elif op == COUNT:
            answer = world.run(0x572DA0, ecx=cell, nstack=0)
        elif op == ANY:
            answer = world.run(0x572DC0, ecx=cell, nstack=0)
        elif op == HAS:
            answer = world.run(0x572DE0, ecx=cell, edx=talker, nstack=0)
        else:
            world.put_words(npc, [1, 0x9A, 0, 0x777, 1, data])
            world.run(0x573180, 0, 0, ecx=game, edx=npc, nstack=2)
            answer = calls.get("reset", 0)
        chain = nodes(world, cell)
        if len(chain) > 8 or any(state not in (0, 1) for _, state in chain):
            raise SystemExit(f"npc_talkers: chain {chain}")
        hashed = fnv([word for pair in chain for word in pair])
        print(f"{{{op}, {talker}, {{{', '.join(str(v) for v in inputs)}}}, {answer & 0xFFFFFFFF}, {len(chain)}, {hashed:#010x}u}},")


if __name__ == "__main__":
    main()
