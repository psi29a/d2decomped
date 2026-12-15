# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041da60 (word-stream escape quantizer) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python quantize_word_stream.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0041da60

FUN_0041da60 takes five stack arguments (capacity, source word pointer, a bound item,
the count n, a shift byte) plus EAX as the destination start and makes no calls.
It writes a two-byte header ((shift-1) mod 256 << 8), echoes the first n source words
into the output while sign-extending them into a frame word array D at [ebp-0x38], then
runs an escape/quantize loop whose frame-slot aliases are deliberate: the entry index
lives at [ebp-8] (initialised to n-1, toggled only when n==2), each entry's budget sits
two slots past its data word so budget[i] aliases D[i+2], and for n>=4 those aliasing
reads hit frame slots this function writes itself at other times. The per-iteration body
computes the signed magnitude against D[idx] through the CDQ/XOR trick, compares it with
a bit-table value shifted by the shift byte, and then either shrinks the budget by one
while emitting 0x80 or walks the budget up in steps of eight (clamped at 0x58, guarded
by [ebp-0x10]) emitting 0x81 each step. A run-path iteration then accumulates shifted
half-word bits under the magnitude, joins the sum with the sign-flagged delta of D[idx]
clamped to [-0x8000,0x7fff], emits flag|bits low byte, and adds a second table's value
to the budget; both budget and stored word clamp back into [0,0x58]. The loop runs while
its unsigned counter (starting at n) stays below the bound floor(p3/2), which for n==3
lives in the same slot as entry 2's budget so it drifts during the run. Bails return
pos+2 from the in-loop capacity check; a too-small precheck returns the wrapped 2n+2
after having written only the header; a full pass returns the final write position.

The oracle runs game.exe's own function into a zero-filled destination with the stack
window around sp re-zeroed before each call, so the aliasing reads of slots this
function does not initialise see zeros and match Model's frame by construction. Table
reads at DAT_006cfd38/DAT_006cfcb8 resolve through machine memory, because a budget
slot can alias an echoed word (negative words reach below the table base) and both
sides must then land on the same image bytes. Mutant claims cover the header decrement,
the pre-loop capacity gate, the echo store, the absolute-value trick, the budget
initialiser, the escape byte, the in-loop bail's plus-two and the entry-index init;
each is caught at the default count and at `--count 1`. Shift bytes are restricted to
(shift-2) mod 32 <= 5 because for larger values the bit accumulator's doubling
overshoots its cap, so the SHL loop in the original spins without a terminal state. Callers FUN_0041e360 and
FUN_0041e3c0 reach this body after FUN_0041da30 (storm_bits_widths); no d2d counterpart
is recorded yet.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x41DA60
TBL_A_ADDR = 0x6CFD38        # bit table; [EDI*4 + base] so the index is the element no.
TBL_B_ADDR = 0x6CFCB8        # joiner table indexed by the masked or-accumulator
OUT_CAP = 0x800              # destination window; real writes stay far below it
CALL_LIMIT = 400000
M32 = 0xFFFFFFFF

# Shift bytes that keep the bit accumulator finite: (s-2) mod 32 <= 5, so the working
# bit starts at 1 and its SHL doublings reach the cap instead of overshooting it.
SAFE_SHIFTS = tuple(s for s in range(256) if ((s - 2) & 31) <= 5)


class CaseFailure(Exception):
    pass


class ModelFailure(Exception):
    """The mutant model itself failed; only then may a crash count as a kill."""


def _u32(v):
    return v & M32


def _s32(v):
    v &= M32
    return v - 0x100000000 if v >= 0x80000000 else v


class Case:
    """One call configuration. words is the source blob, kept in s16 range."""

    def __init__(self, cap, p3, n, shift, words):
        self.cap = _u32(cap)
        self.p3 = p3            # signed argument; the code reads it as a dword
        self.n = n              # >= 1 (n==0 would read D[-1], an uninitialised slot)
        self.shift = shift      # byte from SAFE_SHIFTS
        self.words = words

    @property
    def blob(self):
        return b"".join(struct.pack("<h", w) for w in self.words)


