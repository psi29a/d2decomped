# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_005272b0 (label_compose) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python label_compose.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 005272b0

FUN_005272b0(dest ECX, name EDX, p1, lim, style; ret 0xc) composes a display
string from the caller's string p1 and the name. It measures both wide strings
with wide_length (0x526800), then: when p1 + name + 5 words do not fit under
lim it copies p1 into dest with wide_copy (0x5267e0) and returns dest, or when
p1 alone does not fit either it leaves dest untouched and returns the length of
p1; otherwise a jump table keyed by a remap of style picks one of seven blocks.

The blocks each build one connector piece in a frame buffer, convert it with
narrow_to_wide (0x526f20) or an inline loop, and assemble dest from wide_copy
and wide_append (0x526700):
  - remapped 0 (styles 0 and 12): dest = name + ("' " or "'s ") + p1, the choice
    by a predicate FUN_005271a0 (set "s" at 0x6e03a8) on the last character of
    the name;
  - remapped 1: dest = p1 + " de " + name;
  - remapped 2: dest = name + ("' " or "s ") + p1, predicate on the set "sz"
    (0x6e0398);
  - remapped 3: dest = p1 + (" d'" or " de ") + name, predicate FUN_00527090
    (set "aeiou" at 0x6e038c) on the first character of the name;
  - remapped 4 (style 5): dest = p1 + " di " + name;
  - remapped 5 (style 10): a vector ctor iterator (0x403040, four pushed words,
    ret $0x10) runs first and its result is overwritten before any read; then
    dest = p1 + "(" + name + ")" + " ";
  - remapped 6 or style above 12: dest = "(" + name + ")" + " " + p1, the bare
    "(" built by an inline byte-to-word loop and copied over dest.
Each path ends with EAX holding the destination pointer (the helpers return
their dst) except the untouched exit, which returns the length of p1.

The oracle hooks the callees — they run as Python models of their contracts and
record a call log — and compares the log, the whole destination buffer (planted
with a sentinel so stray writes show up) and EAX against an independent model
of the composition above. Callers: item_text_ear_name/item_text_ear_name2
(0x484c90/0x484d30), player_name_label (0x452af0) and FUN_0048c060.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x5272B0
NAME = "label_compose"

WLEN = 0x526800            # wide_length: ECX a wide string, plain ret
WCOPY = 0x5267E0           # wide_copy(dst ECX, src EDX): returns dst, NUL included
WAPPEND = 0x526700         # wide_append(dst ECX, src EDX): returns dst
N2W = 0x526F20             # narrow_to_wide: ECX dst u16*, EDX src bytes, stack count (ret 4)
ENDS_IN = 0x5271A0         # set ECX, name via EDI: last character in the set? plain ret
STARTS_IN = 0x527090       # set ECX, wide name on the stack (ret 4): first character in it?
CTOR = 0x403040            # vector ctor iterator: this, 2, 2, fn pushed; ret $0x10
COOKIE = 0x681A48          # __security_check_cookie: no-op here

SET_S_PTR = 0x6E03A8       # "s", the styles 0/12 predicate set
SET_SZ_PTR = 0x6E0398      # "sz", the style 2 predicate set
SET_VOWEL_PTR = 0x6E038C   # "aeiou", the style 3 predicate set
SET_S = "s"
SET_SZ = "sz"
SET_VOWEL = "aeiou"
PIECE_APOST = "' "         # predicate true: styles 0/12 and 2
PIECE_S = "'s "            # predicate false: styles 0/12
PIECE_ZED = "s "           # predicate false: style 2
PIECE_DE = " de "          # styles 1 and the style-3 false branch
PIECE_DI = " di "          # style 5
PIECE_DAP = " d'"          # style-3 true branch
REMAP = [0, 1, 2, 3, 6, 4, 6, 6, 6, 6, 5, 6, 0]   # byte table at 0x527644, styles 0..12


def pw(s):
    """A piece string as the code points the frame buffers will hold."""
    return [ord(c) for c in s]

OUT_WORDS = 600            # destination size; the callers pass far larger buffers
SENT = 0xA5A5              # sentinel filling the destination before a call
NAME_PRE = 0x0073          # word planted at name - 2, read when the name is empty ("s")

FRAME_BASE = emu.STACK + emu.STACK_SIZE - 0x1000    # where call() leaves ESP; EBP lands below it
EBP = FRAME_BASE - 4 * 4 - 4                          # PUSH EBP after RET_MAGIC + 3 args
FR = {off: EBP + off for off in (-0x30, -0x2c, -0x2a, -0x28, -0x24, -0x10, -0xc, -0xe)}

