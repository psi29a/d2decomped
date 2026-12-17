# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00482b40 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sound_load_sweep.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00482b40

`sound_load_sweep` is the periodic pass over the Sounds.txt table that starts
sample loads and collects finished async requests (0x482b40..0x482c15, tick
in ECX, no stack words, plain `RET`; the 50 ms sound tick FUN_00482c20 calls
it with the sound counter):

    if [0x7bc9a0] == 0: return 0                  ; the table is not loaded
    local2 = (tick == 0)
    if tick != 0 and wrap(tick - [0x7bc9c0]) < 0x19:
        return wrap(tick - [0x7bc9c0])            ; the last sweep was recent
    for row id k = 1..2933 (stride 0x8e):         ; row 0 is skipped
        row = [0x7bc9a0] + 0x8e * k
        if row[0x86] == 0:                        ; load state 0
            if row[0x8a] != 0 or row[0x4c] != 0:
                if local2 or ([0x7bc9c8] < 15
                              and wrap(tick - [0x7bc9c4]) >= 0xfa):
                    FUN_00482970(id k, flag 1)    ; start the load
        if row[0x86] == 1:
            if FUN_0040a7f0(row[0x82]):           ; the async request is done
                FUN_00481720()                    ; the completion step
    [0x7bc9c0] = tick

The range check lets the sweep act at most once per 25 ticks although the
caller invokes it on each tick (tick 0 bypasses it, the TEST/JZ at
0x482b5d), and the eviction gate (pending count, last eviction tick)
rate-limits the starts. The model tracks EAX the way the
function does: the table base at the loop top, then the load return, the
done bit or the completion step's return along the way, and wrap(tick -
last) or 0 on the two early returns.

The oracle hooks the three callees (the load dispatcher pops its one word)
and fills a synthetic 0x8e-stride table behind 0x7bc9a0 from per-row seeds;
the async request pointers are synthetic values the hooks record and the
model predicts, nothing dereferences them. `--mutation-check` plants one
defect per run; each mutant must be caught by a fixed case. Fixed fixtures
cover tick 0, the range-check boundary, a failing range check, a pending
queue at its limit, a null table, the eviction bound and a too-recent
eviction.

Sound domain context: sound.md (the tick chain) and src-frontier.md (the
FUN_0040a7f0 callers); the record layout matches sound_hdr_load.py.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x482B40                  # sound_load_sweep
LOAD = 0x482970                  # sound sample-load dispatch (id, flag)
ASYNC = 0x40A7F0                 # async_data_done(rec) -> done bit
WAIT = 0x481720                  # the state-1 completion step
BASE_PTR = 0x7BC9A0              # the Sounds.txt record table pointer
LAST_TICK = 0x7BC9C0             # tick of the previous finished sweep
EVICT_TICK = 0x7BC9C4            # tick of the last eviction
PENDING = 0x7BC9C8               # async requests in flight
ROW = 0x8E                       # record stride
ROWS = 2933                      # the highest row id visited
REC_BASE = 0x7F000000            # synthetic async request pointers
F_CACHE = 0x4C                   # row field: cached sample
F_REC = 0x82                     # row field: async request pointer
F_STATE = 0x86                   # row field: load state
F_SIZE = 0x8A                    # row field: sample size
LOAD_RET = 0x5A5A5A5A            # what the load hook hands back
WAIT_RET = 0xA5A5A5A5            # what the completion hook hands back
M32 = 0xFFFFFFFF
CALL_LIMIT = 4000000


def wrap(x):
    return x & M32


def rec_of(k):
    """The synthetic async request pointer of row k."""
    return REC_BASE + 8 * k


def row_params(seed, k):
    """The random fields of row k; the rig and the model agree on these."""
    r = random.Random(seed * 1000003 + k)
    cache = 1 if r.randrange(16) == 0 else 0
    state = r.choice((0, 0, 0, 0, 1, 2))
    size = r.getrandbits(32) if (state == 0 and r.randrange(4) == 0) else 0
    done = r.randrange(2)
    return cache, state, size, done


