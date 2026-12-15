# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00477ca0 (logon_tcpip_packet) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python logon_tcpip_packet.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00477ca0

FUN_00477ca0 (0x477ca0..0x477d9e, ECX = a name string, plain RET): builds the
TCP/IP logon packet that battlenet.md describes as "0x67 (0x477ca0, 46 bytes)"
and hands it to the queue sender FUN_0052ae50 as id 0x2e. net-join.md:1028 has
it called from FUN_0044f360 with ECX pointing at a product-name global.

The body, seen in the disassembly of 0x477ca0..0x477d9e (DumpBytes + Disasm on
2026-12-14), with `base` = [EBP-0x30] the packet buffer and O = DAT_007a0438:

    1. base[0] = 0x67; FUN_004135d0(base+1, ECX, 0x7fffffff) copies the name
       string with NUL termination (it runs for real here — verified as a plain
       stop-at-NUL copy whose return is the length + 1).
    2. base[17] = 3 when DAT_007a0610 == 0, 1 when it is 6, 2 when it is 8, else 0.
    3. base[18] = AL from FUN_0047aa20() when the bit-8 test at 0x47aa30 returns
       nonzero (bit 8 of DAT_00712efc), else the byte at 0x7a0522.
    4. base[45] = AL from FUN_00525150().
    5. When the dword at O+0x209 reads 0 it is set to 4 and OR'd with 0x100000,
       so it becomes 0x100004; then base[37] takes the word at O+0x207,
       base[39..42] the dword at O+0x209, base[19] the byte at O+0x20d,
       base[43] the byte at O+0x20e and base[44] the byte at O+0x20f.
    6. base[20] takes the byte at O+0x210, then FUN_004135d0(base+21, the global
       string at 0x7a05c4, 0x7fffffff) copies the character name over bytes 21+.
    7. FUN_0052ae50(0x2e, 0, base) (RET 0xc) sends it; the two counters
       DAT_007a6af8 and DAT_007a6b00 then gain 0x2e and 1.