ALPHABET = list("aabeiiouuzz' ") + ["\u00e9"]         # vowels and s/z endings on purpose
LAST = [ord(c) for c in "szeaiou'x"]                  # biases the last character toward set membership


def pack(codes):
    return b"".join(struct.pack("<H", c) for c in codes) + b"\x00\x00"


class Runner:
    def __init__(self, exe):
        self.e = emu.Emu(exe)
        self.log = []
        e = self.e
        e.hook(WLEN, lambda m: self.h_wlen(m), 0)
        e.hook(WCOPY, lambda m: self.h_wcopy(m), 0)
        e.hook(WAPPEND, lambda m: self.h_wappend(m), 0)
        e.hook(N2W, lambda m: self.h_n2w(m), 1)
        e.hook(ENDS_IN, lambda m: self.h_ends_in(m), 0)
        e.hook(STARTS_IN, lambda m: self.h_starts_in(m), 1)
        e.hook(CTOR, lambda m: self.h_ctor(m), 4)
        # the real cookie check only compares ECX with its global and returns; it leaves EAX alone
        e.hook(COOKIE, lambda m: m.mu.reg_read(UC_X86_REG_EAX), 0)

    # ---- faithful helper models on machine memory ----------------------
    def h_wlen(self, m):
        src = m.mu.reg_read(UC_X86_REG_ECX)
        n = 0
        if src:
            while m.r16(src + 2 * n):
                n += 1
        self.log.append(("wide_length", src))
        return n

    def h_wcopy(self, m):
        dst = m.mu.reg_read(UC_X86_REG_ECX)
        src = m.mu.reg_read(UC_X86_REG_EDX)
        i = 0
        while True:
            w = m.r16(src + 2 * i)
            m.mu.mem_write(dst + 2 * i, struct.pack("<H", w))
            if not w:
                break
            i += 1
        self.log.append(("wide_copy", dst, src))
        return dst

    def h_wappend(self, m):
        dst = m.mu.reg_read(UC_X86_REG_ECX)
        src = m.mu.reg_read(UC_X86_REG_EDX)
        pos = dst
        if m.r16(pos):
            while m.r16(pos):
                pos += 2
        i = 0
        while True:
            w = m.r16(src + 2 * i)
            m.mu.mem_write(pos, struct.pack("<H", w))
            if not w:
                break
            pos += 2
            i += 1
        self.log.append(("wide_append", dst, src))
        return dst

    def h_n2w(self, m):
        dst = m.mu.reg_read(UC_X86_REG_ECX)
        src = m.mu.reg_read(UC_X86_REG_EDX)
        raw = m.arg(0)
        count = raw - 0x100000000 if raw >= 0x80000000 else raw
        i = 0
        if count > 0:
            while i < count:
                b = m.read(src + i, 1)[0]
                if not b:
                    break
                m.mu.mem_write(dst + 2 * i, struct.pack("<H", b))
                i += 1
        if m.read(src + i, 1)[0]:
            m.mu.mem_write(dst + 2 * (i - 1), b"\x00\x00")    # truncate the last unit
        else:
            m.mu.mem_write(dst + 2 * i, b"\x00\x00")
        self.log.append(("narrow_to_wide", dst, src, raw))
        return dst

    def expand_set(self, m, setp):
        """The ≤20-word byte-to-word expansion both predicates build in their frame."""
        buf = [0] * 20
        i = 0
        stop = False
        while not stop:
            hit = None
            for k in range(5):
                c = m.read(setp + i + k, 1)[0]
                if not c:
                    hit = i + k
                    break
                buf[i + k] = c
            if hit is not None:
                stop = True
            else:
                i += 5
                if i >= 20:
                    stop = True
        c = m.read(setp + i, 1)[0]
        if not c:
            if i < 20:
                buf[i] = 0
        elif 0 < i < 20:
            buf[i - 1] = 0                                     # the narrow_to_wide truncation rule
        return buf

    def set_len(self, buf):
        n = 0
        while n < len(buf) and buf[n]:
            n += 1
        return n

    def h_ends_in(self, m):
        setp = m.mu.reg_read(UC_X86_REG_ECX)
        name = m.mu.reg_read(UC_X86_REG_EDI)
        buf = self.expand_set(m, setp)
        res = 0
        if self.set_len(buf) > 0:
            ln = 0
            while m.r16(name + 2 * ln):
                ln += 1
            last = m.r16(name + 2 * ln - 2) if ln else m.r16(name - 2)
            res = 1 if any(buf[i] == (last & 0xFFFF) for i in range(self.set_len(buf))) else 0
        self.log.append(("ends_in_set", setp, name))
        return res

    def h_starts_in(self, m):
        setp = m.mu.reg_read(UC_X86_REG_ECX)
        name = m.arg(0)
        buf = self.expand_set(m, setp)
        res = 0
        if self.set_len(buf) > 0:
            first = m.r16(name)
            res = 1 if any(buf[i] == (first & 0xFFFF) for i in range(self.set_len(buf))) else 0
        self.log.append(("starts_in_set", setp, name))
        return res

    def h_ctor(self, m):
        self.log.append(("vector_ctor_iter", m.arg(0), m.arg(1), m.arg(2), m.arg(3)))
        return 0

    # ---- one invocation -------------------------------------------------
    def invoke(self, spec):
        e = self.e
        self.log = []
        out = e.alloc(2 * OUT_WORDS)
        e.mu.mem_write(out, struct.pack("<H", SENT) * OUT_WORDS)
        nb = e.alloc(80)
        e.mu.mem_write(nb + 2, struct.pack("<H", NAME_PRE))    # the word read at name - 2
        name_ptr = nb + 4
        e.mu.mem_write(name_ptr, pack(spec["name"]))
        p1 = e.alloc(80)
        e.mu.mem_write(p1, pack(spec["p1"]))
        e.mu.mem_write(FRAME_BASE - 128, b"\x00" * (128 - 16))  # frame and scratch below the args
        spec["out"], spec["name_ptr"], spec["p1_ptr"] = out, name_ptr, p1
        eax = e.call(FUNC, p1, spec["lim"], spec["style"], ecx=out, edx=name_ptr)
        return list(self.log), e.read(out, 2 * OUT_WORDS), eax


