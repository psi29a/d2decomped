"""client_missile_spawn_generic — game.exe 1.14d, FUN_004cdc30 (221 bytes).

    cd tools/emu && .venv/bin/python client_missile_spawn_generic.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_004cdc30

The generic client-missile spawn helper (collision.md:2440, "batch 10"):
fastcall ECX a unit, EDX a Missiles.txt row id and seven stack words,
RET 0x1c. The unit's own type word gates an owner substitution, two of the
stack words may be filled from the unit's target point, and the result is a
0x5c block handed to the missile maker.

Reading (Disasm 0x4cdc30 0x4cdd20, 2026-12-19):

- A null ECX answers 0 at once (0x4cdc3e). Otherwise `*ECX` is read: the
  type 0 or 1 keeps the unit itself as the block's owner word (the two
  jumps at 0x4cdc50/0x4cdc55 land past it); any other type runs
  FUN_004639d0 with the unit in ECX (the owner accessor collision.md:2447
  and gfx.md:189 name, plain RET) and substitutes its answer, a null one
  answering 0 at 0x4cdd03.
- The fill gate reads the third and fourth stack words at [EBP+0x10]/
  [EBP+0x14]: either zero runs FUN_004c52e0 (unit_target_point, names.tsv,
  fastcall ECX the unit, EDX an out pointer and one pushed out pointer,
  RET 4) to fill both, then a null answer answers 0; after it, either word
  zero again still answers 0 (the recheck at 0x4cdc84/0x4cdc8a).
- The seventh stack word [EBP+0x20] becomes the flag word: EDI keeps it or
  takes 0x1e when it is 0 (0x4cdc91..0x4cdc98), then a 0x5c scratch at
  EBP-0x60 is zeroed through the CRT memset FUN_00681ef0 with the caller
  cleaning 0xc, and the block takes: [0] 0x521, [1] the unit or its owner,
  [4] the row id from EDX ([EBP-4]), [5]/[6] the x/y getters FUN_0045adf0 /
  FUN_0045ae20 — each with the original ECX even on the owner path (the two
  MOV ECX,ESI at 0x4cdcad/0x4cdcc1) — plus the first and second stack
  words, [7]/[8] the filled x/y out pointers' values, [9] the flag word,
  and [0xb]/[0xc] the fifth and sixth stack words ([EBP+0x18]/[EBP+0x1c],
  stores at 0x4cdce6/0x4cdcef).
  The maker FUN_004cd540 (ECX the block, collision.md:2467) is called and
  its answer returned directly; the failure paths at 0x4cdd03 all answer 0.

Callers: collision.md:2470 counts the many call sites (mostly unidentified
UNIT/ code) and cites FUN_004af2e0 calling it with a null unit — a no-op,
the oracle's first fixed case.

The oracle plants an 0x40-byte unit stand-in whose type word picks the gate
path, calls the function through machine.call with seven stack words, hooks
the owner accessor, the target-point fill, the two position getters and the
maker — each answering a planted value, the fill hook writing its two
planted outputs through the frame's own out-pointer slots — and lets the
memset run hooked so the block it zeroed shows. It claims the ordered call
log with the frame's deterministic slot addresses for the fill pointers,
the 23-word block content, and EAX on each of the three return paths.

`--mutation-check` flips one expectation per defect, walking the fixed list
first so `--count 1` reaches it.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4CDC30
STOCK = bytes.fromhex("558bec83ec60568bf185f68955fc750933c05e8be55dc21c008b0685c0")
assert len(STOCK) == 29, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 5000
BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
FRAME = BASE - 36            # the EBP after PUSH EBP with seven stack words
A3 = FRAME + 0x10            # the third stack word, the fill's x out slot
A4 = FRAME + 0x14            # and the fourth, its y out slot
BLOCK = FRAME - 0x60         # the zeroed 0x5c scratch at EBP-0x60
UNIT_MEM = emu.HEAP + 0x60000              # the unit stand-in
OWNER = 0x4639D0              # the owner accessor, ECX the unit, plain RET
TARGET = 0x4C52E0             # unit_target_point: EDX and the pushed word out pointers, RET 4
XGET = 0x45ADF0               # the x getter, ECX the unit, plain RET
YGET = 0x45AE20               # the y getter, likewise
ZERO = 0x681EF0               # the CRT memset, cdecl, the caller cleans 0xc
MAKE = 0x4CD540               # the missile maker, ECX the 0x5c block


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & MASK


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator running the function with five hooked callees: each
    answers a planted value, the target fill writing its two planted outputs
    through the frame's out-pointer slots and the memset hook zeroing the
    scratch for real, so the maker reads what the model predicts."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"head bytes the oracle reads")
        machine.hook(OWNER, self._owner, 0)
        machine.hook(TARGET, self._target, 1)
        machine.hook(XGET, self._xget, 0)
        machine.hook(YGET, self._yget, 0)
        machine.hook(ZERO, self._zero, 0)
        machine.hook(MAKE, self._make, 0)

    def _owner(self, e):
        """FUN_004639d0: ECX the unit, then the planted owner."""
        self.log.append(("owner", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["owner"])

    def _target(self, e):
        """FUN_004c52e0: ECX the unit, EDX the x out slot and the pushed word
        the y out slot; both take the planted outputs, then the planted answer."""
        self.log.append(("target", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(e.arg(0)), _u32(e.mu.reg_read(UC_X86_REG_EDX))))
        e.w32(_u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(self.cfg["fill_x"]))
        e.w32(_u32(e.arg(0)), _u32(self.cfg["fill_y"]))
        return _u32(self.cfg["target_answer"])

    def _xget(self, e):
        """FUN_0045adf0: ECX the unit, then the planted x."""
        self.log.append(("xget", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["x_ret"])

    def _yget(self, e):
        """FUN_0045ae20: ECX the unit, then the planted y."""
        self.log.append(("yget", _u32(e.mu.reg_read(UC_X86_REG_ECX))))
        return _u32(self.cfg["y_ret"])

    def _zero(self, e):
        """FUN_00681ef0: the destination, the value and the size, the scratch
        zeroed for real so unwritten block words show as zeros, not garbage."""
        dst, val, size = _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))
        self.log.append(("memset", dst, val, size))
        e.mu.mem_write(dst, bytes(size))
        return 0

    def _make(self, e):
        """FUN_004cd540: ECX the block and its 23 words as the function left
        them, then the planted missile (or 0)."""
        ecx = _u32(e.mu.reg_read(UC_X86_REG_ECX))
        words = tuple(_u32(e.r32(ecx + 4 * i)) for i in range(23))
        self.log.append(("make", ecx, *words))
        return _u32(self.cfg["make_ret"])


def build(machine, rig, seed, **overrides):
    """Plant the unit stand-in with its pattern and type word."""
    rng = random.Random(seed)
    cfg = {"null_unit": False,
           "unit_type": rng.choice((0, 1, 2, 5)),
           "rowid": rng.choice((3, 7, 9, 0x1C, 0x2E)),
           "args": [rng.choice((0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 0xA, 0xB, 0x2A, 0x2E,
                                0xA1, 0xA2, 0xB1, 0xB2, 0xCAFE, 0xFACE, 0x1234,
                                0x80000001, 0xF0000000, 0xFFFFFFF8, 0xFFFFFFF9))
                    for _ in range(7)],
           "owner": rng.choice((0x11111111, 0x22222222, 0x33333333, 0)),
           "target_answer": rng.choice((0, 0, 1, 5, 0xABCD)),
           "fill_x": rng.choice((0xCAFE0001, 0xBEEF0002, 0xCCCCDDDD, 0, 0xFACE)),
           "fill_y": rng.choice((0xBABE0003, 0xDEAD0004, 0, 0x1234, 0xFFFF)),
           "x_ret": rng.choice((5, 0x7F, 0x7FFFFFFF, 0xFFFFFFF8, 0, 0xF6)),
           "y_ret": rng.choice((0x2A, 9, 0xFFFFFFFF, 0xFFFFFFF1, 0)),
           "make_ret": rng.randint(2, MASK)}
    cfg.update(overrides)
    machine.mu.mem_write(UNIT_MEM, pattern(0x40, seed))
    machine.w32(UNIT_MEM, _u32(cfg["unit_type"]))
    return dict(cfg)


def expected(cfg, claim):
    """Replay the gate, the fill and the block build from the inputs alone.
    Returns (log, eax): one defect planted per claim."""
    log = []
    u = UNIT_MEM
    a = [_u32(v) for v in cfg["args"]]        # the seven stack words, a1..a7
    rowid = _u32(cfg["rowid"])
    if not cfg["null_unit"]:
        t = u
        utype = _u32(cfg["unit_type"])
        if utype not in (0, 1) and claim != "owner_call_skipped":
            log.append(("owner", u))
            t = _u32(cfg["owner"])
            if t == 0:
                return log, 0
        a3, a4 = a[2], a[3]
        need = (a3 == 0 and a4 == 0) if claim == "fill_condition_and" else (a3 == 0 or a4 == 0)
        if need:
            log.append(("target", u, A4, A3))
            if _u32(cfg["target_answer"]) == 0:
                return log, 0
            a3, a4 = _u32(cfg["fill_x"]), _u32(cfg["fill_y"])
        if claim != "postfill_recheck_dropped" and (a3 == 0 or a4 == 0):
            return log, 0
        g = t if claim == "positions_use_owner" else u
        log.append(("memset", BLOCK, 0, 0x5C))
        log.append(("xget", g))
        xr, yr = _u32(cfg["x_ret"]), _u32(cfg["y_ret"])
        x = (xr + a[0]) & MASK if claim != "offsets_dropped" else xr
        log.append(("yget", g))
        y = (yr + a[1]) & MASK if claim != "offsets_dropped" else yr
        flag = a[6] if a[6] != 0 or claim == "default_flag_not_applied" else 0x1E
        words = [0] * 23
        words[0] = 0x520 if claim == "flag_wrong" else 0x521
        words[1] = t
        words[4] = 0 if claim == "rowid_dropped" else rowid
        words[5], words[6] = x, y
        words[7], words[8] = (a4, a3) if claim == "a3_a4_swapped_in_block" else (a3, a4)
        words[9] = flag
        words[11], words[12] = a[4], a[5]
        log.append(("make", BLOCK, *words))
        return log, 0 if claim == "result_not_propagated" else _u32(cfg["make_ret"])
    return log, 0


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    rig.cfg = cfg
    want_log, want_eax = expected(cfg, claim)
    ecx = 0 if cfg["null_unit"] else UNIT_MEM
    eax = machine.call(FUNC, *cfg["args"], ecx=ecx, edx=_u32(cfg["rowid"]), limit=CALL_LIMIT)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at {machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}")
    if rig.log != want_log:
        first = next((i for i in range(min(len(rig.log), len(want_log)))
                      if rig.log[i] != want_log[i]), None)
        raise CaseFailure(f"call log differs at entry {first}: got {rig.log} want {want_log}")
    if _u32(eax) != want_eax:
        raise CaseFailure(f"eax: got {_u32(eax):#x} want {want_eax:#x}")
    return cfg


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


FIXED = [
    ("null_unit", {"null_unit": True, "unit_type": 0}),
    ("type_zero_no_owner", {"unit_type": 0, "rowid": 7,
                            "args": [9, 3, 5, 6, 0xB1, 0xB2, 0x2E],
                            "owner": 0x11111111, "target_answer": 0,
                            "fill_x": 0xCAFE, "fill_y": 0xBEEF,
                            "x_ret": 0x7F, "y_ret": 0x2A, "make_ret": 0x6260}),
    ("owner_and_fill", {"unit_type": 5, "rowid": 9,
                        "args": [2, 3, 0, 7, 0xA1, 0xA2, 0],
                        "owner": 0x11111111, "target_answer": 1,
                        "fill_x": 0xCAFE0001, "fill_y": 0xBEEF0002,
                        "x_ret": 0xFFFFFFF8, "y_ret": 0x30, "make_ret": 0x7370}),
    ("owner_null", {"unit_type": 5, "rowid": 4,
                    "args": [1, 2, 3, 4, 5, 6, 7], "owner": 0}),
    ("target_zero", {"unit_type": 1, "rowid": 6,
                     "args": [1, 2, 9, 0, 5, 6, 8], "target_answer": 0,
                     "make_ret": 0x5150}),
    ("fill_leaves_zero", {"unit_type": 2, "rowid": 6,
                          "args": [1, 2, 9, 0, 5, 6, 8], "owner": 0x22222222,
                          "target_answer": 7, "fill_x": 0xCCCCDDDD, "fill_y": 0,
                          "make_ret": 0x9590}),
    ("wrap_high", {"unit_type": 1, "rowid": 3,
                   "args": [2, 3, 6, 7, 0xF0000000, 0x80000001, 0x1234],
                   "x_ret": 0x7FFFFFFF, "y_ret": 0xFFFFFFF1, "make_ret": 0xA1B2}),
    ("owner_no_fill", {"unit_type": 2, "rowid": 0x1C,
                       "args": [4, 5, 6, 7, 8, 9, 0x2E], "owner": 0x33333333,
                       "make_ret": 0xCDEF}),
]


CLAIMS = [
    "owner_call_skipped", "positions_use_owner", "postfill_recheck_dropped",
    "fill_condition_and", "a3_a4_swapped_in_block", "default_flag_not_applied",
    "rowid_dropped", "flag_wrong", "offsets_dropped", "result_not_propagated",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261219)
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
        cfg = build(machine, rig, 500_480 + index * 83, **over)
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
    print(f"ok: {made} cases for FUN_004cdc30 client_missile_spawn_generic")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_480 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg)
                except CaseFailure as err:
                    if probe < len(FIXED):
                        label = f"fixed {FIXED[probe][0]} (seed {500_480 + probe * 83})"
                    else:
                        label = f"seed {seed + 9000 + probe}"
                    raise SystemExit(f"baseline probe failed ({label}): {err}") from None
                if probe < len(FIXED):
                    cfg = build(machine, rig, 500_480 + probe * 83, **FIXED[probe][1])
                else:
                    cfg = build(machine, rig, seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_004cdc30.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()