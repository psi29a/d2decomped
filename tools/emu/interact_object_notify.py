# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005bf0c0 (interact object notify) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python interact_object_notify.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005bf0c0

FUN_005bf0c0 takes ECX a record pointer and EDX the unit, with one stack argument at
[ebp+8] whose +0xc word becomes an interaction id (−1 when that pointer is null). It
runs only while the unit is non-null and its first dword is zero. A busy player
(FUN_00535060) fetches the live interaction record through FUN_00554d00; a missing
record, one whose word is not 2 or whose second word is not 0x10b aborts the whole
function. With such a record it clears the interaction (FUN_00554190), rebuilds the
scroll skill counts and emits message row 0x3b3 of table 0x6e2fe4 as an scmd 0x77 with
subtype 0x11. The tail then runs unless that abort fired: it sets a new interaction
(type 4, id from the stack argument) through FUN_00554120, emits message row 0x3c1 as
subtype 0x15 and rebuilds the counts once more. XrefsTo for the entry came back empty
(measured 2026-12-10) and every path returns zero.

The oracle hooks all seven callees with their real stack cleanups (the busy check,
record fetch and scmd builder take none; the reset one, the setter three) plus both
message builds, and checks each tuple against the model below; mutants cover the word
gate, both record-word tests, the busy gate, the id derivation and the message rows.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5BF0C0
PLAYER_BUSY = 0x535060
REC_GET = 0x554D00
RESET_INTERACT = 0x554190
REBUILD_COUNTS = 0x55FA40
MSG_BUILD = 0x5531C0
SCMD_EMIT = 0x53CAB0
SET_INTERACT = 0x554120
MSG_TABLE = 0x6E2FE4
ROW_A = 0x3B3
ROW_B = 0x3C1
SUBTYPE_A = 0x11
SUBTYPE_B = 0x15
CALL_LIMIT = 800


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _s32(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.busy = []
        self.recs = []
        self.resets = []
        self.rebuilds = []
        self.msgs = []
        self.emits = []
        self.sets = []
        self.busy_val = 1
        self.rec_ptr = 0

    def install(self):
        m = self.machine

        def on_busy(e):
            self.busy.append(_u32(m.mu.reg_read(UC_X86_REG_ECX)))
            return _s32(self.busy_val) & 0xFFFFFFFF

        def on_rec_get(e):
            self.recs.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                              _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return _u32(self.rec_ptr)

        def on_reset(e):
            self.resets.append(_u32(e.arg(0)))
            return 0

        def on_rebuild(e):
            self.rebuilds.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                                  _u32(m.mu.reg_read(UC_X86_REG_EDX))))
            return 0

        def on_msg(e):
            row = _u32(e.arg(0))
            self.msgs.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)),
                              _u32(m.mu.reg_read(UC_X86_REG_EDX)), row))
            return (0x900 + row) & 0xFFFFFFFF

        def on_emit(e):
            edx = _u32(m.mu.reg_read(UC_X86_REG_EDX))
            self.emits.append((_u32(m.mu.reg_read(UC_X86_REG_ECX)), edx & 0xFF))
            return 0

        def on_set(e):
            self.sets.append((_u32(e.arg(0)), _u32(e.arg(1)), _s32(e.arg(2))))
            return 0

        m.hook(PLAYER_BUSY, on_busy, 0)
        m.hook(REC_GET, on_rec_get, 0)
        m.hook(RESET_INTERACT, on_reset, 1)
        m.hook(REBUILD_COUNTS, on_rebuild, 0)
        m.hook(MSG_BUILD, on_msg, 1)
        m.hook(SCMD_EMIT, on_emit, 0)
        m.hook(SET_INTERACT, on_set, 3)


