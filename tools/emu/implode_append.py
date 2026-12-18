# SPDX-License-Identifier: GPL-3.0-or-later
r"""implode_append against game.exe (FUN_006b10d0).

    cd tools/emu && .venv/bin/python implode_append.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 006b10d0

FUN_006b10d0 (`0x6b10d0..0x6b115a`, cdecl, three stack words the callers clear
with `ADD ESP, 0xc`) appends n bits of a value to the implode output buffer: the
work record W passed as the first word, the bit count n, and the word v. The
buffer is the 0x802 bytes at W+0x1fca up to W+0x27cc; +4 holds the byte count
and +8 the bit offset inside the current byte. A count above 8 makes one
recursive call with (W, 8, v) — the low byte of v goes out first — then the
body continues with v >> 8 and n - 8 over the state the recursive call left.
The body ORs `(v << ((offset & 0xff) & 0x1f)) & 0xff` into buf[count], stores
the summed offset, and either keeps offset & 7 (advancing the count when it
wrapped to zero) or spills `(v >> (((8 - offset) & 0xff) & 0x1f)) & 0xff` into
the next byte by assignment, advancing the count; the shift count is masked to
31 and the stored byte is truncated to its low eight bits. When the updated count reaches 0x800 the
flush FUN_006b1210 runs on W — a recursive call can flush mid-call, and the
body after it re-reads +8 into EAX (0x6b1101), so EAX comes back as the +8
word standing after any recursion when no later flush ran, and as whatever
the last flush leaves in EAX otherwise. EBX/ESI/EDI/EBP are pushed and
popped, so the caller's values survive.

## Oracle

The nine call sites all sit inside FUN_006b0a10 (implode_main_loop.py runs the
append for real there); this oracle calls the append directly on a planted work
record: buffer filled with a deterministic pattern, +4/+8 set per case, one
call per case. The flush is hooked — it replays the disassembly (BL from
W+0x27ca, count minus 0x800, clear of the 0x802 bytes, the byte put back when
the new count is non-zero) and answers a planted random value; the store at
buf[new count] that game.exe fills with an uninitialised stack byte is planted
with 0xa5 on both sides. The model replays the same instructions over its own
image of the record, recursion included, EAX reload included, and the
comparison covers the whole record region, the four saved registers, EAX and
ESP. Fixed cases cover the byte-full wrap, the spill by assignment, a 16-bit
value across two bytes, a flush from inside a recursive call, the zero-bit
append, the plant store at an exactly-0x800 flush, the dropped high bits above
16, two off-the-invariant bit offsets (9 and 0x41), a planted count past 0x800
whose remainder must be restored, and recursion from an offset above 7.
Thirteen planted defects — `recursion_word_not_shifted`, `spill_uses_or`,
`byte_full_no_advance`, `zero_bits_noop`, `flush_threshold_gt`,
`flush_leftover_not_restored`, `plant_store_skipped`, `shift_no_mod32`,
`spill_shift_mod8`, `bp_store_dropped`, `eax_not_entry_bp`,
`eax_keeps_body_value_on_flush` and `eax_stale_entry_bp` — diverge on a fixed
case, so each is caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import random
import struct
from pathlib import Path

import emu
from unicorn.x86_const import (
    UC_X86_REG_EAX,
    UC_X86_REG_EBP,
    UC_X86_REG_EBX,
    UC_X86_REG_EDX,
    UC_X86_REG_EDI,
    UC_X86_REG_ESI,
    UC_X86_REG_ESP,
)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x6B10D0            # implode_append: cdecl (W, nbits, word), plain RET
FLUSH = 0x6B1210           # the flush helper append calls at count >= 0x800
CNT_OFF = 0x4              # W+4: bytes filled in the output buffer
BP_OFF = 0x8               # W+8: bits already placed inside buf[count]
BUF_OFF = 0x1FCA           # the buffer starts here, inside the record
BUF_SIZE = 0x802           # 0x800 bytes plus the two spill slots
SPILL_TAG = 0x27CA         # W+0x27ca == BUF_OFF + 0x800: the byte after the buffer
FLUSH_AT = 0x800           # the count at which the flush runs (unsigned >=)
PLANT = 0xA5               # both sides plant this over game.exe's stack byte
STATE_SIZE = 0x2900        # the planted record plus slack for the spill reads
CALL_LIMIT = 20_000
D_EBX = 0xB3E8C0DE
D_EDI = 0xD1DA24D0
D_ESI = 0xC1E51DE5
D_EDX = 0x5A5AF00D


def pattern(i):
    """The deterministic fill of the planted buffer region."""
    return (i * 0x2F + 0x11) & 0xFF


class Rig:
    """Runs FUN_006b10d0 on game.exe with the flush hooked."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.events = []
        self.flush_answer = 0

    def install(self):
        m = self.machine

        def flush_hook(e):
            self.events.append(("flush", e.arg(0)))
            w = e.arg(0)
            bl = m.read(w + SPILL_TAG, 1)[0]
            cnt_new = (m.r32(w + CNT_OFF) - FLUSH_AT) & 0xFFFFFFFF
            m.read(w + SPILL_TAG + cnt_new, 1)      # the partial byte; game.exe drops it on the floor too
            m.w32(w + CNT_OFF, cnt_new)
            self.machine.mu.mem_write(w + BUF_OFF, bytes(BUF_SIZE))
            if cnt_new:
                m.mu.mem_write(w + BUF_OFF, bytes((bl,)))
            if m.r32(w + BP_OFF):
                m.mu.mem_write(w + BUF_OFF + cnt_new, bytes((PLANT,)))
            return self.flush_answer

        m.hook(FLUSH, flush_hook, 0)                # plain RET; the caller clears its own push

    def plan(self, case):
        """Plant the record and this case's flush answer; the model reads only these inputs."""
        m = self.machine
        state = m.alloc(STATE_SIZE)
        buf = bytearray(pattern(i) for i in range(BUF_SIZE))
        m.mu.mem_write(state + BUF_OFF, bytes(buf))
        m.w32(state + CNT_OFF, case["cnt"])
        m.w32(state + BP_OFF, case["bp"])
        self.flush_answer = random.Random(case["_rng"]).randrange(0x1000, 0xF0000000)
        case["_state"] = state
        case["_flush_answer"] = self.flush_answer


