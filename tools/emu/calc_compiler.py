# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's calc compiler, lexer, push_op, and VM end-to-end.

Runs FUN_006c1ae0 (compile), FUN_006c11c0 (lex), FUN_006c18a0 (push_op,
precedence table 0x6fc874), and FUN_006c0bc0 (VM) natively in Unicorn with
zero MPQs and synthetic symbol/function tables, then compares against d2d's
`rules::compile_calc`, `rules::decode_calc`, `rules::eval_calc`, and
`rules::eval_item_calc`.

    cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe inc 720 1 > ../../tests/calc_compiler_cases.inc
    cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe cases 2000 7 > /tmp/calc_live.txt
    cd tools/emu && uv run python calc_compiler.py --exe /game/Game.exe --mutation-check

# gaps-runs: 006c0bc0 006c11c0 006c18a0 006c1ae0

ABIs (read from game.exe 1.14d disassembly):
- FUN_006c1ae0 (ret 0x18): (text, out_buf, out_size, fn_lookup, fn_arity,
  name_lookup) -> bytes written (incl. trailing NUL) or 0 on failure.
  Constant-folds via FUN_006c0bc0 when no operand/function token was seen.
- FUN_006c11c0 (ret 0x10): (ctx, cursor, tok_out, val_out), ECX=fn_lookup,
  EDX=name_lookup -> next cursor or 0 on unknown token / error.
  Calls CRT _isspace (0x687006), _isdigit (0x686f0f), _isalpha (0x686da5),
  _isalnum (0x6870fb).
- FUN_006c18a0 (ret 0x14): (out_buf, out_size, incoming, fn_arity, ctx),
  EAX=cursor, ESI=pending -> next cursor or 0 on error.
  Stack precedence table at 0x6fc874; pending cap 0x40.
- FUN_006c0bc0 (ret 0x18): (code, len, operand_cb, fn_table, fn_count, ctx)
  -> signed 32-bit top of stack (0 on empty / fall-off / underflow).
  operand_cb is __fastcall(id, ctx) -> int; fn_table entries are {fn, arity}
  where fn is __fastcall(left, right, third, ctx) -> int.
