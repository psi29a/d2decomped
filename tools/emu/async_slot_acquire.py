# SPDX-License-Identifier: GPL-3.0-or-later
r"""async_slot_acquire against game.exe (FUN_0040a550).

    cd tools/emu && .venv/bin/python async_slot_acquire.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0040a550

FUN_0040a550 hands out a slot from the AsyncData.cpp queue table (its sibling
rows in names.tsv: async_handles_close, async_data_finish, async_data_create).
The gate word at 0x75af94 zeroes the answer; the count at 0x75af98 and the
entry base at 0x75af9c describe 12-byte entries {event handle at +0, state at
+4, owner record at +8}.

- A null gate returns 0 with the table untouched.
- The first entry whose state word is non-zero is a returned slot: its state
  zeroes and the entry comes back.
- Otherwise each entry's handle gets WaitForSingleObject(handle, 0); the first
  signalled one has async_data_finish called on its owner record, its state
  word re-zeroes, and the entry comes back.
- With nothing ready and a count under 0x400 the table grows by one: the count
  stores its new value before CreateEventA(NULL-ish, manual reset, non-signaled,
  nameless) runs, the new entry gets that handle at +0 and zero at +4 (its +8
  keeps whatever it held), and the new entry comes back. At 0x400 entries the
  answer is 0 like the null gate (both leave through one tail).

The only caller measured here (XrefsTo, 2026-12-18) is d2d_async_data_create at
0x40a729, which stores the answer into the new record's +0x38 and uses the slot
handle for its overlapped read; FUN_0040a390 and async_handles_close also read
or write the gate word. The callee async_data_finish is a thiscall on the owner
record (plain RET, no stack words).

## Oracle

The oracle replaces the two import thunks in the image the way mcp-connect-wait
does and hooks the local callee: WaitForSingleObject answers per entry from the
case (0 signals, 0x102 times out), CreateEventA records its four words plus the
count as it stands at call time and answers a scripted handle, and the finish
stand-in records the owner word in ECX. The model replays the disassembly over
the same addresses and values, predicts every watched word's final value (table
entries, gate, count) before the call, then compares the recorded calls, each
watched word against its prediction, the EAX answer and ESP after the plain
return. Seven fixed cases cover the null gate, a returned slot with pending
handles around it, a pending-then-signalled pair, a first entry that is already
signalled, growth over a pending table, the full 0x400-entry table and growth
over an empty one; random cases re-roll gate, size, states and answers. Nine
planted defects - `gate_ignored`, `state_scan_after_poll`,
`state_check_inverted`, `completed_state_kept`, `signal_means_not_ready`,
`finish_gets_wrong_word`, `count_stored_after_create`,
`new_entry_state_not_cleared` and `cap_never_full` - each diverge on a fixed
case (the self-check proves it) and are caught at the default count and at
`--count 1`.
"""
import argparse
import hashlib
import os
import random
from collections import deque
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x40A550            # async_slot_acquire: no argument, plain RET
GATE = 0x75AF94            # the gate word; zero answers 0 without touching the table
COUNT = 0x75AF98           # entries in the table
BASE = 0x75AF9C            # entry base; entries are 12 bytes
FINISH = 0x40A4C0          # async_data_finish: thiscall on the owner record, plain RET
WAIT_IAT = 0x6CC230        # WaitForSingleObject(handle, ms) import slot
CREATE_IAT = 0x6CC228      # CreateEventA(attr, manual, initial, name) import slot
SIGNAL = 0                 # WFSO's WAIT_OBJECT_0
TIMEOUT = 0x102            # WFSO's WAIT_TIMEOUT
CAP = 0x400                # the entry cap; at it the answer is 0
FILL = 0xEE                # the pattern the unused table bytes keep
NEW_HANDLE = 0xD00DCAFE    # the handle the CreateEventA stand-in answers
STATE_MARKS = (0x51A7E001, 0x51A7E002)   # non-zero state markers for returned slots
OWN_BASE = 0xB16B00B5      # the owner-record marker per entry index
LIMIT_INSTR = 50_000


class CaseFailure(Exception):
    pass


