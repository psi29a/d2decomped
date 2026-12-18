"""missile_footprint_spawn — game.exe 1.14d, FUN_004d2520 (228 bytes).

    cd tools/emu && .venv/bin/python missile_footprint_spawn.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004d2520

The footprint spawn (missiles.md:1663): a random-offset missile of the seed
object. EAX the seed object, EDI y, one stack word x; RET 4.

Reading (Disasm 0x4d2520 0x4d2601, 2026-12-18):

- The five pushes at 0x4d2527..0x4d2532 split across two callees.
  FUN_00620bb0 (unit_roomtype, names.tsv:3143) takes the unit alone and
  RET 4s, answering the room type; then FUN_0064d9b0 takes the room answer,
  x, y, the case 3 and the mask 1 and RET 0x14s: five words, the case at
  [EBP+0x14]. Case 3 is the rect footprint (missiles.md:792, :795): the
  callee reaches FUN_0064d4a0, which builds {x - 1, y - 1, x + 1, y + 1}
  inclusive. TEST AX,AX at 0x4d253e gates on the low 16 bits: a hit answers
  early with the collision word; a zero half runs on.
- The spawn path zeroes a 0x5c scratch (FUN_00681ef0, cdecl), stores the
  flags 0x2001 and the owner (FUN_004639d0, ECX the unit, plain RET,
  collision.md:3119), then steps the seed pair at +0x20/+0x24 (low *
  0x6ac690c5 + high, then the magic-number remainder % 3) and picks the
  missile id 0x27b + rem. The skill (FUN_0064a280) and the level
  (FUN_0064a210, missile_get_c.md) come from the seed object and the start
  x / y from the arguments (collision.md:3990 block layout).
- FUN_004cd540 (the maker, ECX the block) answers the missile; a null one
  returns 0 (collision.md:3990). Otherwise the init runs: FUN_004da1d0
  position (0, 0, 250, gfx.md:185), FUN_004da200 velocity (0, 0, -10,
  shift 1, gfx.md:186), FUN_0064a2b0 / FUN_0064a330 the words +0xe / +0x10
  set to 25 (monster-ai.md:598, missiles.md:739), FUN_0064a690 the word
  +0x4c set to 0x80 (unnamed-frontier.md:454). The function answers the
  last setter's answer.

Callers: FUN_004d2610 at 0x4d274b (the unit-follow path of missiles.md:1664,
which spawns at a seeded offset of (seed % 60) - 30) and FUN_004d7930 at
0x4d7d56 (missile_period_spawn, missiles.md:1728, which spawns at
(seed % 10) - 5 plus the target unit's path x); both discard the answer.
The callee rows ride game-calls.tsv:16896-16907.

The oracle plants a 0x60-byte seed object and a 0x5c-byte stack block,
hooks the abort trio and the twelve callees — each answering a planted
value and popping its own args, the RET 4 / RET 0x14 split and the cdecl
zero fill proving the counts — runs the function and claims the ordered
call log, the EAX, and the seed words: stepped on the spawn path, untouched
on the gated one, the missile record left as planted.

`--mutation-check` flips one expectation per defect, walking the fixed
list first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4D2520
STOCK = bytes.fromhex("558bec83ec5c566a016a038bf08b4508575056e878e6140050e872b417006685")
assert len(STOCK) == 32, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
ADDRESS_CALL = 0x408090       # FUN_00408090: hands back the call site that pushed it
REPORT = 0x408A60             # FUN_00408a60: the diagnostic
TEXT = 0x6CC837               # DAT_006cc837, the empty string the diagnostic takes
FATAL_EXIT = 0x681E09         # FUN_00681e09, exit(-1)
ROOMTYPE = 0x620BB0           # unit_roomtype: the unit alone, RET 4
COLLISION = 0x64D9B0          # the five-word test dispatch, RET 0x14
ZERO = 0x681EF0               # the zero fill, cdecl, the caller cleans 0xc
OWNER = 0x4639D0              # the owner accessor, ECX the unit, plain RET
SKILL_GET = 0x64A280          # the skill word at +0xa
LEVEL_GET = 0x64A210          # missile_get_c: the request word sign-extended
MAKE = 0x4CD540               # the missile maker, ECX the 0x5c block
SET_POS = 0x4DA1D0            # motion_set_pos
SET_VEL = 0x4DA200            # motion_set_vel
SET_E = 0x64A2B0              # the word +0xe setter
SET_10 = 0x64A330             # the word +0x10 setter (frames left)
SET_4C = 0x64A690             # missile_set_4c
SEED_MEM = emu.HEAP + 0x60000  # the fake seed object (0x60 bytes planted)
SEED_LO = 0x20                # the seed pair's low word
SEED_HI = 0x24                # and its high word
MISSILE_MEM = emu.HEAP + 0x70000  # the missile the maker answers
BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
BLOCK = BASE - 0x68           # the EBP-0x5c local: retaddr+arg 8, EBP 4, then 0x5c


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
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with the abort trio hooked and the
    twelve callees answered by recorders: each pops its own args (the RET 4
    / RET 0x14 split between the room lookup and the footprint test, the
    cdecl zero fill the caller cleans, the two plain-RET accessors) and
    hands back a planted value."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(ADDRESS_CALL, self._address, 0)
        machine.hook(REPORT, self._report, 0)
        machine.hook(FATAL_EXIT, self._exit, 0)
        machine.hook(ROOMTYPE, self._roomtype, 1)
        machine.hook(COLLISION, self._collision, 5)
        machine.hook(ZERO, self._zero, 0)
        machine.hook(OWNER, self._owner, 0)
        machine.hook(SKILL_GET, self._skill, 1)
        machine.hook(LEVEL_GET, self._level, 1)
        machine.hook(MAKE, self._make, 0)
        machine.hook(SET_POS, self._set_pos, 4)
        machine.hook(SET_VEL, self._set_vel, 5)
        machine.hook(SET_E, self._set_e, 2)
        machine.hook(SET_10, self._set_10, 2)
        machine.hook(SET_4C, self._set_4c, 2)

    def _address(self, e):
        """FUN_00408090: the pushed code and the call site it hands back."""
        site = _u32(e.r32(e.mu.reg_read(UC_X86_REG_ESP)))
        self.log.append(("address", _u32(e.arg(0)), site))
        return site

    def _report(self, e):
        """FUN_00408a60: the text and the site, and 0."""
        self.log.append(("report", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _exit(self, e):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.log.append(("exit", _u32(e.arg(0))))
        raise Fatal(_u32(e.arg(0)))

    def _roomtype(self, e):
        """FUN_00620bb0: the unit, then the planted room type."""
        self.log.append(("roomtype", _u32(e.arg(0))))
        return _u32(self.cfg["room_answer"])

    def _collision(self, e):
        """FUN_0064d9b0: the room answer, x, y, the case and the mask, then
        the planted collision word."""
        self.log.append(("collision", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2)),
                         _u32(e.arg(3)), _u32(e.arg(4))))
        return _u32(self.cfg["collision"])

    def _zero(self, e):
        """FUN_00681ef0: the destination, the value and the size, the block
        zeroed for real so the maker reads zeros it was given."""
        dst, val, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
        self.log.append(("zero", dst, val, size))
        e.mu.mem_write(dst, bytes(size))
        return 0

    def _owner(self, e):
        """FUN_004639d0: ECX the unit, then the planted owner."""
        self.log.append(("owner_query", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["owner"])

    def _skill(self, e):
        """FUN_0064a280: the seed object, then the planted skill."""
        self.log.append(("skill_query", _u32(e.arg(0))))
        return _u32(self.cfg["skill"])

    def _level(self, e):
        """FUN_0064a210: the seed object, then the planted level."""
        self.log.append(("level_query", _u32(e.arg(0))))
        return _u32(self.cfg["level"])

    def _make(self, e):
        """FUN_004cd540: ECX the block and its 23 words as the function left
        them, then the planted missile (or 0)."""
        ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(e.r32(ecx + 4 * i)) for i in range(23))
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

    def _set_e(self, e):
        self.log.append(("set_e", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _set_10(self, e):
        self.log.append(("set_10", _u32(e.arg(0)), _u32(e.arg(1))))
        return 0

    def _set_4c(self, e):
        """FUN_0064a690: the last call; its answer is the function's EAX."""
        self.log.append(("set_4c", _u32(e.arg(0)), _u32(e.arg(1))))
        return _u32(self.cfg["final"])