def slot_of(style, mutation):
    u = style & 0xFFFFFFFF
    if u > 0xC:
        return 6
    if mutation == "mode_remap_identity":
        return u
    if mutation == "mode_table_slot_wrong" and u == 10:
        return 4
    return REMAP[u]


def member(setstr, word):
    return any(word == ord(c) for c in setstr)


def compose(spec, mutation=None):
    """The expected call log, destination contents (None: left untouched) and EAX."""
    p1, name = spec["p1"], spec["name"]
    out, name_ptr, p1_ptr = spec["out"], spec["name_ptr"], spec["p1_ptr"]
    l_p1, l_name = len(p1), len(name)
    lim, style = spec["lim"], spec["style"]
    log = [("wide_length", name_ptr), ("wide_length", p1_ptr)]

    total = l_p1 + l_name + 5
    take_switch = (total < lim) if mutation == "gate_boundary_strict" else (total <= lim)
    if not take_switch:
        if l_p1 < lim or mutation == "gate_overflow_also_copies":
            log.append(("wide_copy", out, p1_ptr))
            return log, list(p1), out
        eax = 0 if mutation == "gate_exit_returns_zero" else l_p1
        return log, None, eax

    slot = slot_of(style, mutation)
    last_word = name[-1] if l_name else NAME_PRE               # what the ends-in predicate reads
    first_word = name[0] if l_name else 0                      # what the starts-in predicate reads

    if slot == 0:
        log.append(("wide_copy", out, name_ptr))
        log.append(("ends_in_set", SET_S_PTR, name_ptr))
        setstr = SET_SZ if mutation == "ends0_set_is_sz" else SET_S
        tp, fp = PIECE_APOST, PIECE_S
        if mutation == "ends_pieces_swapped":
            tp, fp = fp, tp
        piece = pw(tp if member(setstr, last_word) else fp)
        log.append(("narrow_to_wide", FR[-0x24], FR[-0x10], len(piece)))
        if mutation == "tail_order_swapped":
            log.append(("wide_append", out, p1_ptr))
            log.append(("wide_append", out, FR[-0x24]))
            res = name + p1 + piece
        else:
            log.append(("wide_append", out, FR[-0x24]))
            log.append(("wide_append", out, p1_ptr))
            res = name + piece + p1
    elif slot == 1:
        log.append(("wide_copy", out, p1_ptr))
        piece = pw(PIECE_DE)
        log.append(("narrow_to_wide", FR[-0x24], FR[-0x10], len(piece)))
        log.append(("wide_append", out, FR[-0x24]))
        log.append(("wide_append", out, name_ptr))
        res = p1 + piece + name
    elif slot == 2:
        log.append(("wide_copy", out, name_ptr))
        log.append(("ends_in_set", SET_SZ_PTR, name_ptr))
        tp, fp = PIECE_APOST, PIECE_ZED
        if mutation == "sz_pieces_swapped":
            tp, fp = fp, tp
        piece = pw(tp if member(SET_SZ, last_word) else fp)
        log.append(("narrow_to_wide", FR[-0x24], FR[-0x10], len(piece)))
        log.append(("wide_append", out, FR[-0x24]))
        log.append(("wide_append", out, p1_ptr))
        res = name + piece + p1
    elif slot == 3:
        log.append(("wide_copy", out, p1_ptr))
        log.append(("starts_in_set", SET_VOWEL_PTR, name_ptr))
        setstr = "aeio" if mutation == "aeiou_drops_u" else SET_VOWEL
        tp, fp = PIECE_DAP, PIECE_DE
        if mutation == "starts_pieces_swapped":
            tp, fp = fp, tp
        piece = pw(tp if member(setstr, first_word) else fp)
        log.append(("narrow_to_wide", FR[-0x24], FR[-0x10], len(piece)))
        log.append(("wide_append", out, FR[-0x24]))
        log.append(("wide_append", out, name_ptr))
        res = p1 + piece + name
    elif slot == 4:
        log.append(("wide_copy", out, p1_ptr))
        piece = pw(" de " if mutation == "mode5_piece_wrong" else PIECE_DI)
        log.append(("narrow_to_wide", FR[-0x24], FR[-0x10], len(piece)))
        log.append(("wide_append", out, FR[-0x24]))
        log.append(("wide_append", out, name_ptr))
        res = p1 + piece + name
    elif slot == 5:
        log.append(("vector_ctor_iter", FR[-0x2c], 2, 2, 0x42F530))
        log.append(("wide_copy", out, p1_ptr))
        for ch in ("(", ")"):
            log.append(("narrow_to_wide", FR[-0x2c], FR[-0x28], 2))
            log.append(("wide_append", out, FR[-0x2c]))
            if ch == "(":
                log.append(("wide_append", out, name_ptr))
        space = not (mutation == "mode10_missing_space")
        if space:
            log.append(("narrow_to_wide", FR[-0x2c], FR[-0x28], 2))
            log.append(("wide_append", out, FR[-0x2c]))
        res = p1 + pw("(") + name + pw(")") + (pw(" ") if space else [])
    else:
        src = p1_ptr if mutation == "default_first_copy_uses_p1" else FR[-0x2c]
        log.append(("wide_copy", out, src))
        base = list(p1) if mutation == "default_first_copy_uses_p1" else pw("(")
        log.append(("wide_append", out, name_ptr))
        log.append(("wide_append", out, FR[-0x2c]))            # ")"
        if mutation != "default_missing_space":
            log.append(("wide_append", out, FR[-0x2c]))        # " "
        log.append(("wide_append", out, p1_ptr))
        res = base + name + pw(")") + (pw(" ") if mutation != "default_missing_space" else []) + p1

    eax = l_name if mutation == "switch_returns_name_length" else out
    return log, res, eax


