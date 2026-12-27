# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004124b0 (smem_find_next_heap) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python smem_find_next_heap.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004124b0

`FUN_004124b0` (0x4124b0..0x412650, Stdcall with three stack dwords and RET 0xc: a hint id, an
out-word pointer and the report template; its callers include archive_mem_dump
(archive-mem-dump.md's enumeration loop hands back "the next record, or the end
of the list") and two sites in FUN_00413100) walks the debug allocator's chunk
records and fills the template with the next one after the hint:

    if !gate: gate = smem_heap_init();          # FUN_00411cd0, sets [7788d0]
    if !gate: report(0x8510007d, "SMemFindNextHeap()", -1); return 0   # FUN_004117a0
    if !out || template[0] != 0x128: assert(0x57); return 0            # FUN_0041c340
    memset(template + 4, 0, template[0] - 4)   # FUN_0041d300, native; the size word guards it
    class = hint & 0xff                        # the walk starts at this chunk class
    last = 0                                   # [EBP-4], the id seen most recently
    for cls in class..255:                     # no wrap-around past 255
        enter (&cs[cls])                       # [6cc218]; one CS per class at 0x776cc0+cls*0x18
        for node in head[cls] (7768b8, linked by +0):
            if !node[+0x10]: continue          # an empty record is skipped whole
            if last == hint and node.id != hint:      # a change after the hint's id
                *out = template[+4] = node.id
                template[+0x10c] = node[+0x5c]
                strncpy(template + 8, node + 0x60, 0x104)    # FUN_004135d0, native strlcpy
                template[+0x11c] = 0x7fffffff
                for the hit node and each later record of this class with id == *out:
                    template[+0x114] += node[+0x2c] + node[+0x34]
                    template[+0x118] += node[+0x30] + node[+0x34]
                    template[+0x120] += node[+0x14]
                    template[+0x124] += node[+0x18]
                leave; return 1
            last = node.id
        leave                                   # [6cc214]
    *out = 0; return 0                           # the end of the list

The rig scripts the chunk classes as synthetic linked records and hooks the
init, the report, the assert and the two critical-section thunks (through the
IAT words at 0x6cc218 / 0x6cc214); memset and strlcpy run on game.exe's own
bytes. The observables are the ordered hook log, the EAX answer, the out word
and the full 0x130-byte template after the run. `--mutation-check` plants one
defect at a time in the model; each must be caught. Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP

FUNC = 0x4124B0
NAME = "smem_find_next_heap"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
GATE_WORD = 0x7788D0                 # the initialised switch of [0x7788d0]
INIT = 0x411CD0                      # smem heap init, nstack 0 (chat-ignorelist.md:31)
REPORT = 0x4117A0                    # the error report (code in ESI), nstack 2
ASSERT = 0x41C340                    # last-error reporter, RET 4
ENTER_CS_IAT = 0x6CC218              # EnterCriticalSection through the IAT
LEAVE_CS_IAT = 0x6CC214              # LeaveCriticalSection through the IAT
HEADS = 0x7768B8                     # one record-list head per chunk class
CS_BASE = 0x776CC0                   # one critical section per class, 0x18 bytes
REPORT_CODE = 0x8510_007D            # the ESI value on the report path
REPORT_TEXT = "SMemFindNextHeap()"
TEMPLATE_SIZE_WORD = 0x128           # the template's guard word
TEMPLATE_BLOCK = 0x130               # the bytes compared after the run
NAME_SPAN = 0x104                    # strlcpy bound of the name copy
LIMIT = 200000
PATTERN = b"\xAA\xBB\xCC\xDD"        # the rig's pre-run filler for the template


def u32(value):
    return value & M32


def node_bytes(record):
    """One scripted chunk record as the game would read it."""
    body = bytearray(0x180)

    def put(off, value):
        body[off:off + 4] = u32(value).to_bytes(4, "little")

    stats = record.get("stats", (0, 0, 0, 0, 0))     # a..e at +0x14/+0x18/+0x2c/+0x30/+0x34
    put(4, record["id"])
    put(0x10, record.get("flag", 1))
    put(0x14, stats[0])
    put(0x18, stats[1])
    put(0x2C, stats[2])
    put(0x30, stats[3])
    put(0x34, stats[4])
    put(0x5C, record.get("f", 0))
    name = record.get("name", b"")
    body[0x60:0x60 + len(name)] = name
    return bytes(body)


def build(machine, records):
    """The scripted records as addresses, ready for the head and link writes."""
    chain = []
    for record in records:
        addr = machine.alloc(0x180)
        machine.mu.mem_write(addr, node_bytes(record))
        chain.append((record, addr))
    return chain


def parse(case, mutation):
    """The model: the hook log, the answer, the out word and the template bytes."""
    (gate_pre, init_ok, tmpl_word0, hint, nodes_by_class, slot_first) = case
    log = []
    gate = gate_pre
    if gate == 0:
        log.append(("init",))
        gate = 1 if (init_ok or mutation == "init_gate_ignored") else 0
    if gate == 0 and mutation != "report_never":
        log.append(("report", REPORT_CODE, REPORT_TEXT, M32))   # the -1 detail word
        return {"result": 0, "log": tuple(log), "out": slot_first, "tmpl": None}
    exp = bytearray(TEMPLATE_BLOCK)
    exp[0:4] = u32(tmpl_word0).to_bytes(4, "little")
    # a pattern with no zero bytes at any position, so an off-by-one on the
    # zeroed span cannot hide behind a zero filler byte
    filled = PATTERN * (TEMPLATE_BLOCK // 4 - 1)
    exp[4:] = filled
    if tmpl_word0 != TEMPLATE_SIZE_WORD and mutation != "assert_guard_dropped":
        log.append(("assert", 0x57))
        return {"result": 0, "log": tuple(log), "out": slot_first, "tmpl": bytes(exp)}
    if mutation != "template_not_zeroed":
        span = tmpl_word0 - (5 if mutation == "template_zero_span_off" else 4)
        exp[4:4 + max(span, 0)] = b"\x00" * max(span, 0)

    def put(off, value):
        exp[off:off + 4] = u32(value).to_bytes(4, "little")

    out = slot_first
    result = 0
    last = 0
    start = hint & 0xFF
    if mutation == "class_start_off_by_one":
        start = (start + 1) & 0xFF
    order = range(start, 256)
    if mutation == "class_start_wraps":
        order = list(range(start, 256)) + list(range(0, start))
    for cls in order:
        cs = CS_BASE + cls * 0x18
        log.append(("enter_cs", cs))
        records = nodes_by_class.get(cls, [])
        if mutation == "local8_reset_per_class":
            last = 0
        hit_index = None
        for index, record in enumerate(records):
            ident = u32(record["id"])
            if record.get("flag", 1) == 0 and mutation != "flag0_updates_last":
                continue
            if last == hint and (ident != hint or mutation == "same_id_also_hits"):
                hit_index = index
                break
            last = ident
        if hit_index is None:
            log.append(("leave_cs", cs))
            continue
        hit = records[hit_index]
        result = 1
        out = u32(hit["id"])
        put(4, out)
        name = hit.get("name", b"")
        # strlcpy semantics: at most span-1 characters copied, then the NUL
        limit = NAME_SPAN - 1 + (1 if mutation == "strncpy_size_off" else 0)
        block = bytearray(name[:limit] + b"\x00")
        block += b"\x00" * (NAME_SPAN - len(block))
        exp[8:8 + NAME_SPAN] = block[:NAME_SPAN]
        put(0x10C, hit.get("f", 0))
        if mutation != "commit_word_not_set":
            put(0x11C, 0x7FFFFFFE if mutation == "commit_word_wrong" else 0x7FFF_FFFF)
        total_a = total_b = total_regions = total_max = 0
        for record in records[hit_index:]:
            ident = u32(record["id"])
            compare_id = hint if mutation == "accumulate_vs_hint" else out
            if ident != compare_id:
                continue
            a, b, c, d, e = record.get("stats", (0, 0, 0, 0, 0))
            if mutation == "stats_a_b_swapped":
                a, b = b, a
            total_a += a
            total_b += b
            total_regions += (c + (e if mutation != "accumulate_pair_off" else 0))
            total_max += d + e
        put(0x114, total_regions)
        put(0x118, total_max)
        put(0x120, total_a)
        put(0x124, total_b)
        if mutation != "leave_after_hit_skipped":
            log.append(("leave_cs", cs))
        return {"result": result, "log": tuple(log), "out": out, "tmpl": bytes(exp)}
    if mutation != "slot_not_cleared":
        out = 0
    return {"result": result, "log": tuple(log), "out": out, "tmpl": bytes(exp)}


class Rig:
    """The emulated game with the init, report, assert and CS thunks hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.answers = {}
        machine = self.machine
        self.out_slot = machine.alloc(8)
        self.template = machine.alloc(0x140)
        enter = machine.r32(ENTER_CS_IAT)
        leave = machine.r32(LEAVE_CS_IAT)
        machine.slots[enter] = ("enter_cs", self.on_enter_cs)
        machine.slots[leave] = ("leave_cs", self.on_leave_cs)
        machine.hook(INIT, self.on_init, 0)
        machine.hook(REPORT, self.on_report, 2)
        machine.hook(ASSERT, self.on_assert, 1)

    def on_enter_cs(self, machine):
        self.events.append(("enter_cs", machine.arg(0)))
        return (0, 1)                       # the call ignores the answer

    def on_leave_cs(self, machine):
        self.events.append(("leave_cs", machine.arg(0)))
        return (0, 1)

    def on_init(self, machine):
        self.events.append(("init",))
        if self.answers["init_ok"]:
            machine.w32(GATE_WORD, 1)
        return 0

    def on_report(self, machine):
        code = machine.mu.reg_read(UC_X86_REG_ESI)
        self.events.append(("report", code, machine.cstr(machine.arg(0)),
                            machine.arg(1)))
        return 0

    def on_assert(self, machine):
        self.events.append(("assert", machine.arg(0)))
        return 1

    def run(self, case, built):
        (gate_pre, init_ok, tmpl_word0, hint, _records, slot_first) = case
        machine = self.machine
        self.events = []
        self.answers = {"init_ok": init_ok}
        machine.w32(GATE_WORD, gate_pre & M32)
        machine.w32(self.out_slot, slot_first & M32)
        machine.mu.mem_write(self.template, PATTERN * (0x140 // 4))
        machine.w32(self.template, tmpl_word0 & M32)
        for cls in range(256):
            machine.w32(HEADS + cls * 4, 0)
        for cls, chain in built.items():
            for index, (_record, addr) in enumerate(chain):
                nxt = chain[index + 1][1] if index + 1 < len(chain) else 0
                machine.mu.mem_write(addr, u32(nxt).to_bytes(4, "little"))
            machine.w32(HEADS + cls * 4, chain[0][1])
        machine.call(FUNC, hint & M32, self.out_slot, self.template, limit=LIMIT,
                     require_return=True)
        return {"result": machine.mu.reg_read(UC_X86_REG_EAX),
                "log": tuple(self.events),
                "out": machine.r32(self.out_slot),
                "tmpl": bytes(machine.read(self.template, TEMPLATE_BLOCK)),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP)}


def record(ident, flag=1, name=b"", stats=(0, 0, 0, 0, 0), f=0):
    return {"id": ident, "flag": flag, "name": name, "stats": stats, "f": f}


def fixed_cases():
    """The default hit, the repeated-id walk, the start-class skip with an
    exhaustion, the accumulate group, the flag-0 skip, both guard answers,
    both init answers and the end of the list."""
    block = record(0x55A3, name=b"block", stats=(7, 9, 11, 13, 17), f=0xF00D)
    group_hint = 0x1234
    return [
        case(hint=0, nodes_by_class={0: [block]}, ),
        case(hint=7, nodes_by_class={0: [record(7), record(7), record(9)]}),
        case(hint=0x1FF, nodes_by_class={0: [record(0x2AA, name=b"far"),
                                             record(1), record(2)],
                                         255: [record(4)]}),
        case(hint=group_hint, nodes_by_class={group_hint & 0xFF: [
            record(group_hint),
            record(0x999, stats=(1, 2, 3, 4, 5)),
            record(0x999, name=b"", stats=(6, 7, 8, 9, 10)),
            record(0x999, flag=0, stats=(11, 12, 13, 14, 15))]}),
        case(hint=0x88, nodes_by_class={0: [record(0x77, flag=0), record(0x88)]}),
        case(tmpl_word0=0),
        case(tmpl_word0=0x130),
        case(gate_pre=0, nodes_by_class={0: [block]}),
        case(gate_pre=0, init_ok=False, nodes_by_class={0: [block]}),
        case(hint=0, nodes_by_class={}, slot_first=0xBEEF),
        case(hint=0, nodes_by_class={0: [record(0), record(0x42)]}),
        case(hint=0x2A, nodes_by_class={0x2A: [record(0x2A), record(0x999)]}),
        case(gate_pre=0, nodes_by_class={0: [block]}),
        case(hint=0, nodes_by_class={254: [record(3), record(9)]}, slot_first=0xBEEF),
        # the id==hint walk carries from one class list into the next: the last
        # node of class 8 is the hint, the first node of class 20 completes it
        case(hint=5, nodes_by_class={8: [record(5), record(5)], 20: [record(9)]}),
        # a dead node with id==hint between two live ones: does the walk stop
        # at the dead node or step over it?
        case(hint=8, nodes_by_class={8: [record(7), record(8, flag=0),
                                         record(9)]}),
        # a hit name longer than the 0x104 span: pins where the copy stops
        case(hint=7, nodes_by_class={7: [record(7),
                                         record(9, name=b"N" * 300)]}),
    ]


MUTATIONS = (
    "init_gate_ignored", "report_never", "assert_guard_dropped",
    "template_not_zeroed", "template_zero_span_off", "class_start_off_by_one",
    "class_start_wraps", "local8_reset_per_class", "flag0_updates_last",
    "same_id_also_hits", "accumulate_vs_hint", "accumulate_pair_off",
    "stats_a_b_swapped", "commit_word_not_set", "strncpy_size_off",
    "leave_after_hit_skipped", "slot_not_cleared",
)


def random_case(rng):
    """Random hints (the low byte far from any populated class sometimes),
    random record groups with ids around the hint, flag-0 records and long
    names past the strlcpy bound."""
    populated = {}
    for _ in range(rng.choice([1, 2, 3])):
        cls = rng.randrange(256)
        size = rng.randrange(1, 4)
        base_id = rng.randrange(0, 64)
        records = [record(base_id + rng.choice([0, 0, 1]),
                          flag=rng.choice([1, 1, 0]),
                          name=b"n" * rng.choice([3, 40, 300]),
                          stats=tuple(rng.randrange(-8, 64) for _ in range(5)),
                          f=rng.getrandbits(16))
                   for _ in range(size)]
        populated[cls] = records
    return case(gate_pre=rng.choice([1, 1, 0]), init_ok=rng.choice([True, True, False]),
                tmpl_word0=rng.choice([TEMPLATE_SIZE_WORD, TEMPLATE_SIZE_WORD, 0x130]),
                hint=rng.randrange(0, 0x4000), nodes_by_class=populated,
                slot_first=rng.getrandbits(24))


def case(gate_pre=1, init_ok=True, tmpl_word0=TEMPLATE_SIZE_WORD, hint=0,
         nodes_by_class=None, slot_first=0):
    return (gate_pre, init_ok, tmpl_word0, hint, nodes_by_class or {}, slot_first)


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "log":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"step {index}: got={left!r} want={right!r}"
        return f"{len(got)} steps against {len(want)}"
    if key == "tmpl":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"byte {index}: got={left!r} want={right!r}"
        return f"{len(got)} bytes against {len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    specs = list(fixed_cases())
    while len(specs) < count:
        specs.append(random_case(rng))
    for number, spec in enumerate(specs):
        built = {cls: build(rig.machine, records)
                 for cls, records in spec[4].items()}
        got = rig.run(spec, built)
        want = parse(spec, mutation)
        if want["tmpl"] is not None and got["tmpl"] != want["tmpl"]:
            return (f"case {number} FUN_{FUNC:08x} inputs={spec[:4]!r} tmpl: "
                    f"{describe('tmpl', got['tmpl'], want['tmpl'])}")
        for key in ("result", "out"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec[:4]!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["log"] != want["log"]:
            return (f"case {number} FUN_{FUNC:08x} inputs={spec[:4]!r} log: "
                    f"{describe('log', got['log'], want['log'])}")
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} inputs={spec[:4]!r} eip: "
                    f"got=0x{got['eip']:08x} want=0x{emu.RET_MAGIC:08x}")
        entry_stack = emu.STACK + emu.STACK_SIZE - 0x1000
        if got["esp"] != entry_stack:
            return (f"case {number} FUN_{FUNC:08x} inputs={spec[:4]!r} esp: "
                    f"got=0x{got['esp']:08x} want=0x{entry_stack:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=80)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()