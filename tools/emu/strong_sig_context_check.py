# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0041d6d0 (strong_sig_context_check) of game.exe 1.14d against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python strong_sig_context_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0041d6d0

FUN_0041d6d0 (0x41d6d0..0x41d7c4, ECX = an SSignature context S built by
FUN_0041d3b0/FUN_0041d420 — storm-file.md places it in the archive strong-signature
check; EDX and one stack word passed through; RET 4).

The body, seen in the disassembly of 0x41d6d0..0x41d7c4 (Disasm + decompile on
2026-12-14), with N = S[0] and S+0x18 the sha1 state object the builder initialized:

    1. gates, both tests before any call: [S+8] == [S+0xc] and *S[4] == 0x5349474e
       (the NGIS id). Either failing skips to step 6 with a zero answer.
    2. an N-byte buffer A is alloca'd through the probe at 0x6869d0 and filled with
       0xbb by FUN_0041d2c0 (RET 0xc); the code itself then writes 0x0b at A+N-1.
    3. the hash step 0x425f00 runs on S+0x18 with A as its stack word (RET 0x4); it
       pads the state, appends 8 bytes of count and writes five big-endian words to
       A+1..A+20. The oracle records this call without emulating it, so buffer A
       keeps step 2's pattern in the model.
    4. a second N-byte buffer B is alloca'd; FUN_0041d2a0 (RET 0xc) copies N bytes
       from S[4]+4 into it.
    5. sbig_pair_ctor builds two big integers in stack slots [EBP-0x10]/-0xc;
       FUN_00426070 (RET 0x10) parses the binary bigints with (EDX, N) and
       (stack word, S[1]); FUN_004260a0 (RET 8) runs one modpow over that pair with
       B and N; sbig_pair_dtor releases them.
    6. mem_compare (FUN_0041d200, RET 0xc) runs for real — it is a pure loop:
       dwords first then bytes, returning -1/0/+1. The answer r becomes the return
       value through NEG/SBB/ADD: 1 when r == 0, else 0.
    7. whatever ran or not, S[4] and S are released in that order with FUN_00412650
       (RET 0x10): the buffer with the .\\SOURCE\\SSignature.cpp tag and line 0xd0
       (208), then the context with "delete" and -1.

N = 0 stays out of the cases: at that size the marker write lands at A-1, one byte
of a slot the body is about to push an argument into, so its recorded arg does not
survive; every case below uses N >= 1 where the marker sits inside buffer A.

The oracle builds a synthetic S, a sig block and two payload buffers and runs
game.exe's own code with the callees hooked as recorders; the probe hook moves ESP
the way _alloca_probe does so A and B land in disjoint stack regions. The fill and
copy hooks move bytes themselves, deterministically. Observables: the ordered event
list, the returned flag and the two release records; a mutant plants one wrong rule
in the model and must disagree on a case. Checked directly by this script with
--mutation-check.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

import emu

FUNC = 0x41D6D0
NAME = "strong_sig_context_check"
PROBE = 0x6869D0          # _alloca probe: moves ESP, plain RET
FILL = 0x41D2C0           # fill(dst, size, byte); RET 0xc
HASH = 0x425F00           # sha1_final-ish hash step on S+0x18; RET 0x4
COPY = 0x41D2A0           # storm_mem_copy_memcpy(dst, src, size); RET 0xc
CTOR = 0x41D4D0           # sbig_pair_ctor; plain RET
PARSER = 0x426070         # sbig_from_binary_pair; RET 0x10
MODPOW = 0x4260A0         # sbig_modpow_into_buf; RET 8
DTOR = 0x41D530           # sbig_pair_dtor; plain RET
COMPARE = 0x41D200        # mem_compare, runs for real (pure code)
FREE = 0x412650           # SMemFree(ptr, tag string, line, flags); RET 0x10

NGIS = 0x5349474E         # the MPQ_STRONG_SIGNATURE_ID at S[4] (names.tsv 0047f950)
TAG_CTX = 0x6CF388        # ".\\SOURCE\\SSignature.cpp" (the decompile of this body)
TAG_FREE = 0x6CC824       # "delete"
TAG_CTX_STR = ".\\SOURCE\\SSignature.cpp"
TAG_FREE_STR = "delete"
FILL_BYTE = 0xBB
MARKER = 0x0B


def pattern(n, fill_byte=FILL_BYTE):
    """The bytes buffer A holds for a run that reaches the compare."""
    a = bytearray(bytes([fill_byte]) * n)
    if n >= 1:
        a[n - 1] = MARKER                  # written by the body itself at A+N-1
    return bytes(a)


