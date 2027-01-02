# SPDX-License-Identifier: GPL-3.0-or-later
r"""Q14's tomb level info packet against game.exe (FUN_0059d6a0).

    cd tools/emu && .venv/bin/python q14_send_tomb_level_info.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0059d6a0

FUN_0059d6a0 (`0x59d6a0..0x59d720`, fastcall ECX the game and EDX the object
that read the scroll, no stack arguments) is `Q14_SendTombLevelInfo`
(quests-act2.md "The tomb map marker"): it looks up quest record 13 with
FUN_00543640 (ECX the game, EDX 0xd), writes {u8 0x50, u16 0xd} at the head of
a 20-byte stack frame, resolves the client stream through FUN_005531c0 (the
object in EDX, EDX 0x6e2068, the pushed line word 0x45f) and asks scmd_copy_15
(FUN_0053d7e0) to queue fifteen bytes of that frame. When FUN_0061aeb0 over
[game+0xc0] answers a tomb level id, the payload word becomes that id minus
0x42 (kFirstTalRashasTomb) and the id is cached at [record data + 0x34]
(SevenTombsQuest's true_tomb, components/rules/quests/act2/seven_tombs.hpp); a zero
answer stores a zero payload word and no cache write. The only caller is the
scroll-read dispatcher FUN_00544840 at 0x5448a2 (item code 'trs '; 'bkd' goes
to FUN_00593cb0 instead, quests-act1.md:348).

## Oracle

The record lookup and the client getter are hooks that log their registers and
answer with values planted per case; scmd_copy_15 is hooked and answers a
random sentinel that becomes the function's EAX (nothing between the copy call
and its RET touches EAX, and the stack-cookie check preserves it). FUN_0061aeb0
and its callee FUN_00642230 run for real, so the id comes out of game.exe's own
pointer chain: a case plants a game block whose +0xc0 points at a dungeon block
whose +0x48 points at an act block carrying the level id at +0x94. The rig
plants a known fill below the stack frame, so the fifteen bytes scmd_copy_15
reads are checked byte for byte: the model computes {0x50, 0xd, payload} itself
and expects the planted fill past them. Afterwards the event list, EAX (the
sentinel), ESP, the saved registers and the cached word are compared; a zero id
must leave the data block's +0x34 at its dirty value.

`--mutation-check` flips one prediction per defect: `rec_index_wrong`,
`line_word_wrong`, `table_wrong`, `subtype_zeroed`, `payload_uses_raw_id`,
`fill_zeros`, `dest_not_forwarded`, `cache_dropped` and
`zero_path_writes_cache`. Each diverges on a fixed case, so each is caught at
the default count and at `--count 1`.

d2d has no port of this sender; the pieces it cites are the true_tomb slot at
data+0x34 and the act join computing it (components/game/world/quests/act2.cpp:51).
The 'trs ' branch of the dispatcher has no counterpart either (commands.cpp
ports the 'bkd' stone order only, components/game/world/commands.cpp:793).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EBX,
    UC_X86_REG_ECX,
    UC_X86_REG_EDI,
    UC_X86_REG_EDX,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x59D6A0            # Q14_SendTombLevelInfo: fastcall ECX/EDX, plain RET, no stack arguments
REC_GET = 0x543640         # quest record by index (plain RET): record 13 is the Seven Tombs'
CLIENT_GET = 0x5531C0      # the client stream of a unit: ret 4 over one pushed word
COPY_15 = 0x53D7E0         # scmd_copy_15: queues the fifteen bytes at EDX onto ECX's stream (plain RET)
LINE_WORD = 0x45F          # the word pushed for CLIENT_GET (its SCmd.cpp line, per objects.cpp:491)
TABLE = 0x6E2068           # the constant that travels in EDX with it
REC_INDEX = 0xD            # what the record lookup takes as its index
FIRST_TOMB = 0x42          # kFirstTalRashasTomb (components/rules/world/level_ids.hpp:80)
GAME_DUNGEON_OFF = 0xC0    # game +0xc0: the pointer FUN_0061aeb0 dereferences
DUNGEON_ACT_OFF = 0x48     # dungeon +0x48 -> act; act +0x94 is the boss tomb (drlg.md:1677)
ACT_TOMB_OFF = 0x94
REC_DATA_OFF = 0x18        # record +0x18: its data block ("data" in quests-act2.md)
DATA_CACHE_OFF = 0x34      # the cached tomb id inside the data (true_tomb)
NULL_PAGE_SIZE = 0x2000    # the record-absent case reads [0 + REC_DATA_OFF] through it
FRAME_FILL_LEN = 20        # the function's locals: SUB ESP,0x14 under its frame pointer
FILL = 0xA5                # what the rig plants below the stack frame
DIRTY = 0xDEADBEEF         # the value a data block's words start at
CALL_LIMIT = 4000


def _u32(v):
    return v & 0xFFFFFFFF


def fill_dirty(machine, block, size=0x60):
    for off in range(0, size, 4):
        machine.w32(block + off, DIRTY)


class Rig:
    """Runs FUN_0059d6a0 on game.exe with the three hooks recording."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.plan_answers = {}
        self.reader = 0             # what EDX carries: an object nothing here reads
        self.null_data = 0          # what [0 + REC_DATA_OFF] points at

    def install(self):
        m = self.machine
        m.mu.mem_map(0, NULL_PAGE_SIZE, 7)   # the record-absent case reads [0 + 0x18]
        self.reader = m.alloc(0x40)
        self.null_data = m.alloc(0x60)
        fill_dirty(m, self.null_data)
        m.w32(0x18, self.null_data)

        def rec(e):
            self.events.append(("rec", e.mu.reg_read(UC_X86_REG_ECX), _u32(e.mu.reg_read(UC_X86_REG_EDX))))
            return self.plan_answers["rec"]

        def cli(e):
            esp = e.mu.reg_read(UC_X86_REG_ESP)
            self.events.append(("cli", e.mu.reg_read(UC_X86_REG_ECX), _u32(e.mu.reg_read(UC_X86_REG_EDX)),
                                _u32(e.r32(esp + 4))))
            return self.plan_answers["dest"]

        def copy(e):
            self.events.append(("copy", e.mu.reg_read(UC_X86_REG_ECX), bytes(m.read(e.mu.reg_read(UC_X86_REG_EDX), 15))))
            return self.plan_answers["sentinel"]

        m.hook(REC_GET, rec, 0)
        m.hook(CLIENT_GET, cli, 1)
        m.hook(COPY_15, copy, 0)

    def plan(self, case):
        """Plant the blocks of one case, its hook answers and the frame fill."""
        m = self.machine
        fill_dirty(m, self.null_data)
        case["_g"] = game = m.alloc(0x100)
        dungeon = act = record = data = dest = 0
        if case["game_d"]:
            dungeon = m.alloc(0x80)
            m.w32(game + GAME_DUNGEON_OFF, dungeon)
            if case["act"]:
                act = m.alloc(0x100)
                m.w32(dungeon + DUNGEON_ACT_OFF, act)
        if act:
            m.w32(act + ACT_TOMB_OFF, _u32(case["level_id"]))
        if case["rec_present"]:
            record = m.alloc(0x100)
            data = m.alloc(0x60)
            fill_dirty(m, data)
            m.w32(record + REC_DATA_OFF, data)
        if not case["dest_zero"]:
            dest = m.alloc(0x40)
        self.plan_answers = {"rec": record, "dest": dest, "sentinel": case["sentinel"]}
        case["_data"] = data or self.null_data
        case["_arg2"] = self.reader
        case["_dest"] = dest
        # the fill under the frame: m.call puts RET_MAGIC at base-4 and nothing
        # writes the twenty local bytes below it before scmd_copy_15 reads them
        m.mu.mem_write(frame_base() - 0x1C, bytes([FILL]) * FRAME_FILL_LEN)

