#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""SkillDesc text-formatting helpers (0x004e6f60..0x004e83e0, 0x004edb30) vs game.exe 1.14d.

    uv run python skill_text_formats.py --exe /path/to/Game.exe --mutation-check
    uv run python skill_text_formats.py --exe /path/to/Game.exe gen 2000 1 > /tmp/stf.txt
    uv run python skill_text_formats.py --exe /path/to/Game.exe game /tmp/stf.txt | tr -d '\\r' > /tmp/stf_game.txt
    uv run python skill_text_formats.py --exe /path/to/Game.exe inc 720 1 | tr -d '\\r' > ../../tests/skill_text_formats_cases.inc

Run unhooked (with wsprintfA and the three UI text sinks hooked):
FUN_004e6f60, FUN_004e73e0 (skilldesc_signed_text), FUN_004e7430, FUN_004e7650,
FUN_004e77a0, FUN_004e79e0, FUN_004e7a90, FUN_004e7b90, FUN_004e7c30,
FUN_004e7db0, FUN_004e7e70, FUN_004e7f40, FUN_004e8020, FUN_004e80f0,
FUN_004e81c0, FUN_004e82a0, FUN_004e83e0, FUN_004edb30.

Output is the exact concatenated token string (with `<ID:hex>` placeholders for
string-table lookups) returned by game.exe, or `-` when nothing is emitted.
"""
# gaps-runs: 0x4e6f60 0x4e73e0 0x4e7430 0x4e7650 0x4e77a0 0x4e79e0 0x4e7a90
# gaps-runs: 0x4e7b90 0x4e7c30 0x4e7db0 0x4e7e70 0x4e7f40 0x4e8020 0x4e80f0
# gaps-runs: 0x4e81c0 0x4e82a0 0x4e83e0 0x4edb30
import random
import re
import sys

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

# String IDs used by skill_text.hpp (emitted via the placeholder hook).
ID_BEFORE = 0x101
ID_AFTER = 0x102
ID_PCT = 0x10B3

MUTANTS = {
    "etype fire label": (0x4E6F6F, b"\x66\xb8\xa1\x10", b"\x66\xb8\xa2\x10"),
    "etype count 6": (0x4E6F63, b"\x83\xf8\x05", b"\x83\xf8\x04"),
    "signed plus flag": (0x4E73E6, b"\x83\x7d\x0c\x00", b"\x83\x7d\x0c\x01"),
    "tenths plus branch": (0x4E7436, b"\x83\x7d\x0c\x00", b"\x83\x7d\x0c\x01"),
    "duration seconds id": (0x4E7761, b"\xb9\xac\x10\x00\x00", b"\xb9\xab\x10\x00\x00"),
    "frac_range newline": (0x4E78D9, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "num_after newline": (0x4E7A72, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "frac_single newline": (0x4E7B68, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "tenths_line newline": (0x4E7C0B, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "num_before newline": (0x4E7CC2, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "count_word singular 1": (0x4E7E31, b"\x83\xfe\x01", b"\x83\xfe\x02"),
    "num_between newline": (0x4E7F13, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "range_a newline": (0x4E7FF9, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "range_c newline": (0x4E80CB, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "dmg_range space id": (0x4E8184, b"\xb9\x9b\x0f\x00\x00", b"\xb9\x9d\x0f\x00\x00"),
    "pct_word newline": (0x4E8274, b"\xb9\x9e\x0f\x00\x00", b"\xb9\x9b\x0f\x00\x00"),
    "yards_a singular id": (0x4E8375, b"\xb9\xc0\x10\x00\x00", b"\xb9\xb6\x10\x00\x00"),
    "yards_b singular id": (0x4E84B3, b"\xb9\xc0\x10\x00\x00", b"\xb9\xb6\x10\x00\x00"),
    "seconds singular id": (0x4EDBF2, b"\xb9\xab\x10\x00\x00", b"\xb9\xac\x10\x00\x00"),
}


def s32(v):
    """Interpret unsigned 32-bit integer as signed int32."""
    v &= 0xFFFFFFFF
    return v - 0x100000000 if v & 0x80000000 else v


def gen(count, seed):
    """Generate cases across all 18 skill_text formatting helpers."""
    rng = random.Random(seed)
    kinds = (
        "etype", "signed", "tenths", "dur_range", "frac_range", "num_after",
        "frac_single", "tenths_line", "num_before", "count_word", "num_between",
        "range_a", "range_c", "dmg_range", "pct_word", "yards_a", "yards_b", "seconds",
    )
    for idx in range(count):
        kind = kinds[idx] if idx < len(kinds) else rng.choice(kinds)
        if kind == "etype":
            yield f"etype {rng.randint(-1, 8)}"
        elif kind == "signed":
            val = rng.choice((-20, -1, 0, 1, 15, 250))
            yield f"signed {val} {rng.randrange(2)}"
        elif kind == "tenths":
            whole = rng.choice((-5, 0, 1, 12))
            part = rng.randrange(0, 10)
            yield f"tenths {whole} {part} {rng.randrange(2)}"
        elif kind == "dur_range":
            low = rng.choice((0, 5, 10, 25, 30, 50, 100, 255))
            high = rng.choice((0, 10, 25, 50, 75, 125, 300))
            yield f"dur_range {low} {high}"
        elif kind == "frac_range":
            low = rng.choice((0, 64, 128, 256, 384, 512, 1024))
            high = rng.choice((0, 64, 128, 256, 512, 768, 1280))
            yield f"frac_range {low} {high} 10"
        elif kind == "num_after":
            val = rng.choice((-10, 0, 1, 2, 42))
            yield f"num_after {val} {rng.randrange(2)}"
        elif kind == "frac_single":
            val = rng.choice((-300, -128, 0, 1, 64, 128, 256, 384, 1024))
            scale = rng.choice((10, 100))
            yield f"frac_single {val} {scale} {rng.randrange(2)}"
        elif kind == "tenths_line":
            whole = rng.choice((0, 1, 5, 20))
            part = rng.choice((0, 0, 3, 7, 9))
            yield f"tenths_line {whole} {part} {rng.randrange(2)}"
        elif kind == "num_before":
            val = rng.choice((-10, 0, 1, 2, 42))
            yield f"num_before {val} {rng.randrange(2)}"
        elif kind == "count_word":
            val = rng.choice((-2, 0, 1, 1, 2, 5))
            yield f"count_word {val} {rng.randrange(2)}"
        elif kind == "num_between":
            val = rng.choice((-10, 0, 1, 2, 42))
            yield f"num_between {val} {rng.randrange(2)}"
        elif kind in ("range_a", "range_c"):
            low = rng.choice((-5, 0, 1, 10, 25))
            high = rng.choice((-5, 0, 1, 10, 25))
            yield f"{kind} {low} {high} {rng.randrange(2)}"
        elif kind == "dmg_range":
            low = rng.choice((0, 1, 10, 25))
            high = rng.choice((0, 1, 10, 25))
            yield f"dmg_range {low} {high} {rng.randrange(2)} {rng.randrange(2)}"
        elif kind == "pct_word":
            val = rng.choice((-15, 0, 1, 25, 100))
            yield f"pct_word {val} {rng.randrange(2)}"
        elif kind in ("yards_a", "yards_b"):
            val = rng.choice((0, 1, 2, 3, 4, 5, 6, 10, 15, 30))
            yield f"{kind} {val}"
        else:
            frames = rng.choice((0, 1, 2, 3, 10, 25, 26, 50, 75, 125))
            yield f"seconds {frames} {rng.randrange(2)}"


class Harness:
    """Mock wsprintfA and UI string sinks for stock game.exe skill_text formatters."""

    def __init__(self, exe=None, mutant=None):
        """Set up memory buffers and string-sink hooks once."""
        e = self.e = emu.Emu(exe=exe)
        if mutant:
            addr, old, new = mutant
            if e.read(addr, len(old)) != old:
                raise SystemExit(f"{addr:#x}: not the bytes expected")
            e.mu.mem_write(addr, new)
            e.mu.ctl_remove_cache(addr, addr + len(new))

        self.dst = e.alloc(0x100)
        self.id_bufs = {}
        self.texts = {}
        self.out = []
        self.format_re = re.compile(r"%d")

        wsprintf_slot = e.alloc(8)
        e.w32(0x6CC468, wsprintf_slot)

        def wsprintf_hook(em):
            dst = em.arg(0)
            fmt = em.cstr(em.arg(1))
            arg_idx = 2

            def repl(_match):
                nonlocal arg_idx
                val = s32(em.arg(arg_idx))
                arg_idx += 1
                return str(val)

            formatted = self.format_re.sub(repl, fmt).encode("ascii") + b"\x00"
            em.mu.mem_write(dst, formatted)
            return len(formatted) - 1

        def utf8_to_u16_hook(em):
            dst = em.mu.reg_read(UC_X86_REG_ECX)
            src = em.mu.reg_read(UC_X86_REG_EDX)
            text = em.cstr(src)
            self.texts[dst] = text
            em.mu.mem_write(dst, text.encode("utf-16-le") + b"\x00\x00")
            return 0

        def string_id_hook(em):
            sid = em.mu.reg_read(UC_X86_REG_ECX) & 0xFFFF
            if sid not in self.id_bufs:
                buf = em.alloc(0x40)
                token = f"<ID:{sid:x}>"
                em.mu.mem_write(buf, token.encode("utf-16-le") + b"\x00\x00")
                self.id_bufs[sid] = buf
                self.texts[buf] = token
            return self.id_bufs[sid]

        def u16_append_hook(em):
            src = em.mu.reg_read(UC_X86_REG_EDX)
            if src in self.texts:
                self.out.append(self.texts[src])
            else:
                # Read raw UTF-16LE string if built directly on stack.
                raw = bytearray()
                pos = src
                while len(raw) < 256:
                    ch = em.read(pos, 2)
                    if ch == b"\x00\x00":
                        break
                    raw += ch
                    pos += 2
                self.out.append(raw.decode("utf-16-le", errors="replace"))
            return 0

        e.hook(wsprintf_slot, wsprintf_hook, 0)
        e.hook(0x526320, utf8_to_u16_hook, 1)
        e.hook(0x524A30, string_id_hook, 0)
        e.hook(0x526700, u16_append_hook, 0)

    def reset(self):
        """Clear output buffer and dynamic text cache."""
        self.out.clear()
        self.e.mu.mem_write(self.dst, b"\x00" * 0x80)
        # Drop stale stack-buffer keys while preserving static ID placeholders.
        keep = set(self.id_bufs.values())
        self.texts = {k: v for k, v in self.texts.items() if k in keep}

    def run(self, case):
        """Execute one formatting helper case and return game.exe's emitted text."""
        e = self.e
        parts = case.split()
        kind = parts[0]
        vals = list(map(int, parts[1:]))
        self.reset()

        if kind == "etype":
            ret = e.call(0x4E6F60, regs={"eax": vals[0] & 0xFFFFFFFF}, require_return=True)
            return str(ret & 0xFFFF)
        if kind == "signed":
            val, plus = vals
            e.call(0x4E73E0, self.dst, plus, regs={"eax": val & 0xFFFFFFFF}, require_return=True)
            return self.texts.get(self.dst, "-") or "-"
        if kind == "tenths":
            whole, part, plus = vals
            e.call(0x4E7430, self.dst, plus, ecx=part & 0xFFFFFFFF, regs={"eax": whole & 0xFFFFFFFF}, require_return=True)
            return self.texts.get(self.dst, "-") or "-"
        if kind == "dur_range":
            low, high = vals
            e.call(0x4E7650, self.dst, 0x10B0, ecx=low & 0xFFFFFFFF, regs={"eax": high & 0xFFFFFFFF}, require_return=True)
        elif kind == "frac_range":
            low, high, scale = vals
            e.call(0x4E77A0, self.dst, ID_BEFORE, ID_AFTER, high & 0xFFFFFFFF, regs={"eax": low & 0xFFFFFFFF, "ebx": scale}, require_return=True)
        elif kind == "num_after":
            val, plus = vals
            e.call(0x4E79E0, ID_BEFORE, plus, ecx=val & 0xFFFFFFFF, regs={"esi": self.dst}, require_return=True)
        elif kind == "frac_single":
            val, scale, plus = vals
            e.call(0x4E7A90, ID_BEFORE, ID_AFTER, scale, regs={"esi": val & 0xFFFFFFFF, "edi": plus, "ebx": self.dst}, require_return=True)
        elif kind == "tenths_line":
            whole, part, plus = vals
            e.call(0x4E7B90, ID_BEFORE, ecx=part & 0xFFFFFFFF, regs={"eax": whole & 0xFFFFFFFF, "esi": plus, "edi": self.dst}, require_return=True)
        elif kind == "num_before":
            val, plus = vals
            e.call(0x4E7C30, ID_AFTER, plus, ecx=val & 0xFFFFFFFF, regs={"esi": self.dst}, require_return=True)
        elif kind == "count_word":
            val, plus = vals
            e.call(0x4E7DB0, ID_BEFORE, ID_AFTER, plus, regs={"esi": val & 0xFFFFFFFF, "edi": self.dst}, require_return=True)
        elif kind == "num_between":
            val, plus = vals
            e.call(0x4E7E70, ID_BEFORE, ID_AFTER, plus, ecx=val & 0xFFFFFFFF, regs={"esi": self.dst}, require_return=True)
        elif kind == "range_a":
            low, high, plus = vals
            e.call(0x4E7F40, self.dst, plus, ecx=low & 0xFFFFFFFF, edx=high & 0xFFFFFFFF, regs={"edi": ID_BEFORE, "ebx": ID_AFTER}, require_return=True)
        elif kind == "range_c":
            low, high, plus = vals
            e.call(0x4E8020, self.dst, plus, ecx=low & 0xFFFFFFFF, edx=high & 0xFFFFFFFF, regs={"ebx": ID_BEFORE, "edi": ID_AFTER}, require_return=True)
        elif kind == "dmg_range":
            low, high, plus, space = vals
            e.call(0x4E80F0, self.dst, space, ecx=low & 0xFFFFFFFF, edx=high & 0xFFFFFFFF, regs={"ebx": ID_BEFORE, "edi": plus}, require_return=True)
        elif kind == "pct_word":
            val, plus = vals
            e.call(0x4E81C0, ID_BEFORE, ID_PCT, ID_AFTER, plus, ecx=val & 0xFFFFFFFF, regs={"esi": self.dst}, require_return=True)
        elif kind == "yards_a":
            e.call(0x4E82A0, ID_BEFORE, ecx=vals[0] & 0xFFFFFFFF, regs={"edi": self.dst}, require_return=True)
        elif kind == "yards_b":
            e.call(0x4E83E0, ID_BEFORE, ecx=vals[0] & 0xFFFFFFFF, regs={"edi": self.dst}, require_return=True)
        elif kind == "seconds":
            frames, plus = vals
            e.call(0x4EDB30, ID_BEFORE, plus, ecx=frames & 0xFFFFFFFF, regs={"ebx": self.dst}, require_return=True)
        else:
            raise ValueError(f"unknown skill_text_formats case kind: {kind}")

        return "".join(self.out) or "-"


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
            raise SystemExit("skill_text_formats.py: --exe requires a path")
        exe = args[at + 1]
        del args[at : at + 2]
    if args == ["--mutation-check"]:
        cases = list(gen(2000, 5))
        base = list(answers(cases, exe))
        print(f"ok: {len(cases)} cases, {len(set(base))} different answers")
        for what, mutant in MUTANTS.items():
            wrong = sum(got != want for got, want in zip(answers(cases, exe, mutant), base, strict=True))
            if not wrong:
                raise SystemExit(f"skill_text_formats.py: mutant '{what}' was not caught")
            print(f"caught: {what}: {wrong} cases")
    elif len(args) == 3 and args[0] == "gen":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("skill_text_formats.py: gen count must be positive")
        print("\n".join(gen(count, int(args[2]))))
    elif len(args) == 2 and args[0] == "game":
        with open(args[1], encoding="ascii") as file:
            for line in answers([line.strip() for line in file if line.strip()], exe):
                print(line)
    elif len(args) == 3 and args[0] == "inc":
        count = int(args[1])
        if count <= 0:
            raise SystemExit("skill_text_formats.py: inc count must be positive")
        cases = list(gen(count, int(args[2])))
        rows = list(zip(cases, answers(cases, exe), strict=True))
        print(f"// tools/emu/skill_text_formats.py inc {args[1]} {args[2]}: a case line, then game.exe's answer.")
        for case, answer in rows:
            print(f'    {{ "{case}", "{answer}" }},')
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
