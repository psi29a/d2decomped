# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004122f0 (storm_find_next_block, SMemFindNextBlock) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python storm_find_next_block.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004122f0

`FUN_004122f0` (`0x4122f0..0x4124a6`, 439 bytes; Disasm to /tmp/bk669.txt on
2026-12-16) is the block iterator of the Storm tracked allocator, the function
whose error string is `"SMemFindNextBlock()"` at `0x6ced04` (read with pefile
the same day). `FUN_00413020` (`storm_mem_alloc`, SMemAlloc) and
`archive_mem_dump` cite it (chat-ignorelist.md, archive-mem-dump.md). It takes
four stack words (`RET 0x10`): arg0 the block hash (its low byte picks the
bucket), arg1 the stop cursor from the previous round (0 on the first), arg2
the cursor slot receiving the data pointer of the chunk it stops on, arg3 the
info struct whose word 0 must read 0x1c.

The init switch `DAT_007788d0` is checked at entry; a 0 runs `FUN_00411cd0`
(the one-time init) and a flag still 0 after it reports through `FUN_004117a0`
(`RET 8`, ESI the code 0x8510007d, the two pushed words the string and -1) and
answers 0. The preconditions AND three masks: arg0 non-zero, arg2 non-zero and
`[arg3] == 0x1c`; a miss calls `FUN_0041c340(0x57)` and answers 0. Past them
`FUN_0041d300(info + 4, 0x18)` zero-fills the struct tail, the bucket's
critical section `0x776cc0 + (arg0 & 0xff) * 0x18` is entered through the
import slot `0x6cc218`, and the bucket list head comes from
`DAT_007768b8[bucket]`. A null head zeroes the cursor slot and answers 0 after
the leave. The stop cursor derives the compare value: 0 when arg1 is 0; else
the chunk header at arg1 - 8, or the dword at arg1 - 12 when that header's
flag byte has bit 3. The walk descends the `[0]` next chain from the head to
its tail, then climbs back (each step re-finds the current node's parent by
walking from the head) and processes the nodes tail first: a node whose `[+4]`
equals arg0 scans its chunk run at `[+0x1c]..[+0x20]`, a run of
length-prefixed chunks stepped by the u16 at their start. The scan carries a
previous-position register (ESI, 0 at the start of the walk) that persists
across nodes: the compare fires when the carried position equals the derived
value and the store then uses the cursor sitting one chunk further; the last
chunk start is not compared. The head processed without a fire zeroes the
cursor slot and answers 0 after the leave; the head with one stores from the
cursor. The store takes the chunk at the cursor: the data pointer is
`[chunk + 8]` when the chunk flag byte has bit 2, else chunk + 8; `*arg2` and
`[info + 4]` receive it, `[info + 8]` receives the inverted bit 1 of the flag
byte, the liveness check `FUN_00411910(data, 0, 0)` answers into
`[info + 0xc]` and `FUN_00411b90` (`record_extents`, fastcall) is called with
the chunk, info + 0x14, the data pointer and info + 0x10. Then the section is
left and 1 comes back; the no-match answer is 0.

Each callee is hooked and logged (its work is not claimed): the two
critical-section import slots (each takes the section pointer, pops one word),
`FUN_00411cd0` (scripted: sets the init switch or leaves it), `FUN_004117a0`,
`FUN_0041c340`, `FUN_0041d300`, `FUN_00411910` (scripted answer),
`FUN_00411b90`. The observables of a case: the call log, the returned EAX, the
images of the info block, the cursor slot, the node blocks and the run regions
(the walk reads them, so a stray write shows). The fixtures lay out a block
chain in the heap, seed the bucket table and switch, and build the chunk runs
with exact tiling; the stop cursor is given as a chunk data pointer with the
header bit 3 either clear (inline header) or set (the dword behind it is the
compare value). `--mutation-check` plants one defect at a time in the model:
the gates (`precondition_hash_zero_ok`, `precondition_cursor_zero_ok`,
`precondition_info_size_ignored`, `fatal_returns_one`,
`init_flag_not_rechecked`), the bucket and section (`bucket_from_high_byte`,
`cs_uses_full_hash`), the walk (`walk_top_down`, `walk_gives_up_at_tail`,
`last_chunk_compared`, `ctx_checked_after_advance`, `store_uses_run_start`,
`esi_reset_per_node`, `ctx_ignores_bit3`), the store (`data_ignores_bit2`,
`info8_not_inverted`, `live_args_wrong`, `extents_esi_wrong`,
`zero_fill_count_wrong`, `cursor_write_dropped`, `store_returns_zero`).

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

