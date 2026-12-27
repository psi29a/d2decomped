# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0052EFF0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python game_player_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0052EFF0

`game_player_count` (the gap map's 132 bytes at 0x52eff0, last instruction
the RET 0x4 at 0x52f071; a stack word game id, cleaned by the callee):

    PUSH EBP/EBX/ESI/EDI
    PUSH 0x882d18 ; CALL [0x6cc218]     ; EnterCriticalSection on the game-table lock
    EAX := MOVZX word [EBP+8]           ; the id's low word
    EAX := [EAX*4 + 0x882d34]           ; the key table slot of that game id
    ESI := (EAX == 0 or EAX == -1) ? 0 : EAX   ; empty slots read as no key
    EDI := [0x6cc214]                   ; LeaveCriticalSection import
    PUSH 0x882d18 ; CALL EDI            ; leave the table lock
    ECX := ESI ; CALL FUN_0052e860      ; server_game_find_locked(key), even for key 0
    ESI := answer; EBX := 0
    no record -> RET with EAX = 0       ; "0 without a game" (net-join.md:619)
    EBX := FUN_0052dbc0(EBX := ESI+0x1120)   ; the player chains' unit count
                                       ; (net-join.md:593, "players" at +0x1120)
    ESI := [record+0x18]; null -> fatal  ; line 0x1064 report, then exit(-1); in the
                                       ; emulator the hook lets execution continue into
                                       ; the final leave of that zero lock word
    PUSH ESI ; CALL EDI                 ; leave the record's lock word
    MOV EAX,EBX ; RET 0x4               ; the answer is the count

Its one caller per XrefsTo on 2026-12-24 is FUN_0044CF20 at 0x44cfa2 (id 1),
as net-join.md:619 records.

Hook rationale: the two critical-section imports go through [0x6cc218] /
[0x6cc214], so their stub addresses are replaced in machine.slots as
sfile_get_exe_folder.py does; FUN_0052E860 (server_game_find_locked, the
hash_table_lookup caller of net-join.md) answers a scripted record and is
hooked here instead of running; FUN_0052DBC0 counts 128 unit chains per
net-join.md:593 and answers a scripted count, logging the chain offset so the
players/monsters choice stays observable. The fatal trio (0x408090 line report,
0x408a60 assert print, FUN_00681E09 exit(-1)) is hooked; the process would not
return from the real exit, so the model states what the emulation does instead:
the zero lock word leaves via the final CALL EDI. The function itself writes no
memory, so the observables are the event log and the return value in EAX. Fixed
cases cover a valid key with players counted, an empty (-1) slot reading as key
0, a 0 slot without a game, an id whose high word differs (the MOVZX truncates
it), and the fatal zero lock word; random cases draw keys, slots, records and
counts. Every mutant is caught by a fixed case, so `--count 1` proves the same
as the full run. The mutants: table_offset_wrong, word_not_truncated,
negative_slot_used, find_key_plus_one, count_base_monsters,
fatal_check_inverted, first_leave_skipped, final_leave_skipped,
no_game_returns_one, ret_count_dropped.

Re-check: Ghidra headless `Disasm 0x52EFF0 0x52F074`, `XrefsTo 0x52EFF0`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EIP, UC_X86_REG_ESP, UC_X86_REG_EBX,
                               UC_X86_REG_ECX)

import emu

MASK = 0xFFFFFFFF
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52EFF0                  # game_player_count
TABLE = 0x882D34                 # the key table slot of a game id
LOCK_GLOBAL = 0x882D18           # the game-table critical section
IAT_ENTER = 0x6CC218             # EnterCriticalSection's import slot
IAT_LEAVE = 0x6CC214             # LeaveCriticalSection's import slot
FIND = 0x52E860                  # server_game_find_locked, hooked here
COUNT = 0x52DBC0                 # the 128-chain unit counter, scripted here
ASSERT = 0x408090                # the fatal line report, hooked
REPORT = 0x408A60                # the assert print, hooked
EXIT_PROCESS = 0x681E09          # exit(-1): hooked so the run continues
ASSERT_LINE = 0x1064             # the fatal line of this function
ASSERT_STRING = 0x6CC837         # its report string
PLAYER_OFFSET = 0x1120           # the players' chains, record + 0x1120
MONSTER_OFFSET = 0x1320          # the monsters' chains (the mutant's base)