CLAIMS = ("gate_ignored", "state_scan_after_poll", "state_check_inverted",
          "completed_state_kept", "signal_means_not_ready", "finish_gets_wrong_word",
          "count_stored_after_create", "new_entry_state_not_cleared", "cap_never_full")

# An entry is (state, wait answer); owners come from the index. The waits a case
# does not reach stay unused - the real code consumes exactly what its own reads
# of the scripted handles decide.
FIXED = [
    ("null_gate_untouched",
     dict(gate=0, entries=((0, TIMEOUT), (1, SIGNAL), (0, TIMEOUT))),
     "the null gate answers 0 with the table untouched"),
    ("returned_slot_among_pending",
     dict(gate=1, entries=((0, TIMEOUT), (STATE_MARKS[0], TIMEOUT), (0, TIMEOUT))),
     "a returned slot comes back before any handle is polled"),
    ("pending_then_signalled",
     dict(gate=1, entries=((0, TIMEOUT), (0, SIGNAL))),
     "the first signalled handle finishes its owner and gives the slot up"),
    ("first_entry_signalled",
     dict(gate=1, entries=((0, SIGNAL), (0, TIMEOUT), (0, TIMEOUT))),
     "a signalled first entry stops the scan at once"),
    ("growth_over_pending_table",
     dict(gate=1, entries=((0, TIMEOUT), (0, TIMEOUT))),
     "nothing ready grows the table by one before CreateEventA runs"),
    ("table_at_the_cap",
     dict(gate=1, entries=tuple((0, TIMEOUT) for _ in range(CAP))),
     "0x400 pending entries answer 0 and create nothing"),
    ("growth_over_empty_table",
     dict(gate=1, entries=()),
     "an empty table with a gate set grows to one entry"),
]


def queue_walk(words, spec, claim=None):
    """The faithful transcription of 0x40a550..0x40a612 over the word store.

    Returns (events, writes, answer): events lists each hook call in order;
    writes maps an address to the value the call must leave there; the answer
    is what EAX ends up holding."""
    events = []
    writes = {}
    if words[GATE] == 0 and claim != "gate_ignored":
        return events, writes, 0
    count = words[COUNT]
    base = words[BASE]

    def reuse_scan():
        for index in range(count):
            entry = base + 12 * index
            if (words.get(entry + 4, FILL) == 0 if claim == "state_check_inverted"
                    else words.get(entry + 4, FILL) != 0):
                writes[entry + 4] = (words.get(entry + 4, FILL)
                                     if claim == "completed_state_kept" else 0)
                return entry
        return None

    def poll_scan():
        for index in range(count):
            entry = base + 12 * index
            events.append(("wait", words.get(entry, FILL)))
            signalled = spec["entries"][index][1] == SIGNAL
            if claim == "signal_means_not_ready":
                signalled = not signalled
            if signalled:
                owner_word = (0 if claim == "finish_gets_wrong_word"
                              else words.get(entry + 8, FILL))
                events.append(("finish", owner_word))
                writes[entry + 4] = 0
                return entry
        return None

    if claim == "state_scan_after_poll":
        found = poll_scan()
        if found is None:
            found = reuse_scan()
    else:
        found = reuse_scan()
        if found is None:
            found = poll_scan()
    if found is not None:
        return events, writes, found
    if count >= CAP and claim != "cap_never_full":
        return events, writes, 0
    new_entry = base + 12 * count
    writes[COUNT] = count + 1              # stored before the CreateEventA call
    seen = count if claim == "count_stored_after_create" else count + 1
    events.append(("event", 0, 1, 0, 0, seen))
    writes[new_entry] = NEW_HANDLE
    if claim != "new_entry_state_not_cleared":
        writes[new_entry + 4] = 0
    return events, writes, new_entry


def _self_check():
    """Each claim must diverge from the baseline walk on a fixed case."""
    caught = set()
    for _name, spec, _label in FIXED:
        words = fake_words(spec)
        base = queue_walk(words, spec)
        for claim in CLAIMS:
            if queue_walk(words, spec, claim=claim) != base:
                caught.add(claim)
    return caught


