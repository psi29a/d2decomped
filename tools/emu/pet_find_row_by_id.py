# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's pet row search (FUN_00574a20, pet_find_row_by_id).

Run: cd tools/emu && .venv/bin/python pet_find_row_by_id.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00574a20

FUN_00574a20 (fastcall, ECX a unit, EDX an id to find; plain `ret`, 129
bytes 0x574a20..0x574aa1) finds which PetType row's list holds that id:

    00574a22  PUSH ECX; CALL 0x6221A0     ; player_data, ret-arg consumed (nstack 1)
    00574a2c  JNE  ...                    ; null: line 0x3dc through the assert trio, exit -1
    00574a4d  MOV EDI,[EAX+0x44]; TEST;   ; a null lists struct returns 0 at once
    00574a60  MOV ESI,[ECX+0xBF0]         ; the count at [[0x744304]+0xbf0]
    00574a6b  CMP ESI,1; JLE              ; count <= 1 returns 0 without looking
    00574a72  loop index 1..count-1:      ; row 0 (the "none" group, pet-ai.md) is never scanned
              entry at *lists + 12*index; a null entry is skipped
              node walk: head = *(entry); match while [node+4] != EDX,
              next = [node+0x14]; the first match returns the index

The count cell reads 0 in a fresh emulator and each case writes its own;
the three strings at 0x6cc837 are empty in the image (align_64_plus_8.py).
pet_group_release.py runs this body natively through pet_add ->
pets_release_group / pet_set_max -> pet_remove_by_id, but its model is the
surviving lists only: it never pins the start index, the count<=1 exit, the
node fields or the assert arm, and shadow_init.py merely hooks it as the
"pettype" callee.  This dedicated oracle does; player_data and the assert
trio are hooked (the fatal hook returns a zero block so the fall-through
returns 0 cleanly), no MPQs are read.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

FUNC = 0x574A20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
PLAYER_DATA = 0x6221A0            # ret-arg call: hook with nstack 1 (flavie_talk.py and others)
ASSERT_ADDRESS = 0x408090         # returns its own return address; the pushed line is not read
REPORT = 0x408A60                 # (the name word, the address value); nstack 0 like align_64_plus_8.py
FATAL = 0x681E09                  # exit(-1): hooked to return a zero block so the fall-through ends at 0
COUNT_TABLE_POINTER = 0x744304    # [[0x744304]+0xbf0] is the PetType row count
NAME_WORD = 0x6CC837              # empty in the image
ASSERT_LINE = 0x3DC
ASSERT_SENTINEL = 0xCAFEBABE      # what the assert-address hook answers with
NODE_ID_OFFSET = 4                # [node+4] the id, compared with EDX
NODE_NEXT_OFFSET = 0x14           # [node+0x14] the next node
DECOY_XOR = 0x5A5A5A5A            # the value written at [node+8], never an id
ENTRY_STRIDE = 12
CALL_LIMIT = 100_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def fixed_cases():
    """Hand-picked inputs.  Each mutant below diverges on at least one of
    these: a decoy match in row 0 (start_at_zero), a match at index == count
    that only an inclusive bound would read, nodes whose [+8] decoy differs
    from their id, a chain match reachable only through [+0x14], two rows
    holding the target (first match wins) and the null player-data arm."""
    return [
        {"unit": 0x11110001, "null_player_data": False, "count": 3, "target": 500,
         "entries": [[500], [911], [1200, 500]]},
        {"unit": 0x11110002, "null_player_data": False, "count": 1, "target": 500,
         "entries": [[500]]},
        {"unit": 0x11110003, "null_player_data": False, "count": 3, "target": 911,
         "entries": [[500], None, [1200, 500]], "lists_null": True},
        {"unit": 0x11110004, "null_player_data": True, "count": 3, "target": 500,
         "entries": [[500], [911]]},
        {"unit": 0x11110005, "null_player_data": False, "count": 4, "target": 500,
         "entries": [[7], [500], [888], [500]]},
        {"unit": 0x11110006, "null_player_data": False, "count": 4, "target": 500,
         "entries": [[7], None, [888, 500], None]},
        {"unit": 0x11110007, "null_player_data": False, "count": 3, "target": 12345,
         "entries": [[7], [8], [9]]},
        {"unit": 0x11110008, "null_player_data": False, "count": 2, "target": 500,
         "entries": [None, [6], [500]]},
    ]


POOL = (500, 777, 888, 911, 1200)


def random_case(rng):
    """A random count and rows; the target usually comes from the small id
    pool so several rows can hold it."""
    count = rng.randrange(0, 5)
    entries = []
    for _ in range(count + (1 if rng.random() < 0.3 else 0)):
        if rng.random() < 0.2:
            entries.append(None)
        else:
            entries.append([rng.choice(POOL + (rng.randrange(1, 1 << 20),)) for _ in range(rng.randrange(0, 4))])
    target = rng.choice(POOL) if rng.random() < 0.8 else rng.randrange(1, 1 << 20)
    return {"unit": rng.getrandbits(32) & 0xFFFFFFFC, "null_player_data": rng.random() < 0.1,
            "count": count, "target": target, "entries": entries}


