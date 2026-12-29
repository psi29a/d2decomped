# SPDX-License-Identifier: GPL-3.0-or-later
"""The quest-credit pass over a unit list on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python quest_credit_list.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00595420

FUN_00595420 (`0x595420..0x5954b4`, fastcall ECX the game and EDX a list header, two
stack arguments, `RET 8`) gives quest credit to the units of a list. Its one call
site is `FUN_00595710` at 0x5957ef, the act-1 cellar kill path quests-act1.md:845
and :861 describe as step 3.

## The reading

EDX is a list header whose member count is the word at `+0x80`; ECX is the game
and `[EBP+8]` the quest number, `[EBP+0xc]` a voice id. A count of zero stops the
walk before it starts. Otherwise each member id, read as the word at `[EDX + i*4]`,
goes to `FUN_00552f60(game, 0, id)` as a unit lookup, and a null answer skips that
member. A hit goes through `player_data` (`FUN_006221a0`), whose answer's word at
`+0x10 + 4 * [game+0x6d]` is a flags object; the object's first word is the bit
array.

Both flag accessors take that object, the quest number and a value, and reach the
array through `FUN_00410b30` / `FUN_00410b10`: the index they build is
`quest * 16 + value`, the byte is at `array + (index >> 3)` and the mask is
`1 << (index & 7)`. A quest therefore owns a two-byte slot, and the three calls a
credited member gets are: test bit 0 of the slot (0x595468), set bit 13 of it
(0x595476, `PUSH 0xd`), then set bit 0 of it again (0x59547f, `PUSH 0x0`). A test
answer of exactly 1 skips the member, so the second and third calls only run for a
quest the player does not hold yet. When the voice id is nonzero `FUN_00553380`
then runs on the unit.

## The oracle

The game's own code runs with the five callees hooked: the unit lookup answers a
scripted unit or zero, `player_data` answers a scripted record, the two flag
accessors read and write a scripted bit array through its object, and the voice
helper records its arguments. The rig writes the list header, the flags object and
the record slots into the heap and presets bits of the array, so the walk's own
gating and the order of the calls are the claim. The observable is the ordered hook
log together with the flag bytes after the call.

`--mutation-check` plants defects in the model: `count_gate_dropped`,
`lookup_type_wrong`, `miss_not_skipped`, `test_bit_wrong`,
`already_done_not_skipped`, `set_value_wrong`, `zero_value_dropped`,
`voice_always` and `voice_never`.

d2d has no server component, so this is documented, not ported.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn import UC_HOOK_CODE
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x595420            # the pass itself; fastcall ECX the game, EDX the list, RET 8
UNIT_FIND = 0x552F60       # FUN_00552f60(game, type, id): the unit an id names
PLAYER_DATA = 0x6221A0     # player_data(unit): the unit's record
FLAG_TEST = 0x65C310       # FUN_0065c310(object, quest, value): the bit test
FLAG_SET = 0x65C360        # FUN_0065c360(object, quest, value): the bit set
UNIT_SOUND = 0x553380      # FUN_00553380(unit, id): the unit's voice event

# The caller passes a pointer into the quest data (LEA EDX,[RBX+0x8c] at 0x5957e9), so
# the member ids start at the pointer itself and the count word the walk tests sits
# 0x80 bytes above it.
LIST_COUNT = 0x80          # the member count, a word at +0x80 from the pointer
LIST_IDS = 0x0             # the member ids start at the pointer
SLOT_BITS = 16             # the accessors shift the quest number by 4 (SHL ECX,0x4)
SET_VALUE = 0xD            # the value the first set pushes at 0x595476
ZERO_VALUE = 0x0           # the value the second set pushes at 0x59547f
PAD_ID = 0x5C5C5C5C        # an id word the list holds past the members a case names
GAME_BYTES = 0x80          # the game block the rig writes
DIFFICULTY = 0x6D          # the byte the pass reads off the game at 0x595460
FLAGS_BYTES = 64           # the bit array: two bytes per quest slot, 32 quests
FLAGS_OBJECT = 0x8         # the object whose first word is the bit array
UNIT_BYTES = 0x20          # the unit block the rig writes
RECORD_BYTES = 0x100       # the player_data record: the slot word sits at +0x10+4*diff

CALL_LIMIT = 200_000
SENTINEL = 0x5C


class Fatal(Exception):
    """The run left the budget or faulted at an address the rig never made."""


def u32(v):
    return v & 0xFFFF_FFFF


def member_ids(case):
    """The id words the walk reads: the case's members cut or padded out to the count.

    The walk runs while its index is below the count word, so a count under the number
    of members drops the tail and a count over it reads the pad words the rig leaves."""
    members = list(case["ids"])
    members += [PAD_ID] * (case["count"] - len(members))
    return members[:max(case["count"], 0)]


class Rig:
    """One emulator; the list, the game block and the flag bytes are rebuilt per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.case = {}
        self.units = {}          # member id -> the unit block the rig made for it
        self.records = {}        # unit block -> its player_data record
        self.game = 0            # the game block the pass reads its index byte from
        self.flags = 0           # the bit array
        self.flags_object = 0    # the object the records point at
        # game.exe reads absolute addresses below the image base, so the rig maps the
        # low page too: a null pointer there faults instead of reading a stale word.
        self.machine.mu.mem_map(0, 0x1000)
        # A code hook runs before the instruction, so it sees the registers the call
        # site left; the stub slots run after the callee's ret and only answer.
        self.machine.mu.hook_add(UC_HOOK_CODE, self.on_entry,
                                 begin=0x401000, end=0x6CC000)
        # nstack is how many words the stub pops past the return address. Each call site
        # pushes its arguments and leaves ESP alone, so the callee cleans them: the count
        # is the number of words that call site pushed.
        for addr, nstack in ((UNIT_FIND, 1), (PLAYER_DATA, 0), (FLAG_TEST, 3),
                             (FLAG_SET, 3), (UNIT_SOUND, 1)):
            self.machine.hook(addr, lambda e, n=nstack: self.answer(e, n), nstack)

    # ---- the observation: one record per call, with the arguments it was handed ----

    def on_entry(self, mu, addr, size, _):
        """One record per call, with the arguments the call site handed over.

        The code hook runs before the instruction, so the registers still hold the
        incoming values. This build's Unicorn reports ESP four bytes above the word the
        call just pushed, so the argument words start at [ESP + 4]."""
        if addr not in (UNIT_FIND, PLAYER_DATA, FLAG_TEST, FLAG_SET, UNIT_SOUND):
            return
        m = self.machine
        esp = m.mu.reg_read(UC_X86_REG_ESP)
        word = lambda i: u32(m.r32(esp + 4 * i))
        if addr == UNIT_FIND:
            # the call site pushes the member id at 0x59544a, ECX the game and EDX 0
            self.events.append(("unit_find", u32(mu.reg_read(UC_X86_REG_ECX)),
                                u32(mu.reg_read(UC_X86_REG_EDX)), word(1)))
        elif addr == PLAYER_DATA:
            # the call site pushes the unit at 0x59545a
            self.events.append(("player_data", word(1)))
        elif addr in (FLAG_TEST, FLAG_SET):
            # the call site pushes the flags object, the quest number and a value, so
            # the record keeps (object, quest, value)
            self.events.append((("flag_test" if addr == FLAG_TEST else "flag_set"),
                                word(1), word(2), word(3)))
        else:
            self.events.append(("unit_sound", u32(mu.reg_read(UC_X86_REG_ECX)),
                                u32(mu.reg_read(UC_X86_REG_EDX))))

    def answer(self, e, nstack):
        """The scripted answer of one hooked callee, and the side effect it has."""
        m = self.machine
        last = self.events[-1] if self.events else ()
        if last and last[0] == "unit_find":
            # a member the case lists as a miss answers zero, which is what makes the
            # pass skip it. The rig gives a unit to the members a case names, so a miss
            # has to be scripted per id rather than read from the map.
            if last[3] in self.case.get("miss", ()):
                return 0
            return self.units.get(last[3], 0)
        if last and last[0] == "player_data":
            return self.records.get(last[1], 0)
        if last and last[0] in ("flag_test", "flag_set"):
            # both accessors read the array through the object's first word, then build
            # the index the quest number and the value name (SHL ECX,0x4 / ADD ECX,val)
            # and hand it to FUN_00410b30 / FUN_00410b10, which reach a byte by
            # index >> 3 and a mask by 1 << (index & 7).
            array = u32(m.r32(last[1]))
            index = last[2] * SLOT_BITS + last[3]
            address = array + (index >> 3)
            byte = m.read(address, 1)[0]
            mask = 1 << (index & 7)
            if last[0] == "flag_test":
                return 1 if byte & mask else 0
            m.mu.mem_write(address, bytes([byte | mask]))
            return 0
        return 0

    # ---- materialization and the call ----

    def plan(self, case):
        """Nothing to plan: the rig materializes as it runs."""

    def run_case(self, case):
        """Write the list, the game block and the flag bytes, then call."""
        m = self.machine
        self.case = case
        self.events.clear()
        self.units.clear()
        self.records.clear()
        members = member_ids(case)

        # the pass reads its index byte off the game it is handed, so the rig allocates
        # that block and passes the address it made
        self.game = m.alloc(GAME_BYTES)
        m.mu.mem_write(self.game, bytes([SENTINEL]) * GAME_BYTES)
        m.mu.mem_write(self.game + DIFFICULTY, bytes([case["difficulty"]]))

        list_bytes = LIST_COUNT + 4 * max(len(members), 1) + 4
        self.list = m.alloc(list_bytes)
        m.mu.mem_write(self.list, bytes([SENTINEL]) * list_bytes)
        m.mu.mem_write(self.list + LIST_COUNT, struct.pack("<H", case["count"]))
        for index, ident in enumerate(members):
            m.w32(self.list + LIST_IDS + 4 * index, u32(ident))

        # the accessors reach a bit through a byte index, so the array is filled byte
        # by byte and the model reads it back the same way
        self.flags = m.alloc(FLAGS_BYTES)
        m.mu.mem_write(self.flags, bytes([SENTINEL]) * FLAGS_BYTES)
        self.flags_object = m.alloc(FLAGS_OBJECT)
        m.w32(self.flags_object, self.flags)
        for bit in case.get("preset", ()):
            address = self.flags + (bit >> 3)
            m.mu.mem_write(address, bytes([m.read(address, 1)[0] | (1 << (bit & 7))]))

        for ident in case["ids"]:
            unit = m.alloc(UNIT_BYTES)
            m.mu.mem_write(unit, bytes([SENTINEL]) * UNIT_BYTES)
            record = m.alloc(RECORD_BYTES)
            m.mu.mem_write(record, bytes([SENTINEL]) * RECORD_BYTES)
            m.w32(record + 0x10 + 4 * case["difficulty"], self.flags_object)
            # the accessors take the object's first word as the array, so the rig points
            # it at the array it wrote
            m.w32(self.flags_object, self.flags)
            self.units[ident] = unit
            self.records[unit] = record

        try:
            m.call(FUNC, case["quest"], case["voice"], ecx=self.game, edx=self.list,
                   limit=CALL_LIMIT)
        except RuntimeError as error:
            raise Fatal(str(error)) from None
        if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise Fatal(f"FUN_{FUNC:08x} did not return within the budget")

        return tuple(self.events), m.read(self.flags, FLAGS_BYTES)


