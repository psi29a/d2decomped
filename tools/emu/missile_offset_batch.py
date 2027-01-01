# SPDX-License-Identifier: GPL-3.0-or-later
r"""missile_offset_batch against game.exe (FUN_004d19d0).

    cd tools/emu
    (timeout 300 .venv/bin/python -u missile_offset_batch.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004d19d0

FUN_004d19d0 (missiles.md's routine table, line `FUN_004d19d0`: "runs
fourteen creation attempts ... for type-0x8102 records, assigns the passed
missile id and stores a new seeded value (10-44, LCG result modulo 35 then
+10) on each successful child") takes EDI a unit and one stack word; RET 4.
Its sole caller is FUN_004d6680 at 0x4d66b5 (frame 10 of a related unit).

Flow from the disassembly (0x4d19d0..0x4d1bc7):

- The row table gates on the signed word [DAT_00744304 -> +0xb6c] against
  0x176: above it the table is [[+0xb64] + 0x26598], at or below it NULL -
  and every iteration then reads the sign-extended word at rows + 0x96 from
  address 0x96 itself, a fault on unmapped page zero.
- The owner accessor FUN_004639d0 runs on EDI; a null answer exits with it.
- A 0x5c-byte block is zeroed through the CRT memset FUN_00681ef0 and takes
  0x8102, the owner answer, the unit, 0x176 - then the two getters that run
  for real over the unit's data block (FUN_0064a280 the skill word at +0xa,
  FUN_0064a210 the level word at +0xc, both sign-extended) land at words 11
  and 12.
- Fourteen iterations pair two fixed offset tables ([EBP-0x78] and
  [EBP-0x40], seven positive-negative pairs each): the larger signed one's
  absolute value plus twice the other's absolute value, halved, times the
  row word, over six -
  the block's word 19 carries that quotient (the magic 0x2aaaaaab with a
  sign correction). The missile maker FUN_004cd540 (ECX the block) answers
  a record; null skips the iteration. On a record the passed word is stored
  through missile_set_data_28 FUN_0064a710, the unit's seed pair steps once
  (low times 0x6ac690c5 plus the old high, carry into the new high) and
  (new low modulo 35 + 10) is stored through missile_set_data_2c
  FUN_0064a760.

Every callee except the two getters runs hooked and records its call; the
observables are that event list, the final EAX, ESP and EIP, the seed pair
after the loop and the untouched fixtures. Eleven mutants - the row gate at
0x175, the table base four bytes further, one ring entry changed, the div
magic's low byte, the LCG multiplier's low byte, the mod-35 magic's second
byte, the +10 becoming +11, the loop bound 0x34, the row word read at +0x92
and both null gates inverted - each diverge on a fixed case (the self-check
proves it) and are caught at the default count and at `--count 1`. Checks
game.exe only: d2d has no counterpart of this batch spawner yet.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import pefile

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4D19D0                  # EDI the unit, one stack word, RET 4
STOCK_HEAD = bytes.fromhex("558BEC")   # its first two bytes

OWNER_ACCESSOR = 0x4639D0        # the owner getter; hooked, answers planted
MEMSET = 0x681EF0                # the CRT memset: three words, caller cleans
MAKER = 0x4CD540                 # the missile maker: ECX the block
DATA_28 = 0x64A710               # missile_set_data_28(unit, value), ret 8
DATA_2C = 0x64A760               # missile_set_data_2c(unit, value), ret 8

G_STATE = 0x744304               # the global pointing at the game-state block
GS_BLOCK = 0xC00                 # planted up to its +0xb6c count word
COUNT_OFFSET = 0xB6C             # the signed row-count gate against 0x176
TABLE_OFFSET = 0xB64             # the row table base pointer
ROWS_ADD = 0x26598               # added to that base to reach row zero
ROW_WORD = 0x96                  # the sign-extended word each iteration reads
UNIT_BLOCK = 0x40                # the unit (EDI): type 3, data at +0x14, seeds
DATA_BLOCK = 0x40                # the unit's missile data block
ROWS_BLOCK = 0x200               # the planted row words around +0x92..+0x9a
TYPE_OFFSET = 0x0                # the unit's type word: the getters want 3
DATA_POINTER = 0x14              # unit +0x14, its missile data block
SEED_LO = 0x20                   # the unit's seed pair
SEED_HI = 0x24
SKILL_WORD = 0xA                 # data +0xa, read by FUN_0064a280
LEVEL_WORD = 0xC                 # data +0xc, read by FUN_0064a210

OWNER_PTR = 0x1DEAD1C0           # the owner answer; never dereferenced here
MISSILE_PTR = 0x1DEAD0C0         # the record the maker answers; never dereferenced
SET28_ANSWER = 0x64A710A5        # missile_set_data_28's answer, read back never
SET2C_ANSWER = 0x64A760A5        # ... and this one is the full case's final EAX

BLOCK_FLAG = 0x8102              # block word 0 of every creation attempt
ROW_GATE = 0x176                 # the signed count gate at entry
RING_A = (6, 4, -4, -2, 1, 7, 0, 3, -4, -3, 4, -5, 5, -3)     # [EBP-0x78]
RING_B = (-4, 2, 4, -3, -2, 3, 5, -3, -5, 5, -6, -1, 0, 6)    # [EBP-0x40]
DURATION = 0x38                  # the loop bound: fourteen iterations

GS_MEM = emu.HEAP + 0x10000      # the game-state block
UNIT_MEM = emu.HEAP + 0x20000    # the unit block (EDI)
DATA_MEM = emu.HEAP + 0x30000    # the unit's missile data
ROWS_MEM = emu.HEAP + 0x50000    # row zero's neighbourhood
KEEP = 0xA5A5A5A5                # the preset of the fixtures' other words
MASK = 0xFFFFFFFF
SIGN = 0x80000000
CALL_LIMIT = 20000

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
ENTRY_EBP = BASE - 12            # one stack word: the prologue lands EBP here
BLOCK_MEM = ENTRY_EBP - 0xD4     # the creation block at [EBP-0xd4]
ENTRY_ESP = BASE                 # RET 4 leaves ESP here
FAULT_ROW_EIP = 0x4D1B37         # MOVSX ECX,word ptr [ECX+0x96] with rows NULL


def _u32(value):
    return value & MASK


def _s32(value):
    value &= MASK
    return value - (1 << 32) if value & SIGN else value


def _s16(value):
    value &= 0xFFFF
    return (value - 0x10000 if value & 0x8000 else value) & MASK


# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("row_count_gate_175", 0x4D19E4, 0x76, 0x75),            # the gate wants > 0x175
    ("row_table_base_plus4", 0x4D19FA, 0x98, 0x9C),          # the table base is four bytes further
    ("ring_entry_b1_wants_3", 0x4D1A38, 0x02, 0x03),         # one ring entry changes
    ("div_magic_low_byte", 0x4D1B44, 0xAB, 0xAA),            # the six-divisor's magic low byte
    ("lcg_mult_low_byte", 0x4D1B76, 0xC5, 0xC6),             # the seed multiplier's low byte
    ("draw_magic_second_byte", 0x4D1B8C, 0x41, 0x40),        # the mod-35 magic's second byte
    ("offset_plus_11", 0x4D1BA6, 0x0A, 0x0B),                # the stored value's +10 becomes +11
    ("loop_bound_34", 0x4D1BB6, 0x38, 0x34),                 # thirteen iterations instead of fourteen
    ("row_word_reads_92", 0x4D1B3A, 0x96, 0x92),             # the row word read at +0x92
    ("owner_gate_inverted", 0x4D1AB1, 0x84, 0x85),           # JZ becomes JNZ on the owner answer
    ("record_gate_inverted", 0x4D1B66, 0x74, 0x75),          # and on the maker's record
]


class CaseFailure(Exception):
    pass


def quotient(row_word, ring_a, ring_b):
    """The block word 19 the function computes from one offset pair: the row
    word times (the absolute value of the signed-larger offset plus twice
    the absolute value of the other, halved) over six, through the magic
    multiply and its sign correction."""
    lead = abs(ring_b) if ring_b >= ring_a else abs(ring_a)
    other = abs(ring_a) if ring_b >= ring_a else abs(ring_b)
    half = (lead + 2 * other) >> 1
    product = _s32((row_word * half) & MASK) * 0x2AAAAAAB
    high = product >> 32
    return (high + (1 if high < 0 else 0)) & MASK


def draw(seed_low):
    """The stored value: the new low seed modulo 35 plus ten, through the
    exact magic sequence (MOV/SUB/SHR/ADD/SHR/IMUL/SUB), not Python's %."""
    product = seed_low * 0xD41D41D5
    high = (product >> 32) & MASK
    shifted = ((seed_low - high) & MASK) >> 1
    quotient_word = ((shifted + high) & MASK) >> 5
    remainder = (seed_low - ((quotient_word * 0x23) & MASK)) & MASK
    return (remainder + 10) & MASK


