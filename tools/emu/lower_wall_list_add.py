# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004dd350 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python lower_wall_list_add.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004dd350

`lower_wall_list_add` adds one tile of orientation 16..19 to the view's unit
grid and joins its list (0x4dd350..0x4dd44e, `ret 8`; docs/research/re/walls.md,
the sibling of `roof_list_add` at FUN_004dd460):

    PUSH EBP ; MOV EBP,ESP ; SUB ESP,0x20 ; PUSH EBX ; PUSH EDI
    EDI = EAX the tile, EBX = ECX the grid
    EAX = [EDI+0x1c] the tile's orientation; when it is neither 0 nor 0xd and
    [EDI+0x14] bit 2 is clear, [[EBP+8]] |= 4        ; the list's flag word
    EAX = [EBX+0xea64] the grid's count; count + 1 stored back before the
    test; old count >= 3000 (0xbb8): leave at once, the store already made
    ESI = EBX + 4 + 20 * old count                   ; the new 0x14-byte entry
    [ESI] = 1 (kind), [ESI+0xc] = tile, [ESI+0x10] = 0
    PUSH buffer ; PUSH [EBP+0xc] ; CALL 0x619730     ; the room's rect, ret 8
    [ESI+4] = (rect[0] + 5 * [tile+8]) * 8           ; x from tile + 8
    [ESI+8] = (rect[1] + 5 * [tile+0xc]) * 8         ; y from tile + 0xc
    [EBX] |= [0x6ce268]              ; the grid's flag word, the 1 << i table's
                                     ;   first entry (1 in the exe)
    ECX = [EBP+8] the list header; EAX = [ECX+0x20] the head
    head 0: the header takes the new entry, done
    otherwise the entry joins the chain (links at +0x10) by group,
    group = ([tile+0x14] >> 14) & 7: the walk compares the head and each
    node whose successor is non-null, and the new entry goes before the
    first compared node whose group is strictly greater, equal groups
    passing. The walk skips the last node, so the append after it
    happens regardless of its group; a single-entry list likewise appends
    without comparing (the code jumps past the compare when the head's
    +0x10 is 0).

The returned EAX differs per path (the old count on the early leave, the head
or a walked node elsewhere), so the observables are the hook calls and the
memory state.

The room's rect callee (0x619730) is hooked: it records the room word it is
entered with (arg 0) and writes the case's eight dwords to the buffer the
caller pushed (arg 1), eight zeros when the room is null as the real one does.
The buffer lives in the caller's own frame, so the two dwords the function
reads are pinned through the entry's +4 and +8 words. The global 0x6ce268 is
seeded per case. The fixtures fill the grid's flag word and count, the tile's
x, y, flags 0 word and orientation, and a chain of entries, each with its own
tile block. The state observable reads the grid's flag word, the list's flag
word, the grid's count, the five dwords at the slot the function computes, the
header's head and the chain walked from it.

The fixed cases cover the exact count cap (3000), the first count above the cap
(3001), the last count below the cap (2999), the empty list, the single-entry
append and its no-compare quirk, the insert before the head, a mid-chain
insert, the equal group, the tail append and the group bits above 16; and for
the flag word, an orientation of 0, of 0xd, of 16 with bit 2 set and of 17 with
it clear. `--mutation-check` plants one defect per run; a mutant must be caught.

