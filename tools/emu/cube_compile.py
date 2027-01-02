#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Horadric Cube recipe input/output compilers (0x00668600, 0x00668a90) vs game.exe 1.14d.

    uv run python cube_compile.py --exe /path/to/Game.exe --mutation-check
    uv run python cube_compile.py --exe /path/to/Game.exe gen 2000 1 > /tmp/cc.txt
    uv run python cube_compile.py --exe /path/to/Game.exe game /tmp/cc.txt | tr -d '\\r' > /tmp/cc_game.txt
    uv run python cube_compile.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/cube_compile_cases.inc

Run unhooked (no MPQ files required):
- FUN_00668600 (compile_cube_input, 1,157 B)
- FUN_00668a90 (compile_cube_output, 1,510 B)
- Callees run unhooked: item_row_by_code (0x633640), code4_pad_c (0x668510),
  cube_token_number (0x6685c0), binary-search lookup (0x6bd130),
  and CRT helpers (0x681ebb, 0x6841e9, 0x688990).

Hooked (external string-hash lookup only):
- 0x6bd3c0 (case-insensitive index lookup for UniqueItems/SetItems names, ret 0xc).
"""
# gaps-runs: 0x668600 0x668a90
import random
import struct
import sys

import emu

# Synthetic tables (fixed ids, matching tests/test_cube_compile.cpp).
SYNTH_TYPES = (
    b"ring",
    b"weap",
    b"armo",
    b"dual",  # also in SYNTH_ITEMS: tests type-first (input) vs code-first (output)
    b"t4ch",  # 4-char type code boundary
    b"amul",
)

SYNTH_ITEMS = (
    b"hax ",
    b"r01 ",
    b"dual",  # same 4-byte code as SYNTH_TYPES[3]
    b"i4ch",  # 4-char item code boundary
    b"rin ",
    b"amu ",
)

SYNTH_UNIQUES = (
    ("The Stone of Jordan", b"rin ", 39),
    ("Gull", b"hax ", 6),
)

SYNTH_SETS = (
    ("Angelic Halo", b"rin ", 17),
    ("Isenhart's Case", b"dual", 11),
)

UNIQ_SENTINEL = 0x11111111
SET_SENTINEL = 0x22222222
UNIQ_STRIDE = 0x14C
SET_STRIDE = 0x1B8
ITEM_STRIDE = 0x1A8

IN_HEADS = (
    "",
    "any",
    "ANY",
    "Any",
    "ring",
    "weap",
    "armo",
    "dual",
    "t4ch",
    "amul",
    "hax",
    "r01",
    "i4ch",
    "rin",
    "amu",
    "The Stone of Jordan",
    "the stone of jordan",
    "Gull",
    "gull",
    "Angelic Halo",
    "Isenhart's Case",
    "unknown_item",
    "toolong",
)

OUT_HEADS = (
    "",
    "Cow Portal",
    "cow portal",
    "Pandemonium Portal",
    "pandemonium portal",
    "Pandemonium Finale Portal",
    "pandemonium finale portal",
    "usetype",
    "USETYPE",
    "useitem",
    "USEITEM",
    "dual",
    "hax",
    "r01",
    "i4ch",
    "rin",
    "amu",
    "ring",
    "weap",
    "armo",
    "t4ch",
    "amul",
    "The Stone of Jordan",
    "the stone of jordan",
    "Gull",
    "Angelic Halo",
    "Isenhart's Case",
    "unknown_out",
)

IN_MODS = (
    "qty=1",
    "qty=2",
    "qty=3",
    "qty=12",
    "low",
    "nor",
    "hiq",
    "mag",
    "set",
    "rar",
    "uni",
    "crf",
    "tmp",
    "nos",
    "sock",
    "noe",
    "eth",
    "upg",
    "bas",
    "exc",
    "eli",
    "nru",
    "NOE",
    "bogus",
)

OUT_MODS = (
    "qty=1",
    "qty=5",
    "pre=7",
    "pre=42",
    "suf=9",
    "suf=123",
    "low",
    "nor",
    "hiq",
    "mag",
    "set",
    "rar",
    "uni",
    "crf",
    "tmp",
    "eth",
    "sock=2",
    "sock=4",
    "mod",
    "uns",
    "rem",
    "reg",
    "exc",
    "eli",
    "rep",
    "rch",
    "ETH",
    "bogus",
)

MUTANTS = {
    "in any len 4": (0x668673, b"\x83\xf8\x04", b"\x83\xf8\x02"),
    "in item flag 1": (0x66868E, b"\x66\x83\x08\x01", b"\x66\x83\x08\x02"),
    "in type flag 2": (0x6686D5, b"\x66\x83\x09\x02", b"\x66\x83\x09\x01"),
    "in uniq flag 0x41": (0x668760, b"\x66\x83\x08\x41", b"\x66\x83\x08\x40"),
    "in uniq qual 7": (0x668767, b"\xc6\x40\x06\x07", b"\xc6\x40\x06\x06"),
    "in set qual 5": (0x6687AD, b"\xc6\x40\x06\x05", b"\xc6\x40\x06\x04"),
    "in eli flag 0x400": (0x668A4C, b"\x66\x81\x08\x00\x04", b"\x66\x81\x08\x00\x02"),
    "in nru flag 0x800": (0x668A68, b"\x66\x81\x08\x00\x08", b"\x66\x81\x08\x00\x04"),
    "out cow 1": (0x668AF9, b"\xc6\x43\x08\x01", b"\xc6\x43\x08\x02"),
    "out usetype ff": (0x668B44, b"\xc6\x43\x08\xff", b"\xc6\x43\x08\xfe"),
    "out code fc": (0x668BD7, b"\xc6\x43\x08\xfc", b"\xc6\x43\x08\xfd"),
    "out type fd": (0x668C21, b"\xc6\x43\x08\xfd", b"\xc6\x43\x08\xfc"),
    "out reg ff": (0x668FEA, b"\xc6\x40\x08\xff", b"\xc6\x40\x08\xfe"),
    "out rch 400": (0x669059, b"\x66\x81\x08\x00\x04", b"\x66\x81\x08\x00\x02"),
}


def _make_expr(rng, heads, mods, is_output):
    head = rng.choice(heads)
    if head == "":
        return '""' if rng.randrange(2) else ""
    parts = [head]
    pre_count = 0
    suf_count = 0
    num_mods = rng.randrange(5)
    for _ in range(num_mods):
        mod = rng.choice(mods)
        if is_output and mod.startswith("pre="):
            if pre_count >= 3:
                continue
            pre_count += 1
        if is_output and mod.startswith("suf="):
            if suf_count >= 3:
                continue
            suf_count += 1
        parts.append(mod)
    text = ",".join(parts)
    if rng.randrange(4) == 0:
        text = '"' + text + '"'
    return text


def gen(count, seed):
    """Generate deterministic compile_cube_input and compile_cube_output cases."""
    rng = random.Random(seed)
    fixed = [
        "in|",
        'in|""',
        "in|any",
        "in|dual,qty=2,upg",
        "in|t4ch,nos,noe,bas,nru",
        "in|i4ch,sock,eth,exc,eli",
        "in|The Stone of Jordan,qty=1",
        'in|"Angelic Halo,qty=2,eth"',
        "in|Gull,nos",
        "in|rin,bogus,eth",
        "in|hax,low,nor,hiq,mag,set,rar,uni,crf,tmp",
        "out|",
        'out|""',
        "out|Cow Portal",
        "out|pandemonium portal",
        "out|Pandemonium Finale Portal",
        "out|usetype,mag,sock=2,eth",
        "out|useitem,mod,uns,rem,rep,rch",
        "out|dual,qty=3,pre=7,suf=9,exc,eli",
        "out|ring,reg,qty=1",
        "out|The Stone of Jordan,qty=2,eth",
        "out|Angelic Halo,qty=5,eth,mod",
        "out|Isenhart's Case,sock=3",
        "out|usetype,pre=1,pre=2,pre=3,suf=4,suf=5,suf=6",
    ]
    for idx in range(count):
        if idx < len(fixed):
            yield fixed[idx]
            continue
        if idx % 2 == 0:
            yield "in|" + _make_expr(rng, IN_HEADS, IN_MODS, is_output=False)
        else:
            yield "out|" + _make_expr(rng, OUT_HEADS, OUT_MODS, is_output=True)


class Harness:
    """Emulator harness running FUN_00668600 and FUN_00668a90 with synthetic tables."""

    def __init__(self, exe=None, mutant=None):
        """Initialize synthetic ItemTypes/Items/UniqueItems/SetItems globals."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        self.str_buf = e.alloc(0x200)
        self.out_buf = e.alloc(0x80)

        # Real sorted 8-byte (u32 key, u32 idx) tables for 0x6bd130 binary search.
        self.types_hdr = self._make_code_table(SYNTH_TYPES)
        self.items_hdr = self._make_code_table(SYNTH_ITEMS)
        self.items_rows = e.alloc(len(SYNTH_ITEMS) * ITEM_STRIDE)
        e.mu.mem_write(self.items_rows, b"\x00" * (len(SYNTH_ITEMS) * ITEM_STRIDE))
        for idx, code in enumerate(SYNTH_ITEMS):
            e.view("item_record", self.items_rows + idx * ITEM_STRIDE).code = int.from_bytes(code, "little")

        self.uniq_rows = e.alloc(len(SYNTH_UNIQUES) * UNIQ_STRIDE)
        e.mu.mem_write(self.uniq_rows, b"\x00" * (len(SYNTH_UNIQUES) * UNIQ_STRIDE))
        for idx, (_name, code, lvl) in enumerate(SYNTH_UNIQUES):
            base = self.uniq_rows + idx * UNIQ_STRIDE
            e.w32(base + 0x28, int.from_bytes(code, "little"))
            e.mu.mem_write(base + 0x34, bytes((lvl,)))

        self.set_rows = e.alloc(len(SYNTH_SETS) * SET_STRIDE)
        e.mu.mem_write(self.set_rows, b"\x00" * (len(SYNTH_SETS) * SET_STRIDE))
        for idx, (_name, code, lvl) in enumerate(SYNTH_SETS):
            base = self.set_rows + idx * SET_STRIDE
            set_rec = e.view("set_item", base)
            set_rec.code = int.from_bytes(code, "little")
            set_rec.level = lvl

        e.w32(0x96C824, self.types_hdr)
        e.w32(0x96BCC4, self.items_hdr)
        e.w32(0x96CA5C, self.items_rows)
        e.w32(0x96C850, UNIQ_SENTINEL)
        e.w32(0x96C854, self.uniq_rows)
        e.w32(0x96C844, SET_SENTINEL)
        e.w32(0x96C848, self.set_rows)

        self.uniq_map = {name.lower(): idx for idx, (name, _c, _l) in enumerate(SYNTH_UNIQUES)}
        self.set_map = {name.lower(): idx for idx, (name, _c, _l) in enumerate(SYNTH_SETS)}

        def on_name_lookup(em):
            sentinel = em.arg(0)
            ptr = em.arg(1)
            text = em.cstr(ptr).lower()
            if sentinel == UNIQ_SENTINEL:
                return self.uniq_map.get(text, -1) & 0xFFFFFFFF
            if sentinel == SET_SENTINEL:
                return self.set_map.get(text, -1) & 0xFFFFFFFF
            return 0xFFFFFFFF

        e.hook(0x6BD3C0, on_name_lookup, 3)

    def _make_code_table(self, codes):
        e = self.e
        pairs = sorted((int.from_bytes(code, "little"), idx) for idx, code in enumerate(codes))
        entries_addr = e.alloc(len(pairs) * 8)
        for slot, (key, idx) in enumerate(pairs):
            e.mu.mem_write(entries_addr + slot * 8, struct.pack("<II", key, idx))
        hdr = e.alloc(12)
        e.mu.mem_write(hdr, struct.pack("<III", len(pairs), 0, entries_addr))
        return hdr

    def _write_text(self, text):
        raw = text.encode("latin1") + b"\x00"
        self.e.mu.mem_write(self.str_buf, raw)
        return self.str_buf

    def run(self, case):
        """Run one pipe-delimited case (in|<text> or out|<text>) and format output."""
        e = self.e
        kind, text = case.split("|", 1)
        e.mu.mem_write(self.out_buf, b"\x00" * 0x54)
        ptr = self._write_text(text)

        if kind == "in":
            ret = e.call(0x668600, self.out_buf, regs={"eax": ptr}, require_return=True)
            flags, item_id, named, quality, qty = struct.unpack_from("<HHHBB", e.read(self.out_buf, 8))
            return f"{ret}:{flags}:{item_id}:{named}:{quality}:{qty}"

        if kind == "out":
            ret = e.call(0x668A90, self.out_buf, regs={"eax": ptr}, require_return=True)
            raw = e.read(self.out_buf, 0x18)
            flags, item_id, named, quality, qty, out_kind = struct.unpack_from("<HHHBBB", raw, 0)
            ilvl = raw[0x0B]
            pres = struct.unpack_from("<HHH", raw, 0x0C)
            sufs = struct.unpack_from("<HHH", raw, 0x12)
            pre_str = ",".join(str(val) for val in pres)
            suf_str = ",".join(str(val) for val in sufs)
            return f"{ret}:{flags}:{item_id}:{named}:{quality}:{qty}:{out_kind}:{ilvl}:{pre_str}:{suf_str}"

        raise ValueError(f"unknown cube_compile case kind: {kind}")


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    harness = Harness(exe, mutant)
    for case in cases:
        yield harness.run(case)


def _c_escape(text):
    return text.replace("\\", "\\\\").replace('"', '\\"')


def main():
    """CLI: --mutation-check | gen N SEED | game CASES | inc N SEED, with --exe GAME."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 >= len(args):
            raise SystemExit("cube_compile.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(2000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"cube_compile.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("cube_compile.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.rstrip("\r\n") for line in file if line.rstrip("\r\n")], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("cube_compile.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/cube_compile.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{_c_escape(case)}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