def plan(case, mutation=None):
    """The events and final flag the real function should produce for this spec.

    Labels stand for addresses: "S"/"sig_blk"/"sig_pay" are the context and its sig
    block (the copy reads at +4), "A"/"B" the two stack buffers, "pair" the slot
    pair, "d"/"w" the register-EDX and stack-word payloads, "hctx" S+0x18. Stack
    sizes are ints; pointer arguments carry their label.
    """
    gates_ok = case["len_a"] == case["len_b"] and case["magic_ok"]
    if mutation == "size_gate_ignored":
        gates_ok = case["magic_ok"]                      # only the NGIS test is honored
    elif mutation == "magic_gate_ignored":
        gates_ok = case["len_a"] == case["len_b"]        # only the length pair is honored
    if not gates_ok:
        events = [("free", "sig_blk", TAG_CTX_STR, 208, 0), ("free", "S", TAG_FREE_STR, -1, 0)]
        ret = 0                                        # the failure path answers zero after its releases
    else:
        n = case["n"]
        fill_byte = MARKER if mutation == "fill_value_swapped" else FILL_BYTE
        copy_src = "sig_blk" if mutation == "copy_src_unoffset" else "sig_pay"
        copy_size = case["s1"] if mutation == "copy_size_from_s1" else n
        b = bytes(case["payload"][:copy_size])
        # buffer A keeps step 2's pattern (the hash hook writes nothing); the game's
        # mem_compare answers 0 only when B equals those same bytes over N.
        ret = 1 if b == pattern(n, fill_byte) and mutation != "ret_on_mismatch" else 0
        events = [("probe", n), ("fill", "A", n, fill_byte), ("hash", "hctx", "A"),
                  ("probe", n), ("copy", "B", copy_src, copy_size),
                  ("ctor", "pair"),
                  ("parse", "d", case["s1"] if mutation == "parse_counts_swapped" else n, "w",
                   n if mutation == "parse_counts_swapped" else case["s1"]),
                  ("modpow", "pair", "B", n)]
        if mutation != "dtor_missing":
            events.append(("dtor", "pair"))
        free = [("free", "sig_blk", TAG_CTX_STR, 208, 0), ("free", "S", TAG_FREE_STR, -1, 0)]
        if mutation == "free_order_swapped":
            free.reverse()
        events += free
    return {"ret": ret, "events": events}


def fixed_cases():
    """Specs; each also drives at least one mutant to disagree."""
    return [
        # a full body whose sig block spells A's pattern: the compare answers 0, ret 1.
        {"n": 32, "len_a": 64, "len_b": 64, "magic_ok": True, "s1": 16,
         "payload": pattern(32)},
        # a sig block that differs in one byte: ret 0 with the full event list.
        {"n": 32, "len_a": 64, "len_b": 64, "magic_ok": True, "s1": 16,
         "payload": pattern(32)[:31] + b"\x0c"},
        # a mismatched length pair: the gates hold it shut, only the releases run.
        {"n": 0, "len_a": 8, "len_b": 9, "magic_ok": True, "s1": 0, "payload": b""},
        # a wrong NGIS id at S[4]: same short path.
        {"n": 24, "len_a": 32, "len_b": 32, "magic_ok": False, "s1": 8,
         "payload": pattern(24)},
        # N = 1: the smallest buffer that keeps the marker inside A.
        {"n": 1, "len_a": 8, "len_b": 8, "magic_ok": True, "s1": 0, "payload": pattern(1)},
        # N = 24 with s1 = 8: parse counts distinct from the copy size.
        {"n": 24, "len_a": 32, "len_b": 32, "magic_ok": True, "s1": 8,
         "payload": pattern(24)},
    ]


def random_case(rng):
    n = 1 + rng.randrange(40)
    s1 = rng.randrange(0, 65)
    # half the time spell A's pattern so some cases reach ret 1.
    if rng.random() < 0.5:
        payload = bytearray(pattern(n))
        if n and rng.random() < 0.4:
            payload[rng.randrange(len(payload))] ^= 0xFF
        payload = bytes(payload)
    else:
        payload = bytes(rng.randrange(256) for _ in range(max(n, s1)))
    return {"n": n, "len_a": rng.randrange(0, 97), "len_b": rng.randrange(0, 97),
            "magic_ok": rng.random() < 0.85, "s1": s1, "payload": payload}


MUTATIONS = ("size_gate_ignored", "magic_gate_ignored", "fill_value_swapped", "copy_src_unoffset",
             "copy_size_from_s1", "parse_counts_swapped", "dtor_missing", "ret_on_mismatch",
             "free_order_swapped")


