#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Item text helpers (0x004834a0, 0x004834e0, 0x00484ff0..0x00485170, 0x004861d0, 0x0048be00) vs game.exe 1.14d.

    uv run python item_text_helpers.py --exe /path/to/Game.exe --mutation-check
    uv run python item_text_helpers.py --exe /path/to/Game.exe gen 2000 1 > /tmp/ith.txt
    uv run python item_text_helpers.py --exe /path/to/Game.exe game /tmp/ith.txt | tr -d '\\r' > /tmp/ith_game.txt
    uv run python item_text_helpers.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/item_text_helpers_cases.inc

Run unhooked (no MPQ files required):
- item_name_after_tag (0x004834a0), hire_name_compose (0x004834e0)
- req_level (0x00484ff0), req_str (0x004850a0), req_dex (0x00485170)
- weapon_speed (0x004861d0), adjective gender form (0x0048be00)
- UTF-16 helpers: wcs_cat (0x00526700), FUN_00526790, wide_copy (0x005267e0),
  wide_length (0x00526800), wcs_str (0x00526940), narrow_to_wide (0x00526f20).

Hooked (UI/item-lookup sinks): snprintf (0x413a40), string_id (0x524a30),
colour_prefix (0x4521c0), client_player (0x463de0), attack_frames (0x62a710),
unit_stat (0x625560), item_is_type (0x629bb0).
"""
# gaps-runs: 0x4834a0 0x4834e0 0x484ff0 0x4850a0 0x485170 0x4861d0 0x48be00
# gaps-runs: 0x526700 0x526790 0x5267e0 0x526800 0x526940 0x526f20
import random
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

# Item type IDs (0x721eb0) checked by item_is_type during weapon_speed.
SPEED_CLASSES = (0x1A, 0x1C, 0x1E, 0x20, 0x26, 0x2C, 0x21, 0x1B, 0x22, 0x23, 0x43, 0x58, 0x44, 0x19, 0x39)
TAG_SAMPLES = (
    "[fs]Hache",
    "[ms]Epee",
    "Plain",
    "A[ms]B",
    "[ab]X",
    "X]Y",
    "[123]Z",
    "[fs][pl]Word",
    "[ms]",
    "[]",
    "Pre[fs]Post",
)
FMT_SAMPLES = (
    "%0_%1",
    "%0_A",
    "A_%0",
    "A_%0_B",
    "%1_%0",
    "NoMark",
    "%0_%0",
    "_%0_",
    "%2_X",
    "Pre%0Post",
)
ARG_SAMPLES = ("Red", "Blue_", "_Green", "_", "X", "Old_", "")
ADJ_SAMPLES = (
    "[ms]Grand[fs]Grande[pl]Grands",
    "[ms]Petit[fs]Petite",
    "[fs]Longue[ms]Long",
    "[ms]Solo",
    "Plain",
    "[ne]Neutre[ms]Masc",
)
TAGS = ("[ms]", "[fs]", "[pl]", "[ne]", "[mp]")

MUTANTS = {
    "after_tag min len 3": (0x4834C5, b"\x83\xf8\x03", b"\x83\xf8\x04"),
    "hire_compose dbl space": (0x483585, b"\x74\x04", b"\x90\x90"),
    "req_level label 0xd8d": (0x485038, b"\xb9\x8d\x0d\x00\x00", b"\xb9\x8e\x0d\x00\x00"),
    "req_str label 0xd82": (0x485108, b"\xb9\x82\x0d\x00\x00", b"\xb9\x83\x0d\x00\x00"),
    "req_dex label 0xd83": (0x4851D8, b"\xb9\x83\x0d\x00\x00", b"\xb9\x84\x0d\x00\x00"),
    "weapon_speed cap 28": (0x48622B, b"\x83\xfe\x1c", b"\x83\xfe\x1d"),
    "gender_form skip 4": (0x48BE36, b"\x83\xc6\x08", b"\x83\xc6\x06"),
}


def s32(v):
    """Interpret unsigned 32-bit value as signed int32."""
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def decode_tok(text):
    """Decode '_' back to spaces from single-token case files."""
    return text.replace("_", " ")


def read_u16z(e, addr, max_units=256):
    """Read a NUL-terminated UTF-16LE string from emulated memory."""
    raw = bytearray()
    pos = addr
    for _ in range(max_units):
        unit = e.read(pos, 2)
        if unit == b"\x00\x00":
            break
        raw += unit
        pos += 2
    return raw.decode("utf-16-le", errors="replace")


def write_u16z(e, addr, text):
    """Write a NUL-terminated UTF-16LE string into emulated memory."""
    e.mu.mem_write(addr, text.encode("utf-16-le") + b"\x00\x00")


def gen(count, seed):
    """Generate cases across all 7 item_text helpers."""
    rng = random.Random(seed)
    kinds = ("after_tag", "hire_compose", "req_level", "req_str", "req_dex", "weapon_speed", "gender_form")
    for idx in range(count):
        kind = kinds[idx] if idx < len(kinds) else rng.choice(kinds)
        if kind == "after_tag":
            yield f"after_tag {rng.choice(TAG_SAMPLES)}"
        elif kind == "hire_compose":
            fmt = rng.choice(FMT_SAMPLES)
            digit = rng.randrange(3)
            rep = rng.choice(ARG_SAMPLES)
            yield f"hire_compose {fmt} {digit} {rep or '-'}"
        elif kind == "req_level":
            yield f"req_level {rng.choice((0, 1, 15, 42, 99, 120))}"
        elif kind in ("req_str", "req_dex"):
            base = rng.choice((0, 0, 10, 45, 110, 200))
            bonus = rng.choice((-200, -50, -10, 0, 0, 15, 40))
            yield f"{kind} {base} {bonus}"
        elif kind == "weapon_speed":
            cls = rng.randrange(7)
            bow = rng.randrange(2)
            frames = rng.randrange(0, 33)
            has_ias = rng.randrange(2)
            wclass_idx = rng.choice((-1, 0, 1, 2, 7, 8, 9))
            yield f"weapon_speed {cls} {bow} {frames} {has_ias} {wclass_idx}"
        else:
            adj = rng.choice(ADJ_SAMPLES)
            tag = rng.choice(TAGS)
            yield f"gender_form {adj} {tag}"


class Harness:
    """Emulator harness running item_text helpers and UTF-16 routines unhooked."""

    def __init__(self, exe=None, mutant=None):
        """Allocate buffers and hook only UI/item-lookup sinks."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        self.buf = e.alloc(0x400)
        self.arg_buf = e.alloc(0x200)
        self.tag_buf = e.alloc(0x40)
        self.item_rec = e.alloc(0x200)
        self.item = e.alloc(0x100)
        self.player = e.alloc(0x100)
        self.id_bufs = {}

        self.frames = 15
        self.ias = 0
        self.bow = 0
        self.wclass = -1

        def snprintf_hook(em):
            dst = em.arg(0)
            size = em.arg(1)
            val = s32(em.arg(3))
            text = str(val).encode("ascii")[: max(size - 1, 0)] + b"\x00"
            em.mu.mem_write(dst, text)
            return len(text) - 1

        def string_id_hook(em):
            sid = em.mu.reg_read(UC_X86_REG_ECX) & 0xFFFF
            if sid not in self.id_bufs:
                slot = em.alloc(0x40)
                write_u16z(em, slot, f"<ID:{sid:x}>")
                self.id_bufs[sid] = slot
            return self.id_bufs[sid]

        def colour_prefix_hook(em):
            # 0x4521c0(ecx=buf, edx=colour): prepend colour marker to wide string.
            buf_ptr = em.mu.reg_read(UC_X86_REG_ECX)
            colour = em.mu.reg_read(UC_X86_REG_EDX)
            old = read_u16z(em, buf_ptr)
            write_u16z(em, buf_ptr, f"<C:{colour}>{old}")
            return 0

        def item_type_hook(em):
            # 0x629bb0(item, type_id) -> stdcall 2 args
            tid = em.arg(1)
            if tid in (0x1B, 0x23):
                return 1 if self.bow else 0
            if self.wclass >= 0 and tid == SPEED_CLASSES[self.wclass]:
                return 1
            return 0

        e.hook(0x413A40, snprintf_hook, 0)
        e.hook(0x524A30, string_id_hook, 0)
        e.hook(0x4521C0, colour_prefix_hook, 0)
        e.hook(0x463DE0, lambda _em: self.player, 0)
        e.hook(0x62A710, lambda _em: self.frames, 2)
        e.hook(0x625560, lambda _em: self.ias, 3)
        e.hook(0x629BB0, item_type_hook, 2)

    def run(self, case):
        """Run one item_text_helpers case and return game.exe's output string."""
        e = self.e
        parts = case.split()
        kind = parts[0]
        e.mu.mem_write(self.buf, b"\x00" * 0x400)
        e.mu.mem_write(self.arg_buf, b"\x00" * 0x200)
        e.mu.mem_write(self.tag_buf, b"\x00" * 0x40)

        if kind == "after_tag":
            text = decode_tok(parts[1])
            write_u16z(e, self.buf, text)
            ptr = e.call(0x4834A0, ecx=self.buf, require_return=True)
            return read_u16z(e, ptr) or "-"

        if kind == "hire_compose":
            fmt = decode_tok(parts[1])
            digit = int(parts[2])
            rep = "" if parts[3] == "-" else decode_tok(parts[3])
            write_u16z(e, self.buf, fmt)
            write_u16z(e, self.arg_buf, rep)
            e.call(0x4834E0, self.arg_buf, ecx=self.buf, edx=digit, require_return=True)
            return read_u16z(e, self.buf).replace(" ", "_") or "-"

        if kind == "req_level":
            level = int(parts[1])
            e.call(0x484FF0, level, regs={"esi": self.buf}, require_return=True)
            return read_u16z(e, self.buf) or "-"

        if kind in ("req_str", "req_dex"):
            base, bonus = int(parts[1]), int(parts[2])
            e.mu.mem_write(self.item_rec, b"\x00" * 0x200)
            off = 0x10A if kind == "req_str" else 0x10C
            e.mu.mem_write(self.item_rec + off, base.to_bytes(2, "little"))
            fn = 0x4850A0 if kind == "req_str" else 0x485170
            e.call(fn, self.item_rec, bonus & 0xFFFFFFFF, regs={"ebx": self.buf}, require_return=True)
            return read_u16z(e, self.buf) or "-"

        if kind == "weapon_speed":
            cls, bow, frames, has_ias, wclass = map(int, parts[1:])
            player_view = e.view("unit", self.player)
            player_view["class"] = cls
            self.bow = bow
            self.frames = frames
            self.ias = has_ias
            self.wclass = wclass
            e.call(0x4861D0, self.buf, regs={"ebx": self.item}, require_return=True)
            return read_u16z(e, self.buf) or "-"

        if kind == "gender_form":
            adj = decode_tok(parts[1])
            tag = decode_tok(parts[2])
            write_u16z(e, self.buf, adj)
            write_u16z(e, self.tag_buf, tag)
            e.call(0x48BE00, ecx=self.buf, edx=self.tag_buf, require_return=True)
            return read_u16z(e, self.buf) or "-"

        raise ValueError(f"unknown item_text_helpers case kind: {kind}")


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
            raise SystemExit("item_text_helpers.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(2000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"item_text_helpers.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("item_text_helpers.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("item_text_helpers.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/item_text_helpers.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
