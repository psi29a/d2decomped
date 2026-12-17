# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004dd460 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python roof_list_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004dd460

`roof_list_add` adds one tile to the view's unit grid and joins the roof
list (0x4dd460..0x4dd544, `ret 8`; names.tsv 004dd460,
docs/research/re/walls.md):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x20 ; PUSH EBX ; PUSH EDI
    EDI = ECX the grid, EBX = EAX the tile
    EAX = [EDI+0xea64] the grid's count; count + 1 stored back before the
    test; old count >= 3000 (0xbb8): leave at once, the store already made
    ESI = EDI + 4 + 20 * old count        ; the new 0x14-byte entry
    [ESI] = 1 (kind), [ESI+0xc] = tile, [ESI+0x10] = 0
    PUSH buffer ; PUSH [EBP+0xc] ; CALL 0x619730   ; the room's rect, ret 8
    [ESI+4] = (rect[0] + 5 * [tile+8]) * 8        ; x from tile + 8
    [ESI+8] = (rect[4] + 5 * [tile+0xc]) * 8      ; y from tile + 0xc
    [EDI] |= [0x6ce26c]             ; the grid's flag word, the 1 << i
                                    ;   table's second entry (2 in the exe)
    ECX = [EBP+8] the list header; EAX = [ECX+0x1c] the head
    head 0: the header takes the new entry, done
    otherwise the entry joins the chain (links at +0x10) by group,
    group = ([tile+0x14] >> 14) & 7: the walk compares the head and each
    node whose successor is non-null, and the new entry goes before the
    first compared node whose group is strictly greater, equal groups
    passing. The walk skips the last node, so the append after it
    happens regardless of its group; a single-entry list likewise appends
    without comparing (the code jumps past the compare when the head's
    +0x10 is 0).

The returned EAX differs per path (the old count on the early leave, the
head or a walked node elsewhere), so the observables are the hook calls and
the memory state.

The room's rect callee (0x619730) is hooked: it records the room word it
is entered with (arg 0) and writes the case's four dwords to the buffer
the caller pushed (arg 1); the model repeats the two dwords the function
reads. The global 0x6ce26c is seeded per case. The fixtures fill the
grid's flag word and count, the tile's x, y and flags 0 word, and a chain
of entries, each with its own tile block. The state observable reads the
grid's flag word, its count, the five dwords of the new entry, the header's
head and the chain walked from it.

The fixed cases cover the exact count cap (3000), the first count above the cap
(3001), the last count below the cap (2999), the empty list, the single-entry append and its no-compare quirk,
the insert before the head, a mid-chain insert, the equal group, the tail
append and the group bits above 16. `--mutation-check` plants one defect
per run; a mutant must be caught by a fixed case.

