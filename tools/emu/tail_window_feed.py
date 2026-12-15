# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0041d420 (tail_window_feed) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python tail_window_feed.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041d420

FUN_0041d420 (fastcall ECX the SSignature object, EDX a pointer to N bytes of
data, one stack word N, `RET 4`, no return value) maintains a staging buffer
holding the most recent bytes of a stream that have not entered SHA1 yet, and
hashes everything older. The object comes from FUN_0041d3b0 (SMemAlloc of
0x78 bytes plus sha1_init at +0x18); this function reads three of its words:

* `[obj+0x8]` A — the count staged in the buffer so far;
* `[obj+0xc]` Q — the tail length (W0+4 at build time, the value
  FUN_0041d410 returns);
* `[obj+0x10]` B — the staging buffer itself (capacity Q).

With N ≥ Q the branch hashes the staged bytes when A is non-zero, then the
middle N−Q bytes of the new data straight from EDX, then stages the last Q
bytes and sets A := Q. With N < Q it computes D = A − Q + N: while D > 0 it
hashes D bytes from the buffer start (never past the valid region, because
D < A here), left-shifts the survivors down by D, and appends the new data at
B + (A − D) — a total that lands on exactly Q. While D ≤ 0 nothing is hashed
or shifted; the new data is simply appended at B + A. Both paths end with
`ADD [obj+0x8], N` over the post-shift count, so the buffer never overflows:
D > 0 normalises to Q and D ≤ 0 implies A + N ≤ Q.

## The oracle

The object, its buffer and the data chunk are scratch blocks; sha1_update,
storm_mem_copy and storm_mem_move are hooked with stubs that record their
arguments — including pointer values — while copy and move perform the real
byte transfer, so branch order, every hashed source and count, both copy/move
layouts, the final A word and the whole buffer content are checked against a
per-case model. The three callees are trusted helpers (each has its own row or
oracle already); nothing else runs.

`--mutation-check` flips one formula per defect: `neg_gate_inclusive`,
`pos_stale_ignored`, `tail_from_chunk_start`, `neg_move_size_wrong` and
`final_count_wrong`.

d2d has no counterpart of this stager (not compared).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41D420            # the stager itself; fastcall ECX object, EDX data pointer, stack N, RET 4
SHA1_UPDATE = 0x425DD0     # thiscall: ECX the embedded context at [obj+0x18], stack data then n
MEM_COPY = 0x41D2A0        # storm_mem_copy: cdecl dst, src, n (names.tsv)
MEM_MOVE = 0x41D2E0        # storm_mem_move: the same three words, overlap-safe move

EV_SHA1 = "sha1_update"
EV_COPY = "copy"
EV_MOVE = "move"

CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_0041d420 on game.exe against a rigged object, buffer and chunk."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []          # one record per callee of this case, in call order

    def install(self):
        m = self.machine

        def sha1(e):
            self.events.append((EV_SHA1, _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                _u32(e.arg(0)), _u32(e.arg(1))))
            return 1              # the answer is unused by FUN_0041d420

        def transfer(kind):
            def handler(e):
                dst, src, n = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
                self.events.append((kind, dst, src, n))
                data = e.mu.mem_read(src, n) if n else b""   # every range here is written scratch
                e.mu.mem_write(dst, bytes(data))
                return 0
            return handler

        m.hook(SHA1_UPDATE, sha1, 2)          # RET 0x8 (sha1_buffer_hash.py measures the same cleanup)
        m.hook(MEM_COPY, transfer(EV_COPY), 3)
        m.hook(MEM_MOVE, transfer(EV_MOVE), 3)

    def run_case(self, case):
        """Write the blocks, call the function; hand back A, events and the buffer after."""
        m = self.machine
        self.events.clear()
        q = case["q"]
        obj = m.alloc(0x78)                   # zero-filled except the three words set below
        buf = m.alloc(q)                      # capacity Q; contents come from the case
        data = m.alloc(max(case["n"], 1))
        m.mu.mem_write(buf, bytes(case["buf"]))
        m.mu.mem_write(data, bytes(case["chunk"]))
        m.w32(obj + 0x8, _u32(case["a"]))
        m.w32(obj + 0xC, q)
        m.w32(obj + 0x10, buf)
        m.call(FUNC, _u32(case["n"]), ecx=obj, edx=data, limit=CALL_LIMIT)   # void: RET_MAGIC back is the claim
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
        final_a = _u32(m.r32(obj + 0x8))
        after = bytes(m.read(buf, q))
        ctx = {"obj": obj, "buf": buf, "data": data}
        return final_a, list(self.events), after, ctx