def fixed_cases():
    """The boundary cases; each one is a case a mutant has to survive on its own."""
    base = {"quest": 5, "voice": 0x25, "difficulty": 2,
            "count": 1, "ids": [], "miss": (), "preset": (), "seed": 0}

    def case_of(**kw):
        return {**base, **kw}

    slot = 5 * SLOT_BITS      # the two-byte slot quest 5 owns in the flag array
    return [
        # an empty list: the count stops the walk before it starts
        case_of(ids=[], count=0, seed=1),
        # one member, its slot clear: the slot is set and the voice runs
        case_of(ids=[0x11], seed=2),
        # one member whose slot already holds: nothing runs for it
        case_of(ids=[0x11], preset=(slot,), seed=3),
        # a member the unit lookup misses
        case_of(ids=[0x22], miss=(0x22,), seed=4),
        # a zero voice id: the credit runs and the voice does not
        case_of(ids=[0x11], voice=0, seed=5),
        # three members: a lookup miss and two already credited (the slot is preset)
        case_of(ids=[0x11, 0x22, 0x33], count=3, miss=(0x22,), preset=(slot,), seed=6),
        # a zero count with a member present: the walk still stops
        case_of(ids=[0x11], count=0, seed=7),
        # bit 1 of the slot set and bit 0 clear: the pass tests bit 0 and credits
        case_of(ids=[0x11], preset=(slot + 1,), seed=8),
    ]