def build(machine, rig, seed, **overrides):
    """Plant the seed object with its pair, the stack block and the missile
    record, each patterned so a stray write shows."""
    rng = random.Random(seed)
    cfg = {"seed_lo": rng.getrandbits(32),
           "seed_hi": rng.getrandbits(32),
           "x": rng.choice((0, 1, 5, 0x40, 0x100, 0x200, 0xFFFFFFF4, 0x7FFFFFFF)),
           "y": rng.choice((0, 9, 8, 0x50, 0x200, 0x300, 0xFFFFFFF4)),
           "room_answer": rng.choice((0, 0x2A, 0x1234, 0x2A00)),
           "collision": rng.choice((0, 0, 0, 0xABCD, 0x10000, 0xABCD0000, 1, 0x8000)),
           "owner": rng.choice((0x11110000, 0x22220000, 0x33330000, 0x44440000)),
           "skill": rng.choice((3, 7, 25, 0xFFFF8000, 0)),
           "level": rng.choice((0, 1, 2, 3, 4)),
           "missile_null": rng.choice((False, False, False, True)),
           "final": rng.choice((0x5150, 0x6260, 0x7370, 0x8480, 0x9590))}
    cfg.update(overrides)
    machine.mu.mem_write(SEED_MEM, pattern(0x60, seed))
    machine.w32(SEED_MEM + SEED_LO, _u32(cfg["seed_lo"]))
    machine.w32(SEED_MEM + SEED_HI, _u32(cfg["seed_hi"]))
    machine.mu.mem_write(BLOCK, pattern(0x5C, seed))
    machine.mu.mem_write(MISSILE_MEM, pattern(0x60, seed + 1))
    return dict(cfg)


