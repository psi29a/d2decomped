# SPDX-License-Identifier: GPL-3.0-or-later
r"""FUN_00425dd0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python sha1_update.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425dd0

`FUN_00425dd0` (`sha1_update`, 0x425dd0..0x425e72, 0xa5 bytes, RET 0x8 —
two stack words: the source buffer in `[EBP+8]`, the byte count in
`[EBP+0xc]`; the context arrives in **ECX**, `MOV EDI,ECX` at entry):

    MOV EBX,[EBP+8] ; MOV EDI,ECX ; ECX = [EBP+0xc]
    ESI = [EDI]                          ; the context's first dword
    EAX = count ; EDX = 8 ; MUL EDX      ; EAX:EDX = count * 8
    ESI = (ESI >> 3) & 0x3f              ; the six bits at bit offset 3
    [EDI] += EAX ; [EDI+4] += EDX        ; the 64-bit bit count grows by count * 8
    TEST ESI,ESI ; JZ 0x425e36           ; no partial bits: straight to the chunks
    ECX += ESI ; EBX -= ESI              ; the count and the source shift by the partial
    CMP ECX,0x40 ; JC 0x425e5b           ; partial + count < 64: just buffer
  0x425e10: copy loop, buf[ESI] = src2[ESI] for ESI in [partial, 0x40)
    CALL 0x425850 (ECX = rec+8, EDX = rec+0x1c)   ; the block function on the filled buffer
    count -= 0x40 ; src += 0x40 ; partial = 0     ; (EBX keeps the -partial bias)
  0x425e36: CMP ECX,0x40 ; JC tail
    chunks = count >> 6 ; repeat chunks times:
    CALL 0x425850 (ECX = rec+8, EDX = src)        ; each 64-byte block straight from src
    count -= 0x40 ; src += 0x40
  tail (0x425e5b): copy loop, buf[ESI] = src[ESI] for ESI in [partial, count)
    POP EDI/ESI/EBX/EBP ; RET 0x8

So the context is a SHA-1 updater state: a 64-bit bit count at +0, the
five state dwords at +8 (the block function's ECX), and a 64-byte buffer
at +0x1c. The six bits at bit offset 3 of the old count say how many
bytes of the buffer are already staged; the new bytes fill it to 64, run
the block function on it (from the buffer the first time, straight from
the source afterwards), and stage whatever is left. The answer is the
block function's return value when it ran at least once, else the low
dword of count * 8 (what MUL leaves in EAX).

Callers (XrefsTo, 2026-12-16): 0x41d447/0x41d458/0x41d492 in
FUN_0041d420, 0x425f7f/0x425f8c in sha1_final, 0x41d390 in
sha1_buffer_hash, 0x47f9b2/0x47f9bf/0x47f9fc in d2d_warden_digest,
0x51dca6 in FUN_0051dc80.

Oracle: hook the block function at 0x425850 (bare RET, the arguments in
ECX/EDX), dirty-fill a 0x60-byte context, run FUN_00425dd0 over a
patterned source buffer, then compare the returned EAX, the block trace,
the bit count, the untouched state dwords and the 64 buffer bytes against
a model built from the inputs alone. Twelve planted model faults must
each be caught.
"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

FUNC = 0x425DD0
BLOCK = 0x425850               # the SHA-1 block function: ECX = rec+8, EDX = the block
STUB_ANSWER = 0x77             # what the block stand-in answers
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK = 0xFFFFFFFF
MASK64 = (1 << 64) - 1
LIMIT = 200_000
REC_SIZE = 0x60
FILL = 0xEE


def src_bytes(n):
    """The patterned source both the rig and the model use."""
    return bytes((k * 11 + 5) & 0xFF for k in range(n))


def model(case, world, mutation=None):
    """What the disassembly says the case produces: (eax, calls, q, state,
    staging). case = (q, count); world = {"rec": context pointer}."""
    q, count = case
    rec = world["rec"]
    data = src_bytes(count)
    total = (q + count * 8) & MASK64
    if mutation == "bits_not_added":
        total = q
    elif mutation == "carry_ignored":
        total = (q & 0xFFFFFFFF00000000) | ((q + count * 8) & 0xFFFFFFFF)
    f = ((q & 0xFFFFFFFF) >> 3) & 0x3F
    if mutation == "field_from_new_qword":
        f = ((total & 0xFFFFFFFF) >> 3) & 0x3F
    calls = []
    staging = bytearray([FILL]) * 64
    i = 0                       # how far into the source the walk has come
    left = count                # bytes not yet consumed
    if f and f + count >= 0x40:
        need = 0x40 - f
        for k in range(need):
            off = k if mutation == "fill_offset_wrong" else f + k
            staging[off] = data[k]
        if mutation != "first_block_skipped":
            calls.append(("block", rec + 8, rec + 0x1C))
        i = 0x40 if mutation == "first_block_span_wrong" else need
        left = count - need
    elif f:
        for k in range(count):
            off = k if mutation == "tail_start_wrong" else f + k
            staging[off] = data[k]
        left = 0
    while left >= 0x40:
        chunks = left >> 6
        if mutation == "chunks_off_by_one":
            chunks += 1
        for j in range(chunks):
            p = world["src"] + i + j * 0x40
            if mutation == "chunk_ptr_stale":
                p = world["src"] + i
            calls.append(("block", rec + 8, p))
        left -= chunks * 0x40
        i += chunks * 0x40
    def take(j):                    # a planted fault may walk past the source
        if j < len(data):
            return data[j]
        return data[j % len(data)] if data else 0

    for k in range(left):
        if mutation == "tail_skipped":
            break
        j = k if mutation == "tail_src_stale" else i + k
        staging[k] = take(j)
    if mutation == "eax_claim":
        eax = (count * 8) & MASK
    else:
        eax = STUB_ANSWER if calls else (count * 8) & MASK
    return (eax, calls, (total & 0xFFFFFFFF, total >> 32),
            bytes([FILL]) * 20, bytes(staging))


MUTATIONS = (
    "bits_not_added",
    "carry_ignored",
    "field_from_new_qword",
    "first_block_skipped",
    "fill_offset_wrong",
    "tail_start_wrong",
    "chunks_off_by_one",
    "chunk_ptr_stale",
    "first_block_span_wrong",
    "tail_skipped",
    "tail_src_stale",
    "eax_claim",
)


def fixed_cases():
    """The twelve hand-picked cases: the empty and partial updates, the
    buffer filled exactly, one and three chunk runs, the partial bits that
    wrap the buffer, a source that spans a wrap of the 64-bit count, and a
    count whose high bits leave the six-bit field untouched."""
    return [
        (0x0, 0),
        (0x0, 63),
        (0x0, 64),
        (0x1234567800000000, 200),
        (0x28, 10),
        (0x28, 59),
        (0x08, 200),
        (0x1F8, 1),
        (0xFFFFFFFFFFFFFFF0, 4),
        (0x1F8, 65),
        (0x40, 136),
        (0x00FFF008, 100),
    ]


def random_case(rng):
    q = rng.choice([rng.randint(0, 0x3F8), rng.randint(0, MASK),
                    rng.randint(0, MASK64)])
    count = rng.choice([0, rng.randint(0, 0x40), rng.randint(0, 0x140),
                        rng.randint(0, 6)])
    return (q, count)


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                    # what the ok line reports
    for number, case in enumerate(cases):
        got = rig.run(case)
        keys = ("eax", "calls", "q", "state", "staging")
        want = dict(zip(keys, model(case, rig.world, mutation)))
        for key in keys:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"got={got[key]!r} want={want[key]!r}")
    return None


class Rig:
    """Dirty-fill a SHA-1 context, write the patterned source, hook the
    block function and call FUN_00425dd0 with the source and the count as
    its two stack words and the context in ECX."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.machine.hook(BLOCK, self.on_block, 0)
        self.calls = []
        self.world = {}

    def on_block(self, e):
        self.calls.append(("block", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return STUB_ANSWER

    def run(self, case):
        m = self.machine
        self.calls = []
        q, count = case
        rec = m.alloc(REC_SIZE, zero=False)
        m.mu.mem_write(rec, bytes([FILL]) * REC_SIZE)
        m.w32(rec, q & 0xFFFFFFFF)
        m.w32(rec + 4, (q >> 32) & 0xFFFFFFFF)
        src = m.alloc(count + 0x40, zero=False)
        m.mu.mem_write(src, src_bytes(count))
        self.world = {"rec": rec, "src": src}
        answer = m.call(FUNC, src, count, ecx=rec, limit=LIMIT) & MASK
        return {"eax": answer, "calls": list(self.calls),
                "q": (m.r32(rec), m.r32(rec + 4)),
                "state": m.read(rec + 8, 20),
                "staging": m.read(rec + 0x1C, 64)}


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} sha1_update")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()