def random_case(rng):
    """Any list with any mix of hits, misses and slots already set."""
    ids = [rng.randrange(1, 1 << 16) for _ in range(rng.randrange(0, 4))]
    count = rng.choice((len(ids), len(ids), len(ids), max(len(ids) - 1, 0),
                        len(ids) + rng.randrange(1, 3)))
    slot = rng.randrange(0, 32) * SLOT_BITS
    return {"quest": rng.randrange(0, 32),
            "voice": rng.choice((0, 0x25, rng.randrange(1, 0x40))),
            "difficulty": rng.randrange(0, 4),
            "count": count,
            "ids": ids,
            "miss": tuple(i for i in ids if rng.random() < 0.3),
            "preset": tuple(b for b in (slot, slot + 1, slot + SET_VALUE, 1)
                            if rng.random() < 0.3),
            "seed": rng.randrange(1 << 20)}


MUTATIONS = [
    "count_gate_dropped",        # the count no longer stops the walk
    "lookup_type_wrong",         # the unit lookup is handed a type other than 0
    "miss_not_skipped",          # a member the lookup misses still gets credit
    "test_bit_wrong",            # the test reads bit 1 of the slot instead of bit 0
    "already_done_not_skipped",  # a member whose slot holds is credited again
    "set_value_wrong",           # the first set pushes 0xc instead of 0xd
    "zero_value_dropped",        # the second set no longer runs
    "voice_always",              # the voice runs whatever the voice id is
    "voice_never",               # the voice never runs
]