def expected(cfg, claim):
    """Replay the room lookup, the footprint gate, the seed step, the block
    build and the maker's init, one defect planted. Returns (log, eax,
    exit_code, seed_words): the eax on the return paths and the seed pair
    the object must carry after the call, None when the gate kept the
    function from stepping it."""
    log = []
    room = _u32(cfg["room_answer"])
    x, y = _u32(cfg["x"]), _u32(cfg["y"])
    log.append(("roomtype", SEED_MEM))
    log.append(("collision",
                0 if claim == "collision_room_dropped" else room,
                x, y,
                2 if claim == "collision_case_wrong" else 3,
                0x180 if claim == "collision_mask_wrong" else 1))
    hit = _u32(cfg["collision"])
    if claim == "gate_ignores_high_bits":
        blocked = hit != 0
    elif claim == "gate_inverted":
        blocked = (hit & 0xFFFF) == 0
    else:
        blocked = (hit & 0xFFFF) != 0
    if blocked:
        return log, 0 if claim == "gate_returns_zero" else hit, None, None
    if claim != "zero_skipped":
        log.append(("zero", BLOCK, 0, 0x5C))
    log.append(("owner_query", SEED_MEM))
    lo, hi = _u32(cfg["seed_lo"]), _u32(cfg["seed_hi"])
    if claim == "seed_words_swapped":
        lo, hi = hi, lo
    product = lo * (0x6AC690C6 if claim == "seed_mult_wrong" else 0x6AC690C5)
    p_lo, p_hi = product & MASK, product >> 32
    total = p_lo if claim == "seed_add_missing" else p_lo + hi
    new_lo = total & MASK
    new_hi = (p_hi + (total >> 32)) & MASK
    rem = new_lo % (4 if claim == "mod_three_wrong" else 3)
    mid = (0x27C if claim == "id_base_wrong" else 0x27B) + rem
    skill, level = _u32(cfg["skill"]), _u32(cfg["level"])
    if claim == "skill_level_swapped":
        skill, level = level, skill
    log.append(("skill_query", SEED_MEM))
    log.append(("level_query", SEED_MEM))
    owner = SEED_MEM if claim == "owner_word_wrong" else _u32(cfg["owner"])
    flags = 0x2011 if claim == "flags_word_wrong" else 0x2001
    if claim == "id_slot_wrong":
        b4, b5, b6 = x, mid, y
    elif claim == "x_y_swapped":
        b4, b5, b6 = mid, y, x
    else:
        b4, b5, b6 = mid, x, y
    words = [0] * 23
    words[0], words[1] = flags, owner
    words[4], words[5], words[6] = b4, b5, b6
    words[11], words[12] = skill, level
    if claim == "maker_skipped":
        return log, 0, None, None
    log.append(("make", BLOCK, *words))
    missile = 0 if cfg["missile_null"] else MISSILE_MEM
    if claim == "null_maker_runs_on":
        missile = MISSILE_MEM
    if missile == 0:
        return log, 0, None, (new_lo, new_hi)
    log.append(("set_pos", missile, 0, 0, 251 if claim == "pos_z_wrong" else 250))
    log.append(("set_vel", missile, 0, 0, 10 if claim == "vel_z_wrong" else MASK - 9,
                0 if claim == "vel_shift_wrong" else 1))
    span = 24 if claim == "range_words_wrong" else 25
    log.append(("set_e", missile, span))
    log.append(("set_10", missile, span))
    log.append(("set_4c", missile, 0x81 if claim == "flag_4c_wrong" else 0x80))
    return log, skill if claim == "final_eax_wrong" else _u32(cfg["final"]), None, (new_lo, new_hi)


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.cfg = cfg
    seed_b = [machine.r32(SEED_MEM + 4 * i) for i in range(24)]
    missile_b = machine.read(MISSILE_MEM, 0x60)
    ended, code, eax = "return", None, None
    try:
        eax = machine.call(FUNC, _u32(cfg["x"]), limit=CALL_LIMIT,
                           regs={"eax": SEED_MEM, "edi": _u32(cfg["y"])})
    except Fatal as err:
        ended, code = "exit", err.code
    if ended == "return":
        if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
        if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
            raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    want_log, want_eax, want_code, want_seed = expected(cfg, claim)
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    if ended == "exit":
        if want_code is None:
            raise CaseFailure(f"the run exited ({code:#x}) but the model answers {want_eax}")
        if code != want_code:
            raise CaseFailure(f"exit code: got {code:#x} want {want_code:#x}")
    else:
        if want_code is not None:
            raise CaseFailure(f"the model exits ({want_code:#x}) but the run answers {_u32(eax):#x}")
        if _u32(eax) != want_eax:
            raise CaseFailure(f"eax: got {_u32(eax):#x} want {want_eax}")
    for i in range(24):
        got = machine.r32(SEED_MEM + 4 * i)
        if want_seed is not None and i in (8, 9):
            if got != _u32(want_seed[i - 8]):
                raise CaseFailure(f"seed word {i:#x}: got {got:#x} want {_u32(want_seed[i - 8]):#x}")
        elif got != seed_b[i]:
            raise CaseFailure(f"seed word {i:#x} changed")
    if machine.read(MISSILE_MEM, 0x60) != missile_b:
        raise CaseFailure("the missile record changed")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