FIXED = [
    # style 0: the three predicate outcomes and the empty name (name - 2 is read)
    dict(p1=[ord("X")], name=[ord(c) for c in "Gas"], style=0, lim=99),
    dict(p1=[ord("X")], name=[ord(c) for c in "Rex"], style=0, lim=99),
    dict(p1=[ord("a"), ord("b")], name=[], style=0, lim=99),
    dict(p1=[ord("p")], name=[ord(c) for c in "Jez"], style=0, lim=99),       # ends in z only: set "s" vs "sz"
    # style 2: same predicate shape with the set "sz" and the piece "s "
    dict(p1=[ord("q")], name=[ord(c) for c in "Jez"], style=2, lim=99),
    dict(p1=[ord("q")], name=[ord(c) for c in "Rex"], style=2, lim=99),
    # style 3: first-character predicate over "aeiou"
    dict(p1=[ord("r")], name=[ord(c) for c in "uli"], style=3, lim=99),       # a vowel start; also the dropped-u set
    dict(p1=[ord("r")], name=[ord(c) for c in "Bob"], style=3, lim=99),
    dict(p1=[ord("r")], name=[], style=3, lim=99),
    # styles 5 and 10 and 1, 4, 6, 12, 13 and a negative style: the remap and both bracket blocks
    dict(p1=[ord("a"), ord("b")], name=[ord(c) for c in "cd"], style=5, lim=99),
    dict(p1=[ord("a"), ord("b")], name=[ord(c) for c in "cd"], style=10, lim=99),
    dict(p1=[], name=[], style=10, lim=99),
    dict(p1=[ord("k")], name=[ord(c) for c in "lo"], style=1, lim=99),
    dict(p1=[ord("k")], name=[ord(c) for c in "lo"], style=12, lim=99),       # style 12 remaps to slot 0
    dict(p1=[ord("k")], name=[ord(c) for c in "lo"], style=4, lim=99),        # style 4 remaps to the default block
    dict(p1=[ord("k")], name=[ord(c) for c in "lo"], style=6, lim=99),
    dict(p1=[ord("k")], name=[ord(c) for c in "lo"], style=13, lim=99),       # above the table: default
    dict(p1=[ord("k")], name=[ord(c) for c in "Gas"], style=-16, lim=99),     # negative style: default too
    # the capacity gate: total == lim switches, one less copies p1 only, three or more exits untouched
    dict(p1=[ord("a"), ord("b")], name=[ord(c) for c in "cd"], style=1, lim=9),
    dict(p1=[ord("a"), ord("b")], name=[ord(c) for c in "cd"], style=1, lim=8),
    dict(p1=[ord(c) for c in "klmn"], name=[], style=1, lim=3),   # l_p1 > lim: untouched, returns l_p1
    dict(p1=[ord(c) for c in "klmn"], name=[], style=1, lim=4),   # l_p1 == lim: also untouched
]


