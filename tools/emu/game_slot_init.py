# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00564a00 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python game_slot_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00564a00

`game_slot_init` fills a 0x14-byte record for one slot block and moves that
block's node to the head of the list at 0x88c788 (0x564a00..0x564b1b,
ECX the record, EDX a value, one stack word; the record from FUN_0040b380
in the callers FUN_00530930 and FUN_00530bf0):

    record+0 = timer_now () (0x564340, hooked); record+4 = EDX;
    record+8 = the stack word
    EnterCriticalSection (the global at 0x88caa8, through the IAT at
    0x6cc218; the stub logs the call and the argument)
    [0x88c788] == 0: [0x88c788] = [0x88c78c] = 0x88c788 (the list is
      initialised to a self-loop); Leave; return 0
    node = [0x88c78c]; node the sentinel or null: Leave; return 0
    block = node - 0x10: its +0 word is the slot index, its +4 word the
      use count; EnterCriticalSection (0x88c7a8 + 24*index), the slot's
      own critical section
    record+0xc = block+8; t = [block+0xc]; record+0x10 = t; [t] =
      record+0xc; [block+0xc] = record+0xc (the block's second link is
      re-anchored on the record)
    LeaveCriticalSection (0x88c7a8 + 24*index), the slot's section
    [block+4] += 1; [0x88c79c] += 1
    unlink node: [[node]+4] = [node+4]; [[node+4]] = [node]
    head = [0x88c788] (re-read after the unlink); node joins after it:
      [node] = head; [node+4] = [head+4]; [[head+4]] = node;
      [head+4] = node
    Leave; return 1

The block header, the record and the node words live in fixture blocks on
the emu heap; the list words and the counters at 0x88c788..0x88c79c are
the game.exe globals themselves (seeded per case, reset by the next case).
The model replays the same pointer writes in the same order on a mirror of
the fixture regions, so an observable difference pins the exact write.

The observables are the final value of each watched dword (the record,
the block, the link words and the globals region), the logged
enter/leave calls with their arguments, and EAX (0 on the three early
exits, 1 after the move).

The fixed cases take the move with a single-node list, the two early exits
(the sentinel tail, a null tail), the empty-list init, the move with a
multi-node chain, an index that places the slot far from the array, the
link word t inside the record block (the writes alias), a large index and
an empty list with a stale second word. `--mutation-check` plants one
defect per run; a mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x564A00                  # game_slot_init
TIMER = 0x564340                 # timer_now () (hooked)
CS_GLOBAL = 0x88CAA8             # the critical section the calls wrap
ENTER_IAT = 0x6CC218             # EnterCriticalSection slot
LEAVE_IAT = 0x6CC214             # LeaveCriticalSection slot
LIST_HEAD = 0x88C788             # [head] first word, [+4] the tail word
COUNTER = 0x88C79C               # the moves counter
SLOT_BASE = 0x88C7A8             # 24-byte slots, one per index
WATCH_FROM = 0x88C770            # the globals region mirrored per case
WATCH_TO = 0x88C7B0
CALL_LIMIT = 100000


