# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_004260a0 (parse, modpow and export through two SBig handles) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python sbig_modpow_into_buf.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 004260a0

`FUN_004260a0` (0x4260a0..0x42615b, RET 8 with a pointer in ECX) wires the four traced SBig
cores into one flow:

    h1 = SBigNew(&local_a)                          ; 0x423950 writes its handle into *slot
    SBigFromBinary(h1, arg0, arg1)                  ; 0x423850: parses arg0's bytes (count arg1)
    h2 = SBigNew(&local_b)                          ; a second fresh handle
    FUN_00425330(h2, h1, *(this+4), *this)          ; modpow: out=h2, base=h1, exp=[this+4], mod=*this
    n = SBigToBinaryBuffer(h2, arg0, arg1, &arg1)   ; 0x423b30 exports into the SAME buffer,
                                                    ; storing the written count at &arg1
    if n < arg1 (unsigned): FUN_0041d300(arg0+n, arg1-n)   ; zero-fills the unused tail
    sbig_delete(h2); sbig_delete(h1)                ; 0x424e40, second handle first

The input buffer plays both roles: binary source for h1 and later destination of the export.
bnclient.md describes this same four-core flow for the Warden signature check (base bytes at
arg0, modulus in *this). The cores themselves have their own oracles (source-frontier.md);
this one pins the wiring only — call order, handle identities, the unsigned compare around
the clearing arm, cleanup order and register restoration. `d2d` has no counterpart of it.

The stand-ins decide how much the export writes (a per-case count clamped to nothing more
than what the callee's destination can hold), mirroring the real contract that the caller
reads the count back from the stack slot rather than from EAX. Observables per case: a
normalized call trace with handle identities resolved, the watched buffer image (guards and
neighbouring memory included), final EAX — which is the marker of the second delete, since
nothing reloads EAX after the cleanup calls — and restored EBX/ESI/EDI. Six planted model
bugs are checked: swapped exponent/modulus slots, swapped deletes, a signed clearing
compare, a skipped clearing arm, FromBinary moved before the second SBigNew, and the wrong
pointer used as the exponent.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBP, UC_X86_REG_EBX,
                               UC_X86_REG_EDI, UC_X86_REG_ESI)

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x4260A0
SNEW = 0x423950             # SBigNew(out_slot): writes its allocated handle into *slot
SBF = 0x423850              # SBigFromBinary(obj, buffer, count), RET 0xc
MODPOW = 0x425330           # (out, base, exponent, modulus), RET 0x10
EXPORT = 0x423B30           # SBigToBinaryBuffer(obj, dst, capacity, &capacity), RET 0x10
SBDELETE = 0x424E40         # sbig_delete(ptr), RET 4
CLEAR = 0x41D300            # zero-fill helper (dst, count), RET 8

BLOCK = 0x60                # watched region: the buffer block plus guards on both sides
GUARD = 0x20
BYTE_A, BYTE_B = 0xC3, 0x9E  # bytes the export / clear stand-ins write
CALL_LIMIT = 200000

MOD_VAL = 0xAAAA0001        # *(this):    distinct, unambiguous pointer-like values
EXP_VAL = 0xBBBB0002        # *(this+4)


class CaseFailure(Exception):
    pass