"""
import argparse
import hashlib
import random
import struct
import sys
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF

FN_VM = 0x6C0BC0
FN_LEX = 0x6C11C0
FN_PUSH = 0x6C18A0
FN_COMPILE = 0x6C1AE0
PREC_TABLE = 0x6FC874

# CRT ctype helpers in game-functions.tsv called by FUN_006c11c0.
CRT_ISALPHA = 0x686DA5
CRT_ISDIGIT = 0x686F0F
CRT_ISSPACE = 0x687006
CRT_ISALNUM = 0x6870FB

# Fake stub addresses (never executed natively; trapped by emu.hook).
STUB_FN_LOOKUP = 0x611930
STUB_FN_ARITY = 0x6119E0
STUB_NAME_LOOKUP = 0x6119F0
STUB_OPERAND = 0x646460
STUB_FN_BASE = 0x643700

SKILL_FUNCS = ("min", "max", "rand", "skill", "miss", "stat", "sklvl")
ITEM_FUNCS = ("min", "max", "rand", "stat")

# Sparse operand slots matching d2d::rules::calc_operand.
OPERAND_NAMES = {
    0: "ln12",
    1: "dm12",
    8: "par1",
    9: "par2",
    10: "par3",
    11: "par4",
    12: "par5",
    13: "par6",
    14: "par7",
    15: "par8",
    16: "lvl",
    40: "ulvl",
    41: "blvl",
}
OPERAND_BY_CODE = {v: k for k, v in OPERAND_NAMES.items()}

MISS_OPERANDS = ("par1", "lvl", "dl12", "dm12")
MISS_BY_CODE = {v: i for i, v in enumerate(MISS_OPERANDS)}

SKILLS = {"bash": 0, "stun": 1, "fire": 2, "bolt": 3}
MISSILES = {"arrow": 0, "firebolt": 1, "nova": 2}
STATS = {"str": 0, "dex": 2, "vit": 3, "hp": 6, "fire_mast": 329}

# Fixed synthetic skill rows matching tests/test_calc_compiler.cpp.
SKILL_PAR = {
    0: (50, 5, 1, 2, 3, 4, 5, 6),  # bash (active skill for compile tests)
    1: (12, 3, 7, 8, 9, 10, 11, 12),  # stun
    2: (20, 4, 2, 5, 8, 11, 14, 17),  # fire
    3: (5, 2, 3, 6, 9, 12, 15, 18),  # bolt
}
ACTIVE_SKILL = 0
ACTIVE_LVL = 5
CLVL = 30
SKILL_LEVELS = {0: 5, 1: 4, 2: 7, 3: 2}
SKILL_BASE_LEVELS = {0: 3, 1: 3, 2: 5, 3: 1}


def s32(value):
    value &= MASK32
    return value - 0x100000000 if value & 0x80000000 else value


def calc_ln(base, per_level, lvl):
    return 0 if lvl < 1 else s32(base + per_level * (lvl - 1))


def calc_dm(base, per_level, lvl):
    if lvl < 1:
        return 0
    return min(((110 * lvl) // (lvl + 6)) * (per_level - base) // 100 + base, per_level)


def calc_operand_val(skill_id, lvl, code):
    par = SKILL_PAR.get(skill_id)
    if par is None:
        return 0
    if code in (0, 2, 4, 6):
        return calc_ln(par[code], par[code + 1], lvl)
    if code in (1, 3, 5, 7):
        return calc_dm(par[code - 1], par[code], lvl)
    if 8 <= code <= 15:
        return par[code - 8]
    if code == 16:
        return lvl
    if code == 40:
        return CLVL
    if code == 41:
        return SKILL_BASE_LEVELS.get(skill_id, lvl)
    return 0


def stat_val(stat_id, suffix):
    if stat_id == 0x13:
        return 777
    if suffix == 1:
        return (stat_id * 11 + 5) & 0xFFF
    return (stat_id * 13 + 17) & 0xFFF


def missile_val(skill_id, left, right, lvl):
    return (skill_id * 7 + left * 13 + right * 3 + lvl) & 0xFFF


def c_isspace(ch):
    return ch in b" \t\n\r\v\f"


def c_isdigit(ch):
    return b"0" <= ch <= b"9"


def c_isalpha(ch):
    return (b"A" <= ch <= b"Z") or (b"a" <= ch <= b"z")


def c_isalnum(ch):
    return c_isalpha(ch) or c_isdigit(ch)


class CalcOracle:
    def __init__(self, exe_path):
        self.e = emu.Emu(str(exe_path))
        self.item_mode = False
        self.operand_log = []
        self.out_buf = self.e.alloc(0x400)
        self.str_buf = self.e.alloc(0x400)
        self.code_buf = self.e.alloc(0x400)
        self.skill_fn_table = self.e.alloc(len(SKILL_FUNCS) * 8)
        self.item_fn_table = self.e.alloc(len(ITEM_FUNCS) * 8)
        self._install_hooks()

    def _reg(self, r):
        return self.e.mu.reg_read(r)

    def _cstr_lower(self, ptr):
        if ptr == 0:
            return ""
        return self.e.cstr(ptr).lower()

    def _install_hooks(self):
        e = self.e
        e.hook(CRT_ISSPACE, lambda _e: int(c_isspace(bytes([e.r32(self._reg(UC_X86_REG_ESP) + 4) & 0xFF]))), 0)
        e.hook(CRT_ISDIGIT, lambda _e: int(c_isdigit(bytes([e.r32(self._reg(UC_X86_REG_ESP) + 4) & 0xFF]))), 0)
        e.hook(CRT_ISALPHA, lambda _e: int(c_isalpha(bytes([e.r32(self._reg(UC_X86_REG_ESP) + 4) & 0xFF]))), 0)
        e.hook(CRT_ISALNUM, lambda _e: int(c_isalnum(bytes([e.r32(self._reg(UC_X86_REG_ESP) + 4) & 0xFF]))), 0)

        def cb_fn_lookup(_e):
            name = self._cstr_lower(self._reg(UC_X86_REG_ECX))
            funcs = ITEM_FUNCS if self.item_mode else SKILL_FUNCS
            try:
                return funcs.index(name)
            except ValueError:
                return 0xFFFFFFFF

        def cb_fn_arity(_e):
            tag = self._reg(UC_X86_REG_ECX)
            if not self.item_mode and tag == 6:
                return 3
            return 2

        def cb_name_lookup(_e):
            raw_name = self.e.cstr(self._reg(UC_X86_REG_ECX)) if self._reg(UC_X86_REG_ECX) else ""
            name = raw_name.lower()
            is_const_ptr = self._reg(UC_X86_REG_EDX)
            esp = self._reg(UC_X86_REG_ESP)
            kind = e.r32(esp + 4) & 0xFF
            val = e.r32(esp + 8)
            fn = val if kind == 1 else -1

            if self.item_mode:
                if fn != 3:
                    e.w32(is_const_ptr, 0)
                    return 0
                if name in STATS:
                    e.w32(is_const_ptr, 1)
                    return STATS[name]
                e.w32(is_const_ptr, 0)
                if name == "accr":
                    return 1
                if name == "mod":
                    return 2
                return 0

            if fn in (3, 6):
                if name in SKILLS:
                    e.w32(is_const_ptr, 1)
                    return SKILLS[name]
            elif fn == 4:
                if name in MISSILES:
                    e.w32(is_const_ptr, 1)
                    return MISSILES[name]
                key = raw_name[:4]
                if key in MISS_BY_CODE:
                    e.w32(is_const_ptr, 0)
                    return MISS_BY_CODE[key]
                return 0xFFFFFFFF
            elif fn == 5:
                if name in STATS:
                    e.w32(is_const_ptr, 1)
                    return STATS[name]
                e.w32(is_const_ptr, 0)
                if name == "base":
                    return 1
                if name == "mod":
                    return 2
                return 0

            key = raw_name[:4]
            if key in OPERAND_BY_CODE:
                e.w32(is_const_ptr, 0)
                return OPERAND_BY_CODE[key]
            return 0xFFFFFFFF

        def cb_operand(_e):
            code = s32(self._reg(UC_X86_REG_ECX))
            self.operand_log.append(code)
            if self.item_mode:
                return 0
            return calc_operand_val(ACTIVE_SKILL, ACTIVE_LVL, code) & MASK32

        e.hook(STUB_FN_LOOKUP, cb_fn_lookup, 0)
        e.hook(STUB_FN_ARITY, cb_fn_arity, 0)
        e.hook(STUB_NAME_LOOKUP, cb_name_lookup, 2)
        e.hook(STUB_OPERAND, cb_operand, 0)

        # Register skill-mode and item-mode function tables for FUN_006c0bc0.
        for i in range(len(SKILL_FUNCS)):
            addr = STUB_FN_BASE + i * 0x10
            arity = 3 if i == 6 else 2
            e.w32(self.skill_fn_table + i * 8, addr)
            e.w32(self.skill_fn_table + i * 8 + 4, arity)
            e.hook(addr, self._make_skill_fn(i), 2)

        for i in range(len(ITEM_FUNCS)):
            addr = STUB_FN_BASE + 0x100 + i * 0x10
            e.w32(self.item_fn_table + i * 8, addr)
            e.w32(self.item_fn_table + i * 8 + 4, 2)
            e.hook(addr, self._make_item_fn(i), 2)

    def _call_args(self):
        left = s32(self._reg(UC_X86_REG_ECX))
        right = s32(self._reg(UC_X86_REG_EDX))
        third = s32(self.e.r32(self._reg(UC_X86_REG_ESP) + 4))
        return left, right, third

    def _make_skill_fn(self, idx):
        def handler(_e):
            left, right, third = self._call_args()
            if idx == 0:
                return min(left, right) & MASK32
            if idx == 1:
                return max(left, right) & MASK32
            if idx == 2:
                return left & MASK32
            if idx == 3:
                lvl = SKILL_BASE_LEVELS.get(left, 0) if right == 41 else SKILL_LEVELS.get(left, 0)
                if left in SKILL_PAR and right != 41:
                    return calc_operand_val(left, lvl, right) & MASK32
                return lvl & MASK32
            if idx == 4:
                return missile_val(ACTIVE_SKILL, left, right, ACTIVE_LVL) & MASK32
            if idx == 5:
                return stat_val(left, right) & MASK32
            if idx == 6:
                if left not in SKILL_PAR:
                    return 0
                lvl = calc_operand_val(ACTIVE_SKILL, ACTIVE_LVL, right)
                return calc_operand_val(left, lvl, third) & MASK32
            return 0
        return handler

    def _make_item_fn(self, idx):
        def handler(_e):
            left, right, _third = self._call_args()
            if idx == 0:
                return min(left, right) & MASK32
            if idx == 1:
                return max(left, right) & MASK32
            if idx == 2:
                return left & MASK32
            if idx == 3:
                return stat_val(left, right) & MASK32
            return 0
        return handler

    def compile_expr(self, expr, item_mode=False):
        self.item_mode = item_mode
        raw = expr.encode("ascii")
        if len(raw) >= 0x3F0:
            raise ValueError("expression too long")
        # Double-NUL pad so game.exe's ' / . EOF read-ahead stays deterministic.
        self.e.mu.mem_write(self.str_buf, raw + b"\x00" * 16)
        self.e.mu.mem_write(self.out_buf, b"\x00" * 0x40)
        length = self.e.call(
            FN_COMPILE,
            self.str_buf,
            self.out_buf,
            0x400,
            STUB_FN_LOOKUP,
            STUB_FN_ARITY,
            STUB_NAME_LOOKUP,
            limit=200000,
            require_return=True,
        )
        if length <= 0:
            return False, b""
        return True, bytes(self.e.mu.mem_read(self.out_buf, length))

    def eval_vm(self, code, item_mode=False):
        self.item_mode = item_mode
        self.operand_log = []
        self.e.mu.mem_write(self.code_buf, code + b"\x00" * 8)
        fn_table = self.item_fn_table if item_mode else self.skill_fn_table
        fn_count = len(ITEM_FUNCS) if item_mode else len(SKILL_FUNCS)
        return s32(
            self.e.call(
                FN_VM,
                self.code_buf,
                len(code),
                STUB_OPERAND,
                fn_table,
                fn_count,
                0,
                limit=200000,
                require_return=True,
            )
        )


def has_var_or_call(code):
    i = 0
    while i < len(code):
        op = code[i]
        i += 1
        if op == 1:
            return True
        if op in (4, 5, 6):
            return True
        if op == 7:
            i += 1
        elif op == 8:
            i += 2
        elif op == 9:
            i += 4
        elif 0x0A <= op <= 0x16:
            continue
        else:
            return False
    return False


def has_open_paren_mark(code):
    i = 0
    while i < len(code):
        op = code[i]
        i += 1
        if op == 2:
            return True
        if op in (1, 4, 7):
            i += 1
        elif op in (5, 8):
            i += 2
        elif op in (6, 9):
            i += 4
        elif 0x0A <= op <= 0x16:
            continue
        else:
            return False
    return False


def gen_expr(rng, depth=0, item_mode=False):
    if depth >= 3 or (depth > 0 and rng.random() < 0.45):
        kind = rng.random()
        if kind < 0.35:
            return str(rng.choice([0, 1, 2, 3, 4, 5, 7, 10, 16, 127, 128, 32767, 32768, 100000]))
        if kind < 0.65:
            name = rng.choice(list(OPERAND_NAMES.values()) + ["zzz", "par34", "LVL"])
            return f"'{name}'" if rng.random() < 0.2 else name
        if kind < 0.78:
            return f".{rng.choice(['lvl', 'par1', 'zzz'])}"
        if item_mode:
            fn = rng.choice(["min", "max", "rand", "stat"])
            if fn == "stat":
                st = rng.choice(list(STATS.keys()) + ["zzz"])
                suf = rng.choice(["accr", "mod", "other"])
                return f"stat('{st}'.{suf})"
            return f"{fn}({gen_expr(rng, depth + 1, True)},{gen_expr(rng, depth + 1, True)})"
        fn = rng.choice(["min", "max", "rand", "skill", "miss", "stat", "sklvl", "Min"])
        if fn == "skill":
            sk = rng.choice(list(SKILLS.keys()))
            op = rng.choice(["lvl", "blvl", "par1", "ln12", "dm12"])
            return f"skill('{sk}'.{op})"
        if fn == "miss":
            ms = rng.choice(list(MISSILES.keys()))
            op = rng.choice(MISS_OPERANDS)
            return f"miss('{ms}'.{op})"
        if fn == "stat":
            st = rng.choice(list(STATS.keys()))
            suf = rng.choice(["base", "mod", "accr", "other"])
            return f"stat('{st}'.{suf})"
        if fn == "sklvl":
            sk = rng.choice(list(SKILLS.keys()))
            at = rng.choice(["lvl", "blvl", "par3"])
            op = rng.choice(["ln12", "dm12", "par1", "lvl"])
            return f"sklvl('{sk}'.{at}.{op})"
        return f"{fn}({gen_expr(rng, depth + 1, False)},{gen_expr(rng, depth + 1, False)})"

    form = rng.random()
    if form < 0.12:
        return f"-({gen_expr(rng, depth + 1, item_mode)})"
    if form < 0.22:
        return f"({gen_expr(rng, depth + 1, item_mode)})"
    if form < 0.34:
        a = gen_expr(rng, depth + 1, item_mode)
        b = gen_expr(rng, depth + 1, item_mode)
        c = gen_expr(rng, depth + 1, item_mode)
        return f"({a})?({b}):({c})"
    op = rng.choice(["+", "-", "*", "/", "^", "<", ">", "<=", ">=", "==", "!="])
    a = gen_expr(rng, depth + 1, item_mode)
    b = gen_expr(rng, depth + 1, item_mode)
    if op == "^":
        b = str(rng.choice([-2, -1, 0, 1, 2, 3, 4]))
    sp = " " if rng.random() < 0.3 else ""
    return f"{a}{sp}{op}{sp}{b}"


FIXED_COMPILE_CASES = [
    ("S", ""),
    ("S", "   "),
    ("S", ":"),
    ("S", "()"),
    ("S", "("),
    ("S", ")"),
    ("S", "(1"),
    ("S", "1)"),
    ("S", "1+()"),
    ("S", "1+(2"),
    ("S", "(1+(2"),
    ("S", "lvl+(par1"),
    ("S", "min(1,2"),
    ("S", "min(1"),
    ("S", "min("),
    ("S", "min(1,2,3)"),
    ("S", "min(1)"),
    ("S", "-1"),
    ("S", "--1"),
    ("S", "1--2"),
    ("S", "1+-2"),
    ("S", "1*-2"),
    ("S", "(1)-2"),
    ("S", "min(1,-2)"),
    ("S", "1,2"),
    ("S", "1?2:3"),
    ("S", "lvl?par1:par2"),
    ("S", "lvl<4?1:2"),
    ("S", "(lvl<4)?1:2"),
    ("S", "1=2"),
    ("S", "1!2"),
    ("S", "1==2"),
    ("S", "1!=2"),
    ("S", "1<=2"),
    ("S", "1>=2"),
    ("S", "1<2"),
    ("S", "1>2"),
    ("S", "2^0"),
    ("S", "2^-1"),
    ("S", "(-2)^3"),
    ("S", '"lvl+1"'),
    ("S", 'lvl+"2"'),
    ("S", "'lvl'+1"),
    ("S", "'zzz'+1"),
    ("S", "''"),
    ("S", "'abc"),
    ("S", "lvl.par1"),
    ("S", "skill('bash'.blvl)"),
    ("S", "skill('bash',blvl)"),
    ("S", "skill(bash.blvl)"),
    ("S", "skill(zzz.blvl)"),
    ("S", "miss('nova'.dl12)"),
    ("S", "stat('str'.base)"),
    ("S", "stat('str'.mod)"),
    ("S", "sklvl('stun'.lvl.par1)"),
    ("S", "unknown(1,2)"),
    ("S", "min (1,2)"),
    ("S", "par34"),
    ("S", "1#2"),
    ("S", "."),
    ("S", ".+"),
    ("S", ".lvl"),
    ("S", ".zzz"),
    ("S", "lvl."),
    ("S", "0"),
    ("S", "127"),
    ("S", "128"),
    ("S", "32767"),
    ("S", "32768"),
    ("S", "1234567890123"),
    ("S", "(" * 64 + "1" + ")" * 64),
    ("S", "(" * 65 + "1" + ")" * 65),
    ("S", "(" * 63 + "1+2" + ")" * 63),
    ("S", "(" * 64 + "1+2" + ")" * 64),
    ("S", "1+" * 64 + "1"),
    ("S", "1+" * 65 + "1"),
    ("I", "stat('str'.accr)"),
    ("I", "stat('dex'.mod)"),
    ("I", "stat('vit'.other)"),
    ("I", "min(5,2)"),
    ("I", "max(5,2)"),
    ("I", "rand(3,9)"),
    ("I", "skill('bash'.lvl)"),
    ("I", "par1+3"),
]


def enc_const(val):
    if -128 <= val <= 127:
        return bytes([7]) + struct.pack("<b", val)
    if -32768 <= val <= 32767:
        return bytes([8]) + struct.pack("<h", val)
    return bytes([9]) + struct.pack("<i", val)


def enc_opnd(idx):
    if 0 <= idx <= 255:
        return bytes([4, idx])
    if -32768 <= idx <= 32767:
        return bytes([5]) + struct.pack("<h", idx)
    return bytes([6]) + struct.pack("<i", idx)


def gen_vm_bytecode(rng, item_mode=False):
    def push_atom():
        if rng.random() < 0.35:
            return enc_opnd(rng.choice([0, 1, 8, 9, 10, 16, 40, 41, 255, 256, -1, -32768, 70000]))
        return enc_const(rng.choice([-2147483648, -100000, -32768, -128, -5, -1, 0, 1, 2, 3, 7, 127, 128, 32767, 32768, 100000]))

    def build(depth=0):
        if depth >= 3 or (depth > 0 and rng.random() < 0.45):
            return push_atom()
        op = rng.choice([0x01, 0x0A, 0x0B, 0x0C, 0x0D, 0x0E, 0x0F, 0x10, 0x11, 0x12, 0x13, 0x14, 0x15, 0x16])
        if op == 0x15:
            return build(depth + 1) + bytes([op])
        if op == 0x16:
            return build(depth + 1) + build(depth + 1) + build(depth + 1) + bytes([op])
        if op == 0x01:
            if item_mode:
                fn = rng.choice([0, 1, 2, 3, 4, 5, 255])
                return build(depth + 1) + build(depth + 1) + bytes([1, fn])
            fn = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 255])
            if fn == 6:
                return (
                    enc_const(rng.choice([0, 1, 2, 3, 99]))
                    + enc_const(rng.choice([8, 9, 16, 40, 41]))
                    + enc_const(rng.choice([0, 1, 8, 9, 16]))
                    + bytes([1, 6])
                )
            if fn == 3:
                return enc_const(rng.choice([0, 1, 2, 3, 99])) + enc_const(rng.choice([0, 1, 8, 16, 41])) + bytes([1, 3])
            if fn == 5:
                return enc_const(rng.choice([0, 2, 0x13, 329])) + enc_const(rng.choice([0, 1, 2])) + bytes([1, 5])
            return build(depth + 1) + build(depth + 1) + bytes([1, fn])
        if op == 0x13:
            # Avoid x86 #DE on INT_MIN / -1.
            left = enc_const(rng.choice([-1000, -17, -1, 0, 1, 17, 1000, 123456]))
            right = enc_const(rng.choice([-13, -3, -1, 0, 1, 3, 7, 13]))
            return left + right + bytes([op])
        if op == 0x14:
            left = enc_const(rng.choice([-5, -2, -1, 0, 1, 2, 3, 7, 12]))
            right = enc_const(rng.choice([-5, -1, 0, 1, 2, 3, 4, 5]))
            return left + right + bytes([op])
        return build(depth + 1) + build(depth + 1) + bytes([op])

    term = rng.choice([0x00, 0x02, 0x03, 0x17, 0xFF])
    return build(0) + bytes([term])


FIXED_VM_CASES = [
    ("S", bytes([0x00])),
    ("S", bytes([0x02])),
    ("S", bytes([0x03])),
    ("S", bytes([0x17])),
    ("S", bytes([0x04, 0x10, 0x00])),
    ("S", bytes([0x04, 0xFF, 0x00])),
    ("S", bytes([0x05, 0x00, 0x80, 0x00])),
    ("S", bytes([0x05, 0x10, 0x00, 0x00])),
    ("S", bytes([0x06, 0x10, 0x00, 0x00, 0x00, 0x00])),
    ("S", bytes([0x07, 0x80, 0x00])),
    ("S", bytes([0x07, 0x7F, 0x00])),
    ("S", bytes([0x08, 0x00, 0x80, 0x00])),
    ("S", bytes([0x08, 0xFF, 0x7F, 0x00])),
    ("S", bytes([0x09, 0x78, 0x56, 0x34, 0x12, 0x00])),
    ("S", bytes([0x07, 0x05, 0x07, 0x00, 0x13, 0x00])),  # div by 0
    ("S", bytes([0x07, 0x02, 0x07, 0xFB, 0x14, 0x00])),  # pow neg exp
    ("S", bytes([0x07, 0x02, 0x07, 0x00, 0x14, 0x00])),  # pow 0
    ("S", bytes([0x07, 0x09, 0x07, 0x01, 0x14, 0x00])),  # pow 1
    ("S", bytes([0x07, 0x03, 0x07, 0x04, 0x14, 0x00])),  # pow 4
    ("S", bytes([0x09, 0x00, 0x00, 0x00, 0x80, 0x15, 0x00])),  # neg INT_MIN
    ("S", bytes([0x10, 0x00])),  # underflow add
    ("S", bytes([0x16, 0x00])),  # underflow cond
    ("S", bytes([0x07, 0x05, 0x07, 0x09, 0x01, 0x07, 0x10, 0x00])),  # skill OOB fn 7
    ("S", bytes([0x07, 0x01, 0x07, 0x02, 0x01, 0x09, 0x00])),  # out-of-range fn
    ("I", bytes([0x07, 0x02, 0x07, 0x01, 0x01, 0x03, 0x00])),  # item stat(2, 1)
    ("I", bytes([0x07, 0x05, 0x07, 0x09, 0x01, 0x04, 0x10, 0x00])),  # item OOB fn 4
    ("I", bytes([0x07, 0x02, 0x07, 0x01, 0x01, 0x05, 0x00])),  # item OOB fn 5 (must not alias kCalcStat)
    ("I", bytes([0x07, 0x13, 0x07, 0x00, 0x01, 0x03, 0x00])),  # item stat(0x13, 0)
]


def run_cases(oracle, total, seed, track_operand_log=False):
    rng = random.Random(seed)
    lines = []

    compile_target = max(1, (total * 3) // 4)
    vm_target = total - compile_target

    c_cases = list(FIXED_COMPILE_CASES)
    while len(c_cases) < compile_target:
        mode = "I" if rng.random() < 0.2 else "S"
        c_cases.append((mode, gen_expr(rng, 0, mode == "I")))
    c_cases = c_cases[:compile_target]

    for mode, expr in c_cases:
        item_mode = mode == "I"
        ok, code = oracle.compile_expr(expr, item_mode)
        if ok:
            val = oracle.eval_vm(code, item_mode)
            check_code = 1 if (not item_mode and has_var_or_call(code) and not has_open_paren_mark(code)) else 0
            lines.append(f"C\t{mode}\t{expr}\t1\t{code.hex()}\t{check_code}\t{val}")
        else:
            lines.append(f"C\t{mode}\t{expr}\t0\t\t0\t0")

    v_cases = list(FIXED_VM_CASES)
    while len(v_cases) < vm_target:
        mode = "I" if rng.random() < 0.2 else "S"
        v_cases.append((mode, gen_vm_bytecode(rng, mode == "I")))
    v_cases = v_cases[:vm_target]

    for mode, code in v_cases:
        item_mode = mode == "I"
        val = oracle.eval_vm(code, item_mode)
        line = f"V\t{mode}\t{code.hex()}\t{val}"
        if track_operand_log:
            line += f"\t{oracle.operand_log}"
        lines.append(line)

    return lines


def run_mutation_check(exe_path):
    base = CalcOracle(exe_path)
    base_lines = run_cases(base, 360, 1, track_operand_log=True)

    mutants = [
        # FUN_006c0bc0 (VM)
        ("vm_add_to_sub", 0x6C0E0B, bytes.fromhex("03c2"), bytes.fromhex("2bc2")),
        ("vm_lt_to_le", 0x6C0FEB, bytes.fromhex("0f9cc2"), bytes.fromhex("0f9ec2")),
        ("vm_gt_to_ge", 0x6C1069, bytes.fromhex("0f9fc2"), bytes.fromhex("0f9dc2")),
        ("vm_eq_to_ne", 0x6C10E0, bytes.fromhex("0f94c2"), bytes.fromhex("0f95c2")),
        ("vm_pow_le0_zero", 0x6C0F9A, bytes.fromhex("b801000000"), bytes.fromhex("b800000000")),
        ("vm_cond_flip", 0x6C0F3E, bytes.fromhex("7502"), bytes.fromhex("7402")),
        ("vm_opnd4_signed", 0x6C0C22, bytes.fromhex("0fb60b"), bytes.fromhex("0fbe0b")),
        ("vm_const7_unsigned", 0x6C0CB5, bytes.fromhex("0fbe13"), bytes.fromhex("0fb613")),
        ("vm_call_oob_skip", 0x6C0D0F, bytes.fromhex("7c19"), bytes.fromhex("9090")),
        ("vm_sklvl_arity3_skip", 0x6C0D31, bytes.fromhex("83f803"), bytes.fromhex("83f804")),
        # FUN_006c11c0 (Lexer)
        ("lex_bang_eq_accept", 0x6C164E, bytes.fromhex("0f85e9000000"), bytes.fromhex("909090909090")),
        ("lex_lt_eq_flip", 0x6C15DC, bytes.fromhex("7519"), bytes.fromhex("7419")),
        ("lex_quote_skip_off", 0x6C1216, bytes.fromhex("803e22"), bytes.fromhex("803e23")),
        ("lex_dot_fail_drop", 0x6C1715, bytes.fromhex("7c26"), bytes.fromhex("9090")),
        # FUN_006c18a0 (push_op) + precedence table 0x6fc874
        ("push_prec_add_mul", PREC_TABLE + 0x10, bytes([17, 17, 19]), bytes([20, 20, 19])),
        ("push_prec_lt_add", PREC_TABLE + 0x0A, bytes([15]), bytes([18])),
        ("push_prec_cond_low", PREC_TABLE + 0x16, bytes([22]), bytes([14])),
        ("push_stack_cap_63", 0x6C1942, bytes.fromhex("83f940"), bytes.fromhex("83f93f")),
        # FUN_006c1ae0 (Compiler)
        ("comp_unary_minus_flip", 0x6C1D5A, bytes.fromhex("741d"), bytes.fromhex("751d")),
        ("comp_const_fold_skip", 0x6C1EAA, bytes.fromhex("7531"), bytes.fromhex("eb31")),
        ("comp_paren_cap_63", 0x6C1B7A, bytes.fromhex("83f840"), bytes.fromhex("83f83f")),
    ]

    caught = 0
    for name, addr, orig, patch in mutants:
        m = CalcOracle(exe_path)
        got = bytes(m.e.mu.mem_read(addr, len(orig)))
        if got != orig:
            print(f"MUTANT BAD ANCHOR {name} at {addr:#x}: got {got.hex()} want {orig.hex()}")
            sys.exit(1)
        m.e.mu.mem_write(addr, patch)
        lines = run_cases(m, 360, 1, track_operand_log=True)
        diffs = sum(1 for a, b in zip(base_lines, lines, strict=True) if a != b)
        if diffs > 0:
            caught += 1
            print(f"  caught {name}: {diffs} diffs")
        else:
            print(f"  MISSED {name}!")
    print(f"mutants: {caught}/{len(mutants)} caught")
    if caught != len(mutants):
        sys.exit(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", default="/game/Game.exe")
    parser.add_argument("--mutation-check", action="store_true")
    parser.add_argument("mode", nargs="?", choices=["inc", "cases"])
    parser.add_argument("count", nargs="?", type=int, default=720)
    parser.add_argument("seed", nargs="?", type=int, default=1)
    args = parser.parse_args()

    exe_path = Path(args.exe)
    digest = hashlib.sha256(exe_path.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe sha256: {digest}")

    if args.mutation_check:
        run_mutation_check(exe_path)
        return

    mode = args.mode or "inc"
    oracle = CalcOracle(exe_path)
    lines = run_cases(oracle, args.count, args.seed)
    if mode == "inc":
        print("// Generated by tools/emu/calc_compiler.py inc", args.count, args.seed)
        print("// Do not edit by hand.")
        for line in lines:
            escaped = line.replace("\\", "\\\\").replace('"', '\\"').replace("\t", "\\t")
            print(f'"{escaped}",')
    else:
        for line in lines:
            print(line)


if __name__ == "__main__":
    main()
