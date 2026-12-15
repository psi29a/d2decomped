# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00540ee0 (owner_event_list_drop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python owner_event_list_drop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00540ee0

FUN_00540ee0 takes the game in ECX and the list owner in EDX, with no stack
argument and a bare `ret`. It reads the owner's list head through
`FUN_00553980` (the `[owner + 0xdc]` getter, combat.md:1334) and walks it:
each node hands its `+0x24` link to EBX first, then `FUN_00540cd0` drops the
node through the game's event block at `[game + 0xb8]`, then the node's `+0x8`
owner word is zeroed and the walk moves on. The owner's `+0xdc` is cleared
through `FUN_00553970` at the end, whether the list had nodes or not.

The node fields come from the builder `FUN_00540df0`, which stores the owner
at `+0x8`, the next node at `+0x24` and the previous at `+0x28`. The drop
runs before the `+0x8` store, so the node is written after it was handed to
the drop, and the `+0x24` link is read before that call. The three helpers
touch live event lists, so this oracle hooks them: the drop records the node
and the owner word it finds there, the setter stores what it is given. The
comparison covers EAX, the three call logs, the `+0x8` word of each node
afterwards, the two links, and the owner's `+0xdc`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x540EE0
GET = 0x553980                # fastcall: [ECX + 0xdc] or 0
DROP = 0x540CD0               # fastcall: the node in ESI, the game in EDI
SET = 0x553970                # fastcall: [ECX + 0xdc] = EDX unless ECX is null

GAME_SIZE = 0xC0              # the game block; the drop reads +0xb8 of it
OWNER_SIZE = 0xE0             # the owner block; +0xdc holds the list head
NODE_SIZE = 0x30
OWNER_LIST_OFF = 0xDC
NODE_OWNER_OFF = 0x8          # the owner word the body zeroes after the drop
NODE_NEXT_OFF = 0x24          # the link the body reads before the drop
NODE_PREV_OFF = 0x28
NODE_FILL = 0x6B
OWNER_FILL = 0x4E
MASK32 = 0xFFFFFFFF
LIMIT = 800


def wrap32(value):
    return value & MASK32


class Rig:
    """Hooks the getter, the drop and the setter."""

    def __init__(self, machine, case):
        self.log = []
        self.head = case["head_addr"]
        self.set_answer = case["set_answer"]
        machine.hook(GET, self.on_get, 0)
        machine.hook(DROP, self.on_drop, 0)
        machine.hook(SET, self.on_set, 0)

    def on_get(self, e):
        self.log.append(("get", wrap32(e.mu.reg_read(UC_X86_REG_ECX))))
        return self.head

    def on_drop(self, e):
        node = wrap32(e.mu.reg_read(UC_X86_REG_ESI))
        self.log.append(("drop", node, wrap32(e.r32(node + NODE_OWNER_OFF))))
        return 0

    def on_set(self, e):
        owner = wrap32(e.mu.reg_read(UC_X86_REG_ECX))
        value = wrap32(e.mu.reg_read(UC_X86_REG_EDX))
        self.log.append(("set", owner, value))
        if owner:
            e.w32(owner + OWNER_LIST_OFF, value)     # what FUN_00553970 does
        return self.set_answer


def scenario(machine, case):
    """Script the game block, the owner block and the node chain."""
    game = machine.alloc(GAME_SIZE)
    machine.mu.mem_write(game, bytes([NODE_FILL]) * GAME_SIZE)
    owner = machine.alloc(OWNER_SIZE)
    machine.mu.mem_write(owner, bytes([OWNER_FILL]) * OWNER_SIZE)
    case["game"] = game
    case["owner"] = owner
    case["owner_arg"] = 0 if case.get("null_owner") else owner
    nodes = []
    for _index, node in enumerate(case["owners"]):
        at = machine.alloc(NODE_SIZE)
        machine.mu.mem_write(at, bytes([NODE_FILL]) * NODE_SIZE)
        machine.w32(at + NODE_OWNER_OFF, node)
        machine.w32(at + NODE_NEXT_OFF, 0)           # filled once the addresses are known
        machine.w32(at + NODE_PREV_OFF, 0)
        nodes.append({"addr": at, "owner": node})
    for index, node in enumerate(nodes):
        machine.w32(node["addr"] + NODE_NEXT_OFF,
                    nodes[index + 1]["addr"] if index + 1 < len(nodes) else 0)
    for node in nodes:
        node["image"] = machine.read(node["addr"], NODE_SIZE)
    head = nodes[0]["addr"] if nodes else 0
    machine.w32(owner + OWNER_LIST_OFF, head)
    case["nodes"] = nodes
    case["head_addr"] = head


def predict(case):
    """What must happen, from inputs only: (eax, calls)."""
    log = [("get", case["owner"])]
    for node in case["nodes"]:
        log.append(("drop", node["addr"], node["owner"]))
    log.append(("set", case["owner"], 0))
    return (case["set_answer"], log)