def model(case, ctx, mutation=None):
    """The (events, A word, buffer) a correct run produces; pointers come from ctx."""
    q, a0, n = case["q"], case["a"], case["n"]
    pre = bytearray(case["buf"])               # the staging contents before this call
    events = []
    obj18 = _u32(ctx["obj"] + 0x18)            # the embedded sha1 context passed as `this`
    if (n - q) >= 0:                           # N ≥ Q: slide the window forward
        if a0 != 0 and mutation != "pos_stale_ignored":
            events.append((EV_SHA1, obj18, _u32(ctx["buf"]), _u32(a0)))
        d = n - q                              # the middle span, never negative on this branch
        if d > 0:
            events.append((EV_SHA1, obj18, _u32(ctx["data"]), _u32(d)))
        src_off = 0 if mutation == "tail_from_chunk_start" else d
        events.append((EV_COPY, _u32(ctx["buf"]), _u32(ctx["data"] + src_off), _u32(q)))
        for i in range(q):                     # the staging buffer becomes the chunk's tail
            pre[i] = case["chunk"][src_off + i]
        return events, q, bytes(pre)
    d = a0 - q + n                             # D can be negative; the fields stay small here
    cur = a0                                   # what [obj+0x8] holds when the append happens
    if d > 0 or (mutation == "neg_gate_inclusive" and d == 0):
        events.append((EV_SHA1, obj18, _u32(ctx["buf"]), _u32(d)))
        moved = a0 - d                         # survivors after the left shift
        move_n = q if mutation == "neg_move_size_wrong" else moved
        events.append((EV_MOVE, _u32(ctx["buf"]), _u32(ctx["buf"] + d), _u32(move_n)))
        for i in range(moved):                 # drop the hashed prefix, keep the tail aligned
            pre[i] = case["buf"][d + i]
        cur = moved
    events.append((EV_COPY, _u32(ctx["buf"] + cur), _u32(ctx["data"]), _u32(n)))
    for i in range(cur, cur + n):              # the append lands inside capacity: D ≤ 0 implies A + N ≤ Q
        pre[i] = case["chunk"][i - cur]        # and the shift path ends at exactly Q
    final = a0 + n if mutation == "final_count_wrong" else cur + n
    return events, final, bytes(pre)


FIXED_CASES = [
    {"q": 260, "a": 0, "n": 700},   # fresh object: the staged-bytes hash is skipped (A == 0)
    {"q": 100, "a": 57, "n": 150},  # staged POS with a middle span of 50 bytes
    {"q": 64, "a": 0, "n": 64},     # N == Q: no hashes at all, the whole chunk becomes the tail
    {"q": 100, "a": 100, "n": 40},  # NEG crossing the threshold: hash, shift, append to exactly Q
    {"q": 120, "a": 70, "n": 50},   # D == 0: the hash and the shift are both skipped
    {"q": 200, "a": 30, "n": 90},   # D < 0: a plain append, nothing hashed or moved
    {"q": 50, "a": 0, "n": 10},     # a tiny first feed on an empty object
]


def make_case(rng):
    q = rng.randrange(33, 300)
    n = rng.randrange(0, 3 * q + 1)
    return {
        "q": q,
        "a": rng.randrange(0, q + 1),         # the build-time invariant keeps A at or below Q
        "n": n,
        "buf": [rng.randrange(256) for _ in range(q)],
        "chunk": [rng.randrange(256) for _ in range(max(n, 1))],
    }


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    total = max(count, len(FIXED_CASES)) + 20
    for number in range(total):
        case = dict(FIXED_CASES[number]) if number < len(FIXED_CASES) else make_case(rng)
        if "buf" not in case:                 # fixed cases share one deterministic fill
            case["buf"] = [(i * 37 + 11) % 256 for i in range(case["q"])]
            case["chunk"] = [(i * 91 + 5) % 251 for i in range(max(case["n"], 1))]
        final_a, events, after, ctx = rig.run_case(case)
        want_events, want_a, want_buf = model(case, ctx, mutation)
        problems = []
        if len(events) != len(want_events):
            problems.append(f"made {len(events)} callee calls, expected {len(want_events)}")
        for index, (got, want) in enumerate(zip(events, want_events, strict=False)):
            if got != want:
                problems.append(f"call {index}: game.exe made {got}, model expected {want}")
        if final_a != _u32(want_a):
            problems.append(f"A word {final_a:#x} != expected {_u32(want_a):#x}")
        if after != want_buf:
            for index, (got, want) in enumerate(zip(after, want_buf, strict=False)):
                if got != want:
                    problems.append(f"buffer byte {index}: {got:#02x} != expected {want:#02x}")
                    break
            if len(after) != len(want_buf):
                problems.append(f"buffer length {len(after)} != expected {len(want_buf)}")
        if problems:
            return f"case {number}: " + "; ".join(problems)
    return None


MUTATIONS = [
    "neg_gate_inclusive",      # D == 0 would open the hash-and-shift gate instead of staying shut
    "pos_stale_ignored",       # an empty staging buffer would be hashed anyway on the POS branch
    "tail_from_chunk_start",   # the POS tail would come from chunk[0..Q) instead of chunk[N-Q..N)
    "neg_move_size_wrong",     # the shift would report Q moved bytes instead of A − D
    "final_count_wrong",       # A would end at the raw sum instead of the post-shift count plus N
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED_CASES)) + 20} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()