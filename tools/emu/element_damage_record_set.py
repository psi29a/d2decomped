# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a8fb0 (element-classed field write into a damage record) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python element_damage_record_set.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a8fb0

FUN_005a8fb0 is a `ret 0xc` setter with no stored pointer (XrefsTo finds none). The
dword at [edx+4] of an EDX holder is the handle passed to FUN_0064b0c0, which yields
the element byte of the record (the same class index missiles.md documents for the
damage-record fill); a null holder exits before any read or call. The low byte of
that answer, taken with MOVZX, must be at most 0xc or the function exits silently;
otherwise a 13-entry jump table at 0x5a90a0 picks one field of the record in
[ebp+0xc] and writes the stack value from [ebp+0x10] there. Four elements pair the
damage field with a length word that is zeroed when the value, read signed, is <= 0:

| Element | Field written             | Length field (zeroed when value <= 0) |
|---------|---------------------------|----------------------------------------|
| 0       | +0x08                     | -                                      |
| 1       | +0x10                     | -                                      |
| 2       | +0x1c                     | -                                      |
| 3       | +0x20                     | -                                      |
| 4       | +0x24 (cold)              | +0x30                                  |
| 5       | +0x28 (poison)            | +0x2c                                  |
| 6..9    | +0x38/+0x3c/+0x40/+0x44   | -                                      |
| 0xa     | silent exit               | -                                      |
| 0xb     | +0x14                     | +0x18                                  |
| 0xc     | +0x24                     | +0x34                                  |

The oracle hooks FUN_0064b0c0 with a synthetic element, fills a 0x70-byte record
with sentinels and checks the handle tuple plus which offsets change, including
that untouched fields keep their sentinels and that silent paths write nothing.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A8FB0
ELEM_GET = 0x64B0C0
RECORD_SIZE = 0x70
SENTINEL_BYTE = 0xA5
CALL_LIMIT = 100

# element -> (field offset, length-field offset or None); slot 0xa exits silently
FIELD_MAP = {
    0: (0x08, None), 1: (0x10, None), 2: (0x1C, None), 3: (0x20, None),
    4: (0x24, 0x30), 5: (0x28, 0x2C),
    6: (0x38, None), 7: (0x3C, None), 8: (0x40, None), 9: (0x44, None),
    0xA: (None, None),
    0xB: (0x14, 0x18), 0xC: (0x24, 0x34),
}


class CaseFailure(Exception):
    pass


def _signed(v):
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v >= 0x80000000 else v


def _dword(value):
    return (_signed(value) & 0xFFFFFFFF).to_bytes(4, "little")


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.elem_calls = []
        self.element = 0

    def install(self):
        def on_elem(e):
            self.elem_calls.append(e.arg(0))
            return self.element

        self.machine.hook(ELEM_GET, on_elem, 1)

    def run(self, holder, rec_ptr, first, value):
        self.elem_calls.clear()
        self.machine.mu.mem_write(rec_ptr & 0xFFFFFFFF, bytes(RECORD_SIZE * [SENTINEL_BYTE]))
        self.machine.call(FUNC, first & 0xFFFFFFFF, rec_ptr & 0xFFFFFFFF,
                          value & 0xFFFFFFFF, ecx=0,
                          edx=holder & 0xFFFFFFFF, limit=CALL_LIMIT)


def expected(cfg, claim=None):
    """The 0x70-byte record and the element-getter calls the real run should leave behind."""
    buf = bytearray(RECORD_SIZE * [SENTINEL_BYTE])
    calls = []
    holder = cfg["holder"]
    value = cfg["value"]
    if holder != 0 or claim == "null_holder_calls_elem":
        handle_off = 0 if claim == "holder_offset_zero" else 4
        mem = cfg["mem"]
        off = cfg["holder_off"]
        calls = [int.from_bytes(mem[off + handle_off:off + handle_off + 4], "little")]
        idx = cfg["element"] if claim == "mask_ignored" else cfg["element"] & 0xFF
        if claim == "element_ten_active":
            _put(buf, 0x14, value)
            if _signed(value) <= 0:
                _put(buf, 0x18, 0)
        elif idx <= 0xC and claim != "value_from_first_slot":
            field, length = FIELD_MAP[idx]
            if field is not None:
                written = cfg["first"] if claim == "value_from_first_slot" else value
                _put(buf, field, written)
                if length is not None:
                    zeroed = (_signed(value) <= 0) != (claim == "pair_cond_inverted") \
                        or claim == "pair_always_zeroed"
                    off = 0x2C if claim == "cold_pair_offset_wrong" and idx == 4 else length
                    if zeroed:
                        _put(buf, off, 0)
    return calls, bytes(buf)


