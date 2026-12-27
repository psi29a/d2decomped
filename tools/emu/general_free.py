# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00409810 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python general_free.py --exe /path/to/game.exe
--mutation-check (no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00409810

`general_free` (the 153 bytes at 0x409810, last instruction RET 8 at
0x4098ae; ECX a holder object, EDX the pointer p to free, two stack words the
file and line that never get read): src-frontier.md:22 names it "the general
free" that `pool_free_block` (FUN_00409ab0) tail-calls at 0x409b0b and
0x409b6f with the holder (its argument, or the global pool 0x74f104 when
null) and the pointer value, and that both frees FUN_0040b3c0/FUN_0040b480
reach through it:

    ESI := p - 4, the object base the chain links (a dword before p)
    EDI := ESI mod 1023, C truncating: the magic 0x80200803 with its
        add-back and >>9, then the sign-bit round-up times 0x3ff
    EnterCriticalSection(ECX the holder)                        ; import 0x6cc218
    head := [holder + EDI*4 + 0x7ac], the bucket word; a zero head skips on
    otherwise walk the chain while cur != ESI, keeping prev = the node before:
        a match at the first slot (prev 0): the bucket becomes [match]'s next
            and LeaveCriticalSection gets that value in ECX   ; import 0x6cc214
        a match further on: [prev] := [match]'s next and LeaveCriticalSection
            gets prev in ECX
        no match at all (or the empty bucket): LeaveCriticalSection gets
            holder + 4 in ECX - the saved local the prologue pushed
    free(p - 4) through the CRT                                  ; FUN_00683fc0,
        the call site cleans its word; its answer is the function's

The walk reads each node's first dword as its next link (CMP at 0x409860,
the MOV at 0x409867), and the three unlink forms write exactly one word each.
game-functions.tsv holds FUN_00683fc0 as `free`; the two imports were read
from pefile on 2026-12-24: 0x6cc218 KERNEL32 EnterCriticalSection, 0x6cc214
KERNEL32 LeaveCriticalSection. The odd ECX values of the leave calls are what
the bytes at 0x409889..0x4098ab do; an emu probe of 2026-12-24 saw them.

Hook rationale: the two imports are installed through their stub slots (each
pops nothing - the epilogue rebuilds ESP from EBP) and log their ECX; the CRT
free at FUN_00683fc0 logs its pushed word and answers a scripted value, which
is also the function's answer, since EAX only passes through it. Observables:
the event log, the answer and the words the run leaves (the bucket word and
every node link cell of the case). Fixed cases cover an empty bucket, a first
slot match with a next, a middle match, a tail match whose next is 0, a miss
along a two-node chain, a negative index below the holder's bucket base and a
high pointer; random cases vary every planted value. Every mutant is caught by
a fixed case, so `--count 1` proves the same as the full run. The mutants:
index_off_one, index_stride_wrong, bucket_base_wrong, enter_dropped,
leave_arg_always_holder_plus_4, head_unlink_skipped, prev_link_skipped,
free_ptr_off_one, first_node_not_compared, ret_from_enter.

Re-check: Ghidra headless `Disasm 0x409810 0x4098b0`, `XrefsTo 0x409810`
(two sites, both in FUN_00409ab0).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x409810                  # general_free
FREE = 0x683FC0                  # the CRT free, logged and answered here
ENTER_SLOT = 0x6CC218            # the import pointer, EnterCriticalSection
LEAVE_SLOT = 0x6CC214            # the import pointer, LeaveCriticalSection
BUCKET_BASE = 0x7AC              # the bucket words start at holder + this
MODULUS = 1023                   # C truncating modulus of the object base
CELL = 16                        # one node cell inside the arena
SLOTS = 8                        # node cells a case may use
HOLDER_SIZE = 0x6000             # room above and below the bucket base
CALL_LIMIT = 20000

MUTATIONS = ("index_off_one", "index_stride_wrong", "bucket_base_wrong",
             "enter_dropped", "leave_arg_always_holder_plus_4",
             "head_unlink_skipped", "prev_link_skipped", "free_ptr_off_one",
             "first_node_not_compared", "ret_from_enter")

OBSERVABLES = ("events", "ret", "memory")


def s32(value):
    value &= MASK
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def tmod(value, base):
    """C's %: the remainder takes the dividend's sign."""
    rest = abs(value) % base
    return rest if value >= 0 else -rest