def model_call(image, case, mutation=None):
    """Replays FUN_006b10d0 over its own image of the record; returns the events."""
    events = []

    def word(off):
        return int.from_bytes(image[off:off + 4], "little")

    st = {"cnt": word(CNT_OFF), "bp": word(BP_OFF)}

    def store(off, value):
        struct.pack_into("<I", image, off, value & 0xFFFFFFFF)

    def flush():
        events.append(("flush", case["_state"]))
        bl = image[SPILL_TAG]
        st["cnt"] = (st["cnt"] - FLUSH_AT) & 0xFFFFFFFF
        new_cnt = st["cnt"]
        _ = image[SPILL_TAG + new_cnt]              # the partial byte read, value unused
        store(CNT_OFF, new_cnt)
        for i in range(BUF_SIZE):
            image[BUF_OFF + i] = 0
        if new_cnt and mutation != "flush_leftover_not_restored":
            image[BUF_OFF] = bl
        if st["bp"] and mutation != "plant_store_skipped":
            image[BUF_OFF + new_cnt] = PLANT

    def append(nbits, word):
        if nbits > 8:
            append(8, word)                         # the inner call's EAX is dropped by the reload below
            if mutation != "recursion_word_not_shifted":
                word >>= 8
            nbits -= 8
        offset = st["bp"]
        eax = offset if mutation != "eax_stale_entry_bp" else case["bp"] & 0xFFFFFFFF
        new = (offset + nbits) & 0xFFFFFFFF
        shift = (offset & 0xFF) if mutation == "shift_no_mod32" else (offset & 0xFF) & 0x1F
        at = BUF_OFF + st["cnt"]
        image[at] = (image[at] | ((word << shift) & 0xFF)) & 0xFF
        store(BP_OFF, new)                          # 0x6b1117 stores the summed word first
        if new <= 8:
            value = new & 7
            if mutation != "bp_store_dropped":
                store(BP_OFF, value)
            st["bp"] = value
            if value == 0 and (new != 8 or mutation != "byte_full_no_advance"):
                st["cnt"] = (st["cnt"] + 1) & 0xFFFFFFFF
                store(CNT_OFF, st["cnt"])
        else:
            idx = st["cnt"]
            st["cnt"] = (idx + 1) & 0xFFFFFFFF
            store(CNT_OFF, st["cnt"])
            cl2 = (8 - (offset & 0xFF)) & 0xFF
            spill_shift = (cl2 & 7) if mutation == "spill_shift_mod8" else cl2 & 0x1F
            high = (word >> spill_shift) & 0xFF
            at = BUF_OFF + idx + 1
            image[at] = (image[at] | high if mutation == "spill_uses_or" else high) & 0xFF
            if mutation != "bp_store_dropped":
                store(BP_OFF, new & 7)
            st["bp"] = new & 7
        flush_at = FLUSH_AT if mutation != "flush_threshold_gt" else FLUSH_AT + 1
        if st["cnt"] >= flush_at:
            flush()
            if mutation != "eax_keeps_body_value_on_flush":
                eax = case["_flush_answer"]
        elif mutation == "eax_not_entry_bp":
            eax = 0
        return eax

    if case["nbits"] or mutation != "zero_bits_noop":
        return events, append(case["nbits"], case["word"])
    return events, st["bp"] & 0xFFFFFFFF