def rand_spec(rnd):
    def gen(lo, hi):
        n = rnd.randrange(lo, hi + 1)
        s = [ord(rnd.choice(ALPHABET)) for _ in range(n)]
        if s and rnd.random() < 0.5:
            s[-1] = rnd.choice(LAST)
        return s
    p1 = gen(0, 8)
    name = gen(0, 24)
    total = len(p1) + len(name) + 5
    style = rnd.randrange(0, 13) if rnd.random() < 0.75 else rnd.choice([13, 14, 60, 99, -16, 0x7FFFFFFF])
    if rnd.random() < 0.4:
        lim = total + rnd.choice([-2, -1, 0, 0, 1, 2])
    else:
        lim = rnd.randrange(0, total + 8)
    return dict(p1=p1, name=name, style=style, lim=lim)


def difference(actual_log, actual_raw, eax, mlog, mres, meax, i):
    if actual_log != mlog:
        for j, (a, b) in enumerate(zip(actual_log, mlog, strict=False)):
            if a != b:
                return f"case {i}: log entry {j} is {a}, expected {b}"
        return f"case {i}: log has {len(actual_log)} entries, expected {len(mlog)}"
    sent = struct.pack("<H", SENT) * OUT_WORDS
    if mres is None:
        if actual_raw != sent:
            return f"case {i}: destination was written on the untouched exit"
    else:
        want = pack(mres)
        n = len(want) // 2
        if actual_raw[:len(want)] != want:
            got = [int.from_bytes(actual_raw[2 * k:2 * k + 2], "little") for k in range(n)]
            return f"case {i}: destination words {got} at {n} words, expected {mres}"
        if actual_raw[2 * n:] != sent[2 * n:]:
            return f"case {i}: stray write past the destination's NUL"
    if eax != meax:
        return f"case {i}: EAX is {eax:#x}, expected {meax:#x}"
    return None


def check(exe, seed, count, mutation=None):
    runner = Runner(exe)
    rnd = random.Random(seed)
    for i, spec in enumerate(list(FIXED) + [rand_spec(rnd) for _ in range(count)]):
        actual_log, actual_raw, eax = runner.invoke(spec)
        mlog, mres, meax = compose(spec, mutation)
        bad = difference(actual_log, actual_raw, eax, mlog, mres, meax, i)
        if bad:
            return bad
    return None


MUTATIONS = ("gate_boundary_strict", "gate_exit_returns_zero", "gate_overflow_also_copies",
             "mode_remap_identity", "mode_table_slot_wrong", "ends_pieces_swapped",
             "ends0_set_is_sz", "sz_pieces_swapped", "starts_pieces_swapped", "aeiou_drops_u",
             "mode5_piece_wrong", "mode10_missing_space", "default_first_copy_uses_p1",
             "default_missing_space", "tail_order_swapped", "switch_returns_name_length")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    difference_ = check(exe, args.seed, args.count)
    if difference_:
        raise SystemExit(f"FAIL {difference_}")
    print(f"ok: {len(FIXED) + args.count} cases for FUN_{FUNC:08x} {NAME} ({len(FIXED)} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()