# SPDX-License-Identifier: GPL-3.0-or-later
"""Check the DCC cell-grid record writer FUN_0060b140 against game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python dcc_cell_grid_init.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

The disassembly (PUSH EBP; MOV EBP,ESP; MOV [EAX],ECX; MOV [EAX+0x4],ECX;
MOV ECX,[EBP+0x8]; LEA EDX,[ECX*0x8]; MOV [EAX+0x8],EDX; MOV [EAX+0xc],0;
POP EBP; RET 0x4) is a struct writer with a register-based convention, `ret 0x4`: EAX = out
pointer, ECX = a value, the first stack argument = a count. It writes a
16-byte record: out[0] = out[4] = value, out[8] = count * 8, out[12] = 0.
No callers (unreached); no d2d counterpart.

The counts cover the full 32 bits, so the wrap of count * 8 (counts above
0x1FFFFFFF) is checked. The model reads the four dwords the function wrote and compares them with a
fresh buffer per case. The mutation-check plants a bug in the model's formula
for one of the four fields (or drops the 32-bit wrap of count * 8) (the function is the ground truth) and requires
each mutant to disagree on at least one case.
"""
import argparse
import hashlib
import os
import random
import sys
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x60B140
CASES = 13376
FIXED_VALUES = [0, 1, 2, 0xFFFFFFFF, 0x7FFFFFFF]
FIXED_COUNTS = [0, 1, 8, 255, 0xFFFF, 0x1FFFFFFF, 0x20000000, 0x80000000, 0xFFFFFFFF]

MUT = set()


def model(e, buf, value, count):
    """The four dwords the function should have written to `buf`, with the
    named mutation planted. Stock: [value, value, count*8, 0]. Each mutant
    changes one field; a planted bug must disagree with the function on at
    least one case."""
    f0 = value
    f1 = value
    f2 = ((count & 0xFFFFFFFF) * 8) & 0xFFFFFFFF  # wraps for count > 0x1FFFFFFF
    f3 = 0
    if "f0_wrong" in MUT:
        f0 = count
    if "f1_not_equal" in MUT:
        f1 = count
    if "f2_stride" in MUT:
        f2 = (count & 0xFFFFFFFF) * 4
    if "f2_no_wrap" in MUT:
        f2 = (count & 0xFFFFFFFF) * 8
    if "f3_nonzero" in MUT:
        f3 = value
    return (f0, f1, f2, f3)


def run(exe, mutation):
    """Run the sweep with `mutation` planted; return (mismatch count, buckets)."""
    path = Path(exe)
    if hashlib.sha256(path.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"requires stock game.exe 1.14d (sha256 of {exe} differs)")
    machine = emu.Emu(str(path))
    MUT.clear()
    MUT.update(mutation)
    rng = random.Random(1)
    cases = [(v, c) for v in FIXED_VALUES for c in FIXED_COUNTS]
    while len(cases) < CASES:
        cases.append((rng.getrandbits(32), rng.getrandbits(32)))
    bad, buckets = 0, {}
    for value, count in cases:
        buf = machine.alloc(16)
        machine.call(FUNC, count, regs={"eax": buf}, ecx=value)  # EAX=buf, ECX=value, [EBP+8]=count
        want = model(machine, buf, value, count)
        got = (machine.r32(buf), machine.r32(buf + 4),
               machine.r32(buf + 8), machine.r32(buf + 12))
        key = "ok" if got == want else "value"
        buckets[key] = buckets.get(key, 0) + 1
        if key != "ok":
            bad += 1
            if bad <= 5:
                print(f"value={value:#x} count={count:#x} game {got} model {want}")
    return bad, buckets


def main():
    """Run the oracle; with --mutation-check prove each mutant is caught."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", help="game.exe 1.14d (default: $D2_GAME_EXE, else the MPQ folder's bin/game.exe)")
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if not args.exe:
        args.exe = os.environ.get("D2_GAME_EXE") or str(Path(emu.data_path()) / "bin" / "game.exe")
    bad, buckets = run(args.exe, ())
    if bad:
        print(f"FAIL: {bad} of {buckets.get('ok', 0) + bad} differ")
        sys.exit(1)
    print(f"ok: {buckets}")
    if args.mutation_check:
        for mut in ("f0_wrong", "f1_not_equal", "f2_stride", "f2_no_wrap", "f3_nonzero"):
            bad, _ = run(args.exe, (mut,))
            print(f"mutant {mut}: {'caught' if bad else 'NOT CAUGHT'} ({bad})")
            if not bad:
                sys.exit(1)
        print("mutation check ok")


if __name__ == "__main__":
    main()
