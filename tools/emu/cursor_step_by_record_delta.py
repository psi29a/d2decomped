# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0044c400 (cursor advanced by a record delta, rescaled at 120) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python cursor_step_by_record_delta.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0044c400

`FUN_0044c400` (0x44c400..0x44c468) takes one stack argument, a record pointer, and returns with
`ret 4`. It reads DAT_007a061c first and jumps to the epilogue when that dword is zero, so the whole
body is skipped:

    if DAT_007a061c == 0: ret 4                       ; je 0x44c465 skips past both record writes
    c = DAT_007a06f8 + sext16(record[0xa])            ; movswl of the signed delta word, then add
    if |c| < 0x78: goto tail                          ; cdq/xor/sub gives |c|, cmp with 0x78
        FUN_004693b0(scaled(c))                       ; reciprocal block at 0x44c42e..0x44c441
        DAT_007a06f8 = 0                              ; the scaled arm resets the cursor
    tail: record[0x18] = 1; record[0x1c] = 0          ; both arms reach 0x44c450
          FUN_00420290(record)                        ; already traced elsewhere

So DAT_007a06f8 ends at the new cursor whenever the scaling arm did not run, and at 0 when it did.
The two record writes and the notify call are reached from both arms: `jl 0x44c450` jumps straight to
them and the scaled arm falls through into them.

The scaling block multiplies by 0x88888889, adds the cursor, arithmetic-shifts right by 6 and corrects
with the sign bit. Measured against the binary over cursors spanning +-1e6, every multiple of 120 plus
its neighbours, and +-2^30, that sequence behaves as sign(c) * floor(|c| / 120), which is what this
oracle's model asserts; the probe command that produced those numbers is recorded in
[cursor-step-by-record-delta.md](cursor-step-by-record-delta.md). `XrefsTo 0x44c400` listed zero call
sites (measured 2026-12-09), so nothing in the image reaches it through a direct call — the callers
that matter would be table-driven ones.

The stand-ins record what arrives and write nothing, so the observations are the rescaled value handed
to FUN_004693b0 (unnamed: its first instructions test ECX against zero and act only on a non-negative
word), the pointer passed to FUN_00420290, the cursor global after the call, and both record fields.
Fixed cases cover the closed gate, cursors around 119/120 on both sides, the scaled reset, the signed
delta word's extremes and large magnitudes; four planted bugs are checked — an inverted gate, the
scaling arm taken for every cursor, a sign-flipped rescale and the flag write dropped. Each is caught
at --count 1 as well as on the default run.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x44C400

GATE = 0x7A061C                 # the dword that gates the whole body
CURSOR = 0x7A06F8               # the cursor this function advances and sometimes resets
SCALE_LIMIT = 0x78              # |cursor| below which the scaling arm is skipped
INDEX_SETTER = 0x4693B0         # unnamed: takes the rescaled word in ECX, acts on non-negative values
NOTIFY = 0x420290               # already traced; receives the record pointer
FIELD_FLAG = 0x18               # record + 0x18 set to 1
FIELD_CLEAR = 0x1C              # record + 0x1c cleared
REC_SIZE = 48                   # watched record size
SENTINEL = 0xEEEE_EEEE          # what both fields hold when the body never ran


class CaseFailure(Exception):
    pass


def sext16(word):
    """MOVSWL of the delta word: sign-extended to a signed dword."""
    return word - 0x10000 if word >= 0x8000 else word


def rescaled(cursor, mutation=None):
    """The measured behaviour of the reciprocal block: sign-preserving floor division by 120."""
    magnitude = abs(cursor) // SCALE_LIMIT
    value = -magnitude if cursor < 0 else magnitude
    return -value if mutation == "index_sign_flipped" and cursor != 0 else value


