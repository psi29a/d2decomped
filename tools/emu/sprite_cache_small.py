# SPDX-License-Identifier: GPL-3.0-or-later
"""Check SpriteCache.cpp's small global getters in stock game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sprite_cache_small.py --exe <game.exe> [--mutation-check]

Neighbouring no-argument getters in SpriteCache.cpp:
  - FUN_005fee10 reads the global 0x0089db68 under the block's section lock.
    The disassembly (PUSH ESI; PUSH 0x89db90; CALL [0x6cc218]; MOV ESI,[0x89db68];
    PUSH 0x89db90; CALL [0x6cc214]; MOV EAX,ESI; POP ESI; RET) enters the critical
    section 0x0089db90, reads 0x0089db68 (the +0x08 of the 0x89db60 state block that
    the SpriteCache reset zeroes, 0x50 bytes), leaves it, and returns the value in EAX.
    The two CALLs are the kernel32 Enter/LeaveCriticalSection imports (the IAT words at
    0x6cc218 and 0x6cc214).
  - FUN_005fee40 reads the neighbouring global 0x0089db64 with no lock:
    the disassembly (MOV EAX,[0x0089db64]; RET) reads 0x0089db64 (the +0x04 of that
    block) and returns it, the same read without the section.
  - FUN_005fee60 reads the neighbouring global 0x0088db28 with no lock:
    the disassembly (MOV EAX,[0x0088db28]; RET) reads 0x0088db28 and returns it, the
    same read without the section.
  - FUN_005fee70 reads the neighbouring global 0x0088db24 with no lock:
    the disassembly (MOV EAX,[0x0088db24]; RET) reads 0x0088db24 (the +0x04 of the
    0x88db20 block that the SpriteCache reset zeroes, 0x34 bytes) and returns it, the
    same read without the section.

The claim, run against game.exe's own code over many values, per getter:
  - the return is whatever dword the getter's global holds (a fresh value shows up at
    once, so the read is live, not a cached copy);
  - the locked getter's read is bracketed by one EnterCriticalSection and one
    LeaveCriticalSection on 0x0089db90, in that order, and nothing else runs; the
    lockless getters run no section at all.
Enter/LeaveCriticalSection are logged (the default stubs are no-ops), so the oracle
sees the lock and the global but the run stays deterministic. For the locked getter the
global holds a decoy value outside the section: EnterCriticalSection writes the real value
and LeaveCriticalSection restores the decoy, so a read outside the section returns the
decoy and fails. The mutants read_before_lock and read_after_unlock patch the getter's own
bytes (the same 33 bytes with the read moved outside the section) and must be caught.
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
LOCK = 0x89DB90
IAT_ENTER, IAT_LEAVE = 0x6CC218, 0x6CC214   # KERNEL32 Enter/LeaveCriticalSection
# name, function, its global, a decoy global it does not read, locked.
# Each getter's decoy is the address of a different getter, so wrong_global is
# caught; the sweeps are independent, so within one sweep only the getter's own
# global and its decoy are written and only that getter is called. LOCK is the
# section the locked getter brackets with.
GETTERS = [
    ("locked", 0x5FEE10, 0x89DB68, 0x89DB64, True),
    ("plain", 0x5FEE40, 0x89DB64, 0x88DB28, False),
    ("plain", 0x5FEE60, 0x88DB28, 0x89DB68, False),
    ("plain", 0x5FEE70, 0x88DB24, 0x88DB28, False),
]
CASES = 30000
FIXED = [0, 1, -1, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF, 0x100000000]
MUT = set()


def model(g, locked, decoy):
    """(return value, lock log) of a getter, with the named mutation planted.

    The getter returns its global g; the locked getter brackets the read with
    enter/leave on LOCK, the lockless getter runs no section. A planted bug must
    disagree on at least one case: wrong_global reads the decoy (set to differ),
    return_zero yields 0, no_lock/enter_only/wrong_lock mangle the lock bracket
    (the locked getter only). read_before_lock/read_after_unlock leave the model
    unchanged: they patch the getter's code in run().
    """
    val = decoy if "wrong_global" in MUT else g
    if "return_zero" in MUT:
        val = 0
    if locked:
        if "no_lock" in MUT:
            log = []
        elif "enter_only" in MUT:
            log = [("enter", LOCK)]
        elif "wrong_lock" in MUT:
            log = [("enter", LOCK + 8), ("leave", LOCK + 8)]
        else:
            log = [("enter", LOCK), ("leave", LOCK)]
    else:
        log = []
    return val, log


def locked_code(order, gaddr):
    """FUN_005fee10's 33 bytes with the read of gaddr placed per `order`: the stock
    code (PUSH ESI; enter; MOV ESI,[g]; leave; MOV EAX,ESI; POP ESI; RET), the read
    before the enter, or the read after the leave."""
    push_esi, pop_ret = b"\x56", b"\x8b\xc6\x5e\xc3"
    enter = b"\x68" + LOCK.to_bytes(4, "little") + b"\xff\x15" + IAT_ENTER.to_bytes(4, "little")
    leave = b"\x68" + LOCK.to_bytes(4, "little") + b"\xff\x15" + IAT_LEAVE.to_bytes(4, "little")
    read = b"\x8b\x35" + gaddr.to_bytes(4, "little")
    parts = {"stock": (enter, read, leave), "before": (read, enter, leave),
             "after": (enter, leave, read)}[order]
    return push_esi + b"".join(parts) + pop_ret


def run(exe, getter, mutation):
    """Run one getter over the value sweep; return (mismatch count, buckets)."""
    path = Path(exe)
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"requires stock game.exe 1.14d (1.14.3.71); sha256 of {exe} differs")
    name, func, gaddr, decoy, locked = getter
    MUT.clear()
    MUT.update(mutation)
    machine = emu.Emu(str(path))
    log = []
    cur = {"g": 0, "dec": 0}   # this case's real value and decoy

    def enter(m):
        log.append(("enter", m.arg(0)))
        if locked:
            machine.w32(gaddr, cur["g"])    # the real value is visible only inside the section
        return (0, 1)

    def leave(m):
        log.append(("leave", m.arg(0)))
        if locked:
            machine.w32(gaddr, cur["dec"])
        return (0, 1)

    if locked:
        stock = locked_code("stock", gaddr)
        if bytes(machine.mu.mem_read(func, len(stock))) != stock:
            raise SystemExit(f"FUN_{func:08x} is not the stock 33 bytes the oracle rebuilds")
        for order, mut in (("before", "read_before_lock"), ("after", "read_after_unlock")):
            if mut in MUT:
                machine.mu.mem_write(func, locked_code(order, gaddr))

    for slot, (imp, _) in list(machine.slots.items()):
        if imp == "EnterCriticalSection":
            machine.slots[slot] = ("EnterCriticalSection", enter)
        elif imp == "LeaveCriticalSection":
            machine.slots[slot] = ("LeaveCriticalSection", leave)
    rng = random.Random(1)
    values = [v & 0xFFFFFFFF for v in FIXED] + [rng.getrandbits(32) for _ in range(CASES)]
    bad, buckets = 0, {}
    for g in values:
        dec = (g + 1) & 0xFFFFFFFF                      # differs from g, so wrong_global is caught
        cur["g"], cur["dec"] = g, dec
        machine.w32(gaddr, dec if locked else g)    # locked: g appears only inside the section
        machine.w32(decoy, dec)
        log.clear()
        got = machine.call(func)
        want_val, want_log = model(g, locked, dec)
        key = "ok" if got == want_val and log == want_log else ("value" if got != want_val else "lock")
        buckets[key] = buckets.get(key, 0) + 1
        if key != "ok":
            bad += 1
            if bad <= 5:
                print(f"{name} global {g:#010x} game {got:#010x} (log {log}) "
                      f"model {want_val:#010x} (log {want_log})")
    return bad, buckets


def main():
    """Run the oracle, and with --mutation-check prove each getter's mutants are caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", help="game.exe 1.14d (default: $D2_GAME_EXE, else the MPQ folder's bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        args.exe = os.environ.get("D2_GAME_EXE") or str(Path(emu.data_path()) / "bin" / "game.exe")
    total = len(FIXED) + CASES
    for getter in GETTERS:
        name = getter[0]
        bad, buckets = run(args.exe, getter, ())
        if bad:
            print(f"FAIL: {name} {bad} of {total} differ")
            sys.exit(1)
        print(f"ok: {name} {total} cases ({buckets})")
    if args.mutation_check:
        for getter in GETTERS:
            name, _, _, _, locked = getter
            muts = ["wrong_global", "return_zero"] + (
                ["no_lock", "enter_only", "wrong_lock", "read_before_lock", "read_after_unlock"]
                if locked else [])
            for mut in muts:
                bad, _ = run(args.exe, getter, (mut,))
                print(f"mutant {name}.{mut}: {'caught' if bad else 'NOT CAUGHT'} ({bad})")
                if not bad:
                    sys.exit(1)
        print("mutation check ok")


if __name__ == "__main__":
    main()
