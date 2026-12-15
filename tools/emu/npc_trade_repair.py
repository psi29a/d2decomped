# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00579430 (npc_trade_repair) of game.exe 1.14d against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python npc_trade_repair.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00579430

FUN_00579430 (0x579430..0x57950a, 220 bytes, thiscall with ECX = the game and EDX =
the player, three stack words at [EBP+8] NPC unit, [EBP+0xc] a repair flag and
[EBP+0x10] a mode, `RET 0xc`). collision.md (batch 30) frames it as the trade action
and repair refresh an NPC unit runs.

    param_1 = ECX game          param_2 = EDX player
    [EBP+8] = npc unit          [EBP+0xc] = repair flag     [EBP+0x10] = mode

The body, seen in the disassembly of 0x579430..0x57950a (DumpBytes and a Ghidra
decompile on 2026-12-14):

    00579438  MOV ESI,[EBP+8]                      ; the npc; null ends it at once
    0057944c  PUSH &out; MOV EDX,ESI; CALL 00535f10     ; the npc's store record or null
              (null record -> return)
    00579465  [rec+0x1c] = 1;  [rec+0x40] = [npc+0xc]   ; opens the trade, stores the guid
    00579475  CALL 00578b30(game, player, npc, mode)     ; the trade opens
    0057947a  class = [npc+4]; 0x96 / 0x203 / 0xc6 -> return
    00579492  if repair flag and mode == 0 and [rec+0x27] != 0:   ; the restock branch
              [rec+0x27] = 0; CALL 00536d10; CALL 00576980(npc, &rec[+0x20]); [rec+0x20] = 1
    005794cd  CALL 00621000(npc, 1)
    005794d2  if mode == 0: EDX = [npc+0x60]; CALL 00576c30(npc)
              else: CALL 00536c50(npc); if a proxy comes back, CALL 00576c30(npc) on it

