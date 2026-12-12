# SPDX-License-Identifier: GPL-3.0-or-later
"""Reposition a kind-1 edit box's two window fields around its caret, verified on local game.exe 1.14d.

Run: uv run python editbox_view_window_adjust.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 004fe7c0

`FUN_004fe7c0` (0x4fe7c0..0x4fe9e3, plain RET, no stack words) takes ESI = a kind-1 edit
box and moves the two integer fields at +0x4c/+0x50 so a text window around the caret at
+0x25c fits limits it measures itself. It sets the font from +0x270 through set_font
(FUN_00502ef0, whose body reaches an import slot), builds a display copy of the inline text
at +0x5c in a 300-unit frame buffer — wide_copy when bit 0 of the flags at +0x260 is clear,
otherwise the masked character '*' repeated L times (narrow_to_wide then STOSD/STOSW pattern
stores) — and measures with FUN_00501820/FUN_005017d0, which sum glyph widths per unit
(frontend-text-box.md), the latter honouring an EDX count. X (the caret's context width,
plus a measured '_' width when the caret sits at L) against that limit picks the fits tail
([+0x50]=L-1, [+0x4c]=0) or one of five window-adjust blocks; loops move the fields while
measured widths stay below the limit, and caret==L shrinks the working limit by the '_'
width (SUB at 0x4fe8a7). Callers include the set-text wrapper FUN_004ff5a0 (editbox_set_narrow
in src-frontier.md), which writes the caret to the new length just before this call, and
d2d_editbox_mouse; the abort trio the 12-10 skip cited sits past 0x4fe9e3 inside FUN_004fe9f0.

Checks game.exe only — no d2d counterpart can be claimed yet. The function is unnamed in
names.tsv; this doc names it `editbox_view_window_adjust` for the two fields it moves
(editbox-view-window-adjust.md). Mutants are planted in the model; shapes force them.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX
from unicorn.x86_const import UC_X86_REG_EIP, UC_X86_REG_ESP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4FE7C0

BOX_SIZE = 0x2A0                # the fake box; fields up to +0x270 are read or written
TEXT_OFF = 0x5C                 # the inline wide text (+0x25c caret, +0x260 flags, +0x270 font)
SCRATCH_OFF = -0x26C            # the display buffer inside this function's frame ([EBP-0x26c])
US_INDEX = 0x132                # the '_' converted at [EBP-0x8]: (−0x8 + 0x26c)/2 units past it
NEWLINE = 0xA                    # its glyph width counts as nothing but still consumes a unit
MASK_CHAR = 0x2A                 # '*' — the mask character narrow_to_wide converts at 0x4fe811

SET_FONT = 0x502EF0             # thiscall ECX font id; hook it (its body calls an import slot)
WIDE_LENGTH = 0x526800          # u16 units before the NUL; hooked to pin the source pointer
MEASURE_A = 0x501820            # width(text): wrapper feeding MEASURE_B with EDX = the length
MEASURE_B = 0x5017D0            # width(text, up to EDX units), glyph widths summed


def s32(x):
    return x & 0xFFFFFFFF


def ss(x):
    """A 32-bit word reinterpreted as signed — what the body's CMP/JGE compare."""
    x &= 0xFFFFFFFF
    return x - (1 << 32) if x & 0x8000_0000 else x


class Case:
    """One case's planted values; the process plant and the model read this object."""

    def __init__(self):
        self.font = 1           # +0x270, the font id handed to set_font
        self.b14 = 20           # +0x14: the working limit starts as [ESI+0x14] − 2*[ESI+0x40]
        self.b40 = 3            # +0x40
        self.st0 = 0            # +0x4c at entry (the lower window field)
        self.en0 = 9            # +0x50 at entry (the upper one)
        self.caret = 0          # +0x25c
        self.masked = False     # bit 0 of +0x260: the display becomes '*' repeated L times
        self.text = []          # u16 units planted at +0x5c, NUL-terminated (L ≤ 240)
        self.widths = {}        # glyph widths keyed by unit: text chars, '*', '_'


class ModelFailure(Exception):
    pass


def measure(chars, widths, count):
    """The sum rule of FUN_005017d0 (0x5017e5..0x50180c): glyph width per unit, '\n' adds 0."""
    total = 0
    seen = 0
    for c in chars:
        if count is not None and seen >= count:
            break
        if c != NEWLINE:
            try:
                total += widths[c]
            except KeyError as err:
                raise ModelFailure(f"unscripted glyph width for {err!r}") from None
        seen += 1
    return total


