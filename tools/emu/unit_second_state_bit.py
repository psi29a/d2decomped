# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00639e30 (unit_second_state_bit) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python unit_second_state_bit.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00639e30

FUN_00639e30 (`0x639e30..0x639e8d`, 95 bytes) takes three stack words cleaned by
the callee (`ret 0xc`): the unit at `[esp+8]`, a signed state index at
`[esp+12]` and a flag at `[esp+16]`. `FUN_00625be0(unit)` answers 0 without a
unit, without a stat block at `[unit+0x5c]`, or without bit `0x80000000` in the
block's `+0x10`; otherwise it adds `(nstates + 31) >> 5` dwords to `[sb+0x58]`,
which is where the unit's second state bitmap starts (states.md). For a state
below `nstates` (`[0x744304]+0xc4`) and at or above 0, the dword at that base
plus `4 * (state >> 5)` gets

- `|= SET[state & 31]` when the flag is nonzero, with the one-hot table at
  `0x6ce268`, or
- `&= CLR[state & 31]` otherwise, with the complementary table at `0x6ce2e8`,

and then `FUN_0064c040(unit)` runs on both branches. The answer itself is not
used by any of the callers (XrefsTo 2026-12-14: 18 call sites in 17 functions,
including d2d_skill_passive_refresh and the put_state helpers).

## The oracle

Cases build their own unit, stat block and second-bitmap page with `nstates`
set to 66 at `[0x744304]+0xc4`, then run the real code: `FUN_00625be0` is pure
pointer arithmetic on the fake block and runs for real; only `FUN_0064c040` is
hooked, recording the unit it was handed and answering a distinct value per
call. The two mask tables are read live from game data, not transcribed. A
fixed list covers each gate (null unit, no stat block, no flag bit), both ends
of the range check (-1 and `nstates`), group transitions (31 to 32) and both
flag paths; random cases draw valid states mostly with the skip reasons as a
minority. Per case verify snapshots the page before the call, computes the
expected dword from the inputs, then compares: one and only that dword may
change, the notify log holds the unit when the gates passed and nothing
otherwise.

`--mutation-check` plants each defect as an expectation flip, checked against
the fixed list first so `--count 1` still reaches it: `bounds_ignored`,
`negative_state_allowed`, `dword_group_is_bit`, `or_and_swapped`,
`set_mask_off_by_one`, `notify_on_set_only`, `notify_skipped`.

`d2d` has no counterpart of this function (not compared).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x639E30
GETTER2 = 0x625BE0         # second-bitmap start; runs for real, no hook needed
NOTIFY = 0x64C040          # FUN_0064c040: hooked, records the unit, answers a distinct value
STATES_TABLE = 0x744304    # the data pointer FUN_00625be0 and FUN_00639e30 read
SET_TABLE = 0x6CE268       # one-hot mask per state bit, set path
CLR_TABLE = 0x6CE2E8       # complementary masks, clear path
NSTATES = 66               # fake [STATES_TABLE]+0xc4; states 0..65 live in groups 0..2
BM_WORDS = (NSTATES + 31) // 32          # dwords of each unit bitmap
REGION_WORDS = BM_WORDS + 8              # the page under test plus slack for wrong-group writes
CALL_LIMIT = 2000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.notify = []           # pointers handed to FUN_0064c040

    def install(self):
        m = self.machine

        def notify(e):
            self.notify.append(_u32(e.arg(0)))
            return 0x1000 + len(self.notify)     # distinct per call; the caller ignores it

        m.hook(NOTIFY, notify, 1)


def globals_setup(machine):
    """One fake data pointer with nstates, and the two mask tables read live."""
    table = _u32(machine.alloc(0xD0))               # the real one is read up to +0xc4
    machine.w32(STATES_TABLE, table)
    machine.w32(table + 0xC4, NSTATES)
    set_masks = [machine.r32(SET_TABLE + 4 * i) for i in range(32)]
    clr_masks = [machine.r32(CLR_TABLE + 4 * i) for i in range(32)]
    return set_masks, clr_masks


# (reason, state, flag): the skip reasons cover the null unit, the missing stat
# block and the missing flag bit; then both ends of the range check (-1 and
# nstates), the group transition 31 -> 32, and both flag paths.
FIXED = (
    ("unit_null", 5, 1), ("no_sb", 5, 1), ("no_flag", 5, 1),
    ("ok", -1, 1), ("ok", NSTATES, 1),
    ("ok", 0, 1), ("ok", NSTATES - 1, 1),
    ("ok", 31, 1), ("ok", 32, 1),
    ("ok", NSTATES - 1, 0), ("ok", 1, 0),
)


def build(machine, seed, set_masks=()):
    """One unit (or a broken stand-in for it) plus its second-bitmap page."""
    rng = random.Random(seed)
    if rng.random() < 0.2:
        reason = rng.choice(("unit_null", "no_sb", "no_flag", "oor_high", "oor_low"))
    else:
        reason = "ok"

    state = rng.randrange(NSTATES) if reason == "ok" else \
        (NSTATES if reason == "oor_high" else (-1 if reason == "oor_low" else rng.randrange(256)))
    flag = rng.randrange(2)
    return make_case(machine, reason, state, flag, seed, set_masks)


