# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005be180 (inventory_item_key_match) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inventory_item_key_match.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005be180

FUN_005be180 takes a unit-like object in EAX and answers 1 when its list at
+0x60 carries the value in EDI, else 0. The real helpers do all the walking
(FUN_0063b2c0 accepts an inventory record — magic 0x1020304 at +0, head pointer
at +0xc; FUN_0063dfd0 gives a node its own address only when its marker at +0 is
4; FUN_0063dfa0 follows each item's data pointer at +0x14 through +0x64, with 0
and -0x5c as stop values), so the oracle scripts that memory and lets game.exe
run itself. The only caller, FUN_005be230, gates d2d_item_identify_notify on the
answer (SkillItem.cpp region; items.md documents the same inventory walk). One
quirk falls out of FUN_0063dfd0: with EDI == 0 a marker that is not 4 yields key
0 and matches. The function writes nothing to game memory.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x5BE180

MAGIC = 0x1020304        # inventory record magic (items.md)
MARKER = 4               # node type marker at +0 that FUN_0063dfd0 requires
NODE_SIZE = 0x18         # marker at +0, data pointer at +0x14
DATA_SIZE = 0x68         # next item pointer lives at data + 0x64; data[0] is a canary word
STOP_MINUS_5C = -0x5C    # the second stop value FUN_0063dfa0 honours


class CaseFailure(Exception):
    pass


def write_word(machine, addr, value):
    machine.mu.mem_write(addr, (value & 0xFFFFFFFF).to_bytes(4, "little"))


def build_world(machine, spec):
    """Script the unit at +0x60, its inventory record and the node chain.

    A node descriptor is {"marker": int, "data": None|0|"minus5c",
    "next": index or None, "alt_next": index written at data+0 (a mutant reads
    that word instead of +0x64). Returns the addresses keyed by descriptor index
    and the unit object."""
    unit = machine.alloc(0x68)
    addrs = {}

    if spec.get("inv_null"):
        write_word(machine, unit + 0x60, 0)
        return addrs, unit

    inv = machine.alloc(NODE_SIZE + 4)          # magic at +0, head at +0xc
    addrs["inv"] = inv
    if spec.get("magic_ok", True):
        write_word(machine, inv, MAGIC)
    else:
        write_word(machine, inv, 0x12345678)    # wrong magic; the head slot below must be ignored

    for index, desc in enumerate(spec["nodes"]):   # allocate every node before any wiring:
        node = machine.alloc(NODE_SIZE)            # the next pointers reference forward
        addrs[index] = node
        write_word(machine, node, desc["marker"])

    for index, desc in enumerate(spec["nodes"]):
        if desc["data"] == "minus5c":
            write_word(machine, addrs[index] + 0x14, STOP_MINUS_5C & 0xFFFFFFFF)
        elif desc["data"] in ("zero", None):
            write_word(machine, addrs[index] + 0x14, 0)   # a null data pointer stops FUN_0063dfa0 itself
        else:  # "ok": chain through this item's data object
            data = machine.alloc(DATA_SIZE)
            addrs[f"d{index}"] = data
            write_word(machine, addrs[index] + 0x14, data)
            nxt = desc["next"]
            write_word(machine, data + 0x64, addrs[nxt] if nxt is not None else 0)
            alt = desc.get("alt_next")
            write_word(machine, data, addrs[alt] if alt is not None else 0)

    head = addrs[0] if spec["nodes"] else 0
    write_word(machine, inv + 0xc, head)
    write_word(machine, unit + 0x60, inv)
    return addrs, unit


def expected(spec, edi_target, walk_alt=False, skip_magic=False, key_always_ptr=False):
    """The answer from the disassembly, walked symbolically over descriptors.

    edi_target is ("node", i) when EDI must equal node i's address, ("zero",)
    for EDI == 0, or an unrelated integer. The three switches bend one rule each
    for the mutants."""
    if spec.get("inv_null"):
        return 0
    chain = spec["nodes"]
    if not chain:
        return 0                                   # empty inventory: head written null -> walk ends at once
    if not skip_magic and not spec.get("magic_ok", True):
        return 0                                   # FUN_0063b2c0 refuses the record before reading the head

    current = 0
    while True:
        desc = chain[current]
        key_is_ptr = desc["marker"] == MARKER or key_always_ptr
        match = (key_is_ptr and edi_target[0] == "node" and edi_target[1] == current) or \
                (not key_is_ptr and edi_target == ("zero",))
        if match:
            return 1
        if desc["marker"] != MARKER:
            return 0                               # FUN_0063dfa0 requires the marker before any data read
        if desc["data"] in (None, "zero", "minus5c"):
            return 0                               # null or -0x5c data pointer ends the walk
        nxt = desc.get("alt_next") if walk_alt else desc["next"]
        if nxt is None:
            return 0                               # the chain's last link reads as null
        current = nxt


def resolve_edi(addrs, target):
    """The EDI value a target spec asks for: a node's address, zero, or its payload."""
    return addrs[target[1]] if target[0] == "node" else (0 if target[0] == "zero" else target[1])


