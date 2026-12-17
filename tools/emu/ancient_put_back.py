# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0058bec0 (ancient_put_back) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python ancient_put_back.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0058bec0

FUN_0058bec0 (`0x58bec0..0x58bf39`, plain RET) puts one made Ancient of the
Rite of Passage back. The sweep that calls it, FUN_0058c000 (quests-act5.md
"The Ancients still made are removed", d2d `World::rite_put_back`), passes the
game pointer through in EBX and an Ancient id from its +0x20 table in EDI; the
function takes both from the registers, so one entry carries no stack argument.

1. `FUN_00552f60(game, type, id)` (RET 4) finds the Ancient by its record: the
   call has no pushes, and the frame arithmetic lands the callee's first stack
   word on this function's saved-EDI slot, so the id travels through that slot
   (find reads `[its EBP+8]` = the caller's `[F-0x2c]`). A miss answers 0 and
   the return is 0.
2. `FUN_00639df0(unit, 0x36)` (RET 8, the state test) asks whether the Ancient
   carries global state 0x36. When it does, `FUN_005544b0(unit, 0)` runs: it
   clears that state (unit_set_state_checked at its head) and detaches the
   unit's +0x80 link through FUN_00553010 / FUN_0057ccb0. Its answer is unused.
3. `unit_room(unit)` (FUN_00620bb0, RET 4). A zero room skips the rest and the
   return is 1.
4. The mode record for mode 12: `FUN_005a7e60(unit, 0xc, &buf)` builds it on a
   12-word stack buffer (its answer unused), then `FUN_005a7c20(game, &buf, 1)`
   (RET 0xc) runs it — the same pair run_class_matched_monsters_in_act_rooms
   uses (names.tsv 00573c00).
5. A second `unit_room(unit)` call site pushes three words (the id, 1, the
   unit) at an RET-4 function; the two extra words stay on the stack and the
   next call reads them: `FUN_0061a270(room, x=1, y=id)` pushes a node onto the
   room's +0x18 event list (drlg.md:1879) with those leftover words as its
   second and third arguments.
6. `FUN_00623830(unit)` detaches the map (item_unit_free's wording), then
   `FUN_0064c370(unit)` removes it from the room; both answers unused except
   the last one's upper word, which survives into the return: the exit is
   `MOV AL,1`, so EAX = (that answer & 0xffffff00) | 1. The caller reads the return
   value as a boolean, 1 for a hit and 0 for a miss.

## The oracle

The nine callees are hooked and logged with each argument (the registers for
the two fastcalls), the scripted answers keyed per call, and the model computes
the log and the answer including both stack tricks: the id read back out of the
saved-EDI slot by find, and the leftover words read as the room event's x and y.
The buffer address in step 4 is predicted from the frame (entry ESP minus 0x24; machine.call's base minus 0x28).

`--mutation-check` flips one prediction per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d: `World::rite_put_back` covers the sweep; this per-entry
helper is not ported as one function.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x58BEC0
FIND = 0x552F60                # FUN_00552f60(game, type, id): RET 4
UNMAKE = 0x5544B0              # FUN_005544b0(unit, 0) fastcall: plain RET
STATE_TEST = 0x639DF0          # FUN_00639df0(unit, state): RET 8
UNIT_ROOM = 0x620BB0           # unit_room: RET 4 (the second site pushes three words)
MODE_BUILD = 0x5A7E60          # FUN_005a7e60(unit, mode, &ctx): RET 0xc
MODE_RUN = 0x5A7C20            # FUN_005a7c20(game, &ctx, flag): RET 0xc
ROOM_EVENT = 0x61A270          # FUN_0061a270(room, x, y): RET 0xc
LEAVE_MAP = 0x623830           # FUN_00623830(unit): RET 4
ROOM_REMOVE = 0x64C370         # FUN_0064c370(unit): RET 4
STATE_ID = 0x36                # the global state the Ancient may carry
MADE_MODE = 0xC                # the mode the record carries back
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.answers = {}                # each hook's answers, per case
        self.room_calls = 0              # which unit_room call this is

    def install(self):
        m = self.machine

        def find(e):
            self.log.append(("find", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX)), _u32(e.arg(0))))
            return _u32(self.answers["find"])

        def unmake(e):
            self.log.append(("unmake", _u32(e.mu.reg_read(UC_X86_REG_ECX)),
                             _u32(e.mu.reg_read(UC_X86_REG_EDX))))
            return _u32(self.answers["unmake"])

        def state_test(e):
            self.log.append(("state", _u32(e.arg(0)), _u32(e.arg(1))))
            return _u32(self.answers["state"])

        def room(e):
            answer = self.answers["room"][min(self.room_calls, len(self.answers["room"]) - 1)]
            self.room_calls += 1
            self.log.append(("room", _u32(e.arg(0))))
            return _u32(answer)

        def mode_build(e):
            self.log.append(("mode_build", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _u32(self.answers["mode_build"])

        def mode_run(e):
            self.log.append(("mode_run", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return _u32(self.answers["mode_run"])

        def room_event(e):
            self.log.append(("room_event", _u32(e.arg(0)), _u32(e.arg(1)), _u32(e.arg(2))))
            return 0

        def leave_map(e):
            self.log.append(("leave", _u32(e.arg(0))))
            return _u32(self.answers["leave"])

        def room_remove(e):
            self.log.append(("room_remove", _u32(e.arg(0))))
            return _u32(self.answers["room_remove"])

        m.hook(FIND, find, 1)
        m.hook(UNMAKE, unmake, 0)
        m.hook(STATE_TEST, state_test, 2)
        m.hook(UNIT_ROOM, room, 1)
        m.hook(MODE_BUILD, mode_build, 3)
        m.hook(MODE_RUN, mode_run, 3)
        m.hook(ROOM_EVENT, room_event, 3)
        m.hook(LEAVE_MAP, leave_map, 1)
        m.hook(ROOM_REMOVE, room_remove, 1)


def build(machine, seed, **overrides):
    """A game word, an Ancient id and the scripted answers' shapes."""
    rng = random.Random(seed)
    cfg = {"game": _u32(machine.alloc(0x40)),
           "id": rng.choice((475, 0x1DB, rng.randrange(0x8000, 0xFFFF))),
           "state": rng.choice((0, 1)),
           "roomless": rng.random() < 0.2,
           "room_two": _u32(machine.alloc(0x10)),
           "mode_build": rng.choice((0, 7)),
           "mode_run": rng.choice((0, 9)),
           "leave": rng.choice((0, 5)),
           "room_remove": rng.choice((0, 0x2A9F3B00))}
    cfg.update(overrides)
    return dict(cfg, id_word=_u32(cfg["id"]),
                found_word=_u32(machine.alloc(0x80)) if not cfg.get("miss") else 0)


def arm(rig, cfg):
    """Scripted answers for this case."""
    rig.room_calls = 0
    room_one = 0 if cfg.get("roomless") else _u32(cfg["room_two"])
    rig.answers = {
        "find": _u32(cfg["found_word"]),
        "unmake": _u32(0x1234ABCD),
        "state": _u32(cfg["state"]),
        "room": [_u32(room_one), _u32(cfg["room_two"])],
        "mode_build": _u32(cfg["mode_build"]),
        "mode_run": _u32(cfg["mode_run"]),
        "leave": _u32(cfg["leave"]),
        "room_remove": _u32(cfg["room_remove"]),
    }


def expected(machine, cfg, claim):
    """The call log and the answer."""
    game = _u32(cfg["game"])
    anc = _u32(cfg["id_word"])
    log = [("find", game, 1, anc)]
    if cfg.get("miss"):
        return log, 1 if claim == "miss_returns_one" else 0
    found = _u32(cfg["found_word"])
    if claim != "state_call_skipped":
        log.append(("state", found, STATE_ID))
        if _u32(cfg["state"]) or claim == "unmake_without_state":
            log.append(("unmake", found, 0))
    r1 = 0 if cfg.get("roomless") else _u32(cfg["room_two"])
    log.append(("room", found))
    goes_on = r1 or claim == "roomless_full_work"
    if goes_on:
        ctx = emu.STACK + emu.STACK_SIZE - 0x1000 - 0x28
        mode = MADE_MODE if claim != "mode_wrong_value" else 0x64
        log.append(("mode_build", found, mode, ctx))
        log.append(("mode_run", game, ctx, 1))
        r2 = _u32(cfg["room_two"])
        log.append(("room", found))
        x, y = (0, 0) if claim == "event_coords_zeroed" else (1, anc)
        log.append(("room_event", r2, x, y))
        log.append(("leave", found))
        log.append(("room_remove", found))
    answer = (_u32(cfg["room_remove"]) & 0xFFFFFF00) | 1 if goes_on else 1
    return log, _u32(answer)


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    want_log, want_ret = expected(machine, cfg, claim or "")
    ret = _u32(machine.call(FUNC, regs={"ebx": _u32(cfg["game"]), "edi": _u32(cfg["id_word"])},
                            limit=CALL_LIMIT))
    if ret != want_ret:
        raise CaseFailure(f"return: got {ret:#x} want {want_ret:#x}")
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    return False


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("found_none", {"miss": True}),
    ("state_present_unmake", {"state": 1, "room_remove": 0x2A9F3B00}),
    ("state_absent_no_unmake", {"state": 0, "room_remove": 0x7700FF00}),
    ("roomless_found", {"roomless": True, "state": 1}),
    ("full_path", {"state": 1, "room_remove": 0xDEADBEEF}),
)

CLAIMS = ("miss_returns_one", "state_call_skipped", "unmake_without_state",
          "roomless_full_work", "mode_wrong_value", "event_coords_zeroed")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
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

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 902_331 + index * 73, **over)
        arm(rig, cfg)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(rig, cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0058bec0 ancient_put_back")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                cfg = dict(fixed[probe][1]) if probe < len(fixed) else build(machine, seed + 7000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0058bec0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()