def model(case, mutation=None):
    """What the function should do, from the case only."""
    mem = dict(case["mirror"])
    events = []
    rec = case["record"]

    def enter(addr):
        events.append(("enter", addr))

    def leave(addr):
        events.append(("leave", addr))

    time_value = case["edx_arg"] if mutation == "time_from_edx" else case["tnow"]
    mem[rec] = time_value
    mem[rec + 4] = case["edx_arg"] if mutation != "rec4_from_stack" else case["stack_arg"]
    mem[rec + 8] = case["stack_arg"] if mutation != "rec8_from_edx" else case["edx_arg"]
    enter(CS_GLOBAL)
    if mem[LIST_HEAD] == 0:
        mem[LIST_HEAD] = LIST_HEAD
        if mutation != "empty_half_init":
            mem[LIST_HEAD + 4] = LIST_HEAD
        leave(CS_GLOBAL)
        return {"mem": mem, "events": events, "eax": 1 if mutation == "empty_returns_1" else 0}
    node = mem[LIST_HEAD + 4]
    if mutation != "tail_checks_skipped" and (node == LIST_HEAD or node == 0):
        leave(CS_GLOBAL)
        return {"mem": mem, "events": events, "eax": 0}
    block = node - 0x10
    index = mem[block + 4] if mutation == "idx_from_count" else mem[block]
    slot = SLOT_BASE + 24 * index
    enter(slot)
    if mutation != "relink_anchor_dropped":
        mem[rec + 0xC] = block + 8
    t = mem[block + 0xC]
    mem[rec + 0x10] = t
    if mutation != "relink_target_dropped":
        mem[t] = rec + 0xC
    mem[block + 0xC] = rec + 0x10 if mutation == "relink_next_wrong" else rec + 0xC
    if mutation != "release_dropped":
        leave(slot)
    if mutation != "count_dropped":
        mem[block + 4] += 1
    if mutation != "global_count_dropped":
        mem[COUNTER] += 1
    p = mem[node]
    q = mem[node + 4]
    if mutation == "unlink_swapped":
        mem[p] = q
        mem[q + 4] = p
    else:
        mem[p + 4] = q
        mem[q] = p
    head = mem[LIST_HEAD] if mutation != "head_reread_first" else case["head_before"]
    mem[node] = head
    nxt = mem[head + 4]
    mem[node + 4] = nxt
    mem[nxt] = node
    if mutation != "insert_anchor_dropped":
        mem[head + 4] = node
    leave(CS_GLOBAL)
    return {"mem": mem, "events": events, "eax": 0 if mutation == "return_zero" else 1}


MUTATIONS = ("time_from_edx", "rec4_from_stack", "rec8_from_edx",
             "empty_half_init", "empty_returns_1", "tail_checks_skipped",
             "idx_from_count", "relink_anchor_dropped", "relink_target_dropped",
             "relink_next_wrong", "release_dropped", "count_dropped",
             "global_count_dropped", "unlink_swapped", "head_reread_first",
             "insert_anchor_dropped", "return_zero")

OBSERVABLES = ("mem", "events", "eax")