class Rig:
    """Runs one case with the two callees replaced by recording stand-ins."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.trace = []
        self.rec = self.machine.alloc(REC_SIZE)
        for addr, fn, nstack in ((INDEX_SETTER, self.on_index_setter, 0), (NOTIFY, self.on_notify, 1)):
            self.machine.hook(addr, fn, nstack)

    def on_index_setter(self, e):
        value = e.mu.reg_read(UC_X86_REG_ECX)
        # a negative rescaled cursor reaches ECX as its two's-complement dword
        self.trace.append(("index_set", value - 0x100000000 if value >= 0x80000000 else value))
        return 0

    def on_notify(self, e):
        self.trace.append(("notify", e.arg(0) - self.rec))     # offset from this case's record
        return 0

    def run(self, gate, cursor, delta_word):
        mu = self.machine.mu
        self.trace = []
        mu.mem_write(self.rec, bytes([SENTINEL & 0xFF]) * REC_SIZE)   # both fields must show up here
        mu.mem_write(self.rec + 0xA, (delta_word & 0xFFFF).to_bytes(2, "little"))
        mu.mem_write(GATE, (gate & 0xFFFFFFFF).to_bytes(4, "little"))
        mu.mem_write(CURSOR, (cursor & 0xFFFFFFFF).to_bytes(4, "little"))

        self.machine.call(FUNC, self.rec, limit=200000)
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"gate {gate}: did not return (EIP {mu.reg_read(UC_X86_REG_EIP):#x})")

        return {
            "trace": tuple(self.trace),
            "cursor": self.machine.r32(CURSOR),
            "flag": self.machine.r32(self.rec + FIELD_FLAG),
            "cleared": self.machine.r32(self.rec + FIELD_CLEAR),
        }


def expected(gate, cursor, delta_word, mutation=None):
    """What the run should look like, built from the disassembly before the call."""
    if not gate and mutation != "gate_inverted":
        return {
            "trace": (),
            "cursor": cursor & 0xFFFFFFFF,
            "flag": SENTINEL,
            "cleared": SENTINEL,
        }

    new_cursor = (cursor + sext16(delta_word)) & 0xFFFFFFFF
    signed = new_cursor - 0x100000000 if new_cursor >= 0x80000000 else new_cursor
    scaled_arm = abs(signed) >= SCALE_LIMIT
    if mutation == "scaled_arm_always":
        scaled_arm = True

    trace = []
    if scaled_arm:
        trace.append(("index_set", rescaled(signed, mutation)))
    trace.append(("notify", 0))                                   # this case's record pointer

    cursor_after = 0 if scaled_arm else new_cursor
    flag, cleared = 1, 0
    if mutation == "flag_write_dropped":
        flag = SENTINEL
    return {"trace": tuple(trace), "cursor": cursor_after, "flag": flag, "cleared": cleared}


def check_case(rig, case, mutation=None):
    gate, cursor, delta_word = case
    got = rig.run(gate, cursor, delta_word)
    want = expected(gate, cursor, delta_word, mutation)
    problems = []
    for field in ("trace", "cursor", "flag", "cleared"):
        if got[field] != want[field]:
            problems.append(f"{field}: {got[field]!r} != {want[field]!r}")
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261209)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))

    # both sides of the limit, the signed delta word's extremes, the reset and large cursors
    fixed = [
        (0, 7, 5),                    # gate closed: nothing runs, fields keep their sentinels
        (1, 0, 119),                  # below the limit by one
        (1, 0, 120),                  # exactly at it
        (1, 0, -119),
        (1, 0, -120),
        (1, 119, 1),                  # the sum lands on the limit from below
        (1, 121, -1),                 # ... and a scaled start back down below it
        (1, 240, 0),                  # already at a scaled value: two steps of 120
        (1, -240, 0),
        (1, 0, 0x7FFF),               # the largest positive delta word
        (1, 0, 0x8000),               # the most negative one
        (1, 10 ** 6, 0),              # a cursor far beyond the fit range
        (1, -10 ** 6, 0),
    ]

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        fixed.append((rng.choice((0, 1)), rng.randrange(-(2 ** 31), 2 ** 31), rng.randrange(0, 0x10000)))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} cursor_step_by_record_delta")

    if args.mutation_check:
        mutants = [
            ("runs the body with the gate closed", "gate_inverted", (0, 7, 5)),
            ("takes the scaling arm for every cursor", "scaled_arm_always", (1, 0, 5)),
            ("flips the sign of the rescaled value", "index_sign_flipped", (1, -240, 0)),
            ("drops the flag write on the record", "flag_write_dropped", (1, 300, 0)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught - {err}")
            else:
                raise SystemExit(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()