def view(display, start):
    """display[start:] with the bounds a real pointer into the scratch buffer would have."""
    if start < 0:
        raise ModelFailure("a negative start would index before the display buffer")
    return display[start:]


class Model:
    """FUN_004fe7c0's own logic; each step cites the disassembly it comes from."""

    def __init__(self, mutation=None):
        self.m = mutation

    def expected(self, case):
        m = self.m
        tr = [("font", case.font)]                    # set_font([ESI+0x270]), 0x4fe7d1
        b14, b40 = case.b14, case.b40
        w_lim = ss(b14 - (b40 + b40))                 # the local limit at [EBP-0x14], 0x4fe7e5
        text = list(case.text)
        L = len(text)                                 # wide_length answers the planted text
        tr.append(("len", L))                         # &text is checked in the rig, not here
        if m == "mask_pattern_dropped":               # mutant ignores bit 0 of +0x260...
            display = text                            # ...and displays the raw text when masked
        elif case.masked:
            display = [MASK_CHAR] * L                 # '*' repeated L (0x4fe81f..0x4fe847)
        else:
            display = list(text)                      # wide_copy of +0x5c into the frame, 0x4fe852

        w_s = measure(display, case.widths, None)     # m820 of the whole display, 0x4fe85d..0x4fe862
        tr.append(("m820", "S0", w_s))
        w_u = case.widths[0x5F]                       # the '_' at [EBP-8], measured 0x4fe881..0x4fe884
        tr.append(("m820", "us", w_u))
        caret = ss(case.caret)
        x = (w_s + w_u) if caret == L else w_s        # LEA/MOV pair 0x4fe891..0x4fe896
        st, en = ss(case.st0), ss(case.en0)         # the fields as they stand on entry

        fits = (x < w_lim) if m == "fits_check_strict_lt" else (x <= w_lim)   # JLE at 0x4fe89d
        if fits:                                      # the tail at 0x4fe9d1..0x4fe9d8
            if m == "tailfit_swap":                   # mutant trades the two field values
                return tr, (ss(L - 1), 0)
            return tr, (0, ss(L - 1))                # [+0x50]=L−1, [+0x4c]=0

        w_lim2 = ss(w_lim - w_u) if caret == L else w_lim   # SUB EDI,EAX at 0x4fe8a7 when C==L
        if m == "limit_adjust_dropped":               # mutant keeps the unadjusted limit
            w_lim2 = w_lim

        def gate(width):                              # CMP EAX,EDI / JGE inside each loop
            return width >= w_lim2

        if caret <= en:                               # CMP ECX,[ESI+0x50] / JLE at 0x4fe8ac
            if caret > ss(st + 1):                   # block 0x4fe942 via the signed JG at 0x4fe8f6
                first = measure(view(display, st), case.widths, None)     # m820, all that is left
                if m == "block942_uses_span":         # mutant measures only en−st+1 units of it
                    first = measure(view(display, st), case.widths, ss(en - st + 1))
                tr.append(("m820", f"S{st}", first))  # 0x4fe942..0x4fe94e
                if first >= w_lim2:                   # the JGE at 0x4fe950 enters block 0x4fe996
                    en = ss(st + 1)                  # [+0x50]=st+1, CMP/JGE skips when it is ≥ L
                    while True:                       # loop 0x4fe9a3, exit through 0x4fe9c7
                        if en >= L:                   # the JGE at 0x4fe9a1 checks before measuring
                            break
                        w = measure(view(display, st), case.widths, ss(en - st + 1))   # m7d, span
                        tr.append(("m7d", f"S{st}", ss(en - st + 1), w))               # 0x4fe9b5
                        if gate(w):                   # the JGE at 0x4fe9ba ends the loop
                            break
                        en = ss(en + 1)              # 0x4fe9be; JL back while en < L (0x4fe9c5)
                    en = ss(en - 1)                  # the shared exit at 0x4fe9c7 subtracts 1
                else:                                 # the width<limit branch at 0x4fe952..0x4fe960
                    en, st = ss(L - 1), ss(L - 2)   # EBX := L−1 feeds [+0x50]; [+0x4c] = it − 1
                    while st != 0:                    # loop 0x4fe970; exits fall into 0x4fe98c
                        w = measure(view(display, st), case.widths, None)   # m820 again on the tail
                        tr.append(("m820", f"S{st}", w))                      # 0x4fe97a
                        if gate(w):                   # the JGE at 0x4fe981 ends it
                            break
                        st = ss(st - 1)              # ADD [ESI+0x4c],EBX with EBX = −1 (0x4fe962/983)
                    st = ss(st + 1)                  # the shared exit at 0x4fe98c adds 1
            else:                                     # the clamp path at 0x4fe8f8..0x4fe90f
                a = ss(caret - 1)                    # LEA EAX,[ECX−1]
                st = a if (a >= 0 or m == "clamp_negative_kept") else 0   # SETL/SUB/AND clamp below 0
                en = ss(st + 1)                      # [+0x50] = clamped + 1...
                while True:                           # loop 0x4fe914; the JGE at 0x4fe912 skips it
                    if en >= L:                       # when the new end is already ≥ L
                        break
                    w = measure(view(display, st), case.widths, ss(en - st + 1))   # m7d with span
                    tr.append(("m7d", f"S{st}", ss(en - st + 1), w))               # 0x4fe926
                    if gate(w):                       # the JGE at 0x4fe92d ends it
                        break
                    en = ss(en + 1)                  # 0x4fe92f; JL back while end < L (0x4fe936)
                en = ss(en - 1)                      # the shared exit at 0x4fe938 subtracts 1
        else:                                         # case A, caret beyond the end (0x4fe8ae..b6)
            st, en = ss(caret - 1), caret            # [+0x50]=C and [+0x4c]=C−1 written first
            if st != 0:                               # TEST/JZ at 0x4fe8b9 skips the loop for C == 1
                while True:                           # loop 0x4fe8c0, exit through 0x4fe8e4
                    w = measure(view(display, st), case.widths, ss(en - st + 1))   # m7d with span
                    tr.append(("m7d", f"S{st}", ss(en - st + 1), w))               # 0x4fe8d2
                    if gate(w) and m != "width_gate_dropped":   # CMP EAX,EDI / JGE at 0x4fe8d9
                        break                                     # the mutant never takes it
                    st = ss(st - 1)                  # ADD [ESI+0x4c],EBX with EBX = −1 (0x4fe8bb/db)
                    if st == 0:                       # CMP [+0x4c],0 / JNZ at 0x4fe8de..e2
                        break
            st = ss(st + 1)                          # the shared exit at 0x4fe8e4 adds 1
        return tr, (st, en)