def expected(cfg, claim=None):
    """(busy, recs, resets, rebuilds, msgs, emits, sets); the return is always 0."""
    unit = _u32(cfg["unit"])
    rec_arg = _u32(cfg["rec_arg"])
    gate_open = (cfg["unit"] != 0 and cfg["word0"] == 0) or claim == "word_gate_inverted"
    if not gate_open:
        return [], [], [], [], [], [], []
    busy_calls = [unit]
    rec_calls, resets, rebuilds = [], [], []
    msgs, emits, sets = [], [], []
    # A busy player fetches the interaction record; a null or mismatching
    # record aborts the function before the tail runs. `rec_never_asked`
    # models a world where its answer counts as null even when it was asked.
    if cfg["busy"] or claim == "busy_gate_open":
        rec_calls = [(rec_arg, unit)]
        w0, w4 = cfg["rec_w0"], cfg["rec_w4"]
        if claim == "record_w0_included":
            w_ok = w0 in (2, 3) and w4 == 0x10B
        elif claim == "record_w4_any":
            w_ok = w0 == 2
        else:
            w_ok = w0 == 2 and w4 == 0x10B
        if not (cfg["have_rec"] and w_ok) or claim == "rec_never_asked":
            return busy_calls, rec_calls, resets, rebuilds, msgs, emits, sets
        resets = [unit]
        rebuilds.append((rec_arg, unit))
        msgs.append((unit, MSG_TABLE, ROW_A))
        emits.append(((0x900 + ROW_A) & 0xFFFFFFFF, SUBTYPE_A))
    row_b = ROW_A if claim == "row_b_wrong" else ROW_B
    tail_id = _s32(cfg["id_alt"]) if claim == "id_from_word4" else _s32(cfg["arg_id"])
    sets.append((unit, 4, tail_id))
    msgs.append((unit, MSG_TABLE, row_b))
    emits.append(((0x900 + row_b) & 0xFFFFFFFF, SUBTYPE_B))
    rebuilds.append((rec_arg, unit))
    return busy_calls, rec_calls, resets, rebuilds, msgs, emits, sets


def make_case(machine, seed):
    rng = random.Random(seed)
    unit = _u32(machine.alloc(16))
    rec_arg = _u32(machine.alloc(16))
    arg_id = rng.randrange(-50, 90)
    machine.w32(rec_arg + 0xC, _u32(arg_id))
    machine.w32(rec_arg + 0x10, _u32(0x777))
    word0 = rng.choice([0, 0, rng.randrange(1, 5)])
    machine.w32(unit, word0)
    have_rec = rng.randrange(4) != 0
    rec_ptr = _u32(machine.alloc(8)) if have_rec else 0
    w0 = rng.choice([2, 2, rng.randrange(0, 4)])
    w4 = rng.choice([0x10B, 0x10B, rng.randrange(0, 0x200)])
    if rec_ptr:
        machine.w32(rec_ptr, w0)
        machine.w32(rec_ptr + 4, w4)
    return dict(unit=unit, word0=word0, rec_arg=rec_arg, have_rec=have_rec,
                rec_ptr=rec_ptr, rec_w0=w0, rec_w4=w4, arg_id=arg_id, id_alt=0x777,
                busy=rng.randrange(2) != 0)


def verify(machine, rig, cfg, claim=None):
    want = expected(cfg, claim)
    for lst in (rig.busy, rig.recs, rig.resets, rig.rebuilds, rig.msgs,
                rig.emits, rig.sets):
        lst.clear()
    rig.busy_val = 1 if cfg["busy"] else 0
    rig.rec_ptr = _u32(cfg["rec_ptr"]) if cfg["have_rec"] else 0
    got = machine.call(FUNC, _u32(cfg["rec_arg"]), 0, 0, 0, 0, ecx=_u32(cfg["rec_arg"]),
                       edx=_u32(cfg["unit"]), limit=CALL_LIMIT)
    if list(rig.busy) != want[0] or list(rig.recs) != want[1] \
            or list(rig.resets) != want[2] or list(rig.rebuilds) != want[3]:
        raise CaseFailure(f"calls busy={list(rig.busy)} recs={list(rig.recs)} "
                          f"resets={list(rig.resets)} rebuilds={list(rig.rebuilds)}")
    if list(rig.msgs) != want[4] or list(rig.emits) != want[5] \
            or list(rig.sets) != want[6]:
        raise CaseFailure(f"tail msgs={list(rig.msgs)} emits={list(rig.emits)} "
                          f"sets={list(rig.sets)}")
    if got != 0:
        raise CaseFailure(f"eax=0x{got:08x} want 0 (every path returns zero)")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261223)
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
    rig.install()

    made = 0
    seed = args.seed
    while made < args.count:
        cfg = make_case(machine, seed + made)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005bf0c0 interact_object_notify")

    if args.mutation_check:
        claims = ("word_gate_inverted", "record_w0_included", "record_w4_any",
                  "busy_gate_open", "rec_never_asked", "id_from_word4",
                  "row_b_wrong")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005bf0c0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()