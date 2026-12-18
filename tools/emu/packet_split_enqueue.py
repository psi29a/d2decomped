# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's packet split enqueue (FUN_0052aeb0), the local-delivery
splitter net-join.md:167 cites in the send path.

Run: cd tools/emu && .venv/bin/python packet_split_enqueue.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052aeb0

FUN_0052aeb0 (plain call, no stack words, ECX the buffer, EDX the signed byte
count): while the count is above zero it allocates a 0x210-byte record through
the debug allocator FUN_0040b380 (.\\SRC\\Client.cpp line 0x1fd), asks the packet
size parser FUN_0052b920 (hooked) for the record length, refuses a length above
0x204 (Client.cpp line 0x203) or zero (line 0x204) through the internal-error
trio (FUN_00408090 answering its own return address, FUN_00408a60 over the empty
string at 0x6cc837, FUN_00681e09(-1) which does not return), copies the record
bytes (FUN_006829c0, hooked), stamps the length at +0x204 and GetTickCount
(through the IAT slot 0x6cc260, patched to a hooked stub) at +0x208 with +0x20c
cleared, then links the record behind the tail of DAT_00882ce4 when the record's
first byte is below 0xaf or of DAT_00882cdc when it is 0xaf..0xb4; 0xb5 and
above reports line 0x217 and dies.  The count drops by the length and the buffer
advances by it; a false parser answer ends the walk quietly, while a true
answer with a zero length out-word reports line 0x204 and dies.  The allocator
hands out zeroed heap blocks and the copy writes the record bytes, both hooks
recording their arguments.  No MPQs are read.

    0052aec5  PUSH 0x1fd                      ; Client.cpp line 0x1fd
    0052af14  MOV dword ptr [ESI + 0x204],ECX ; the length
    0052af32  CMP CL,0xaf                     ; the bucket split
    0052af9e  JG 0x0052aec3                   ; the next record
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP,
                               UC_X86_REG_ESP)

FUNC = 0x52AEB0
NAME = "packet_split_enqueue"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ALLOC = 0x40B380          # debug allocator: ECX size, EDX file, stack line and flag
PARSER = 0x52B920         # packet size parser: ECX buffer, EDX count, stack out*, RET 4
COPY = 0x6829C0           # record byte copy: stack dest, src, len
TICK_SLOT = 0x6CC260      # the GetTickCount IAT slot
ASSERT_CALLER = 0x408090  # assert_caller_address: answers its own return address
REPORT = 0x408A60         # takes the name and the caller address
FATAL = 0x681E09          # exit(-1); does not return
HEAD_A = 0x882CE4
HEAD_B = 0x882CDC
FILE_STR = ".\\SRC\\Client.cpp"
EMPTY_STR = 0x6CC837
CALLER_ADDR = 0x52AFB5
NODE = 0x210
LEN_OFF = 0x204
TICK_OFF = 0x208
NEXT_OFF = 0x20C
MAX_LEN = 0x204
LINE = 0x1FD
PATLEN = 0x900
WALK_GUARD = 0x100
SEED_FILL = 0xC3
CALL_LIMIT = 100_000


