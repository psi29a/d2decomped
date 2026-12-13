# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0051e270 (slot_string_pair_check) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python slot_string_pair_check.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0051e270

FUN_0051e270 takes no arguments (a bare RET after the cookie check). It reads two
registered strings through a tiny selector, FUN_00523ab0, which returns [0x882744] for
key 0 and [0x88274c] otherwise — slots only game init fills, so the oracle hooks it. For
each key the real strlen (FUN_00413750) runs on the returned pointer: a length of 0x10
goes to the hex fill (FUN_0051ddd0) over three stack locals, a length of 0x1a goes to
the residue decode (FUN_00522ae0), and any other length fails the pair. A failure zeroes
the result; the decode path sets one instead.

An expansion test between the halves (FUN_0051bec0, hooked as bnsend.py does) gates the
second key: zero ends the run carrying whatever the first half left — a hex fill's own
dword when it answered nonzero. Bookends: FUN_005234d0 at entry, FUN_005239c0 on the way
out (both free registered buffers in storm-file.md; hooked here with no arguments). The
final return is zero for a failed pair, one from a decode, or the hex fill's dword when
it ended the run early. A data pointer at 0x72fb34 references the entry and nothing else
does, so the result has no in-game consumer to trace (measured 2026-12-10).

## The oracle

LOOKUP answers pointers to controlled C strings per key; strlen runs for real on them,
and the invalid-parameter reporter FUN_0041c340 (chat-ignorelist.md: stores the code and
reaches an import) is hooked inert with its one-dword cleanup for the null case — chat.md
records it answering zero, which fails the pair. The decode/fill hooks record their tuple
— the string pointer plus the frame-relative stack locals (-0x14/-0x18/-0x1c, -0x10 on
decode) — and answer from per-case tables. Checks are the recorded calls in order with
their tuples, the error code 0x57 on the null case, and the returned dword. Mutants
`fail_returns_one`, `decode_keeps_zero`, `gate_ignored` and `end_dropped` plant a failure
path that answers one, a decode that keeps zero, a gate the port skips and a dropped
bookend; each is caught at the default count and at `--count 1`. Cases cover both lengths
on either half, both fill results across the gate, the three second-half outcomes and the
null pointer.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EBP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x51E270
LOOKUP = 0x523AB0          # key selector: [0x882744] for 0, [0x88274c] otherwise
DECODE = 0x522AE0          # residue decode into locals (ret 8)
HEXFILL = 0x51DDD0         # hex encode into locals (ret 8)
EXPAND = 0x51BEC0          # expansion test (thunk of FUN_00408f20)
START = 0x5234D0           # entry bookend
END = 0x5239C0             # exit bookend
BAD_ARG = 0x41C340         # invalid-parameter reporter (stores the code, then an import)
CALL_LIMIT = 2000

LEN_FILL = 0x10
LEN_DECODE = 0x1A
LEN_FAIL = 3


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.calls = []            # (address, tuple) in order; LOOKUP records (key,)
        self.errors = []           # codes seen through FUN_0041c340
        self.strings = {}          # lookup key -> pointer
        self.hex_answers = [0]     # FIFO per HEXFILL call
        self.expand = 1            # answer for the expansion test

    def install(self):
        m = self.machine

        def on_lookup(e):
            key = _u32(e.mu.reg_read(UC_X86_REG_ECX))
            self.calls.append((LOOKUP, (key,)))
            return _u32(self.strings.get(key, 0))

        def _s32(v):
            return v - 0x100000000 if v >= 0x80000000 else v

        def on_decode(e):
            ebp = _u32(e.mu.reg_read(UC_X86_REG_EBP))
            self.calls.append((DECODE, (_u32(e.mu.reg_read(UC_X86_REG_ECX)),
                                        _s32(_u32(e.mu.reg_read(UC_X86_REG_EDX) - ebp)),
                                        _s32(_u32(e.arg(0) - ebp)), _s32(_u32(e.arg(1) - ebp)))))
            return 0

        def on_hexfill(e):
            ebp = _u32(e.mu.reg_read(UC_X86_REG_EBP))
            self.calls.append((HEXFILL, (_u32(e.arg(0)),
                                         _s32(_u32(e.mu.reg_read(UC_X86_REG_ECX) - ebp)),
                                         _s32(_u32(e.mu.reg_read(UC_X86_REG_EDX) - ebp)),
                                         _s32(_u32(e.arg(1) - ebp)))))
            answer = self.hex_answers.pop(0) if self.hex_answers else 0
            return _u32(answer)

        m.hook(LOOKUP, on_lookup, 0)
        m.hook(DECODE, on_decode, 2)
        m.hook(HEXFILL, on_hexfill, 2)

        def on_expand(e):
            self.calls.append((EXPAND, ()))
            return _u32(self.expand)

        m.hook(EXPAND, on_expand, 0)

        def bookend(addr):
            def handler(e):
                self.calls.append((addr, ()))
                return 0
            return handler

        m.hook(START, bookend(START), 0)
        m.hook(END, bookend(END), 0)

        def bad_arg(e):
            self.errors.append(_u32(e.arg(0)))
            return 0

        m.hook(BAD_ARG, bad_arg, 1)