FIXED = [
    ("gate_blocked", {"seed_lo": 0x1, "seed_hi": 0, "x": 5, "y": 0xFFFFFFF4,
                      "room_answer": 0x2A, "collision": 0xABCD, "owner": 0x11110000,
                      "skill": 3, "level": 1, "final": 0x5150}),
    ("gate_high_only", {"seed_lo": 0x6, "seed_hi": 0x77, "x": 0x100, "y": 0x200,
                        "room_answer": 0, "collision": 0x10000, "owner": 0x22220000,
                        "skill": 7, "level": 1, "final": 0x6260}),
    ("gate_zero", {"seed_lo": 0x3, "seed_hi": 0, "x": 0, "y": 9, "room_answer": 0x1234,
                   "collision": 0, "owner": 0x33330000, "skill": 25, "level": 0,
                   "final": 0x7370}),
    ("null_maker", {"seed_lo": 0x1, "seed_hi": 0x5A5A, "x": 0x40, "y": 0x50,
                    "collision": 0, "missile_null": True, "skill": 3, "level": 2,
                    "final": 0x8480}),
    ("carry_seed", {"seed_lo": 0x12345678, "seed_hi": 0xFFFFFFF0, "x": 7, "y": 8,
                    "collision": 0xABCD0000, "skill": 1, "level": 4}),
    ("rem_one", {"seed_lo": 0x6, "seed_hi": 0, "collision": 0}),
    ("rem_two", {"seed_lo": 0x3, "seed_hi": 0, "collision": 0}),
    ("rem_zero", {"seed_lo": 0x1, "seed_hi": 0, "collision": 0}),
    ("neg_level", {"seed_lo": 0x2A, "seed_hi": 0x44, "collision": 0,
                   "skill": 0xFFFF8000, "level": 3}),
    ("same_skill_level", {"seed_lo": 0x55, "seed_hi": 0x54, "collision": 0,
                          "skill": 7, "level": 7}),
    ("coords_variant", {"seed_lo": 0x77, "seed_hi": 0x66, "x": 0x200, "y": 0x300,
                        "collision": 0x10000}),
    ("final_variant", {"seed_lo": 0x9E, "seed_hi": 0x12345, "collision": 0,
                       "final": 0x9590}),
]

CLAIMS = [
    "gate_ignores_high_bits", "gate_inverted", "gate_returns_zero",
    "final_eax_wrong", "collision_room_dropped", "collision_case_wrong",
    "collision_mask_wrong", "zero_skipped", "owner_word_wrong", "flags_word_wrong",
    "seed_add_missing", "seed_mult_wrong", "seed_words_swapped", "mod_three_wrong",
    "id_base_wrong", "id_slot_wrong", "x_y_swapped", "skill_level_swapped",
    "maker_skipped", "null_maker_runs_on", "pos_z_wrong", "vel_z_wrong",
    "vel_shift_wrong", "range_words_wrong", "flag_4c_wrong",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261218)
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

    machine = emu.Emu(str(exe))
    rig = Rig(machine)

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, rig, 500_470 + index * 83, **over)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, rig, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_004d2520 missile_footprint_spawn")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {500_470 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_470 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004d2520.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()