def signed32(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def filler(index):
    return (index * 47) & 0xFF


def make_pat(hits=None):
    pat = bytearray(filler(index) for index in range(PATLEN))
    for offset, byte in (hits or {}).items():
        pat[offset] = byte
    return bytes(pat)


def case_brief(case):
    return {key: case[key] for key in ("size", "script", "tick", "seed_a", "seed_b")}


def fixed_cases():
    """Hand-picked: a quiet zero and negative count, one record per bucket with
    both bounds, the longest legal record, the three error lines, seeded tails,
    a parser running dry, a length past the count and a huge length."""
    def case(**kw):
        base = {"size": 8, "script": [8], "tick": 0x12345678, "seed_a": 0,
                "seed_b": 0, "hits": {0: 0x42}}
        base.update(kw)
        base["pat"] = make_pat(base["hits"])
        del base["hits"]
        return base
    return [
        case(size=0),                                        # 0: nothing runs
        case(size=-5),                                       # 1: a negative count is quiet
        case(),                                              # 2: one record, bucket A
        case(size=16, script=[4, 4], hits={0: 0x10, 4: 0x20}),          # 3: two in order
        case(size=16, script=[8, 8], hits={0: 0xAF, 8: 0xB4}),          # 4: both B bounds
        case(size=0x204, script=[0x204], hits={0: 0x30}),               # 5: the longest record
        case(size=0x210, script=[0x100, 0x205], hits={0: 0x11}),        # 6: 0x205 dies at 0x203
        case(size=0x20, script=[0x10, 0], hits={0: 0x12}),              # 7: zero dies at 0x204
        case(hits={0: 0xB5}),                                        # 8: 0xb5 dies at 0x217
        case(size=12, script=[4, 4, 4], seed_a=2, seed_b=1,
             hits={0: 0x13, 4: 0x77, 8: 0xAF}),                        # 9: behind seeded tails
        case(size=0x40, script=[0x20], hits={0: 0x55}),                # 10: parser runs dry
        case(size=0x10, script=[0x20], hits={0: 0x56}),                # 11: past the count
        case(script=[0x80000001], hits={0: 0x21}),                    # 12: huge dies at 0x203
        case(size=16, script=[8, 8], hits={0: 0x00, 8: 0xB2}),         # 13: one per bucket
        case(size=0x30, script=[0x10, 0x10, 0x10],
             hits={0: 0x01, 0x10: 0xB0, 0x20: 0x02}),                  # 14: A, B, A
    ]


def random_case(rng):
    size = rng.choice([0, 1, -1, -2, rng.randrange(0, 0x601),
                       rng.randrange(0, 0x601)])
    script = [rng.choice([rng.randrange(1, 9), rng.randrange(1, MAX_LEN + 1),
                          rng.randrange(1, MAX_LEN + 1), 0,
                          rng.randrange(MAX_LEN + 1, 0x300),
                          0x80000000 + rng.getrandbits(31),
                          rng.randrange(1, 9)])
              for _ in range(rng.randrange(0, 12))]
    return {"size": size, "script": script, "tick": rng.getrandbits(32),
            "seed_a": rng.randrange(0, 3), "seed_b": rng.randrange(0, 2),
            "pat": make_pat()}


def die_events(line):
    return [("assert", line), ("report", EMPTY_STR, CALLER_ADDR),
            ("fatal", 0xFFFFFFFF)]


def expect(case, mutation=None):
    """Replay the function against the scripted parser answers; return the
    expected (allocs, parser_calls, copies, walk_a, walk_b, ticks, died)."""
    pat = case["pat"]
    idx = 0
    off = 0
    size = case["size"]
    seq = 0
    stamped = 0
    allocs, pcalls, copies, died = [], [], [], []
    walk_a, walk_b = [], []
    if mutation != "seed_order_ignored":
        for index in range(case["seed_a"]):
            walk_a.append(["S%d" % index, 0x100 + index, 0x900 + index, 0,
                           bytes([SEED_FILL]) * (0x100 + index)])
        for index in range(case["seed_b"]):
            label = case["seed_a"] + index
            walk_b.append(["S%d" % label, 0x100 + label, 0x900 + label, 0,
                           bytes([SEED_FILL]) * (0x100 + label)])
    guard = 0
    while (size & 0xFFFFFFFF) > 0 if mutation == "loop_exit_unsigned" else size > 0:
        guard += 1
        if guard > 64:
            break
        line = LINE if mutation != "alloc_line_wrong" else LINE - 1
        allocs.append((NODE, FILE_STR, line, 0))
        if idx < len(case["script"]):
            length = case["script"][idx]
            idx += 1
            ret = 1
        else:
            length = None
            ret = 0
        seen = case["size"] if mutation == "parser_size_not_shrunk" else size
        pcalls.append((off, seen, ret, length))
        if ret == 0:
            break
        if mutation == "max_len_off_by_one":
            bad = length > MAX_LEN + 1
        elif mutation == "huge_len_signed":
            bad = signed32(length) > MAX_LEN
        elif mutation == "error_lines_swapped":
            bad = length > MAX_LEN
        else:
            bad = length > MAX_LEN
        if bad:
            if mutation == "error_lines_swapped":
                died = die_events(0x204)
            else:
                died = die_events(0x203)
            break
        if mutation != "zero_len_accepted" and length == 0:
            if mutation == "error_lines_swapped":
                died = die_events(0x203)
            else:
                died = die_events(0x204)
            break
        copies.append((off, length))
        stamped += 1
        if mutation == "len_not_stamped":
            stamp_len = 0
        else:
            stamp_len = length
        if mutation == "tick_not_stamped":
            stamp_tick = 0
        else:
            stamp_tick = case["tick"]
        if mutation == "bucket_byte_ahead":
            byte = pat[off + length]
        else:
            byte = pat[off]
        low = 0xB0 if mutation == "bucket_low_threshold" else 0xAF
        high = 0xB4 if mutation == "bucket_high_threshold" else 0xB5
        if byte >= high:
            if mutation == "error_after_link_217":
                entry = ["N%d" % seq, stamp_len, stamp_tick, 0,
                         pat[off:off + length]]
                seq += 1
                walk_b.append(entry)
            died = die_events(0x217)
            break
        entry = ["N%d" % seq, stamp_len, stamp_tick, 0, pat[off:off + length]]
        if mutation == "copy_src_ahead":
            entry[4] = pat[off + 1:off + 1 + length]
        if mutation == "copy_len_minus_one":
            entry[4] = pat[off:off + length - 1]
        seq += 1
        if mutation == "bucket_lists_swapped":
            target = walk_a if byte >= low else walk_b
        else:
            target = walk_b if byte >= low else walk_a
        if mutation in ("append_at_head", "seed_order_ignored"):
            target.insert(0, entry)
        else:
            target.append(entry)
        if mutation != "offset_not_advanced":
            off += length
        size = signed32(size - length)
    for walk in (walk_a, walk_b):
        last = len(walk) - 1
        for index, entry in enumerate(walk):
            entry[3] = 1 if (index == last and mutation != "tail_next_not_zero") else 0
    return (allocs, pcalls, copies, walk_a, walk_b, stamped, died)


MUTATIONS = ("max_len_off_by_one", "zero_len_accepted", "huge_len_signed",
             "error_lines_swapped", "bucket_low_threshold", "bucket_high_threshold",
             "bucket_lists_swapped", "append_at_head", "tail_next_not_zero",
             "seed_order_ignored", "copy_src_ahead", "copy_len_minus_one",
             "parser_size_not_shrunk", "offset_not_advanced", "bucket_byte_ahead",
             "tick_not_stamped", "len_not_stamped", "alloc_line_wrong",
             "loop_exit_unsigned", "error_after_link_217")

OBSERVABLES = ("allocs", "parser_calls", "copies", "walk_a", "walk_b", "ticks",
               "died")


def short(value):
    text = repr(value)
    return text if len(text) <= 160 else text[:157] + "..."


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at element {index}: "
                        f"got={short(got[index])} want={short(want[index])}")
        return f"length got={len(got)} want={len(want)}"
    return f"got={short(got)} want={short(want)}"