def model(rig, case, mutation=None):
    """What the real function leaves behind, read off the disassembly."""
    miss = set(case.get("miss", ()))
    events = []

    # the rig fills the flag array with the sentinel byte and writes each preset bit
    # through the same accessor the real run uses, so the model starts from those bytes
    flags = bytearray([SENTINEL]) * FLAGS_BYTES
    for bit in case.get("preset", ()):
        flags[bit >> 3] |= 1 << (bit & 7)

    members = (list(case["ids"]) if mutation == "count_gate_dropped"
               else member_ids(case))

    for ident in members:
        kind = 1 if mutation == "lookup_type_wrong" else 0
        events.append(("unit_find", rig.game, kind, ident))
        unit = 0 if ident in miss and mutation != "miss_not_skipped" \
            else rig.units.get(ident, 0)
        if unit == 0:
            continue
        events.append(("player_data", unit))
        # the test reads bit 0 of the quest's slot; the mutant reads bit 1
        test = case["quest"] * SLOT_BITS + (1 if mutation == "test_bit_wrong" else 0)
        events.append(("flag_test", rig.flags_object, case["quest"], ZERO_VALUE))
        if (flags[test >> 3] >> (test & 7)) & 1 == 1 \
                and mutation != "already_done_not_skipped":
            continue
        value = 0xC if mutation == "set_value_wrong" else SET_VALUE
        events.append(("flag_set", rig.flags_object, case["quest"], value))
        index = case["quest"] * SLOT_BITS + value
        flags[index >> 3] |= 1 << (index & 7)
        if mutation != "zero_value_dropped":
            events.append(("flag_set", rig.flags_object, case["quest"], ZERO_VALUE))
            index = case["quest"] * SLOT_BITS + ZERO_VALUE
            flags[index >> 3] |= 1 << (index & 7)
        if (case["voice"] != 0 or mutation == "voice_always") and mutation != "voice_never":
            events.append(("unit_sound", unit, case["voice"]))

    return tuple(events), bytes(flags)


def check(want, got, number):
    """One difference between the model and what game.exe left behind."""
    for name, expected, observed in zip(("calls", "flags"), want, got, strict=True):
        if expected != observed:
            for index in range(min(len(expected), len(observed))):
                if expected[index] != observed[index]:
                    return (f"case {number} {name} {index} {observed[index]!r} "
                            f"!= expected {expected[index]!r}")
            return f"case {number} {name} {len(observed)} != expected {len(expected)}: {observed!r}"
    return None


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        case = {**fixed[number]} if number < len(fixed) else random_case(rng)
        case.setdefault("seed", number)
        got = rig.run_case(case)
        want = model(rig, case, mutation)
        difference = check(want, got, number)
        if difference:
            return f"case {number} seed={case['seed']}: {difference}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path,
                        help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24,
                        help="total cases, the fixed ones included")
    parser.add_argument("--mutation-check", action="store_true",
                        help="plant one defect per run and require the cases to catch it")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not the 1.14d game.exe this oracle was read from\n"
                         f"  sha256 {GAME_SHA256}")

    rig = Rig(str(exe))
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(fixed_cases()))} calls of FUN_{FUNC:08x} quest_credit_list")

    if args.mutation_check:
        for mutation in MUTATIONS:
            found = compare(rig, args.seed, args.count, mutation)
            if found is None:
                raise SystemExit(f"FAIL {mutation} survived every case")
            print(f"caught {mutation}: {found}")
        print("mutants ok")


if __name__ == "__main__":
    main()