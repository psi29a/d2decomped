# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0040a080 (pool_alloc) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python pool_alloc.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0040a080

1. FUN_0040a080 (0x40a080..0x40a1ea, 358 bytes, `RET 8`) takes ECX a pool, EDX
   a size and two stack words: the assert file and its line. A null pool takes
   the global one at 0x74f104. It answers a pointer.
2. With the flag at 0x74f0e8 clear it first runs `FUN_00409dd0(0, "Global Pool
   System", 0x40000, 0x8000)`.
3. A pool whose first word is nonzero, and a size whose class (`FUN_004091b0`)
   reaches the pool's +0x1c, both hand the pool, the size and the two words to
   `FUN_00409770` and answer what it answers.
4. Otherwise the class picks a 0x30-byte header at pool + 0x20, `Enter-
   CriticalSection` takes it, `FUN_00409700` answers a slot index and writes a
   block into the caller's line word, and an index at or past the header's
   +0x1c asserts line 0x4f3.
5. A null block releases the header and asserts line 0x4f8.
6. The block's +8 count goes up by one; its bit — `index & 0x1f` of the dword
   at block + 4 plus `(index >> 5) * 4` — is read and set, and a bit already
   set asserts line 0x4ff.
7. A block that reaches the header's +0x1c while holding a next block that is
   not full leaves the chain the header's +0x28 heads and joins the chain the
   header's +0x2c points at; a null tail asserts line 0x50d.
8. `LeaveCriticalSection` releases the header and the answer is the block's
   data word plus the header's +0x18 stride times the index.

## The oracle

The six helpers and the two critical-section imports are the oracle's: each
records the registers and the stack words the body passed and answers a scripted
value, the block-take writing its block into the out word the body passes. A
case builds a pool with its class headers and the blocks the take can answer,
runs the body over them and compares the ordered events, the answer and the
memory the body may write: the two chain words of the class header, the count,
the two links and the bit word of the block, and the links of its neighbours.
Eighteen planted bugs are checked: the pool init dropped, the pool's first word
ignored, the class bound dropped, the class stride wrong, the two critical
section calls dropped, the index bound dropped, the count left alone, the bit
test and the bit set dropped, the bit word placed without its scaling, the
block-full test dropped, the next block's fullness ignored, the three unlink
writes dropped, the tail append dropped and the stride multiply dropped.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_ECX
from unicorn.x86_const import UC_X86_REG_EDX, UC_X86_REG_ESI

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40A080
NAME = "pool_alloc"

POOL_INIT = 0x409DD0          # FUN_00409dd0(0, name, reserve, commit)
SIZE_CLASS = 0x4091B0         # FUN_004091b0(size), the class in EAX
BLOCK_TAKE = 0x409700         # FUN_00409700(class header, out word), ret 4
BIG_ALLOC = 0x409770          # FUN_00409770(pool, size, file, line), ret 0x8
ASSERT_LINE = 0x408090        # FUN_00408090(line) answers the message
FATAL = 0x408A60              # FUN_00408a60(file, message)
EXIT = 0x681E09               # FUN_00681e09(-1)
ENTER_SLOT = 0x6CC218         # the import pointer, EnterCriticalSection
LEAVE_SLOT = 0x6CC214         # the import pointer, LeaveCriticalSection
INIT_FLAG = 0x74F0E8          # the pool system is up
DEFAULT_POOL = 0x74F104       # the pool a null first argument takes
POOL_NAME = 0x6CD348          # the string "Global Pool System"
ASSERT_FILE = 0x6CC837        # the file the assert messages carry
INIT_RESERVE, INIT_COMMIT = 0x40000, 0x8000
LINE_INDEX, LINE_NO_BLOCK = 0x4F3, 0x4F8
LINE_BIT_TAKEN, LINE_NO_TAIL = 0x4FF, 0x50D

