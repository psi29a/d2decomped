# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0044f820 (record_links_unlink) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python record_links_unlink.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044f820

FUN_0044f820 takes a record in ECX and returns with a plain `ret`, no stack
argument; it is the Storm list idiom storm-file.md decodes on FUN_0041a020,
run once for each of the record's two embedded links: the +0x0c link first,
then the +0x04 one (net-join.md and celcmp.md call it "unlinks a record's two
links"; its callers include the SGAMEDATA record destructors and
game_table_records_free). For each link {prev, next}:

    if prev == 0: leave the link alone              ; the next word stays as it is
    slot = ~next while next reads signed-negative
    slot = next + link - [prev+4] otherwise         ; storm-file.md's formula
    *slot = prev                                    ; the slot takes prev
    [prev+4] = next                                 ; and the bias takes next again
    the link clears to {0, 0}

The slot store lands before the link pair is reloaded for the bias store, so
a slot pointing at prev's bias word leaves `next` there and one pointing at
the link's own next word leaves `prev` there; fixed cases pin both. The
function calls
nothing and its EAX is never read by its callers, so the oracle watches the
whole world: a record behind guard bands, two prev-node blocks whose +4 words
the cases seed, and slot targets in a pool past them. Every run compares the
world byte for byte against a mirror of the disassembly, which also drops any
write a mutant computes outside the world instead of faulting on it.
"""
import argparse
import hashlib
import os
import random
from collections import namedtuple
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x44F820
REC_OFF = 0x40               # where the record sits in the world
LINK_C = 0xC                 # the link at record +0xc, unlinked first
LINK_4 = 0x4                 # the link at record +4, unlinked second
NODE_1 = 0x80                # prev-node blocks: their +4 words hold the biases
NODE_2 = 0x90
POOL_FIRST = 0xC0            # slot targets: dwords aligned in this pool
POOL_LAST = 0x1FC
WORLD_SIZE = 0x200
MASK = 0xFFFFFFFF
SIGN = 0x8000_0000
LIMIT = 50_000

MUTATIONS = (
    "the_off_c_link_is_ignored",       # only the +4 link is unlinked
    "the_off_4_link_is_ignored",       # only the +0xc link is unlinked
    "the_order_is_reversed",           # the +4 link goes first
    "the_complement_is_not_taken",     # a negative next is used as the slot itself
    "the_previous_is_not_stored",      # the slot keeps its old word
    "the_prev_bias_is_not_updated",    # [prev+4] keeps the old bias
    "a_null_previous_still_unlinks",   # a zero prev clears the link anyway
    "the_links_are_not_cleared",       # the {0, 0} stores are skipped
)

Case = namedtuple("Case", "a1 b1 a2 b2 w1 w2 tgt1 tgt2")


class Budget(Exception):
    """The guest ran out of instruction budget before its return stub."""


def sentinel(seed, size):
    """Non-zero filler, so a write anywhere in the world shows up."""
    return bytes(((i * 31 + seed) % 251) or 0x5B for i in range(size))


def fixed_cases(base):
    """The cases that pin each claim; the mutation check has to catch its defects
    here so `--count 1` proves the same thing as the default run. a/tgt are world
    offsets (0 a null prev); a positive next word is the target minus the link
    plus the bias seeded at [prev+4] - all below 2^31, so the signed test takes
    the formula branch and the slot lands on the target - and a negative one is
    the target's complement, so ~next lands on it."""
    l_c = base + REC_OFF + LINK_C    # the +0xc link's own address, unlinked first
    l_4 = base + REC_OFF + LINK_4    # the +4 link's own address, unlinked second

    def positive(link_addr, tgt_off, w):
        return (tgt_off - (link_addr - base) + w) & MASK

    def negative(tgt_off):
        return (~(base + tgt_off)) & MASK

    node1_bias_at = NODE_1 + 4
    return [
        # both links positive: each slot takes its prev in the pool, biases take next
        Case(NODE_1, positive(l_c, POOL_FIRST, 0x0200_0011), NODE_2,
             positive(l_4, 0xC4, 0x0300_0022), 0x0200_0011, 0x0300_0022, POOL_FIRST, 0xC4),
        # the +0xc link's next reads negative: its slot is ~next, the pool again
        Case(NODE_1, negative(0xC8), NODE_2, positive(l_4, 0xCC, 0x0300_0033),
             0x0200_0044, 0x0300_0033, 0xC8, 0xCC),
        # a zero prev leaves its link alone, next word and all; the other unlink works
        Case(0, 0xDEAD_BEEF, NODE_2, positive(l_4, 0xD0, 0x0300_0055),
             0x0200_0066, 0x0300_0055, 0xD0, 0xD0),
        # the first link's slot is the second link's prev word: order decides it
        Case(NODE_1, positive(l_c, REC_OFF + LINK_4, 0x0200_0077), NODE_2,
             positive(l_4, 0xD4, 0x0300_0088), 0x0200_0077, 0x0300_0088, REC_OFF + LINK_4, 0xD4),
        # both prevs zero: nothing at all changes
        Case(0, 0xAAAA_0001, 0, 0xBBBB_0002, 0xCCCC_0003, 0xDDDD_0004, 0xD8, 0xDC),
        # the second link is zero-prev after the first one unlinked
        Case(NODE_1, positive(l_c, 0xE0, 0x0200_0099), 0, 0xEEEE_0005,
             0x0200_0099, 0xEEEE_0005, 0xE0, 0xE4),
        # the first link's slot is its own bias word: *slot then [prev+4], next wins
        Case(NODE_1, positive(l_c, node1_bias_at, 0x0200_00AA), NODE_2,
             positive(l_4, 0xE8, 0x0300_00BB), 0x0200_00AA, 0x0300_00BB, node1_bias_at, 0xE8),
        # the first link's slot is its own next word: the reload at 0044f83f/41
        # hands prev to the bias store instead of next
        Case(NODE_2, negative(REC_OFF + LINK_C + 4), NODE_1,
             positive(l_4, 0xEC, 0x0300_00CC), 0x0200_00DD, 0x0300_00CC,
             REC_OFF + LINK_C + 4, 0xEC),
    ]