def fixed_cases():
    return [
        # the byte fills: new offset 8 wraps it and advances the count
        {"cnt": 0x100, "bp": 3, "nbits": 5, "word": 0x1F},
        # one bit past the byte: the spill goes into buf[count+1] by assignment
        {"cnt": 0x200, "bp": 5, "nbits": 9, "word": 0x5A},
        # a 16-bit value: the recursive low byte, then the rest over the updated state
        {"cnt": 0x50, "bp": 2, "nbits": 16, "word": 0xABCD},
        # the flush with one byte left: the partial byte is put back at buf[0]
        {"cnt": 0x7FF, "bp": 7, "nbits": 9, "word": 0x81},
        # a zero-bit append still ORs its word and walks the count over when aligned
        {"cnt": 0x30, "bp": 0, "nbits": 0, "word": 0xE7},
        # the flush at exactly 0x800 with a bit offset left: the plant store lands on buf[0]
        {"cnt": 0x7FF, "bp": 4, "nbits": 5, "word": 0x39},
        # two crossings in one call: flush inside, then the tail of the value over the reset state
        {"cnt": 0x7FF, "bp": 6, "nbits": 14, "word": 0xC3B4},
        # above 16 bits only the low two bytes go out; one recursive call is all there is
        {"cnt": 0x40, "bp": 1, "nbits": 24, "word": 0xDEADBEEF},
        # an offset outside the invariant: the shift masks to 5 bits, the spill shift to 31
        {"cnt": 0x30, "bp": 9, "nbits": 3, "word": 0x80000001},
        # offset 0x41 pins the mod-32 shift; EAX must come back as the raw 0x41
        {"cnt": 0x44, "bp": 0x41, "nbits": 2, "word": 0x7F},
        # the recursive half flushes mid-call over the reset state; EAX carries the offset word it left
        {"cnt": 0x7FF, "bp": 7, "nbits": 16, "word": 0x4321},
        # recursion from an offset above 7: EAX comes back as the +8 word after the inner call
        {"cnt": 0x120, "bp": 9, "nbits": 16, "word": 0x1F3D},
        # a planted count past 0x800: the flush leaves a one-hundred-byte-something remainder to restore
        {"cnt": 0x900, "bp": 7, "nbits": 2, "word": 0x3C},
    ]


def random_case(rng):
    style = rng.random()
    if style < 0.25:
        cnt = rng.randrange(FLUSH_AT - 5, FLUSH_AT + 4)   # around the flush boundary
    elif style < 0.35:
        cnt = rng.randrange(0x8FF)                        # already at or past the threshold
    else:
        cnt = rng.randrange(BUF_SIZE)                     # anywhere under the buffer
    bp = rng.choice([9, 0x25, 0x41]) if rng.random() < 0.1 else rng.randrange(8)
    nbits = rng.randrange(13) if rng.random() < 0.85 else rng.randrange(8, 26)
    word = rng.choice([rng.getrandbits(32), rng.getrandbits(9), rng.randrange(0x10000)]) \
        if rng.random() < 0.9 else rng.choice([0, 1, 0xFF, 0x1FF])
    return {"cnt": cnt, "bp": bp, "nbits": nbits, "word": word}