FUNC = 0x4122F0
NAME = "storm_find_next_block"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
CALL_LIMIT = 200000

INIT_SWITCH = 0x7788D0               # DAT_007788d0, the one-time-init switch
BUCKET_TABLE = 0x7768B8              # DAT_007768b8, 256 bucket list heads
CS_TABLE = 0x776CC0                  # 256 critical sections, stride 0x18
ENTER_SLOT = 0x6CC218                # the EnterCriticalSection import slot
LEAVE_SLOT = 0x6CC214                # the LeaveCriticalSection import slot
INIT_CALL = 0x411CD0                 # the one-time init
MEM_REPORT = 0x4117A0                # the Storm memory error report, RET 8
ERR_REPORT = 0x41C340                # the last-error reporter, RET 4
ZERO_FILL = 0x41D300                 # the zero-fill helper, RET 8
LIVE_CHECK = 0x411910                # the block liveness check, fastcall
EXTENTS = 0x411B90                   # record_extents, fastcall
FATAL_CODE = 0x8510007D              # ESI on the fatal path
FATAL_NEG = 0xFFFFFFFF               # the first pushed word on the fatal path
FATAL_STRING = 0x6CED04              # "SMemFindNextBlock()"
INFO_SIZE = 0x1C                     # the word the info struct must carry
NODE_SIZE = 0x28                     # the fixture block node: fields up to +0x20
GUARD = 16                           # watched padding: a prefix per run region (the bit-3 dword
                                     # sits behind chunk 0) and a suffix past each fixture block

MASK = 0xFFFFFFFF


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def run_total(desc, ni):
    """The byte total of the run of node ni (0 when the node has no run)."""
    run = desc["nodes"][ni]["run"]
    return sum(chunk["size"] for chunk in run) if run else 0


def chunk_position(desc, addr, ni, ci):
    """The address of chunk ci of the run of node ni (the run base is chunk 0)."""
    base = addr["runs"][ni] + GUARD
    off = 0
    for chunk in desc["nodes"][ni]["run"][:ci]:
        off += chunk["size"]
    return base + off


def resolve_target(desc, addr, value):
    """A ref stop's target: a chunk reference resolves to its address, an int is the value."""
    if isinstance(value, tuple):
        return chunk_position(desc, addr, value[0], value[1])
    return value & MASK


def effective_chunks(desc, ni):
    """The chunks of a run with the stop mode's bit-3 requirement applied."""
    chunks = [dict(chunk) for chunk in (desc["nodes"][ni]["run"] or [])]
    stop = desc["stop"]
    if stop is not None and stop["node"] == ni:
        if stop["mode"] == "inline":
            chunks[stop["chunk"]]["flags"] &= ~8
        else:
            chunks[0]["flags"] |= 8
    return chunks