def frame_base():
    """The ESP m.call leaves the function with RET_MAGIC at (minus four)."""
    return emu.STACK + emu.STACK_SIZE - 0x1000


SENTINELS = {"ebx": 0x11223344, "esi": 0x55667788, "edi": 0x99AABBCC}


def resolved_id(case):
    """The tomb level id game.exe's own pointer chain answers for one case."""
    if not case["game_d"] or not case["act"]:
        return 0
    return _u32(case["level_id"])


def expected_events(case, mutation=None):
    rid = resolved_id(case)
    payload = rid & 0xFFFF if mutation == "payload_uses_raw_id" else ((rid - FIRST_TOMB) & 0xFFFF) if rid else 0
    head = b"\x50\x00\x00" if mutation == "subtype_zeroed" else b"\x50\x0d\x00"
    tail = bytes(10) if mutation == "fill_zeros" else bytes([FILL]) * 10
    dest = 0 if case["dest_zero"] else case["_dest"]
    copy_ecx = case["_arg2"] if mutation == "dest_not_forwarded" else dest
    return [
        ("rec", case["_g"], REC_INDEX + 1 if mutation == "rec_index_wrong" else REC_INDEX),
        ("cli", case["_arg2"], TABLE + 4 if mutation == "table_wrong" else TABLE,
         0 if mutation == "line_word_wrong" else LINE_WORD),
        ("copy", copy_ecx, head + payload.to_bytes(2, "little") + tail),
    ]


def expected_cache(case, mutation=None):
    rid = resolved_id(case)
    if mutation == "cache_dropped":
        return DIRTY
    if mutation == "zero_path_writes_cache":
        return rid or 0
    return rid or DIRTY