def fake_words(spec):
    """The dict world at the addresses and values layout() will give the real
    table: same gate word, count, base pointer and entry words."""
    n = len(spec["entries"])
    return {GATE: 1 if spec["gate"] else 0, COUNT: n, BASE: TABLE_MARK,
            **entry_words(spec, TABLE_MARK)}


def entry_words(spec, table):
    """The seeded 12-byte entries at `table`, as one {address: value} dict."""
    words = {}
    for index, (state, _answer) in enumerate(spec["entries"]):
        entry = table + 12 * index
        words[entry] = HANDLES[index] if index < len(HANDLES) else FILL
        words[entry + 4] = state
        words[entry + 8] = OWN_BASE + 0x271 * index
    return words


HANDLES = tuple(0xC0FEED00 + 0x11 * i for i in range(CAP + 4))
TABLE_MARK = 0x30000000          # the dict world's table; layout() uses the real one


def layout(machine, spec):
    """The real graph for one spec: gate word, count, base and the entry block,
    plus every address whose word must be watched. Returns (table, watched)."""
    table_size = 12 * len(spec["entries"]) + 16
    table = machine.alloc(table_size, zero=False)
    machine.mu.mem_write(table, bytes([FILL]) * table_size)
    machine.w32(GATE, 1 if spec["gate"] else 0)
    machine.w32(COUNT, len(spec["entries"]))
    machine.w32(BASE, table)
    for index, (state, _answer) in enumerate(spec["entries"]):
        entry = table + 12 * index
        machine.w32(entry, HANDLES[index])
        machine.w32(entry + 4, state)
        machine.w32(entry + 8, OWN_BASE + 0x271 * index)
    watched = [GATE, COUNT, BASE]
    watched.extend(range(table, table + table_size, 4))
    return table, watched


_missing = [c for c in CLAIMS if c not in _self_check()]
if _missing:
    raise AssertionError(f"the fixed cases do not catch {_missing}")


def random_case(rng):
    spec = {"gate": 0 if rng.random() < 0.25 else 1, "entries": ()}
    count = rng.randrange(4)                     # 0 to 3 entries
    states = (STATE_MARKS[0], STATE_MARKS[1], 0, 0)
    answers = (SIGNAL, TIMEOUT, TIMEOUT)
    spec["entries"] = tuple((rng.choice(states), rng.choice(answers))
                            for _ in range(count))
    return spec


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.waits = deque()
        stub = int.from_bytes(machine.mu.mem_read(WAIT_IAT, 4), "little")
        machine.slots[stub] = ("WaitForSingleObject", self.on_wait)
        stub = int.from_bytes(machine.mu.mem_read(CREATE_IAT, 4), "little")
        machine.slots[stub] = ("CreateEventA", self.on_create)
        machine.hook(FINISH, self.on_finish, 0)

    def on_wait(self, e):
        if not self.waits:
            raise CaseFailure("more WFSO calls than the case scripts")
        self.events.append(("wait", e.arg(0)))
        return self.waits.popleft(), 2          # (value, nstack), as _stub wants

    def on_create(self, e):
        self.events.append(("event", e.arg(0), e.arg(1), e.arg(2), e.arg(3),
                            e.r32(COUNT)))
        return NEW_HANDLE, 4

    def on_finish(self, e):
        self.events.append(("finish", e.mu.reg_read(UC_X86_REG_ECX)))
        return 0x1A2B


def check(machine, recorder, spec, claim=None):
    table, watched = layout(machine, spec)
    words = {addr: machine.r32(addr) for addr in watched}
    words[BASE] = table
    want_events, writes, answer = queue_walk(words, spec, claim=claim)

    recorder.events.clear()
    recorder.waits = deque(entries[1] for entries in spec["entries"])
    machine.call(FUNC, limit=LIMIT_INSTR)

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

    for addr in watched:
        want = writes.get(addr, words[addr])
        after = machine.r32(addr)
        if after != want:
            diffs.append(f"word {addr:#x}: got {after:#010x}, model says {want:#010x}")

    base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != base_sp:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {base_sp:#010x}")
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
    parser.add_argument("--seed", type=int, default=31337)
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
                label = f"random gate={spec['gate']} entries={list(spec['entries'])}"
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} async_slot_acquire")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()