The oracle gives the function a synthetic npc and store record, leaves the game object
and player as opaque pointers, and runs game.exe's own code with the seven callees hooked
as recorders. Two observables come out: the ordered list of callees it reaches (which pins
the branch path) and the two unconditional writes to the record (that +0x1c is set to 1 and
+0x40 receives the npc's guid, proving [npc+0xc] was read). A mutant plants one wrong rule in
the model; each is caught when the run disagrees on a case. Checks game.exe only; d2d has no
counterpart yet (store logic lives in rules.hpp).
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

FUNC = 0x579430
NAME = "npc_trade_repair"
GET_RECORD = 0x535F10          # (game, &out) -> the npc's store record or null; cleans one stack word
OPEN_TRADE = 0x578B30          # (game, player, npc, mode); cleans two stack words
RESET_PROXY = 0x536D10         # clears the proxy; cleans one stack word
REFILL_STORE = 0x576980        # refills the store; cleans two stack words
STATE_FLAG = 0x621000          # (npc, 1); cleans two stack words
INV_SCAN = 0x576C30            # thiscall(npc) over an inventory; bare ret
GET_PROXY_INV = 0x536C50       # -> a proxy inventory or null; cleans one stack word
GUID_OFF = 0xC                 # [npc + 0xc] the guid written to record +0x40
CLASS_OFF = 0x4                # [npc + 4] the class the three special values gate on
REC_SIZE = 0x60                # room for +0x1c, +0x20, +0x27 and +0x40
SPECIAL_CLASSES = (0x96, 0x203, 0xC6)


def fixed_cases():
    """Branch shapes; each also drives at least one mutant to disagree with the run."""
    return [
        # ordinary class, no repair, mode 0: rec, trade, state_flag, inv.
        {"npc": True, "rec": True, "class": 0x50, "guid": 0xABCD1234, "repair": 0,
         "mode": 0, "rec27": 0, "proxy": 0},
        # a special class (0x96): only rec and trade, then it returns.
        {"npc": True, "rec": True, "class": 0x96, "guid": 1, "repair": 0,
         "mode": 0, "rec27": 0, "proxy": 0},
        # repair flag with a restock byte set: the restock branch runs before state_flag.
        {"npc": True, "rec": True, "class": 0x50, "guid": 7, "repair": 1,
         "mode": 0, "rec27": 1, "proxy": 0},
        # repair flag but no restock byte: the restock branch is skipped.
        {"npc": True, "rec": True, "class": 0x50, "guid": 7, "repair": 1,
         "mode": 0, "rec27": 0, "proxy": 0},
        # mode set with a proxy present: the proxy branch and its scan run.
        {"npc": True, "rec": True, "class": 0x50, "guid": 9, "repair": 0,
         "mode": 1, "rec27": 0, "proxy": 1},
        # null npc: nothing at all runs.
        {"npc": False, "rec": True, "class": 0x50, "guid": 3, "repair": 0,
         "mode": 0, "rec27": 0, "proxy": 0},
        # a null record: only the record fetch runs.
        {"npc": True, "rec": False, "class": 0x50, "guid": 4, "repair": 1,
         "mode": 0, "rec27": 0, "proxy": 0},
        # mode set but no proxy: the fetch runs and stops (no scan after it).
        {"npc": True, "rec": True, "class": 0x50, "guid": 5, "repair": 0,
         "mode": 1, "rec27": 0, "proxy": 0},
    ]


def random_case(rng):
    """A draw over the branch inputs: npc and record validity, a class, repair, mode,
    restock byte and proxy result."""
    cls = rng.choice(list(SPECIAL_CLASSES) + [rng.randrange(0, 0xFFFF)])
    return {"npc": rng.random() < 0.85, "rec": rng.random() < 0.85, "class": cls,
            "guid": rng.getrandbits(32), "repair": rng.randrange(0, 2),
            "mode": rng.choice([0, 1, rng.randrange(0, 4)]),
            "rec27": rng.randrange(0, 2), "proxy": rng.randrange(0, 2)}


def want(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only: the
    ordered callees it reaches and the two record writes when it gets that far."""
    events = []
    rec27 = case["rec27"]
    if not case["npc"]:
        return {"events": events, "rec_writes": {}}

    events.append("record")                       # 00535f10 runs for any npc
    if not case["rec"]:
        return {"events": events, "rec_writes": {}}

    # the record is handed out and used: the two unconditional writes plus the bytes the
    # restock branch may clear or set (left at their starting values when it does not run)
    rec_writes = {0x1C: 1, 0x40: case["guid"], 0x27: rec27, 0x20: 0}
    events.append("trade")                        # 00578b30 opens the trade

    special = case["class"] in SPECIAL_CLASSES
    if mutation == "class_gate_removed":
        special = False
    if not special:                               # these classes return here instead
        repair_flag = case["repair"]
        mode = case["mode"]
        enter_repair = repair_flag and mode == 0 and rec27
        if mutation == "enter_repair_without_restock":
            enter_repair = repair_flag and mode == 0                 # ignores the restock byte
        if enter_repair:
            rec_writes[0x27] = 0
            rec_writes[0x20] = 1
            if mutation != "reset_proxy_skipped":
                events.append("reset_proxy")
            events.append("refill_store")

        if mutation != "state_flag_skipped":
            events.append("state_flag")           # 00621000(npc, 1)

        if mutation == "always_inv_scan":
            events.append("inv_scan")
        elif mode == 0:
            events.append("inv_scan")             # 00576c30 over [npc+0x60]
        else:
            events.append("get_proxy_inv")        # 00536c50(npc)
            if case["proxy"] or mutation == "proxy_result_ignored":
                events.append("inv_scan")

    return {"events": events, "rec_writes": rec_writes}


OBSERVABLES = ("events", "rec_writes")

MUTATIONS = ("class_gate_removed", "enter_repair_without_restock", "always_inv_scan",
             "state_flag_skipped", "proxy_result_ignored", "reset_proxy_skipped")


def describe(key, got, want_value):
    if key == "events":
        for index in range(max(len(got), len(want_value))):
            g = got[index] if index < len(got) else None
            w = want_value[index] if index < len(want_value) else None
            if g != w:
                return f"event {index}: got={g!r} want={w!r}"
        return "same length, no difference (should not happen)"
    for off in sorted(set(got) | set(want_value)):
        if got.get(off) != want_value.get(off):
            return f"+0x{off:x}: got={got.get(off)!r} want={want_value.get(off)!r}"
    return "no difference (should not happen)"


class Rig:
    """One emulator; each case builds a fresh npc, store record and player pointer and runs
    the real function with the seven callees hooked as recorders."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = None
        self.rec_ptr = 0
        self.proxy_result = 0
        hook = (
            (GET_RECORD, self._record, 1),
            (OPEN_TRADE, self._trade, 2),
            (RESET_PROXY, self._reset_proxy, 1),
            (REFILL_STORE, self._refill_store, 2),
            (STATE_FLAG, self._state_flag, 2),
            (INV_SCAN, self._inv_scan, 0),
            (GET_PROXY_INV, self._get_proxy_inv, 1),
        )
        for addr, fn, nstack in hook:
            self.machine.hook(addr, fn, nstack)

    # the recorders; each tags the event and hands back what the caller expects
    def _record(self, e):
        self.events.append("record")
        return self.rec_ptr

    def _trade(self, e):
        self.events.append("trade")
        return 0

    def _reset_proxy(self, e):
        self.events.append("reset_proxy")
        return 0

    def _refill_store(self, e):
        self.events.append("refill_store")
        return 0

    def _state_flag(self, e):
        self.events.append("state_flag")
        return 0

    def _inv_scan(self, e):
        self.events.append("inv_scan")
        return 0

    def _get_proxy_inv(self, e):
        self.events.append("get_proxy_inv")
        return self.proxy_result

    def run(self, case):
        m = self.machine
        self.events = []
        host = m.alloc(0x200)                       # an opaque game object (in ECX)
        player = m.alloc(0x200)                     # an opaque player pointer (in EDX)
        rec = m.alloc(REC_SIZE)                     # a zeroed store record
        self.rec_ptr = rec if case["rec"] else 0
        self.proxy_result = case["proxy"]

        npc = 0
        if case["npc"]:
            npc = m.alloc(0x100)
            npc_view = m.view("unit", npc)
            npc_view["class"] = case["class"]
            npc_view.id = case["guid"]
        if case["rec"]:
            m.mu.mem_write(rec + 0x27, bytes([case["rec27"] & 0xFF]))

        m.call(FUNC, npc, case["repair"], case["mode"], ecx=host, edx=player, limit=1_000_000)

        rec_writes = {}
        if self.rec_ptr and case["npc"]:           # the record was handed out and used
            rec_writes[0x1C] = m.r32(rec + 0x1C) & 0xFFFFFFFF
            rec_writes[0x40] = m.r32(rec + 0x40) & 0xFFFFFFFF
            rec_writes[0x27] = m.mu.mem_read(rec + 0x27, 1)[0]
            rec_writes[0x20] = m.mu.mem_read(rec + 0x20, 1)[0]
        return {"events": list(self.events), "rec_writes": rec_writes}


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first difference
    between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = want(case, mutation)
        for key in OBSERVABLES:
            if got[key] != expected[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], expected[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != \
            "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf":
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:120]}")


if __name__ == "__main__":
    main()