def model(case, mutation=None):
    """The result and the event trail game.exe should give.  Mutants bend one
    detail each; a null player data answers the assert arm and then falls
    through to a clean 0 through the zero block."""
    events = [("player_data", case["unit"])]
    if case["null_player_data"]:
        if mutation == "null_player_data_silent":
            return {"result": 0, "events": events}
        events += [("assert", ASSERT_LINE), ("report", NAME_WORD, ASSERT_SENTINEL), ("fatal", 0xFFFFFFFF)]
        return {"result": 0, "events": events}
    if case.get("lists_null"):
        return {"result": 0, "events": events}
    start = 0 if mutation == "start_at_zero" else 1
    limit = case["count"] + (1 if mutation == "bound_inclusive" else 0)
    matches = []
    for index in range(start, limit):
        chain = case["entries"][index] if index < len(case["entries"]) else None
        ids = list(chain) if chain else []
        if mutation == "next_offset_plus_0x10" and ids:
            ids = ids[:1]                    # every node's [+0x10] is zero: the walk ends at the head
        for ident in ids:
            read_at = ident ^ DECOY_XOR if mutation == "id_offset_plus_8" else ident
            if read_at == case["target"]:
                matches.append(index)
    result = 0
    if matches:
        result = matches[-1] if mutation == "last_match_wins" else matches[0]
    return {"result": result, "events": events}


MUTATIONS = ("start_at_zero", "bound_inclusive", "id_offset_plus_8",
             "next_offset_plus_0x10", "last_match_wins", "null_player_data_silent")


def describe(key, got, want):
    """A short line naming the first difference."""
    if isinstance(got, list) and isinstance(want, list):
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"{key} first difference at event {index}: got={left!r} want={right!r}"
        return ""
    if isinstance(got, int) and isinstance(want, int):
        return f"{key} got=0x{got & 0xFFFFFFFF:08x} want=0x{want & 0xFFFFFFFF:08x}"
    return f"{key} got={got!r} want={want!r}"


class Rig:
    """One emulator; each case builds the lists struct, the entry array and
    the node chains from the case, writes the row count, then calls
    FUN_00574a20.  player_data answers with the case's block; the assert
    trio is recorded."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = []
        self.pd_block = 0
        self.zero_block = machine.alloc(0x80)
        require(machine.cstr(NAME_WORD) == "", "0x6cc837 is not the empty name word")
        self.count_cell = machine.r32(COUNT_TABLE_POINTER) + 0xBF0

        def player_data(current):
            self.events.append(("player_data", current.arg(0)))
            return self.pd_block

        machine.hook(PLAYER_DATA, player_data, 1)
        machine.hook(ASSERT_ADDRESS, lambda current: (self.events.append(("assert", current.arg(0))),
                                                      ASSERT_SENTINEL)[1], 0)
        machine.hook(REPORT, lambda current: (self.events.append(("report", current.arg(0), current.arg(1))),
                                              0)[1], 0)
        machine.hook(FATAL, lambda current: (self.events.append(("fatal", current.arg(0))),
                                             self.zero_block)[1], 1)

    def build(self, case):
        """The lists struct at pd+0x44 (a one-word header whose word is the
        array base, or null), the entry array and the nodes; every node's
        [+8] is a decoy and its [+0x10] is zero."""
        machine = self.machine
        count_slots = max(case["count"], len(case["entries"]), 1)
        pd_block = machine.alloc(0x60)
        array_base = machine.alloc(count_slots * ENTRY_STRIDE + ENTRY_STRIDE)
        for index, chain in enumerate(case["entries"]):
            node_address = 0
            for ident in reversed(chain or []):
                node = machine.alloc(0x18)
                machine.w32(node + NODE_ID_OFFSET, ident)
                machine.w32(node + 8, ident ^ DECOY_XOR)
                machine.w32(node + 0x10, 0)
                machine.w32(node + NODE_NEXT_OFFSET, node_address)
                node_address = node
            machine.w32(array_base + index * ENTRY_STRIDE, node_address)
        lists_struct = machine.alloc(4)
        machine.w32(lists_struct, array_base)
        machine.w32(pd_block + 0x44, 0 if case.get("lists_null") else lists_struct)
        machine.w32(self.count_cell, case["count"])
        self.pd_block = 0 if case["null_player_data"] else pd_block

    def run(self, case):
        machine = self.machine
        del self.events[:]
        self.build(case)
        result = machine.call(FUNC, ecx=case["unit"], edx=case["target"], limit=CALL_LIMIT)
        return {"result": result & 0xFFFFFFFF, "events": list(self.events),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        want = model(case, mutation)
        got = rig.run(case)
        message = describe("events", got["events"], want["events"])
        if not message and got["result"] != want["result"]:
            message = describe("result", got["result"], want["result"])
        if message:
            return (f"case {number} FUN_{FUNC:08x} count={case['count']} target={case['target']}: " + message)
        if got["eip"] != emu.RET_MAGIC:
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} pet_find_row_by_id ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()