CALL_LIMIT = 20000

MUTATIONS = ("table_offset_wrong", "word_not_truncated", "negative_slot_used",
             "find_key_plus_one", "count_base_monsters", "fatal_check_inverted",
             "first_leave_skipped", "final_leave_skipped", "no_game_returns_one",
             "ret_count_dropped")

OBSERVABLES = ("events", "ret")


class Rig:
    """One emulator; each case plants key-table slots and a scripted record.
    The critical-section imports are replaced at their stub addresses."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.record_addr = 0         # what the last find answered
        self.find_record = 0         # what the find hook answers this case
        self.count_value = 0
        machine = self.machine
        machine.hook(FIND, self.on_find, 0)
        machine.hook(COUNT, self.on_count, 0)
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 1)
        enter_target = machine.r32(IAT_ENTER)
        leave_target = machine.r32(IAT_LEAVE)
        machine.slots[enter_target] = ("EnterCriticalSection", self.cs("cs-enter"))
        machine.slots[leave_target] = ("LeaveCriticalSection", self.cs("cs-leave"))

    def cs(self, tag):
        """A critical section import: log it with its argument and pop the one
        pushed word, as the stdcall callee would."""

        def handler(c):
            self.events.append((tag, c.arg(0) & MASK))
            return 0, 1
        return handler

    def on_find(self, c):
        """server_game_find_locked(key in ECX): log the key and answer the
        scripted record."""
        key = c.mu.reg_read(UC_X86_REG_ECX) & MASK
        self.events.append(("find", key))
        self.record_addr = self.find_record
        return self.find_record

    def on_count(self, c):
        """The unit counter: log the chain offset from the record and answer
        the scripted count."""
        chain = c.mu.reg_read(UC_X86_REG_EBX) & MASK
        self.events.append(("count", (chain - self.record_addr) & MASK))
        return self.count_value

    def on_assert(self, c):
        """The fatal line report: log the line and answer 0 for the pushed word."""
        self.events.append(("assert", c.arg(0) & MASK))
        return 0

    def on_report(self, c):
        """The assert print: log the string pointer and the pushed word."""
        self.events.append(("report", c.arg(0) & MASK, c.arg(1) & MASK))
        return 0

    def on_exit(self, c):
        """exit(-1): log it; the hooked callee returns, so the function's own
        epilogue runs on (the model states exactly that)."""
        self.events.append(("exit", c.arg(0) & MASK))
        return 0

    def setup(self, case):
        machine = self.machine
        self.events = []
        for index, value in case["slots"].items():
            machine.w32(TABLE + 4 * index, value & MASK)
        self.record_addr = 0
        self.find_record = 0
        if case.get("record", False):
            addr = machine.alloc(0x40)
            machine.mu.mem_write(addr, b"\x00" * 0x40)
            machine.w32(addr + 0x18, case.get("lock", 0) & MASK)
            self.find_record = addr
        self.count_value = case.get("count", 0) & MASK

    def run(self, game_id):
        """Call FUN_0052EFF0 with the id and check it returns cleanly; its
        answer is the return value."""
        machine = self.machine
        eax = machine.call(FUNC, game_id & MASK, limit=CALL_LIMIT)
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        expected = emu.STACK + emu.STACK_SIZE - 0x1000
        if esp != expected:
            raise RuntimeError(f"FUN_{FUNC:08X} left ESP at 0x{esp:08x}")
        return eax & MASK


def model(case, mutation=None):
    """The observables from the case and the disassembly alone."""
    events = []
    game_id = case["game_id"] & MASK
    index = (game_id & 0xFFFF) if mutation != "word_not_truncated" else game_id
    slot_index = index + (1 if mutation == "table_offset_wrong" else 0)
    slot = case["slots"].get(slot_index, 0)

    events.append(("cs-enter", LOCK_GLOBAL))
    if mutation != "first_leave_skipped":
        events.append(("cs-leave", LOCK_GLOBAL))

    key = slot & MASK
    if mutation == "negative_slot_used":
        raw = 0 if key == 0 else key                 # only the zero test remains
    else:
        raw = 0 if key in (0, 0xFFFFFFFF) else key   # empty slots read as no key
    find_key = (raw + 1) & MASK if mutation == "find_key_plus_one" else raw
    events.append(("find", find_key))

    if not case.get("record", False):
        ret = 1 if mutation == "no_game_returns_one" else 0
        return {"events": events, "ret": ret}

    events.append(("count",
                   MONSTER_OFFSET if mutation == "count_base_monsters" else PLAYER_OFFSET))
    lock = case.get("lock", 0) & MASK
    fatal_taken = (lock != 0) if mutation == "fatal_check_inverted" else (lock == 0)
    if fatal_taken:
        # the real report and exit; the hooked exit lets the epilogue run, so
        # the record's (zero) lock word still leaves
        events.append(("assert", ASSERT_LINE))
        events.append(("report", ASSERT_STRING, 0))
        events.append(("exit", 0xFFFFFFFF))
        events.append(("cs-leave", 0))
    elif mutation != "final_leave_skipped":
        events.append(("cs-leave", lock))

    ret = case.get("count", 0) & MASK
    if mutation == "ret_count_dropped":
        ret = 0
    return {"events": events, "ret": ret}


def fixed_cases():
    """The covering configurations; see the module docstring."""
    return [
        {"game_id": 5,                                       # a valid key: the players
         "slots": {4: 0x1000A4, 5: 0x2000B8, 6: 0x3000CC},    # of game 5 are counted
         "record": True, "lock": 0x1234, "count": 7},
        {"game_id": 9,                                       # the -1 slot reads as
         "slots": {8: 0x400DC, 9: 0xFFFFFFFF, 10: 0x500F0},   # key 0; find still runs
         "record": True, "lock": 1, "count": 3},
        {"game_id": 3,                                       # a 0 slot without a game
         "slots": {2: 0x60104, 3: 0, 4: 0x70118},            # answers 0
         "record": False, "count": 0},
        {"game_id": 0x10001,                                 # the id's high word is
         "slots": {1: 0x8012C, 2: 0x90140, 0x10001: 0xA0154},# truncated by the MOVZX
         "record": True, "lock": 5, "count": 2},
        {"game_id": 7,                                       # a zero lock word is
         "slots": {6: 0xB0168, 7: 0xC017C, 8: 0xD0190},       # fatal, line 0x1064
         "record": True, "lock": 0, "count": 4},
    ]


def random_case(rng):
    """A random id, slot set, record and count."""
    game_id = rng.randrange(0, 12)
    slots = {}
    for index in range(max(0, game_id - 2), game_id + 4):
        slots[index] = rng.choice((rng.randrange(1, 1 << 20),
                                   rng.randrange(1 << 20, (1 << 32) - 1)))
    if rng.random() < 0.15:
        slots[game_id] = rng.choice((0, 0xFFFFFFFF))
    return {"game_id": game_id,
            "slots": slots,
            "record": rng.random() < 0.7,
            "lock": rng.choice((0, rng.randrange(1, 1 << 20))),
            "count": rng.getrandbits(8)}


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
    for number, case in enumerate(cases):
        try:
            rig.setup(case)
            got_ret = rig.run(case["game_id"])
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08X} {brief(case)}: {err}"
        got = {"events": list(rig.events), "ret": got_ret}
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08X} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])} "
                        f"spec={brief(case)}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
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
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08X} game_player_count")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08X}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()