class Model:
    """Literal transcription of FUN_0041da60.

    ESI/EDI are tracked as offsets from the destination start; [ebp-0xc] (the stored
    destination pointer) is implicit zero, so returns are plain offsets. The source is
    read through self.src by byte offset in self.src_off. Frame slots live in
    self.fr (zero-initialised), addressed relative to a virtual base of 0x60 so that
    -8 means [ebp-8]. The reload block at 0x41db15 re-reads the source pointer and n
    from their argument slots; both are identity here because nothing else writes them.
    """

    def __init__(self, tbl_read):
        self.tbl_read = tbl_read   # callable(addr) -> dword, resolves into the image
        self.fr = bytearray(0xC0)  # frame slots
        self.ob = bytearray()      # output bytes written so far
        self.src = b""             # source blob
        self.src_off = 0           # byte offset of ECX within src
        self._esi = 0              # ESI mirror as an offset from the dst start
        self._edi = 0              # EDI mirror likewise

    def base(self, off):
        return off + 0x60

    def rd32(self, off):
        return struct.unpack_from("<I", self.fr, self.base(off))[0]

    def wr32(self, off, v):
        struct.pack_into("<I", self.fr, self.base(off), _u32(v))

    def rd8(self, off):
        return self.fr[self.base(off)]

    def wr8(self, off, v):
        self.fr[self.base(off)] = v & 0xFF

    def word_src(self):
        (v,) = struct.unpack_from("<h", self.src, self.src_off)
        return v                        # MOVSX keeps the signed value

    def tbl_a_at(self, slot_off):
        """dword[TBL_A + 4*budget], matching [EDI*4 + DAT_006cfd38]. The address
        wraps mod 2^32 like the register arithmetic does; a budget holding a huge
        bound value (n==3 aliases entry 2's budget onto the bound slot) therefore
        lands back near the table instead of past the image."""
        return self.tbl_read((TBL_A_ADDR + 4 * _u32(self.rd32(slot_off))) & M32)

    def store_ob(self, off, size, value):
        while len(self.ob) < off + size:
            self.ob.append(0)
        v = _u32(value) & ((1 << (8 * size)) - 1)
        self.ob[off:off + size] = v.to_bytes(size, "little")

    # flags ---------------------------------------------------------------
    def cmp(self, a, b):
        a, b = _u32(a), _u32(b)
        s = _s32(a) - _s32(b)
        self.zf = a == b
        # SF comes from the wrapped 32-bit result like the ALU does; an exact
        # Python difference would mis-set it whenever the subtraction overflows
        self.sf = _s32(_u32(s)) < 0
        self.cf = a < b                       # unsigned borrow
        self.of = not (-0x80000000 <= s <= 0x7FFFFFFF)

    def test(self, a, b):
        r = _u32(a) & _u32(b)
        self.zf = r == 0
        self.sf = _s32(r) < 0
        self.cf = self.of = False

    @staticmethod
    def ja(zf, cf):          # unsigned strictly greater
        return (not zf) and (not cf)

    def run(self, cap, p3, n, shift, words, claim=None):
        """Returns the dword EAX holds at the function's RET."""
        self.fr = bytearray(0xC0)
        self.ob = bytearray()
        self.src = b"".join(struct.pack("<h", w) for w in words)
        self.src_off = 0
        self._esi = self._edi = 0

        # 0x41da66..79: EDX=cap, flags from CMP EDX,2; EBX=n; ESI=EDI=[ebp-0xc]=dst
        cap_u32 = _u32(cap)
        self.cmp(cap_u32, 2)
        if self.cf:                           # JNC not taken -> MOV EAX,2 and RET
            return 2

        # 0x41da8c..9c: header word (shift-1)<<8 at the dst start; ESI passes it
        al = shift & 0xFF
        if claim != "header_shift_untouched":
            al = _u32(al - 1) & 0xFF          # SUB AL,1 wraps in AL only
        self.wr8(-3, al)
        self.wr8(-4, 0)
        self.store_ob(self._esi, 2, _u32(self.fr_word32(-4)))

        # 0x41da9f..ab: eax = 2n - dst + (dst+2); signed > cap -> return it unwritten
        esi_off = _u32(self._esi + 2)         # ADD ESI,2
        self._esi = esi_off
        eax_val = _u32(_s32(2 * n) - 0 + _s32(esi_off))   # the pointer values cancel
        self.cmp(eax_val, cap_u32)
        precheck_bail = (not self.zf) and (self.sf == self.of)   # JG at 0x41daab
        if precheck_bail and claim != "capacity_precheck_ignored":
            return eax_val

        return self._main_body(cap_u32, p3, n, shift, claim)

    def fr_word32(self, off):
        """Word read used by MOV AX,[ebp+off]: the low 16 bits of the dword."""
        return _u32(self.rd32(off)) & 0xFFFF

    def _main_body(self, cap_u32, p3, n, shift, claim):
        # 0x41daad..d5: budgets at -0x30/-0x2c, then echo n words into D[] and dst
        init = 0x2B if claim == "budget_init_45" else 0x2C
        self.wr32(-0x30, init)
        self.wr32(-0x2c, init)
        i = 0
        while i < _u32(n):                    # JC at 0x41dad5: unsigned i<n
            w = self.word_src()
            self.src_off = _u32(self.src_off + 2)
            self.wr32(-0x38 + 4 * i, _s32(w))         # MOVSX EDX into D[i]
            if claim != "echo_store_skipped":
                self.store_ob(self._esi, 2, _u32(w) & 0xFFFF)   # MOV word[ESI],DX
            self._esi = _u32(self._esi + 2)           # ADD ESI,2
            i += 1

        # 0x41dad7..db: floor-ish half(p3) via the CDQ correction, minus ESI
        edx_cdq = -1 if _s32(_u32(p3)) < 0 else 0
        eax = _s32(_u32(p3)) + edx_cdq       # SUB EAX,EDX (adds 1 when negative)
        eax >>= 1                            # SAR EAX,1: floor divide the signed value
        self._edi = _u32(_s32(self._edi) + _s32(eax - self._esi))   # ADD EDI,EAX

        # 0x41dae3..f2: [-0x20]=n; [-0x10] = signed-edi when not less, else 0
        # (XOR/SETL gives eax in {0,1}; SUB EAX,1 then AND EAX,EDI inverts the pick)
        self.test(self._edi, self._edi)
        less = self.sf != self.of             # SETL AL on s32(edi) < 0
        self.wr32(-0x20, _u32(n))
        self.wr32(-0x10, _u32(0 if less else _s32(self._edi)))

        # 0x41daf5..db: bound = p3>>1 unsigned; entry index init n-1; JC into loop
        self.wr32(0x18, _u32(shift))          # seed the shift-byte argument slot
        self.wr32(0x10, _u32(p3))             # seed the p3 argument slot (clobbered later)
        bound = _u32(_u32(p3)) >> 1           # SHR EAX,1: raw unsigned shift
        idx_init = _u32(n + 1) if claim == "entry_index_init_n" else _u32(n - 1)
        self._edi = idx_init                  # LEA EDI,[EBX+-1]
        self.wr32(-0x8, idx_init)
        self.wr32(-0x28, bound)
        self.cmp(_u32(n), bound)
        if not self.cf:                       # JC taken -> 0x41db1b; else leave
            return _u32(self._esi)            # 0x41db07: EAX=ESI-dst, bytes so far

        return self._loop(cap_u32, n, claim)

    def _loop(self, cap_u32, n, claim):
        """The while body from 0x41db1b; returns the final RET dword."""
        while True:
            # 0x41db1b..26: capacity check on pos+2; bail returns pos+2
            edx = _u32(_s32(self._esi) + 2)   # MOV EDX,ESI; SUB [ebp-0xc]; ADD 2
            self.cmp(edx, cap_u32)
            if (not self.zf) and (self.sf == self.of):     # JG -> 0x41dccb
                base = _u32(self._esi)                    # EAX=ESI-[ebp-0xc]
                return _u32(base + 2) if claim != "midloop_bail_no_plus_two" else base

            # 0x41db2c..3a: the n==2 toggle of [ebp-8] (EDI cycles between 0 and 1)
            self.cmp(_u32(n), 2)
            if self.zf:                             # JNZ skips; here n==2
                self.test(self._edi, self._edi)
                new = 1 if self.zf else 0           # SETZ AL / MOV EDI,EAX
                self._edi = new
                self.wr32(-0x8, new)

            # 0x41db3d..46: read the next source word sign-extended (MOVSX/MOV ECX,EDX)
            w = self.word_src()                     # MOVSX EDX,[ECX]
            self.src_off = _u32(self.src_off + 2)   # ADD ECX,2 (slot [ebp+0xc] follows)

            # 0x41db48..55: signed difference against D[idx], |diff| via CDQ/XOR/SUB
            idx = self.rd32(-0x8)
            d = _s32(self.rd32(-0x38 + 4 * idx))    # MOV EDX,[EBP+idx*4-0x38]
            diff = _u32(_s32(w) - d)                # SUB EAX,EDX (ECX already holds w)
            sign_mask = M32 if _s32(diff) < 0 else 0 # CDQ; XOR EAX,EDX; SUB EAX,EDX
            if claim != "abs_trick_omitted":
                mag = _u32(_u32(diff ^ sign_mask) - sign_mask)
            else:
                mag = diff                          # mutant keeps the signed value

            # 0x41db57..7a: flags -> flag byte; budget table lookup, shift, compare
            self.cmp(_s32(w), d)                     # CMP ECX,[EBP+idx*4-0x38] signed
            ge = self.sf == self.of                  # SETGE BL (BL=1 when >=)...
            flag_byte = 0 if ge else 0x40            # ...SUB EBX,1 / AND EBX,0x40
            bslot = -0x30 + 4 * idx                  # [EBP+idx*4-0x30]: budget of idx
            t_val = self.tbl_a_at(bslot)             # EDX = TBL_A[budget] (unshifted)
            s_byte = self.rd8(0x18) & 0xFF           # MOVZX ECX,[EBP+0x18]
            self.wr32(-0x1c, _u32(s_byte))
            shifted = _u32(t_val >> (s_byte & 31))   # SHR EDI,CL with CL=s_byte
            self.cmp(mag, shifted)                   # CMP EAX,EDI unsigned
            run_path = not self.cf                   # JNC at 0x41db7a: mag >= shifted

            if run_path:
                t = self._walk(mag, t_val)           # EDX ends the walk on its last read
                self._acc_join(t, mag, flag_byte)    # accumulate + emit one joined byte
            else:
                self._escape(claim)                  # JMP 0x41dcab skips both blocks

            # 0x41dcab..b7: loop counter; re-enter while it stays below the bound
            c = _u32(self.rd32(-0x20) + 1)           # MOV EAX,[EBP-0x20]; ADD EAX,1
            self.wr32(-0x20, c)
            self.cmp(c, self.rd32(-0x28))            # CMP against the (possibly drifted) bound
            if not self.cf:                          # JC taken -> next iteration; else exit
                return _u32(self._esi)               # 0x41dcbe: EAX=ESI-[ebp-0xc]

    def _acc_join(self, t, mag, flag_byte):
        """0x41dbe6..dca3: accumulate shifted bits of t under mag, join and clamp."""
        h = self.rd8(-3) & 0xFF                     # MOV CL,[EBP-3] (header byte)
        shr_bits = _u32(t >> (h & 31))              # EDI=EDX; SHR EDI,CL
        self.wr32(-0x24, shr_bits)                  # the join side of this iteration
        ecx_v = _u32(_u32(self.rd32(-0x1c)) - 2)    # MOV ECX,[EBP-0x1c]; ADD ECX,-2
        self.wr32(-0x14, 0)                         # or accumulator starts empty
        bit = _u32(1 << ((ecx_v & 0xFF) & 31))      # MOV EDI,1; SHL EDI,CL (count&31)
        self.wr32(-0x18, 0)                         # accumulated sum
        self.wr32(0x10, 1)                          # working bit slot (clobbers p3 arg)
        cap = _u32(0x20)                            # CMP EDI,0x20 / JA keeps 0x20...
        self.cmp(bit, _u32(0x20))
        if not self.ja(self.zf, self.cf):           # ...else the clamp is the bit itself
            cap = bit
        self.wr32(-0x1c, cap)                       # [-0x1c] becomes the cap slot
        while True:                                 # 0x41dc21..44
            acc = self.rd32(-0x18)                  # MOV ECX,[EBP-0x18]
            cand = _u32(acc + t)                    # LEA EDI,[ECX+EDX*1]; CMP vs mag
            self.cmp(cand, mag)
            ecx_or = self.rd32(-0x14)               # MOV ECX,[EBP-0x14] each pass
            if not self.ja(self.zf, self.cf):       # JA skips when cand > mag unsigned
                orv = _u32(ecx_or | self.rd32(0x10))     # OR ECX,[EBP+0x10]
                self.wr32(-0x18, cand)              # MOV [-0x18],EDI
                self.wr32(-0x14, orv)               # MOV [-0x14],ECX
                ecx_reg = orv
            else:
                ecx_reg = ecx_or                    # loaded but not OR'd this pass
            working = self.rd32(0x10)
            if working == self.rd32(-0x1c):         # CMP [EBP+0x10],cap / JZ done
                break
            t = _u32(t >> 1)                        # SHR EDX,1
            self.wr32(0x10, _u32(working << 1))     # SHL dword[EBP+0x10],1 (mod 2^32)

        # 0x41dc46..dc8e: join the halves with the clamped delta of D[idx]
        join = _u32(self.rd32(-0x18) + self.rd32(-0x24))   # ADD EDX,[EBP-0x24]
        self.test(flag_byte, flag_byte)                    # TEST EBX,EBX
        idx4 = self.rd32(-0x8)                             # MOV EDI,[EBP-0x8]
        srcd = _s32(self.rd32(-0x38 + 4 * idx4))           # D[idx4] into EAX
        if self.zf:                                        # flag_byte==0 -> add path
            j = _u32(_s32(srcd) + _s32(join))              # ADD EAX,EDX
            self.cmp(j, 0x7FFF)
            eax_out = _u32(0x7FFF) if (not self.zf) and (self.sf == self.of) else j
        else:                                              # SUB path / low clamp
            j = _u32(_s32(srcd) - _s32(join))              # SUB EAX,EDX
            self.cmp(j, _u32(0xFFFF8000))
            eax_out = j if self.sf == self.of else _u32(0xFFFF8000)   # JGE keeps

        emit = _u32(flag_byte | (ecx_reg & 0xFF))          # OR BL,CL
        t2_idx = _u32(ecx_reg & 0x1F)                      # AND ECX,0x1f
        self.store_ob(self._esi, 1, emit & 0xFF)           # MOV byte[ESI],BL
        t2 = self.tbl_read((TBL_B_ADDR + 4 * t2_idx) & M32)   # [ECX*4 + DAT_006cfcb8]
        self._esi = _u32(self._esi + 1)                    # ADD ESI,1

        bslot4 = -0x30 + 4 * idx4
        self.wr32(bslot4, _u32(self.rd32(bslot4) + t2))    # ADD [budget],EDX
        self.wr32(-0x38 + 4 * idx4, eax_out)               # D[idx] = joined

        bval = _s32(self.rd32(bslot4))                     # budget clamp into [0,58]
        if bval < 0:                                       # JNS past the negative set
            self.wr32(bslot4, 0)
        elif bval > 0x58:                                  # CMP EAX,0x58 / JLE keeps
            self.wr32(bslot4, 0x58)

    def _walk(self, mag, t_val):
        """0x41db9b..dbe6: emit 0x81 while the budget keeps doubling past mag."""
        t = t_val                                   # EDX still holds TBL_A[budget]
        self.cmp(mag, _u32(t + t))                  # LEA ECX,[EDX+EDX*1]; CMP EAX,ECX
        keep = not (self.zf or self.cf)             # JBE leaves the walk when mag <= 2t
        while keep:
            idx = self.rd32(-0x8)                   # MOV ECX,[EBP-0x8]
            slot = -0x30 + 4 * idx                  # budget slot of the entry
            if _s32(self.rd32(slot)) >= 0x58:       # CMP [budget],0x58 / JGE leaves
                break
            if self.rd32(-0x10) == 0:               # CMP [-0x10],0 / JZ leaves
                break
            nb = _u32(_s32(self.rd32(slot)) + 8)    # MOV EDX,[budget]; ADD EDX,8
            self.wr32(slot, nb)                     # stored before the clamp compare
            if _s32(nb) > 0x58:                     # JLE keeps; otherwise clamp to 0x58
                self.wr32(slot, 0x58)
                nb = _u32(0x58)
            t = self.tbl_a_at(slot)                 # EDX = TBL_A[budget after the step]
            self.wr32(-0x10, _u32(_s32(self.rd32(-0x10)) - 1))   # SUB [-0x10],1
            self.store_ob(self._esi, 1, 0x81)       # MOV byte[ESI],0x81
            self._esi = _u32(self._esi + 1)         # ADD ESI,1
            self.cmp(mag, _u32(t + t))              # CMP EAX,EDI; JA keeps walking
            keep = not (self.zf or self.cf)         # JA at 0x41dbe4 -> the budget check
        return t                                   # EDX leaves the walk on this read

    def _escape(self, claim):
        """0x41db7e..96: shrink a nonzero budget by one and emit one escape byte."""
        idx = self.rd32(-0x8)
        slot = -0x30 + 4 * idx
        bv = self.rd32(slot)                        # MOV EAX,[EBP+idx*4-0x30]
        if bv != 0:                                 # TEST EAX,EAX / JZ skips the dec
            self.wr32(slot, _u32(_s32(bv) - 1))     # ADD EAX,-1 then store it back
        out_byte = 0x81 if claim == "escape_byte_swapped" else 0x80
        self.store_ob(self._esi, 1, out_byte)       # MOV byte[ESI],imm
        self._esi = _u32(self._esi + 1)             # ADD ESI,1; JMP past the accumulator