def build_images(desc, addr):
    """The fixture blocks in Python: node blocks, run regions (with the slack
    behind chunk 0), the cursor slot and the info struct, from the description
    and the addresses the rig laid out. The rig writes these to the emulator and
    the model rebuilds them, so the two agree by construction."""
    images = {"nodes": [], "runs": [], "cursor": b"", "info": b""}
    for ni, node in enumerate(desc["nodes"]):
        img = bytearray(pattern(NODE_SIZE, 31 + ni))
        nxt = addr["nodes"][ni + 1] if ni + 1 < len(desc["nodes"]) else 0
        struct.pack_into("<I", img, 0, nxt)
        struct.pack_into("<I", img, 4, node["hash"] & MASK)
        if node["run"]:
            struct.pack_into("<I", img, 0x1C, addr["runs"][ni] + GUARD)
            struct.pack_into("<I", img, 0x20, addr["runs"][ni] + GUARD + run_total(desc, ni))
        else:
            struct.pack_into("<I", img, 0x1C, 0)
            struct.pack_into("<I", img, 0x20, 0)
        images["nodes"].append(bytes(img))
    for ni in range(len(desc["nodes"])):
        img = bytearray(pattern(GUARD + run_total(desc, ni) + GUARD, 53 + ni))
        off = GUARD
        for chunk in effective_chunks(desc, ni):
            struct.pack_into("<H", img, off, chunk["size"])
            img[off + 3] = chunk["flags"]
            if chunk["flags"] & 4:
                struct.pack_into("<I", img, off + 8, chunk["ptr"] & MASK)
            off += chunk["size"]
        stop = desc["stop"]
        if stop is not None and stop["mode"] == "ref" and stop["node"] == ni:
            struct.pack_into("<I", img, GUARD - 4, resolve_target(desc, addr, stop["value"]) & MASK)
        images["runs"].append(bytes(img))
    images["cursor"] = pattern(16, 71)
    info = bytearray(pattern(INFO_SIZE, 97))
    struct.pack_into("<I", info, 0, desc["info_size"] & MASK)
    images["info"] = bytes(info)
    return images


def size_at(desc, ni, off):
    """The u16 stride at a position inside the run of node ni."""
    for chunk in desc["nodes"][ni]["run"]:
        if off < chunk["size"]:
            return chunk["size"]
        off -= chunk["size"]
    raise KeyError("the scan stepped past the run")


def locate(desc, addr, cursor):
    """Which chunk of which run the cursor sits on."""
    for ni in range(len(desc["nodes"])):
        base = addr["runs"][ni] + GUARD
        total = run_total(desc, ni)
        if base <= cursor < base + total:
            off = cursor - base
            for ci, chunk in enumerate(desc["nodes"][ni]["run"]):
                if off < chunk["size"]:
                    return ni, ci, off
                off -= chunk["size"]
            raise KeyError("the cursor sits past the run")
    raise KeyError("the cursor sits outside the fixture blocks")


def with_dword(image, off, value):
    img = bytearray(image)
    struct.pack_into("<I", img, off, value)
    return bytes(img)


