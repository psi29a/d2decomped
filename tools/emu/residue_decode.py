# SPDX-License-Identifier: GPL-3.0-or-later
r"""residue_decode against game.exe (FUN_00522ae0).

    cd tools/emu && .venv/bin/python residue_decode.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_00522ae0

FUN_00522ae0 is the residue decode half of the string family documented in
frontier-ring.md (whose row for `residue_chain_encode` FUN_00522650 names this
function as its sole caller) and used by the length-0x1a entries of
length-keyed-entry-build.md and slot-string-pair-check.md, plus guarded_forward
FUN_0051df90 (src-guarded-forward.md). Inputs: ECX a source pointer (null takes
the early-out path), EDX an output word whose high bits receive the decoded
value, and two stack words with `RET 0x8` — a second output pointer for a
packed 32-bit word, and a 10-byte struct (word at +0, dwords at +2 and +6).

Flow, from the disassembly (read 2026-12-18):

- A stack canary guards the frame (XOR against [0x749de0], checked at the tail
  through FUN_00681a48). With ECX zero or the struct argument zero the function
  jumps straight to the epilogue and answers the first stack word itself.
- Otherwise residue_chain_encode writes a 52-byte window into the frame, and a
  loop of 52 scaled_word_sum_walk calls (ECX=4 dword count, EDX=5 scale, two
  identical pointers plus one byte initial carry) consumes those bytes from the
  top down; the helper multiplies each of the four accumulator dwords by 5 in
  turn, adds the running carry, stores the low dword into the second pointer
  array and passes the high dword on as the next carry.
- nibble_round_mix FUN_00522980 runs once over the four accumulator dwords and
  then FUN_005226d0 takes the accumulator address in EDX. The stored outputs
  come from those dwords: *EDX gets (v >> 10) where v is the first dword; the
  packed word is ((v & 0x3ff) << 16) | (second dword >> 16) into the first
  output pointer; and the struct takes the second dword's low word at +0, the
  third at +2 and the fourth at +6. The answer in EAX is that third dword.

Callee cleanup counts re-measured 2026-12-18: residue_chain_encode plain (its
call site pushes nothing), scaled_word_sum_walk RET 0xc over its three words,
nibble_round_mix RET 4 over its one word, FUN_005226d0 takes EDX only. The name
below follows the docs' "residue decode" for this pair with residue_chain_encode.

## Oracle

Every callee is replaced and records its words plus the register inputs; the
chain stand-in writes a scripted 52-byte window (the walk loop therefore runs
over spec bytes from top to bottom), the walk stand-in adds byte times the ECX
value it receives (a stand-in, not the real multiply-with-carry helper), the mix stand-in XORs the four dwords with a scripted mask —
so the stored outputs test the shift-and-pack arithmetic too — and the
FUN_005226d0 stand-in echoes the accumulator word into its third slot, which is
how the real function makes the answer data-dependent. The model predicts that
event list, both output words, the three struct fields, EAX and the frame
pointer before anything runs, and pre-sets the outputs to fill bytes it expects
untouched on the two early-out paths. Six fixed cases cover a full happy path
with a rising byte pattern, a null source, a null struct (both answering the raw
first stack word), an all-zero window that leaves only the mask in the packing,
all-high bytes and a repeating window; random cases re-roll the window bytes
and which argument is null. Nine planted defects - `chain_missing`,
`walk_count_off`, `byte_order_forward`, `early_outs_ignored`,
`packed_word_swapped`, `out1_shift_wrong`, `struct_offsets_drifted`,
`mask_xor_dropped` and `answer_is_acc1` - each diverge on a fixed case (the
self-check proves it) and are caught at the default count and at `--count 1`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX,
                               UC_X86_REG_ESP)

import emu

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x522AE0            # residue_decode: two stack words, RET 0x8
CHAIN = 0x522650           # residue_chain_encode: registers only, plain ret
WALK = 0x5225E0            # scaled_word_sum_walk: three words, ret 0xc
MIX = 0x522980             # nibble_round_mix: one word, ret 4
FINAL = 0x5226D0           # takes the accumulator address in EDX, no words
WINDOW = 52                # chain writes this many bytes, walk reads them once each
FILL = 0x5A                # the pre-set output fill on the early-out paths

# The frame: machine.call writes two stack words and the harness marker below
# its base; EBP sits under that, the accumulator at EBP-0x48 and the chain's
# window one word-block above it at EBP-0x38.
BASE_SP = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_SP = BASE_SP - 12                     # the ESP at FUNC entry
ACC_PTR = ENTRY_SP - 4 - 0x48               # &acc, what every walk pushes twice
CHAIN_DST = ENTRY_SP - 4 - 0x38             # residue_chain_encode's destination

MIX_MASK = 0x12345678        # what the mix stand-in XORs the four dwords with
WALK_SCALE = 4               # the ECX constant of every walk call


class CaseFailure(Exception):
    pass


CLAIMS = ("chain_missing", "walk_count_off", "byte_order_forward",
          "early_outs_ignored", "packed_word_swapped", "out1_shift_wrong",
          "struct_offsets_drifted", "mask_xor_dropped", "answer_is_acc1")

FIXED = [
    ("happy_path_rising",
     dict(src_null=False, struct_null=False,
          window=[(k * 13 + 5) & 0xFF for k in range(WINDOW)]),
     "a rising byte pattern runs the chain, the walk loop and every store"),
    ("null_src_early_out",
     dict(src_null=True, struct_null=False, window=None),
     "a null source answers the raw first stack word and touches nothing"),
    ("null_struct_early_out",
     dict(src_null=False, struct_null=True, window=None),
     "a zero struct argument takes the same early-out path"),
    ("zero_window_mask_only",
     dict(src_null=False, struct_null=False, window=[0] * WINDOW),
     "an all-zero accumulator leaves only the mix mask in every output"),
    ("high_bytes_everywhere",
     dict(src_null=False, struct_null=False, window=[0xFF] * WINDOW),
     "bytes above 0x80 push the packed word's low field and the shift high"),
    ("repeating_window",
     dict(src_null=False, struct_null=False, window=[0xAB, 0xCD, 0x11, 0x7F] * 13),
     "a repeating window exercises the walk order over identical values"),
]


def layout(machine):
    """The source block and the three output slots; returns their addresses."""
    src = machine.alloc(0x40)
    pattern = bytes(((k * 13 + 5) & 0xFF for k in range(0x40)))
    machine.mu.mem_write(src, pattern)
    out1 = machine.alloc(8)        # the word EDX points at
    out2 = machine.alloc(8)        # the packed word (first stack argument)
    struct = machine.alloc(0x10)   # read back through +0, +2 and +6
    for addr in (out1, out2, struct):
        machine.mu.mem_write(addr, bytes([FILL] * 16))
    return src, out1, out2, struct


def window(spec):
    if spec["window"] is None:
        return [(k * 7 + 3) & 0xFF for k in range(WINDOW)]
    return list(spec["window"])


def plan(spec, addrs, claim=None):
    """The event list, the stored words and the answer for one spec."""
    events = []
    src, out1, out2, struct = addrs
    if spec["src_null"] or spec["struct_null"]:
        if claim != "early_outs_ignored":
            # nothing is stored: every slot keeps its fill and the answer is
            # the first stack word, seen as an integer
            return events, (FILL * 0x01010101) & 0xFFFFFFFF, (FILL * 0x01010101) & 0xFFFFFFFF, \
                ((FILL | FILL << 8), (FILL * 0x01010101) & 0xFFFFFFFF,
                 (FILL * 0x01010101) & 0xFFFFFFFF), out2 & 0xFFFFFFFF
        # the mutant runs the full path anyway; it diverges on any null case
    written = window(spec)
    if claim != "chain_missing":
        events.append(("chain", src if not spec["src_null"] else 0, CHAIN_DST))
    acc = 0
    order = list(range(WINDOW - 1, -1, -1))          # the walk reads top-down
    if claim == "byte_order_forward":
        order.reverse()
    count = WINDOW - 1 if claim == "walk_count_off" else WINDOW
    for k in order[:count]:
        byte = written[k]
        events.append(("walk", ACC_PTR, ACC_PTR, byte, WALK_SCALE, 5))
        acc += (byte * WALK_SCALE) & 0xFFFFFFFF
    mask = 0 if claim == "mask_xor_dropped" else MIX_MASK
    v = (acc ^ mask) & 0xFFFFFFFF                    # the first dword after the mix
    events.append(("mix", ACC_PTR))
    events.append(("finalize", ACC_PTR))
    out1_val = v >> (9 if claim == "out1_shift_wrong" else 10)
    if claim == "packed_word_swapped":
        packed = ((MIX_MASK << 16) | (v & 0x3FF)) & 0xFFFFFFFF
    else:
        packed = (((v & 0x3FF) << 16) | (MIX_MASK >> 16)) & 0xFFFFFFFF
    if claim == "struct_offsets_drifted":
        words = (MIX_MASK & 0xFFFF, MIX_MASK, v)     # the third and fourth swap places
    else:
        words = (MIX_MASK & 0xFFFF, v, MIX_MASK)     # +0 word, +2 the echo, +6 acc4
    answer = v if claim != "answer_is_acc1" else MIX_MASK
    return events, out1_val, packed, words, answer


class Recorder:
    def __init__(self, machine):
        self.machine = machine
        self.events = []
        self.chain_bytes = []
        machine.hook(CHAIN, self.on_chain, 0)
        machine.hook(WALK, self.on_walk, 3)
        machine.hook(MIX, self.on_mix, 1)
        machine.hook(FINAL, self.on_final, 0)

    def on_chain(self, e):
        dst = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("chain", e.mu.reg_read(UC_X86_REG_ECX), dst))
        self.machine.mu.mem_write(dst, bytes(self.chain_bytes))
        return 0

    def on_walk(self, e):
        self.events.append(("walk", e.arg(0), e.arg(1), e.arg(2),
                            e.mu.reg_read(UC_X86_REG_ECX), e.mu.reg_read(UC_X86_REG_EDX)))
        scale = e.mu.reg_read(UC_X86_REG_ECX) & 0xFF
        total = (self.machine.r32(e.arg(0)) + (e.arg(2) & 0xFF) * scale) & 0xFFFFFFFF
        self.machine.w32(e.arg(0), total)
        return 0

    def on_mix(self, e):
        self.events.append(("mix", e.arg(0)))
        for offset in range(0, 16, 4):
            value = self.machine.r32(e.arg(0) + offset) ^ MIX_MASK
            self.machine.w32(e.arg(0) + offset, value)
        return 0

    def on_final(self, e):
        # the stand-in echoes the accumulator word into its third slot; this is
        # how the stored outputs stay data-dependent like they are in game.exe
        acc = e.mu.reg_read(UC_X86_REG_EDX)
        self.events.append(("finalize", acc))
        self.machine.w32(acc + 8, self.machine.r32(acc))
        return 0


def random_case(rng):
    src_null = rng.random() < 0.15
    struct_null = not src_null and rng.random() < 0.15
    use_window = rng.random() > 0.3
    win = None
    if use_window:
        win = [rng.choice([0, 1, 0x7F, 0x80, 0xFF, rng.randrange(256)])
               for _ in range(WINDOW)]
    return dict(src_null=src_null, struct_null=struct_null, window=win)


def check(machine, recorder, spec, claim=None):
    src, out1, out2, struct = layout(machine)
    recorder.chain_bytes = window(spec)

    want_events, want_out1, want_packed, want_words, answer = plan(
        spec, (src, out1, out2, struct), claim=claim)

    recorder.events.clear()
    machine.call(FUNC, out2, 0 if spec["struct_null"] else struct,
                 ecx=0 if spec["src_null"] else src, edx=out1,
                 limit=20_000)

    diffs = []
    got = [tuple(event) for event in recorder.events]
    if len(got) != len(want_events):
        diffs.append(f"events: got {len(got)} ({got[:2]}...), model says {len(want_events)}")
    else:
        for index, (g, w) in enumerate(zip(got, want_events)):
            if g != w:
                diffs.append(f"event {index}: got {g}, model says {w}")

    got_out1 = machine.r32(out1)
    if got_out1 != want_out1:
        diffs.append(f"*out1: got {got_out1:#010x}, want {want_out1:#010x}")
    got_packed = machine.r32(out2)
    if got_packed != want_packed:
        diffs.append(f"packed word: got {got_packed:#010x}, want {want_packed:#010x}")
    raw_fields = (machine.r16(struct), machine.r32(struct + 2), machine.r32(struct + 6))
    want_fields = (want_words[0], want_words[1], want_words[2])
    if raw_fields != want_fields:
        diffs.append("struct fields: got " + ", ".join(f"{f:#x}" for f in raw_fields)
                     + ", want " + ", ".join(f"{w:#x}" for w in want_fields))

    got_eax = machine.mu.reg_read(UC_X86_REG_EAX) & 0xFFFFFFFF
    if got_eax != answer:
        diffs.append(f"EAX: got {got_eax:#010x}, model says {answer:#010x}")
    got_esp = machine.mu.reg_read(UC_X86_REG_ESP)
    if got_esp != BASE_SP:
        diffs.append(f"stack pointer after return: got {got_esp:#010x}, want {BASE_SP:#010x}")
    if diffs:
        raise CaseFailure(f"{claim or 'model'}: " + "; ".join(diffs))


def run_case(rig, spec, label, claim=None):
    try:
        check(rig.machine, rig, spec, claim=claim)
    except (CaseFailure, SystemExit) as e:
        return f"case ({label}): {e}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=0x522AE0)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env_var = os.environ.get("D2_GAME_EXE")
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    recorder = Recorder(machine)

    def compare(seed, count, claim=None):
        rng = random.Random(seed)
        for number in range(max(count, len(FIXED))):
            if number < len(FIXED):
                _name, spec, label = FIXED[number]
            else:
                spec = random_case(rng)
                label = (f"random src_null={spec['src_null']} struct_null={spec['struct_null']} "
                         f"window={'set' if spec['window'] else 'default'}")
            failed = run_case(recorder, spec, label, claim=claim)
            if failed:
                return f"case {number}: {failed}"
        return None

    total = max(args.count, len(FIXED))
    difference = compare(args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {total} calls of FUN_{FUNC:08x} residue_decode")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = compare(args.seed, args.count, claim=claim)
            if not caught:
                raise SystemExit(f"FAIL mutation {claim} not caught")
            print(f"caught FUN_{FUNC:08x}.{claim}: {caught[:120]}")
        print("mutants ok")


if __name__ == "__main__":
    main()