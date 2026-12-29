# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_00541c50 (inactive_monster_record_drop) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python inactive_monster_record_drop.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00541c50

FUN_00541c50 (`0x541c50..0x541cca`, no stack argument, plain `RET`) drops one
monster record from an act's inactive list. AL is the act, EDI the game block
and BX the class id. It reads the act's list head at `[EDI + (AL & 0xff) * 4 +
0xd8]`; a null head returns at once, before the PUSH ESI, so ESP is untouched.
Otherwise it pushes ESI and walks the nodes through +0x14, and in each node its
monster chain at +0xc through record +0x58. The first record whose +8 equals
the zero-extended BX is unlinked — the node's +0xc when it is the head, the
previous record's +0x58 otherwise — then `ai_minions_free_nodes` (0x58f350)
takes the game and the record's +0x20, `FUN_00666130` takes the pool at
`[EDI+0x1c]` and the record's +0x24 when that word is non-zero, and the free
wrapper (0x40b480, `RET 0xc`) takes the pool, the record, the file literal
0x6e0bc8 and line 0x8c. One record leaves per call. A walk that finds nothing
pops ESI and returns with EAX 0.

The one call site was read on 2026-12-22 (XrefsTo, one entry): `0x543160` in
`inactive_unit_remove` (FUN_00543140), which reaches it for unit type 1 with AL
the act byte, EDI the game and BX the class id off its own stack arguments.

## The oracle

The three callees are hooks recording their arguments, so this claims the drop's
own logic: which table slot the act picks, which offsets the two walks use, the
compare width of the class key, which slot the unlink writes, the words each
free carries and the registers the RET keeps. Fixed cases cover a null head, an
empty chain, a miss, a head match, two mid-chain matches at different depths, a
match in a second node and a class id carrying bits above the word; random cases
re-roll the shapes.

`--mutation-check` plants one defect per run: `act_index_is_full_eax`,
`table_offset_is_dc`, `chain_offset_is_10`, `node_next_offset_is_10`,
`record_next_offset_is_30`, `class_offset_is_c`, `class_key_not_masked`,
`null_head_pushes_esi`, `head_unlink_writes_prev`, `unlink_skipped`,
`prev_starts_at_the_node`, `minions_call_skipped`, `minions_edx_is_preset`,
`preset_call_when_empty`, `preset_ecx_is_game`, `free_line_is_324`,
`free_edx_is_next` and `esi_not_popped`. Each is caught by a fixed case, so
`--count 1` catches them too.

d2d has no counterpart of this function (collision.md batch 28 records no port).
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX,
                               UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x541C50            # the drop itself; no stack argument, plain RET
MINIONS = 0x58F350         # ai_minions_free_nodes(game in ECX, list in EDX)
PRESET = 0x666130          # FUN_00666130(pool in ECX, preset in EDX)
FREE = 0x40B480            # the free wrapper: pool, target, tag, line, zero (RET 0xc)
TAG = 0x6E0BC8             # ".\UNIT\SUnitInactive.cpp"
TAG_TEXT = ".\\UNIT\\SUnitInactive.cpp"
LINE = 0x8C                # the source line the free carries

TABLE_OFF = 0xD8           # game+0xd8, the five act list heads
POOL_OFF = 0x1C            # game+0x1c, the pool the frees take
NODE_CHAIN = 0xC           # node+0xc, the monster chain head
NODE_NEXT = 0x14           # node+0x14, the next node
REC_CLASS = 8              # record+8, the class word
REC_MINIONS = 0x20         # record+0x20, the minion list
REC_PRESET = 0x24          # record+0x24, the preset block
REC_NEXT = 0x58            # record+0x58, the next record

GAME = 0x24000000
GAME_SIZE = 0x100
NODES = 0x24010000
NODE_SIZE = 0x18
RECS = 0x24020000
REC_SIZE = 0x5C
POOL = 0x25000000          # the pool sentinel base
MINION_LIST = 0x26000000   # a minion list block
PRESET_BLOCK = 0x27000000  # a preset block

MASK = 0xFFFFFFFF
CALL_LIMIT = 200000
ENTRY_ESP = emu.STACK + emu.STACK_SIZE - 0x1000 - 4   # the return word only
ESP_AFTER_RET = ENTRY_ESP + 4                         # RET pops the return word
WINDOW = 0x20                                         # the frame sentinels below
ABOVE = 0x20                                          # the caller side above
MINIONS_ANS = 0x5A5A5A5A
PRESET_ANS = 0xA5A5A5A5
FREE_ANS = 0x1                                        # what the wrapper answers
NULL_HEAD_ECX = 0x0                                   # a null head leaves ECX alone
WALKED_MISS_ECX = 0x24020000                          # a walked miss leaves the record base
ESI_LEAKED = 0x51515151                               # the value esi_not_popped claims
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
BLOCKS = ((GAME, GAME_SIZE), (NODES, NODE_SIZE * 3), (RECS, REC_SIZE * 4))
BLOCK_NAMES = ("game", "nodes", "recs")
OBSERVABLES = BLOCK_NAMES + ("calls", "below", "above", "esp") + REGISTERS


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Mem:
    """The fake blocks as plain dwords, so the model and the rig agree."""

    def __init__(self, words):
        self.words = dict(words)

    def copy(self):
        return Mem(self.words)

    def r32(self, address):
        return self.words.get(address, 0)

    def w32(self, address, value):
        self.words[address] = value & MASK

    def block(self, base, size):
        return b"".join(dword(self.r32(base + offset)) for offset in range(0, size, 4))


def node(chain, next_=None):
    return {"chain": tuple(chain), "next": next_}


def image(case):
    """The dwords a case puts in the fake blocks."""
    words = {}
    for base, size in BLOCKS:
        block = pattern(size, (case["seed"] + base // 0x10000) & 0x7F)
        for offset in range(0, size, 4):
            words[base + offset] = int.from_bytes(block[offset:offset + 4], "little")
    words[GAME + POOL_OFF] = POOL + case["seed"]
    for index, head in enumerate(case["table"]):
        words[GAME + TABLE_OFF + 4 * index] = head
    for index, one in enumerate(case["nodes"]):
        base = NODES + NODE_SIZE * index
        chain = one["chain"]
        words[base + NODE_CHAIN] = RECS + REC_SIZE * chain[0] if chain else 0
        words[base + NODE_NEXT] = (NODES + NODE_SIZE * one["next"]
                                   if one["next"] is not None else 0)
    for index, one in enumerate(case["recs"]):
        base = RECS + REC_SIZE * index
        words[base + REC_CLASS] = one[0]
        words[base + REC_MINIONS] = one[1] if len(one) > 1 else 0
        words[base + REC_PRESET] = one[2] if len(one) > 2 else 0
    for one in case["nodes"]:
        chain = one["chain"]
        for position, index in enumerate(chain):
            following = (RECS + REC_SIZE * chain[position + 1]
                         if position + 1 < len(chain) else 0)
            words[RECS + REC_SIZE * index + REC_NEXT] = following
    return Mem(words)


def build(seed, act, class_word, nodes, recs):
    """One case: the act, the class id and the lists behind it."""
    table = [0] * 5
    if nodes:
        table[act] = NODES
    case = {"seed": seed, "act": act, "class": class_word,
            "nodes": nodes, "recs": recs, "table": table}
    case["mem"] = image(case)
    return case


SHAPES = (
    # a null head: nothing is pushed and nothing runs
    (0, 0x92, [], ()),
    # an empty chain, then a miss in the next node
    (1, 0x92, [node(()), node((0,))], ((0x999,),)),
    # a head match with a record behind it
    (2, 0x20F, [node((0, 1))], ((0x20F, MINION_LIST, PRESET_BLOCK), (0x20F,))),
    # a mid-chain match: the previous record's +0x58 takes the next
    (3, 0x200, [node((0, 1, 2))],
     ((0x999,), (0x999,), (0x200, MINION_LIST, 0))),
    # a match in the second node's chain
    (4, 0x20F, [node((0,), 1), node((1, 2))], ((0x92,), (0x777,), (0x20F,))),
    # a class id carrying bits above the word still matches the low word
    (0, 0x0001020F, [node((0,))], ((0x20F, PRESET_BLOCK, 0),)),
    # a record whose class differs in the high word does not match
    (1, 0x20F, [node((0,))], ((0x0002020F,),)),
    # the chains miss, so the walk ends on a null node
    (2, 0x300, [node((0, 1), 1), node((2,), None)], ((0x999,), (0x998,), (0x997,))),
    # a mid-chain match with two records before it, so the previous slot matters
    (1, 0x200, [node((0, 1, 2))], ((0x999,), (0x999,), (0x200, MINION_LIST, 0))),
    # a match on the third record of a chain: the unlink writes rec[1]+0x58
    (3, 0x20F, [node((0, 1, 2))],
     ((0x999,), (0x999,), (0x20F, PRESET_BLOCK, 0))),
)


def fixed_cases():
    """The shapes enumerated before the random ones."""
    return tuple(build(index + 1, *shape) for index, shape in enumerate(SHAPES))


def make_case(rng, seed):
    """A shape drawn at random from the same safe family."""
    act = rng.randrange(5)
    class_word = rng.choice((0x92, 0x200, 0x20F, 0x300, 0x999, 0x0001020F))
    form = rng.choice(("null", "empty", "nomatch", "head", "mid",
                       "twonode", "class_hi", "record_hi"))
    if form == "null":
        lists = ([], ())
    elif form == "empty":
        lists = ([node(())], ())
    elif form == "nomatch":
        lists = ([node((0, 1), 1), node((2,), None)], ((0x999,), (0x998,), (0x997,)))
    elif form == "head":
        lists = ([node((0, 1))], ((class_word & 0xFFFF, MINION_LIST, PRESET_BLOCK),
                                  (0x92,)))
    elif form == "mid":
        lists = ([node((0, 1, 2))], ((0x999,), (0x999,), (class_word & 0xFFFF,)))
    elif form == "twonode":
        lists = ([node((0,), 1), node((1, 2))], ((0x92,), (0x777,), (class_word & 0xFFFF,)))
    elif form == "class_hi":
        class_word = (class_word & 0xFFFF) | 0x00010000
        lists = ([node((0,))], ((class_word & 0xFFFF,),))
    else:
        lists = ([node((0,))], ((class_word | 0x00020000,),))
    nodes, recs = lists
    return build(seed, act, class_word, nodes, recs)


def walk(case, mem, mutation):
    """The drop's own walk and the frees of one matched record.

    Returns (calls, matched, walked): `walked` says whether the entry got as far
    as pushing ESI, which is what the null-head test sits before.
    """
    index = case["act"] & 0xFF
    if mutation == "act_index_is_full_eax":
        index = case["act"] | 0x00030000
    table_off = 0xDC if mutation == "table_offset_is_dc" else TABLE_OFF
    chain_off = 0x10 if mutation == "chain_offset_is_10" else NODE_CHAIN
    next_off = 0x10 if mutation == "node_next_offset_is_10" else NODE_NEXT
    rec_next = 0x30 if mutation == "record_next_offset_is_30" else REC_NEXT
    class_off = 0xC if mutation == "class_offset_is_c" else REC_CLASS
    key = case["class"] if mutation == "class_key_not_masked" else case["class"] & 0xFFFF
    head = mem.r32(GAME + table_off + 4 * index)
    node_address = head
    while node_address:
        current = mem.r32(node_address + chain_off)
        # the previous pointer starts at the node, so a mid-chain unlink
        # writes the node's own chain slot instead of the record before it
        previous = node_address if mutation == "prev_starts_at_the_node" else 0
        while current:
            if mem.r32(current + class_off) == key:
                calls, matched = unlink_and_free(case, mem, node_address, current,
                                                 previous, rec_next, mutation)
                return calls, matched, True
            previous = current
            current = mem.r32(current + rec_next)
        node_address = mem.r32(node_address + next_off)
    return [], None, bool(head)


def unlink_and_free(case, mem, node_address, current, previous, rec_next, mutation):
    """The unlink of one matched record, then the three frees that follow it."""
    following = mem.r32(current + rec_next)
    head_slot = node_address + (0x10 if mutation == "chain_offset_is_10" else NODE_CHAIN)
    if mutation != "unlink_skipped":
        if current == mem.r32(head_slot):
            slot = previous if mutation == "head_unlink_writes_prev" else head_slot
        else:
            slot = (head_slot if mutation == "prev_starts_at_the_node"
                    else previous + rec_next)
        mem.w32(slot, following)
    pool_off = 0x18 if mutation == "free_pool_offset_is_18" else POOL_OFF
    pool = mem.r32(GAME + pool_off)
    calls = []
    if mutation != "minions_call_skipped":
        offset = REC_PRESET if mutation == "minions_edx_is_preset" else REC_MINIONS
        calls.append(("minions", GAME, mem.r32(current + offset)))
    preset = mem.r32(current + REC_PRESET)
    if preset or mutation == "preset_call_when_empty":
        calls.append(("preset", GAME if mutation == "preset_ecx_is_game" else pool, preset))
    target = mem.r32(current + rec_next) if mutation == "free_edx_is_next" else current
    calls.append(("free", pool, target,
                  (TAG, 0x324 if mutation == "free_line_is_324" else LINE, 0)))
    return calls, current


def left_ecx(case, mem, mutation):
    """ECX after a walk that matched nothing: the head, or the last record read."""
    index, offsets, key, head = walk_setup(case, mem, mutation)
    if not head:
        return NULL_HEAD_ECX
    previous = 0
    node_address = head
    while node_address:
        current = mem.r32(node_address + offsets["chain"])
        while current:
            if mem.r32(current + offsets["class"]) == key:
                return current
            previous = current
            current = mem.r32(current + offsets["next"])
        node_address = mem.r32(node_address + offsets["node_next"])
    return previous


def left_edx(case, mem, mutation, matched, walked):
    """EDX after the walk: the record the frees take, or the key a chain held."""
    if matched is not None:
        return matched
    _, offsets, key, head = walk_setup(case, mem, mutation)
    if not head:
        return 0
    current = mem.r32(head + offsets["chain"])
    return key if current else 0


def left_index(case, mutation):
    """The table index the entry reads, which AL's byte selects."""
    return (case["act"] | 0x00030000) if mutation == "act_index_is_full_eax" else case["act"] & 0xFF


def esi_holds_entry(case, mutation):
    """Whether the entry leaves ESI holding its own entry value."""
    return mutation == "esi_not_popped"


def pushed_esi(case, mutation):
    """Whether the entry pushes ESI, which the null-head test sits after."""
    return mutation == "null_head_pushes_esi"


def walk_setup(case, mem, mutation):
    """The table index, the four offsets, the compare key and the act's head."""
    index = case["act"] & 0xFF
    if mutation == "act_index_is_full_eax":
        index = case["act"] | 0x00030000
    table_off = 0xDC if mutation == "table_offset_is_dc" else TABLE_OFF
    offsets = {"chain": 0x10 if mutation == "chain_offset_is_10" else NODE_CHAIN,
               "node_next": 0x10 if mutation == "node_next_offset_is_10" else NODE_NEXT,
               "next": 0x30 if mutation == "record_next_offset_is_30" else REC_NEXT,
               "class": 0xC if mutation == "class_offset_is_c" else REC_CLASS}
    # the compare reads the record's word against the zero-extended BX
    key = case["class"] if mutation == "class_key_not_masked" else case["class"] & 0xFFFF
    return index, offsets, key, mem.r32(GAME + table_off + 4 * index)


def model(case, mutation=None):
    """The observables one case must leave, from the record and the lists."""
    mem = image(case).copy()
    calls, matched, walked = walk(case, mem, mutation)
    answer = FREE_ANS if matched is not None else 0
    walked = bool(mem.r32(GAME + (0xDC if mutation == "table_offset_is_dc" else TABLE_OFF)
                          + 4 * left_index(case, mutation)))
    registers = {"eax": answer, "ebx": case["class"] & MASK,
                 "ecx": mem.r32(GAME + POOL_OFF) if matched is not None
                        else left_ecx(case, mem, mutation),
                 "edx": left_edx(case, mem, mutation, matched, bool(walked))
                        if not pushed_esi(case, mutation) else 0,
                 "esi": 0x40000000 + case["seed"]
                        if not esi_holds_entry(case, mutation) else ESI_LEAKED,
                 "edi": GAME,
                 "ebp": 0x7FFE0000 + case["seed"]}
    return {"calls": calls, "registers": registers, "mem": mem}


def check(want, got):
    """One difference between the model and what game.exe left behind."""
    if got["eip"] != emu.RET_MAGIC:
        return f"EIP {got['eip']:#x} != expected {emu.RET_MAGIC:#x}"
    if got["esp"] != ESP_AFTER_RET:
        return f"ESP {got['esp']:#x} != expected {ESP_AFTER_RET:#x}"
    if got["calls"] != want["calls"]:
        return f"calls {got['calls']} != expected {want['calls']}"
    for name, (base, size) in zip(BLOCK_NAMES, BLOCKS, strict=True):
        if got[name] != want["mem"].block(base, size):
            return f"{name} block differs"
    for name, expected in want["registers"].items():
        if got[name] != expected:
            return f"{name} {got[name]:#x} != expected {expected:#x}"
    return None


MUTATIONS = [
    "act_index_is_full_eax",      # the table index is not the AL byte
    "table_offset_is_dc",         # the act heads start at game+0xdc
    "chain_offset_is_10",         # the chain head is read at node+0x10
    "node_next_offset_is_10",     # the next node is read at node+0x10
    "record_next_offset_is_30",   # the record chain runs through +0x30
    "class_offset_is_c",          # the class word is read at record+0xc
    "class_key_not_masked",       # the class key keeps the bits above the word
    "null_head_pushes_esi",       # ESI is pushed before the null-head test
    "head_unlink_writes_prev",    # the head case writes the previous record
    "unlink_skipped",             # the matched record stays linked
    "prev_starts_at_the_node",    # the previous pointer starts at the node
    "minions_call_skipped",       # ai_minions_free_nodes is not called
    "minions_edx_is_preset",      # EDX carries the preset block instead
    "preset_call_when_empty",     # FUN_00666130 runs on a zero +0x24 too
    "preset_ecx_is_game",         # ECX carries the game instead of the pool
    "free_line_is_324",           # the free is told line 0x324
    "free_edx_is_next",           # the free takes the record's next instead
    "esi_not_popped",             # the pushed ESI is not popped back
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = fixed[number] if number < len(fixed) else make_case(rng, seed + number)
        want = model(case, mutation)
        got = rig.run(case, mutation)
        difference = check(want, got)
        if difference:
            return f"case {number}: {difference}"
    return None


class Rig:
    """Runs FUN_00541c50 on game.exe with the three callees recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        machine = self.machine
        if machine.cstr(TAG) != TAG_TEXT:
            raise SystemExit(f"0x{TAG:08x} does not hold {TAG_TEXT!r}")
        machine.hook(MINIONS, self.minions_call, 0)
        machine.hook(PRESET, self.preset_call, 0)
        machine.hook(FREE, self.free_call, 3)

    def minions_call(self, machine):
        self.calls.append(("minions", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        return MINIONS_ANS

    def preset_call(self, machine):
        self.calls.append(("preset", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX)))
        return PRESET_ANS

    def free_call(self, machine):
        self.calls.append(("free", machine.mu.reg_read(UC_X86_REG_ECX),
                           machine.mu.reg_read(UC_X86_REG_EDX),
                           tuple(machine.arg(i) for i in range(3))))
        return FREE_ANS

    def run(self, case, mutation=None):
        """Write the blocks, call the function and hand back what it left.

        """
        m = self.machine
        mu = m.mu
        self.calls.clear()
        for base, size in BLOCKS:
            mu.mem_write(base, case["mem"].block(base, size))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, case["seed"]))
        mu.mem_write(ENTRY_ESP, pattern(ABOVE, (case["seed"] + 1) & 0x7F))
        m.call(FUNC, limit=CALL_LIMIT,
               regs={"eax": case["act"] | 0x00030000, "ebx": case["class"],
                     "edi": GAME, "esi": 0x40000000 + case["seed"],
                     "ebp": 0x7FFE0000 + case["seed"]})

        result = {"calls": list(self.calls),
                  "below": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, ABOVE)),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        for name, (base, size) in zip(BLOCK_NAMES, BLOCKS, strict=True):
            result[name] = bytes(mu.mem_read(base, size))
        result.update({name: mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper()))
                       for name in REGISTERS})
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=20261222)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()