def mutated_predict(name, case):
    """What a bent model would expect; each bend must diverge somewhere."""
    if name == "getter_on_game":
        return (case["set_answer"], [("get", case["game"])]
                + [("drop", node["addr"], 0) for node in case["nodes"]]
                + [("set", case["owner"], 0)])
    nodes = case["nodes"]
    if name == "walk_stops_after_first":
        nodes = nodes[:1]
    elif name == "next_offset_is_28":               # the previous word reads as the link
        nodes = nodes[:1]
    log = [("get", case["owner"])]
    for node in nodes:
        owner = 0 if name == "clear_before_drop" else node["owner"]
        log.append(("drop", node["addr"], owner))
    if not (name == "setter_skipped_when_empty" and not nodes):
        value = case["head_addr"] if name == "setter_takes_list" else 0
        log.append(("set", case["owner"], value))
    return (case["set_answer"], log)


MUTATIONS = {
    "getter_on_game": "the head is read from the game instead of the owner",
    "next_offset_is_28": "the walk follows the +0x28 previous word",
    "walk_stops_after_first": "the walk ends after the first node",
    "clear_before_drop": "the owner word is zeroed before the drop runs",
    "setter_takes_list": "the head is stored back instead of zero",
    "setter_skipped_when_empty": "an empty list skips the store",
}


def make_case(rng):
    count = rng.randrange(0, 6)
    return {"owners": [rng.randrange(1, 1 << 16) for _ in range(count)],
            "set_answer": rng.randrange(1, 1 << 16)}


FIXED_CASES = [
    {"owners": [0xAAAA0001, 0xAAAA0002, 0xAAAA0003], "set_answer": 0x77},
    {"owners": [0x1234], "set_answer": 0x31},
    {"owners": [], "set_answer": 0x9A},                        # an empty list
    {"owners": [0x77, 0], "set_answer": 0x5C},                 # the second node already clear
    {"owners": [0x11, 0x22, 0x33, 0x44, 0x55], "set_answer": 0x6D},
    {"owners": [0xAB], "set_answer": 0x1F, "null_owner": True},
]


def describe(outcome):
    eax, log = outcome
    return f"eax {eax:#010x}, calls {log}"


def expected_nodes(case):
    """The node images after the call: the owner word zeroed, the links intact."""
    images = []
    for node in case["nodes"]:
        data = bytearray(node["image"])
        if case["head_addr"]:                # an empty head means no node is visited
            data[NODE_OWNER_OFF:NODE_OWNER_OFF + 4] = (0).to_bytes(4, "little")
        images.append((node["addr"], bytes(data)))
    return images


def compare(machine, case, want, got):
    diffs = []
    if got != want:
        diffs.append(f"the run gave {describe(got)}, the model says {describe(want)}")
    for base, image in expected_nodes(case):
        after = machine.read(base, NODE_SIZE)
        if after != image:
            spot = next(i for i, (a, b) in enumerate(zip(after, image, strict=True)) if a != b)
            diffs.append(f"the node at {base:#010x} differs at +{spot:#x}: "
                         f"{after[spot]:#02x} want {image[spot]:#02x}")
    after_head = machine.r32(case["owner"] + OWNER_LIST_OFF)
    want_head = 0 if case["owner_arg"] else case["head_before"]
    if after_head != want_head:
        diffs.append(f"the owner's +0xdc is {after_head:#010x}, want {want_head:#010x}")
    return diffs


def run(machine, case, rig):
    """One call; the observables are (eax, calls)."""
    owner = case["owner_arg"]
    value = machine.call(FUNC, ecx=case["game"], edx=owner, limit=LIMIT)
    return (wrap32(value), list(rig.log))


def check_case(machine, case):
    scenario(machine, case)
    case["owner_arg"] = 0 if case.get("null_owner") else case["owner"]
    case["head_before"] = machine.r32(case["owner"] + OWNER_LIST_OFF)
    if case.get("null_owner"):
        case["head_addr"] = 0
        for node in case["nodes"]:
            machine.w32(node["addr"] + NODE_NEXT_OFF, 0)
        for node in case["nodes"]:
            node["image"] = machine.read(node["addr"], NODE_SIZE)
    want = predict(case)
    rig = Rig(machine, case)
    if case.get("null_owner"):
        want = (case["set_answer"], [("get", 0), ("set", 0, 0)])
    diffs = compare(machine, case, want, run(machine, case, rig))
    if diffs:
        raise SystemExit(f"case FAIL: {'; '.join(diffs)}")


def mutated_check(machine, name, case):
    """One bent-expectation run against the real function; None when it matches."""
    scenario(machine, case)
    bent = mutated_predict(name, case)
    rig = Rig(machine, case)
    got = run(machine, case, rig)
    if got == bent:
        return None
    return f"the real run gave {describe(got)}, the bent model says {describe(bent)}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261215)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    cases = list(FIXED_CASES)
    while len(cases) < args.count:
        cases.append(make_case(rng))

    for index, case in enumerate(cases):
        try:
            check_case(machine, case)
        except SystemExit as stop:
            raise SystemExit(f"case {index}: {stop}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} owner_event_list_drop")

    if not args.mutation_check:
        return

    uncaught = []
    for name, reason in MUTATIONS.items():
        caught_at = None
        for index, case in enumerate(FIXED_CASES):
            problem = mutated_check(machine, name, case)
            if problem is not None:
                caught_at = f"fixed case {index} ({reason}): {problem}"
                break
        if caught_at is None:
            uncaught.append(name)
            print(f"NOT caught {name}: {reason}")
        else:
            print(f"caught {name}: {caught_at}")

    if uncaught:
        raise SystemExit("mutations not caught: " + ", ".join(uncaught))


if __name__ == "__main__":
    main()