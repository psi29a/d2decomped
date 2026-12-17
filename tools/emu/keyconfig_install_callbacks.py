# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_004694a0 on game.exe 1.14d, against a model written from its
disassembly.

Run: cd tools/emu && .venv/bin/python keyconfig_install_callbacks.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_004694a0

`keyconfig_install_callbacks` (0x4694a0..0x46962f, no stack arguments,
frame restored through EBX/ESI/EDI) resets the eight control callback
slots and reinstalls them from the key table:

    head         eight dwords go to 0: DAT_007a6b10, DAT_007a740c,
                 DAT_007a7414, DAT_007a6b14, DAT_007a7410,
                 DAT_007a6f8c, DAT_007a7404, DAT_007a7408
                 (0x4694a5..0x4694cf)
    walk         ESI over the 114 ten-byte records at DAT_007a6f90
                 (controls.md `{i32 function, u16 key, i32 slot}`) up to
                 the immediate 0x7a7404 (0x4694d5..0x469626)
    gates        the unsigned word at +4: a key of 0xdf or less is
                 skipped; the signed dword at +0 must be below 0x39;
                 the key minus 0x100 must be at most 4 (the mouse
                 codes 0x100..0x104 of controls.md) or the record is
                 skipped (0x4694e0..0x46950c)
    pair keys    0x100, 0x101, 0x102 store the handler triple at
                 0x712698 (`{press, release, flag}`): press to
                 DAT_007a6b10/DAT_007a7414/DAT_007a7410 and release to
                 DAT_007a740c/DAT_007a6b14/DAT_007a6f8c (0x469513..
                 0x4695c7). No release-field gate on these three.
    sign keys    0x103, 0x104 check the triple's release field first:
                 nonzero and the record's key is reset to 0xffff;
                 null and press goes to DAT_007a7404 / DAT_007a7408
                 (0x4695c9..0x469617, the reset at 0x469619)
    ret          RET 0 after the walk

The release-field gate is the `ADD ECX, 0xfffffefd; CMP ECX, 1; JA` in
the 0x103 and 0x104 arms: the unsigned remainder is 0 or 1 exactly for
those two keys. A far negative function index would read outside the
handler table; the fixtures keep the negative ones near the table, in
mapped .data, like the game's own tables.