# ---------------------------------------------------------------------------
# harness

def real_run(machine, cfg):
    """Run the stock function once; returns (ret dword, zero-filled dest window)."""
    out = machine.alloc(OUT_CAP)          # alloc zero-fills
    srcp = machine.alloc(len(cfg.blob))
    machine.mu.mem_write(srcp, cfg.blob)
    # Emu.call fixes ESP at STACK+STACK_SIZE-0x1000 on each call, so the frame slots
    # this function reads without writing would otherwise inherit the previous case's
    # leftovers; re-zero a window around sp to make those reads deterministic zeros.
    base_sp = emu.STACK + emu.STACK_SIZE - 0x1000
    machine.mu.mem_write(base_sp - 0x200, b"\0" * 0x200)
    ret = machine.call(FUNC, cfg.cap, srcp, cfg.p3, cfg.n, cfg.shift,
                       regs={"EAX": out}, limit=CALL_LIMIT)
    return ret, bytes(machine.mu.mem_read(out, OUT_CAP))


def make_case(seed):
    rng = random.Random(seed)
    n = rng.randint(1, 8)
    pick = rng.random()
    if pick < 0.5:
        p3 = rng.randint(0, 48)          # ordinary small bounds
    elif pick < 0.62:
        p3 = -rng.randint(1, 8)          # negative: exercises the CDQ correction and a
                                         # raw-SHR bound near 2^31 that bails on capacity
    else:
        p3 = rng.randint(0x40, 0x180)    # large bounds run the loop until the cap bail
    if rng.random() < 0.45:
        cap = rng.randint(2, 0x40)       # tiny caps trigger precheck overflow and bails
    else:
        cap = rng.choice([0x80, 0xC0, 0x100, 0x200, 0x300])
    shift = rng.choice(SAFE_SHIFTS)
    words = []
    for _ in range(800):                 # far more than any run can consume
        r = rng.random()
        if r < 0.4:
            words.append(rng.randint(-5, 5))          # tiny diffs around the thresholds
        elif r < 0.8:
            words.append(rng.randint(-8192, 8191))
        else:
            words.append(rng.choice([-32768, 32767, -1, 1, 4000, -4000]))
    return Case(cap, p3, n, shift, words)


