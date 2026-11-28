# SPDX-License-Identifier: GPL-3.0-or-later
"""Check SpriteCache.cpp's locked getter FUN_005fee10 in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sprite_cache_small.py --exe <game.exe> [--mutation-check]

The SpriteCache.cpp getter of the global at 0x0089db68: a no-argument call that
returns that dword, the +0x08 of the 0x89db60 state block that the SpriteCache
reset zeroes (0x50 bytes), its section lock at the block's +0x30 (0x0089db90).
The disassembly (PUSH ESI; PUSH 0x89db90; CALL [0x6cc218]; MOV ESI,[0x89db68];
PUSH 0x89db90; CALL [0x6cc214]; MOV EAX,ESI; POP ESI; RET) enters that
critical section, reads 0x0089db68, leaves it, and returns the value in EAX.
The two CALLs are the kernel32 Enter/LeaveCriticalSection imports (the IAT
words at 0x6cc218 and 0x6cc214). The adjacent getters read the same block's
neighbouring dwords (0x0089db64, 0x0088db28, 0x0088db24) without the section.

The claim, run against game.exe's own code over many global values:
  - the return is whatever dword 0x0089db68 holds (a fresh value shows up at
    once, so the read is live, not a cached copy);
  - the read is bracketed by one EnterCriticalSection and one LeaveCriticalSection
    on 0x0089db90, in that order, and nothing else runs.
Enter/LeaveCriticalSection are logged (the default stubs are no-ops), so the
oracle sees the lock and the global but the run stays deterministic.
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNCTION, GLOBAL, LOCK, DECOY = 0x5FEE10, 0x89DB68, 0x89DB90, 0x89DB64
CASES = 30000
FIXED = [0, 1, -1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x100000000]
MUT = set()


def model(global_val, decoy):
    """(return value, lock log) of FUN_005fee10, with the named mutation planted.

    The real function returns 0x0089db68 bracketed by enter/leave on 0x0089db90.
    A planted bug must disagree on at least one case: wrong_global reads the
    neighbour's global (DECOY, set to differ), return_zero yields 0, no_lock and
    enter_only drop part of the bracket, wrong_lock brackets a different section.
    """
    val = decoy if "wrong_global" in MUT else global_val
    if "return_zero" in MUT:
        val = 0
    if "no_lock" in MUT:
        log = []
    elif "enter_only" in MUT:
        log = [("enter", LOCK)]
    elif "wrong_lock" in MUT:
        log = [("enter", LOCK + 8), ("leave", LOCK + 8)]
    else:
        log = [("enter", LOCK), ("leave", LOCK)]
    return val, log


def run(exe, mutation):
    """Run the real function over the value sweep; return (mismatch count, buckets)."""
    path = Path(exe)
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"requires stock game.exe 1.14d (1.14.3.71); sha256 of {exe} differs")
    MUT.clear()
    MUT.update(mutation)
    machine = emu.Emu(str(path))
    log = []

    def enter(m):
        log.append(("enter", m.arg(0)))
        return (0, 1)

    def leave(m):
        log.append(("leave", m.arg(0)))
        return (0, 1)

    for slot, (name, _) in list(machine.slots.items()):
        if name == "EnterCriticalSection":
            machine.slots[slot] = ("EnterCriticalSection", enter)
        elif name == "LeaveCriticalSection":
            machine.slots[slot] = ("LeaveCriticalSection", leave)
    rng = random.Random(1)
    values = [v & 0xFFFFFFFF for v in FIXED] + [rng.getrandbits(32) for _ in range(CASES)]
    bad, buckets = 0, {}
    for global_val in values:
        decoy = (global_val + 1) & 0xFFFFFFFF          # differs from global_val, so wrong_global is caught
        machine.w32(GLOBAL, global_val)
        machine.w32(DECOY, decoy)
        log.clear()
        got = machine.call(FUNCTION)
        want_val, want_log = model(global_val, decoy)
        key = "ok" if got == want_val and log == want_log else ("value" if got != want_val else "lock")
        buckets[key] = buckets.get(key, 0) + 1
        if key != "ok":
            bad += 1
            if bad <= 5:
                print(f"global {global_val:#010x} game {got:#010x} (log {log}) "
                      f"model {want_val:#010x} (log {want_log})")
    return bad, buckets


def main():
    """Run the oracle, and with --mutation-check prove each mutant of the model is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", help="game.exe 1.14d (default: $D2_GAME_EXE, else the MPQ folder's bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        args.exe = os.environ.get("D2_GAME_EXE") or str(Path(emu.data_path()) / "bin" / "game.exe")
    total = len(FIXED) + CASES
    bad, buckets = run(args.exe, ())
    if bad:
        print(f"FAIL: {bad} of {total} differ")
        sys.exit(1)
    print(f"ok: {total} FUN_005fee10 cases ({buckets})")
    if args.mutation_check:
        for name in ("wrong_global", "return_zero", "no_lock", "enter_only", "wrong_lock"):
            bad, _ = run(args.exe, (name,))
            print(f"mutant {name}: {'caught' if bad else 'NOT CAUGHT'} ({bad})")
            if not bad:
                sys.exit(1)
        print("mutation check ok")


if __name__ == "__main__":
    main()