def check_case(machine, spec):
    """Run the real function and compare EAX plus an unchanged-inventory canary."""
    addrs, unit = build_world(machine, spec)
    target = spec["target"]
    edi = resolve_edi(addrs, target)

    before_inv = machine.read(addrs["inv"], NODE_SIZE + 4) if "inv" in addrs else b""
    got = machine.call(ADDR, regs={"EAX": unit, "EDI": edi}, limit=10_000) & 0xFFFFFFFF
    want = expected(spec, target)

    diffs = []
    if got not in (0, 1):
        diffs.append(f"eax {got:#x}, model says one of 0/1")
    elif got != want:
        diffs.append(f"eax {got:#x}, model says {want}")
    if before_inv and machine.read(addrs["inv"], NODE_SIZE + 4) != before_inv:
        diffs.append("the inventory record was written by the call")
    if diffs:
        raise CaseFailure("; ".join(diffs))


def make_spec(rng):
    """A random scenario over both sides of every guard."""
    count = rng.randrange(0, 4)
    nodes = []
    for i in range(count):
        marker = MARKER if rng.random() < 0.7 else rng.choice((0, 1, 5))
        desc = {"marker": marker, "data": None, "next": None}
        if marker == MARKER and i + 1 < count:
            desc["data"] = "ok"
            desc["next"] = i + 1
            if rng.random() < 0.3:
                desc["alt_next"] = None if rng.random() < 0.5 else 0
        elif marker == MARKER and rng.random() < 0.4:
            desc["data"] = rng.choice(("zero", "minus5c"))
        nodes.append(desc)

    inv_null = rng.random() < 0.1
    magic_ok = rng.random() < 0.85
    target = ("node", rng.randrange(count)) if count and not inv_null and rng.random() < 0.6 else \
        (("zero",) if rng.random() < 0.3 else ("other", 0x12345678 + rng.randrange(1 << 16)))
    return {"inv_null": inv_null, "magic_ok": magic_ok, "nodes": nodes, "target": target}


# Fixed scenarios: both sides of each guard plus the marker/zero quirk and a mid-chain stop.
FIXED_CASES = [
    {"inv_null": True, "nodes": [], "target": ("zero",)},                          # unit +0x60 null -> 0
    {"inv_null": False, "magic_ok": False,                                        # wrong magic: head ignored...
     "nodes": [{"marker": MARKER, "data": None, "next": None}], "target": ("node", 0)},   # ...though a match sits there
    {"inv_null": False, "nodes": [], "target": ("other", 0x12345678)},                       # valid empty inventory -> 0
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": None, "next": None}],
     "target": ("node", 0)},                                                      # single node, match -> 1
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "ok", "next": 1},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("node", 1)},                                                      # two nodes, match on the second -> 1
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "ok", "next": 1},
                                  {"marker": MARKER, "data": "ok", "next": 2},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("node", 2)},                                                      # three nodes, match on the last -> 1
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "ok", "next": 1},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("other", 0x12345678)},                                                       # chain walked through to the end -> 0
    {"inv_null": False, "nodes": [{"marker": 9, "data": None, "next": None}],
     "target": ("zero",)},                                                        # quirk: marker != 4 gives key 0 and EDI is 0 -> 1
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": None, "next": None}],
     "target": ("zero",)},                                                        # marker-4 node with EDI 0: no match -> 0
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "zero", "next": None},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("other", 0x12345678)},                                                       # null data mid-chain stops the walk -> 0
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "minus5c", "next": None},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("other", 0x12345678)},                                                       # the -0x5c stop value: clean 0, no fault
    {"inv_null": False, "nodes": [{"marker": MARKER, "data": "ok", "next": 1, "alt_next": None},
                                  {"marker": MARKER, "data": None, "next": None}],
     "target": ("node", 1)},                                                      # data[0] empty but +0x64 chains on -> 1
]

# Model defects; each must diverge from the real code on at least one fixed case.
MUTATIONS = [
    ("magic_guard_ignored", "the record magic is not checked before using the head"),
    ("key_always_pointer", "FUN_0063dfd0's result ignores the marker check"),
    ("next_read_at_data_zero", "the walk follows data + 0 instead of data + 0x64"),
]


def mutated_check(machine, name, spec):
    """One bent-expectation run against the real function; None when it would match."""
    addrs, unit = build_world(machine, spec)
    target = spec["target"]
    edi = resolve_edi(addrs, target)
    got = machine.call(ADDR, regs={"EAX": unit, "EDI": edi}, limit=10_000) & 0xFFFFFFFF

    kwargs = {}
    if name == "magic_guard_ignored":
        kwargs["skip_magic"] = True
    elif name == "key_always_pointer":
        kwargs["key_always_ptr"] = True
    elif name == "next_read_at_data_zero":
        kwargs["walk_alt"] = True
    else:
        raise ValueError(name)
    want = expected(spec, target, **kwargs)
    return None if got == want else f"real {got:#x}, bent model says {want}"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=50)
    parser.add_argument("--seed", type=int, default=20261205)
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
        cases.append(make_spec(rng))

    for case_index, spec in enumerate(cases):
        try:
            check_case(machine, spec)
        except CaseFailure as e:
            raise SystemExit(f"case {case_index}: FAIL: {e}") from None
    print(f"{len(cases)} cases ok")

    if not args.mutation_check:
        return

    uncaught = []
    for name, _ in MUTATIONS:
        caught_at = None
        for case_index, spec in enumerate(FIXED_CASES):
            if mutated_check(machine, name, spec) is not None:
                caught_at = case_index
                break
        if caught_at is None:
            print(f"mutant {name}: NOT CAUGHT")
            uncaught.append(name)
        else:
            print(f"mutant {name}: caught by fixed case {caught_at}")
    if uncaught:
        raise SystemExit(f"uncaught mutants: {uncaught}")
    print(f"{len(MUTATIONS)} mutants caught")


if __name__ == "__main__":
    main()