class Rig:
    """One emulator; each case builds S, the sig block and the payload buffers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.addr2lbl = {}
        self.events = []
        self._buf_n = 0
        for addr, fn, nstack in ((PROBE, self._probe, 0), (FILL, self._fill, 3),
                                  (HASH, self._hash, 1), (COPY, self._copy, 3),
                                  (CTOR, self._ctor, 0), (PARSER, self._parse, 4),
                                  (MODPOW, self._modpow, 2), (DTOR, self._dtor, 0),
                                  (FREE, self._free, 4)):
            self.machine.hook(addr, fn, nstack)

    def _label(self, value):
        return self.addr2lbl.get(value & 0xFFFFFFFF) or hex(value & 0xFFFFFFFF)

    def _probe(self, e):
        # stand in for _alloca_probe: reserve a private block below the caller's ESP.
        # The stub lands control back at x+4 with that copy on top, so MOV EDI/EBX,ESP
        # right after the call picks up exactly x+4 — the buffer base, where every
        # later push sits below and never overlaps it (each probe reserves one block,
        # so A and B stay disjoint).
        n = e.mu.reg_read(emu.UC_X86_REG_EAX) & 0xFFFFFFFF
        sp0 = e.mu.reg_read(emu.UC_X86_REG_ESP)
        ret_word = e.r32(sp0)
        x = sp0 - 96
        e.mu.mem_write(x, struct.pack("<I", ret_word))
        e.mu.reg_write(emu.UC_X86_REG_ESP, x)
        label = "A" if self._buf_n == 0 else "B"
        self.addr2lbl[x + 4] = label
        self._buf_n += 1
        self.events.append(("probe", n))
        return 0

    def _ctor(self, e):
        ecx = e.mu.reg_read(emu.UC_X86_REG_ECX) & 0xFFFFFFFF
        if ecx not in self.addr2lbl:          # the slot pair lives in the caller's frame
            self.addr2lbl[ecx] = "pair"
        self.events.append(("ctor", self._label(ecx)))
        return ecx

    def _fill(self, e):
        dst = e.arg(0) & 0xFFFFFFFF
        size = e.arg(1) & 0xFFFFFFFF
        byte = e.arg(2) & 0xFF
        label = self._label(dst)
        if size:
            e.mu.mem_write(dst, bytes([byte]) * min(size, 0x10000))
        self.events.append(("fill", label, size, byte))
        return 0

    def _hash(self, e):
        # recorded without emulating the digest write; the docstring states that.
        self.events.append(("hash", self._label(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                            self._label(e.arg(0))))
        return 0

    def _copy(self, e):
        dst = e.arg(0) & 0xFFFFFFFF
        src = e.arg(1) & 0xFFFFFFFF
        size = e.arg(2) & 0xFFFFFFFF
        self.events.append(("copy", self._label(dst), self._label(src), size))
        if size:
            data = bytes(e.mu.mem_read(src, min(size, 0x10000)))
            e.mu.mem_write(dst, data[:size])
        return 0

    def _parse(self, e):
        # args on the stack are (EDX payload, N, stack word, S[1]); this is sbig_from_binary_pair.
        self.events.append(("parse", self._label(e.arg(0)), e.arg(1), self._label(e.arg(2)), e.arg(3)))
        return 0

    def _modpow(self, e):
        self.events.append(("modpow", self._label(e.mu.reg_read(emu.UC_X86_REG_ECX)),
                            self._label(e.arg(0)), e.arg(1)))
        return 0

    def _dtor(self, e):
        self.events.append(("dtor", self._label(e.mu.reg_read(emu.UC_X86_REG_ECX))))
        return 0

    def _free(self, e):
        ptr = e.arg(0) & 0xFFFFFFFF
        tagaddr = e.arg(1) & 0xFFFFFFFF
        tag = self.machine.cstr(tagaddr) if 0x400000 <= tagaddr < 0x80000000 else ""
        line = e.arg(2) - 0x100000000 if e.arg(2) >= 0x80000000 else e.arg(2)   # the "delete" free carries -1
        self.events.append(("free", self._label(ptr), tag, line, e.arg(3)))
        return ptr

    def run(self, case):
        m = self.machine
        self.events = []
        self.addr2lbl = {}
        self._buf_n = 0

        s = m.alloc(0x78)                          # the builder's object size (strong_sig_context_build doc)
        blk = m.alloc(4 + max(case["n"], 1) + 64)  # NGIS id then the payload at +4
        d = m.put(b"d" * 16)
        w = m.put(b"w" * 64)
        for label, addr in (("S", s), ("sig_blk", blk), ("sig_pay", blk + 4), ("d", d), ("w", w)):
            self.addr2lbl[addr] = label

        m.w32(s, case["n"])                         # S[0]..S[4]
        m.w32(s + 4, case["s1"])
        m.w32(s + 8, case["len_a"])
        m.w32(s + 0xC, case["len_b"])
        m.w32(s + 0x10, blk)
        self.addr2lbl[s + 0x18] = "hctx"

        m.w32(blk, NGIS if case["magic_ok"] else 0xDEADBEEF)
        payload = case["payload"][:case["n"]]      # the copy reads exactly N bytes from +4
        if payload:
            m.mu.mem_write(blk + 4, payload)

        ret = m.call(FUNC, w & 0xFFFFFFFF, ecx=s, edx=d, limit=2_000_000) & 0xFFFFFFFF
        return {"ret": ret, "events": list(self.events)}


def check(exe, seed, count, mutation=None):
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        expected = plan(case, mutation)
        if got["ret"] != expected["ret"]:
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} ret: got={got['ret']!r} want={expected['ret']!r}"
        g, w = got["events"], expected["events"]
        if len(g) != len(w):
            return f"case {number} FUN_{FUNC:08x} inputs={case!r} events length: got={len(g)} want={len(w)}"
        for index in range(len(w)):
            if g[index] != w[index]:
                return f"case {number} FUN_{FUNC:08x} inputs={case!r} event {index}: got={g[index]!r} want={w[index]!r}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=2)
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