POOL_CLASSES = 16             # the class headers a pool of the oracle holds
POOL_SIZE = 0x20 + (POOL_CLASSES + 1) * 0x30
CLASS_SIZE = 0x30
CLASS_FIRST = 0x20
POOL_UP, POOL_LIMIT = 0x0, 0x1C     # the pool's up word and its class count
CLASS_STRIDE, CLASS_LIMIT = 0x18, 0x1C
CLASS_HEAD, CLASS_TAIL = 0x28, 0x2C
BLOCK_DATA, BLOCK_BITS, BLOCK_USED = 0x0, 0x4, 0x8
BLOCK_PREV, BLOCK_NEXT = 0xC, 0x10
BLOCK_SIZE, BITS_SIZE = 0x20, 0x40
# the body's own frame: the call lays the return address and the two words, then
# the prologue pushes EBP
FRAME_EBP = emu.STACK + emu.STACK_SIZE - 0x1000 - 16
OUT_SLOT = FRAME_EBP + 0xC            # the caller's line word, the take's out
CALL_LIMIT = 400000


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _reg(e, name):
    constant = {"EAX": UC_X86_REG_EAX, "EBX": UC_X86_REG_EBX, "ECX": UC_X86_REG_ECX,
                "EDX": UC_X86_REG_EDX, "ESI": UC_X86_REG_ESI}[name]
    return _u32(e.mu.reg_read(constant))