def put_string(machine, length):
    """A NUL-terminated buffer of exactly `length` bytes."""
    buf = _u32(machine.alloc(length + 1))
    machine.mu.mem_write(buf, bytes((i * 7 + 3) & 0xFF for i in range(length)) + b"\0")
    return buf


def build(machine, seed, rig):
    """One case; the mode picked from the seed drives which path runs."""
    rng = random.Random(seed)
    mode = seed % 6
    rig.strings.clear()
    rig.hex_answers.clear()

    if mode == 5:                                       # a null registered string fails via 0x57
        rig.strings[0] = 0
        return dict(mode=mode, null_v1=True)

    length1 = LEN_DECODE if mode == 3 else \
        (rng.choice((LEN_FILL, LEN_DECODE)) if mode in (1, 2, 4) else LEN_FAIL)
    if mode == 2 and length1 != LEN_FILL:               # the gate carry needs a fill answer
        length1 = LEN_FILL
    rig.strings[0] = put_string(machine, length1)

    r_a = rng.choice((1, 5, 0x2A))                      # phase-1 fill answer
    if mode == 1:
        r_a = 0                                         # the early-out through the gate check
    if length1 == LEN_FILL:
        rig.hex_answers.append(r_a)                     # consumed by the real HEXFILL call

    cfg = dict(mode=mode, null_v1=False, length1=length1, r_a=r_a)
    if mode in (2, 3):                                  # gate answers zero so the carry path runs
        rig.expand = 0
    elif mode == 4:                                     # and one to carry the run through it
        rig.expand = 1

    length2 = rng.choice((LEN_FAIL, LEN_FILL, LEN_DECODE))   # prepared in each mode so a claim
    rig.strings[1] = put_string(machine, length2)             # that forces the gate has data to expect
    cfg["length2"] = length2
    r_b = rng.choice((2, 9))
    if length2 == LEN_FILL:
        rig.hex_answers.append(r_b)
    cfg["r_b"] = r_b
    return cfg


def verify(machine, rig, cfg, claim=None):
    rig.calls.clear()
    rig.errors.clear()

    got = machine.call(FUNC, limit=CALL_LIMIT)
    exp_calls = [(START, ())]
    base_ret = None

    if cfg["null_v1"]:
        if list(rig.errors) != [0x57]:
            raise CaseFailure(f"errors {list(rig.errors)} want [0x57]")
        exp_calls += [(LOOKUP, (0,)), (END, ())]
        base_ret = 0
    else:
        exp_calls.append((LOOKUP, (0,)))
        length1 = cfg["length1"]
        str1 = _u32(rig.strings[0])
        if length1 == LEN_FAIL:
            base_ret = 0
        elif length1 == LEN_FILL:
            exp_calls.append((HEXFILL, (str1, -0x14, -0x18, -0x1c)))
            if cfg["r_a"] == 0:                          # the fill answer ends the run itself
                base_ret = 0
            else:
                carry = cfg["r_a"]
        else:                                            # LEN_DECODE sets one regardless of the answer
            exp_calls.append((DECODE, (str1, -0x14, -0x18, -0x10)))
            carry = 1

        if length1 != LEN_FAIL and cfg["r_a"] != 0 or length1 == LEN_DECODE:
            eff_gate = rig.expand != 0 or claim == "gate_ignored"
            exp_calls.append((EXPAND, ()))
            if not eff_gate:                             # `gate_ignored` plants a port that continues
                base_ret = carry
            else:
                exp_calls.append((LOOKUP, (1,)))
                length2 = cfg["length2"]
                str2 = _u32(rig.strings[1])
                if length2 == LEN_FAIL:
                    base_ret = 0
                elif length2 == LEN_FILL:
                    exp_calls.append((HEXFILL, (str2, -0x14, -0x18, -0x1c)))
                    base_ret = cfg["r_b"]
                else:
                    exp_calls.append((DECODE, (str2, -0x14, -0x18, -0x10)))
                    base_ret = 1

    if not cfg["null_v1"]:
        exp_calls.append((END, ()))                     # the exit bookend runs on each path

    if claim == "fail_returns_one" and base_ret == 0:    # plant a failure path that answers one
        base_ret = 1
    if claim == "decode_keeps_zero" and cfg["mode"] == 3:
        base_ret = 0                                     # the decode half leaving zero behind

    want_ret = base_ret
    want_calls = list(exp_calls)
    if claim == "end_dropped":                           # plant a bookend the port skips
        want_calls = [c for c in want_calls if c != (END, ())]

    if list(rig.calls) != want_calls:
        raise CaseFailure(f"calls {list(rig.calls)} want {want_calls}")
    if got != _u32(want_ret):
        raise CaseFailure(f"eax=0x{got:08x} want {want_ret}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261241)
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
        cfg = build(machine, seed + made, rig)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0051e270 slot_string_pair_check")

    if args.mutation_check:
        claims = ("fail_returns_one", "decode_keeps_zero", "gate_ignored", "end_dropped")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = build(machine, args.seed + 9000 + probe, rig)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0051e270.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()