`d2d` keeps its own wall lists (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4DD350                  # lower_wall_list_add
RECT_CALL = 0x619730             # the room's rect, ret 8, eight dwords written
FLAG_GLOBAL = 0x6CE268           # the 1 << i table's first entry (1 in the exe)
GRID_BYTES = 0xEB00              # the grid block: entries at +4, count +0xea64
COUNT_OFF = 0xEA64               # the grid's entry count
CAP = 0xBB8                      # 3000 entries
ENTRIES_OFF = 4                  # the entry area starts here
ENTRY_SIZE = 0x14
HEAD_OFF = 0x20                  # the list header's head pointer
FLAG_OFF = 0x0                   # the list header's flag word
NEXT_OFF = 0x10                  # an entry's chain link
ENTRY_TILE_OFF = 0xC             # an entry's tile pointer
HEADER_BYTES = 0x24
TILE_BYTES = 0x30
TILE_X_OFF, TILE_Y_OFF = 8, 0xC
TILE_FLAGS_OFF, TILE_ORIENT_OFF = 0x14, 0x1C
RECT_DWORDS = 8                  # what the rect callee writes
# the grid block carries the entry area plus one entry of slack, so the slot
# a count at or above the cap reads stays inside the mapped image
GUARD_OFF = ENTRIES_OFF + ENTRY_SIZE * (CAP + 1)
GRID_BLOCK = GUARD_OFF + ENTRY_SIZE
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


def marks_flag(case, mutation=None):
    """The list's flag word takes bit 2 for a wall this function flags.

    The exe leaves for orientations 0 and 0xd and for a tile whose flags 0
    word already carries bit 2.
    """
    orient = case["orient"]
    if mutation == "flag4_orientation_zero_runs" and orient != 0:
        return False
    if mutation == "flag4_orientation_d_runs" and orient != 0xD:
        return False
    if mutation is None and (orient == 0 or orient == 0xD):
        return False
    bit_set = case["flags"] & 4 != 0
    return bit_set if mutation == "flag4_bit_test_inverted" else not bit_set


class Rig:
    """One emulator; the case seeds the grid, the tile and the entry chain,
    and the rect hook records the room and writes the case's dwords."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.rect8 = (0,) * RECT_DWORDS
        self.grid = None
        self.machine.hook(RECT_CALL, self.on_rect, 2)

    def on_rect(self, e):
        buf = e.arg(1)
        values = self.rect8 if e.arg(0) else (0,) * RECT_DWORDS
        for i, v in enumerate(values):
            e.w32(buf + 4 * i, v)
        self.calls.append(("rect", e.arg(0)))
        return 0

    def setup(self, spec):
        """A spec: the grid's count and flag word, the global, the tile's
        x, y, flags 0 word and orientation, the rect's dwords and the chain of
        entries (each a flags 0 word). The blocks are seeded here."""
        m = self.machine
        self.calls = []
        self.rect8 = tuple(spec["rect8"])
        m.w32(FLAG_GLOBAL, spec["glob"])
        if self.grid is None:
            # the scratch blocks are allocated once and reset for each case
            self.grid = m.alloc(GRID_BLOCK)
            self.room = m.alloc(0x60, zero=False)
            self.tile = m.alloc(TILE_BYTES, zero=False)
            self.etiles = [m.alloc(TILE_BYTES, zero=False) for _ in range(8)]
            self.entries_block = [m.alloc(ENTRY_SIZE) for _ in range(8)]
            self.header = m.alloc(HEADER_BYTES)
        grid, room, tile, header = self.grid, self.room, self.tile, self.header
        m.mu.mem_write(grid, bytes(GRID_BLOCK))      # zeroed, then seeded
        m.w32(grid, spec["flag0"])
        m.w32(grid + COUNT_OFF, spec["count"])
        m.mu.mem_write(header, bytes(HEADER_BYTES))
        m.w32(header, spec["list_flag"])
        m.mu.mem_write(room, pattern(0x60, SEED + 0x91))
        m.mu.mem_write(tile, pattern(TILE_BYTES, SEED + 0x23))
        m.w32(tile + TILE_X_OFF, spec["x"])
        m.w32(tile + TILE_Y_OFF, spec["y"])
        m.w32(tile + TILE_FLAGS_OFF, spec["flags"])
        m.w32(tile + TILE_ORIENT_OFF, spec["orient"])
        entries = []
        for i, espec in enumerate(spec["entries"]):
            gflags = espec["flags"]
            etile = self.etiles[i]
            m.mu.mem_write(etile, pattern(TILE_BYTES, SEED + 0x37 + 0x13 * i))
            m.w32(etile + TILE_FLAGS_OFF, gflags)
            entry = self.entries_block[i]
            m.mu.mem_write(entry, bytes(ENTRY_SIZE))
            m.w32(entry, 1)
            m.w32(entry + ENTRY_TILE_OFF, etile)    # +0xc: the entry's tile
            entries.append({"addr": entry, "tile": etile, "flags": gflags,
                            "next": 0})
        for i, e in enumerate(entries):
            e["next"] = entries[i + 1]["addr"] if i + 1 < len(entries) else 0
            m.w32(e["addr"] + NEXT_OFF, e["next"])
        m.w32(header + HEAD_OFF, entries[0]["addr"] if entries else 0)
        return dict(spec, grid=grid, room=room, tile=tile, entries=entries,
                    header=header)


def ent(flags):
    return {"flags": flags}


def case(count=0, flag0=0, list_flag=0, glob=1, x=3, y=5,
         rect8=(0x100, 0x200, 0x300, 0x400, 0x500, 0x600, 0x700, 0x800),
         flags=(1 << 14), orient=16, entries=()):
    return {"count": count, "flag0": flag0, "list_flag": list_flag,
            "glob": glob, "x": x, "y": y, "rect8": tuple(rect8),
            "flags": flags, "orient": orient, "entries": list(entries)}


def fixed_cases():
    """The cap at 3001; the last count below the cap at 2999; the empty
    list; the single-entry append; the single-entry list whose new group
    is smaller (the no-compare quirk); the insert before the head; the
    mid-chain insert with a non-null predecessor; the equal group; the
    tail append after an uncompared last node; the group bits above 16;
    and the four shapes of the list's flag word."""
    return [
        case(count=CAP, flag0=0x55AA0000, glob=1,
             flags=(1 << 14) | (5 << 17)),                       # exactly the cap
        case(count=0xBB9, flag0=0x55AA0000, glob=1,
             flags=(1 << 14) | (5 << 17)),                       # above the cap
        case(count=0xBB7, glob=1, flags=1 << 14,
             entries=[ent(0 << 14)]),                            # below the cap
        case(count=0, flag0=0, glob=1),                          # empty list
        case(count=1, glob=1, flags=7 << 14,
             entries=[ent(5 << 14)]),                            # single append
        case(count=1, glob=1, flags=3 << 14,
             entries=[ent(5 << 14)]),                            # quirk: 3 < 5
        case(count=2, flag0=0x55AA0000, glob=1, flags=2 << 14,
             entries=[ent(6 << 14), ent(2 << 14)]),              # before head
        case(count=2, flag0=0x12340000, glob=4, flags=5 << 14,
             entries=[ent(4 << 14), ent(6 << 14), ent(7 << 14)]),  # mid chain
        case(count=2, glob=1, flags=3 << 14,
             entries=[ent(3 << 14), ent(5 << 14)]),              # equal group
        case(count=2, glob=1, flags=5 << 14,
             entries=[ent(1 << 14), ent(2 << 14)]),              # tail append
        case(count=1, glob=1, flags=(1 << 14) | (1 << 17),
             entries=[ent(0x80000), ent(4 << 14)]),              # bits > 16
        case(count=0, list_flag=0x55, glob=1, orient=0,
             flags=(2 << 14) | 4),                               # orientation 0
        case(count=0, list_flag=0x55, glob=1, orient=0xD,
             flags=(2 << 14) | 4),                               # orientation 0xd
        case(count=0, list_flag=0x55, glob=1, orient=16,
             flags=(2 << 14) | 4),                               # bit 2 set
        case(count=0, list_flag=0x55, glob=1, orient=17,
             flags=(2 << 14)),                                   # bit 2 clear
        case(count=0, list_flag=0xFFFFFFFB, glob=1, orient=18,
             flags=(2 << 14)),                                   # bit 2 already set
        case(count=0, glob=0, orient=19, flags=1 << 14,
             rect8=(0, 0, 0x300, 0x400, 0, 0, 0, 0)),            # a null room
    ]


def random_case(rng):
    """A count 0..9, the grid's and the list's flag words and the global
    drawn (the global often 0 or 2), the tile's x and y up to 0x4000, an
    orientation of 0, 0xd or 16..19, the rect's dwords from 0 or 20 bits,
    and 0..4 entries with random groups, some carrying bits above 16."""
    count = rng.randrange(0, 10)
    flag0 = rng.choice([0, 0, rng.getrandbits(31)])
    glob = rng.choice([0, 1, 2, rng.randrange(256)])
    rect8 = tuple(rng.choice([0, rng.getrandbits(20)])
                  for _ in range(RECT_DWORDS))
    flags = (rng.randrange(8) << 14) | rng.choice([0, 4, 1 << 17, 3 << 18])
    entries = [ent((rng.randrange(8) << 14) | rng.choice([0, 0, 1 << 17, 3 << 18]))
               for _ in range(rng.randrange(0, 5))]
    return case(count=count, flag0=flag0,
                list_flag=rng.choice([0, 4, rng.getrandbits(31)]),
                glob=glob, x=rng.randrange(0, 0x4000),
                y=rng.randrange(0, 0x4000), rect8=rect8, flags=flags,
                orient=rng.choice([0, 0xD, 16, 17, 18, 19]),
                entries=entries)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only.
    The writes go into a dict over the seeded image, in the exe's order."""
    m = case
    grid, header = m["grid"], m["header"]
    old = m["count"]
    writes = {}
    calls = []
    if marks_flag(m, mutation) and mutation != "flag4_dropped":
        value = 8 if mutation == "flag4_or_value_wrong" else 4
        writes[header + FLAG_OFF] = (m["list_flag"] | value) & 0xFFFFFFFF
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
        out1, out2 = m["rect8"][0], m["rect8"][1]
        if mutation == "coord_out_swap":
            out1, out2 = out2, out1
        if mutation == "coord_out_second":
            out1 = out2
        writes[slot + 4] = ((out1 + mult * m["x"]) * 8) & 0xFFFFFFFF
        writes[slot + 8] = ((out2 + mult * m["y"]) * 8) & 0xFFFFFFFF
        writes[slot + 0xC] = 0 if mutation == "tile_field_wrong" else m["tile"]
        writes[slot + NEXT_OFF] = 0
        flag = writes.get(grid, m["flag0"])
        if mutation == "grid_flag_or_dropped":
            pass
        elif mutation == "grid_flag_assign_not_or":
            flag = m["glob"]
        elif mutation == "grid_flag_global_wrong":
            flag = flag | 2
        else:
            flag = flag | m["glob"]
        writes[grid] = flag
        newg = group_of(m["flags"], mutation)
        defs[slot] = 0
        head_off = HEAD_OFF - 4 if mutation == "head_offset_wrong" else HEAD_OFF

        def next_at(addr):
            return writes.get(addr + NEXT_OFF, defs.get(addr, 0))

        if head == 0:
            if mutation != "head_update_dropped":
                writes[header + head_off] = slot
        elif next_at(head) == 0:
            # the single-entry list: append without comparing, unless the
            # mutant compares the groups
            if mutation == "single_entry_compared" and newg < group_of(eflags[head]):
                writes[slot + NEXT_OFF] = head
                if mutation != "head_update_dropped":
                    writes[header + head_off] = slot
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
                        writes[header + head_off] = slot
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
    list_flag1 = writes.get(header + FLAG_OFF, m["list_flag"])
    count1 = writes.get(grid + COUNT_OFF, old)
    return {"calls": calls,
            "state": (flag1, list_flag1, count1, entry, head1, tuple(chain))}


MUTATIONS = ("flag4_dropped", "flag4_or_value_wrong",
             "flag4_orientation_zero_runs", "flag4_orientation_d_runs",
             "flag4_bit_test_inverted", "count_guard_inverted",
             "count_not_incremented", "grid_flag_or_dropped",
             "grid_flag_assign_not_or", "grid_flag_global_wrong",
             "kind_field_wrong", "tile_field_wrong", "entry_base_offset",
             "coord_mult_wrong", "coord_out_swap", "coord_out_second",
             "group_mask_wrong", "single_entry_compared",
             "sort_compare_inverted", "insert_before_equal",
             "prev_link_dropped", "append_dropped", "head_update_dropped",
             "head_offset_wrong")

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
            m = rig.machine
            m.call(FUNC, case["header"], case["room"], ecx=case["grid"],
                   regs={"eax": case["tile"]}, limit=CALL_LIMIT)
            if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
                raise RuntimeError("did not return")
            esp = m.mu.reg_read(UC_X86_REG_ESP)
            if esp != emu.STACK + emu.STACK_SIZE - 0x1000:
                raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
            got = observe(rig, case)
        except RuntimeError as err:
            raise EmuFailure(f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}") from None
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def observe(rig, case):
    """The grid's two words, the list's flag word, the five dwords at the
    slot the function computes, the header's head and the chain from it."""
    m = rig.machine
    grid = case["grid"]
    slot = grid + ENTRIES_OFF + ENTRY_SIZE * case["count"]
    entry = tuple(m.r32(slot + 4 * i) for i in range(5))
    head = m.r32(case["header"] + HEAD_OFF)
    chain = []
    node = head
    while node and len(chain) < 12:
        chain.append(node)
        node = m.r32(node + NEXT_OFF)
    state = (m.r32(grid), m.r32(case["header"]), m.r32(grid + COUNT_OFF),
             entry, head, tuple(chain))
    return {"calls": list(rig.calls), "state": state}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261227)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} lower_wall_list_add")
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