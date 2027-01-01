# SPDX-License-Identifier: GPL-3.0-or-later
"""missile_spawn_toward_target — game.exe 1.14d, FUN_004d1fa0 (496 bytes).

    cd tools/emu && .venv/bin/python missile_spawn_toward_target.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d1fa0

The launch toward a resolved target point (missiles.md:1889): EAX the unit,
ECX an object whose first word must be 1 for the coordinate resolver, and
one stack word the Missiles.txt row id; RET 4. The sole caller FUN_004d7690
(XrefsTo, 0x4d76e1) picks that id from its own seed step: 0x1a6 or 0x1a0.

Reading (Disasm 0x4d1fa0 0x4d218e, DecompileAt of the callees, 2026-12-28):

- FUN_0063ee10 (RET 0xc) resolves ECX into two coordinate words written to
  [EBP-4] and [EBP-8]; both zero is an assert at line 0x1850 through the
  trio (0x408090 site, 0x408a60 with DAT_006cc837, exit -1).
- A 0x5c scratch at [EBP-0x74] is zeroed for real (FUN_00681ef0); the block
  gets 1 at +0, the ECX object at +4 and the row id at +0x10. The skill and
  level words run for real through FUN_0064a280 / FUN_0064a210 (the type-3
  getters: a MOVSX short of unit+0x14's +0xa / +0xc, else 0) into +0x2c/+0x30.
- Type dispatch, signed: types 2, 4 and 5 read the dword base at
  [unit+0x2c]+0xc / +0x10 with no null check — a null object faults on that
  read; every other type takes the words at [unit+0x2c]+2 / +6 through the
  path getters (FUN_006488c0 / FUN_00648900, MOVZX, run for real) when that
  object is non-null, else zeros.
- The seed pair at unit+0x20/+0x24 steps twice, once per axis: new = old +
  lo * 0x6ac690c5 (the low add with the carry into a new high, both words
  stored back), then the offset is (new_lo mod 20) - 10 plus that base — the
  magic 0xcccccccd with >>4, x5 and two doublings is exact for every uint32 —
  written to block +0x14 / +0x18.
- FUN_004cd540 (the maker, ECX the block) answers the record; a null one
  skips straight to the epilogue with EAX 0 and no row check.
- The row id bounds-checks against [[0x744304]+0xb6c] and indexes
  [[0x744304]+0xb64] at stride 0x1a4 (the Missiles.txt table of
  missile_light_roll); out of range leaves EAX 0 and the check reads the word
  at address 0x96 itself, which faults. A row whose +0x96 word is not 0x19
  asserts at line 0x1861 (the same trio).
- The two coordinates are scaled -25 (IMUL imm8) and recombined by two
  FUN_00643260 pairs ({a,b} -> a=(a-b)*16, b=(b+a)*8, run for real): the
  position set_pos(record, (negX-negZ)*16, (negX+negZ)*8, 400) and the
  velocity set_vel(record, (X-Z)*16, (Z+X)*8, -16, 1), where negV is -25*V;
  then FUN_004da350 (RET 4) steps the motion and its answer is the
  function's EAX.

The oracle plants a unit block (type word, +0x14 getter object, +0x2c path
object, seed pair) and a patterned Missiles.txt table behind [0x744304],
hooks the abort trio, the resolver, the maker and the three motion setters —
each recorder pops its own args (RET 0xc / plain / RET 0x10 / RET 0x14 /
RET 4) — runs the function for real through the zero fill, both getters,
both path getters and both vector transforms, and claims the ordered call
log with the maker's full 23-word block, EAX, the stepped seed words, the
block's final state and the untouched fixtures. A null-subject direct read
(eip 0x4d2042) and the out-of-range row (eip 0x4d2112 reading address 0x96)
fault in the emulator as they would in the game, and the fault is an
observable like any other.

`--mutation-check` bends one byte of the function per defect on a fresh
emulator, walking the fixed list first so `--count 1` reaches it.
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
FUNC = 0x4D1FA0
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STOCK_HEAD = bytes.fromhex("558bec83ec7453")   # PUSH EBP; MOV EBP,ESP; SUB ESP,0x74; PUSH EBX

ADDRESS_CALL = 0x408090       # the assert line recorder: the pushed line in, a site out
REPORT = 0x408A60             # (text, site), then the exit
TEXT = 0x6CC837               # DAT_006cc837
FATAL_EXIT = 0x681E09         # exit(-1)
RESOLVE = 0x63EE10            # the coordinate resolver, RET 0xc
MAKE = 0x4CD540               # the missile maker, ECX the block, plain RET
SET_POS = 0x4DA1D0            # motion_set_pos, RET 0x10
SET_VEL = 0x4DA200            # motion_set_vel, RET 0x14
MOTION_STEP = 0x4DA350        # the motion step, RET 4

LINE_COORDS_ZERO = 0x1850     # both resolved coordinates zero
LINE_ROW_WORD = 0x1861        # the row's +0x96 word is not 0x19
ROW_WORD_WANTED = 0x19
ROW_STRIDE = 0x1A4
HEIGHT = 0x190                # the position z the launch sets
EXIT_CODE = MASK              # exit(-1)

LEVELS_TABLE_GLOBAL = 0x744304    # the Missiles.txt table base global (missile_light_roll reads it too)
BLOCK_COUNT_OFF = 0xB6C           # the row count word in that block
BLOCK_TABLE_OFF = 0xB64           # and the row table pointer

UNIT_MEM = emu.HEAP + 0x10000     # the unit block (0x40 bytes planted per case)
GETTER_MEM = emu.HEAP + 0x20000   # unit+0x14: the type-3 getter object
PATH_MEM = emu.HEAP + 0x30000     # unit+0x2c: the path / direct-base object
DIR_MEM = emu.HEAP + 0x40000      # the ECX object handed to the resolver
ROW_TABLE = emu.HEAP + 0x50000    # the planted Missiles.txt rows
ROWS_MAX = 8
LEVEL_BLOCK = emu.HEAP + 0x60000  # the block behind [0x744304] (0xB74 bytes)
MISSILE_MEM = emu.HEAP + 0x70000  # the record the maker answers

UNIT_TYPE = 0
UNIT_GETTER = 0x14               # the getter object pointer the type-3 getters read
UNIT_PATH = 0x2C                 # the path / direct-base object
UNIT_LO = 0x20                   # the seed pair's low word
UNIT_HI = 0x24                   # and its high word

BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
SPEC = BASE - 0x80                           # [EBP-0x74]: EBP is BASE-12 after the prologue
SPEC_WORDS = 0x5C // 4

FAULT_NULL_SUB_EIP = 0x4D2042       # MOV EBX,[ECX+0xc] with ECX null
FAULT_ROW_EIP = 0x4D2112            # CMP word ptr [EAX+0x96],0x19 with EAX 0

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes before it is applied to a fresh emulator.
MUTATIONS = [
    ("lcg_mult_wrong", 0x4D2049, 0xC5, 0xC6),               # the first seed step's multiplier low byte
    ("mod_magic_wrong", 0x4D205E, 0xCD, 0xCC),              # the mod-20 magic constant's low byte
    ("x_off_by_one", 0x4D2076, 0xF6, 0xF5),                 # the x offset's -10 becomes -11
    ("z_off_by_one", 0x4D20D7, 0xF6, 0xF5),                 # and the z offset's
    ("type_cmp_zero_goes_direct", 0x4D2021, 0x02, 0x00),    # type 0 joins the direct branch (and 2 leaves it)
    ("direct_x_reads_z_word", 0x4D2044, 0x0C, 0x10),        # the direct x base reads +0x10
    ("direct_z_reads_x_word", 0x4D20A5, 0x10, 0x0C),        # and the direct z base reads +0xc
    ("count_slot_wrong", 0x4D20FC, 0x6C, 0x70),             # the row count read from +0xb70
    ("stride_too_long", 0x4D2104, 0xA4, 0xA8),              # the row stride becomes 0x1a8
    ("row_word_wanted_wrong", 0x4D2119, 0x19, 0x18),        # the row check wants 0x18
    ("scale_minus26", 0x4D212D, 0xE7, 0xE6),                # the -25 scale becomes -26
    ("height_401", 0x4D2163, 0x90, 0x91),                   # the launch height becomes 401
    ("vel_flag_minus15", 0x4D2178, 0xF0, 0xF1),             # the velocity flag becomes -15
]


class CaseFailure(Exception):
    pass


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""

    def __init__(self, code):
        super().__init__(f"exit {code:#x}")
        self.code = code


def _u32(v):
    return v & MASK


def pattern(size, seed):
    """A block with no zero byte in it and no short period, so a written 0 or
    a displaced read shows anywhere."""
    out = bytearray(size)
    x = (seed * 2654435761 + 1) & MASK
    for i in range(size):
        x = (x * 1664525 + 1013904223) & MASK
        out[i] = ((x >> 24) & 0x7F) | 0x80
    return bytes(out)


def site_for(line):
    """The site dword the recorder hands back: derived from the line alone,
    so a wrong line pushed shows in the report's arguments."""
    return 0x5AA50000 + (line & 0xFFFF)