def model(case, mutation=None):
    """The observables from the case and the disassembly alone. The holder is
    fresh zeroed memory, so a mutation that reads another bucket word sees 0
    there; only this case's planted words are ever non-zero."""
    events = []
    holder = case["holder"] & MASK
    target = (case["pointer"] - 4) & MASK
    node_at = {arena_cell(case["arena"], slot): case["links"][slot] & MASK
               for slot in range(SLOTS) if case["links"][slot] is not None}
    index = tmod(s32(target), MODULUS)
    planted_bucket = (holder + BUCKET_BASE + 4 * index) & MASK
    read_index = index + 1 if mutation == "index_off_one" else index
    stride = 16 if mutation == "index_stride_wrong" else 4
    base = 0x7B0 if mutation == "bucket_base_wrong" else BUCKET_BASE
    bucket = (holder + base + stride * read_index) & MASK
    head = case["head"] & MASK if bucket == planted_bucket else 0
    if mutation != "enter_dropped":
        events.append(("enter", holder))

    prev = 0
    cur = node_at.get(head, 0) if mutation == "first_node_not_compared" \
        else head
    matched = False
    while cur != 0:
        if cur == target:
            matched = True
            break
        nxt = node_at.get(cur, 0)
        prev = cur
        cur = nxt

    memory = {}
    if matched:
        next_word = node_at.get(cur, 0)
        if prev == 0:
            leave_arg = next_word
            if mutation != "head_unlink_skipped":
                memory[bucket] = next_word
        else:
            leave_arg = prev
            if mutation != "prev_link_skipped":
                memory[prev & MASK] = next_word
    else:
        leave_arg = (holder + 4) & MASK
    if mutation == "leave_arg_always_holder_plus_4":
        leave_arg = (holder + 4) & MASK

    events.append(("leave", leave_arg & MASK))
    freed = target
    if mutation == "free_ptr_off_one":
        freed = case["pointer"] & MASK
    events.append(("free", freed))

    answers = case["answers"]
    ret = answers["enter"] & MASK if mutation == "ret_from_enter" \
        else answers["free"] & MASK
    memory.setdefault(planted_bucket, head)
    for slot in range(SLOTS):
        if case["links"][slot] is not None:
            memory.setdefault(arena_cell(case["arena"], slot),
                              case["links"][slot] & MASK)
    return {"events": tuple(events), "ret": ret,
            "memory": tuple(sorted((addr, value & MASK)
                                   for addr, value in memory.items()))}


def arena_cell(arena, slot):
    """The address of one node cell."""
    return (arena + CELL * slot) & MASK


def plan(holder, arena, pointer, head, links, answers):
    """Plant one shape and return the case."""
    return {"holder": holder & MASK, "arena": arena & MASK,
            "pointer": pointer & MASK, "head": head & MASK,
            "links": [None if link is None else link & MASK for link in links],
            "answers": {name: value & MASK for name, value in answers.items()}}


def fixed_cases(holder, arena):
    """The covering configurations; see the module docstring."""
    cell = lambda slot: arena_cell(arena, slot)              # noqa: E731
    high = (holder + 0x4000_0000) & MASK
    answers = {"enter": 0xA5A5_A101, "leave": 0xC3C3_C202,
               "free": 0x5A5A_5203}
    other = {"enter": 0x1111_1111, "leave": 0x2222_2222,
             "free": 0x3333_3333}
    return [
        plan(holder, arena, cell(7) + 4, 0, [None] * SLOTS, answers),
        # an empty bucket: a miss frees without writing anything
        plan(holder, arena, cell(0) + 4, cell(0),
             [cell(1), None, None, None, None, None, None, None], answers),
        # the first slot matches and links on: the bucket takes its next
        plan(holder, arena, cell(2) + 4, cell(1),
             [None, cell(2), None, None, None, None, None, None], answers),
        # a middle match: the previous node skips over it
        plan(holder, arena, cell(5) + 4, cell(3),
             [None, None, None, cell(4), cell(5), None, None, None], other),
        # a tail match whose next is 0: the link clears to zero
        plan(holder, arena, cell(6) + 4, cell(1),
             [None, cell(6), None, None, None, None, None, None], answers),
        # no match along a two-node chain
        plan(holder, arena, cell(7) + 4, cell(2),
             [None, None, cell(3), None, None, None, None, None], other),
        # a negative index: the bucket base steps below the holder
        plan(holder, arena, 3, 0, [None] * SLOTS, answers),
        # a high pointer whose modulus still lands in the holder
        plan(holder, arena, high + 4, 0, [None] * SLOTS, other),
    ]