class Rig:
    """One emulator; each case resets both heads, builds the buffer pattern and
    the seeded tails, calls the function and reads back the lists, the hooked
    calls and the node stamps."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.allocs = []
        self.pcalls = []
        self.copies = []
        self.ticks = 0
        self.died = []
        self.labels = {}
        self.cur = None
        self.parse_idx = 0
        self.buf = 0

        def allocate(machine):
            block = machine.alloc(NODE)
            self.allocs.append((machine.mu.reg_read(UC_X86_REG_ECX),
                                machine.cstr(machine.mu.reg_read(UC_X86_REG_EDX)),
                                machine.arg(0), machine.arg(1)))
            self.labels[block] = "N%d" % (len(self.allocs) - 1)
            return block

        def parse(machine):
            ptr = machine.mu.reg_read(UC_X86_REG_ECX)
            count = signed32(machine.mu.reg_read(UC_X86_REG_EDX))
            out = machine.arg(0)
            if self.parse_idx < len(self.cur["script"]):
                length = self.cur["script"][self.parse_idx]
                self.parse_idx += 1
                machine.w32(out, length)
                self.pcalls.append((ptr - self.buf, count, 1, length))
                return 1
            self.pcalls.append((ptr - self.buf, count, 0, None))
            return 0

        def copy(machine):
            dest, src, length = machine.arg(0), machine.arg(1), machine.arg(2)
            machine.mu.mem_write(dest, machine.read(src, length))
            self.copies.append((src - self.buf, length))
            return 0

        def tick(machine):
            self.ticks += 1
            return self.cur["tick"]

        def assert_caller(machine):
            self.died.append(("assert", machine.arg(0)))
            return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))

        def report(machine):
            self.died.append(("report", machine.arg(0), machine.arg(1)))
            return 0

        def fatal(machine):
            self.died.append(("fatal", 0xFFFFFFFF if machine.arg(0) == 0xFFFFFFFF
                              else machine.arg(0)))
            machine.mu.emu_stop()
            return 0

        self.machine.hook(ALLOC, allocate, 2)
        self.machine.hook(PARSER, parse, 1)
        self.machine.hook(COPY, copy, 0)
        self.machine.hook(ASSERT_CALLER, assert_caller, 0)
        self.machine.hook(REPORT, report, 0)
        self.machine.hook(FATAL, fatal, 1)
        stub = self.machine.alloc(16)
        self.machine.mu.mem_write(stub, b"\xC3\x90" * 8)
        self.machine.hook(stub, tick, 0)
        self.machine.w32(TICK_SLOT, stub)

    def seed(self, head, count):
        """A chained run of seeded nodes in front of the list at head."""
        machine = self.machine
        first = 0
        prev = 0
        for _ in range(count):
            node = machine.alloc(NODE)
            machine.mu.mem_write(node, bytes([SEED_FILL]) * NODE)
            idx = len(self.labels)
            machine.w32(node + LEN_OFF, 0x100 + idx)
            machine.w32(node + TICK_OFF, 0x900 + idx)
            machine.w32(node + NEXT_OFF, 0)
            if prev:
                machine.w32(prev + NEXT_OFF, node)
            else:
                machine.w32(head, node)
                first = node
            prev = node
            self.labels[node] = "S%d" % idx
        return first

    def run(self, case):
        machine = self.machine
        self.allocs.clear()
        self.pcalls.clear()
        self.copies.clear()
        self.ticks = 0
        self.died.clear()
        self.labels.clear()
        self.cur = case
        self.parse_idx = 0
        machine.w32(HEAD_A, 0)
        machine.w32(HEAD_B, 0)
        self.buf = machine.alloc(PATLEN)
        machine.mu.mem_write(self.buf, case["pat"])
        if case["seed_a"]:
            self.seed(HEAD_A, case["seed_a"])
        if case["seed_b"]:
            self.seed(HEAD_B, case["seed_b"])
        machine.call(FUNC, ecx=self.buf, edx=case["size"], limit=CALL_LIMIT)
        walk = [self.walk(head) for head in (HEAD_A, HEAD_B)]
        entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 4
        return {"allocs": list(self.allocs), "parser_calls": list(self.pcalls),
                "copies": list(self.copies), "walk_a": walk[0], "walk_b": walk[1],
                "ticks": self.ticks, "died": list(self.died),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "want_esp": entry_sp + 4}

    def walk(self, head):
        machine = self.machine
        out = []
        addr = machine.r32(head)
        while addr and len(out) < WALK_GUARD:
            length = machine.r32(addr + LEN_OFF)
            out.append([self.labels.get(addr, "?"), length,
                        machine.r32(addr + TICK_OFF), 0,
                        machine.read(addr, min(length, NODE)), addr])
            addr = machine.r32(addr + NEXT_OFF)
        for index, entry in enumerate(out):
            nxt = machine.r32(entry[5] + NEXT_OFF)
            if nxt == 0:
                entry[3] = 1
            elif index + 1 < len(out) and nxt == out[index + 1][5]:
                entry[3] = 0
            else:
                entry[3] = -1
        return [entry[:5] for entry in out]


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = expect(case, mutation)
        values = (got["allocs"], got["parser_calls"], got["copies"], got["walk_a"],
                  got["walk_b"], got["ticks"], got["died"])
        for key, got_v, want_v in zip(OBSERVABLES, values, want, strict=True):
            if got_v != want_v:
                return (f"case {number} FUN_{FUNC:08x} inputs={case_brief(case)!r} "
                        f"{key}: {describe(key, got_v, want_v)}")
        if got["died"]:
            continue
        if got["eip"] != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return cleanly: "
                    f"eip=0x{got['eip']:08x}")
        if got["esp"] != got["want_esp"]:
            return (f"case {number} FUN_{FUNC:08x} unbalanced stack: "
                    f"esp=0x{got['esp']:08x} want=0x{got['want_esp']:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} "
          f"({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()