def model(case, mutation=None):
    """What the function should do, from the case description and the laid-out
    addresses; the log, the answer and the block images are computed here,
    independent of the run."""
    desc = case["desc"]
    addr = case["addr"]
    images = build_images(desc, addr)
    log = []

    # the init switch
    flag = desc["init_flag"]
    if flag == 0:
        log.append(("init",))
        if desc["init_sets"]:
            flag = 1
        if flag == 0 and mutation != "init_flag_not_rechecked":
            log.append(("mem_report", FATAL_CODE, FATAL_STRING, FATAL_NEG))
            return finish(images, log, 1 if mutation == "fatal_returns_one" else 0)

    # the preconditions: arg0, arg2 and the info size word
    bad = False
    if desc["hash"] == 0 and mutation != "precondition_hash_zero_ok":
        bad = True
    if desc["cursor_null"] and mutation != "precondition_cursor_zero_ok":
        bad = True
    if desc["info_size"] != INFO_SIZE and mutation != "precondition_info_size_ignored":
        bad = True
    if bad:
        log.append(("err", 0x57))
        return finish(images, log, 0)

    bucket = (desc["hash"] >> 8) & 0xFF if mutation == "bucket_from_high_byte" else desc["hash"] & 0xFF
    cs = CS_TABLE + desc["hash"] * 0x18 if mutation == "cs_uses_full_hash" else CS_TABLE + bucket * 0x18
    info = addr["info"]
    count = 0x1C if mutation == "zero_fill_count_wrong" else 0x18
    log.append(("zero_fill", info + 4, count))
    log.append(("enter", cs))
    if not desc["seed_head"]:
        images["cursor"] = with_dword(images["cursor"], 0, 0)
        log.append(("leave", cs))
        return finish(images, log, 0)

    # the stop cursor derives the compare value
    stop = desc["stop"]
    if stop is None:
        ctx = 0
    elif stop["mode"] == "inline":
        ctx = chunk_position(desc, addr, stop["node"], stop["chunk"])
    else:
        ctx = resolve_target(desc, addr, stop["value"])
    if mutation == "ctx_ignores_bit3" and stop is not None and stop["mode"] == "ref":
        ctx = chunk_position(desc, addr, stop["node"], 0)

    # the walk: descend to the tail, then climb, processing tail first
    nodes = desc["nodes"]
    order = list(range(len(nodes)))
    if mutation != "walk_top_down":
        order.reverse()
    esi = 0
    fired = False
    cursor = 0
    fired_base = 0
    fired_end = 0
    for index, cur in enumerate(order):
        node = nodes[cur]
        if node["hash"] == desc["hash"] and node["run"]:
            base = addr["runs"][cur] + GUARD
            end = base + run_total(desc, cur)
            cursor = base
            if mutation == "esi_reset_per_node":
                esi = 0
            while True:
                if mutation == "ctx_checked_after_advance":
                    stride = size_at(desc, cur, cursor - base)
                    esi = cursor
                    cursor += stride
                    if esi == ctx:
                        fired = True
                        break
                    if cursor == end:
                        break
                else:
                    if esi == ctx:
                        fired = True
                        break
                    stride = size_at(desc, cur, cursor - base)
                    esi = cursor
                    cursor += stride
                    if cursor == end:
                        if mutation == "last_chunk_compared" and esi == ctx:
                            fired = True
                            cursor = end
                        break
            if fired:
                fired_base = base
                fired_end = end
                break
        if mutation == "walk_gives_up_at_tail" and index < len(order) - 1:
            images["cursor"] = with_dword(images["cursor"], 0, 0)
            log.append(("leave", cs))
            return finish(images, log, 0)
        if cur == order[-1]:
            images["cursor"] = with_dword(images["cursor"], 0, 0)
            log.append(("leave", cs))
            return finish(images, log, 0)

    # the store: the chunk at the cursor
    if mutation == "store_uses_run_start":
        cursor = fired_base
    if fired and cursor == fired_end:
        flags = 0                      # the last_chunk_compared mutant stores past the run
        data = cursor + 8
    else:
        ni, ci, _off = locate(desc, addr, cursor)
        flags = effective_chunks(desc, ni)[ci]["flags"]
        data = effective_chunks(desc, ni)[ci]["ptr"] & MASK if flags & 4 else cursor + 8
    if mutation == "data_ignores_bit2":
        data = cursor + 8
    if mutation != "cursor_write_dropped":
        images["cursor"] = with_dword(images["cursor"], 0, data)
    info_img = bytearray(images["info"])
    struct.pack_into("<I", info_img, 4, data)
    inverted = (flags >> 1) & 1 if mutation == "info8_not_inverted" else (~(flags >> 1)) & 1
    struct.pack_into("<I", info_img, 8, inverted)
    live_args = (data, 1, 0) if mutation == "live_args_wrong" else (data, 0, 0)
    log.append(("live",) + live_args)
    struct.pack_into("<I", info_img, 0xC, desc["live"] & MASK)
    extents = ("extents", cursor, info + 0x14, data, info + 0x10)
    if mutation == "extents_esi_wrong":
        extents = ("extents", cursor, info + 0x14, data, info + 0x14)
    log.append(extents)
    images["info"] = bytes(info_img)
    log.append(("leave", cs))
    return finish(images, log, 0 if mutation == "store_returns_zero" else 1)


def finish(images, log, retval):
    """The observables: the log, the answer and the four kinds of block image."""
    return {"log": tuple(log), "retval": retval,
            "info": images["info"], "cursor": images["cursor"],
            "nodes": tuple(images["nodes"]), "runs": tuple(images["runs"])}