class Rig:
    """One emulator; the case fills the fixtures, the hooks record the calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        m = self.machine
        self.table = m.alloc(ROW * (ROWS + 1))
        self.calls = []
        self.done_bits = {}
        m.hook(LOAD, self.on_load, 1)
        m.hook(ASYNC, self.on_async, 0)
        m.hook(WAIT, self.on_wait, 0)

    def on_load(self, e):
        self.calls.append(("load", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0)))
        return LOAD_RET

    def on_async(self, e):
        rec = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("done", rec))
        return self.done_bits.get(rec, 0)

    def on_wait(self, e):
        self.calls.append(("wait", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX),
                           e.mu.reg_read(UC_X86_REG_ESI)))
        return WAIT_RET

    def setup(self, spec):
        """(tick, base_null, last, pending, evict, seed): fill the synthetic
        table from the row seeds and set the four globals."""
        (tick, base_null, last, pending, evict, seed) = spec
        m = self.machine
        self.calls = []
        self.done_bits = {}
        if base_null:
            table = 0
        else:
            buf = bytearray(ROW * (ROWS + 1))
            for k in range(1, ROWS + 1):
                cache, state, size, done = row_params(seed, k)
                off = ROW * k
                if cache:
                    buf[off + F_CACHE] = 1
                if state:
                    rec = rec_of(k)
                    buf[off + F_REC:off + F_REC + 4] = rec.to_bytes(4, "little")
                    buf[off + F_STATE] = state
                    if state == 1:
                        self.done_bits[rec] = done
                if size:
                    buf[off + F_SIZE:off + F_SIZE + 4] = size.to_bytes(4, "little")
            m.mu.mem_write(self.table, bytes(buf))
            table = self.table
        m.w32(BASE_PTR, table)
        m.w32(LAST_TICK, last)
        m.w32(EVICT_TICK, evict)
        m.w32(PENDING, pending)
        return {"tick": tick, "base_null": base_null, "last": last,
                "pending": pending, "evict": evict, "seed": seed,
                "table": table}

    def run(self, case):
        """The call; the function returns on each path."""
        answer = self.machine.call(FUNC, case["tick"], ecx=case["tick"],
                                   limit=CALL_LIMIT)
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"FUN_{FUNC:08x} did not return cleanly: eip=0x{eip:08x}")
        esp = self.machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != emu.STACK + emu.STACK_SIZE - 0x1000 - 4:
            raise RuntimeError(f"FUN_{FUNC:08x} left ESP at 0x{esp:08x}")
        return answer

    def observe(self, case, eax):
        return {"calls": list(self.calls), "eax": eax,
                "last_tick": self.machine.r32(LAST_TICK)}


def fixed_cases():
    """(tick, base_null, last, pending, evict, seed): tick 0 dispatching
    without gating, the range-check boundary, a normal dispatch pass, a
    failing range check, the pending queue at its limit, a null table, the
    eviction bound, the unsigned wrap of tick - evict, and a too-recent
    eviction. The seeds put row 2933 in state 1 with its request done, so
    the last iteration ends on the completion step."""
    return [
        (0, False, 0, 0, 0, 106),
        (25, False, 0, 0, 0, 107),
        (300, False, 0, 0, 0, 108),
        (300, False, 299, 0, 0, 128),
        (300, False, 0, 15, 0, 155),
        (300, True, 0, 0, 0, 161),
        (500, False, 0, 14, 250, 181),
        (25, False, 0, 0, 1000, 192),
        (500, False, 0, 0, 260, 196),
    ]


def random_case(rng):
    """A random tick, table, last tick, pending count, eviction tick and seed."""
    return (rng.getrandbits(32), rng.randrange(16) == 0, rng.getrandbits(32),
            rng.randrange(0, 20), rng.getrandbits(32), rng.randrange(1, 100000))


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    tick = case["tick"]
    local2 = 1 if (tick & M32) == 0 else 0
    if mutation == "local2_inverted":
        local2 ^= 1
    if case["base_null"]:
        return {"calls": [], "eax": 0, "last_tick": case["last"]}
    # tick 0 jumps straight to the sweep; the range check guards the rest
    diff = wrap(tick - case["last"])
    bound = 0x1A if mutation == "range_bound_wrong" else 0x19
    if (tick & M32) != 0 and mutation != "range_check_dropped" and diff < bound:
        return {"calls": [], "eax": diff, "last_tick": case["last"]}
    pending = case["pending"]
    pend_bound = 16 if mutation == "pending_bound_wrong" else 15
    evict_bound = 240 if mutation == "evict_bound_wrong" else 0xFA
    kmax = 2932 if mutation == "loop_rows_short" else ROWS
    done_state = 2 if mutation == "async_state_wrong" else 1
    table = case["table"]
    calls = []
    eax = table
    for k in range(1, kmax + 1):
        cache, state, size, done = row_params(case["seed"], k)
        eax = table                            # the loop top reloads the base
        if state == 0 or mutation == "state_rows_dispatched":
            if size or cache:
                gated = (local2
                         or (pending < pend_bound
                             and wrap(tick - case["evict"]) >= evict_bound))
                if gated and mutation != "gate_skipped":
                    kid = k + 1 if mutation == "load_id_off_by_one" else k
                    calls.append(("load", kid, 1))
                    eax = LOAD_RET
        if state == done_state:
            # the rig's done map holds the state-1 rows; other rows read 0
            bit = done if state == 1 else 0
            rec = rec_of(k)
            calls.append(("done", rec))
            eax = bit
            if bit:
                calls.append(("wait", rec, local2, table + ROW * k))
                eax = WAIT_RET
    last_tick = case["last"] if mutation == "last_tick_write_skipped" \
        else wrap(tick)
    if mutation == "eax_track_dropped":
        eax = 0
    return {"calls": calls, "eax": eax & M32, "last_tick": last_tick}


MUTATIONS = ("range_check_dropped", "range_bound_wrong", "local2_inverted",
             "pending_bound_wrong", "evict_bound_wrong", "gate_skipped",
             "state_rows_dispatched", "async_state_wrong",
             "eax_track_dropped", "last_tick_write_skipped",
             "loop_rows_short", "load_id_off_by_one")

OBSERVABLES = ("calls", "eax", "last_tick")


def brief(value, limit=240):
    """A bounded repr, so a long call list still fits in one message."""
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
            eax = rig.run(case)
            got = rig.observe(case, eax)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {key}: "
                        f"got={brief(got[key])} want={brief(want[key])}")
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sound_load_sweep")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()