class Rig:
    """One emulator running the function with the abort trio hooked and the
    five side-effecting callees answered by recorders: each pops its own args
    (the resolver RET 0xc, the maker plain, the setters RET 0x10 / RET 0x14 /
    RET 4) and hands back a planted value. Everything else — the zero fill,
    both getters, both path getters and both vector transforms — runs for real."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK_HEAD))) != STOCK_HEAD:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK_HEAD)} "
                             f"head bytes the oracle reads")
        machine.hook(ADDRESS_CALL, self._address, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._exit, 0)
        machine.hook(RESOLVE, self._resolve, 3)
        machine.hook(MAKE, self._make, 0)
        machine.hook(SET_POS, self._set_pos, 4)
        machine.hook(SET_VEL, self._set_vel, 5)
        machine.hook(MOTION_STEP, self._motion_step, 1)

    def _address(self, e):
        """The assert line recorder: the pushed line in, a site out."""
        line = _u32(e.arg(0))
        self.log.append(("address", line))
        return site_for(line)

    def _report(self, e):
        """FUN_00408a60: the text and the site, and 0."""
        self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _exit(self, e):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.log.append(("exit", _u32(e.arg(0))))
        raise Fatal(_u32(e.arg(0)))

    def _resolve(self, e):
        """FUN_0063ee10: the ECX object, and the two coordinate words it
        writes; the planted pair lands where the callee would have written."""
        self.log.append(("resolve", _u32(e.arg(0))))
        x, z = _u32(self.cfg["coord_x"]), _u32(self.cfg["coord_z"])
        e.w32(_u32(e.arg(1)), x)
        e.w32(_u32(e.arg(2)), z)
        return 0

    def _make(self, e):
        """FUN_004cd540: ECX the block and its words as the function left
        them, then the planted record (or 0)."""
        ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(e.r32(ecx + 4 * i)) for i in range(SPEC_WORDS))
        self.log.append(("make", ecx, *words))
        return 0 if self.cfg["missile_null"] else MISSILE_MEM

    def _set_pos(self, e):
        self.log.append(("set_pos", _u32(e.arg(0)), _u32(e.arg(1)),
                         _u32(e.arg(2)), _u32(e.arg(3))))
        return 0

    def _set_vel(self, e):
        self.log.append(("set_vel", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                         _u32(e.arg(3)), _u32(e.arg(4))))
        return 0

    def _motion_step(self, e):
        """FUN_004da350: the record; its answer is the function's EAX."""
        self.log.append(("motion_step", _u32(e.arg(0))))
        return _u32(self.cfg["final"])