class Rig:
    """One emulator for many runs; the helpers are the oracle's and the body
    runs as game.exe wrote it."""

    def __init__(self, machine):
        self.machine = machine
        self.trace = []
        self.answers = {}

    def install(self):
        m = self.machine
        m.hook(POOL_INIT, self.init, 0)
        m.hook(SIZE_CLASS, self.size_class, 0)
        m.hook(BLOCK_TAKE, self.take, 1)
        m.hook(BIG_ALLOC, self.big, 2)
        m.hook(ASSERT_LINE, self.assert_line, 0)
        m.hook(FATAL, self.fatal, 0)
        m.hook(EXIT, self.on_exit, 0)
        for slot, handler in ((ENTER_SLOT, self.enter), (LEAVE_SLOT, self.leave)):
            stub = m.r32(slot)
            m.slots[stub] = (m.slots[stub][0], lambda _e, h=handler: (h(_e), 1))

    def answer(self, kind, default=0):
        answers = self.answers.get(kind, ())
        return answers[0] if answers else default

    def init(self, e):
        self.trace.append(("init", _u32(e.arg(0)), _u32(e.arg(1)),
                           _u32(e.arg(2)), _u32(e.arg(3))))
        return 0

    def size_class(self, e):
        self.trace.append(("class", _reg(e, "EAX")))
        return self.answer("class")

    def take(self, e):
        out = _u32(e.arg(0))
        self.trace.append(("take", _reg(e, "ESI"), out))
        index, block = self.answer("take", (0, 0))
        self.machine.w32(out, block)
        return index

    def big(self, e):
        self.trace.append(("big", _reg(e, "ECX"), _reg(e, "EDX"),
                           _u32(e.arg(0)), _u32(e.arg(1))))
        return self.answer("big")

    def enter(self, e):
        self.trace.append(("enter", _u32(e.arg(0))))
        return 0

    def leave(self, e):
        self.trace.append(("leave", _u32(e.arg(0))))
        return 0

    def assert_line(self, e):
        line = _u32(e.arg(0))
        self.trace.append(("assert", line))
        return self.answer("message")

    def fatal(self, e):
        self.trace.append(("fatal", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def on_exit(self, e):
        self.trace.append(("exit", _u32(e.arg(0))))
        raise Fatal(_u32(e.arg(0)))

    def run(self, cfg):
        """The events, the answer and the memory the run leaves."""
        machine = self.machine
        self.trace = []
        self.answers = {"class": [cfg["kind"]], "take": [(cfg["index"], cfg["block"])],
                        "big": [cfg["big_answer"]], "message": [cfg["message"]]}
        for addr, value in cfg["watch"].items():
            machine.w32(addr, value)
        machine.w32(INIT_FLAG, cfg["flag"])
        ended, answer = "return", 0
        try:
            answer = machine.call(FUNC, cfg["file"], cfg["line"],
                                  ecx=0 if cfg["null_pool"] else cfg["pool"],
                                  edx=cfg["size"], limit=CALL_LIMIT)
        except Fatal:
            ended = "exit"
        return {"events": tuple(self.trace), "answer": answer, "ended": ended,
                "memory": tuple((addr, machine.r32(addr)) for addr in cfg["watch"])}


def self_check(machine):
    """The helper entries the oracle replaces hold code."""
    for name, addr in (("pool init", POOL_INIT), ("size class", SIZE_CLASS),
                       ("block take", BLOCK_TAKE), ("big alloc", BIG_ALLOC),
                       ("assert line", ASSERT_LINE), ("fatal", FATAL),
                       ("exit", EXIT)):
        if machine.read(addr, 1) == b"\x00":
            raise SystemExit(f"{name} at {addr:#x} holds no code")
    for name, slot in (("enter", ENTER_SLOT), ("leave", LEAVE_SLOT)):
        stub = machine.r32(slot)
        if not emu.STUB <= stub < emu.STUB + emu.STUB_SIZE:
            raise SystemExit(f"{name} at {slot:#x} holds no import stub")


def build(machine, seed, **overrides):
    """A pool with its class headers, a block and the blocks it links to."""
    rng = random.Random(seed)
    cfg = dict(up=rng.choice((0, 0, 1)), flag=rng.choice((0, 0, 1)),
               size=rng.randint(1, 0x400), null_pool=rng.choice((0, 0, 1)),
               kind=rng.randrange(POOL_CLASSES), index=rng.randrange(0, 0x40),
               limit=rng.randint(1, 8), stride=rng.choice((0x10, 0x20, 0x30, 0x40)),
               used=rng.randint(0, 7), next_used=rng.randint(0, 7),
               has_next=rng.choice((0, 1, 1)), has_prev=rng.choice((0, 0, 1)),
               has_tail=rng.choice((0, 1, 1)), taken=rng.choice((0, 0, 1)))
    cfg.update(overrides)
    cfg["pool"] = machine.alloc(POOL_SIZE)
    cfg["file"] = machine.put(b".\\SRC\\Pool.cpp")
    cfg["line"] = rng.randint(0, 0x1000)
    cfg["big_answer"] = rng.randint(0x1000, 0x7FFFFF)
    cfg["message"] = rng.randint(0x400000, 0x600000)
    cfg["data"] = machine.alloc(BLOCK_SIZE * 16)
    cfg["bits"] = machine.alloc(BITS_SIZE)
    scripted_block = cfg.get("block")
    cfg["fixture_block"] = machine.alloc(BLOCK_SIZE)
    cfg["block"] = cfg["fixture_block"] if scripted_block is None else scripted_block
    fixture = cfg["block"] if cfg["block"] else cfg["fixture_block"]
    cfg["next"] = machine.alloc(BLOCK_SIZE) if cfg["has_next"] else 0
    cfg["prev"] = machine.alloc(BLOCK_SIZE) if cfg["has_prev"] else 0
    pool = DEFAULT_POOL if cfg["null_pool"] else cfg["pool"]
    cfg["used_pool"] = pool
    cfg["classes"] = overrides.get("pool_classes") or rng.randint(1, POOL_CLASSES)
    machine.w32(pool + POOL_UP, cfg["up"])
    machine.w32(pool + POOL_LIMIT, cfg["classes"])
    for index in range(POOL_CLASSES):
        head = machine.alloc(BLOCK_SIZE) if rng.choice((0, 1)) else 0
        tail = machine.alloc(BLOCK_SIZE) if rng.choice((0, 1)) else 0
        machine.w32(pool + CLASS_FIRST + index * CLASS_SIZE + CLASS_LIMIT,
                    rng.randint(1, 8))
        machine.w32(pool + CLASS_FIRST + index * CLASS_SIZE + CLASS_STRIDE,
                    rng.choice((0x10, 0x20, 0x30, 0x40)))
        machine.w32(pool + CLASS_FIRST + index * CLASS_SIZE + CLASS_HEAD, head)
        machine.w32(pool + CLASS_FIRST + index * CLASS_SIZE + CLASS_TAIL, tail)
    machine.w32(fixture + BLOCK_DATA, cfg["data"])
    machine.w32(fixture + BLOCK_BITS, cfg["bits"])
    machine.w32(fixture + BLOCK_USED, cfg["used"])
    machine.w32(fixture + BLOCK_PREV, cfg["prev"])
    machine.w32(fixture + BLOCK_NEXT, cfg["next"])
    for block, used in ((cfg["next"], cfg["next_used"]),):
        if block:
            machine.w32(block + BLOCK_DATA, cfg["data"] + 0x400)
            machine.w32(block + BLOCK_BITS, cfg["bits"] + 0x20)
            machine.w32(block + BLOCK_USED, used)
            machine.w32(block + BLOCK_PREV, 0)
            machine.w32(block + BLOCK_NEXT, 0)
    if cfg["prev"]:
        machine.w32(cfg["prev"] + BLOCK_DATA, cfg["data"] + 0x800)
        machine.w32(cfg["prev"] + BLOCK_BITS, cfg["bits"] + 0x10)
        machine.w32(cfg["prev"] + BLOCK_USED, cfg["used"])
        machine.w32(cfg["prev"] + BLOCK_PREV, 0)
        machine.w32(cfg["prev"] + BLOCK_NEXT, 0)
    header = pool + CLASS_FIRST + cfg["kind"] * CLASS_SIZE
    cfg["header"] = header
    cfg["stride_value"] = machine.r32(header + CLASS_STRIDE)
    cfg["limit_value"] = overrides.get("limit") or machine.r32(header + CLASS_LIMIT)
    machine.w32(header + CLASS_LIMIT, cfg["limit_value"])
    if "index" not in overrides:
        cfg["index"] = rng.randrange(cfg["limit_value"])
    cfg["tail"] = 0 if not cfg["has_tail"] else machine.r32(header + CLASS_TAIL)
    machine.w32(header + CLASS_TAIL, cfg["tail"])
    word = cfg["bits"] + (cfg["index"] >> 5) * 4
    cfg["word"] = word
    watch = {header + CLASS_HEAD: machine.r32(header + CLASS_HEAD),
             header + CLASS_TAIL: machine.r32(header + CLASS_TAIL),
             fixture + BLOCK_USED: cfg["used"],
             fixture + BLOCK_PREV: cfg["prev"],
             fixture + BLOCK_NEXT: cfg["next"],
             word: 0}
    if cfg["next"]:
        watch[cfg["next"] + BLOCK_PREV] = 0
    if cfg["prev"]:
        watch[cfg["prev"] + BLOCK_NEXT] = 0
    if cfg["tail"]:
        watch[cfg["tail"] + BLOCK_NEXT] = machine.r32(cfg["tail"] + BLOCK_NEXT)
    for offset in (0, 4):
        watch.setdefault(cfg["bits"] + offset, 0)
    if cfg["taken"]:
        watch[word] = 1 << (cfg["index"] & 0x1F)
    cfg["watch"] = watch
    return cfg


def model(cfg, claim=None):
    """The events, the answer and the memory the run should leave; a claim
    plants one wrong rule the real code has to break."""
    events = []
    writes = dict(cfg["watch"])
    if cfg["flag"] == 0 and claim != "init_dropped":
        events.append(("init", 0, POOL_NAME, INIT_RESERVE, INIT_COMMIT))
    pool = cfg["used_pool"]
    if cfg["up"] and claim != "up_test_dropped":
        events.append(("big", pool, cfg["size"], cfg["file"], cfg["line"]))
        return events, cfg["big_answer"], writes
    kind = cfg["kind"]
    events.append(("class", cfg["size"]))
    if kind >= cfg["classes"] and claim != "class_bound_dropped":
        events.append(("big", pool, cfg["size"], cfg["file"], cfg["line"]))
        return events, cfg["big_answer"], writes
    stride = CLASS_SIZE if claim != "class_stride_dropped" else CLASS_SIZE - 8
    header = pool + CLASS_FIRST + kind * stride
    if claim != "enter_dropped":
        events.append(("enter", header))
    index = cfg["index"]
    block = cfg["block"]
    events.append(("take", header, OUT_SLOT))
    limit = cfg["limit_value"]
    if index >= limit and claim != "index_bound_dropped":
        return _stop(events, writes, LINE_INDEX, cfg)
    if block == 0 and claim != "leave_dropped":
        events.append(("leave", header))
        return _stop(events, writes, LINE_NO_BLOCK, cfg)
    used = _u32(cfg["used"] + 1)
    if claim != "count_not_bumped":
        writes[cfg["block"] + BLOCK_USED] = used
    word = cfg["bits"] + (index >> 5)
    if claim != "bit_word_off":
        word = cfg["bits"] + (index >> 5) * 4
    mask = 1 << (index & 0x1F)
    taken = writes.get(word, 0) & mask
    if taken and claim != "bit_test_dropped":
        return _stop(events, writes, LINE_BIT_TAKEN, cfg)
    if claim != "bit_not_set":
        writes[word] = _u32(writes.get(word, 0) | mask)
    nxt = cfg["next"]
    if used >= limit or claim == "full_check_dropped":
        if nxt and (claim == "next_full_ignored" or cfg["next_used"] < limit):
            prev = cfg["prev"]
            if prev:
                if claim != "prev_link_dropped":
                    writes[cfg["prev"] + BLOCK_NEXT] = nxt
            elif claim != "head_write_dropped":
                writes[header + CLASS_HEAD] = nxt
            if claim != "next_link_dropped":
                writes[nxt + BLOCK_PREV] = prev
            tail = cfg["tail"]
            if tail == 0:
                return _stop(events, writes, LINE_NO_TAIL, cfg)
            if claim != "tail_append_dropped":
                writes[tail + BLOCK_NEXT] = cfg["block"]
                writes[cfg["block"] + BLOCK_PREV] = tail
                writes[header + CLASS_TAIL] = cfg["block"]
                writes[cfg["block"] + BLOCK_NEXT] = 0
    if claim != "leave_dropped":
        events.append(("leave", header))
    scale = cfg["stride_value"] if claim != "stride_mul_dropped" else 1
    return events, _u32(cfg["data"] + scale * index), writes


def _stop(events, writes, line, cfg):
    events.append(("assert", line))
    events.append(("fatal", ASSERT_FILE, cfg["message"]))
    events.append(("exit", 0xFFFFFFFF))
    return events, None, writes


def verify(rig, cfg, machine, claim=None):
    events, answer, writes = model(cfg, claim)
    got = rig.run(cfg)
    if got["events"] != tuple(events):
        raise CaseFailure(f"events {list(got['events'])} want {list(events)}")
    if got["ended"] != ("exit" if answer is None else "return"):
        raise CaseFailure(f"ended {got['ended']} want "
                          f"{'exit' if answer is None else 'return'}")
    if answer is not None and got["answer"] != answer:
        raise CaseFailure(f"answer got=0x{got['answer']:08x} want=0x{answer:08x}")
    for addr, want in writes.items():
        seen = dict(got["memory"]).get(addr)
        if seen != _u32(want):
            raise CaseFailure(f"memory at 0x{addr:08x} got=0x{(seen or 0):08x} "
                              f"want=0x{_u32(want):08x}")


FIXED = (
    ("empty_pool", {}),
    ("middle_slot", dict(kind=3, index=5, limit=8, used=2)),
    ("word_one", dict(kind=0, index=33, limit=64, used=1)),
    ("fills_up", dict(used=7, limit=8, has_next=1, next_used=1, has_prev=0)),
    ("prev_set", dict(used=4, limit=4, has_next=1, next_used=0, has_prev=1)),
    ("no_next", dict(used=9, limit=4, has_next=0)),
    ("next_full", dict(used=3, limit=4, has_next=1, next_used=8)),
    ("index_overflow", dict(kind=0, limit=4, index=6)),
    ("null_block", dict(block=0)),
    ("bit_taken", dict(taken=1)),
    ("null_tail", dict(used=2, limit=2, has_next=1, next_used=0, has_tail=0)),
    ("big_pool", dict(up=1)),
    ("class_too_big", dict(kind=15, pool_classes=4)),
    ("default_pool", dict(null_pool=1)),
    ("flag_set", dict(flag=1)),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261215)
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
    self_check(machine)
    rig = Rig(machine)
    rig.install()

    made = 0
    for name, overrides in FIXED:
        cfg = build(machine, args.seed + made, **overrides)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
        made += 1
    while made < args.count:
        cfg = build(machine, args.seed + made)
        try:
            verify(rig, cfg, machine)
        except CaseFailure as err:
            raise SystemExit(f"random case {made} failed: {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} {NAME}")

    if args.mutation_check:
        claims = ("init_dropped", "up_test_dropped", "class_bound_dropped",
                  "class_stride_dropped", "enter_dropped", "leave_dropped",
                  "index_bound_dropped", "count_not_bumped", "bit_test_dropped",
                  "bit_not_set", "bit_word_off", "full_check_dropped",
                  "next_full_ignored", "head_write_dropped", "prev_link_dropped",
                  "next_link_dropped", "tail_append_dropped", "stride_mul_dropped")
        for claim in claims:
            caught = False
            for index, (_label, overrides) in enumerate(FIXED):
                cfg = build(machine, args.seed + 900000 + index, **overrides)
                try:
                    verify(rig, cfg, machine, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            probe = 0
            while not caught and probe < 60:
                cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(rig, cfg, machine, claim=claim)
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