def fixed_cases():
    """The paths the random draws may miss: the gates, the init switch, the
    walk order, the scan carry, the store shapes and the two answers."""
    def node(hash_value, run=None):
        return {"hash": hash_value, "run": run}

    def chunk(size=0x10, flags=0, ptr=None):
        return {"size": size, "flags": flags, "ptr": ptr}

    def run(*chunks):
        return list(chunks)

    def desc(hash_value=0x12345678, stop=None, info_size=INFO_SIZE, init_flag=1,
             init_sets=False, seed_head=True, cursor_null=False, live=1, nodes=None):
        return {"desc": {"hash": hash_value, "stop": stop, "info_size": info_size,
                         "init_flag": init_flag, "init_sets": init_sets, "seed_head": seed_head,
                         "cursor_null": cursor_null, "live": live, "nodes": nodes or []},
                "seed": 0}

    def stop_inline(ni, ci):
        return {"mode": "inline", "node": ni, "chunk": ci, "value": None}

    def stop_ref(ni, value):
        return {"mode": "ref", "node": ni, "chunk": 0, "value": value}

    h = 0x12345678
    return [
        # one block, first round: the tail's first chunk is the store
        desc(nodes=[node(h, run(chunk(flags=2)))]),
        # two blocks, the tail matches: the tail's run is scanned from its first chunk
        desc(nodes=[node(0x11111111, run(chunk())), node(h, run(chunk(flags=2)))]),
        # two blocks, only the head matches: the climb finds it
        desc(nodes=[node(h, run(chunk())), node(0x22222222, run(chunk()))]),
        # no hash match in the chain: the answer 0, the cursor slot zeroed
        desc(nodes=[node(0x33333333, run(chunk())), node(0x44444444)]),
        # the bucket has no head: the answer 0 after the leave
        desc(seed_head=False, nodes=[node(h, run(chunk()))]),
        # the gates: hash 0, null cursor slot, wrong info size word
        desc(hash_value=0, nodes=[node(h, run(chunk()))]),
        desc(cursor_null=True, nodes=[node(h, run(chunk()))]),
        desc(info_size=0x20, nodes=[node(h, run(chunk()))]),
        # the init switch: the hook sets it, and the hook leaves it clear
        desc(init_flag=0, init_sets=True, nodes=[node(h, run(chunk()))]),
        desc(init_flag=0, init_sets=False, nodes=[node(h, run(chunk()))]),
        # the scan carry: the compare value is the first chunk, the store is the second
        desc(stop=stop_inline(0, 0), nodes=[node(h, run(chunk(), chunk(size=0x14), chunk(flags=2)))]),
        # the compare value matches no chunk position: the scan runs out, the answer 0
        desc(stop=stop_ref(0, 0x2A2A0000), nodes=[node(h, run(chunk(), chunk(), chunk(size=0x14)))]),
        # a pointer chunk: the data pointer comes from [chunk + 8]
        desc(nodes=[node(h, run(chunk(flags=4, ptr=0x33445566)))]),
        # flag bits 1 and 2 together: the pointer chunk and the inverted bit
        desc(nodes=[node(h, run(chunk(flags=6, ptr=0x33445566)))]),
        # the bit-3 indirection: the dword behind the stop chunk is the compare value,
        # which is the tail's last chunk, so the head fires on the carried position
        desc(stop=stop_ref(1, (1, 1)), nodes=[node(h, run(chunk(), chunk(size=0x14))),
                                              node(h, run(chunk(), chunk()))]),
        # the liveness answer scripted to 0
        desc(live=0, nodes=[node(h, run(chunk()))]),
        # three chunks, first round: the first chunk is the store
        desc(nodes=[node(h, run(chunk(), chunk(size=0x14), chunk(flags=2)))]),
        # the compare value is the last chunk start: the scan stops before comparing it, the answer 0
        desc(stop=stop_inline(0, 2), nodes=[node(h, run(chunk(), chunk(size=0x14), chunk()))]),
        # the carry persists across nodes: the tail run runs out, the head fires on its first chunk
        desc(stop=stop_inline(1, 2), nodes=[node(h, run(chunk(), chunk())),
                                            node(h, run(chunk(), chunk(size=0x14), chunk(flags=4, ptr=0x44556677)))]),
        # both ends match: the tail is processed first, so the tail's run is stored
        desc(nodes=[node(h, run(chunk(flags=2))), node(h, run(chunk()))]),
    ]


