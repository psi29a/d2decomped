# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_strip_disguise_states against game.exe (FUN_00646020).

    cd tools/emu && .venv/bin/python unit_strip_disguise_states.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00646020

FUN_00646020 (`0x646020..0x6460ad`, one stack word the function pops with
`RET 4`) strips the disguise states a unit holds. The gate `FUN_0063a400` —
the "shapeshifted" label skills.md:3438 carries — must answer non-zero or the
function answers 0 at once. Otherwise it walks the disguise list of the record
behind the global pointer at 0x744304 (compcode.md:143: the data table at
+0x17c with a short count at +0x180, built by States.txt's load from the rows
flagged disguise): for each signed word id of the list it asks `FUN_00639df0`
(unit, id) whether the unit holds the state; a held one is looked up with
`FUN_006256b0`, and when that answers a stat list `FUN_006277e0` unlinks it
and `FUN_00626cd0` frees it — either way `unit_set_state_checked`
(FUN_00639db0) clears the state bit with flag 0. EAX is 0 on the gate's refusal
and 1 otherwise; EBX/ESI/EDI/EBP are pushed and popped. Two callers:
player_death_mode (names.tsv) pushes its EDX unit at 0x580ede and tests EAX,
and FUN_0053acc0 pushes its unit register at 0x53ad68 inside the act-load
sequence act1-end.md:694 lists.

## Oracle