def verify(machine, rig, cfg, claim=None, set_masks=(), clr_masks=()):
    rig.notify.clear()

    unit, sb, page = cfg["unit"], cfg["sb"], cfg["page"]
    state = cfg["state"]                         # the raw signed index the call gets

    gate = unit is not None and sb is not None and cfg["flag_bit"] & 0x80000000 \
        and 0 <= state < NSTATES
    if claim == "bounds_ignored" and state >= NSTATES:
        gate = True
    if claim == "negative_state_allowed" and state < 0:
        gate = True

    # the expected dword is computed from the inputs and a snapshot, before the call
    target_off = BM_WORDS * 4 + (state & 31 if claim == "dword_group_is_bit" else max(state >> 5, 0)) * 4
    mask_index = (state >> 5 & 31) if claim == "dword_group_is_bit" else state & 31
    if claim == "set_mask_off_by_one":
        mask_index = (mask_index + 1) % 32
    before = machine.read(page, REGION_WORDS * 4) if page is not None else b""
    word = None
    if gate:
        old = int.from_bytes(before[target_off:target_off + 4], "little")
        if cfg["flag"]:                           # the flag nonzero sets the bit with the SET table
            word = old | clr_masks[mask_index] if claim == "or_and_swapped" else old | set_masks[mask_index]
        else:                                     # zero clears with the CLR table
            word = old | set_masks[mask_index] if claim == "or_and_swapped" else old & clr_masks[mask_index]

    machine.call(FUNC, _u32(unit) if unit is not None else 0,
                 _u32(state) if state < 0 else state, _u32(cfg["flag"]), limit=CALL_LIMIT)

    want_notify = []
    if gate:
        want_notify = [_u32(unit)]
        if (claim == "notify_on_set_only" and not cfg["flag"]) or claim == "notify_skipped":
            want_notify = []
    if rig.notify != want_notify:
        raise CaseFailure(f"notify calls {rig.notify} want {want_notify}")

    after = machine.read(page, REGION_WORDS * 4) if page is not None else b""
    for i in range(REGION_WORDS):               # only the target dword may change
        idx = 4 * i
        if i == (target_off // 4 if gate else -1):
            got_word = int.from_bytes(after[idx:idx + 4], "little")
            if word is not None and got_word != _u32(word):
                raise CaseFailure(f"target dword holds {got_word:08x} want {_u32(word):08x}")
        elif before[idx:idx + 4] != after[idx:idx + 4]:
            raise CaseFailure(f"dword {i} changed without a write here")


def make_case(machine, reason, state, flag, seed, set_masks=()):
    """A deterministic unit/stat-block/page for one (reason, state, flag)."""
    rng = random.Random(seed)
    unit = sb = page = None
    flag_bit = 0x80000000 if reason in ("ok", "no_sb") else 0
    if reason == "no_flag":
        flag_bit = 0
    if reason != "unit_null":
        unit = _u32(machine.alloc(0x60))
    if reason not in ("unit_null", "no_sb"):
        sb = _u32(machine.alloc(0x100))
        machine.w32(unit + 0x5C, sb)
        machine.w32(sb + 0x10, flag_bit)
        page = _u32(machine.alloc(REGION_WORDS * 4))
        for i in range(REGION_WORDS):            # distinct junk per dword
            machine.w32(page + 4 * i, rng.randrange(1, 1 << 32))
        if reason == "ok" and set_masks:         # the target word must show the write
            target = page + BM_WORDS * 4 + 4 * max(state >> 5, 0)
            mask = set_masks[state & 31] if state >= 0 else 0
            machine.w32(target, (~mask & 0xFFFFFFFF) if flag else mask)
        machine.w32(sb + 0x58, page)
    return {"unit": unit, "sb": sb, "page": page, "flag_bit": flag_bit,
            "state": state, "flag": flag, "reason": reason}


def fixed_cases(machine, set_masks=()):
    """The deterministic cases, one per gate, both ends of the range check and both flags."""
    return [make_case(machine, reason, state, flag, 7_000_000 + index, set_masks)
            for index, (reason, state, flag) in enumerate(FIXED)]


def run_case(machine, rig, cfg, claim, set_masks, clr_masks):
    try:
        verify(machine, rig, cfg, claim=claim, set_masks=set_masks, clr_masks=clr_masks)
    except CaseFailure as err:
        raise SystemExit(f"case failed (state {cfg['state']}, flag {cfg['flag']}): {err}") from None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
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
    set_masks, clr_masks = globals_setup(machine)

    fixed = fixed_cases(machine, set_masks)
    seed = args.seed
    for cfg in fixed:
        run_case(machine, rig, cfg, None, set_masks, clr_masks)
    made = len(fixed)
    while made < args.count:
        cfg = build(machine, seed + made)
        try:
            verify(machine, rig, cfg, set_masks=set_masks, clr_masks=clr_masks)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_00639e30 unit_second_state_bit")

    if args.mutation_check:
        claims = ("bounds_ignored", "negative_state_allowed", "dword_group_is_bit",
                  "or_and_swapped", "set_mask_off_by_one", "notify_on_set_only",
                  "notify_skipped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 60:     # fixed list first, then random probes
                if probe < len(fixed):
                    cfg = fixed[probe]
                else:
                    cfg = build(machine, args.seed + 9000 + probe)
                try:
                    verify(machine, rig, cfg, claim=claim, set_masks=set_masks, clr_masks=clr_masks)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_00639e30.{claim}")
        print("mutants ok")


if __name__ == "__main__":

    main()