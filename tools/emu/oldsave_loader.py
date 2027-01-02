#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Pre-1.09 .d2s save loader primitives vs game.exe 1.14d (issue #1235).

    uv run python oldsave_loader.py --exe /path/to/Game.exe --mutation-check
    uv run python oldsave_loader.py --exe /path/to/Game.exe gen 2000 1 > /tmp/old.txt
    uv run python oldsave_loader.py --exe /path/to/Game.exe game /tmp/old.txt | tr -d '\\r' > /tmp/old_game.txt
    uv run python oldsave_loader.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/d2s_old_cases.inc

Run unhooked (no MPQ files required):
- bit_init (0x00410e40), bit_bytes_used (0x00410e90),
  bit_read_u (0x00411020), bit_read_s (0x00411030)
- oldsave_item_make (0x00530f40)
- FUN_00532f30 (pre-1.09 JM binary item record parser, all 4 branches)
- FUN_005337f0 (old item section version dispatch)
- FUN_005339a0 (pre-1.09 corpse section reader — last untouched function)
- FUN_00533a70 (pre-1.09 merc exp-per-level factor table)
- merc_exp_for_level (0x00533bf0)
- FUN_00533f70 (pre-1.09 extra hotkeys + weapon-swap pair remap)
- flag_test (0x006287a0)
- merc_exp_calc (0x00663790)