The oracle sets the globals, hooks the two value functions and the sender as
recorders, and compares an ordered write map: every byte the model expects the
body to place in `base` (string copies expand into their bytes), applied in
disassembly order so a long character name visibly clobbers the fields it
overlaps (net-join.md's table of the packet has +21 as the 16-byte "character
name"). The send snapshot must carry exactly those values at those offsets,
plus its id and the zero second argument; the counter deltas close the run. A
mutant plants one wrong rule in the model and must disagree on a case.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

FUNC = 0x477CA0
NAME = "logon_tcpip_packet"
STRCOPY = 0x4135D0        # base+1, ECX name; runs for real (stop-at-NUL copy)
FLAGS8 = 0x47AA30         # game_flags_bit8: bit 8 of DAT_00712efc; runs for real
AA20 = 0x47AA20           # returns the expansion-style byte, hooked as a recorder
LOCALE = 0x525150         # returns the locale byte, hooked as a recorder
SEND = 0x52AE50           # queue sender (id, 0, buffer), RET 0xc

PRODUCT_GLOBAL = 0x7A0610
FLAG_BYTE_GLOBAL = 0x7A0522
FLAGS8_GLOBAL = 0x712EFC          # DAT_00712efc holds bit 8 at 0x100
OBJECT_GLOBAL = 0x7A0438
CHARNAME_STR_GLOBAL = 0x7A05C4       # DAT_007a05c4, the character name (named in names.tsv)
COUNTER_A = 0x7A6AF8              # += 0x2e per send
COUNTER_B = 0x7A6B00              # += 1 per send

HEADER = 0x67                 # the packet's first byte


def plan(case, mutation=None):
    """The ordered write map for this spec; entries are (offset, value) pairs."""
    writes = {}                        # offset -> byte, last write wins

    def put(offset, value):
        writes[offset] = value & 0xFF

    name = case["name"]
    put(0, HEADER if mutation != "header_byte_wrong" else 0x68)
    start = 1 + (1 if mutation == "name_off_by_one" else 0)
    # the native copier stops at the first NUL of src; each case string ends with one
    for index, byte in enumerate(name):           # through that terminating NUL
        put(start + index, byte)
    if mutation == "product_map_broken":
        product = {0: 3, 6: 2, 8: 1}.get(case["product"], 0)     # two branches swapped
    else:
        product = {0: 3, 6: 1, 8: 2}.get(case["product"], 0)     # the disasm chain at 0x477cb9..
    put(17, product)

    charname = case["charname"]
    cstart = 21 + (1 if mutation == "charname_off_by_one" else 0)
    flags = case["aa20_val"]
    if case["bit8"]:
        if mutation == "flags_source_swapped":
            flags = case["flag_byte"]
        put(18, flags)
    else:
        put(18, case["flag_byte"])

    locale = case["locale_val"]
    put(45, locale)

    o209 = case["o209"]
    if o209 == 0 and mutation != "o209_default_wrong":
        o209 = 0x100004                          # set to 4, then OR with 0x100000
    word = case["o207"] & 0xFFFF
    dword = o209
    swap = mutation == "object_field_swap"       # the two adjacent bytes trade places
    put(37, word)
    put(38, (word >> 8) & 0xFF)
    for index in range(4):
        put(39 + index, (dword >> (8 * index)) & 0xFF)
    put(19, case["o20d"])
    put(43 if not swap else 44, case["o20e"])
    put(44 if not swap else 43, case["o20f"])
    put(20, case["o210"])

    for index, byte in enumerate(charname):      # the charname copy runs last and can clobber
        put(cstart + index, byte)                # the fields it overlaps (bytes 37..44)
    return writes


def fixed_cases():
    """Specs; each also drives at least one mutant to disagree."""
    return [
        {"name": b"Probe\0", "product": 8, "bit8": False, "flag_byte": 5,
         "aa20_val": 9, "locale_val": 3, "o207": 0x1234, "o209": 0x100004,
         "o20d": 1, "o20e": 2, "o20f": 3, "o210": 7, "charname": b"1.14d\0"},
        # the bit-8 branch: aa20's answer wins over the global byte (they differ).
        {"name": b"\0", "product": 6, "bit8": True, "flag_byte": 5,
         "aa20_val": 9, "locale_val": 0, "o207": 0xABCD, "o209": 1,
         "o20d": 4, "o20e": 6, "o20f": 8, "o210": 2, "charname": b"xp\0"},
        # the zero default: O+0x209 == 0 must reach the buffer as 0x100004.
        {"name": b"A\0", "product": 0, "bit8": False, "flag_byte": 7,
         "aa20_val": 1, "locale_val": 6, "o207": 0, "o209": 0,
         "o20d": 0, "o20e": 0, "o20f": 0, "o210": 0, "charname": b"v\0"},
        # a name long enough to reach the product byte: the MOV at base[17] wins.
        {"name": b"abcdefghijklmnopqrs\0", "product": 3, "bit8": False, "flag_byte": 2,
         "aa20_val": 4, "locale_val": 5, "o207": 9, "o209": 0x100004,
         "o20d": 6, "o20e": 7, "o20f": 8, "o210": 9, "charname": b"1.15c\0"},
        # 16 non-NUL bytes then the NUL: the copy reaches and zeroes byte 37, the
        # low byte of o207, which starts nonzero (0xFFFF).
        {"name": b"Zed\0", "product": 6, "bit8": False, "flag_byte": 1,
         "aa20_val": 2, "locale_val": 4, "o207": 0xFFFF, "o209": 0x100004,
         "o20d": 3, "o20e": 4, "o20f": 5, "o210": 6, "charname": b"ABCDEFGHIJKLMNOP\0"},
    ]


def random_case(rng):
    name = bytes(rng.randrange(0x20, 0x7F) for _ in range(rng.randrange(0, 20))) + b"\0"
    charname_pool = (b"1.14d\0", b"xp\0", b"v9\0", b"\0", b"d2goldbeta\0", b"q\0")
    return {"name": name,
            "product": rng.choice((0, 6, 8, rng.randrange(0, 16))),
            "bit8": rng.random() < 0.5,
            "flag_byte": rng.randrange(256),
            "aa20_val": rng.randrange(256),
            "locale_val": rng.randrange(256),
            "o207": rng.getrandbits(16),
            "o209": rng.choice((0, 0x100004, rng.getrandbits(32))),
            "o20d": rng.randrange(256), "o20e": rng.randrange(256),
            "o20f": rng.randrange(256), "o210": rng.randrange(256),
            "charname": rng.choice(charname_pool)}


MUTATIONS = ("header_byte_wrong", "name_off_by_one", "product_map_broken", "flags_source_swapped",
             "charname_off_by_one", "object_field_swap", "o209_default_wrong")


class Rig:
    """One emulator; each case sets the globals and captures the send snapshot."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.snapshot = None
        self.snapshot_len = 0
        for addr, fn, nstack in ((AA20, self._aa20, 0), (LOCALE, self._locale, 0),
                                  (SEND, self._send, 3)):
            self.machine.hook(addr, fn, nstack)

    def _aa20(self, e):
        return self.aa20_val & 0xFF

    def _locale(self, e):
        return self.locale_val & 0xFF

    def _send(self, e):
        buf = e.arg(2) & 0xFFFFFFFF
        self.events.append(("send", e.arg(0) & 0xFFFFFFFF, e.arg(1) & 0xFFFFFFFF))
        self.snapshot = bytes(self.machine.mu.mem_read(buf, 48))
        return 0

    def run(self, case):
        m = self.machine
        self.events = []
        self.snapshot = None
        self.aa20_val = case["aa20_val"]
        self.locale_val = case["locale_val"]

        counter_a = m.r32(COUNTER_A)
        counter_b = m.r32(COUNTER_B)
        name_ptr = m.put(case["name"])
        m.mu.mem_write(CHARNAME_STR_GLOBAL, case["charname"])   # the src is that fixed global

        m.w32(PRODUCT_GLOBAL, case["product"])
        m.mu.mem_write(FLAG_BYTE_GLOBAL, bytes([case["flag_byte"]]))
        m.w32(FLAGS8_GLOBAL, 0x100 if case["bit8"] else 0)   # bit 8 of DAT_00712efc
        o = m.alloc(0x240)
        m.w32(OBJECT_GLOBAL, o)
        m.w32(o + 0x209, case["o209"])           # the body may rewrite this one
        m.mu.mem_write(o + 0x207, (case["o207"] & 0xFFFF).to_bytes(2, "little"))
        m.mu.mem_write(o + 0x20d, bytes([case["o20d"], case["o20e"], case["o20f"], case["o210"]]))

        ret = m.call(FUNC, ecx=name_ptr, limit=2_000_000)
        return {"ret": ret & 0xFFFFFFFF, "events": list(self.events),
                "eip": m.mu.reg_read(UC_X86_REG_EIP),
                "snapshot": self.snapshot,
                "counter_a": (m.r32(COUNTER_A) - counter_a) & 0xFFFFFFFF,
                "counter_b": (m.r32(COUNTER_B) - counter_b) & 0xFFFFFFFF}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = plan(case, mutation)
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip=0x{got['eip']:08x}"
        if got["events"] != [("send", 0x2E, 0)]:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} send events: got={got['events']!r}"
        snap = got["snapshot"] or b""
        for offset, value in sorted(expected.items()):
            if offset >= len(snap):
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} offset {offset}: snapshot too short ({len(snap)})"
            if snap[offset] != value:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} byte {offset}: "
                        f"got={snap[offset]:#x} want={value:#x}")
        if got["counter_a"] != 0x2E or got["counter_b"] != 1:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} counters: got={(got['counter_a'], got['counter_b'])}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=3)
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