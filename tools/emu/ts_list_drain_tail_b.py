# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x44f930 Storm list drain twin of game.exe 1.14d, against a model of its disassembly.

Run: cd tools/emu && .venv/bin/python ts_list_drain_tail_b.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0044F930

`FUN_0044f930` (0x44f930..0x44f971, thiscall on `ECX`, plain `RET`), measured at the disassembly; the same instruction sequence as `FUN_0044f8e0` with only its jump targets shifted:

    loop: EDX = s32([ECX+8])                    ; the sentinel's prev word
          JLE done                               ; negative or zero: the list is empty
          EAX = [ECX]                            ; the node's link offset (0xc for record lists)
          EDI = [EAX + EDX]                      ; the tail node's link.next
          ADD EAX,EDX                            ; EAX = last node + link offset = its TSLink
          JZ loop                                ; next == 0: retry
          ESI = [EAX+4]                          ; that link's prev word
          if ESI < 0: ESI = ~ESI                 ; a sentinel backlink
          else:      ESI = ESI + EAX - [EDI+4]   ; the slot pointing at this node
          [ESI] = EDI                            ; unlink: the slot takes link.next
          [EDI+4] = [EAX+4]                      ; the next word takes prev
          [EAX] = 0 / [EAX+4] = 0                ; the popped link is cleared
          JMP loop
    done: POP EDI / POP ESI / RET

The list is `{+0: link offset, +4: sentinel.next, +8: sentinel.prev}`; nodes carry their TSLink at
`node + [list+0]`, `sentinel.prev` holds the last node's raw pointer and a first link's prev is
`~sentinel`. The drain pops from the tail until `[ECX+8]` is not positive, then leaves the sentinel
self-linked with the `~sentinel` marker. Read at net-join.md line 550, which pairs it with `FUN_0044f8e0` as "the same code";
the ring layout is what the tail insert `FUN_00450420` builds
(tools/emu/sgamedata_list_new_node_a.py) and what the list setups seed. Callers `FUN_0044fad0`,
`FUN_0044fc20`, `FUN_00450760`. d2d cites no line.

## The oracle

Each case plants a header, zeroed nodes at fixed addresses inside one allocation and the ring the
tail insert would have built (one named empty case keeps `[list+8] = 0`, which also stops the loop).
The observed words are the header's three cells and every node's two link words after one call.
Named cases cover the empty, single-node and multi-node paths; random builds vary them.
`--mutation-check` plants one defect at a time in the model and requires each to be caught. Checks
game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x44F930
LINK_OFFSET_RECORD = 0xC                    # the offset FUN_004506b0 stores for record lists
NODE_SPACING = 0x20                         # planted node addresses are this far apart
MODEL_STEP_LIMIT = 64
CALL_LIMIT = 100000
NAME = "ts_list_drain_tail_b"

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


class CaseFailure(Exception):
    """A case whose header or link words are not what the model says."""


def wrap(value):
    """A dword as this body's arithmetic leaves it."""
    masked = value & 0xFFFFFFFF
    return masked - 0x100000000 if masked >= 0x80000000 else masked


def cells(link_off, nodes, sentinel):
    """The observed words: the three header cells, then each node's two link words."""
    out = [sentinel - 4, sentinel, sentinel + 4]
    for node in nodes:
        out.extend((node + link_off, node + link_off + 4))
    return out


def model(spec, claim=None):
    """The header and link words as the disassembly says."""
    mask = 0xFFFFFFFF
    link_off = spec["link_off"]
    nodes = list(spec["nodes"])
    lst = spec["sentinel"] - 4
    sentinel = spec["sentinel"]

    links = [node + link_off for node in nodes]
    words = {lst: link_off}
    for index, link_word in enumerate(links):
        nxt = links[index + 1] if index + 1 < len(links) else sentinel
        prv = ((~sentinel) & mask) if index == 0 else nodes[index - 1]
        words[link_word] = nxt
        words[link_word + 4] = prv
    words[sentinel] = links[0] if links else sentinel
    words[sentinel + 4] = 0 if spec.get("empty_zero") else (nodes[-1] if nodes else (~sentinel) & mask)

    steps = 0
    capped = False
    while True:
        off_cell = lst + (4 if claim == "walk_from_head" else 8)
        off = wrap(words.get(off_cell, 0))
        if off <= 0:
            break
        steps += 1
        if steps > MODEL_STEP_LIMIT:
            capped = True
            break
        link_word = (words.get(lst, 0) + off) & mask
        if claim == "link_offset_ignored":
            link_word = off & mask
        nxt = words.get(link_word, 0) & mask
        if nxt == 0 and claim != "link_offset_ignored":
            continue                                    # JZ loop: nothing changed
        prev_word = wrap(words.get(link_word + 4, 0))
        if prev_word < 0:
            target = (prev_word & mask) if claim == "prev_negative_not_complemented" \
                else (~prev_word) & mask
        else:
            target = (prev_word + link_word - words.get(nxt + 4, 0)) & mask
        if claim != "head_slot_not_updated" or target != lst + 4:
            words[target] = nxt
        if claim != "phase2_skipped":
            words[nxt + 4] = prev_word & mask
        if claim != "node_words_not_cleared":
            words[link_word] = 0
            words[link_word + 4] = 0
        if claim == "stop_after_one_node" and nodes:
            break

    observed = tuple(wrap(words.get(cell, 0)) for cell in cells(link_off, nodes, sentinel))
    return observed, capped


