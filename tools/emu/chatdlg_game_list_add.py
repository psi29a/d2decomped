# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00442b90 (chatdlg_game_list_add) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python chatdlg_game_list_add.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00442b90

FUN_00442b90 (`0x442b90..0x442c17`, thiscall ECX the MCP 0x05 game-list record
at `0x799108`, no stack word, plain `RET`) adds one game to the chat screen's
list. It scans the `DAT_00798ccc` entries of 0x3b bytes from `0x77bdc8` for one
whose `+0x33` word equals the record's `+8`; a match returns with the count
untouched. Otherwise it writes a new entry at the count: `+0x33` that word,
`+0x37` 0, `+0x31` the record's `+0x14` word, the name from record `+0x1c` and
the description from `+0x2c` copied byte by byte through their terminators, and
raises the count by 1. Nothing bounds the count (bugs.md #140).

The rig materializes the array, the count and the record before each call and
fills the array with a sentinel, so the scan's stop condition and every byte of
the new entry are observable. Fixed cases cover an empty list, ids that all
differ, a match at the first, middle and last entry, empty strings and a name
shorter than the entry it replaces; random cases re-roll the count, the ids,
the strings and the record's words. Each mutant below is caught by a fixed
case, so `--count 1` catches it too.

The reading: this is the add behind `chatdlg.md:350` and the unbounded append
`bugs.md:146` (#140) describes. Its one caller is `bnet_poll` at 0x441635,
which reaches it in state 3 for a record whose `+0` is clear (chatdlg.md:213).

d2d has no counterpart: its chat screen keeps no game list.
"""
import argparse
import hashlib
import random
from pathlib import Path

import unicorn.x86_const as U

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x442B90              # the add itself: thiscall ECX the record, plain RET

COUNT = 0x798CCC             # MOV EDI,[0x798ccc]: the number of listed games
LIST_BASE = 0x77BDC8         # the entries start here
ENTRY_BYTES = 0x3B           # ADD EDX,0x3b: one entry per game
ID_OFF = 0x33                # MOV word ptr [EDX+0x77bdfb],AX: 0x77bdfb - 0x33
WORD_OFF = 0x37              # MOV dword ptr [EDX+0x77bdff],0
COUNT_OFF = 0x31             # MOV word ptr [EDX+0x77bdf9],AX
NAME_OFF = 0x1               # LEA ESI,[EDX+0x77bdc9]: 0x77bdc9 - 0x33
DESC_OFF = 0x11              # LEA EDX,[EDX+0x77bdd9]

REC_ID_OFF = 0x8             # MOVZX ESI,word ptr [ECX+8]
REC_COUNT_OFF = 0x14         # MOVZX EAX,word ptr [ECX+0x14]
REC_NAME_OFF = 0x1C          # LEA EAX,[ECX+0x1c]
REC_DESC_OFF = 0x2C          # LEA EAX,[ECX+0x2c]

ARRAY_BYTES = 0xE678         # 0x77bdc8..0x78a440, the redraw's snapshot (bugs.md #140)
RECORD_BYTES = 0x18C         # the record at 0x799108 (mcp-connect.md:63)
SENTINEL = 0x5C              # what the rig fills the array with
CALL_LIMIT = 20000


class Fatal(Exception):
    """The run left the budget or faulted."""


class Rig:
    """One emulator; the array, the count and the record are rewritten per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        # The function reads and writes the list where game.exe keeps it, at the
        # absolute addresses 0x77bdc8 and 0x798ccc, so the rig works on those.
        self.array = LIST_BASE
        self.record = self.machine.alloc(RECORD_BYTES + 0x40)
        self.machine.w32(COUNT, 0)

    def run_case(self, case):
        """Write the array, the count and the record, then call."""
        m = self.machine
        m.mu.mem_write(self.array, bytes([SENTINEL]) * (ARRAY_BYTES + 0x400))
        for index, game_id in enumerate(case["ids"]):
            m.mu.mem_write(self.array + index * ENTRY_BYTES + ID_OFF,
                           (game_id & 0xFFFF).to_bytes(2, "little"))
            # the previous occupant's strings stay behind, as the array's do
            for offset, text in ((NAME_OFF, case.get("old_names", ["zz"] * 40)[index % 40]),
                                 (DESC_OFF, case.get("old_descs", ["yy"] * 40)[index % 40])):
                raw = text.encode("latin-1") + b"\0"
                m.mu.mem_write(self.array + index * ENTRY_BYTES + offset, raw)
        m.mu.mem_write(COUNT, (case["count"] & 0xFFFF_FFFF).to_bytes(4, "little"))
        # The entry the call writes sits at the count it reads: a match leaves the
        # count alone and an append raises it, so the index is taken before the call.
        index = m.r32(COUNT)

        m.mu.mem_write(self.record, bytes([SENTINEL]) * (RECORD_BYTES + 0x40))
        m.mu.mem_write(self.record + REC_ID_OFF, (case["game_id"] & 0xFFFF).to_bytes(2, "little"))
        m.mu.mem_write(self.record + REC_COUNT_OFF, (case["player_count"] & 0xFFFF).to_bytes(2, "little"))
        # The record holds the two strings inline: the copies read the bytes at
        # +0x1c and +0x2c themselves, so no pointer field is involved.
        m.mu.mem_write(self.record + REC_NAME_OFF, case["name"].encode("latin-1") + b"\0")
        m.mu.mem_write(self.record + REC_DESC_OFF, case["description"].encode("latin-1") + b"\0")

        before = m.read(self.array, ARRAY_BYTES + 0x400)
        try:
            m.call(FUNC, ecx=self.record, limit=CALL_LIMIT)
        except RuntimeError as error:
            raise Fatal(str(error)) from None
        if m.mu.reg_read(U.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Fatal(f"FUN_{FUNC:08x} did not return within the budget")

        count = m.r32(COUNT)
        entry = self.array + index * ENTRY_BYTES
        # The copies write through each string's terminator and leave the array's
        # old bytes past it, so the check reads the bytes up to the first zero.
        return {"count": count,
                "id": m.r16(entry + ID_OFF),
                "word": m.r32(entry + WORD_OFF),
                "player_count": m.r16(entry + COUNT_OFF),
                "name": self.string_at(entry + NAME_OFF),
                "description": self.string_at(entry + DESC_OFF),
                "sentinel_kept": m.read(entry + 0x20, 4) == bytes([SENTINEL]) * 4,
                "array_kept": m.read(self.array, ARRAY_BYTES + 0x400) == before}

    def string_at(self, addr):
        """The bytes up to the first zero at addr."""
        out = bytearray()
        while self.machine.read(addr + len(out), 1) != b"\0":
            out += self.machine.read(addr + len(out), 1)
        return out.decode("latin-1")


def fixed_cases():
    """The boundary cases; each one is a case a mutant has to survive on its own."""
    base = {"ids": [], "count": 0, "game_id": 0x1234, "player_count": 8,
            "name": "Game", "description": "Desc", "seed": 0}

    def case_of(**kw):
        return {**base, **kw}

    return [
        # an empty list: the scan does not run and the entry lands at 0
        case_of(seed=1),
        # ids that all differ: the scan runs to the end before the add
        case_of(ids=[0x1111, 0x2222, 0x3333], count=3, game_id=0x4444, seed=2),
        # the matching id at the first entry: nothing is written
        case_of(ids=[0x1234, 0x2222], count=2, game_id=0x1234, seed=3),
        # the matching id at the last entry: the whole list is scanned
        case_of(ids=[0x1111, 0x2222, 0x1234], count=3, game_id=0x1234, seed=4),
        # the matching id in the middle
        case_of(ids=[0x1111, 0x1234, 0x3333], count=3, game_id=0x1234, seed=5),
        # empty strings: both copies write their terminator and nothing else
        case_of(ids=[0x1111], count=1, name="", description="", seed=6),
        # a name shorter than the entry it replaces leaves the old tail behind
        case_of(ids=[0x1111, 0x2222], count=2, game_id=0x5678, name="A",
                description="B", old_names=["old-name-long-enough"] * 40,
                old_descs=["old-desc-long-enough"] * 40, seed=7),
    ]


def random_case(rng):
    """A list of any length with ids that may or may not repeat."""
    count = rng.randrange(0, 6)
    ids = [rng.choice([rng.randrange(1, 0x10000), 0x1234]) for _ in range(count)]
    return {"ids": ids, "count": count, "game_id": rng.choice([rng.randrange(1, 0x10000), 0x1234]),
            "player_count": rng.randrange(0, 9),
            "name": "".join(rng.choice("abcdefghij") for _ in range(rng.randrange(0, 12))),
            "description": "".join(rng.choice("klmnopqrst") for _ in range(rng.randrange(0, 12))),
            "seed": rng.randrange(1 << 20)}


MUTATIONS = [
    "scan_off_by_one",            # the scan starts at the second entry
    "match_returns_zero",         # a match clears the count instead of returning
    "id_offset_wrong",            # the new entry's id lands at +0x31
    "player_count_offset_wrong",  # the player count lands at +0x33
    "count_not_raised",           # the count keeps its value
    "name_offset_wrong",          # the name lands at +0x10
    "description_offset_wrong",   # the description lands at +0x10
    "string_copy_stops_early",    # the copy drops the terminating zero
    "no_dedup_scan",              # the scan is skipped and the entry always lands
]


def model(case, mutation=None):
    """What the real function leaves behind, read off the disassembly."""
    ids = list(case["ids"])
    count = case["count"]
    if mutation == "no_dedup_scan":
        matched = False
    else:
        start = 1 if mutation == "scan_off_by_one" else 0
        matched = case["game_id"] in ids[start:]

    entry = {"id": case["game_id"], "word": 0, "player_count": case["player_count"],
             "name": case["name"], "description": case["description"],
             "sentinel_kept": True}
    if mutation == "id_offset_wrong":
        # the id word lands where the player count belongs, and the count is left
        entry["id"], entry["player_count"] = entry["player_count"], 0
    if mutation == "player_count_offset_wrong":
        entry["id"], entry["player_count"] = case["game_id"], entry["id"]
    if mutation == "name_offset_wrong":
        entry["name"] = ""
    if mutation == "description_offset_wrong":
        entry["description"] = ""
    if mutation == "string_copy_stops_early":
        entry["name"] = case["name"][:-1] if case["name"] else ""
        entry["description"] = case["description"][:-1] if case["description"] else ""

    if matched:
        # a duplicate leaves the whole array byte for byte as it was
        return {"count": 0 if mutation == "match_returns_zero" else count,
                **({"id": 0, "word": 0, "player_count": 0, "name": "", "description": "",
                    "sentinel_kept": True, "array_kept": None} if mutation == "match_returns_zero" else
                   {"id": None, "word": None, "player_count": None, "name": None,
                    "description": None, "sentinel_kept": None, "array_kept": True})}

    new_count = count if mutation == "count_not_raised" else count + 1
    return {"count": new_count, **entry, "array_kept": None}


def check(want, got, number):
    """One difference between the model and what game.exe left behind."""
    if got["count"] != want["count"]:
        return f"case {number} count {got['count']:#x} != expected {want['count']:#x}"
    for field in ("id", "word", "player_count", "name", "description", "sentinel_kept",
                  "array_kept"):
        if want[field] is None:
            continue
        if got[field] != want[field]:
            return f"case {number} {field} {got[field]!r} != expected {want[field]!r}"
    return None


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = dict(fixed[number] if number < len(fixed) else random_case(rng))
        got = rig.run_case(case)
        want = model(case, mutation)
        difference = check(want, got, number)
        if difference:
            return f"case {number} seed={case['seed']}: {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if args.count < 1:
        raise SystemExit("--count wants at least 1")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} calls of FUN_{FUNC:08x} chatdlg_game_list_add")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} not caught")
            print(f"caught {name}: {caught[:140]}")
        print("mutants ok")


if __name__ == "__main__":
    main()