def force_probe(tbl_read, cfg, claim, k):
    """Bias a random config toward the state that makes `claim` observable."""
    cfg = Case(cfg.cap, cfg.p3, cfg.n, cfg.shift, list(cfg.words))

    def threshold(budget, shift):
        return tbl_read(TBL_A_ADDR + 4 * budget) >> (shift & 31)

    if claim == "capacity_precheck_ignored":
        # 2n+2 > cap so the real run bails here while a mutant would enter the loop
        cfg.cap = [3, 4, 5][k % 3]
        cfg.n = 3
        cfg.p3 = 8
    elif claim == "midloop_bail_no_plus_two":
        # pass the precheck (2n+2 <= cap), then bail at the first in-loop check
        cfg.cap = 4
        cfg.n = 1
        cfg.p3 = 8
    elif claim == "header_shift_untouched":
        # any case that reaches the header write observes it; vary the byte
        cfg.shift = SAFE_SHIFTS[(k * 7) % len(SAFE_SHIFTS)]
    elif claim == "echo_store_skipped":
        cfg.n = max(cfg.n, 2)             # echoed bytes must appear after the header
        cfg.p3 = max(cfg.p3, 4)
    elif claim in ("abs_trick_omitted", "escape_byte_swapped", "budget_init_45"):
        # Pin one entry (n==1 keeps idx at 0, so D[0] and its budget slot are the
        # only state) and aim the first difference just under a known threshold.
        cfg.n = 1
        cfg.p3 = [8, 0x20, 0x58][k % 3]
        cfg.cap = 0x200                   # no capacity bails; each iteration emits
        shift_found = None
        for s in range(1, 9):
            if claim == "budget_init_45":
                ta, tb = threshold(0x2C, s), threshold(0x2B, s)
                if ta != tb and 0 < max(ta, tb) <= 32000:
                    lo = min(ta, tb)
                    cfg.words = [0, lo + (k % (max(ta, tb) - lo)), 1] * 64
                    shift_found = s
                    break                 # one variant runs, the other escapes at once
            else:
                t = threshold(0x2C, s)
                if 0 < t <= 32767:
                    cfg.words = [t - 1, 0] * 40   # first diff is -(t-1): real escapes
                    shift_found = s       # below the budget table value
                    break                 # (mutant keeps the huge signed mag instead)
        if shift_found is None:
            return cfg                     # fall back to the unmodified random case
        cfg.shift = shift_found
    elif claim == "entry_index_init_n":
        # idx init n+1 reads D[2] (the budget slot's zeroed frame) while the real
        # run reads D[0]; give it room to diverge over many iterations
        cfg.n = 1
        cfg.p3 = 0x20
        cfg.cap = 0x200
    return cfg