def fixed_cases():
    return [
        {"game_d": True, "act": True, "level_id": 0x47, "rec_present": True, "dest_zero": False},     # a normal id
        {"game_d": True, "act": True, "level_id": 0x42, "rec_present": True, "dest_zero": False},     # the payload's own edge
        {"game_d": True, "act": True, "level_id": 0x12345, "rec_present": True, "dest_zero": False},  # an id past the word
        {"game_d": True, "act": False, "level_id": 0x47, "rec_present": True, "dest_zero": False},    # no dungeon act
        {"game_d": False, "act": False, "level_id": 0x47, "rec_present": True, "dest_zero": False},   # no dungeon pointer
        {"game_d": True, "act": True, "level_id": 0x47, "rec_present": False, "dest_zero": False},    # record absent
        {"game_d": True, "act": True, "level_id": 0x47, "rec_present": True, "dest_zero": True},      # a null stream
    ]


def random_case(rng):
    kind = rng.random()
    if kind < 0.15:
        case = {"game_d": True, "act": True, "level_id": 0}              # the zero answer's path
    elif kind < 0.60:
        case = {"game_d": True, "act": True, "level_id": rng.randrange(1, 0x300)}   # ordinary act 2 tomb ids
    elif kind < 0.75:
        case = {"game_d": True, "act": True, "level_id": rng.choice((0x41, 0x42, 0x43))}  # the payload's edges
    else:
        case = {"game_d": rng.random() < 0.9, "act": rng.random() < 0.9,
                "level_id": rng.choice((0x10043, 0xFFFFE, 0xFFFFFFFE))}   # ids past the word
    case["rec_present"] = rng.random() < 0.85
    case["dest_zero"] = rng.random() < 0.12
    return case


MUTATIONS = [
    "rec_index_wrong",            # the record lookup takes index 0xe instead of 0xd
    "line_word_wrong",            # the pushed client line is not 0x45f
    "table_wrong",                # CLIENT_GET's EDX constant is off by four
    "subtype_zeroed",             # the packet's second word goes out as zero
    "payload_uses_raw_id",        # the payload keeps the raw id instead of minus 0x42
    "fill_zeros",                 # the ten bytes past the header read as zeros
    "dest_not_forwarded",         # scmd_copy_15 gets EDX's object, not the client getter's answer
    "cache_dropped",              # the id is not cached into the record's data
    "zero_path_writes_cache",     # a zero id still caches itself
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        case["sentinel"] = rng.randrange(0x1000, 0xF0000000)   # what scmd_copy_15's answer must come back as EAX
        want_events = None
        rig.plan(case)                       # plant first: the model reads only planted inputs and constants
        want_events = expected_events(case, mutation)
        want_cache = expected_cache(case, mutation)
        result = run(rig, case)
        events = result["events"]
        if len(events) != len(want_events):
            return f"case {number}: {len(events)} events, expected {len(want_events)}: {events!r} vs {want_events!r}"
        for index, (got, want) in enumerate(zip(events, want_events, strict=True)):
            if got != want:
                same_head = all(g == w for g, w in zip(got[:2], want[:2], strict=True))
                if same_head and len(want) == 3 and isinstance(want[2], bytes):
                    bad = next(i for i in range(15) if got[2][i] != want[2][i])
                    return f"case {number}: copy byte {bad}: got {got[2][bad]:#02x}, expected {want[2][bad]:#02x}"
                return f"case {number}: event {index}: got {got!r}, expected {want!r}"
        for name in ("ebx", "esi", "edi"):
            if result[name] != SENTINELS[name]:
                return f"case {number}: {name} came back {result[name]:#x}, expected {SENTINELS[name]:#x}"
        if result["esp"] != frame_base():
            return f"case {number}: ESP {result['esp']:#x}, expected {frame_base():#x}"
        if result["eax"] != case["sentinel"]:
            return f"case {number}: EAX {result['eax']:#x}, expected the copy's sentinel {case['sentinel']:#x}"
        if result["cache"] != want_cache:
            return (f"case {number}: data +{DATA_CACHE_OFF:#x} holds {result['cache']:#x}, "
                    f"expected {want_cache:#x}")
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the function once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    sent = SENTINELS
    m.call(FUNC, ecx=case["_g"], edx=case["_arg2"], limit=CALL_LIMIT,
           regs={"ebx": sent["ebx"], "esi": sent["esi"], "edi": sent["edi"]})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": _u32(m.mu.reg_read(emu.UC_X86_REG_EAX)),
        "ebx": _u32(m.mu.reg_read(UC_X86_REG_EBX)),
        "esi": _u32(m.mu.reg_read(UC_X86_REG_ESI)),
        "edi": _u32(m.mu.reg_read(UC_X86_REG_EDI)),
        "esp": _u32(m.mu.reg_read(UC_X86_REG_ESP)),
        "cache": m.r32(case["_data"] + DATA_CACHE_OFF),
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