def _put(buf, off, value):
    buf[off:off + 4] = _dword(value)


def verify(machine, rig, cfg, claim=None):
    want_calls, want_buf = expected(cfg, claim)
    rig.element = cfg["element"]
    rig.run(cfg["holder"], cfg["rec_ptr"], cfg["first"], cfg["value"])
    got_buf = machine.read(cfg["rec_ptr"], RECORD_SIZE)
    if list(rig.elem_calls) != want_calls:
        raise CaseFailure(f"elem calls {rig.elem_calls} want {want_calls}")
    if bytes(got_buf) != want_buf:
        diffs = [i for i in range(RECORD_SIZE) if got_buf[i] != want_buf[i]]
        raise CaseFailure(f"record differs at offsets {diffs[:8]}")


def make_cfg(machine, seed):
    """One case: holder/rec share an allocation; handle lives at holder+4 (and +0 too)."""
    rng = random.Random(seed)
    base = machine.alloc(RECORD_SIZE + 16)
    handle = rng.randrange(0x1A4)
    mem = bytearray(machine.read(base, RECORD_SIZE + 16))
    if rng.randrange(3) == 0:
        holder = 0                      # null-holder case; handle must not be read
    else:
        holder = base
        mem[4:8] = _dword(handle)       # what the function reads at [edx+4]
        mem[0:4] = _dword((handle ^ 0x5A5A) & 0xFFFFFFFF)  # a decoy at +0 for holder_offset_zero
    machine.mu.mem_write(base, bytes(mem))
    rec = base + 8
    element = rng.choice([rng.randrange(0, 0x13), 0x109, 0x10D])
    value = rng.choice([64, -3, 0, 12, -128, 1, -1, 0x7FFFFFFF])
    first = value if rng.randrange(2) else value + 13
    return dict(holder=holder, holder_off=0, rec_ptr=rec, first=first, value=value,
                element=element, mem=bytes(mem))


def fixed_cfgs(machine):
    """Hand-picked corners: every paired element at positive/negative/zero values, slot 0xa,
    out-of-range and masked elements, null holder."""
    out = []
    corners = [(4, 64, False), (4, -3, False), (4, 0, False), (5, 12, False), (5, -128, False),
               (0xB, 9, False), (0xB, -1, False), (0xC, 7, False), (0xC, -5, False),
               (0xA, 3, False), (0x10D, 3, False), (0x109, 4, False), (0xD, 2, False),
               (5, 64, True)]
    for i, (element, value, null_holder) in enumerate(corners):
        base = machine.alloc(RECORD_SIZE + 16)
        mem = bytearray(machine.read(base, RECORD_SIZE + 16))
        handle = (i * 7) % 0x1A4
        if null_holder:
            holder = 0
            rec = base + 8
        else:
            holder = base
            mem[4:8] = _dword(handle)
            mem[0:4] = _dword((handle ^ 0x5A5A) & 0xFFFFFFFF)  # decoy at +0 for holder_offset_zero
            rec = base + 8
        machine.mu.mem_write(base, bytes(mem))
        first = value if i % 2 else value + 13
        out.append(dict(holder=holder, holder_off=0, rec_ptr=rec, first=first, value=value,
                        element=element, mem=bytes(mem)))
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261210)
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

    fixed = fixed_cfgs(machine)
    cfgs = list(fixed)
    seed = args.seed
    while len(cfgs) < args.count:
        cfgs.append(make_cfg(machine, seed + len(cfgs)))

    made = 0
    for cfg in cfgs[:args.count]:
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed (cfg {cfg}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a8fb0 element_damage_record_set")

    if args.mutation_check:
        claims = ("null_holder_calls_elem", "holder_offset_zero", "pair_always_zeroed",
                  "pair_cond_inverted", "cold_pair_offset_wrong", "element_ten_active",
                  "value_from_first_slot", "mask_ignored")
        for claim in claims:
            caught = False
            for cfg in fixed + cfgs:
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                    break
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_005a8fb0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()