class Rig:
    """Runs one case on game.exe with set_font, wide_length and both measures hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.box = self.machine.alloc(BOX_SIZE + 16)
        for hook, handler, nstack in ((SET_FONT, self.on_font, 0),
                                      (WIDE_LENGTH, self.on_len, 0),
                                      (MEASURE_A, self.on_m820, 0),
                                      (MEASURE_B, self.on_m7d, 0)):
            self.machine.hook(hook, handler, nstack)
        self.case = None
        self.trace = []

    # --- stand-ins: each records what the body hands over and answers per case
    def on_font(self, e):
        font = s32(self.mu.reg_read(UC_X86_REG_ECX))
        if font != s32(self.case.font):
            raise CaseFailure(f"set_font got {font}, not the box's +0x270 value")
        self.trace.append(("font", self.case.font))
        return 0

    def on_len(self, e):
        src = s32(self.mu.reg_read(UC_X86_REG_ECX))
        if src != s32(self.box + TEXT_OFF):
            raise CaseFailure(f"wide_length got {src:#x}, not the box text at +0x5c")
        L = len(self.case.text)
        self.trace.append(("len", L))
        return L

    def units(self, ptr):
        """The NUL-terminated u16 run at a frame pointer."""
        out = []
        p = s32(ptr)
        while True:
            c = struct.unpack("<H", self.mu.mem_read(p, 2))[0]
            if c == 0 or len(out) >= 512:
                return out
            out.append(c)
            p += 2

    def label(self, e):
        """Frame pointers become S<index> / us against [EBP−0x26c], the display buffer."""
        ptr = s32(self.mu.reg_read(UC_X86_REG_ECX))
        ebp = s32(self.mu.reg_read(UC_X86_REG_EBP))
        idx = (ptr - s32(ebp + SCRATCH_OFF)) // 2
        if idx == US_INDEX:
            return "us"
        if not 0 <= idx <= len(self.case.text) + 1:
            raise CaseFailure(f"measure pointer {ptr:#x} is outside the display buffer (idx {idx})")
        return f"S{idx}"

    def on_m820(self, e):
        label = self.label(e)                        # count comes from wide_length inside; not needed
        chars = self.units(self.mu.reg_read(UC_X86_REG_ECX))
        w = measure(chars, self.case.widths, None)   # the wrapper measures all that is left (0x501823)
        self.trace.append(("m820", label, w))
        return w

    def on_m7d(self, e):
        label = self.label(e)                        # S<index> only; the '_' buffer never reaches it
        count = s32(self.mu.reg_read(UC_X86_REG_EDX))   # the caller's span in units (0x4fe8c6..d2)
        chars = self.units(self.mu.reg_read(UC_X86_REG_ECX))
        w = measure(chars, self.case.widths, count)  # stop at NUL or count, '\n' adds nothing (0x5017e5)
        self.trace.append(("m7d", label, count, w))
        return w

    # --- plumbing
    def plant(self):
        """Writes the fake box so every fixed-offset read and write lands on planted data."""
        case = self.case
        mu = self.mu
        for off, val in ((0x14, case.b14), (0x40, case.b40), (0x4C, case.st0),
                         (0x50, case.en0), (0x25C, case.caret)):
            mu.mem_write(self.box + off, struct.pack("<i", s32(val)))
        mu.mem_write(self.box + 0x260, bytes([1 if case.masked else 0]))   # only bit 0 is read here
        mu.mem_write(self.box + 0x270, struct.pack("<I", s32(case.font)))
        buf = b"".join(struct.pack("<H", c) for c in case.text) + b"\0\0"
        mu.mem_write(self.box + TEXT_OFF, buf)

    def run(self, case):
        self.case = case
        self.trace = []
        self.plant()
        eax = self.machine.call(FUNC, regs={"ESI": self.box}, limit=4_000_000)
        mu = self.mu
        if mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
            raise CaseFailure(f"caret {case.caret}: did not return")
        if mu.reg_read(UC_X86_REG_ESP) != emu.STACK + emu.STACK_SIZE - 0x1000:
            raise CaseFailure(f"stack ended at {mu.reg_read(UC_X86_REG_ESP):#x}")
        fields = (struct.unpack("<i", mu.mem_read(self.box + 0x4C, 4))[0],
                  struct.unpack("<i", mu.mem_read(self.box + 0x50, 4))[0])
        return list(self.trace), fields, eax


class CaseFailure(Exception):
    pass


def check_case(rig, case, mutation=None):
    got_tr, got_fields, _ = rig.run(case)
    want_tr, want_fields = Model(mutation).expected(case)
    if got_tr != want_tr:
        raise CaseFailure(f"caret {case.caret} L {len(case.text)}: trace mismatch\n  got  {got_tr}\n"
                          f"  want {want_tr}")
    if got_fields != want_fields:
        raise CaseFailure(f"caret {case.caret}: fields {[hex(v) for v in got_fields]}, "
                          f"expected {[hex(v) for v in want_fields]}")


SHAPES = ["fits_long", "exact_fit", "caret_end", "masked", "wide_a", "block942",
          "clamp_path", "zero_len"]


def base_case():
    case = Case()
    return case


def make_case(rng, shape=None):
    """One case per shape; every mutant's forcing branch appears in its own shape."""
    if shape is None:
        shape = rng.choice(SHAPES + ["plain"])
    case = base_case()

    def chars(n, widths):                 # distinct text units with the given per-char widths
        out = []
        for i in range(n):
            c = 0x61 + i                  # 'a', 'b', ... — distinct from '*', '_' and '\n'
            out.append(c)
            case.widths[c] = widths[i % len(widths)]
        return out

    if shape == "plain":                  # an unscripted mix for the random tail of the list
        n = rng.randrange(1, 7)
        case.text = chars(n, [rng.randrange(1, 5) for _ in range(n)])
        case.caret = rng.randrange(0, len(case.text) + 1)
        case.masked = bool(rng.randrange(2))
        case.st0 = rng.randrange(0, 4)
        case.en0 = case.st0 + rng.randrange(0, 5)
        case.b14 = rng.randrange(5, 41)
        case.b40 = rng.randrange(0, 6)
    elif shape == "fits_long":            # X well under the limit: the fits tail with L >= 2
        case.text = chars(4, [2, 2, 2, 2])
        case.caret = 4                    # == L, so X takes the W_S + W_u arm and still fits
        case.b14, case.b40 = 60, 5        # limit 50 > X = 8 + W('_')
        case.st0, case.en0 = 2, 7
    elif shape == "exact_fit":            # X equals the limit exactly: catches a strict-< mutant
        case.text = chars(3, [2, 3, 4])   # W_S = 9; caret != L so X = W_S with no '_' width
        case.caret = 1
        case.b14, case.b40 = 9, 0         # limit 9 == X → baseline takes the fits tail
        case.st0, case.en0 = 0, 0         # mutant's scroll branch: case A ends (1,1), not (0,2)
    elif shape == "caret_end":            # C == L and a loop compares against the shrunk limit
        case.text = chars(2, [1, 1])      # W_S = 2; limit 3 > X? no: X = 2 + W('_') = 7 > 3 → scroll
        case.caret = 2                    # == L → lim2 = 3 − 5 = −2 (baseline exits at once)
        case.b14, case.b40 = 3, 0
        case.st0, case.en0 = 0, 0         # C > en0 → case A: mutant's limit 3 keeps it stepping down
        case.widths[0x5F] = 5
    elif shape == "masked":               # bit 0 set: display is '*'*L; raw widths would flip X
        case.text = chars(3, [6, 6, 6])   # W_S raw 18 > limit 10; masked W_S 3 fits instead
        case.caret = 1                    # != L → X = W_S of the display actually planted
        case.masked = True
        case.b14, case.b40 = 10, 0
        case.st0, case.en0 = 0, 2
    elif shape == "wide_a":               # case A whose loop exits on the width gate at once
        case.text = chars(3, [5, 5, 5])   # X = 15 + W('_') > limit 5 → scroll; C = L → lim2 = 3
        case.caret = 3                    # > en0 = 0 → st = 2, en = 3; span at S2 sums 5 ≥ 3 → exit
        case.b14, case.b40 = 5, 0
        case.st0, case.en0 = 0, 0
    elif shape == "block942":             # C ≤ end and C > start+1: the block at 0x4fe942
        case.text = chars(4, [5, 5, 5, 5])   # full tail from S0 = 20 ≥ limit 17; span 3 = 15 < 17
        case.caret = 2                    # == en0 and > st0+1 → block 942, both branches differ
        case.b14, case.b40 = 17, 0
        case.st0, case.en0 = 0, 2         # mutant measures the span: 15 < 17 takes the other branch
    elif shape == "clamp_path":           # C ≤ end and C ≤ start+1 with C−1 < 0 → clamp to 0
        case.text = chars(3, [5, 5, 5])   # X = 15 > limit 10 → scroll; caret 0 → a = −1 clamped
        case.caret = 0
        case.b14, case.b40 = 10, 0
        case.st0, case.en0 = 2, 5         # baseline (0,1); mutant keeps −1 and reads before the buffer
    else:                                 # zero_len: empty text, caret == L == 0
        case.text = []
        case.caret = 0                    # == L → X = W('_') = 2 > limit 1 → scroll with lim2 = −1
        case.b14, case.b40 = 1, 0
        case.st0, case.en0 = 0, 0         # clamp path: a = −1 → (0,0) with no loop measurement

    case.widths.setdefault(0x5F, 2)       # the '_' default; shapes that care override it above
    case.widths[MASK_CHAR] = case.widths.get(MASK_CHAR, 1)
    return case


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261214)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    made = 0
    while made < args.count:              # every dedicated shape runs at least once in the list
        if made < len(SHAPES):
            case = make_case(rng, shape=SHAPES[made])
        else:
            case = make_case(rng)
        check_case(rig, case)
        made += 1
    print(f"ok: {made} cases for FUN_{FUNC:08x} editbox_view_window_adjust")

    if args.mutation_check:
        mutants = [
            ("displays the raw text when the mask bit is set", "mask_pattern_dropped"),
            ("takes the fits tail only below the limit, never on it", "fits_check_strict_lt"),
            ("trades the two fields in the fits tail", "tailfit_swap"),
            ("keeps the unadjusted limit when the caret sits at L", "limit_adjust_dropped"),
            ("ignores the width gate in case A's step-down loop", "width_gate_dropped"),
            ("measures a span instead of the whole tail in block 0x4fe942", "block942_uses_span"),
            ("keeps a negative start on the clamp path", "clamp_negative_kept"),
        ]
        SHAPE_FOR = {"mask_pattern_dropped": "masked", "fits_check_strict_lt": "exact_fit",
                     "tailfit_swap": "fits_long", "limit_adjust_dropped": "caret_end",
                     "width_gate_dropped": "wide_a", "block942_uses_span": "block942",
                     "clamp_negative_kept": "clamp_path"}
        for name, mutation in mutants:
            case = make_case(rng, shape=SHAPE_FOR[mutation])   # structural forcing
            try:
                check_case(rig, case, mutation)
            except (CaseFailure, ModelFailure) as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught")
        print("mutants ok")


if __name__ == "__main__":
    main()