def build(machine, seed, **overrides):
    """Plant every fixture and return the config the model replays from.

    The layout each mutant must see: the row table's +0x96 word is 0x19 on
    every row (the wanted value), a wrong word sits at each row's +0x9A so a
    stride bent by 4 reads it instead, and the count slot's neighbour at the
    block's +0xb70 carries one, which makes a wrong count slot fault."""
    rng = random.Random(seed)
    cfg = {"unit_type": rng.choice((-1, 0, 0, 1, 2, 3, 3, 4, 5, 6)),
           "path_null": rng.choice((False, False, True)),
           "getter_null": rng.choice((False, True)),
           "lo": rng.getrandbits(32),
           "hi": rng.getrandbits(32),
           "coord_x": rng.choice((0, 1, 5, 0x40, 0x100, 0x200, 0xFFFFFFF4, 0x7FFFFFFF)),
           "coord_z": rng.choice((0, 3, 9, 0x50, 0x300, 0xFFFFFFFB, 0x7FFFFFFE)),
           "row_id": rng.randrange(ROWS_MAX),
           "row_word_bad": rng.choice((False, False, False, False, True)),
           "missile_null": rng.choice((False, False, False, True)),
           "final": rng.choice((0x5150, 0x6260, 0x7370, 0x8480, 0x9590))}
    cfg.update(overrides)
    machine.mu.mem_write(UNIT_MEM, pattern(0x40, seed))
    machine.mu.mem_write(GETTER_MEM, pattern(0x20, seed + 1))
    machine.w32(UNIT_MEM + UNIT_TYPE, _u32(cfg["unit_type"]))
    machine.w32(UNIT_MEM + UNIT_GETTER, 0 if cfg["getter_null"] else GETTER_MEM)
    machine.w32(UNIT_MEM + UNIT_PATH, 0 if cfg["path_null"] else PATH_MEM)
    machine.w32(UNIT_MEM + UNIT_LO, _u32(cfg["lo"]))
    machine.w32(UNIT_MEM + UNIT_HI, _u32(cfg["hi"]))
    # the getter object's two shorts are sign-extended into the block words
    skill_short = _u32(cfg.get("skill_short", 0x1234))
    level_short = _u32(cfg.get("level_short", 0xFEDC))
    machine.mu.mem_write(GETTER_MEM + 0xA, bytes((skill_short & 0xFF, (skill_short >> 8) & 0xFF)))
    machine.mu.mem_write(GETTER_MEM + 0xC, bytes((level_short & 0xFF, (level_short >> 8) & 0xFF)))
    # the path object: the two words at +2/+6 (the getters zero-extend them)
    # and the direct-base dwords at +0xc/+0x10, distinct from anything else
    machine.mu.mem_write(PATH_MEM, pattern(0x40, seed + 2))
    machine.w32(PATH_MEM + 2, _u32(cfg.get("path_x", 0x11)))
    machine.w32(PATH_MEM + 6, _u32(cfg.get("path_z", 0x22)))
    machine.w32(PATH_MEM + 0xC, _u32(cfg.get("direct_x", 0x33)))
    machine.w32(PATH_MEM + 0x10, _u32(cfg.get("direct_z", 0x44)))
    machine.mu.mem_write(DIR_MEM, pattern(0x10, seed + 3))
    # the row table: every row's +0x96 word is the wanted one, a wrong word
    # at +0x9A for a bent stride to read instead, and one bad row word
    machine.mu.mem_write(ROW_TABLE, pattern(ROWS_MAX * ROW_STRIDE, seed + 4))
    for row in range(ROWS_MAX):
        base = ROW_TABLE + row * ROW_STRIDE
        machine.w32(base + 0x96, ROW_WORD_WANTED)
        machine.w32(base + 0x9A, ROW_WORD_WANTED ^ 1)
        if cfg["row_word_bad"] and row == _u32(cfg["row_id"]) < ROWS_MAX:
            machine.w32(base + 0x96, ROW_WORD_WANTED - 1)
    # the block behind [0x744304]: count and table pointer, with a neighbour
    # word at +0xb70 that makes a wrong count slot take another branch
    machine.mu.mem_write(LEVEL_BLOCK, b"\0" * 0xB74)
    machine.w32(LEVEL_BLOCK + BLOCK_TABLE_OFF, ROW_TABLE)
    machine.w32(LEVEL_BLOCK + BLOCK_COUNT_OFF, ROWS_MAX)
    machine.w32(LEVEL_BLOCK + BLOCK_COUNT_OFF + 4, 1)   # +0xb70: the wrong count slot reads this
    machine.w32(LEVELS_TABLE_GLOBAL, LEVEL_BLOCK)
    machine.mu.mem_write(MISSILE_MEM, pattern(0x60, seed + 5))
    return cfg