class Rig:
    """Hooks every replaced callee; the two getters run for real over the
    planted unit block. Each hook records its call and its register inputs."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        self.attempt = 0
        if bytes(machine.read(FUNC, len(STOCK_HEAD))) != STOCK_HEAD:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK_HEAD)} "
                             f"head bytes the oracle reads")
        machine.hook(OWNER_ACCESSOR, self._owner, 0)
        machine.hook(MEMSET, self._memset, 0)
        machine.hook(MAKER, self._make, 0)
        machine.hook(DATA_28, self._data_28, 2)
        machine.hook(DATA_2C, self._data_2c, 2)

    def _owner(self, machine):
        """FUN_004639d0: the unit in ECX; the planted owner answer or nothing."""
        self.log.append(("owner_of", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["owner"])

    def _memset(self, machine):
        """FUN_00681ef0: zeroes what the real CRT memset would, then records."""
        target = _u32(machine.arg(0))
        value = _u32(machine.arg(1)) & 0xFF
        count = _u32(machine.arg(2))
        self.log.append(("memset", target, value, count))
        machine.mu.mem_write(target, bytes([value]) * count)
        return 0

    def _make(self, machine):
        """FUN_004cd540: ECX the block and its twenty-three words as the
        function left them, then the planted record or nothing on the case's
        null iterations."""
        ecx = _u32(machine.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(machine.r32(ecx + 4 * index)) for index in range(0x5C // 4))
        self.log.append(("make", ecx, *words))
        answer = 0 if self.cfg["nulls"][self.attempt] else MISSILE_PTR
        self.attempt += 1
        return answer

    def _data_28(self, machine):
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("data_28", *args))
        return SET28_ANSWER

    def _data_2c(self, machine):
        args = [_u32(machine.arg(index)) for index in range(2)]
        self.log.append(("data_2c", *args))
        return SET2C_ANSWER


def expected(cfg):
    """The event list, the final EAX and the seed pair after the loop: a
    transcription of the disassembly. A NULL row table faults at the first
    iteration's word read; nothing past the memset is logged then."""
    log = []
    unit = cfg["unit"]
    log.append(("owner_of", unit))
    owner = _u32(cfg["owner"])
    if owner == 0:
        return {"log": log, "eax": 0, "seeds": (cfg["lo"], cfg["hi"])}
    log.append(("memset", BLOCK_MEM, 0, 0x5C))
    words = [0] * (0x5C // 4)
    words[0] = BLOCK_FLAG
    words[1] = owner
    words[2] = unit
    words[4] = ROW_GATE
    words[11] = _s16(cfg["skill"])             # the real getters read a word and MOVSX it
    words[12] = _s16(cfg["level"])
    rows_valid = _s32(cfg["count"]) > ROW_GATE
    seed_lo, seed_hi = cfg["lo"] & MASK, cfg["hi"] & MASK
    eax = 0
    for index in range(DURATION // 4):
        ring_a, ring_b = RING_A[index], RING_B[index]
        if not rows_valid:
            return {"log": log, "fault": FAULT_ROW_EIP,
                    "seeds": (seed_lo, seed_hi)}
        words[7] = ring_b & MASK
        words[8] = ring_a & MASK
        words[19] = quotient(_s16(cfg["row_word"]), ring_a, ring_b)
        # the row word is a MOVSX read: bit 15 makes it negative here
        log.append(("make", BLOCK_MEM, *words))
        if cfg["nulls"][index]:
            eax = 0
            continue
        eax = SET28_ANSWER
        log.append(("data_28", MISSILE_PTR, _u32(cfg["param"])))
        product = seed_lo * 0x6AC690C5
        total = (product & MASK) + seed_hi
        carry = 1 if total > MASK else 0
        new_low = total & MASK
        seed_lo = new_low
        seed_hi = ((product >> 32) + carry) & MASK
        eax = SET2C_ANSWER
        log.append(("data_2c", MISSILE_PTR, draw(new_low)))
    return {"log": log, "eax": eax, "seeds": (seed_lo, seed_hi)}


def build(machine, over):
    """Plant every fixture and return the config the model replays from.

    The three planted row words are all different, so a mutation that moves
    the table base or the word's displacement reads another one; the unit
    carries type 3 and a data block so both getters run for real."""
    cfg = {"count": 0x200, "owner": OWNER_PTR, "lo": 0x12345678, "hi": 0x9ABCDEF0,
           "skill": 3, "level": 7, "param": 0x5A5AF00D,
           "row_word": 0x19, "nulls": (False,) * 14}
    cfg.update(over)
    machine.mu.mem_write(GS_MEM, KEEP.to_bytes(4, "little") * (GS_BLOCK // 4))
    machine.w32(GS_MEM + TABLE_OFFSET, ROWS_MEM - ROWS_ADD)
    machine.w32(GS_MEM + COUNT_OFFSET, _u32(cfg["count"]))
    machine.w32(G_STATE, GS_MEM)
    machine.mu.mem_write(UNIT_MEM, KEEP.to_bytes(4, "little") * (UNIT_BLOCK // 4))
    machine.w32(UNIT_MEM + TYPE_OFFSET, 3)
    machine.w32(UNIT_MEM + DATA_POINTER, DATA_MEM)
    machine.w32(UNIT_MEM + SEED_LO, cfg["lo"] & MASK)
    machine.w32(UNIT_MEM + SEED_HI, cfg["hi"] & MASK)
    machine.mu.mem_write(DATA_MEM, KEEP.to_bytes(4, "little") * (DATA_BLOCK // 4))
    machine.mu.mem_write(DATA_MEM + SKILL_WORD, (cfg["skill"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(DATA_MEM + LEVEL_WORD, (cfg["level"] & 0xFFFF).to_bytes(2, "little"))
    machine.mu.mem_write(ROWS_MEM, KEEP.to_bytes(4, "little") * (ROWS_BLOCK // 4))
    for offset, word in ((0x92, cfg["row_word"] - 1), (ROW_WORD, cfg["row_word"]),
                         (0x9A, cfg["row_word"] + 1)):
        machine.mu.mem_write(ROWS_MEM + offset, (word & 0xFFFF).to_bytes(2, "little"))
    cfg["unit"] = UNIT_MEM
    return cfg


def verify(machine, rig, cfg):
    """One real call against the model."""
    rig.log.clear()
    rig.cfg = cfg
    rig.attempt = 0
    unit_words_before = [machine.r32(UNIT_MEM + 4 * index)
                         for index in range(UNIT_BLOCK // 4)]
    data_before = machine.read(DATA_MEM, DATA_BLOCK)
    rows_before = machine.read(ROWS_MEM, ROWS_BLOCK)
    gs_before = machine.read(GS_MEM, GS_BLOCK)
    want = expected(cfg)
    fault = None
    eax = None
    try:
        eax = machine.call(FUNC, _u32(cfg["param"]), regs={"edi": UNIT_MEM},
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
    if machine.r32(UNIT_MEM + SEED_LO) != want["seeds"][0] or \
       machine.r32(UNIT_MEM + SEED_HI) != want["seeds"][1]:
        raise CaseFailure(f"the seed pair: got ({machine.r32(UNIT_MEM + SEED_LO):#x}, "
                          f"{machine.r32(UNIT_MEM + SEED_HI):#x}) "
                          f"want {want['seeds'][0]:#x}, {want['seeds'][1]:#x}")
    for index in range(UNIT_BLOCK // 4):
        if 4 * index in (SEED_LO, SEED_HI):
            continue
        if machine.r32(UNIT_MEM + 4 * index) != unit_words_before[index]:
            raise CaseFailure(f"the unit word {4 * index:#x} changed")
    if machine.read(DATA_MEM, DATA_BLOCK) != data_before:
        raise CaseFailure("the data block changed")
    if machine.read(ROWS_MEM, ROWS_BLOCK) != rows_before:
        raise CaseFailure("the row block changed")
    if machine.read(GS_MEM, GS_BLOCK) != gs_before:
        raise CaseFailure("the state block changed")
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


# One case per gate and exit: the full fourteen-child batch, a negative row
# word through the sign correction, one null and every-null record run, the
# null owner, both sides of the signed count gate as faults, the seed pair's
# carry extremes, sign-extended getter words and an extreme passed word.
FIXED = [
    ("full_batch", {}),
    ("negative_row_word", {"row_word": 0xFFFF8000}),
    ("one_null_iteration", {"nulls": (False, False, False, False, False, True,
                                      False, False, False, False, False, False,
                                      False, False)}),
    ("every_record_null", {"nulls": (True,) * 14}),
    ("owner_null_exit", {"owner": 0}),
    ("count_at_gate_faults", {"count": 0x176}),
    ("count_signed_negative_faults", {"count": 0xFFFFFFFE}),
    ("seed_pair_carry_extremes", {"lo": 0xFFFFFFFF, "hi": 0xFFFFFFFF}),
    ("sign_extended_getter_words", {"skill": 0x8000, "level": 0xFFFF}),
    ("extreme_passed_word", {"param": 0xFFFFFFFE}),
]


def random_case(rng):
    """Counts around the gate (both sides), null records sprinkled per
    iteration, seed pairs with carry edges and distinct row words."""
    count = rng.choice([rng.randrange(0, 0x400), 0x175, 0x176, 0x177,
                        0xFFFFFFFE, rng.getrandbits(32)])
    edge = [0, 1, 0x7FFF, 0x8000, 0xFFFF]
    return {
        "count": count,
        "owner": 0 if rng.random() < 0.15 else OWNER_PTR,
        "lo": rng.choice([rng.getrandbits(32), 0xFFFFFFFF, 0, 1]),
        "hi": rng.choice([rng.getrandbits(32), 0xFFFFFFFF, 0, 1]),
        "skill": rng.choice(edge + [rng.getrandbits(16)]),
        "level": rng.choice(edge + [rng.getrandbits(16)]),
        "param": rng.choice([rng.getrandbits(32), 0, 1, 0xFFFFFFFE]),
        "row_word": rng.choice(edge + [rng.getrandbits(16)]),
        "nulls": tuple(rng.random() < 0.25 for _ in range(14)),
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
            raise SystemExit(f"random case {made} failed (seed {args.seed}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} missile_offset_batch")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for entry in FIXED:               # fixed cases first, so --count 1
                if probe(exe, address, broken, entry[1]):   # reaches it
                    caught = True
                    break
            if not caught:      # no fixed case sees it; random probes must
                index = len(FIXED)
                while not caught and index < len(FIXED) + 60:
                    if probe(exe, address, broken,
                             random_case(random.Random(args.seed + 9000 + index))):
                        caught = True
                    index += 1
            if not caught:
                raise SystemExit(f"mutant {name} was not caught")
            print(f"caught FUN_{FUNC:08x}.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()