The gate, the state test, the list lookup, the unlink, the free and the clear
are hooks; each logs its arguments and answers a value planted per case (the
lookup's answers are distinct sentinels or 0). The record behind 0x744304 is
planted per case: a fake record holding an id-word table at +0x17c and the
count at +0x180, some words negative or above 0x7fff to pin the sign
extension. Fixed cases cover the gate refusal, a zero count over planted ids,
a count cutting the walk short with a held state that has no list behind it,
a state the unit does not hold, and negative id words; random cases re-roll
the gate, the count, the membership and the lookup answers. The model replays
the loop from the planted inputs only. Nine planted defects —
`gate_inverted`, `eax_always_one`, `count_ignored`, `loop_from_one`,
`id_not_sign_extended`, `test_fails_always`, `lists_all_found`,
`set_state_flag_one` and `set_state_skipped_when_list_missing` — diverge on a
fixed case, so each is caught at the default count and at `--count 1`. The
function touches no memory outside its frame, so the observables are the event
stream, EAX, the four saved registers and ESP at the `RET 4`.
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x646020            # unit_strip_disguise_states: one stack word, RET 4
REC_GLOBAL = 0x744304      # the record pointer every iteration re-reads
IDS_OFF = 0x17C            # +0x17c: the disguise id words (signed)
COUNT_OFF = 0x180          # +0x180: their count (a short, signed against 0)
GATE = 0x63A400            # the "shapeshifted" gate; nstack 1, its push is the only cleanup
TEST_STATE = 0x639DF0      # does the unit hold the state; nstack 2
FIND_LIST = 0x6256B0       # the stat list behind a held state; nstack 2
REMOVE = 0x6277E0          # unlink the list from the unit; nstack 2
FREE = 0x626CD0            # free the list; nstack 1
SET_STATE = 0x639DB0       # unit_set_state_checked (names.tsv); nstack 3, flag 0
CALL_LIMIT = 50_000
D_EBX = 0xB3E8C0DE
D_ESI = 0xC1E51DE5
D_EDI = 0xD1DA24D0


class Rig:
    """Runs FUN_00646020 on game.exe with the six callees hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.gate_answer = 0
        self.pass_ids = frozenset()
        self.lists = {}
        self.answers = {}

    def install(self):
        m = self.machine

        def gate_hook(e):
            self.events.append(("gate", e.arg(0) & 0xFFFFFFFF))
            return self.gate_answer

        def test_hook(e):
            self.events.append(("test", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
            return 1 if (e.arg(1) & 0xFFFFFFFF) in self.pass_ids else 0

        def find_hook(e):
            self.events.append(("find", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
            return self.lists.get(e.arg(1) & 0xFFFFFFFF, 0)

        def remove_hook(e):
            self.events.append(("remove", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
            return self.answers["remove"]

        def free_hook(e):
            self.events.append(("free", e.arg(0) & 0xFFFFFFFF))
            return self.answers["free"]

        def set_state_hook(e):
            self.events.append(("set_state", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF, e.arg(2)))
            return self.answers["set_state"]

        m.hook(GATE, gate_hook, 1)
        m.hook(TEST_STATE, test_hook, 2)
        m.hook(FIND_LIST, find_hook, 2)
        m.hook(REMOVE, remove_hook, 2)
        m.hook(FREE, free_hook, 1)
        m.hook(SET_STATE, set_state_hook, 3)

    def plan(self, case):
        """Plant the record behind 0x744304 and this case's hook answers."""
        m = self.machine
        ids = case["ids"]
        record = m.alloc(0x200 + 2 * len(ids))
        words = b"".join(((i & 0xFFFF) | (0x8000 if i < 0 else 0)).to_bytes(2, "little") for i in ids)
        table = record + 0x200
        m.mu.mem_write(table, words)
        m.w32(record + IDS_OFF, table)
        m.mu.mem_write(record + COUNT_OFF, (case["count"] & 0xFFFF).to_bytes(2, "little"))
        m.w32(REC_GLOBAL, record)
        rng = random.Random(case["_rng"])
        self.gate_answer = case["gate"]
        self.pass_ids = frozenset(as_word(i) for i in case["pass"])
        sentinels = rng.sample(range(0x1000, 0xF0000000), max(len(case["lists"]), 1))
        raw = sorted(((as_word(i), value)) for i, value in case["lists"].items())
        sents = sorted(sentinels)
        self.lists = {sid: sents[i] for i, (sid, _) in enumerate(raw)} if case["lists"] else {}
        self.answers = {"remove": rng.randrange(0x1000, 0xF0000000),
                        "free": rng.randrange(0x1000, 0xF0000000),
                        "set_state": rng.randrange(0x1000, 0xF0000000)}
        case["_record"] = record
        case["_unit"] = case["unit"] & 0xFFFFFFFF


def as_word(i):
    """The MOVSX of a table word, as the push leaves it: sign-extended to 32 bits."""
    w = i & 0xFFFF
    return ((w - 0x10000) if w & 0x8000 else w) & 0xFFFFFFFF


def normalized_ids(case):
    """The id words as the function's MOVSX leaves them, unsigned."""
    return [as_word(i) for i in case["ids"]]


def model_call(case, mutation=None):
    """Replays the walk from the planted inputs only; returns (events, eax)."""
    events = []
    unit = case["_unit"]
    events.append(("gate", unit))
    proceed = (case["gate"] != 0) if mutation != "gate_inverted" else (case["gate"] == 0)
    if not proceed:
        return events, 1 if mutation == "eax_always_one" else 0
    ids = normalized_ids(case)
    if mutation == "id_not_sign_extended":
        ids = [i & 0xFFFF for i in case["ids"]]
    count = case["count"]
    stop = len(ids) if mutation == "count_ignored" else count
    first = 1 if mutation == "loop_from_one" else 0
    pass_ids = set(as_word(i) for i in case["pass"])
    lists = dict(case["_list_values"])
    for index in range(first, stop):
        identifier = ids[index]
        events.append(("test", unit, identifier))
        held = (identifier in pass_ids) if mutation != "test_fails_always" else False
        if not held:
            continue
        found = lists.get(identifier, 0)
        events.append(("find", unit, identifier))
        if mutation == "lists_all_found":
            found = case["_sentinel_default"] if not found else found
        if found:
            events.append(("remove", unit, found))
            events.append(("free", found))
        flag = 1 if mutation == "set_state_flag_one" else 0
        if found or mutation != "set_state_skipped_when_list_missing":
            events.append(("set_state", unit, identifier, flag))
    return events, 1


def fixed_cases():
    return [
        # the gate refuses: nothing runs, EAX 0
        {"gate": 0, "ids": [3, 4], "count": 2, "pass": [], "lists": {}, "unit": 0x5A5A5A5A},
        # a zero count walks nothing even with ids planted behind it
        {"gate": 1, "ids": [7, 8, 9], "count": 0, "pass": [7], "lists": {7: 0}, "unit": 0x12345678},
        # the count cuts the walk short; id 3 is held with no list behind it (the clear still runs);
        # id 4 beyond the count would run if the count were ignored
        {"gate": 1, "ids": [0x21, 0x22, -1, 4, 5], "count": 3, "pass": [0x21, -1, 4],
         "lists": {0x21: 0}, "unit": 0x4D55A07D},
        # a state the unit does not hold: only the test runs for it
        {"gate": 1, "ids": [6, 7], "count": 2, "pass": [6], "lists": {6: 0}, "unit": 0x1FACE5},
        # negative id words pin the sign extension of the MOVSX
        {"gate": 1, "ids": [-32768, -1, 0x7FFF], "count": 3, "pass": [-1],
         "lists": {-1: 0}, "unit": 0xC0FFEE},
    ]


def random_case(rng):
    total = rng.randrange(1, 9)
    words = []
    for _ in range(total):
        value = rng.randrange(-32768, 65536)
        words.append(value if rng.random() < 0.8 else rng.choice([-1, -2, 0x7FFF, 0x8000]))
    count = rng.randrange(0, total + 1)
    gate = 1 if rng.random() < 0.8 else 0
    pass_ids = [w for w in words[:count] if rng.random() < 0.6]
    lists = {}
    for identifier in pass_ids:
        if rng.random() < 0.7:
            lists[identifier] = 0            # placeholder; plan() assigns the sentinels
    return {"gate": gate, "ids": words, "count": count, "pass": pass_ids, "lists": lists,
            "unit": rng.randrange(0x1000, 0xF0000000)}


MUTATIONS = [
    "gate_inverted",                        # a zero gate answer lets the walk run
    "eax_always_one",                       # the gate refusal answers 1
    "count_ignored",                        # the walk runs past the count into the planted tail
    "loop_from_one",                        # the first id word is skipped
    "id_not_sign_extended",                 # the id words lose their sign extension
    "test_fails_always",                    # no state ever counts as held
    "lists_all_found",                      # a lookup never answers 0, so the unlink and free always run
    "set_state_flag_one",                   # the clear carries flag 1 instead of 0
    "set_state_skipped_when_list_missing",  # the clear waits for a stat list that is there
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        case["_rng"] = rng.randrange(1 << 30)
        rig.plan(case)                    # plant first: the model reads only planted inputs and constants
        sentinel_pool = sorted(rig.lists.values())
        default_sentinel = sentinel_pool[0] if sentinel_pool else 0x7FA5
        case["_sentinel_default"] = default_sentinel
        case["_list_values"] = dict(rig.lists)
        want_events, want_eax = model_call(case, mutation)
        result = run(rig, case)
        if result["events"] != want_events:
            return f"case {number}: events {result['events']!r}, expected {want_events!r}"
        for name, sentinel in (("ebx", D_EBX), ("esi", D_ESI), ("edi", D_EDI)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if result["eax"] != want_eax:
            return f"case {number}: EAX {result['eax']:#x}, expected {want_eax:#x}"
        if result["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000:
            return f"case {number}: ESP {result['esp']:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    case["_unit"] = case["unit"]
    m.call(FUNC, case["unit"], limit=CALL_LIMIT,
           regs={"ebx": D_EBX, "esi": D_ESI, "edi": D_EDI})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": m.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF,
        "ebx": m.mu.reg_read(emu.UC_X86_REG_EBX) & 0xFFFFFFFF,
        "esi": m.mu.reg_read(emu.UC_X86_REG_ESI) & 0xFFFFFFFF,
        "edi": m.mu.reg_read(emu.UC_X86_REG_EDI) & 0xFFFFFFFF,
        "esp": m.mu.reg_read(emu.UC_X86_REG_ESP) & 0xFFFFFFFF,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()