def _lcg_step(lo, hi):
    """One seed step as the function runs it: lo times the constant, added to
    the high word with the carry into a new high, both stored back; returns
    (new_lo, new_hi, new_lo mod 20 — in the magic form, exact for uint32)."""
    product = _u32(lo) * 0x6AC690C5
    p_lo, p_hi = product & MASK, product >> 32
    carry = 1 if p_lo + _u32(hi) > MASK else 0     # tested before the wrap
    new_lo = _u32(p_lo + _u32(hi))
    new_hi = _u32(p_hi + carry)
    rem = new_lo - (new_lo * 0xCCCCCCCD >> 36) * 20
    return new_lo, new_hi, rem


def expected(cfg):
    """Replay the resolver gate, the block build, both seed steps, the maker,
    the row check and the two setter pairs. Returns the outcome dict: kind is
    "return", "halt" (the assert trio) or "fault" (the wild read), with the
    ordered log, EAX or the exit code or the faulting eip, the seed words the
    unit must carry afterwards and the block's final 23 words."""
    log = []
    x, z = _u32(cfg["coord_x"]), _u32(cfg["coord_z"])
    log.append(("resolve", DIR_MEM))
    if x == 0 and z == 0:
        line = LINE_COORDS_ZERO
        log.append(("address", line))
        log.append(("report", TEXT, site_for(line)))
        log.append(("exit", EXIT_CODE))
        return {"kind": "halt", "log": log, "code": EXIT_CODE, "seed": None, "spec": None}

    def signed(v):
        v = _u32(v)
        return v - (1 << 32) if v >> 31 else v

    unit_type = signed(cfg["unit_type"])
    # the block: zeroed, then the fixed words and both real getter answers
    def sext(word):
        return word - (1 << 16) if word >> 15 else word

    skill = sext(_u32(cfg.get("skill_short", 0x1234))) & MASK
    level = sext(_u32(cfg.get("level_short", 0xFEDC))) & MASK
    getter_live = unit_type == 3 and not cfg["getter_null"]
    spec = [0] * SPEC_WORDS
    spec[0], spec[1], spec[4] = 1, DIR_MEM, _u32(cfg["row_id"])
    spec[11] = skill if getter_live else 0     # +0x2c
    spec[12] = level if getter_live else 0     # +0x30
    # the bases: types 2, 4 and 5 read the direct dwords — a null object
    # faults on that very read; the other types the zero-extended path words,
    # or zeros when their object is null
    direct_x, direct_z = _u32(cfg.get("direct_x", 0x33)), _u32(cfg.get("direct_z", 0x44))
    if unit_type == 2 or (unit_type > 3 and unit_type < 6):
        if cfg["path_null"]:
            return {"kind": "fault", "log": log, "eip": FAULT_NULL_SUB_EIP,
                    "seed": (_u32(cfg["lo"]), _u32(cfg["hi"])), "spec": spec}
        base_x, base_z = direct_x, direct_z
    elif cfg["path_null"]:
        base_x, base_z = 0, 0
    else:
        base_x = _u32(cfg.get("path_x", 0x11)) & 0xFFFF
        base_z = _u32(cfg.get("path_z", 0x22)) & 0xFFFF
    lo, hi, rem_x = _lcg_step(_u32(cfg["lo"]), _u32(cfg["hi"]))
    spec[5] = _u32(rem_x - 10 + base_x)
    lo, hi, rem_z = _lcg_step(lo, hi)
    spec[6] = _u32(rem_z - 10 + base_z)
    seed_words = (lo, hi)
    log.append(("make", SPEC, *spec))
    if cfg["missile_null"]:
        return {"kind": "return", "log": log, "eax": 0, "seed": seed_words, "spec": spec}
    record = MISSILE_MEM
    # the row check: out of range leaves EAX 0 and reads address 0x96 itself
    row_id = signed(cfg["row_id"])
    if not (0 <= row_id < ROWS_MAX):
        return {"kind": "fault", "log": log, "eip": FAULT_ROW_EIP,
                "seed": seed_words, "spec": spec}
    if cfg["row_word_bad"] and row_id == _u32(cfg["row_id"]) and row_id < ROWS_MAX:
        line = LINE_ROW_WORD
        log.append(("address", line))
        log.append(("report", TEXT, site_for(line)))
        log.append(("exit", EXIT_CODE))
        return {"kind": "halt", "log": log, "code": EXIT_CODE, "seed": seed_words, "spec": spec}
    # the -25 scale and the two {a,b} -> {(a-b)*16, (b+a)*8} transforms; the
    # first call takes (&[-0x10], &[-0xc]), so [-0x10] keeps the difference
    neg_x, neg_z = _u32(-25 * x), _u32(-25 * z)
    pos_first = _u32((neg_x - neg_z) * 16)     # [-0x10]: set_pos's first value
    pos_second = _u32((neg_x + neg_z) * 8)     # [-0xc]:  and its second
    vel_x = _u32((x - z) * 16)                 # [-0x18]
    vel_y = _u32((z + x) * 8)                  # [-0x14]
    log.append(("set_pos", record, pos_first, pos_second, HEIGHT))
    log.append(("set_vel", record, vel_x, vel_y, MASK - 15, 1))
    log.append(("motion_step", record))
    return {"kind": "return", "log": log, "eax": _u32(cfg["final"]),
            "seed": seed_words, "spec": spec}


