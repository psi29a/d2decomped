# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a2e00 (copies an object's shifted secondary damage words onto a holder) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python secondary_damage_apply.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a2e00

FUN_005a2e00 takes an owner-ish pointer in ECX and a holder P in EDX, two unused
stack arguments, `ret 8`. Gates in order: P non-null; [P] word equals 3; the stat
read FUN_00625480(P, 0x16, 0) (kMaxDamage, d2s_items.hpp's StatId) answers above
zero signed; then FUN_00552fd0(owner, P) returns an object X whose +4 word equals
0x10f. When the gates hold it reads the object's secondary damage words with
FUN_00625480(X, 0x17, 0) and (X, 0x18, 0), shifts each left by 8, subtracts 0x100,
adds them to the holder's current kMinDamage / kMaxDamage values (the 0x15 read at
the top), clamps any negative result to zero and writes both back with
FUN_00627260(P, stat, value, 0).

The oracle hooks the three callees, keeps a per-(unit, stat) value table for the
getter and checks each call tuple in order: which getters ran, with which unit,
stat and layer; the fetch's registers; the two setters' (P, stat, clamped value, 0).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A2E00
GET_STAT = 0x625480
FETCH = 0x552FD0
SET_STAT = 0x627260

M32 = 0xFFFFFFFF
TYPE_WORD = 3
OBJ_FIELD = 0x10F
CALL_LIMIT = 50_000    # emu_start counts instructions; this path runs long


class CaseFailure(Exception):
    pass


def s32(value):
    value &= M32
    return value - (1 << 32) if value & 0x80000000 else value


def shifted_add(base, delta):
    """(base + (delta << 8) - 0x100) as the x86 sees it, negative results clamped."""
    raw = s32((base + ((delta << 8) & M32) - 0x100) & M32)
    return raw if raw >= 0 else 0


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.gets = []
        self.fetches = []
        self.sets = []
        self.vals = {}          # (unit, stat) -> synthetic getter answer
        self.fetch_result = 0

    def set_val(self, unit, stat, value):
        self.vals[(unit, stat)] = value