class Rig:
    """One emulator; each case seeds the record, the block, the link words,
    the node chain and the globals region, and logs the IAT critical-section
    calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        m = self.machine
        m.hook(TIMER, self.on_timer, 0)
        for iat, name in ((ENTER_IAT, "enter"), (LEAVE_IAT, "leave")):
            slot = emu.STUB + 16 * (len(m.slots) + 1)
            m.slots[slot] = (name, lambda e, n=name: (self.on_iat(e, n), 1))
            m.w32(iat, slot)

    def on_timer(self, e):
        return self.answers["tnow"]

    def on_iat(self, e, name):
        self.events.append((name, e.arg(0)))
        return 0

    def setup(self, spec):
        """A spec: the shape (single, chain, selflink, null_tail, empty), the
        block index and count, the record values, the link word target and
        the chain nodes. The blocks: the record, the slot block, the link
        word and the chain nodes."""
        m = self.machine
        self.events = []
        record = m.alloc(0x20)
        block = m.alloc(0x20)
        word = m.alloc(0x10)
        m.w32(word, spec["w_old"])
        m.w32(block + 0x00, spec["index"])
        m.w32(block + 0x04, spec["count"])
        m.w32(block + 0x08, spec["w1"])
        node = block + 0x10
        shape = spec["shape"]
        if shape == "single":
            nodes = {}
            m.w32(node, LIST_HEAD)
            m.w32(node + 4, LIST_HEAD)
            m.w32(LIST_HEAD, node)
            m.w32(LIST_HEAD + 4, node)
        elif shape == "chain":
            first = m.alloc(0x10)
            second = m.alloc(0x10)
            head_node = m.alloc(0x10)
            after = m.alloc(0x10)
            m.w32(node, second)
            m.w32(node + 4, first)
            m.w32(first, 0)
            m.w32(first + 4, node)
            m.w32(second, first)
            m.w32(second + 4, 0)
            m.w32(head_node, 0)
            m.w32(head_node + 4, after)
            m.w32(LIST_HEAD, head_node)
            m.w32(LIST_HEAD + 4, node)
            nodes = {"first": first, "second": second,
                     "head_node": head_node, "after": after}
        elif shape == "selflink":
            m.w32(LIST_HEAD, LIST_HEAD)
            m.w32(LIST_HEAD + 4, LIST_HEAD)
            nodes = {}
        elif shape == "null_tail":
            head_node = m.alloc(0x10)
            m.w32(LIST_HEAD, head_node)
            m.w32(LIST_HEAD + 4, 0)
            nodes = {"head_node": head_node}
        else:                                   # empty
            m.w32(LIST_HEAD, 0)
            if spec.get("stale_tail"):
                m.w32(LIST_HEAD + 4, spec["stale_tail"])
            nodes = {}
        t = record + 0x14 if spec["t_in_record"] else word
        m.w32(block + 0x0C, t)
        m.w32(COUNTER, spec["counter0"])
        self.answers = {"tnow": spec["tnow"]}
        mirror = {}
        for base, size in ((record, 0x20), (block, 0x20), (word, 0x10)):
            for addr in range(base, base + size, 4):
                mirror[addr] = m.r32(addr)
        for addr in nodes.values():
            for off in range(0, 0x10, 4):
                mirror[addr + off] = m.r32(addr + off)
        for addr in range(WATCH_FROM, WATCH_TO, 4):
            mirror[addr] = m.r32(addr)
        return dict(spec, record=record, block=block, word=word, node=node,
                    t=t, mirror=mirror, head_before=m.r32(LIST_HEAD))

    def run(self, case):
        m = self.machine
        self.eax = m.call(FUNC, case["stack_arg"], ecx=case["record"],
                          edx=case["edx_arg"], limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self, case):
        mem = {}
        for addr in case["mirror"]:
            mem[addr] = self.machine.r32(addr)
        return {"mem": mem, "events": list(self.events),
                "eax": self.eax & 0xFFFFFFFF}


def case(shape="single", index=3, count=5, w_old=0x111, w1=0x222,
         tnow=0xAA, edx_arg=0xBB, stack_arg=0xCC, counter0=0,
         t_in_record=False, stale_tail=0):
    return {"shape": shape, "index": index, "count": count, "w_old": w_old,
            "w1": w1, "tnow": tnow, "edx_arg": edx_arg,
            "stack_arg": stack_arg, "counter0": counter0,
            "t_in_record": t_in_record, "stale_tail": stale_tail}


def fixed_cases():
    """The move with a single-node list; the sentinel tail; a null tail;
    the empty-list init; the move over a multi-node chain; a slot index
    far from the array; the link word inside the record block; a large
    index; an empty list with a stale tail word."""
    return [
        case(),                                            # f1 the move
        case(shape="selflink", index=1, count=2),          # f2 sentinel tail
        case(shape="null_tail", index=2, count=3),         # f3 null tail
        case(shape="empty"),                               # f4 empty init
        case(shape="chain", index=0, count=0,              # f5 the chain
             w_old=0x333, tnow=0x11, edx_arg=0, stack_arg=0x55),
        case(shape="chain", index=0x21, count=7,           # f6 far slot
             w_old=0, w1=0xFFFFFFFF),
        case(t_in_record=True, index=4, count=9),          # f7 aliasing t
        case(shape="single", index=0xFF, count=1,          # f8 large index
             tnow=0xFFFFFFFF, edx_arg=0xFFFFFFFF, stack_arg=1),
        case(shape="empty", stale_tail=0x5678),            # f9 stale tail
    ]


def random_case(rng):
    """The shape any of the five; the index and count any value; the record
    values any value; the link word in the fixture word or in the record;
    the chain nodes seeded per shape."""
    shape = rng.choice(["single", "single", "chain", "selflink",
                        "null_tail", "empty"])
    stale = rng.getrandbits(32) if shape == "empty" and rng.randrange(2) == 0 else 0
    return case(shape=shape, index=rng.getrandbits(32) & 0x3F,
                count=rng.getrandbits(32), w_old=rng.getrandbits(32),
                w1=rng.getrandbits(32), tnow=rng.getrandbits(32),
                edx_arg=rng.getrandbits(32), stack_arg=rng.getrandbits(32),
                counter0=rng.getrandbits(32),
                t_in_record=rng.randrange(4) == 0, stale_tail=stale)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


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
            rig.run(case)
            got = rig.observe(case)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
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
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} game_slot_init")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()