def verify(machine, rig, cfg):
    """Run one case and diff it against the model."""
    rig.log.clear()
    rig.cfg = cfg
    unit_b = [machine.r32(UNIT_MEM + 4 * i) for i in range(0x40 // 4)]
    getter_b = machine.read(GETTER_MEM, 0x20)
    path_b = machine.read(PATH_MEM, 0x40)
    rows_b = machine.read(ROW_TABLE, ROWS_MAX * ROW_STRIDE)
    want = expected(cfg)
    fault = None
    eax = None
    try:
        eax = machine.call(FUNC, _u32(cfg["row_id"]), ecx=DIR_MEM, limit=CALL_LIMIT,
                           regs={"eax": UNIT_MEM})
    except Fatal as err:
        if want["kind"] != "halt":
            raise CaseFailure(f"the run exited ({err.code:#x}) but the model answers {want['kind']}") from None
        if err.code != want["code"]:
            raise CaseFailure(f"exit code: got {err.code:#x} want {want['code']:#x}") from None
    except RuntimeError as err:
        fault = str(err)
        if want["kind"] != "fault":
            raise CaseFailure(f"the run faulted ({fault}) but the model answers {want['kind']}") from None
        if f"{want['eip']:08x}" not in fault:
            raise CaseFailure(f"the run faulted at the wrong place ({fault}), "
                              f"want eip {want['eip']:08x}") from None
    else:
        if want["kind"] != "return":
            raise CaseFailure(f"the model answers {want['kind']} but the run returns {_u32(eax):#x}")
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
        if _u32(eax) != want["eax"]:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    # the seed pair after the call, every other unit word untouched, and the
    # fixtures the real helpers read left as planted
    if want["seed"] is None:
        if machine.r32(UNIT_MEM + UNIT_LO) != unit_b[UNIT_LO // 4] or \
           machine.r32(UNIT_MEM + UNIT_HI) != unit_b[UNIT_HI // 4]:
            raise CaseFailure("the seed pair stepped but the model halts before it")
    else:
        if machine.r32(UNIT_MEM + UNIT_LO) != _u32(want["seed"][0]):
            raise CaseFailure(f"the seed low word: got {machine.r32(UNIT_MEM + UNIT_LO):#x} "
                              f"want {_u32(want['seed'][0]):#x}")
        if machine.r32(UNIT_MEM + UNIT_HI) != _u32(want["seed"][1]):
            raise CaseFailure(f"the seed high word: got {machine.r32(UNIT_MEM + UNIT_HI):#x} "
                              f"want {_u32(want['seed'][1]):#x}")
    for index in range(len(unit_b)):
        if index in (UNIT_LO // 4, UNIT_HI // 4):
            continue
        got = machine.r32(UNIT_MEM + 4 * index)
        if got != unit_b[index]:
            raise CaseFailure(f"the unit word {4 * index:#x} changed")
    if machine.read(GETTER_MEM, 0x20) != getter_b:
        raise CaseFailure("the getter object changed")
    if machine.read(PATH_MEM, 0x40) != path_b:
        raise CaseFailure("the path object changed")
    if machine.read(ROW_TABLE, ROWS_MAX * ROW_STRIDE) != rows_b:
        raise CaseFailure("the row table changed")
    # the block the function built, as its locals stand after the call
    spec_after = [machine.r32(SPEC + 4 * i) for i in range(SPEC_WORDS)]
    if want["spec"] is not None and spec_after != want["spec"]:
        raise CaseFailure(f"the block:\n  got  {spec_after}\n  want {want['spec']}")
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


FIXED = [
    # the happy path of every dispatch, a fault on each wild read, and one
    # case per mutant's neighbourhood
    ("happy_path_words", {"unit_type": 0, "lo": 0x12345678, "hi": 0xFFFFFFF0,
                          "coord_x": 0x100, "coord_z": 0x200, "row_id": 2}),
    ("direct_type4", {"unit_type": 4, "lo": 0x5A5A, "hi": 3,
                      "coord_x": 7, "coord_z": 9, "row_id": 1}),
    ("type3_getters", {"unit_type": 3, "skill_short": 0xFFFE, "level_short": 0x8001,
                       "lo": 0x2A, "hi": 0x44, "coord_x": 5, "coord_z": 0xFFFFFFFB,
                       "row_id": 0}),
    ("null_path_words", {"unit_type": 1, "path_null": True, "lo": 7, "hi": 8,
                         "coord_x": 0x40, "coord_z": 0x50, "row_id": 3}),
    ("null_sub_direct_fault", {"unit_type": 2, "path_null": True, "lo": 1, "hi": 2,
                               "coord_x": 6, "coord_z": 7, "row_id": 0}),
    ("coords_zero_assert", {"unit_type": 0, "coord_x": 0, "coord_z": 0,
                            "lo": 9, "hi": 9, "row_id": 1}),
    ("row_word_mismatch", {"unit_type": 0, "row_word_bad": True, "row_id": 4,
                           "lo": 11, "hi": 12, "coord_x": 8, "coord_z": 8,
                           "final": 0x6260}),
    ("level_out_of_range_fault", {"unit_type": 0, "row_id": ROWS_MAX, "lo": 13, "hi": 14,
                                  "coord_x": 9, "coord_z": 10}),
    ("level_negative_fault", {"unit_type": 0, "row_id": MASK, "lo": 15, "hi": 16,
                              "coord_x": 11, "coord_z": 12}),
    ("null_maker_skips_row_check", {"unit_type": 0, "missile_null": True, "row_word_bad": True,
                                    "row_id": 6, "lo": 17, "hi": 18,
                                    "coord_x": 13, "coord_z": 14}),
    # new_lo = 0x14: the mod-20 magic bent by one changes this draw's offset
    ("magic_discriminator", {"unit_type": 0, "lo": 0xCCE09904, "hi": 0,
                             "coord_x": 0x30, "coord_z": 0x31, "row_id": 7}),
    # large coordinates through the -25 scale and both transforms
    ("big_coordinates", {"unit_type": 5, "lo": 0xDEADBEEF, "hi": 0x12345678,
                         "coord_x": 0x7FFFFFFF, "coord_z": 0x7FFFFFFE, "row_id": 6}),
]


def run_case(machine, rig, cfg):
    try:
        verify(machine, rig, cfg)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261228)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    pe_check = PeCheck(exe)
    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    made = 0
    for index, (_case_name, over) in enumerate(FIXED):
        cfg = build(machine, 900_100 + index * 83, **over)
        run_case(machine, rig, cfg)
        made += 1

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004d1fa0 missile_spawn_toward_target")

    if args.mutation_check:
        for name, address, original, broken in MUTATIONS:
            pe_check.check(address, original)      # the table matches game.exe
            caught = False
            for probe, entry in enumerate(FIXED):   # fixed cases first, so --count 1 reaches it
                mutant = emu.Emu(str(exe))
                mrig = Rig(mutant)
                apply_bytes = bytes([broken])
                mutant.mu.mem_write(address, apply_bytes)
                cfg = build(mutant, 900_100 + probe * 83, **entry[1])
                try:
                    verify(mutant, mrig, cfg)
                except CaseFailure:
                    caught = True
                    break
            if not caught:      # no fixed case sees it; random probes must
                probe = len(FIXED)
                while not caught and probe < len(FIXED) + 60:
                    mutant = emu.Emu(str(exe))
                    mrig = Rig(mutant)
                    mutant.mu.mem_write(address, bytes([broken]))
                    cfg = build(mutant, seed + 9000 + probe)
                    try:
                        verify(mutant, mrig, cfg)
                    except CaseFailure:
                        caught = True
                    probe += 1
            if not caught:
                raise SystemExit(f"mutant {name} was not caught")
            print(f"caught FUN_004d1fa0.{name}")
        print("mutants ok")


if __name__ == "__main__":
    main()