def install(machine, rig):
    def on_get(e):
        key = (e.arg(0), e.arg(1))
        rig.gets.append(key + (e.arg(2),))
        return rig.vals.get(key, 0)

    def on_fetch(e):
        rig.fetches.append((e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        return rig.fetch_result

    def on_set(e):
        rig.sets.append((e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    machine.hook(GET_STAT, on_get, 3)
    machine.hook(FETCH, on_fetch, 0)
    machine.hook(SET_STAT, on_set, 4)


def gates(cfg, claim=None):
    """(type_ok, positive_ok) for the holder-side gates under a claim."""
    if cfg.get("p_null"):
        return (False, False)
    type_ok = cfg["word"] == TYPE_WORD or claim == "type_word_ignored"
    positive_ok = cfg["v16"] > 0 or claim == "positive_gate_ignored"
    return (type_ok, positive_ok)


def model(cfg, claim=None):
    """(gets, fetches, sets) the real run should produce; sets None when none happen."""
    p, owner = cfg["p"], cfg["owner"]
    gets = [(p, 0x15, 0), (p, 0x16, 0)]
    type_ok, positive_ok = gates(cfg, claim)
    if not type_ok:
        return ([], [], None)
    if not positive_ok:
        return (gets, [], None)
    fetches = [(owner, p)]
    obj_ok = cfg["obj_field"] == OBJ_FIELD or claim == "obj_field_ignored"
    if cfg.get("fetch_zero") or not obj_ok:
        return (gets, fetches, None)
    gets += [(cfg["x"], 0x17, 0), (cfg["x"], 0x18, 0)]
    sets = [(p, 0x15, shifted_add(cfg["v15"], cfg["x17"]), 0),
            (p, 0x16, shifted_add(cfg["v16"], cfg["x18"]), 0)]
    if claim == "no_clamp":
        def raw(b, d):
            return s32((b + ((d << 8) & M32) - 0x100) & M32) & M32
        sets = [(p, 0x15, raw(cfg["v15"], cfg["x17"]), 0), (p, 0x16, raw(cfg["v16"], cfg["x18"]), 0)]
    if claim == "secondary_ids_swapped":
        gets[2], gets[3] = (cfg["x"], 0x18, 0), (cfg["x"], 0x17, 0)
    return (gets, fetches, sets)


def wire(machine, rig, cfg):
    p = 0 if cfg.get("p_null") else machine.alloc(16)
    owner = machine.alloc(16)
    x = 0 if cfg.get("fetch_zero") else machine.alloc(16)
    if p:
        machine.mu.mem_write(p, struct.pack("<I", cfg["word"] & M32))
    if x:
        machine.mu.mem_write(x + 4, struct.pack("<I", cfg["obj_field"] & M32))
    rig.set_val(p, 0x15, cfg["v15"])
    rig.set_val(p, 0x16, cfg["v16"])
    if x:
        rig.set_val(x, 0x17, cfg["x17"])
        rig.set_val(x, 0x18, cfg["x18"])
    rig.fetch_result = x
    cfg.update(p=p, x=x, owner=owner)


def run_and_check(machine, rig, cfg, claim=None):
    want_gets, want_fetches, want_sets = model(cfg, claim)
    rig.gets.clear()
    rig.fetches.clear()
    rig.sets.clear()
    machine.call(FUNC, 0x12345678, 0x9ABCDEF0, ecx=cfg["owner"], edx=cfg["p"],
                 limit=CALL_LIMIT)
    if list(rig.gets) != want_gets:
        raise CaseFailure(f"gets {rig.gets} want {want_gets}")
    if rig.fetches != want_fetches:
        raise CaseFailure(f"fetch {rig.fetches} want {want_fetches}")
    if list(rig.sets) != (want_sets or []):
        raise CaseFailure(f"sets {rig.sets} want {want_sets}")


def make_cfgs():
    rng = random.Random(0x5A2E)
    cfgs = []
    fixed = [dict(word=3, v16=7, obj_field=OBJ_FIELD),
             dict(word=3, v16=-1, obj_field=OBJ_FIELD),
             dict(word=4, v16=7, obj_field=OBJ_FIELD),
             dict(p_null=True, word=3, v16=7, obj_field=OBJ_FIELD),
             dict(word=3, v16=7, obj_field=0x10E),
             dict(word=3, v16=7, obj_field=OBJ_FIELD, fetch_zero=True)]
    for base in fixed:
        for (v15, x17, x18) in ((100, 2, 3), (-1, -1, 0), (-5, 0x4000, 1)):
            cfgs.append({**base, "v15": v15, "x17": x17, "x18": x18})
    while len(cfgs) < 36:
        cfgs.append(dict(word=rng.choice([3, 3, 3, 4, 0x7F]),
                         p_null=rng.randrange(16) == 0,
                         v16=rng.choice([-2, -1, 0, 1, 5, 0x40]),
                         obj_field=rng.choice([OBJ_FIELD, OBJ_FIELD, 0x10E, 0]),
                         fetch_zero=rng.randrange(8) == 0,
                         v15=rng.randrange(-200, 300), x17=rng.randrange(-64, 64),
                         x18=rng.randrange(-64, 64)))
    return cfgs


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261209)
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
    install(machine, rig)

    cfgs = make_cfgs()
    fixed = cfgs[:18]                     # the six bases times the three v15/x17/x18 triples
    # The eighteen fixed configurations always run, whatever --count says.
    cases = [cfgs[i % len(cfgs)] for i in range(max(args.count, len(fixed)))]
    for number, base in enumerate(cases):
        cfg = dict(base)
        wire(machine, rig, cfg)
        try:
            run_and_check(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case {number} failed (cfg {cfg}): {err}") from None
    print(f"ok: {len(cases)} cases for FUN_005a2e00 secondary_damage_apply")

    if args.mutation_check:
        claims = ("type_word_ignored", "positive_gate_ignored", "obj_field_ignored",
                  "no_clamp", "secondary_ids_swapped")
        for claim in claims:
            caught = False
            for base in cfgs:
                cfg = dict(base)
                wire(machine, rig, cfg)
                run_and_check(machine, rig, cfg)          # the witness, without the mutation
                try:
                    run_and_check(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a2e00.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()