def random_case(rng):
    """A random chain, runs, stop cursor, gates and init shapes."""
    pool = [0x12345678, 0x12345679, 0x9ABCDEF0]
    h = rng.choice(pool)
    count = rng.randrange(1, 5)
    nodes = []
    for _ in range(count):
        node_hash = h if rng.randrange(3) == 0 else rng.choice(pool)
        if rng.randrange(4) == 0:
            run = None
        else:
            run = []
            for _ in range(rng.randrange(1, 5)):
                flags = rng.randrange(16) & ~8        # bit 3 belongs to the stop reference only
                run.append({"size": rng.choice([0x10, 0x14, 0x18]),
                            "flags": flags,
                            "ptr": rng.randrange(0x11000000, 0x12000000)})
        nodes.append({"hash": node_hash, "run": run})
    stop = None
    if rng.randrange(4):
        ni = rng.randrange(len(nodes))
        if nodes[ni]["run"]:
            if rng.randrange(2):
                stop = {"mode": "inline", "node": ni,
                        "chunk": rng.randrange(len(nodes[ni]["run"])), "value": None}
            else:
                rn = rng.randrange(len(nodes))
                while not nodes[rn]["run"]:
                    rn = rng.randrange(len(nodes))
                target = (rn, rng.randrange(len(nodes[rn]["run"]))) if rng.randrange(2) \
                    else rng.randrange(1 << 30, (1 << 30) + (1 << 20))
                stop = {"mode": "ref", "node": ni, "chunk": 0, "value": target}
    return {"desc": {"hash": h, "stop": stop,
                     "info_size": rng.choice([INFO_SIZE, INFO_SIZE, INFO_SIZE, 0x20]),
                     "init_flag": rng.randrange(2), "init_sets": rng.randrange(2) == 0,
                     "seed_head": rng.randrange(8) != 0,
                     "cursor_null": rng.randrange(10) == 0,
                     "live": rng.randrange(2),
                     "nodes": nodes},
            "seed": rng.randrange(1 << 20)}


OBSERVABLES = ("log", "retval", "info", "cursor", "nodes", "runs")

MUTATIONS = ("precondition_hash_zero_ok", "precondition_cursor_zero_ok",
             "precondition_info_size_ignored", "fatal_returns_one",
             "init_flag_not_rechecked", "bucket_from_high_byte", "cs_uses_full_hash",
             "walk_top_down", "walk_gives_up_at_tail", "last_chunk_compared",
             "ctx_checked_after_advance", "store_uses_run_start", "esi_reset_per_node",
             "ctx_ignores_bit3", "data_ignores_bit2", "info8_not_inverted",
             "live_args_wrong", "extents_esi_wrong", "zero_fill_count_wrong",
             "cursor_write_dropped", "store_returns_zero")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if isinstance(got, (bytes, tuple)) and isinstance(want, (bytes, tuple)):
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                if isinstance(left, (bytes, bytearray)) or isinstance(right, (bytes, bytearray)):
                    for j in range(min(len(left or b""), len(right or b""))):
                        if left[j] != right[j]:
                            return (f"first difference at +0x{j:x}: got=0x{left[j]:02x} "
                                    f"want=0x{right[j]:02x}")
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    fixed = fixed_cases()
    cases = list(fixed)
    cases.extend(random_case(rng) for _ in range(max(0, count - len(fixed))))
    return check_cases(rig, cases, mutation)


def check_cases(rig, cases, mutation):
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} desc={summarize(case['desc'])} "
                        f"{key}: {describe(key, got[key], want[key])}")
    return None