Fixtures per case: the handler region (a mirror around 0x712698 the
model copies), the 114-record key table (a no-zero pattern with the
case's records written over it), and distinct decoys for the eight
slots. The function makes no calls, so nothing is hooked; the
observables are the eight slot values and the key table image after
the call.

The fixed cases take the three pair keys, both sign keys with a null
and with a set release field, an out-of-range key, the 0x39 bound, a
negative index, the 114th record, an empty table, two records on one
key and key 0xe0. `--mutation-check` plants one defect per run; a
mutant must be caught by a fixed case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4694A0                  # keyconfig_install_callbacks
KEY_TABLE = 0x7A6F90             # the 114-record key table
KEY_SIZE = 0x474                 # 114 records of 10 bytes
N_RECORDS = 114
HANDLERS = 0x712698              # the handler triples {press, release, flag}
HAND_BASE = 0x712400             # the mirror base the fixture writes
HAND_SIZE = 0x1000               # the mirror size
IDX_MAX = 0x39                   # the signed bound on the function index
FFFF = 0xFFFF                    # the "none" key a gated record gets
# the eight slots, in the order the header zeroes them
SLOTS = (0x7A6B10, 0x7A740C, 0x7A7414, 0x7A6B14,
         0x7A7410, 0x7A6F8C, 0x7A7404, 0x7A7408)
# press/release destination per mouse key
PAIRS = {0x100: (0x7A6B10, 0x7A740C),
         0x101: (0x7A7414, 0x7A6B14),
         0x102: (0x7A7410, 0x7A6F8C)}
# sign-slot destination per key
SIGN = {0x103: 0x7A7404, 0x104: 0x7A7408}
DECOYS = {addr: 0x0A0A0000 + i * 0x01010000 for i, addr in enumerate(SLOTS)}
MASK = 0xFFFFFFFF
CALL_LIMIT = 100000


def pattern(size, seed):
    """A block with no zero byte in it, so a zeroed region shows."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def build_hand(spec):
    """The handler mirror: the pattern with the case's triples written
    over it, negative indices landing near the table."""
    img = bytearray(pattern(HAND_SIZE, spec["seed"] & 0xFF))
    for idx, (press, rel) in spec["triples"].items():
        off = HANDLERS + 12 * idx - HAND_BASE
        img[off:off + 4] = (press & MASK).to_bytes(4, "little")
        img[off + 4:off + 8] = (rel & MASK).to_bytes(4, "little")
    return bytes(img)


def build_keys(spec):
    """The key table: the pattern with the case's records over it."""
    img = bytearray(pattern(KEY_SIZE, (spec["seed"] * 7 + 3) & 0xFF))
    for pos, (idx, key) in spec["recs"].items():
        base = 10 * pos
        img[base:base + 4] = (idx & MASK).to_bytes(4, "little")
        img[base + 4:base + 6] = (key & FFFF).to_bytes(2, "little")
    return bytes(img)


def model(case, mutation=None):
    keys = bytearray(case["key_img"])
    hand = case["hand_img"]
    if mutation == "header_zero_skipped":
        slots = dict(case["decoys"])
    elif mutation == "header_zero_partial":
        slots = {addr: 0 for addr in SLOTS[:4]}
        slots.update({addr: case["decoys"][addr] for addr in SLOTS[4:]})
    else:
        slots = {addr: 0 for addr in SLOTS}

    def field(idx, off):
        j = HANDLERS + 12 * idx + off - HAND_BASE
        return int.from_bytes(hand[j:j + 4], "little")

    count = 113 if mutation == "loop_misses_last" else N_RECORDS
    stride = 8 if mutation == "stride_wrong" else 10
    for i in range(count):
        base = stride * i
        if mutation == "key_word_offset":
            key = int.from_bytes(keys[base + 5:base + 7], "little")
        else:
            key = int.from_bytes(keys[base + 4:base + 6], "little")
        if key <= 0xdf:
            continue
        raw = int.from_bytes(keys[base:base + 4], "little")
        if mutation == "idx_unsigned":
            if raw >= IDX_MAX:
                continue
            idx = raw
        elif raw >= 0x80000000:
            idx = raw - 0x100000000
            if idx >= (IDX_MAX + 1 if mutation == "idx_bound_off_by_one"
                       else IDX_MAX):
                continue
        else:
            idx = raw
            if idx >= (IDX_MAX + 1 if mutation == "idx_bound_off_by_one"
                       else IDX_MAX):
                continue
        rel_off = 8 if mutation == "rel_field_offset" else 4
        press = field(idx, 0)
        rel = field(idx, rel_off)
        gate = key in (0x103, 0x104)
        if mutation == "flag_check_all":
            gate = True
        if mutation == "flag_check_none":
            gate = False
        if gate and rel != 0:
            if mutation != "no_ffff_mark":
                keys[base + 4:base + 6] = FFFF.to_bytes(2, "little")
            continue
        dk = key + 1 if mutation == "k_off_by_one" else key
        if dk in PAIRS:
            p_addr, r_addr = PAIRS[dk]
            if mutation == "slot_dest_swap":
                if dk == 0x101:
                    p_addr, r_addr = PAIRS[0x102]
                elif dk == 0x102:
                    p_addr, r_addr = PAIRS[0x101]
            if mutation == "press_rel_swapped":
                press, rel = rel, press
            slots[p_addr] = press
            slots[r_addr] = rel
        elif dk in SIGN:
            addr = SIGN[dk]
            if mutation == "sign_slot_swap":
                addr = SIGN[0x104 if dk == 0x103 else 0x103]
            slots[addr] = press
    return {"slots": tuple(slots[addr] for addr in SLOTS),
            "keys": bytes(keys)}


MUTATIONS = ("header_zero_skipped", "header_zero_partial",
             "flag_check_all", "flag_check_none", "press_rel_swapped",
             "slot_dest_swap", "sign_slot_swap", "no_ffff_mark",
             "k_off_by_one", "rel_field_offset", "loop_misses_last",
             "stride_wrong", "idx_unsigned", "idx_bound_off_by_one",
             "key_word_offset")

OBSERVABLES = ("slots", "keys")


class Rig:
    """One emulator; each case writes the handler mirror, the key table
    and the eight slot decoys into .data. The function makes no calls,
    so nothing is hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)

    def setup(self, spec):
        m = self.machine
        hand_img = build_hand(spec)
        key_img = build_keys(spec)
        m.mu.mem_write(HAND_BASE, hand_img)
        m.mu.mem_write(KEY_TABLE, key_img)
        decoys = dict(DECOYS)
        for addr, value in decoys.items():
            m.w32(addr, value)
        return dict(spec, hand_img=hand_img, key_img=key_img, decoys=decoys)

    def run(self, case):
        m = self.machine
        m.call(FUNC, limit=CALL_LIMIT)
        if m.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise RuntimeError("did not return")

    def observe(self):
        m = self.machine
        return {"slots": tuple(m.r32(addr) for addr in SLOTS),
                "keys": bytes(m.read(KEY_TABLE, KEY_SIZE))}


def spec(seed=1, recs=(), triples=()):
    return {"seed": seed, "recs": dict(recs), "triples": dict(triples)}


def fixed_cases():
    """The three pair keys, both sign keys with a null and with a set
    release field, the bounds, a negative index, the 114th record, an
    empty table, two records on one key and key 0xe0."""
    t = {3: (0x41A003, 0x42B003), 5: (0x41A005, 0x42B005),
         9: (0x41A009, 0x42B009), 11: (0x41A00B, 0),
         12: (0x41A00C, 0x42B00C), 13: (0x41A00D, 0x42B00D),
         14: (0x41A00E, 0x42B00E), 15: (0x41A00F, 0x42B00F),
         16: (0x41A010, 0x42B010), 0x38: (0x41A038, 0x42B038),
         0x39: (0x41A039, 0x42B039), -3: (0x43C003, 0x44D003),
         20: (0x41A014, 0x42B014), 1: (0x41A001, 0x42B001),
         2: (0x41A002, 0x42B002), 30: (0x41A01E, 0x42B01E),
         4: (0x41A004, 0x42B004)}
    return [
        spec(1, [(0, (3, 0x100))], t),          # f1 key 0x100 pair
        spec(2, [(0, (5, 0x101))], t),          # f2 key 0x101 pair
        spec(3, [(0, (9, 0x102))], t),          # f3 key 0x102 pair
        spec(4, [(0, (11, 0x103))], t),         # f4 sign, release null
        spec(5, [(0, (12, 0x103))], t),         # f5 sign, release set
        spec(6, [(0, (13, 0x104))], t),         # f6 sign 0x104, set
        spec(7, [(0, (14, 0x100))], t),         # f7 pair, release set
        spec(8, [(0, (15, 0x105))], t),         # f8 key past the range
        spec(9, [(0, (16, 0xdf))], t),          # f9 key at the low bound
        spec(10, [(0, (0x39, 0x101))], t),      # f10 index at the bound
        spec(11, [(0, (0x38, 0x102))], t),      # f11 last valid index
        spec(12, [(0, (-3, 0x101))], t),        # f12 negative index
        spec(13, [(113, (20, 0x101))], t),      # f13 the 114th record
        spec(14),                               # f14 empty table
        spec(15, [(30, (1, 0x100)), (40, (2, 0x100))], t),  # f15 one key
        spec(16, [(0, (30, 0x104))], t),        # f16 sign 0x104, null
        spec(17, [(0, (4, 0xe0))], t),          # f17 key 0xe0
    ]


def random_case(rng):
    n = rng.randrange(1, 21)
    positions = rng.sample(range(N_RECORDS), n)
    recs = []
    triples = {}
    for pos in positions:
        pick = rng.randrange(10)
        if pick < 4:
            idx = rng.choice([-1, -2, -3, -4, -5, -6, -7, -8,
                              rng.randrange(0, IDX_MAX + 1)])
        elif pick < 6:
            idx = rng.randrange(IDX_MAX, 0x3F000000)
        else:
            idx = rng.randrange(0, IDX_MAX)
        key = rng.choice([0xFFFF, rng.randrange(0x10000),
                          rng.randrange(0xde, 0x107),
                          rng.randrange(0x100, 0x105)])
        recs.append((pos, (idx, key)))
        if -8 <= idx <= 0x39:
            press = 0x410000 + rng.randrange(0x10000)
            rel = 0 if rng.randrange(5) < 2 else 0x420000 + rng.randrange(0x10000)
            triples[idx] = (press, rel)
    return spec(rng.getrandbits(31), recs, triples)


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, case_spec in enumerate(cases):
        enriched = rig.setup(case_spec)
        rig.run(enriched)
        got = rig.observe()
        want = model(enriched, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={case_spec!r} "
                        f"{name}: got={brief(got[name])} "
                        f"want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} "
          "keyconfig_install_callbacks")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()