`d2d` keeps its own roof lists (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DD460                  # roof_list_add
RECT_CALL = 0x619730             # the room's rect, ret 8, four dwords written
FLAG_GLOBAL = 0x6CE26C           # the 1 << i table's second entry (2 in the exe)
GRID_BYTES = 0xEB00              # the grid block: entries at +4, count +0xea64
COUNT_OFF = 0xEA64               # the grid's entry count
CAP = 0xBB8                      # 3000 entries
ENTRIES_OFF = 4                  # the entry area starts here
ENTRY_SIZE = 0x14
HEAD_OFF = 0x1C                  # the list header's head pointer
NEXT_OFF = 0x10                  # an entry's chain link
HEADER_BYTES = 0x24
TILE_BYTES = 0x20
TILE_X_OFF, TILE_Y_OFF, TILE_FLAGS_OFF = 8, 0xC, 0x14
SEED = 0x5A                      # the pattern seed of the fresh blocks
CALL_LIMIT = 100000


def pattern(size, seed=SEED):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def group_of(flags, mutation=None):
    """The group bits 14..16 of a tile's flags 0 word."""
    if mutation == "group_mask_wrong":
        return flags >> 14
    return (flags >> 14) & 7


def before(newg, curg, mutation):
    """The insert-before test of the walk (JL on new < cur in the exe)."""
    if mutation == "sort_compare_inverted":
        return newg > curg
    if mutation == "insert_before_equal":
        return newg <= curg
    return newg < curg


class Rig:
    """One emulator; the case seeds the grid, the tile and the entry chain,
    and the rect hook records the room and writes the case's four dwords."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.rect4 = (0, 0, 0, 0)
        self.grid = None
        self.machine.hook(RECT_CALL, self.on_rect, 2)

    def on_rect(self, e):
        buf = e.arg(1)
        for i, v in enumerate(self.rect4):
            e.w32(buf + 4 * i, v)
        self.calls.append(("rect", e.arg(0)))
        return 0

    def setup(self, spec):
        """A spec: the grid's count and flag word, the global, the tile's
        x, y and flags 0 word, the rect's four dwords and the chain of
        entries (each a flags 0 word). The blocks are seeded here."""
        m = self.machine
        self.calls = []
        self.rect4 = tuple(spec["rect4"])
        m.w32(FLAG_GLOBAL, spec["glob"])
        if self.grid is None:
            # the scratch blocks are allocated once and reset for each case
            self.grid = m.alloc(GRID_BYTES)
            self.room = m.alloc(0x10, zero=False)
            self.tile = m.alloc(TILE_BYTES, zero=False)
            self.etiles = [m.alloc(TILE_BYTES, zero=False) for _ in range(8)]
            self.entries_block = [m.alloc(ENTRY_SIZE) for _ in range(8)]
            self.header = m.alloc(HEADER_BYTES)
        grid, room, tile, header = self.grid, self.room, self.tile, self.header
        m.mu.mem_write(grid, bytes(GRID_BYTES))      # zeroed, then seeded
        m.w32(grid, spec["flag0"])
        m.w32(grid + COUNT_OFF, spec["count"])
        m.mu.mem_write(header, bytes(HEADER_BYTES))
        m.mu.mem_write(room, pattern(0x10, SEED + 0x91))
        m.mu.mem_write(tile, pattern(TILE_BYTES, SEED + 0x23))
        m.w32(tile + TILE_X_OFF, spec["x"])
        m.w32(tile + TILE_Y_OFF, spec["y"])
        m.w32(tile + TILE_FLAGS_OFF, spec["flags"])
        entries = []
        for i, espec in enumerate(spec["entries"]):
            gflags = espec["flags"]
            etile = self.etiles[i]
            m.mu.mem_write(etile, pattern(TILE_BYTES, SEED + 0x37 + 0x13 * i))
            m.w32(etile + TILE_FLAGS_OFF, gflags)
            entry = self.entries_block[i]
            m.mu.mem_write(entry, bytes(ENTRY_SIZE))
            m.w32(entry, 1)
            m.w32(entry + TILE_X_OFF + 4, etile)      # +0xc: the entry's tile
            entries.append({"addr": entry, "tile": etile, "flags": gflags,
                            "next": 0})
        for i, e in enumerate(entries):
            e["next"] = entries[i + 1]["addr"] if i + 1 < len(entries) else 0
            m.w32(e["addr"] + NEXT_OFF, e["next"])
        m.w32(header + HEAD_OFF, entries[0]["addr"] if entries else 0)
        return dict(spec, grid=grid, room=room, tile=tile, entries=entries,
                    header=header)

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        m = self.machine
        eax = m.call(FUNC, case["header"], case["room"], ecx=case["grid"],
                     regs={"eax": case["tile"]}, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return eax

    def observe(self, case, eax):
        m = self.machine
        grid = case["grid"]
        slot = grid + ENTRIES_OFF + ENTRY_SIZE * case["count"]
        entry = tuple(m.r32(slot + 4 * i) for i in range(5))
        head = m.r32(case["header"] + HEAD_OFF)
        chain = []
        node = head
        while node and len(chain) < 12:
            chain.append(node)
            node = m.r32(node + NEXT_OFF)
        state = (m.r32(grid), m.r32(grid + COUNT_OFF), entry, head,
                 tuple(chain))
        return {"calls": list(self.calls), "state": state}


def ent(flags):
    return {"flags": flags}


def case(count=0, flag0=0, glob=8, x=3, y=5,
         rect4=(0x100, 0x200, 0x300, 0x400), flags=(1 << 14), entries=()):
    return {"count": count, "flag0": flag0, "glob": glob, "x": x, "y": y,
            "rect4": tuple(rect4), "flags": flags, "entries": list(entries)}


def fixed_cases():
    """The cap at 3001; the last count below the cap at 2999; the empty
    list; the single-entry append; the single-entry list whose new group
    is smaller (the no-compare quirk); the insert before the head; the
    mid-chain insert with a non-null predecessor; the equal group; the
    tail append after an uncompared last node; the group bits above 16."""
    return [
        case(count=CAP, flag0=0x55AA0000, glob=8,
             flags=(1 << 14) | (5 << 17)),                       # exactly the cap
        case(count=0xBB9, flag0=0x55AA0000, glob=8,
             flags=(1 << 14) | (5 << 17)),                       # above the cap
        case(count=0xBB7, glob=2, flags=1 << 14,
             entries=[ent(0 << 14)]),                            # below the cap
        case(count=0, flag0=0, glob=8),                          # empty list
        case(count=1, glob=2, flags=7 << 14,
             entries=[ent(5 << 14)]),                            # single append
        case(count=1, glob=2, flags=3 << 14,
             entries=[ent(5 << 14)]),                            # quirk: 3 < 5
        case(count=2, flag0=0x55AA0000, glob=8, flags=2 << 14,
             entries=[ent(6 << 14), ent(2 << 14)]),              # before head
        case(count=2, flag0=0x12340000, glob=4, flags=5 << 14,
             entries=[ent(4 << 14), ent(6 << 14), ent(7 << 14)]),  # mid chain
        case(count=2, glob=2, flags=3 << 14,
             entries=[ent(3 << 14), ent(5 << 14)]),              # equal group
        case(count=2, glob=2, flags=5 << 14,
             entries=[ent(1 << 14), ent(2 << 14)]),              # tail append
        case(count=1, glob=8, flags=(1 << 14) | (1 << 17),
             entries=[ent(0x80000), ent(4 << 14)]),              # bits > 16
    ]


def random_case(rng):
    """A count 0..9, the grid's flag word and the global drawn (the global
    often 0 or 2), the tile's x and y up to 0x4000, the rect's dwords from
    0 or 20 bits, and 0..4 entries with random groups, some carrying bits
    above 16."""
    count = rng.randrange(0, 10)
    flag0 = rng.choice([0, 0, rng.getrandbits(31)])
    glob = rng.choice([0, 2, 8, rng.randrange(256)])
    rect4 = tuple(rng.choice([0, rng.getrandbits(20)]) for _ in range(4))
    flags = (rng.randrange(8) << 14) | rng.choice([0, 1 << 17, 3 << 18, 1 << 20])
    entries = [ent((rng.randrange(8) << 14) | rng.choice([0, 0, 1 << 17, 3 << 18]))
               for _ in range(rng.randrange(0, 5))]
    return case(count=count, flag0=flag0, glob=glob,
                x=rng.randrange(0, 0x4000), y=rng.randrange(0, 0x4000),
                rect4=rect4, flags=flags, entries=entries)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only.
    The writes go into a dict over the seeded image, in the exe's order."""
    m = case
    grid, header = m["grid"], m["header"]
    old = m["count"]
    writes = {}
    calls = []
    runs = old < CAP
    if mutation == "count_guard_inverted":
        runs = old >= CAP
    writes[grid + COUNT_OFF] = old if mutation == "count_not_incremented" \
        else (old + 1) & 0xFFFFFFFF
    entries = m["entries"]
    head = entries[0]["addr"] if entries else 0
    defs = {e["addr"]: e["next"] for e in entries}
    eflags = {e["addr"]: e["flags"] for e in entries}
    slot = grid + ENTRIES_OFF + ENTRY_SIZE * old
    if runs:
        calls.append(("rect", m["room"]))
        if mutation == "entry_base_offset":
            slot = grid + ENTRY_SIZE * old
        writes[slot] = 0 if mutation == "kind_field_wrong" else 1
        mult = 4 if mutation == "coord_mult_wrong" else 5
        out1, out2 = m["rect4"][0], m["rect4"][1]
        if mutation == "coord_out_swap":
            out2 = out1
        writes[slot + 4] = ((out1 + mult * m["x"]) * 8) & 0xFFFFFFFF
        writes[slot + 8] = ((out2 + mult * m["y"]) * 8) & 0xFFFFFFFF
        writes[slot + 0xC] = 0 if mutation == "tile_field_wrong" else m["tile"]
        writes[slot + NEXT_OFF] = 0
        flag = writes.get(grid, m["flag0"])
        if mutation == "flag_or_dropped":
            pass
        elif mutation == "flag_assign_not_or":
            flag = m["glob"]
        else:
            flag = flag | m["glob"]
        writes[grid] = flag
        newg = group_of(m["flags"], mutation)
        defs[slot] = 0

        def next_at(addr):
            return writes.get(addr + NEXT_OFF, defs.get(addr, 0))

        if head == 0:
            if mutation != "head_update_dropped":
                writes[header + HEAD_OFF] = slot
        elif next_at(head) == 0:
            # the single-entry list: append without comparing, unless the
            # mutant compares the groups
            if mutation == "single_entry_compared" and newg < group_of(eflags[head]):
                writes[slot + NEXT_OFF] = head
                if mutation != "head_update_dropped":
                    writes[header + HEAD_OFF] = slot
            elif mutation != "append_dropped":
                writes[head + NEXT_OFF] = slot
        else:
            # the walk compares the head and each node whose successor is
            # non-null; it skips the last node, so the append after it
            # happens regardless of its group
            prev = 0
            cur = head
            nxt = next_at(head)
            while True:
                if before(newg, group_of(eflags[cur], mutation), mutation):
                    writes[slot + NEXT_OFF] = cur
                    if prev != 0:
                        if mutation != "prev_link_dropped":
                            writes[prev + NEXT_OFF] = slot
                    elif mutation != "head_update_dropped":
                        writes[header + HEAD_OFF] = slot
                    break
                prev = cur
                cur = nxt
                nxt = next_at(cur)
                if nxt == 0:
                    if mutation != "append_dropped":
                        writes[cur + NEXT_OFF] = slot
                    break
    state_slot = grid + ENTRIES_OFF + ENTRY_SIZE * old
    entry = tuple(writes.get(state_slot + 4 * i, 0) for i in range(5))
    head1 = writes.get(header + HEAD_OFF, head)
    chain = []
    node = head1
    while node and len(chain) < 12:
        chain.append(node)
        node = writes.get(node + NEXT_OFF, defs.get(node, 0))
    flag1 = writes.get(grid, m["flag0"])
    count1 = writes.get(grid + COUNT_OFF, old)
    return {"calls": calls, "state": (flag1, count1, entry, head1,
                                      tuple(chain))}


MUTATIONS = ("count_guard_inverted", "count_not_incremented",
             "flag_or_dropped", "flag_assign_not_or", "kind_field_wrong",
             "tile_field_wrong", "entry_base_offset", "coord_mult_wrong",
             "coord_out_swap", "group_mask_wrong", "single_entry_compared",
             "sort_compare_inverted", "insert_before_equal",
             "prev_link_dropped", "append_dropped", "head_update_dropped")

OBSERVABLES = ("calls", "state")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class EmuFailure(RuntimeError):
    """The emulator could not complete a case: never a mutation catch."""


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax = rig.run(case)
            got = rig.observe(case, eax)
        except RuntimeError as err:
            raise EmuFailure(f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}") from None
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    try:
        difference = check(rig, args.seed, args.count)
    except EmuFailure as err:
        raise SystemExit(f"FAIL {err}") from None
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} roof_list_add")
    if args.mutation_check:
        fixed = len(fixed_cases())
        for mutation in MUTATIONS:
            try:
                caught = check(rig, args.seed, fixed, mutation)
            except EmuFailure as err:
                raise SystemExit(f"FAIL mutation {mutation}: {err}") from None
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()