MUTATIONS = [
    "recursion_word_not_shifted",     # the tail of an n>8 value keeps the low byte's place
    "spill_uses_or",                  # the spill byte ORs into what was there instead of replacing it
    "byte_full_no_advance",           # a wrap to offset 0 does not advance the count
    "zero_bits_noop",                 # a zero-bit append skips its store and its count walk
    "flush_threshold_gt",             # the flush waits for a count past 0x800
    "flush_leftover_not_restored",    # the partial byte is not put back after a non-zero remainder
    "plant_store_skipped",            # the stack-byte store at buf[new count] never happens
    "shift_no_mod32",                 # the first shift takes the raw offset instead of its low 5 bits
    "spill_shift_mod8",               # the spill shift masks to 3 bits instead of 5
    "bp_store_dropped",               # the final +8 store keeps the summed word unmasked
    "eax_not_entry_bp",               # EAX comes back as 0 on the no-flush paths
    "eax_keeps_body_value_on_flush",  # a flush does not change what EAX carries out
    "eax_stale_entry_bp",             # EAX keeps the entry +8 word instead of the post-recursion one
]


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and random cases on game.exe; returns the first difference or None."""
    rng = random.Random(seed)
    for number in range(max(count, len(FIXED))):
        case = FIXED[number] if number < len(FIXED) else random_case(rng)
        case["_rng"] = rng.randrange(1 << 30)
        rig.plan(case)                    # plant first: the model reads only planted inputs and constants
        full = bytearray(STATE_SIZE)
        full[BUF_OFF:BUF_OFF + BUF_SIZE] = bytes(pattern(i) for i in range(BUF_SIZE))
        struct.pack_into("<I", full, CNT_OFF, case["cnt"])
        struct.pack_into("<I", full, BP_OFF, case["bp"])
        want_events, want_eax = model_call(full, dict(case), mutation)
        result = run(rig, case)
        if result["events"] != want_events:
            return f"case {number}: events {result['events']!r}, expected {want_events!r}"
        for name, sentinel in (("ebx", D_EBX), ("edi", D_EDI), ("esi", D_ESI), ("ebp", 0)):
            if result[name] != sentinel:
                return f"case {number}: {name.upper()} came back {result[name]:#x}, expected {sentinel:#x}"
        if result["eax"] != want_eax:
            return f"case {number}: EAX {result['eax']:#x}, expected {want_eax:#x}"
        if result["esp"] != emu.STACK + emu.STACK_SIZE - 0x1000 - 12:
            return f"case {number}: ESP {result['esp']:#x}"
        got = rig.machine.read(case["_state"], STATE_SIZE)
        if got != bytes(full):
            for index, (a, b) in enumerate(zip(got, full, strict=True)):
                if a != b:
                    return f"case {number}: record byte {index:#x} is {a:#x}, expected {b:#x}"
    return None


FIXED = fixed_cases()


def run(rig, case):
    """Call the append once and read the post-call facts; EIP must be back at RET_MAGIC."""
    m = rig.machine
    rig.events.clear()
    m.call(FUNC, case["_state"], case["nbits"], case["word"], limit=CALL_LIMIT,
           regs={"ebx": D_EBX, "esi": D_ESI, "edi": D_EDI, "edx": D_EDX})
    if m.mu.reg_read(emu.UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise SystemExit(f"FUN_{FUNC:08x} did not return within the budget")
    return {
        "events": list(rig.events),
        "eax": m.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF,
        "ebx": m.mu.reg_read(UC_X86_REG_EBX) & 0xFFFFFFFF,
        "ebp": m.mu.reg_read(UC_X86_REG_EBP) & 0xFFFFFFFF,
        "edx": m.mu.reg_read(UC_X86_REG_EDX) & 0xFFFFFFFF,
        "esi": m.mu.reg_read(UC_X86_REG_ESI) & 0xFFFFFFFF,
        "edi": m.mu.reg_read(UC_X86_REG_EDI) & 0xFFFFFFFF,
        "esp": m.mu.reg_read(UC_X86_REG_ESP) & 0xFFFFFFFF,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be at least 1; the fixed cases run regardless")
    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")
    rig = Rig(str(exe))
    rig.install()
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {max(args.count, len(FIXED))} calls of FUN_{FUNC:08x}")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = compare(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()