def random_case(rng, base):
    """Random shapes: prevs from the two node blocks or null, never the same
    block for both links; slot targets in the pool or on words inside the world.
    The first link's target avoids the words the second link reads - the record's
    own +4/+8 pair and the second prev's bias cell - so each next word pairs with
    the bias its own link computation reads, as in a real list where bias words
    hold small deltas; a complemented bias left by the first link would otherwise
    put the second slot outside any mapped page."""
    l_c = base + REC_OFF + LINK_C
    l_4 = base + REC_OFF + LINK_4
    a1 = rng.choice((0, NODE_1, NODE_2))
    a2 = rng.choice((0, NODE_1, NODE_2))
    while a2 and a2 == a1:
        a2 = rng.choice((0, NODE_1, NODE_2))

    def next_word(link_addr, tgt_off, w):
        tgt = base + tgt_off
        if rng.random() < 0.5:
            return (~tgt) & MASK                    # negative mode: the slot is ~next
        return (tgt - link_addr + w) & MASK         # positive mode pairs with the bias

    pool = [rng.randrange(POOL_FIRST // 4, POOL_LAST // 4 + 1) * 4 for _ in range(2)]
    special = [REC_OFF + LINK_C, REC_OFF + LINK_C + 4, NODE_1 + 4, NODE_2 + 4]
    blocked = {REC_OFF + LINK_4, REC_OFF + LINK_4 + 4}
    if a2:
        blocked.add(a2 + 4)
    side1_targets = [t for t in pool + special if t not in blocked] or pool
    side2_targets = pool + special + list(blocked)

    w1 = rng.getrandbits(30)
    b1 = next_word(l_c, rng.choice(side1_targets), w1) if a1 else rng.getrandbits(32)
    w2 = rng.getrandbits(30)
    b2 = next_word(l_4, rng.choice(side2_targets), w2) if a2 else rng.getrandbits(32)
    return Case(a1, b1, a2, b2, w1, w2, *pool)


def rd(mem, base, addr):
    """The dword at addr; an address outside the world reads as 0 (only a
    mutant's slot arithmetic gets there)."""
    off = addr - base
    if off < 0 or off + 4 > len(mem):
        return 0
    return int.from_bytes(mem[off:off + 4], "little")


def wr(mem, base, addr, value):
    """The store at addr; one outside the world is dropped, not written."""
    off = addr - base
    if off < 0 or off + 4 > len(mem):
        return
    mem[off:off + 4] = (value & MASK).to_bytes(4, "little")


def unlink(mem, base, link, mutation):
    """One pass of the disassembly at `link`: the mirror the comparison runs on."""
    prev = rd(mem, base, link)
    nxt = rd(mem, base, link + 4)
    if prev == 0 and mutation != "a_null_previous_still_unlinks":
        return
    bias = 0 if prev == 0 else rd(mem, base, prev + 4)
    negative = bool(nxt & SIGN)
    if mutation == "the_complement_is_not_taken":
        slot = nxt if negative else (nxt + link - bias) & MASK
    elif negative:
        slot = (~nxt) & MASK
    else:
        slot = (nxt + link - bias) & MASK
    if mutation != "the_previous_is_not_stored":
        wr(mem, base, slot, prev)
    # the real code reloads both link words after the slot store (0044f83f and
    # 0044f841), so a slot that aliased this link's own next word feeds `prev`
    # into the bias store instead of `next`
    stored_prev = rd(mem, base, link)
    stored_next = rd(mem, base, link + 4)
    if mutation != "the_prev_bias_is_not_updated":
        wr(mem, base, stored_prev + 4, stored_next)
    if mutation != "the_links_are_not_cleared":
        wr(mem, base, link, 0)
        wr(mem, base, link + 4, 0)


def simulate(pre, base, case, mutation):
    """The world after the call: the pre-image with both links unlinked, in
    the order and with the branches the disassembly (and any mutation) says."""
    mem = bytearray(pre)
    record = base + REC_OFF
    link_c, link_4 = record + LINK_C, record + LINK_4
    steps = (("the_off_c_link_is_ignored", link_c), ("the_off_4_link_is_ignored", link_4))
    order = [steps[1], steps[0]] if mutation == "the_order_is_reversed" else steps
    for skip_name, link in order:
        if mutation == skip_name:
            continue
        unlink(mem, base, link, mutation)
    return bytes(mem)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.base = machine.alloc(WORLD_SIZE)

    def image(self, case):
        """The world before the call: sentinel everywhere, the case's links in
        the record and its bias words in the prev nodes."""
        mem = bytearray(sentinel(17, WORLD_SIZE))

        def put(off, value):
            mem[off:off + 4] = (value & MASK).to_bytes(4, "little")

        rec = REC_OFF
        put(rec + LINK_4, self.base + case.a2 if case.a2 else 0)
        put(rec + LINK_4 + 4, case.b2)
        put(rec + LINK_C, self.base + case.a1 if case.a1 else 0)
        put(rec + LINK_C + 4, case.b1)
        if case.a1:
            put(case.a1 + 4, case.w1)
        if case.a2:
            put(case.a2 + 4, case.w2)
        return bytes(mem)

    def run(self, case):
        """One call against the real code. Returns (post-image, pre-image)."""
        machine = self.machine
        pre = self.image(case)
        machine.mu.mem_write(self.base, pre)
        try:
            machine.call(ADDR, ecx=self.base + REC_OFF, limit=LIMIT)
        except RuntimeError as err:
            raise Budget(str(err)) from None
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Budget("the call did not stop at the return stub")
        return machine.read(self.base, WORLD_SIZE), pre


def compare(rig, number, case, post, pre, mutation):
    """The world against the mirror's. Raises on the first difference."""
    want = simulate(pre, rig.base, case, mutation)
    if post != want:
        idx = next(k for k in range(len(post)) if post[k] != want[k])
        raise SystemExit(f"case {number}: world differs at offset {idx:#x}: "
                         f"got={post[idx]:#02x} want={want[idx]:#02x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0 (the fixed cases always run)")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(emu.Emu(str(exe)))
    fixed = fixed_cases(rig.base)
    rng = random.Random(args.seed)
    cases = list(fixed) + [random_case(rng, rig.base) for _ in range(max(args.count - len(fixed), 0))]

    def check(number, case, mutation):
        post, pre = rig.run(case)
        compare(rig, number, case, post, pre, mutation)

    try:
        for number, case in enumerate(cases):
            check(number, case, None)
    except SystemExit:
        raise
    print(f"ok: {len(cases)} cases for FUN_{ADDR:08x} (record_links_unlink)")

    if args.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            bad = None
            for number, case in enumerate(cases):
                try:
                    check(number, case, mutation)
                except Budget as err:
                    raise SystemExit(f"FAIL {err}") from None
                except SystemExit as err:
                    bad = str(err)
                    break
            if bad is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            caught += 1
            print(f"caught FUN_{ADDR:08x}.{mutation}: {bad}")
        print(f"ok: {caught} mutations caught for FUN_{ADDR:08x}")


if __name__ == "__main__":
    main()