class Rig:

    def __init__(self, machine):
        self.machine = machine

    def place(self, spec):
        """Plant the header, zeroed nodes and the ring the tail insert would have built."""
        machine = self.machine
        region = machine.alloc(0x40 + 8 * NODE_SPACING)
        count = len(spec["nodes"])
        nodes = [region + 0x10 + index * NODE_SPACING for index in range(count)]
        spec["nodes"] = nodes
        link_off = spec["link_off"]
        lst = region
        sentinel = lst + 4
        spec["sentinel"] = sentinel
        machine.w32(lst, link_off)
        machine.w32(sentinel, sentinel)
        machine.w32(sentinel + 4, (~sentinel) & 0xFFFFFFFF)
        for index, node in enumerate(nodes):
            links = [n + link_off for n in nodes]
            nxt = links[index + 1] if index + 1 < count else sentinel
            prv = ((~sentinel) & 0xFFFFFFFF) if index == 0 else nodes[index - 1]
            machine.w32(node + link_off, nxt)
            machine.w32(node + link_off + 4, prv)
        if nodes:
            machine.w32(sentinel, nodes[0] + link_off)
            if not spec.get("empty_zero"):
                machine.w32(sentinel + 4, nodes[-1])
        else:
            machine.w32(sentinel + 4, 0 if spec.get("empty_zero") else (~sentinel) & 0xFFFFFFFF)

    def run(self, spec):
        """Call the drain once and read the observed cells back."""
        lst = spec["sentinel"] - 4
        self.machine.call(FUNC, ecx=lst, limit=CALL_LIMIT)
        return tuple(
            wrap(int.from_bytes(self.machine.mu.mem_read(cell, 4), "little"))
            for cell in cells(spec["link_off"], spec["nodes"], spec["sentinel"])
        )


def prepare(spec):
    """The shared fields."""
    spec.setdefault("link_off", LINK_OFFSET_RECORD)
    spec.setdefault("nodes", [])
    return spec


def build(rig, seed):
    """A random case on any path; the model and game.exe must agree on it either way."""
    rng = random.Random(seed)
    count = rng.randrange(0, 4)
    spec = prepare({
        "link_off": rng.choice((4, LINK_OFFSET_RECORD)),
        "nodes": [0] * count,                           # place() resolves the addresses
        "empty_zero": count == 0 and rng.random() < 0.5,
    })
    rig.place(spec)
    model(spec)
    return spec


NAMED_CASES = (
    ("an empty list stops at the negative marker", {"nodes": []}),
    ("an empty list with a zero head word also stops", {"nodes": [], "empty_zero": True}),
    ("one node is popped and the sentinel reseeded",
     {"link_off": LINK_OFFSET_RECORD, "nodes": [0, 0]}),
    ("two nodes pop from the tail with link offset 4",
     {"link_off": 4, "nodes": [0, 0]}),
    ("three nodes drain to the empty marker",
     {"link_off": LINK_OFFSET_RECORD, "nodes": [0, 0, 0]}),
)


CLAIMS = ("stop_after_one_node", "link_offset_ignored", "prev_negative_not_complemented",
          "node_words_not_cleared", "head_slot_not_updated", "phase2_skipped", "walk_from_head")


def verify(rig, spec):
    """One case against the model."""
    prepare(spec)
    rig.place(spec)
    wanted, _capped = model(spec, spec.get("claim"))
    got = rig.run(spec)
    if got != wanted:
        raise CaseFailure(f"the header and link words differ: got {got!r:.400}, want {wanted!r:.400}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for label, overrides in NAMED_CASES:
        try:
            verify(rig, dict(overrides))
        except CaseFailure as err:
            raise SystemExit(f"named case {label} failed: {err}") from None
        made += 1
    while made < args.count:
        try:
            verify(rig, build(rig, args.seed + made))
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            candidates = [dict(given, claim=claim) for _label, given in NAMED_CASES]
            while not caught and probe < 80:
                candidate = dict(candidates[probe % len(candidates)]) if probe < len(candidates) else \
                    build(rig, args.seed + 9000 + probe)
                candidate["claim"] = claim
                try:
                    verify(rig, candidate)
                except CaseFailure:
                    caught = True
                    break
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()