Hooked (external table/item/client sinks):
oldsave_items v47 (0x533350), oldsave_items v48+ (0x5335e0),
corpse_item_read (0x533850), item_make (0x558d90), item_set_page (0x628280),
item_set_owner (0x629df0), player_client_get (0x5531c0), client_set_slot (0x5390a0),
player_set_switch_skill_a (0x623300), player_set_switch_skill_b (0x623350),
hireling_row (0x6562f0), items_index (0x6335a0),
legacy_item_row (0x6335f0), item_code_to_class (0x633680).
"""
# gaps-runs: 0x410e40 0x410e90 0x411020 0x411030 0x530f40 0x532f30 0x5337f0
# gaps-runs: 0x5339a0 0x533a70 0x533bf0 0x533f70 0x6287a0 0x663790
import random
import struct
import sys

import emu
from unicorn.x86_const import UC_X86_REG_EDX

MUTANTS = {
    "item_make ver_28=1": (0x530FD1, b"\x66\xc7\x45\xa0\x01\x00", b"\x66\xc7\x45\xa0\x02\x00"),
    "item_parse compact flag": (0x532F60, b"\x68\x00\x00\x10\x00", b"\x68\x00\x00\x40\x00"),
    "item_parse legacy len 0x19": (0x533224, b"\xb8\x19\x00\x00\x00", b"\xb8\x1a\x00\x00\x00"),
    "dispatch ver 0x47": (0x5337F6, b"\x83\xf8\x47", b"\x83\xf8\x46"),
    "corpse ver range 0x19": (0x5339B2, b"\x83\xf9\x19", b"\x83\xf9\x18"),
    "corpse JM magic": (0x5339C8, b"\x66\x81\x3e\x4a\x4d", b"\x66\x81\x3e\x4a\x4e"),
    "merc_factor type0 lvl 0x31": (0x533A8A, b"\x83\xfa\x31", b"\x83\xfa\x30"),
    "merc_exp start lvl 1": (0x533BF9, b"\xbf\x01\x00\x00\x00", b"\xbf\x02\x00\x00\x00"),
    "hotkey remap range 0x3c": (0x533FB9, b"\x83\xf9\x3c", b"\x83\xf9\x3b"),
    "hotkey remap add 0x41": (0x533FBE, b"\x83\xc0\x41", b"\x83\xc0\x42"),
    "merc_exp_calc imul": (0x66379F, b"\x0f\xaf\x45\x0c", b"\x90\x90\x90\x90"),
}

# Synthetic legacy index -> (item_id, 4-byte code LE)
LEGACY_CODES = {
    0: (10, 0x20786168),  # "hax "
    1: (11, 0x20777373),  # "ssw "
    2: (12, 0x20637562),  # "buc "
    3: (13, 0x20706163),  # "cap "
}
CODE_TO_ID = {
    0x20726165: 99,  # "ear "
    0x20786168: 10,
    0x20777373: 11,
    0x20637562: 12,
    0x20706163: 13,
    0x20317068: 55,  # "hp1 "
}


def s32(v):
    """Interpret unsigned 32-bit value as signed int32."""
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def gen(count, seed):
    """Generate cases covering all pre-1.09 loader functions."""
    rng = random.Random(seed)
    kinds = ("item_parse", "item_make", "dispatch", "corpse", "merc_factor", "merc_exp", "hotkeys")
    for idx in range(count):
        kind = kinds[idx] if idx < len(kinds) else rng.choice(kinds)
        if kind == "item_parse":
            branch = rng.randrange(4)
            flags = [0x00300000, 0x00310000, 0x00100000, 0x00010000, 0x00000000][rng.randrange(5)]
            if branch == 0:
                flags |= 0x00300000
            elif branch == 1:
                flags = (flags & ~0x00200000) | 0x00100000
            elif branch == 2:
                flags = (flags & ~0x00300000) | 0x00010000
            else:
                flags &= ~0x00310000
            raw = bytearray(struct.pack("<I", flags))
            raw += bytes(rng.randrange(256) for _ in range(32))
            yield f"item_parse {raw.hex()}"
        elif kind == "item_make":
            flags = rng.choice((0, 0x10000, 0x100000, 0x300000))
            grid = rng.randrange(0, 4096)
            item_id = rng.randrange(-1, 500)
            x_off = rng.randrange(0, 8)
            qual = rng.randrange(0, 10)
            seed_lo = rng.randint(-10000, 10000)
            lvl = rng.randrange(0, 100)
            gfx = rng.randrange(0, 32)
            px = rng.randrange(0, 32)
            py = rng.randrange(0, 8)
            owner = rng.randint(-128, 127)
            e0 = rng.randrange(0, 0x10000)
            e1 = rng.randrange(0, 0x10000)
            page = rng.randrange(0, 6)
            ear_lvl = rng.randrange(0, 100)
            fmt_ver = rng.randrange(0, 100)
            name = rng.choice(("Bob", "Amazon", "Hero", "X", "-"))
            yield f"item_make {flags} {grid} {item_id} {x_off} {qual} {seed_lo} {lvl} {gfx} {px} {py} {owner} {e0} {e1} {page} {ear_lvl} {fmt_ver} {name}"
        elif kind == "dispatch":
            ver = rng.choice((0x45, 0x46, 0x47, 0x48, 0x55, 0x60, 0x61, 0x62))
            yield f"dispatch {ver}"
        elif kind == "corpse":
            ver = rng.choice((0x46, 0x47, 0x48, 0x5B, 0x60, 0x61))
            magic = rng.choice((0x4D4A, 0x4D4A, 0x4D4A, 0x4142))
            cnt = rng.choice((0, 1, 2, 3))
            rc = rng.choice((0, 0, 0, 5))
            yield f"corpse {ver} {magic} {cnt} {rc}"
        elif kind == "merc_factor":
            mtype = rng.randrange(0, 32)
            lvl = rng.choice((1, 24, 25, 30, 31, 36, 37, 41, 42, 48, 49, 54, 55, 60, 61, 74, 75, 98, 99))
            yield f"merc_factor {mtype} {lvl}"
        elif kind == "merc_exp":
            mtype = rng.choice((0, 1, 2, 3, 4, 6, 9, 15, 16, 18, 19, 22, 24, 26, 28, 30))
            exp = rng.choice((0, 100, 1800, 5000, 20000, 100000, 1000000, 10000000, 50000000, 120000000))
            has_row = rng.randrange(2)
            row_rate = rng.choice((0, 100, 150, 250, 500))
            yield f"merc_exp {mtype} {exp} {has_row} {row_rate}"
        else:
            ver = rng.choice((0x47, 0x48, 0x49, 0x51, 0x52, 0x5B))
            raw = bytearray()
            for _ in range(8):
                sk = rng.choice((0, 1, 0x9B, 0x9C, 0xB0, 0xD8, 0xD9, 0xFF, rng.randrange(256)))
                side = rng.randrange(0, 4)
                raw += bytes((sk, side, 0, 0, 0, 0))
            sw_l = rng.randrange(0, 0x1000)
            sw_r = rng.randrange(0, 0x1000)
            raw += struct.pack("<II", sw_l, sw_r)
            yield f"hotkeys {ver} {raw.hex()}"


class Harness:
    """Emulator harness running pre-1.09 d2s loader primitives unhooked."""

    def __init__(self, exe=None, mutant=None):
        """Allocate scratch structs and hook external table/item/client sinks."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        self.buf = e.alloc(0x100)
        self.rec = e.alloc(0x80)
        self.out_val = e.alloc(0x10)
        self.pdata = e.alloc(0x100)
        self.item_obj = e.alloc(0x80)
        self.hire_row = e.alloc(0x40)
        self.item_row = e.alloc(0x100)
        self.client_obj = e.alloc(0x100)

        self.events = []
        self.corpse_rc = 0
        self.has_row = 0
        self.row_rate = 0
        self.make_spec = None
        self.hotkeys = []
        self.swaps = [None, None]

        def on_v47(_em):
            self.events.append("v47")
            return 0

        def on_v48(_em):
            self.events.append("v48")
            return 0

        def on_corpse_item(em):
            out_len = em.arg(3)
            self.events.append(f"c({em.arg(1)})")
            if self.corpse_rc != 0:
                return self.corpse_rc
            em.w32(out_len, 4)
            return 0

        def on_item_make(em):
            spec_ptr = em.mu.reg_read(UC_X86_REG_EDX)
            self.make_spec = em.read(spec_ptr, 0x84)
            return self.item_obj

        def on_set_page(em):
            self.events.append(f"p{em.arg(1)}")
            return 0

        def on_set_owner(em):
            self.events.append(f"o{s32(em.arg(1))}")
            return 0

        def on_hotkey_store(em):
            slot = em.mu.reg_read(UC_X86_REG_EDX)
            sk = em.arg(0)
            side = em.arg(1)
            self.hotkeys.append(f"{slot}:{sk:x}:{side}")
            return 0

        def on_swap_l(em):
            self.swaps[0] = em.arg(1)
            return 0

        def on_swap_r(em):
            self.swaps[1] = em.arg(1)
            return 0

        def on_hire_row(em):
            if not self.has_row:
                return 0
            em.w32(self.hire_row + 0x20, self.row_rate)
            return self.hire_row

        def on_legacy_id(em):
            idx = em.arg(0)
            if idx in LEGACY_CODES:
                return LEGACY_CODES[idx][0]
            return 0xFFFFFFFF

        def on_legacy_row(em):
            iid = em.arg(0)
            for rid, code in LEGACY_CODES.values():
                if rid == iid:
                    em.w32(self.item_row + 0x80, code)
                    return self.item_row
            return 0

        def on_code_to_id(em):
            code = em.arg(0)
            return CODE_TO_ID.get(code, 0xFFFFFFFF)

        e.hook(0x533350, on_v47, 5)
        e.hook(0x5335E0, on_v48, 5)
        e.hook(0x533850, on_corpse_item, 4)
        e.hook(0x558D90, on_item_make, 1)
        e.hook(0x628280, on_set_page, 2)
        e.hook(0x629DF0, on_set_owner, 2)
        e.hook(0x5531C0, lambda _em: self.client_obj, 1)
        e.hook(0x5390A0, on_hotkey_store, 3)
        e.hook(0x623300, on_swap_l, 3)
        e.hook(0x623350, on_swap_r, 3)
        e.hook(0x6562F0, on_hire_row, 3)
        e.hook(0x6335A0, on_legacy_id, 1)
        e.hook(0x6335F0, on_legacy_row, 1)
        e.hook(0x633680, on_code_to_id, 1)

    def run(self, case):
        """Run one oldsave_loader case and return game.exe's output string."""
        e = self.e
        parts = case.split()
        kind = parts[0]
        self.events.clear()
        self.hotkeys.clear()
        self.swaps = [None, None]
        self.make_spec = None
        e.mu.mem_write(self.buf, b"\x00" * 0x100)
        e.mu.mem_write(self.rec, b"\x00" * 0x80)
        e.mu.mem_write(self.out_val, b"\x00" * 0x10)
        e.mu.mem_write(self.pdata, b"\x00" * 0x100)

        if kind == "item_parse":
            raw = bytes.fromhex(parts[1])
            e.mu.mem_write(self.buf, raw)
            consumed = e.call(0x532F30, ecx=self.rec, edx=self.buf, require_return=True)
            rec = e.read(self.rec, 0x48)
            mode, bloc = rec[0], rec[1]
            grid, iid = struct.unpack_from("<Ii", rec, 2)
            x_off, qual = rec[0x0A], rec[0x0B]
            seed_lo, lvl, gfx, px, py, owner, flags, e0, e1 = struct.unpack_from("<iIIIIiIII", rec, 0x0C)
            page, ear_lvl = rec[0x30], rec[0x31]
            ear_name = rec[0x32:0x42].split(b"\x00", 1)[0].hex() or "-"
            fmt_ver, code = struct.unpack_from("<HI", rec, 0x42)
            return (
                f"{consumed}|{mode}|{bloc}|{grid}|{iid}|{x_off}|{qual}|{seed_lo}|"
                f"{lvl}|{gfx}|{px}|{py}|{owner}|{flags:x}|{e0:x}|{e1:x}|{page}|{ear_lvl}|{ear_name}|{fmt_ver}|{code:x}"
            )

        if kind == "item_make":
            vals = parts[1:]
            flags, grid, item_id, x_off, qual, seed_lo, lvl, gfx, px, py, owner, e0, e1, page, ear_lvl, fmt_ver = map(
                int, vals[:16]
            )
            name = "" if vals[16] == "-" else vals[16]
            rec = bytearray(0x48)
            struct.pack_into("<IiBB", rec, 2, grid, item_id, x_off, qual)
            struct.pack_into("<iIIIIiIII", rec, 0x0C, seed_lo, lvl, gfx, px, py, owner, flags, e0, e1)
            rec[0x30] = page
            rec[0x31] = ear_lvl
            name_b = name.encode("ascii")[:15]
            rec[0x32 : 0x32 + len(name_b)] = name_b
            struct.pack_into("<H", rec, 0x42, fmt_ver)
            e.mu.mem_write(self.rec, bytes(rec))
            e.call(0x530F40, ecx=0x1234, regs={"esi": self.rec}, require_return=True)
            sp = self.make_spec
            s_grid, s_iid, s_x, s_px, s_py, s_f24, s_v28, s_fv, s_f2c, s_q, s_seed, s_lvl, s_gfx, s_own, s_fl, s_e0, s_e1 = struct.unpack_from(
                "<I4xiIIIIHHIIiIIiIII", sp, 0x0C
            )
            s_elvl = sp[0x50]
            s_name = sp[0x58:0x68].split(b"\x00", 1)[0].decode("ascii", errors="replace") or "-"
            ev = ",".join(self.events)
            return (
                f"{s_grid}|{s_iid}|{s_x}|{s_px}|{s_py}|{s_f24}|{s_v28}|{s_fv}|{s_f2c}|{s_q}|"
                f"{s_seed}|{s_lvl}|{s_gfx}|{s_own}|{s_fl:x}|{s_e0:x}|{s_e1:x}|{s_elvl}|{s_name}|{ev}"
            )

        if kind == "dispatch":
            ver = int(parts[1])
            rc = e.call(0x5337F0, self.buf, ver, 0x40, 0, self.out_val, require_return=True)
            ev = ",".join(self.events) or "-"
            return f"{rc}|{ev}"

        if kind == "corpse":
            ver, magic, cnt, rc_inj = map(int, parts[1:])
            self.corpse_rc = rc_inj
            e.mu.mem_write(self.buf, struct.pack("<HH", magic, cnt) + b"\x00" * 64)
            rc = e.call(0x5339A0, self.buf, ver, 0x44, self.out_val, ecx=0, edx=0, require_return=True)
            cons = e.r32(self.out_val)
            ev = ",".join(self.events) or "-"
            return f"{rc}|{cons}|{ev}"

        if kind == "merc_factor":
            mtype, lvl = map(int, parts[1:])
            val = e.call(0x533A70, ecx=mtype, edx=lvl, require_return=True)
            return str(val)

        if kind == "merc_exp":
            mtype, exp, has_row, row_rate = map(int, parts[1:])
            self.has_row = has_row
            self.row_rate = row_rate
            e.w32(self.pdata + 0x70, 0)
            out_exp = e.call(0x533BF0, exp, ecx=self.pdata, edx=mtype, require_return=True)
            return str(out_exp)

        if kind == "hotkeys":
            ver = int(parts[1])
            raw = bytes.fromhex(parts[2])
            e.mu.mem_write(self.buf, raw)
            e.call(0x533F70, 0, self.buf, ver, self.out_val, require_return=True)
            cons = e.r32(self.out_val)
            hk = ",".join(self.hotkeys) or "-"
            sw = f"{self.swaps[0]}:{self.swaps[1]}" if self.swaps[0] is not None else "-"
            return f"{cons}|{hk}|{sw}"

        raise ValueError(f"unknown oldsave_loader case kind: {kind}")


def answers(cases, exe=None, mutant=None):
    """game.exe's answer to each case, one line each."""
    harness = Harness(exe, mutant)
    for case in cases:
        yield harness.run(case)


def main():
    """CLI: --mutation-check | gen N SEED | game CASES | inc N SEED, with --exe GAME."""
    args = sys.argv[1:]
    exe = None
    if "--exe" in args:
        at = args.index("--exe")
        if at + 1 >= len(args):
            raise SystemExit("oldsave_loader.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(2000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"oldsave_loader.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("oldsave_loader.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("oldsave_loader.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/oldsave_loader.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