def random_case(rng, holder, arena):
    """A random shape within the bounds the fixed cases cover."""
    links = [None] * SLOTS
    path = list(range(SLOTS))
    rng.shuffle(path)
    used = path[:rng.randrange(0, 4)]
    for position, slot in enumerate(used):
        if position + 1 < len(used) and rng.random() < 0.7:
            links[slot] = arena_cell(arena, used[position + 1])
    head = rng.choice([None] + [arena_cell(arena, s) for s in used]) \
        if used else None
    target = rng.randrange(0, 3)
    if target == 0 and used:
        pointer = arena_cell(arena, rng.choice(used)) + rng.choice((-4, 4))
    elif target == 1:
        pointer = rng.getrandbits(32)
    else:
        pointer = rng.randrange(-2, 6)
    answers = {"enter": rng.getrandbits(32), "leave": rng.getrandbits(32),
               "free": rng.getrandbits(32)}
    return plan(holder, arena, pointer, 0 if head is None else head, links,
                answers)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


class Rig:
    """One emulator; each case plants its holder words and answers. The two
    imports log their ECX and the CRT free logs its pointer, each answering a
    scripted value; after the run the watched words are read back."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        for slot in (ENTER_SLOT, LEAVE_SLOT):
            stub = self.machine.r32(slot)
            if not emu.STUB <= stub < emu.STUB + emu.STUB_SIZE:
                raise SystemExit(f"IAT slot {slot:#x} holds no import stub")
        self.machine.alloc(HOLDER_SIZE // 2)      # under-pad: negative indices
        self.holder = self.machine.alloc(HOLDER_SIZE)
        self.arena = self.machine.alloc(CELL * SLOTS)
        self.events = []
        self.answers = {}
        machine = self.machine
        for slot, name in ((ENTER_SLOT, "enter"), (LEAVE_SLOT, "leave")):
            stub = machine.r32(slot)
            machine.slots[stub] = (machine.slots[stub][0],
                                   lambda e, which=name:
                                   (self.on_import(which, e), 0))
        machine.hook(FREE, self.on_free, 0)

    def on_import(self, name, c):
        """Enter/LeaveCriticalSection: log the ECX, answer the script."""
        value = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        self.events.append((name, value))
        return self.answers[name]

    def on_free(self, c):
        """The CRT free: log its pointer, answer the script - which is also
        the function's answer, since EAX passes through it."""
        value = c.r32(c.mu.reg_read(UC_X86_REG_ESP) + 4) & MASK
        self.events.append(("free", value))
        return self.answers["free"]

    def setup(self, case):
        """Reset the watched words and remember this case's answers."""
        machine = self.machine
        self.events = []
        self.answers = dict(case["answers"])
        for slot in range(SLOTS):
            link = case["links"][slot]
            machine.w32(arena_cell(case["arena"], slot),
                        0 if link is None else link)
        index = tmod(s32((case["pointer"] - 4) & MASK), MODULUS)
        machine.w32((case["holder"] + BUCKET_BASE + 4 * index) & MASK,
                    case["head"])

    def run(self, case):
        """Call FUN_00409810 with the holder in ECX and the pointer in EDX;
        report how it ended and what it left."""
        machine = self.machine
        eax = machine.call(FUNC, 0xF1E, 0xD2C, ecx=case["holder"],
                           edx=case["pointer"], limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        watched = {arena_cell(case["arena"], slot) for slot in range(SLOTS)
                   if case["links"][slot] is not None}
        index = tmod(s32((case["pointer"] - 4) & MASK), MODULUS)
        watched.add((case["holder"] + BUCKET_BASE + 4 * index) & MASK)
        return {"events": tuple(self.events), "ret": eax & MASK,
                "memory": tuple(sorted((addr, machine.r32(addr))
                                       for addr in watched))}


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases(rig.holder, rig.arena)
    while len(cases) < count:
        cases.append(random_case(rng, rig.holder, rig.arena))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got = rig.run(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} general_free")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught}")


if __name__ == "__main__":
    main()