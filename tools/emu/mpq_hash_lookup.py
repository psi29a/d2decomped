# SPDX-License-Identifier: GPL-3.0-or-later
r"""mpq_hash_lookup against game.exe (FUN_004155d0).

    cd tools/emu && .venv/bin/python mpq_hash_lookup.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004155d0

FUN_004155d0 is the archive hash lookup storm-file.md describes for
SFileFindFileInArchive: archive searches route through it (its callers are
FUN_004172f0 twice and FUN_00417f10 once, measured 2026-12-18), and names.tsv's
storm_verify_signature row uses its result as the entry. Inputs: EAX a name
string, ECX an archive object whose +0x138 points at a header with the slot
count at +0x18 and whose +0x140 is the 16-byte-per-entry hash table; two stack
words (an id word and a type byte) with `RET 0x8`.

Flow, from the disassembly (read 2026-12-18):

- The name hashes three times through FUN_00415330 with pushed seeds 0, 1, 2;
  the first answer masks the start slot and the other two become comparison
  values kept in frame slots.
- Entries form a ring of N slots; the start is (N-1) & the first hash, and an
  empty start (state -1 at entry +0xc) ends the search at once with -1. Each
  further probe advances with (idx+1) & (N-1), stops on wrapping back to the
  start or on landing in an empty slot. An entry is eligible when its two dwords
  (+0, +4) equal the second and third hashes; state -2 skips it outright.
- Within an eligible entry: both the id word (+8) and the type byte (+0xa)
  matching their stack arguments returns that index at once; otherwise the zero
  wildcards apply — an id of 0 or a matching one, with a byte of 0 or a matching
  one — records the slot as the best candidate so far. The answer is the last
  such slot, or -1 when none appeared.

The hash helper's cleanup was re-measured the same date: RET 4 over its single
seed word; it takes the name from EAX and seeds its table lookups from the stack
argument. The name below is the one the tracing agent chose, following
storm-file.md's "the archive's hash lookup".

## Oracle

The hash helper is replaced with scripted answers (the first doubles as the
start mask); nothing else runs inside game code, so the search is checked
through its answer plus the three recorded hashes. The model reproduces the ring
walk — start slot, pair gate, state -2 skip, immediate exact return and the
zero-wildcard candidate record — and predicts EAX before anything runs. Six
fixed cases cover an exact match at the computed start, an empty start that
short-circuits to -1 despite a live candidate later, a zero-id wildcard, a
zero-byte wildcard, a pair of state -2 entries both skipped for -1, and a full
ring walk whose answer is the last candidate; random cases re-roll the count,
the start and every entry field from small pools. Nine planted defects -
`start_slot_misread`, `empty_check_wrong`, `pair_check_and_or`,
`state_minus2_kept`, `exact_records_instead_of_returning`, `id_zero_rejected`,
`byte_zero_rejected`, `advance_without_start_check` and `answer_is_start` - each
diverge on a fixed case (the self-check proves it) and are caught at the default
count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4155D0            # mpq_hash_lookup: two stack words, RET 0x8
HASH = 0x415330            # the name hash: EAX the string, one seed word, ret 4
NAME_PTR = 0x7A5C00        # a readable stand-in for the hashed name (never parsed)

EMPTY = -1                 # entry state at +0xc meaning "free slot"
SKIPPED = -2               # entry state skipped even when its pair matches

# The frame: machine.call writes two stack words and the harness marker below
# its base; the entry EBP sits under that.
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000

H_B = 0xA5A50002           # the second hash answer (compared against entry +0)
H_C = 0x1E8F0003           # the third hash answer (compared against entry +4)

WARG = 0x1234              # the id word argument (its low word compares)
BARG = 0x7C                # the type byte argument


class CaseFailure(Exception):
    pass


CLAIMS = ("start_slot_misread", "empty_check_wrong", "pair_check_and_or",
          "state_minus2_kept", "exact_records_instead_of_returning",
          "id_zero_rejected", "byte_zero_rejected", "advance_without_start_check",
          "answer_is_start")


def entry(a=0, b=0, idw=0, by=0, state=EMPTY):
    return dict(a=a, b=b, idw=idw, by=by, state=state)


MATCH = dict(a=H_B, b=H_C)          # an eligible pair

FIXED = [
    ("exact_match_at_start",
     dict(h0=2, entries=[entry(), entry(),
                         entry(**MATCH, idw=WARG, by=BARG, state=7),
                         entry(**MATCH, idw=0, by=BARG, state=5)]),
     "the pair gate passes at the start slot and an exact match returns it at once"),
    ("empty_start_short_circuits",
     dict(h0=0, entries=[entry(), entry(**MATCH, idw=0, by=BARG, state=3),
                         entry(), entry()]),
     "an empty start answers -1 even though a live candidate sits one slot on"),
    ("zero_id_wildcard_candidate",
     dict(h0=3, entries=[entry(a=H_B, b=0, idw=WARG, by=0, state=9),
                         entry(), entry(),
                         entry(**MATCH, idw=0, by=BARG, state=3)]),
     "a zero id with a matching byte is the candidate; a half-pair slot is not"),
    ("zero_byte_wildcard_candidate",
     dict(h0=3, entries=[entry(state=EMPTY), entry(state=EMPTY), entry(),
                         entry(**MATCH, idw=WARG, by=0, state=4)]),
     "a matching id with a zero byte is recorded as the candidate"),
    ("minus_two_states_skipped",
     dict(h0=0, entries=[entry(**MATCH, idw=0, by=BARG, state=SKIPPED),
                         entry(**MATCH, idw=WARG, by=BARG, state=SKIPPED),
                         entry(), entry()]),
     "two matching entries in state -2 are both skipped and the answer stays -1"),
    ("full_ring_last_candidate",
     dict(h0=6, entries=[entry(**MATCH, idw=0, by=BARG, state=1) for _ in range(8)]),
     "every slot is a candidate; the walk stops on wrapping to the start"),
]


def plan(spec, claim=None):
    """The event list and the answer the model predicts for one spec."""
    entries = spec["entries"]
    count = len(entries)
    start = (count - 1) & spec["h0"]            # (N-1) & the first hash, as the code does
    if claim == "start_slot_misread":
        start = 0
    warg = spec.get("arg0", WARG) & 0xFFFF
    barg = spec.get("arg1", BARG) & 0xFF

    events = [("hash", seed, NAME_PTR) for seed in (0, 1, 2)]
    if entries[start]["state"] == EMPTY and claim != "empty_check_wrong":
        return events, -1 & 0xFFFFFFFF          # an empty start answers at once

    best = -1 & 0xFFFFFFFF
    idx = start
    for step in range(3 * count + 1):           # the wrap or an empty slot always ends sooner
        ent = entries[idx]
        pair_ok = ent["a"] == H_B and ent["b"] == H_C
        if claim == "pair_check_and_or":
            pair_ok = ent["a"] == H_B or ent["b"] == H_C
        if pair_ok:
            keep_skipped = claim == "state_minus2_kept"
            if ent["state"] == SKIPPED and not keep_skipped:
                pass
            else:
                id_ok = ent["idw"] == warg
                by_ok = ent["by"] == barg
                if id_ok and by_ok:
                    if claim != "exact_records_instead_of_returning":
                        return events, idx & 0xFFFFFFFF
                    best = idx
                else:
                    accept_id = id_ok or (ent["idw"] == 0 and claim != "id_zero_rejected")
                    accept_by = by_ok or (ent["by"] == 0 and claim != "byte_zero_rejected")
                    if accept_id and accept_by:
                        best = idx
        nxt = (idx + 1) & (count - 1)
        if claim != "advance_without_start_check" and nxt == start:
            break
        if entries[nxt]["state"] == EMPTY:
            break
        idx = nxt

    if claim == "answer_is_start":
        return events, start & 0xFFFFFFFF       # the mutant answers the start slot instead
    return events, best


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.answers = [H_B, H_C]
        machine.hook(HASH, self.on_hash, 1)

    def on_hash(self, e):
        self.events.append(("hash", e.arg(0), e.mu.reg_read(UC_X86_REG_EAX)))
        return self.answers.pop(0)


def random_case(rng):
    count = rng.choice([4, 8])
    start = rng.randrange(count)
    entries = []
    for _ in range(count):
        kind = rng.random()
        if kind < 0.3:
            entries.append(entry(state=EMPTY))
        elif kind < 0.6:
            entries.append(entry(**MATCH, idw=rng.choice([0, WARG, WARG + 1]),
                                  by=rng.choice([0, BARG, BARG ^ 1]),
                                  state=rng.choice([1, 3, 5, SKIPPED])))
        else:
            entries.append(entry(a=rng.choice([H_B, H_B ^ 4, 0]), b=H_C,
                                  idw=WARG, by=BARG, state=rng.choice([1, 5])))
    return dict(h0=start, entries=entries)


def check(machine, recorder, spec, claim=None):
    obj = machine.alloc(0x150)
    header = machine.alloc(0x20)
    entries = spec["entries"]
    count = len(entries)
    table = machine.alloc(count * 16, zero=True)
    for slot, ent in enumerate(entries):
        off = slot * 16
        machine.w32(table + off, ent["a"])
        machine.w32(table + off + 4, ent["b"])
        machine.w32(table + off + 8, ent["idw"] & 0xFFFF)
        machine.mu.mem_write(table + off + 0xA, bytes([ent["by"] & 0xFF]))
        machine.w32(table + off + 0xC, ent["state"] & 0xFFFFFFFF)
    machine.w32(header + 0x18, count)
    machine.w32(obj + 0x138, header)
    machine.w32(obj + 0x140, table)

    recorder.answers = [spec["h0"], H_B, H_C]
    recorder.events.clear()

    want_events, answer = plan(spec, claim=claim)
    machine.call(FUNC, spec.get("arg0", WARG), spec.get("arg1", BARG),
                 ecx=obj, regs={"eax": NAME_PTR}, limit=20_000)

    diffs = []
    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {got}, model says {want_events}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if got_eax != answer:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {answer:#010x}")
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != BASE_SP:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {BASE_SP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, claim=claim)
    except (CaseFailure, SystemExit) as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x4155D0)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = f"random N={len(spec['entries'])} start={spec['h0']}"
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} mpq_hash_lookup")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()