def pattern(size, seed):
    """No zero byte anywhere, so an unexpected stored 0 shows in the image diff."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        # the watched region spans [block-GUARD, block+BLOCK+GUARD); outside it nothing writes
        self.block = self.machine.alloc(BLOCK + 2 * GUARD) + GUARD
        self.this_slot = self.machine.alloc(16)
        self.log = []
        self.handles = []
        for addr, fn, nstack in ((SNEW, self.on_new, 1), (SBF, self.on_from_binary, 3),
                                 (MODPOW, self.on_modpow, 4), (EXPORT, self.on_export, 4),
                                 (SBDELETE, self.on_delete, 1), (CLEAR, self.on_clear, 2)):
            self.machine.hook(addr, fn, nstack)

    # ---- stand-ins: they record arguments and mimic the real side effects ----
    def on_new(self, e):
        slot = e.arg(0)
        self.marker += 1
        e.w32(slot, self.marker)                     # like the real SBigNew
        ebp = e.mu.reg_read(UC_X86_REG_EBP)
        self.handles.append(self.marker)
        self.log.append(("new", slot - ebp))         # signed offset from the frame base
        return self.marker

    def on_from_binary(self, e):
        # the buffer is logged block-relative so it can be compared with the case
        self.log.append(("from_binary", e.arg(0), e.arg(1) - self.block, e.arg(2)))
        return 0

    def on_modpow(self, e):
        self.log.append(("modpow", e.arg(0), e.arg(1), e.arg(2), e.arg(3)))
        return 0

    def on_export(self, e):
        dst, capacity, cap_slot = e.arg(1), e.arg(2), e.arg(3)
        off = dst - self.block                        # the model only exercises in-block offsets
        n = min(self.written, BLOCK - max(0, off)) if 0 <= off < BLOCK + GUARD else 0
        self.write_into(dst, n, BYTE_A)
        e.w32(cap_slot, n)                            # the caller reads this stack slot back
        self.log.append(("export", e.arg(0), dst, capacity))
        return 0

    def on_delete(self, e):
        self.del_seq += 1
        marker = 0x60000000 + self.del_seq           # second delete's marker ends up in EAX
        self.log.append(("delete", e.arg(0)))
        return marker

    def on_clear(self, e):
        self.write_into(e.arg(0), e.arg(1), BYTE_B)
        self.log.append(("clear", e.arg(0), e.arg(1)))
        return 0

    def write_into(self, dst, count, byte):          # only inside the watched region
        if not self.block - GUARD <= dst < self.block + BLOCK + GUARD or count <= 0:
            return
        n = min(count, self.block + BLOCK + GUARD - dst)   # clamped to the watched region
        self.machine.mu.mem_write(dst, bytes([byte]) * n)

    # ---- one scenario ------------------------------------------------------
    def run(self, case):
        block_off, capacity, written, seed, ebx_in = case
        mu = self.machine.mu
        self.log = []
        self.handles = []
        self.marker, self.del_seq = 100, 0
        self.written = written
        mu.mem_write(self.block - GUARD, pattern(BLOCK + 2 * GUARD, seed & 0xFF))
        self.machine.w32(self.this_slot, MOD_VAL)
        self.machine.w32(self.this_slot + 4, EXP_VAL)
        eax = self.machine.call(FUNC, self.block + block_off, capacity,
                                ecx=self.this_slot, limit=CALL_LIMIT,
                                regs={"ebx": ebx_in, "edi": 0x77777777, "esi": 0x66666666})
        return {
            "trace": self.normalized(),
            "image": bytes(mu.mem_read(self.block - GUARD, BLOCK + 2 * GUARD)),
            "eax": eax,
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "esi": mu.reg_read(UC_X86_REG_ESI),
        }

    def normalized(self):
        """The raw log with slot addresses and handles resolved to stable tags."""
        h = dict(zip(self.handles, ("h1", "h2"), strict=False))

        def tag(value):
            return h.get(value, hex(value))

        out = []
        for entry in self.log:
            kind = entry[0]
            if kind == "new":
                out.append(("new", entry[1]))         # signed frame-local offset
            elif kind == "from_binary":
                out.append((kind, tag(entry[1]), entry[2], entry[3]))   # already block-relative
            elif kind == "modpow":
                out.append((kind, tag(entry[1]), tag(entry[2]), entry[3], entry[4]))
            elif kind == "export":
                out.append((kind, tag(entry[1]), entry[2] - self.block, entry[3]))
            elif kind == "clear":
                out.append((kind, entry[1] - self.block, entry[2]))
            else:
                out.append((kind, tag(entry[1])))
        return tuple(out)


def expected(case, mutation=None):
    """What the run should look like, built from the disassembly and the case."""
    block_off, capacity, written, seed, ebx_in = case
    dst = block_off                              # arg0 is passed through unchanged
    n = min(written, BLOCK - max(0, dst))        # what the export stand-in stores in the slot

    trace = [
        ("new", None),                           # frame-local offsets vary with the frame
        ("from_binary", "h1", dst, capacity),          # the same buffer the caller passed
        ("new", None),
        ("modpow", "h2", "h1", EXP_VAL if mutation != "wrong_exp_slot" else MOD_VAL, MOD_VAL),
        ("export", "h2", dst, capacity),
    ]
    clears = n < capacity                        # the function compares the STORED count (JAE)
    if mutation == "clear_signed":
        clears = ((written ^ 0x80000000) - 0x80000000) < ((capacity ^ 0x80000000) - 0x80000000)
    elif mutation == "clear_never":
        clears = False
    if clears:
        trace.append(("clear", dst + n, capacity - n))
    deletes = [("delete", "h2"), ("delete", "h1")]
    if mutation == "delete_order":
        deletes = deletes[::-1]
    trace += deletes
    if mutation == "swap_exp_mod" and len(trace) > 3:
        entry = trace[3]
        trace[3] = (entry[0], entry[1], entry[2], entry[4], entry[3])
    if mutation == "from_binary_first":
        first, second, third = trace[:3]         # new#1, from_binary, new#2 -> reorder
        trace[1:3] = [third, second]

    image = bytearray(pattern(BLOCK + 2 * GUARD, seed & 0xFF))
    if n > 0:
        start = dst + GUARD if dst else GUARD
        for i in range(n):
            image[start + i] = BYTE_A
    if clears:
        for i in range(min(capacity - n, BLOCK + GUARD - (dst + n))):
            image[GUARD + dst + n + i] = BYTE_B

    return {
        "trace": trace,
        "image": bytes(image),
        "eax": 0x60000002,                        # the second delete's marker
        "ebx": ebx_in,                             # all three are pushed/popped by the frame
        "edi": 0x77777777,
        "esi": 0x66666666,
    }


def resolved_trace(want, run):
    """Match a model trace against the real one: 'new' slot offsets are left open."""
    if len(want) != len(run):
        return False
    for w, r in zip(want, run, strict=True):
        if w[0] == "new":
            if r[0] != "new":
                return False
        elif w != r:
            return False
    return True


def check_case(rig, case, mutation=None):
    got = rig.run(case)
    want = expected(case, mutation)
    problems = []
    if not resolved_trace(want["trace"], got["trace"]):
        problems.append(f"trace: {got['trace']}")
    if got["image"] != want["image"]:
        for i in range(len(want["image"])):
            if got["image"][i] != want["image"][i]:
                problems.append(f"image differs at +0x{i:x}: got 0x{got['image'][i]:02x} "
                                f"want 0x{want['image'][i]:02x}")
                break
    for key in ("eax", "ebx", "edi", "esi"):
        if got[key] != want[key]:
            problems.append(f"{key}: {got[key]:#x} != {want[key]:#x}")
    if problems:
        raise CaseFailure(f"case {case!r}: " + "; ".join(problems))


CAPACITIES = (0, 1, 2, 3, 8, BLOCK, BLOCK + GUARD, 0xFFFFFFFF)
WRITTENS = (0, 1, 5, BLOCK - 1, BLOCK, 0x7FFFFFFF, 0x80000000, 0xFFFFFFFF)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261208)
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

    fixed = []
    for cap in (0, BLOCK, 0xFFFFFFFF):            # capacity extremes against every written value
        for written in WRITTENS:
            fixed.append((0, cap, written, len(fixed) & 0xFF, 0x11110000 + len(fixed)))
    for off in range(0, 9):                       # block offsets across the alignments
        fixed.append((off, BLOCK + GUARD, off if off < 3 else BLOCK, 40 + off, 0x22220000 + off))

    rng = random.Random(args.seed)
    made = len(fixed)
    while made < args.count:
        made += 1
        cap = rng.choice(CAPACITIES)
        fixed.append((rng.randrange(0, BLOCK), cap if cap else rng.randrange(0, 64),
                      rng.randrange(0, cap + 2 if cap else 64), rng.randrange(0, 256),
                      rng.getrandbits(32)))

    for case in fixed:
        check_case(rig, case)
    print(f"ok: {len(fixed)} cases for FUN_{FUNC:08x} sbig_modpow_into_buf")

    if args.mutation_check:
        mutants = [
            ("swaps the exponent and modulus slots", "swap_exp_mod", (0, BLOCK, 3, 7, 0x1)),
            ("deletes in construction order", "delete_order", (0, BLOCK, 2, 9, 0x2)),
            ("uses a signed compare for the clearing arm", "clear_signed",
             (0, 0xFFFFFFFF, 0x10, 11, 0x3)),
            ("never runs the clearing arm", "clear_never", (0, BLOCK, 4, 13, 0x4)),
            ("parses before the second SBigNew", "from_binary_first", (0, BLOCK, 1, 15, 0x5)),
            ("passes the modulus as the exponent", "wrong_exp_slot", (0, BLOCK, 6, 17, 0x6)),
        ]
        for name, mutation, case in mutants:
            try:
                check_case(rig, case, mutation)
            except CaseFailure as err:
                print(f"mutant {name}: caught — {err}")
            else:
                raise CaseFailure(f"mutant {name} was not caught on {case!r}")
        print("mutants ok")


if __name__ == "__main__":
    main()