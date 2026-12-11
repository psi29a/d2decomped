# SPDX-License-Identifier: GPL-3.0-or-later
"""SRC/FindTiles.cpp's tile hash destructor: FUN_0060ce00.

Run: cd tools/emu && .venv/bin/python tile_hash_free.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ce00

`FUN_0060ce00` (149 bytes, 0x60ce00..0x60ce94) empties the 0x80-bucket tile
hash `FUN_0060cdb0` builds and frees the table itself.  ECX is the table, no
stack word, no answer.

    0060ce20  MOV EDI,[ECX + ESI*4]        ; one bucket
    0060ce27  MOV ECX,[EDI + 0xc]          ; its chain, next at +4
    0060ce31  MOV ESI,[ECX + 4] / CALL 0x40b3c0   ; each chain node, line 0x4c
    0060ce2c  MOV EBX,[EDI + 0x10]         ; the sibling, read before the frees
    0060ce54  MOV ECX,EDI / CALL 0x40b3c0  ; the node itself, line 0x50
    0060ce56  MOV [EDI + 0xc],0            ; a write into the freed node
    0060ce6b  MOV [ECX + ESI*4],0          ; the bucket cleared
    0060ce89  CALL 0x40b3c0                ; the table, line 0x57

The bucket loop runs all 0x80 entries whatever the table holds, and the write
after the free is into memory the allocator already took back: a port writes
nothing there.  The file string `.\\SRC\\FindTiles.cpp` (`0x6e61d4`) comes with
every allocator call.
"""
import sys

import _codec_rig as rig

FUNC = 0x60CE00
NAME = "tile_hash_free"

BUCKETS = 0x80

MUTATIONS = (
    "seventy_nine_buckets",
    "no_table_free",
    "chain_one_short",
    "chain_never_freed",
    "node_not_freed",
    "sibling_skipped",
    "chain_after_node",
    "bucket_not_cleared",
    "table_freed_first",
    "free_doubled",
)


class Model:
    """Each bucket: its chain (next at +4), then its node, then the next sibling."""

    def __init__(self):
        self.defect = None

    def run(self, case):
        return self.body(case)

    def body(self, case):
        buckets = BUCKETS - 1 if self.defect == "seventy_nine_buckets" else BUCKETS
        buckets_map = case.answers["buckets"]
        calls = []
        if self.defect == "table_freed_first":
            calls.append(("FREE", "table"))
        for index in range(buckets):
            for seen, (name, chain) in enumerate(buckets_map.get(index, [])):
                if self.defect == "sibling_skipped" and seen:
                    break
                freed = chain[:-1] if self.defect == "chain_one_short" else chain
                if self.defect != "chain_never_freed":
                    for link in freed:
                        calls.append(("FREE", link))
                if self.defect == "chain_after_node":
                    calls.append(("FREE", name))
                    for link in freed:
                        calls.append(("FREE", link))
                    continue
                if self.defect != "node_not_freed":
                    calls.append(("FREE", name))
        if self.defect != "no_table_free":
            calls.append(("FREE", "table"))
        if self.defect == "free_doubled":
            calls.append(("FREE", "table"))
        cleared = 0 if self.defect == "bucket_not_cleared" else 1
        return rig.Run(0, desc=(BUCKETS, cleared), calls=tuple(calls))


def shapes():
    """Bucket maps: empty, one node, a chain, a sibling, both, and a full table."""
    return [
        ("an empty table", {}),
        ("one node in bucket 0", {0: [("node0", [])]}),
        ("one node in the last bucket", {0x7F: [("node127", [])]}),
        ("a chain of two", {0x10: [("node10", ["chain0", "chain1"])]}),
        ("two siblings", {0x20: [("node20", []), ("second20", [])]}),
        ("a chain and a sibling", {0x30: [("node30", ["chain30"]), ("second30", [])]}),
        ("three buckets", {0: [("node0", [])], 0x40: [("node64", ["chain64"])], 0x7F: [("node127", [])]}),
        ("every bucket", {index: [(f"node{index}", [f"chain{index}"] if index % 3 == 0 else [])]
                          for index in range(BUCKETS)}),
    ]


def cases(count):
    shapes_ = shapes()
    out = []
    for index in range(max(count, len(shapes_))):
        label, buckets = shapes_[index % len(shapes_)]
        out.append(rig.Case(label=label, answers={"BLOCKS": 1, "buckets": buckets}))
    return out


def setup(world, case):
    """The table in the first block and every node the buckets name after it."""
    table = world.blocks[0]
    e = world.e
    e.mu.mem_write(table, bytes(BUCKETS * 4))
    labels = {table: "table"}
    cursor = table + 0x400

    def place(name, chain):
        nonlocal cursor
        address = cursor
        cursor += 0x20
        labels[address] = name
        chain_addresses = []
        for link in chain:
            chain_addresses.append(cursor)
            labels[cursor] = link
            cursor += 0x20
        e.mu.mem_write(address + 0xC, rig.dword(chain_addresses[0] if chain_addresses else 0))
        e.mu.mem_write(address + 0x10, rig.dword(0))
        for index, chain_address in enumerate(chain_addresses):
            following = chain_addresses[index + 1] if index + 1 < len(chain_addresses) else 0
            e.mu.mem_write(chain_address + 4, rig.dword(following))
        return address

    for bucket_index, nodes in case.answers["buckets"].items():
        head, previous = 0, 0
        for name, chain in nodes:
            address = place(name, chain)
            if not head:
                head = address
            else:
                e.mu.mem_write(previous + 0x10, rig.dword(address))
            previous = address
        if head:
            e.mu.mem_write(table + bucket_index * 4, rig.dword(head))
    case.blocks = []
    return labels


def real_run(world, func, case, context):
    """Run game.exe's destructor and read the frees back by name."""
    labels = context
    table = world.blocks[0]
    world.e.call(func, ecx=table)
    cleared = 1 if not any(rig.r32(world.e.read(table, BUCKETS * 4), index * 4) for index in range(BUCKETS)) else 0
    return rig.Run(0, desc=(BUCKETS, cleared), calls=rig.call_names(world.calls, labels))


if __name__ == "__main__":
    sys.exit(rig.cli(FUNC, NAME, Model, cases, MUTATIONS, real_run, setup))
