# SPDX-License-Identifier: GPL-3.0-or-later
r"""adjacent_cell_missile_spawn against game.exe (FUN_004d2190).

    cd tools/emu
    (timeout 300 .venv/bin/python -u adjacent_cell_missile_spawn.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004d2190

FUN_004d2190 (missiles.md's routine table, line `FUN_004d2190`: "creates a
type-3 missile at one of four adjacent cells, choosing its row id from
0x25f-0x263 (the default is 0x25f) and setting a random height modulo 0x7d;
it writes the source path coordinates into the created missile's data
fields") takes EAX a source unit and one stack word; RET 4. Its only callers
are FUN_004d7710 at 0x4d7736 and 0x4d773e (do 62, twice per frame).

Flow from the disassembly (0x4d2190..0x4d23e2):

- The source's seed pair (+0x20/+0x24) steps three times through the LCG
  (low times 0x6ac690c5 plus the old high, carry into the new high). Step
  one's new low becomes a height: modulo 125 through the magic
  0x10624dd3 >> 3 times 0x7d. Step two's new low, masked with 3, picks a
  direction from the tables [1, 0, -1, 0] and [0, 1, 0, -1] at
  [EBP-0x24]/[EBP-0x34].
- The source's type word (+0) picks the coordinate reads: types 2, 4 and 5
  read the dwords +0xc/+0x10 of its data pointer (+0x2c) directly - a null
  pointer there faults at 0x4d2231 - every other type goes through the
  MOVZX word readers FUN_006488c0 (+2) and FUN_00648900 (+6), which run for
  real, or zero when the pointer is null. The source's x/y plus the picked
  direction offsets become the block's words 5 and 6; words 7 and 8 take
  the raw direction offsets (y, then minus x).
- Step three's new low modulo 30 (magic 0x88888889 >> 4) chooses the row id
  through the table at 0x4d23e8: 0-3 give 0x260+r, anything else the
  default 0x25f.
- A 0x5c-byte block is zeroed through the CRT memset FUN_00681ef0 and takes
  type 3, the passed word at word 1, the row id, the two positions and the
  two direction offsets - then the getters that run for real over the unit's
  data block (FUN_0064a280 the skill word at +0xa, FUN_0064a210 the level
  word at +0xc, both sign-extended, and only for a type-3 source) land at
  words 11 and 12. The maker FUN_004cd540 (ECX the block) answers a record;
  null returns with EAX 0.
- A record gets missile_set_flight-ish FUN_004da1d0(record, 0, 0, height),
  then the source coordinates are written to it again through missile_set_data_28
  FUN_0064a710 and missile_set_data_2c FUN_0064a760 with the same type
  dispatch; EAX answers the last setter.

Everything but the four readers runs hooked and records its call; the
observables are that event list, the final EAX, ESP and EIP, the seed pair
after the three steps and the untouched fixtures. Nine mutants - the LCG
multiplier's low byte, the height magic's low byte, the modulo 125 multiplier
0x7d, the direction mask widened to 0xf, the row magic's low byte, the
default row id 0x25f becoming 0x25e, the last jump-table entry retargeted at
one of its two neighbours, the post-maker coordinate read taken from +0x10
and the child x store overlapping the y slot - each diverge on a fixed case
(the self-check proves it) and are caught at the default count and at
`--count 1`. Checks game.exe only: d2d models this as nihlathak_torn's
pieces (components/game/client_shows.cpp).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import pefile

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
SIGN = 1 << 31
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4D2190
STOCK_HEAD = b"\x55\x8b\xec"
MEMSET = 0x681EF0                 # the CRT's, hooked and zero-filled here
MAKER = 0x4CD540                  # answers a record or nothing
FLIGHT = 0x4DA1D0                 # (record, 0, 0, height), cleans 0x10
SET_A = 0x64A710                  # missile_set_data_28, RET 8
SET_B = 0x64A760                  # missile_set_data_2c, RET 8

# the source unit's layout: its own type word gates both dispatches and the
# skill/level getters; +0x14 is the data block they read; +0x2c a second
# object whose words +2/+6 (MOVZX) or dwords +0xc/+0x10 carry the coordinates
SRC_BLOCK = 0x40
TYPE_WORD = 0x0
DATA_POINTER = 0x14
SEED_LO = 0x20
SEED_HI = 0x24
COORD_POINTER = 0x2C
CO_BLOCK = 0x40
WORD_X = 0x2                      # FUN_006488c0's MOVZX read
WORD_Y = 0x6                      # FUN_00648900's
DWORD_X = 0xC                     # the type 2/4/5 direct reads
DWORD_Y = 0x10

SKILL_WORD = 0xA                  # the data block's, via FUN_0064a280
LEVEL_WORD = 0xC                  # and FUN_0064a210; both MOVSX
DURATION_BLOCK = 0x5C             # the child record's size

OFF_X = (1, 0, -1, 0)             # the direction tables at [EBP-0x24]/-0x34
OFF_Y = (0, 1, 0, -1)

ROW_TABLE = 0x4D23E8              # four entries: the blocks storing 0x260+r
FAULT_DIRECT_EIP = 0x4D2231       # a null coordinate object on types 2/4/5

KEEP = 0xA5A5A5A5                 # the preset of the fixtures' other words
CALL_LIMIT = 20000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
ENTRY_EBP = BASE - 12                        # after PUSH EBP; MOV EBP,ESP
BLOCK_MEM = ENTRY_EBP - 0x90                 # the child record in this frame
ENTRY_ESP = BASE

SRC_MEM = emu.HEAP + 0x10000
CO_MEM = emu.HEAP + 0x20000
DATA_MEM = emu.HEAP + 0x30000
CHILD_PTR = 0x1DEAD0C0
SET_A_ANSWER = 0x64A710A5
SET_B_ANSWER = 0x64A760A5
FLIGHT_ANSWER = 0x1111111

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("lcg_mult_low_byte", 0x4D21B5, 0xC5, 0xC4),             # the seed step's multiplier
    ("height_magic_low_byte", 0x4D21CD, 0xD3, 0xD2),         # modulo 125's magic
    ("height_mod_mul_7e", 0x4D21D8, 0x7D, 0x7E),             # the quotient times 0x7d
    ("way_mask_wide", 0x4D21F7, 0x03, 0x0F),                 # the direction index widened
    ("row_magic_low_byte", 0x4D229B, 0x89, 0x88),            # modulo 30's magic
    ("default_row_25e", 0x4D22E5, 0x5F, 0x5E),               # the row id off by one down
    ("row_case_three_reads_two", 0x4D23F4, 0xD9, 0xD0),      # the last table entry's target
    ("post_maker_reads_plus_10", 0x4D2387, 0x0C, 0x10),      # the setter value from +0x10
    ("child_x_slot_overlaps_y", 0x4D231B, 0x84, 0x88),       # word 5's store lands on word 6
]


def _u32(value):
    return value & MASK


def _s32(value):
    value &= MASK
    return value - (1 << 32) if value & SIGN else value


def _s16(value):
    value &= 0xFFFF
    return (value - 0x10000 if value & 0x8000 else value) & MASK


def seed_step(low, high):
    """One LCG step: the new pair after low times the multiplier plus the old
    high, the carry added into the new high."""
    product = low * 0x6AC690C5
    total = (product & MASK) + (high & MASK)
    return total & MASK, ((product >> 32) + (1 if total > MASK else 0)) & MASK


def height_of(value):
    """The height: the new low modulo 125 through the exact magic sequence
    (MUL / SHR 3 / IMUL 0x7d / SUB), not Python's %."""
    quotient = ((value * 0x10624DD3) >> 32) >> 3
    return (value - quotient * 0x7D) & MASK


