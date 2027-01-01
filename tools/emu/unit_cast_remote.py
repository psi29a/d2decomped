# SPDX-License-Identifier: GPL-3.0-or-later
r"""unit_cast_remote against game.exe (FUN_004c6930).

    cd tools/emu
    (timeout 300 .venv/bin/python -u unit_cast_remote.py \
        --exe ../../../deps/bin/game.exe --mutation-check)

# gaps-runs: 004c6930

FUN_004c6930 (0x4c6930..0x4c6abc) is the packet-0xa3 branch net-packets.md
gives to it: ECX the source unit, EDX an optional target, then five stack
words (`ret 0x14`) - the skill, the level, x, y and a mode byte. It answers
with the last call's answer, except on its early exits:

    no source unit: returns with EAX as it came in, nothing run;
    skill < 0, or at or past [DAT_0x744304]+0xba0, or a null row: the same,
      with EAX holding the data-tables pointer those loads left there.

Otherwise: FUN_004c52e0 (unit_target_point) writes the pair into its frame;
FUN_004648f0 (unit_target_checked) the unit's target. A non-null target runs
FUN_00620c10 (source, target), and the mode byte or x is parked in the
source's +0x28 - which the end always restores from the saved copy. Then the
record's cltprgfunc1 (+0xf6, signed) indexes the table at 0x727ba8 below its
count at 0x727db0 and runs it with (source, skill, level); only a nonzero
answer opens the rest: the +0x100 sound (FUN_004b9a00 with the source), the
+0x10a sound when the unit has a target (the sound's EDX is that target), and
the +0x108 overlay (FUN_00470390 kind 2, ECX the target). The tail runs
FUN_00620c10(source, the saved target answer) whatever it was, moves the
source along its path (FUN_00648ad0) to the pair when the point answered and
the unit has no target, restores +0x28, and returns the last answer.

Every callee is a recorder here; the stand-ins leave every register as they
found it, and both move calls' ECX (the source in one, the saved pair's y in
the other) are pinned by the log. The data
tables at DAT_0x744304, the row block and the prgfunc slots are planted; the
prgfunc entries are distinct hooked addresses, so a wrong index is visible in
the log. The observables are the call log (with ECX where a call takes it),
the final EAX and the source's +0x28/+0x2c after the call - always the saved
pair on any path that wrote them.

The prgfunc's entry also logs what +0x28 holds while it runs: the mode byte
with a target or with both x and y, x when y is zero, the old value without
either.

Fifteen mutants - the null-source check inverted, the row stride 0x23c becoming
0x240, cltprgfunc read four bytes up, the prgfunc bound reading at-or-under
the count, the level taken from x, the sound gate running on zero, the target
sound's null check inverted, the overlay gate inverted, the tail's match given
the pair's answer, the move condition inverted, the restore writing +0x2c, the
overlay's kind 3 and each of the three +0x28 writes landing on +0x30 -
each diverge on a fixed case (the self-check proves it) and are caught at the
default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP, UC_X86_REG_ESP

import emu


MASK = 0xFFFFFFFF
GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"

FUNC = 0x4C6930
DATA_TABLES = 0x744304                # the data-tables pointer global
ROWS_BASE_FIELD = 0xB98               # [tables+0xb98]: the rows' base
ROW_COUNT_FIELD = 0xBA0               # [tables+0xba0]: the row count
ROW_STRIDE = 0x23C
PRG_TABLE = 0x727BA8                  # the 0x727ba8 function table
PRG_COUNT_GLOBAL = 0x727DB0           # its count
PRG_VICTIM_BASE = 0x53EF70            # hooked stand-ins for the table's slots
PRG_VICTIM_STEP = 8
TARGET_POINT_F = 0x4C52E0             # unit_target_point(ECX unit, EDX x-out, stack y-out)
UNIT_TARGET_F = 0x4648F0              # unit_target_checked(ECX unit)
MATCH_UNIT_F = 0x620C10               # (source, other), two stack words
SOUND_F = 0x4B9A00                    # queue-a-sound: three zero stack words
OVERLAY_F = 0x470390                  # kind 2 here; six stack words
MOVE_ROUTE_F = 0x648AD0               # (path, x, y), three stack words
PRG1_FIELD = 0xF6                     # cltprgfunc1, signed
SND_FIELD = 0x100
OVL_FIELD = 0x108
TGT_SND_FIELD = 0x10A
SENTINEL_FIELD = 0xFA                 # planted -1: a wrong index or offset reads it
ROW_COUNT = 3
PRG_COUNT = 4                         # slots planted: 0..PRG_COUNT (the bound's row)
TGT_VALUE = 0x60606061                # the packet's target, never dereferenced here
ORIG_28 = 0x2A2A2A2A                  # the source's +0x28 before the call
PATH_VALUE = 0x5A5A5A5A               # the source's +0x2c (its path)
CALL_LIMIT = 20000
NARGS = 5

# (name, address, original byte, broken byte) — every original is checked
# against game.exe's bytes with pefile before it is applied to a fresh
# emulator; the addresses were read from that file, not from memory.
MUTATIONS = [
    ("source_null_check_inverted", 0x4C693F, 0x84, 0x85),  # a null source walks on
    ("row_stride_240", 0x4C6963, 0x3C, 0x40),              # the wrong row is read
    ("prgfunc_field_plus_four", 0x4C69DB, 0xF6, 0xFA),     # cltprgfunc read at +0xfa
    ("prgfunc_bound_le", 0x4C69F2, 0x8D, 0x8E),            # the bound skips at-or-under
    ("prgfunc_level_from_x", 0x4C6A08, 0x0C, 0x10),        # the callee gets x as its level
    ("sound_zero_gate_runs", 0x4C6A1F, 0x7E, 0x7C),        # a zero +0x100 still sounds
    ("snd_target_gate_inverted", 0x4C6A44, 0x74, 0x75),    # no target still sounds it
    ("overlay_gate_inverted", 0x4C6A62, 0x7E, 0x7F),       # a positive +0x108 is skipped
    ("tail_match_arg_from_pair", 0x4C6A8B, 0xFC, 0xF8),    # the tail's match gets the pair
    ("move_condition_inverted", 0x4C6A97, 0x74, 0x75),     # the move runs on a target
    ("restore_writes_plus_2c", 0x4C6AB5, 0x28, 0x2C),      # the restore hits +0x2c
    ("overlay_kind_three", 0x4C6A81, 0x02, 0x03),          # the overlay gets kind 3
    ("target_mode_not_parked", 0x4C69A8, 0x28, 0x30),      # with a target +0x28 stays
    ("moved_mode_not_parked", 0x4C69CA, 0x28, 0x30),       # after the x/y move it stays
    ("x_not_parked", 0x4C69D7, 0x28, 0x30),                # with x alone it stays
]


def _u32(value):
    return value & MASK


def _s16(word):
    word &= 0xFFFF
    return word - 0x10000 if word >= 0x8000 else word


BASE = emu.STACK + emu.STACK_SIZE - 0x1000   # machine.call's stack base
# machine.call puts the sentinel at BASE-4*(NARGS+1) and the function's own
# PUSH EBP lands EBP one word below that, so with five arguments:
EBP = BASE - 4 * (NARGS + 2)
X_OUT = EBP - 0x10                     # [EBP-0x10]: unit_target_point's x output
Y_OUT = EBP - 0xC                      # [EBP-0xc]: its y output

INCOMING_EAX = 0                       # machine.call enters with EAX cleared


class CaseFailure(Exception):
    """A run disagrees with the model."""


class Rig:
    """Plants the data tables and the prgfunc slots; replaces every callee
    with a recorder that leaves ECX as it found it."""

    def __init__(self, machine):
        self.machine = machine
        self.log = []
        self.cfg = None
        self.tbl = machine.alloc(0xC00)
        rows = machine.alloc((ROW_COUNT + 2) * ROW_STRIDE)
        self.rows = rows
        self.rows_base = rows
        machine.w32(self.tbl + ROWS_BASE_FIELD, rows)
        machine.w32(self.tbl + ROW_COUNT_FIELD, ROW_COUNT)
        for row in range(ROW_COUNT + 2):
            machine.mu.mem_write(rows + row * ROW_STRIDE + SENTINEL_FIELD, b"\xff\xff")
        machine.w32(DATA_TABLES, self.tbl)
        machine.w32(PRG_COUNT_GLOBAL, PRG_COUNT)
        for index in range(PRG_COUNT + 1):
            victim = PRG_VICTIM_BASE + index * PRG_VICTIM_STEP
            machine.hook(victim, self._prgfunc(index), 1)
            machine.w32(PRG_TABLE + 4 * index, victim)
        self.source = machine.alloc(0x100)
        machine.hook(TARGET_POINT_F, self._target_point, 1)
        machine.hook(UNIT_TARGET_F, self._unit_target, 0)
        machine.hook(MATCH_UNIT_F, self._match_unit, 2)
        machine.hook(SOUND_F, self._sound, 3)
        machine.hook(OVERLAY_F, self._overlay, 6)
        machine.hook(MOVE_ROUTE_F, self._move_route, 3)

    def _prgfunc(self, index):
        def handler(machine):
            self.log.append(("prgfunc", index,
                             _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(machine.mu.reg_read(UC_X86_REG_EDX)),
                             _u32(machine.arg(0)), machine.r32(self.source + 0x28)))
            return self.cfg["prg_answer"]
        return handler

    def _target_point(self, machine):
        x_out = _u32(machine.mu.reg_read(UC_X86_REG_EDX))
        y_out = _u32(machine.arg(0))
        self.log.append(("target_point", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                         x_out, y_out))
        machine.w32(x_out, _u32(self.cfg["pair_x"]))
        machine.w32(y_out, _u32(self.cfg["pair_y"]))
        return self.cfg["pair_found"]

    def _unit_target(self, machine):
        self.log.append(("unit_target", _u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.cfg["unit_answer"]

    def _match_unit(self, machine):
        self.log.append(("match_unit", _u32(machine.arg(0)), _u32(machine.arg(1))))
        return self.cfg["match_answer"]

    def _sound(self, machine):
        self.log.append(("sound", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return 0

    def _overlay(self, machine):
        self.log.append(("overlay", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                         _u32(machine.mu.reg_read(UC_X86_REG_EDX)), machine.arg(0)))
        return 0

    def _move_route(self, machine):
        self.log.append(("move_route", _u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                         *(_u32(machine.arg(index)) for index in range(3))))
        return self.cfg["move_answer"]

    def plant(self, cfg):
        machine = self.machine
        rows_base = self.rows_base if cfg["rows_base"] is None else cfg["rows_base"]
        machine.w32(self.tbl + ROWS_BASE_FIELD, rows_base)
        skill = cfg["skill"]
        if 0 <= skill < ROW_COUNT + 2:
            row = self.rows + skill * ROW_STRIDE
            for field, key in ((PRG1_FIELD, "prg1"), (SND_FIELD, "snd"),
                               (OVL_FIELD, "ovl"), (TGT_SND_FIELD, "tgt_snd")):
                machine.mu.mem_write(row + field, struct.pack("<H", cfg[key] & 0xFFFF))
        machine.w32(self.source + 0x28, ORIG_28)
        machine.w32(self.source + 0x2C, PATH_VALUE)


DEFAULTS = {
    "source": True, "target": 0, "skill": 0, "level": 3, "x": 0, "y": 0, "mode": 0,
    "rows_base": None,          # the rig's own rows block unless a case sets it
    "prg1": -1, "snd": 0, "ovl": 0, "tgt_snd": 0,
    "pair_found": 1, "pair_x": 0x411, "pair_y": 0x422,
    "unit_answer": 0x3A3B3C3D, "prg_answer": 1,
    "match_answer": 0x6E006E01, "move_answer": 0x6F006F02,
}


def plan(rig, cfg):
    """The call log (with ECX where a callee takes it), the final EAX: a
    transcription of the gates, the dispatch and the tail."""
    source = rig.source if cfg["source"] else 0
    events = []
    if not cfg["source"]:
        return {"log": events, "eax": INCOMING_EAX}
    if cfg["skill"] < 0:
        return {"log": events, "eax": INCOMING_EAX}
    rows_base = rig.rows_base if cfg["rows_base"] is None else cfg["rows_base"]
    if cfg["skill"] >= ROW_COUNT or rows_base + cfg["skill"] * ROW_STRIDE == 0:
        # both exits leave the data-tables pointer EAX loaded at 0x4c6950
        return {"log": events, "eax": _u32(rig.tbl)}

    events.append(("target_point", source, X_OUT, Y_OUT))
    events.append(("unit_target", source))
    unit_saved = cfg["unit_answer"]
    target = cfg["target"]
    parked = ORIG_28
    if target or (cfg["x"] and cfg["y"]):
        parked = cfg["mode"]
    if cfg["x"] and not cfg["y"]:
        parked = cfg["x"]
    if target:
        events.append(("match_unit", source, target))
    elif cfg["x"] and cfg["y"]:
        # ECX still holds the source here: nothing reloads it since 0x4c6987
        events.append(("move_route", source, PATH_VALUE, cfg["x"], cfg["y"]))

    prg = _s16(cfg["prg1"])
    if 0 <= prg < PRG_COUNT:
        events.append(("prgfunc", prg, source, cfg["skill"], cfg["level"], parked))
        if cfg["prg_answer"]:
            if _s16(cfg["snd"]) > 0:
                events.append(("sound", _u32(_s16(cfg["snd"])), source))
            if _s16(cfg["tgt_snd"]) > 0:
                events.append(("unit_target", source))
                if cfg["unit_answer"]:
                    events.append(("sound", _u32(_s16(cfg["tgt_snd"])), cfg["unit_answer"]))
            if _s16(cfg["ovl"]) > 0:
                events.append(("unit_target", source))
                if cfg["unit_answer"]:
                    events.append(("overlay", cfg["unit_answer"], _u32(_s16(cfg["ovl"])), 2))

    events.append(("match_unit", source, unit_saved))
    if cfg["pair_found"] and not unit_saved:
        # 0x4c6aa8..b reload ECX with the saved pair's y before this call
        events.append(("move_route", _u32(cfg["pair_y"]), PATH_VALUE,
                       cfg["pair_x"], cfg["pair_y"]))
        return {"log": events, "eax": _u32(cfg["move_answer"])}
    return {"log": events, "eax": _u32(cfg["match_answer"])}


def verify(machine, rig, over):
    """One real call against the model."""
    cfg = {**DEFAULTS, **over}
    rig.cfg = cfg
    rig.plant(cfg)
    want = plan(rig, cfg)
    rig.log.clear()
    eax = machine.call(FUNC, cfg["skill"], cfg["level"], cfg["x"], cfg["y"], cfg["mode"],
                       ecx=rig.source if cfg["source"] else 0, edx=cfg["target"],
                       limit=CALL_LIMIT)
    if rig.log != want["log"]:
        raise CaseFailure(f"call log:\n  got  {rig.log}\n  want {want['log']}")
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"the run stopped at "
                          f"{machine.mu.reg_read(UC_X86_REG_EIP):#x}")
    if machine.mu.reg_read(UC_X86_REG_ESP) != BASE:
        raise CaseFailure(f"ESP came back {machine.mu.reg_read(UC_X86_REG_ESP):#x}, "
                          f"want {BASE:#x}")
    if _u32(eax) != want["eax"]:
        raise CaseFailure(f"eax: got {_u32(eax):#x} want {want['eax']:#x}")
    for offset, expected_value in ((0x28, ORIG_28), (0x2C, PATH_VALUE)):
        got = machine.r32(rig.source + offset)
        if got != expected_value:
            raise CaseFailure(f"source+{offset:#x}: got {got:#x}, "
                              f"want {expected_value:#x}")
    return cfg


class PeCheck:
    """The pristine bytes of game.exe, so a mutation's original is re-checked
    against the file and never against a machine another mutant touched."""

    def __init__(self, exe):
        import pefile
        pe = pefile.PE(str(exe), fast_load=True)
        self.base = pe.OPTIONAL_HEADER.ImageBase
        self.pe = pe

    def check(self, address, original):
        got = self.pe.get_data(address - self.base, 1)
        if bytes(got) != bytes([original]):
            raise SystemExit(f"game.exe has {got.hex()} at {address:08x}, want "
                             f"{original:08x} — the mutation table is stale")


# One case per early exit, a plain run, a charge-up's full sound-and-overlay
# chain, a targeted run that ends in the path move, each way +0x28 is parked,
# the prgfunc index at its bound, the source's sound without a target, a blocked target sound and a refused charge function - together
# every mutant diverges on one of these (the self-check below proves it,
# fixed cases first so `--count 1` reaches each catch).
FIXED = [
    ("source_null", {"source": False}),
    ("skill_negative", {"skill": -1}),
    ("skill_past_count", {"skill": ROW_COUNT}),
    ("row_null", {"rows_base": 0, "skill": 0}),
    ("plain_run", {}),
    ("charge_runs", {"skill": 1, "prg1": 2, "level": 7}),
    ("sound_and_overlay", {"skill": 2, "prg1": 3, "snd": 5, "ovl": 4, "tgt_snd": 6}),
    ("targeted_move", {"target": TGT_VALUE, "unit_answer": 0, "mode": 0xAB,
                       "skill": 2, "prg1": 2}),
    ("moved_to_x_y", {"x": 0x999, "y": 0x333, "mode": 0xCD, "prg1": 1}),
    ("x_alone", {"x": 0x999, "mode": 0xCD, "prg1": 1}),
    ("x_alone_over_a_target", {"target": TGT_VALUE, "x": 0x999, "mode": 0xCD, "prg1": 1}),
    ("prgfunc_at_bound", {"skill": 2, "prg1": PRG_COUNT}),
    ("source_sound_without_target", {"prg1": 0, "snd": 5, "ovl": 4, "tgt_snd": 6,
                                     "unit_answer": 0}),
    ("target_sound_blocked", {"tgt_snd": 6, "unit_answer": 0,
                              "pair_found": 0, "skill": 1, "prg1": 1}),
    ("prg_refused", {"prg1": 1, "prg_answer": 0, "snd": 5}),
]


def random_case(rng):
    """Both bounds around their failing values, negative and absent fields,
    the target present or not, and every answer of either shape."""
    return {
        "source": rng.choice([True, True, True, False]),
        "target": rng.choice([0, 0, TGT_VALUE, rng.randrange(1 << 32)]),
        "skill": rng.choice([-2, -1, 0, 0, 1, 2, ROW_COUNT, ROW_COUNT + 1,
                             rng.randrange(-(1 << 31), 1 << 31)]),
        "level": rng.choice([0, 1, 7, rng.randrange(1 << 32)]),
        "x": rng.choice([0, 0, 0x999, rng.randrange(1 << 32)]),
        "y": rng.choice([0, 0, 0x333, rng.randrange(1 << 32)]),
        "mode": rng.randrange(256),
        "prg1": rng.choice([-1, -1, 0, 1, PRG_COUNT - 1, PRG_COUNT, PRG_COUNT + 1, 300]),
        "snd": rng.choice([0, 0, -1, 5, 0x7FFF]),
        "ovl": rng.choice([0, 0, -2, 4]),
        "tgt_snd": rng.choice([0, 0, -1, 6]),
        "pair_found": rng.getrandbits(1),
        "pair_x": rng.randrange(1 << 32),
        "pair_y": rng.randrange(1 << 32),
        "unit_answer": rng.choice([0, 0, 0x3A3B3C3D, rng.randrange(1 << 32)]),
        "prg_answer": rng.choice([0, 1, 1, 2]),
        "match_answer": rng.choice([0, rng.randrange(1 << 32)]),
        "move_answer": rng.choice([0, rng.randrange(1 << 32)]),
    }


def probe(exe, address, broken, over):
    """One fresh emulator bent at a mutation's byte, run one case against the
    stock model. A mutant that faults (reading through a null unit, say) has
    diverged too."""
    mutant = emu.Emu(str(exe))
    mrig = Rig(mutant)
    mutant.mu.mem_write(address, bytes([broken]))
    try:
        verify(mutant, mrig, over)
        return False
    except (CaseFailure, RuntimeError):
        return True


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--seed", type=int, default=20261229)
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
        try:
            verify(machine, rig, over)
        except CaseFailure as err:
            raise SystemExit(f"fixed case {name} failed: {err}") from None
    made = len(FIXED)
    rng = random.Random(args.seed)
    while made < args.count:
        try:
            verify(machine, rig, random_case(rng))
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {args.seed}, case {made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} unit_cast_remote")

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