class Rig:
    """One emulator; each case lays out its own blocks, seeds the globals and
    refills the log, so nothing carries over."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        machine = self.machine
        self.calls = []
        self.current = None
        self.live_answer = 1
        machine.hook(INIT_CALL, self.on_init, 0)
        machine.hook(MEM_REPORT, self.on_mem_report, 2)
        machine.hook(ERR_REPORT, self.on_err, 1)
        machine.hook(ZERO_FILL, self.on_zero, 2)
        machine.hook(LIVE_CHECK, self.on_live, 0)
        machine.hook(EXTENTS, self.on_extents, 0)
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_SLOT, stands[0])
        machine.w32(LEAVE_SLOT, stands[1])

    def on_init(self, machine):
        self.calls.append(("init",))
        if self.current["init_sets"]:
            machine.w32(INIT_SWITCH, 1)
        return 0

    def on_mem_report(self, machine):
        self.calls.append(("mem_report", machine.mu.reg_read(UC_X86_REG_ESI),
                           machine.arg(0), machine.arg(1)))
        return 0

    def on_err(self, machine):
        self.calls.append(("err", machine.arg(0)))
        return 0

    def on_zero(self, machine):
        self.calls.append(("zero_fill", machine.arg(0), machine.arg(1)))
        return 0

    def on_live(self, machine):
        self.calls.append(("live", machine.mu.reg_read(UC_X86_REG_EAX),
                           machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        return self.live_answer

    def on_extents(self, machine):
        self.calls.append(("extents", machine.mu.reg_read(UC_X86_REG_EAX),
                           machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           machine.mu.reg_read(UC_X86_REG_ESI)))
        return 0

    def on_enter(self, machine):
        self.calls.append(("enter", machine.arg(0)))
        return (machine.arg(0), 1)

    def on_leave(self, machine):
        self.calls.append(("leave", machine.arg(0)))
        return (machine.arg(0), 1)

    def run(self, case):
        machine = self.machine
        desc = case["desc"]
        self.calls = []
        self.current = desc
        self.live_answer = desc["live"]
        machine.mu.mem_write(BUCKET_TABLE, b"\0" * 1024)
        machine.w32(INIT_SWITCH, desc["init_flag"])
        node_addrs = [machine.alloc(NODE_SIZE) for _ in desc["nodes"]]
        run_addrs = [machine.alloc(GUARD + run_total(desc, ni) + GUARD)
                     for ni in range(len(desc["nodes"]))]
        cursor = machine.alloc(16)
        info = machine.alloc(INFO_SIZE)
        addr = {"nodes": node_addrs, "runs": run_addrs, "cursor": cursor, "info": info}
        case["addr"] = addr
        images = build_images(desc, addr)
        for ni in range(len(node_addrs)):
            machine.mu.mem_write(node_addrs[ni], images["nodes"][ni])
            machine.mu.mem_write(run_addrs[ni], images["runs"][ni])
        machine.mu.mem_write(cursor, images["cursor"])
        machine.mu.mem_write(info, images["info"])
        if desc["seed_head"]:
            machine.w32(BUCKET_TABLE + (desc["hash"] & 0xFF) * 4, node_addrs[0])
        stop = desc["stop"]
        if stop is None:
            arg1 = 0
        elif stop["mode"] == "inline":
            arg1 = chunk_position(desc, addr, stop["node"], stop["chunk"]) + 8
        else:
            arg1 = addr["runs"][stop["node"]] + GUARD + 8
        arg2 = 0 if desc["cursor_null"] else cursor
        retval = machine.call(FUNC, desc["hash"], arg1, arg2, info, limit=CALL_LIMIT)
        return {"log": tuple(self.calls), "retval": retval & MASK,
                "info": machine.read(info, INFO_SIZE),
                "cursor": machine.read(cursor, 16),
                "nodes": tuple(machine.read(a, NODE_SIZE) for a in node_addrs),
                "runs": tuple(machine.read(run_addrs[ni], GUARD + run_total(desc, ni) + GUARD)
                              for ni in range(len(desc["nodes"])))}


def summarize(desc):
    stop = desc["stop"]
    stop_text = "none" if stop is None else f"{stop['mode']}({stop['node']},{stop['chunk']})"
    nodes = [(hex(n["hash"]), len(n["run"]) if n["run"] else 0) for n in desc["nodes"]]
    return (f"hash={desc['hash']:#x} stop={stop_text} info={desc['info_size']:#x} "
            f"init={desc['init_flag']}/{int(desc['init_sets'])} head={int(desc['seed_head'])} "
            f"live={desc['live']} cursor_null={int(desc['cursor_null'])} nodes={nodes}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"mutant {mutation}: caught")
    print("mutation-check ok" if args.mutation_check else "done")


if __name__ == "__main__":
    main()