def residue(value):
    """The new low modulo 30 through the exact sequence (MUL / SHR 4, then
    q*16-q doubled and subtracted), not Python's %."""
    quotient = ((value * 0x88888889) >> 32) >> 4
    folded = ((quotient << 4) & MASK) - quotient
    return (value - (folded + folded)) & MASK


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """Hooks every replaced callee; the four readers run for real over the
    planted fixtures. Each hook records its call and its register inputs."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        machine.hook(MEMSET, self._memset, 0)
        machine.hook(MAKER, self._make, 0)
        machine.hook(FLIGHT, self._flight, 4)
        machine.hook(SET_A, self._set_a, 2)
        machine.hook(SET_B, self._set_b, 2)
        if bytes(machine.read(FUNC, len(STOCK_HEAD))) != STOCK_HEAD:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK_HEAD)} "
                             f"head bytes the oracle reads")

    def _memset(self, machine):
        """FUN_00681ef0: zeroes what the real CRT memset would, then records."""
        target = _u32(machine.arg(0))
        value = _u32(machine.arg(1)) & 0xFF
        count = _u32(machine.arg(2))
        machine.mu.mem_write(target, bytes([value]) * count)
        self.log.append(("memset", target, value, count))
        return 0

    def _make(self, machine):
        """FUN_004cd540: ECX the block and its twenty-three words as the
        function left them, then the planted record or nothing."""
        ecx = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(machine.r32(ecx + 4 * index)) for index in range(DURATION_BLOCK // 4))
        self.log.append(("make", ecx, *words))
        return 0 if self.cfg["child_null"] else CHILD_PTR

    def _flight(self, machine):
        """FUN_004da1d0: the record and its three words (0, 0, height)."""
        args = [_u32(machine.arg(index)) for index in range(4)]
        self.log.append(("flight", *args))
        return FLIGHT_ANSWER

    def _set_a(self, machine):
        """FUN_0064a710: the record and the source x value."""
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("set_a", *args))
        return SET_A_ANSWER

    def _set_b(self, machine):
        """FUN_0064a760: the record and the source y value."""
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("set_b", *args))
        return SET_B_ANSWER


def expected(cfg):
    """The event list, the final EAX and the seed pair after three LCG steps:
    a transcription of the disassembly. A null coordinate object on types 2,
    4 or 5 faults at the first direct dword read, before anything logs."""
    log = []
    low, high = cfg["lo"] & MASK, cfg["hi"] & MASK
    low, high = seed_step(low, high)
    height = height_of(low)
    low, high = seed_step(low, high)
    way = low & 3
    direct = cfg["src_type"] in (2, 4, 5)
    if direct and cfg["coord_null"]:
        return {"log": log, "fault": FAULT_DIRECT_EIP, "seeds": (low, high)}

    if direct:
        x_source = _READER[0](CO_MEM + DWORD_X, 4)
        y_source = _READER[0](CO_MEM + DWORD_Y, 4)
    elif cfg["coord_null"]:
        x_source = y_source = 0
    else:
        x_source = _READER[0](CO_MEM + WORD_X, 2)
        y_source = _READER[0](CO_MEM + WORD_Y, 2)
    pos_x = (x_source + OFF_X[way]) & MASK
    pos_y = (y_source + OFF_Y[way]) & MASK
    low, high = seed_step(low, high)
    rem = residue(low)
    row_id = 0x260 + rem if rem <= 3 else 0x25F

    log.append(("memset", BLOCK_MEM, 0, DURATION_BLOCK))
    skill_data_ok = cfg["src_type"] == 3 and not cfg["data_null"]
    words = [0] * (DURATION_BLOCK // 4)
    words[0] = 3                                  # the child's type
    words[1] = _u32(cfg["arg"])                  # the passed word
    words[4] = row_id
    words[5] = pos_x
    words[6] = pos_y
    words[7] = OFF_Y[way] & MASK
    words[8] = (-OFF_X[way]) & MASK
    if skill_data_ok:                            # the real getters sign-extend
        words[11] = _s16(cfg["skill"])
        words[12] = _s16(cfg["level"])
    log.append(("make", BLOCK_MEM, *words))

    if cfg["child_null"]:
        return {"log": log, "eax": 0, "seeds": (low, high)}

    log.append(("flight", CHILD_PTR, 0, 0, height))
    log.append(("set_a", CHILD_PTR, x_source))
    log.append(("set_b", CHILD_PTR, y_source))
    return {"log": log, "eax": SET_B_ANSWER, "seeds": (low, high)}


def _read_bytes(machine, address, count):
    """The planted bytes at an address as one little-endian integer."""
    data = machine.read(address, count)
    return int.from_bytes(data, "little")


_READER = [None]        # the active machine's reader, set by build()


def build(machine, over):
    """Plant every fixture and return the config the model replays from. The
    coordinate object carries four distinct values so a read at the wrong
    offset shows; the source is type 3 by default so both real getters run."""
    cfg = {"src_type": 3, "lo": 0x12345678, "hi": 0x9ABCDEF0,
           "skill": 5, "level": 9, "arg": 0x1B6,
           "coord_null": False, "data_null": False, "child_null": False}
    cfg.update(over)
    machine.mu.mem_write(SRC_MEM, KEEP.to_bytes(4, "little") * (SRC_BLOCK // 4))
    machine.w32(SRC_MEM + TYPE_WORD, cfg["src_type"])
    machine.w32(SRC_MEM + DATA_POINTER, 0 if cfg["data_null"] else DATA_MEM)
    machine.w32(SRC_MEM + SEED_LO, cfg["lo"] & MASK)
    machine.w32(SRC_MEM + SEED_HI, cfg["hi"] & MASK)
    machine.w32(SRC_MEM + COORD_POINTER, 0 if cfg["coord_null"] else CO_MEM)
    machine.mu.mem_write(DATA_MEM, KEEP.to_bytes(4, "little") * (SRC_BLOCK // 4))
    machine.mu.mem_write(DATA_MEM + SKILL_WORD, (cfg["skill"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(DATA_MEM + LEVEL_WORD, (cfg["level"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(CO_MEM, KEEP.to_bytes(4, "little") * (CO_BLOCK // 4))
    for offset, value in ((WORD_X, 0x1111), (WORD_Y, 0x2222),
                          (DWORD_X, 0x33330001), (DWORD_Y, 0x44440002)):
        machine.mu.mem_write(CO_MEM + offset, value.to_bytes(4, "little"))
    _READER[0] = lambda address, count: _read_bytes(machine, address, count)
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    rig.cfg = cfg
    src_words_before = [machine.r32(SRC_MEM + 4 * index)
                        for index in range(SRC_BLOCK // 4)]
    co_before = machine.read(CO_MEM, CO_BLOCK)
    data_before = machine.read(DATA_MEM, SRC_BLOCK)
    want = expected(cfg)
    fault = None
    eax = None
    try:
        eax = machine.call(FUNC, _u32(cfg["arg"]), regs={"eax": SRC_MEM},
                           limit=CALL_LIMIT)
    except RuntimeError as err:
        fault = str(err)
        if "fault" not in want:
            raise CaseFailure(f"the run faulted ({fault}) but the model returns") from None
        if f"{want['fault']:08x}" not in fault:
            raise CaseFailure(f"the run faulted at the wrong place ({fault}), "
                              f"want eip {want['fault']:08x}") from None
    else:
        if "fault" in want:
            raise CaseFailure(f"the model faults at {want['fault']:08x} but the run returns")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at "
                              f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != ENTRY_ESP:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                              f"want {ENTRY_ESP:#x}")
        if _u32(eax) != want["eax"]:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    seeds = (machine.r32(SRC_MEM + SEED_LO), machine.r32(SRC_MEM + SEED_HI))
    if seeds != want["seeds"]:
        raise CaseFailure(f"the seed pair: got ({seeds[0]:#x}, {seeds[1]:#x}) "
                          f"want ({want['seeds'][0]:#x}, {want['seeds'][1]:#x})")
    for index in range(SRC_BLOCK // 4):
        if 4 * index in (SEED_LO, SEED_HI):
            continue
        if machine.r32(SRC_MEM + 4 * index) != src_words_before[index]:
            raise CaseFailure(f"the source word {4 * index:#x} changed")
    if machine.read(CO_MEM, CO_BLOCK) != co_before:
        raise CaseFailure("the coordinate block changed")
    if machine.read(DATA_MEM, SRC_BLOCK) != data_before:
        raise CaseFailure("the data block changed")
    return cfg


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:08x} — the mutation table is stale")


# One case per gate and exit: the full run, each row-id table entry through a
# seed that lands on it, direct coordinate types, both null pointers (the
# faulting one included), the child-null exit, the sign-extended getter words
# and the seeds' carry extremes.
FIXED = [
    ("full_batch", {}),
    ("row_case_zero", {"lo": 0x3E}),
    ("row_case_one", {"lo": 0xE}),
    ("row_case_two", {"lo": 0x3}),
    ("row_case_three", {"lo": 0x52}),
    ("direct_coord_reader", {"src_type": 4}),
    ("coord_object_null", {"coord_null": True}),
    ("direct_coord_faults", {"src_type": 2, "coord_null": True}),
    ("child_null_exit", {"child_null": True}),
    ("height_magic_case", {"lo": 0x3AF27F80}),
    ("row_magic_case", {"lo": 0x366C5ACD}),
    ("sign_extended_getter_words", {"skill": 0x8000, "level": 0xFFFF}),
    ("seed_pair_carry_extremes", {"lo": 0xFFFFFFFF, "hi": 0xFFFFFFFF}),
]


def random_case(rng):
    """Types on both sides of the dispatch and 3 for the real getters, seed
    pairs with carry edges, both pointers nullable and null children often
    enough to exercise the exit."""
    edge = [0, 1, 0x7FFF, 0x8000, 0xFFFF]
    return {
        "src_type": rng.choice([3, 2, 4, 5, 0, 1, 6, rng.randrange(0, 8)]),
        "lo": rng.choice([rng.getrandbits(32), 0xFFFFFFFF, 0, 1]),
        "hi": rng.choice([rng.getrandbits(32), 0xFFFFFFFF, 0, 1]),
        "skill": rng.choice(edge + [rng.getrandbits(16)]),
        "level": rng.choice(edge + [rng.getrandbits(16)]),
        "arg": rng.choice([rng.getrandbits(32), 0, 1]),
        "coord_null": rng.random() < 0.2,
        "data_null": rng.random() < 0.2,
        "child_null": rng.random() < 0.15,
    }


def probe(exe, address, broken, over):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. Its emulators die on return, so only ever two are alive."""
    mutant = emu.Emu(str(exe))
    mrig = Rig(mutant)
    mutant.mu.mem_write(address, bytes([broken]))
    cfg = build(mutant, over)
    try:
        verify(mutant, mrig, cfg)
        return False
    except CaseFailure:
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    for name, over in FIXED:
        cfg = build(machine, over)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        cfg = build(machine, random_case(rng))
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} adjacent_cell_missile_spawn")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:                    # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:       # no fixed case sees it; random probes must
                index = len(FIXED)
                while not caught and index < len(FIXED) + 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + 9000 + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} at {address:08x} survived every case")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()