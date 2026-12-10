# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_005a90e0 (element-classed field read from a damage record) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python element_damage_record_get.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005a90e0

FUN_005a90e0 is the getter twin of FUN_005a8fb0 (element_damage_record_set), a
`ret 0xc` reader with no stored pointer (XrefsTo finds none). Stack arguments:
`[ebp+8]` unused, `[ebp+0xc]` the record to read from, `[ebp+0x10]` unused; EDX a
holder. A null holder or an element above 0xc returns 0 through the shared xor tail
at 0x5a917b without reading anything; otherwise FUN_0064b0c0([edx+4]) yields the
element byte (MOVZX low byte) and a 13-entry jump table at 0x5a9184 picks one field
of the record to return:

| Element | Field returned   |
|---------|------------------|
| 0       | rec[+0x08]       |
| 1       | rec[+0x10]       |
| 2       | rec[+0x1C]       |
| 3       | rec[+0x20]       |
| 4       | rec[+0x24] (cold)|
| 5       | rec[+0x28] (poison)|
| 6..9    | rec[+0x38/+0x3c/+0x40/+0x44] |
| 0xa     | 0 (shared tail)  |
| 0xb     | rec[+0x14]       |
| 0xc     | rec[+0x24]       |

Slot 0xa and the out-of-range path both land on the xor-0 tail, so a getter for a
silent element answers exactly like a null holder. The oracle hooks FUN_0064b0c0
with a synthetic element, sentinel-fills the record and checks the handle tuple plus
the returned dword.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5A90E0
ELEM_GET = 0x64B0C0
RECORD_SIZE = 0x70
CALL_LIMIT = 100

# element -> record field offset; slot 0xa returns 0 via the shared tail
FIELD_MAP = {
    0: 0x08, 1: 0x10, 2: 0x1C, 3: 0x20, 4: 0x24, 5: 0x28,
    6: 0x38, 7: 0x3C, 8: 0x40, 9: 0x44, 0xA: None,
    0xB: 0x14, 0xC: 0x24,
}


class CaseFailure(Exception):
    pass


def _dword(value):
    return (value & 0xFFFFFFFF).to_bytes(4, "little")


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

    def run(self, holder, rec_ptr, first, third):
        self.elem_calls.clear()
        return self.machine.call(FUNC, first & 0xFFFFFFFF, rec_ptr & 0xFFFFFFFF,
                                 third & 0xFFFFFFFF, ecx=0,
                                 edx=holder & 0xFFFFFFFF, limit=CALL_LIMIT)


def expected(cfg, claim=None):
    """(element-getter calls, returned dword) for the real run."""
    calls = []
    ret = 0
    holder = cfg["holder"]
    if holder != 0 or claim == "null_holder_calls_elem":
        handle_off = 0 if claim == "holder_offset_zero" else 4
        mem = cfg["mem"]
        off = cfg["holder_off"]
        calls = [int.from_bytes(mem[off + handle_off:off + handle_off + 4], "little")]
        idx = cfg["element"] if claim == "mask_ignored" else cfg["element"] & 0xFF
        if claim == "element_ten_active":
            idx = 0xB               # wrong model: slot 0xa behaves like 0xb
        elif claim == "twelve_reads_length_field":
            idx = None              # wrong model: element 0xc reads the length word instead
        if idx is not None and idx <= 0xC:
            field = FIELD_MAP[idx] if not (claim == "twelve_reads_length_field" and idx == 0xC) \
                else 0x34
            if field is not None:
                ret = int.from_bytes(cfg["rec"][field:field + 4], "little", signed=True)
    return calls, ret


def verify(machine, rig, cfg, claim=None):
    want_calls, want_ret = expected(cfg, claim)
    rig.element = cfg["element"]
    got = rig.run(cfg["holder"], cfg["rec_ptr"], cfg["first"], cfg["third"])
    if list(rig.elem_calls) != want_calls:
        raise CaseFailure(f"elem calls {rig.elem_calls} want {want_calls}")
    if got & 0xFFFFFFFF != (want_ret & 0xFFFFFFFF):
        raise CaseFailure(f"eax=0x{got & 0xFFFFFFFF:08x} want 0x{want_ret & 0xFFFFFFFF:08x}")


def make_cfg(machine, seed):
    """One case; holder/rec share the allocation view captured in cfg."""
    rng = random.Random(seed)
    base = machine.alloc(RECORD_SIZE + 16)
    handle = rng.randrange(0x1A4)
    mem = bytearray(RECORD_SIZE + 16)
    if rng.randrange(3) == 0:
        holder = 0
    else:
        holder = base
        mem[4:8] = _dword(handle)                # what the function reads at [edx+4]
        mem[0:4] = _dword((handle ^ 0x5A5A))     # decoy at +0 for holder_offset_zero
    rec_off = 8
    machine.mu.mem_write(base, bytes(mem))
    values = [rng.randrange(-1000, 1000) for _ in range(RECORD_SIZE // 4)]
    rec_bytes = b"".join(_dword(v) for v in values)
    machine.mu.mem_write(base + rec_off, rec_bytes)
    first = rng.randrange(-100, 100)             # unused stack slot, kept distinct from rec
    third = rng.randrange(-100, 100)
    element = rng.choice([rng.randrange(0, 0x13), 0x109, 0x10D])
    return dict(holder=holder, holder_off=0, rec_ptr=base + rec_off, rec=rec_bytes,
                first=first, third=third, element=element, mem=bytes(mem))


def fixed_cfgs(machine):
    """Hand-picked corners: one per element including the silent slot, masked and
    out-of-range answers, and a null holder."""
    out = []
    elements = list(range(0, 13)) + [0x109, 0x10D]
    for i, element in enumerate(elements):
        base = machine.alloc(RECORD_SIZE + 16)
        mem = bytearray(RECORD_SIZE + 16)
        handle = (i * 7) % 0x1A4
        if i == len(elements) - 1:
            holder = 0
        else:
            holder = base
            mem[4:8] = _dword(handle)
            mem[0:4] = _dword((handle ^ 0x5A5A))
        machine.mu.mem_write(base, bytes(mem))
        rec_off = 8
        values = [(v * 37 + i) % 2011 - 1000 for v in range(RECORD_SIZE // 4)]
        rec_bytes = b"".join(_dword(v) for v in values)
        machine.mu.mem_write(base + rec_off, rec_bytes)
        first = 11
        third = 29
        out.append(dict(holder=holder, holder_off=0, rec_ptr=base + rec_off, rec=rec_bytes,
                        first=first, third=third, element=element, mem=bytes(mem)))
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
            raise SystemExit(f"base case failed (cfg element=0x{cfg['element']:x}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_005a90e0 element_damage_record_get")

    if args.mutation_check:
        claims = ("null_holder_calls_elem", "holder_offset_zero", "mask_ignored",
                  "element_ten_active", "twelve_reads_length_field")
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
            print(f"caught FUN_005a90e0.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()