def describe(cfg):
    head = cfg.words[:6]
    return (f"cap={cfg.cap:#x} p3={cfg.p3} n={cfg.n} shift={cfg.shift:#x} "
            f"words[:{len(head)}]={head}")


def verify(machine, tbl_read, cfg, claim=None):
    model = Model(tbl_read)
    try:
        ret_m = model.run(cfg.cap, cfg.p3, cfg.n, cfg.shift, cfg.words, claim=claim)
    except Exception as err:  # noqa: BLE001 - recognised mutant-model failure, not stock
        raise ModelFailure(f"{type(err).__name__}: {err}") from err
    ret_r, buf = real_run(machine, cfg)
    if _u32(ret_m) != _u32(ret_r):
        raise CaseFailure(f"ret {ret_m:#x} != real {_u32(ret_r):#x}")
    lo = max(len(model.ob), _u32(ret_r))
    if lo > OUT_CAP:
        raise CaseFailure(f"output window exceeded: {lo} > {OUT_CAP:#x}")
    padded = model.ob + bytes(lo - len(model.ob))
    if buf[:lo] != padded[:lo]:
        for i, (a, b) in enumerate(zip(buf[:lo], padded[:lo], strict=False)):
            if a != b:
                raise CaseFailure(f"byte {i} mismatch: real {a:#02x} model {b:#02x}")
        raise CaseFailure(f"buffer length differs: real {len(buf)} model {len(padded)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=32)
    parser.add_argument("--seed", type=int, default=20261211)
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

    def tbl_read(addr):
        return machine.r32(addr)

    made = 0
    while made < args.count:
        cfg = make_case(args.seed + made)
        try:
            verify(machine, tbl_read, cfg)
        except CaseFailure as err:
            raise SystemExit(f"base case failed ({describe(cfg)}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0041da60 quantize_word_stream")

    if args.mutation_check:
        claims = ("header_shift_untouched", "capacity_precheck_ignored",
                  "echo_store_skipped", "abs_trick_omitted", "budget_init_45",
                  "escape_byte_swapped", "midloop_bail_no_plus_two", "entry_index_init_n")
        for claim in claims:
            caught = False
            probe = 0
            while not caught and probe < 400:
                cfg = make_case(args.seed + 9000 + probe)
                cfg = force_probe(tbl_read, cfg, claim, probe)
                try:
                    verify(machine, tbl_read, cfg)          # stock must agree on this fixture
                except CaseFailure as err:
                    raise SystemExit(f"baseline probe failed (seed {args.seed + 9000 + probe}, "
                                     f"claim {claim}): {err}") from None
                try:
                    verify(machine, tbl_read, cfg, claim=claim)
                except (CaseFailure, ModelFailure) as err:
                    if isinstance(err, ModelFailure):
                        print(f"  ({claim} crashed the model: {err}; counts)")
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0041da60.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()