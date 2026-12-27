# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's game-name probe (FUN_0052f8b0).

Run: cd tools/emu && .venv/bin/python game_name_probe.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052f8b0

FUN_0052f8b0 (fastcall ECX the name, plain RET, 136 bytes 0x52f8b0..0x52f937)
answers whether a game with that name already exists in the table at
0x882d38 (net-join.md "More Game.cpp functions": the probe FUN_0052f940's
name uniquifier consults; bugs.md #112).  Ground truth from the disassembly:

    0052f8b5  MOV EDI, 0x882d38 ... CMP EDI, 0x883d38; JL   ; 1024 slot scan
    0052f8c2  TEST ECX,ECX; JE next ; CMP ECX,-1; JE next   ; 0/-1 slots skip
    0052f8cb  CALL 0x52e860                       ; server_game_find_locked(ECX)
    0052f8d6  PUSH 0x10; LEA EAX,[ESI+0x2a]; PUSH EAX; PUSH EBX; CALL 0x413590
                                                  ; the name against record +0x2a,
                                                  ; strnicmp, bounded at 0x10
    match (result 0):  leave [record+0x18] via [0x6cc214], return 0 - first
                       match wins, later slots are not scanned
    no match:          leave the lock, scan on; all 1024 slots -> return 1
    null lock ([record+0x18] == 0) on either arm: the Game.cpp line-0x1064
                       assert pair (FUN_00408090, FUN_00408a60 with the empty
                       string at 0x6cc837 and its answer) then exit(-1)

The find and the compare are hooked callees (their own semantics live in
server_game_find_locked.py and names.tsv); this oracle claims the probe's
own: the scan bounds, the 0/-1 slot skip, first-match-wins, the record +0x2a
name argument bounded at 0x10, the lock at +0x18 handed to
LeaveCriticalSection (IAT 0x6cc214) and both assert arms.  net_join_bugs.py
only hooks it as a stand-in, so its body never runs there.  No MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

FUNC = 0x52F8B0
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
SLOT_BASE, SLOT_END = 0x882D38, 0x883D38      # the scanned table; its end word is one slot past
SLOTS = (SLOT_END - SLOT_BASE) // 4           # 1024 dwords
FIND = 0x52E860                # server_game_find_locked, fastcall ECX, plain RET
STRNICMP = 0x413590            # the compare wrapper, `ret 0xc`
CMP_LIMIT = 0x10               # the bound the probe pushes for the record name
REC_NAME_OFFSET, REC_LOCK_OFFSET, RECORD_SIZE = 0x2A, 0x18, 0x40
LEAVE_IAT = 0x6CC214           # the LeaveCriticalSection import slot
ASSERT_CALLER, ERROR_REPORT, EXIT_PROCESS = 0x408090, 0x408A60, 0x681E09
ASSERT_LINE, ERROR_FILE = 0x1064, 0x6CC837
ASSERT_ANSWER = 0x1A1A1A1A     # what the assert hook hands back to the report
CALL_LIMIT = 200_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


def fold(byte):
    """Uppercase to lowercase so the compare is case-insensitive."""
    return byte + 32 if 65 <= byte <= 90 else byte


def ci_cmp(a, b):
    """The stubbed strnicmp: both sides padded to CMP_LIMIT, first folded
    difference decides.  The model and the hook share it, so a match never
    depends on luck."""
    left = (a + b"\0" * CMP_LIMIT)[:CMP_LIMIT]
    right = (b + b"\0" * CMP_LIMIT)[:CMP_LIMIT]
    for x, y in zip(left, right):
        fx, fy = fold(x), fold(y)
        if fx != fy:
            return -1 if fx < fy else 1
    return 0


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: the scan's end, the 0 and -1 slot skips, first-match-wins, the
    leave on a match, the null-lock assert arms and the compare bound."""
    def record(name, crit):
        return {"name": name, "crit": crit}

    return [
        # A match in the fifth slot leaves its lock and answers 0 at once.
        {"name": "alpha", "slots": [{"index": 5, "key": 0x12340005, "record": record(b"alpha", 0xC0FFEE01)}]},
        # A non-match passes its lock and the scan continues; the match in
        # slot 8 wins before slot 11 is reached.
        {"name": "alpha", "slots": [
            {"index": 2, "key": 0x11110001, "record": record(b"beta", 0xC0FFEE02)},
            {"index": 5, "key": 0x11110002, "record": record(b"ALPHA", 0xC0FFEE03)},
            {"index": 8, "key": 0x11110003, "record": record(b"gamma", 0xC0FFEE04)}]},
        # A zero slot and a -1 slot are skipped without any call.
        {"name": "zzz", "slots": [
            {"index": 3, "key": 0, "record": None},
            {"index": 7, "key": 0xFFFFFFFF, "record": None}]},
        # Only the word at 0x883d38 - one slot past the table - holds a key;
        # the scan proper is empty and answers 1.
        {"name": "alpha", "slots": [],
         "end": {"key": 0x99990001, "record": record(b"gamma", 0xC0FFEE05)}},
        # A match whose record has no lock: the assert pair, no leave.
        {"name": "alpha", "slots": [{"index": 4, "key": 0x22220001, "record": record(b"alpha", 0)}]},
        # A non-match whose record has no lock: the same assert pair.
        {"name": "alpha", "slots": [
            {"index": 4, "key": 0x33330001, "record": record(b"beta", 0)},
            {"index": 6, "key": 0x33330002, "record": record(b"gamma", 0xC0FFEE06)}]},
    ]


NAME_ALPHABET = "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
RECORD_NAMES = (b"alpha", b"BETA", b"gamma", b"deltaX", b"epsilon", b"zeta")


def random_case(rng):
    """A random name, a handful of slots with unique keys, occasionally an
    empty or -1 slot, records that match the query about a third of the time
    and sometimes carry no lock, and rarely a key one slot past the table."""
    name = "".join(rng.choice(NAME_ALPHABET) for _ in range(rng.randrange(1, 9)))
    slots = []
    used_indexes, used_keys = set(), set()
    for _ in range(rng.randrange(0, 7)):
        index = rng.randrange(SLOTS)
        while index in used_indexes:
            index = rng.randrange(SLOTS)
        used_indexes.add(index)
        pick = rng.random()
        if pick < 0.15:
            slots.append({"index": index, "key": 0, "record": None})
            continue
        if pick < 0.25:
            slots.append({"index": index, "key": 0xFFFFFFFF, "record": None})
            continue
        key = rng.getrandbits(32)
        while key in (0, 0xFFFFFFFF) or key in used_keys:
            key = rng.getrandbits(32)
        used_keys.add(key)
        record_name = rng.choice(RECORD_NAMES + (name.encode("latin-1"),) * 2)
        crit = 0 if rng.random() < 0.25 else rng.getrandbits(31) | 0x100
        slots.append({"index": index, "key": key, "record": {"name": record_name, "crit": crit}})
    case = {"name": name, "slots": slots}
    if rng.random() < 0.15:
        key = rng.getrandbits(32)
        while key in (0, 0xFFFFFFFF) or key in used_keys:
            key = rng.getrandbits(32)
        case["end"] = {"key": key, "record": {"name": rng.choice(RECORD_NAMES), "crit": rng.getrandbits(31) | 0x100}}
    return case


def build(rig, case):
    """Write the table and the records for one case; resolve the plan the
    model then predicts from (indices ascending, like the address scan)."""
    machine = rig.machine
    del rig.events[:]
    rig.find_answers = {}
    machine.mu.mem_write(SLOT_BASE, b"\xff" * (4 * SLOTS))       # every slot starts at -1
    case["_name_addr"] = machine.put(case["name"].encode("latin-1"))

    def add(entry):
        if entry is None:
            return None
        record = entry["record"]
        record_addr = 0
        if record is not None:
            block = machine.alloc(RECORD_SIZE)
            machine.mu.mem_write(block, b"\0" * RECORD_SIZE)
            machine.mu.mem_write(block + REC_NAME_OFFSET, record["name"] + b"\0")
            machine.w32(block + REC_LOCK_OFFSET, record["crit"])
            record_addr = block
            rig.find_answers[entry["key"]] = block
        return {"key": entry["key"], "record": record_addr or None,
                "crit": record["crit"] if record is not None else 0,
                "match": record is not None and ci_cmp(case["name"].encode("latin-1"), record["name"]) == 0}

    plan = []
    for spec in sorted(case["slots"], key=lambda item: item["index"]):
        machine.w32(SLOT_BASE + 4 * spec["index"], spec["key"] & 0xFFFFFFFF)
        plan.append(add(spec))
    case["_plan"] = plan
    if "end" in case:
        machine.w32(SLOT_END, case["end"]["key"] & 0xFFFFFFFF)
        case["_end_entry"] = add(case["end"])
    else:
        case["_end_entry"] = None


def model(case, mutation=None):
    """The event log game.exe should produce: for each valid slot in address
    order a find, then a compare of the name against the record's +0x2a and
    a leave of its +0x18 lock; a match answers at once, a null lock runs the
    assert pair.  Mutants bend one detail each."""
    events = []

    def walk(entry):
        """One slot; returns True when the scan stops here."""
        key = entry["key"] & 0xFFFFFFFF
        skip = key == 0 or key == 0xFFFFFFFF
        if key == 0 and mutation == "zero_slots_searched":
            skip = False
        if key == 0xFFFFFFFF and mutation == "minus_one_slots_searched":
            skip = False
        if skip:
            return False
        events.append(("find", key))
        if entry["record"] is None:
            return False
        limit = 0x11 if mutation == "cmp_limit_0x11" else CMP_LIMIT
        events.append(("cmp", case["_name_addr"], entry["record"] + REC_NAME_OFFSET, limit))
        crit = entry["crit"]
        if crit == 0:
            if mutation == "null_lock_leaves_first":
                events.append(("leave", 0))
            events.extend([("assert", ASSERT_LINE), ("error", ERROR_FILE, ASSERT_ANSWER), ("exit", 0xFFFFFFFF)])
            return True
        if entry["match"]:
            if mutation != "match_leaves_no_lock":
                events.append(("leave", crit))
            return mutation != "match_keeps_scanning"
        events.append(("leave", crit))
        return False

    for entry in case["_plan"]:
        if walk(entry):
            return {"events": events, "fatal": any(event[0] == "exit" for event in events)}
    if mutation == "loop_reads_one_past_end" and case["_end_entry"] is not None:
        walk(case["_end_entry"])
    return {"events": events, "fatal": False}


MUTATIONS = ("loop_reads_one_past_end", "zero_slots_searched", "minus_one_slots_searched",
             "match_keeps_scanning", "match_leaves_no_lock", "null_lock_leaves_first",
             "cmp_limit_0x11")


def describe(got, want):
    """A short line naming the first difference."""
    for index in range(max(len(got), len(want))):
        left = got[index] if index < len(got) else None
        right = want[index] if index < len(want) else None
        if left != right:
            return f"first difference at event {index}: got={left!r} want={right!r}"
    return ""


class Rig:
    """One emulator; each case writes the table and its records, then calls
    FUN_0052f8b0 with the name in ECX.  server_game_find_locked answers a
    scripted record (or 0), the compare stub runs the shared ci_cmp and the
    lock leave goes through the import slot."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.find_answers = {}

        def find_locked(current):
            key = current.mu.reg_read(UC_X86_REG_ECX) & 0xFFFFFFFF
            self.events.append(("find", key))
            return self.find_answers.get(key, 0)

        def strnicmp_stub(current):
            limit = current.arg(2)
            a = bytes(current.mu.mem_read(current.arg(0), limit))
            b = bytes(current.mu.mem_read(current.arg(1), limit))
            self.events.append(("cmp", current.arg(0), current.arg(1), limit))
            return ci_cmp(a, b) & 0xFFFFFFFF

        def leave_stub(current):
            self.events.append(("leave", current.arg(0)))
            return (0, 1)                  # stdcall: pops its one word

        def assert_caller(current):
            self.events.append(("assert", current.arg(0)))
            return ASSERT_ANSWER

        def error_report(current):
            self.events.append(("error", current.arg(0), current.arg(1)))
            return 0

        def exit_process(current):
            self.events.append(("exit", current.arg(0)))
            raise Fatal(current.arg(0))

        machine.hook(FIND, find_locked, 0)
        machine.hook(STRNICMP, strnicmp_stub, 3)
        machine.slots[machine.r32(LEAVE_IAT)] = ("LeaveCriticalSection", leave_stub)
        machine.hook(ASSERT_CALLER, assert_caller, 0)
        machine.hook(ERROR_REPORT, error_report, 0)
        machine.hook(EXIT_PROCESS, exit_process, 0)

    def run(self, case):
        machine = self.machine
        build(self, case)
        fatal = None
        try:
            ret = machine.call(FUNC, ecx=case["_name_addr"], limit=CALL_LIMIT)
        except Fatal as err:
            ret, fatal = 0, err.value & 0xFFFFFFFF
        eip = machine.mu.reg_read(UC_X86_REG_EIP)
        return {"events": list(self.events), "eip": eip, "fatal": fatal is not None,
                "ret": ret}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        message = describe(got["events"], want["events"])
        if message:
            return f"case {number} FUN_{FUNC:08x} name={case['name']!r}: {message}"
        if got["fatal"] != want["fatal"]:
            return f"case {number} FUN_{FUNC:08x} name={case['name']!r}: fatal got={got['fatal']} want={want['fatal']}"
        if not got["fatal"] and got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return cleanly: eip=0x{got['eip']:08x}"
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} game_name_probe ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()