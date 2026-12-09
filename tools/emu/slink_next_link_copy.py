# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0045b9a0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python slink_next_link_copy.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0045b9a0

`FUN_0045b9a0` (`0x45b9a0..0x45b9c3`, 36 bytes, 18 instructions) is a leaf. It takes
`ECX` a pointer to a pair of dwords and one word on the stack, cleaned by its
`ret 4`, and works out the next link of that pair:

    PUSH EBP ; MOV EBP,ESP
    MOV EAX,[ECX + 0x4]              ; the stored next
    TEST EAX,EAX ; JGE 0x0045b9b0    ; signed
    NOT EAX                          ; a negative stored next is the terminator
    POP EBP ; RET 0x4                ; ~it, and the stack word is cleaned
    MOV EDX,[EBP + 0x8]              ; the stack word
    TEST EDX,EDX ; JGE 0x0045b9be    ; signed
    MOV EDX,[ECX]                    ; the pair's own node
    SUB ECX,[EDX + 0x4]              ; ECX - that node's next
    MOV EDX,ECX
    ADD EAX,EDX                      ; the stored next plus the word, or plus that span

So the answer is `~next` when the signed `next` at `ECX + 4` is negative, and
otherwise `next + word`, the word standing for `ECX - [[ECX] + 4]` when it is
itself negative. The instruction stream is the one of `slink_next_link`
(`FUN_004203f0`, source-list.md) with the same jump targets taken relative to its
own start (the two disassemblies, compared 2026-12-05).

There is no callee to hook. What a case shows is `EAX`, the block that holds the
pair and its node with a guard band under it (the function stores nothing),
`ECX`, `EDX`, `EBX`, `ESI`, `EDI`, `EBP`, `ESP` and `EIP == emu.RET_MAGIC`.

The fixed cases put the stored next, the word and the node's next at 0, 1,
0x7fffffff, 0x80000000 and 0xffffffff, so both arms of both tests run with the
sum on both sides of the wrap; the random cases draw the same fields from the same
edges or from anywhere in 32 bits. `--mutation-check` plants one defect at a time
in the model, and `MUTATIONS` lists them.

`d2d` keeps its own list code (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x45B9A0
NODE_AT, PAIR_AT = 0x00, 0x20         # the node whose next is read, then the pair
BLOCK = 0x60                          # the block, its two records and the slack between
GUARD = 0x40                          # bytes under and over the block nothing may touch
SPAN = BLOCK + 2 * GUARD              # the watched range, from BASE - GUARD
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                # RET_MAGIC plus the one stack word
ESP_AFTER_RET = ENTRY_ESP + 8          # the return word popped, then `ret 4`
BASE = emu.HEAP + 0x100                # the block; emu.HEAP is mapped and unused here
GUARDED = emu.HEAP + 0xC0              # where the watched range starts
WORD = 0xFFFFFFFF
CALL_LIMIT = 1000


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def put(data, offset, value):
    """One little-endian dword at offset of an image."""
    data[offset:offset + 4] = struct.pack('<I', value & WORD)


def mask(value):
    return value & WORD


def signed(value):
    return value - 0x100000000 if value >= 0x80000000 else value


def answer(case, mutation=None):
    """(EAX, ECX, EDX) the function leaves: ~next for a negative stored next, else
    the stored next plus the word, that word standing for ECX less the node's next
    when it is negative."""
    (next_word, word, node_next, node_after, _extra, _seed) = case
    if signed(next_word) < 0:
        if mutation == "terminator_not_complemented":
            return next_word, BASE + PAIR_AT, 0
        if mutation == "terminator_off_by_one":
            return mask(-next_word), BASE + PAIR_AT, 0
        if mutation == "terminator_test_inverted":
            return mask(next_word + word), BASE + PAIR_AT, word
        return mask(~next_word), BASE + PAIR_AT, 0
    field = node_after if mutation == "offset_from_wrong_field" else node_next
    span = mask(BASE + PAIR_AT - field)
    if signed(word) < 0:
        if mutation == "offset_sign_ignored":
            span = word
        elif mutation == "offset_sign_test_inverted":
            span = word if signed(word) < 0 else mask(BASE + PAIR_AT - field)
        elif mutation == "offset_from_pair":
            span = mask(BASE + PAIR_AT - next_word)
        elif mutation == "span_reversed":
            span = mask(-(BASE + PAIR_AT - node_next))
    else:
        span = word
    if signed(word) < 0:
        ecx = BASE + PAIR_AT if mutation == "ecx_not_updated" else span
        edx = BASE + NODE_AT if mutation == "edx_not_updated" else span
    else:
        ecx, edx = BASE + PAIR_AT, word
    if mutation == "span_dropped":
        return next_word, ecx, edx
    if mutation == "sum_off_by_one":
        return mask(next_word + span + 1), ecx, edx
    if mutation == "returned_zero":
        return 0, ecx, edx
    return mask(next_word + span), ecx, edx


def block_image(case, mutation=None):
    """The block: the pattern with the node's two dwords and the pair's two, which
    the function only reads."""
    (next_word, _word, node_next, node_after, extra, seed) = case
    data = bytearray(pattern(SPAN, seed & 0x7F))
    put(data, GUARD + NODE_AT + 4, node_next)
    put(data, GUARD + NODE_AT + 8, node_after)
    put(data, GUARD + PAIR_AT, BASE + NODE_AT)
    put(data, GUARD + PAIR_AT + 4, next_word)
    if extra is not None:
        put(data, GUARD + NODE_AT, extra)
    if mutation == "block_written":
        put(data, GUARD + PAIR_AT + 8, 0)
    if mutation == "node_written":
        put(data, GUARD + NODE_AT + 4, 0)
    if mutation == "guard_written":
        put(data, GUARD // 2, 0)
    return bytes(data)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    (eax, ecx, edx) = answer(case, mutation)
    return {"eax": mask(eax), "ecx": mask(ecx), "edx": mask(edx),
            "ebx": 0, "esi": 0, "edi": 0, "ebp": 0,
            "esp": ESP_AFTER_RET + (4 if mutation == "word_not_cleaned" else 0),
            "eip": emu.RET_MAGIC,
            "block": block_image(case, mutation)}


MUTATIONS = ("terminator_not_complemented", "terminator_off_by_one",
             "terminator_test_inverted", "offset_sign_ignored",
             "offset_sign_test_inverted", "offset_from_wrong_field",
             "offset_from_pair", "span_reversed", "span_dropped", "sum_off_by_one",
             "returned_zero", "ecx_not_updated", "edx_not_updated", "block_written", "node_written",
             "guard_written", "word_not_cleaned")
OBSERVABLES = ("eax", "ecx", "edx", "ebx", "esi", "edi", "ebp", "esp", "block")


def describe(key, got, want):
    if key == "block":
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


def run_case(machine, case):
    """Fill the block, call the function, return what it did and left behind."""
    mu = machine.mu
    mu.mem_write(GUARDED, pattern(SPAN, case[5] & 0x7F))
    machine.w32(BASE + NODE_AT + 4, case[2])
    machine.w32(BASE + NODE_AT + 8, case[3])
    machine.w32(BASE + PAIR_AT, BASE + NODE_AT)
    machine.w32(BASE + PAIR_AT + 4, case[0])
    if case[4] is not None:
        machine.w32(BASE + NODE_AT, case[4])
    machine.call(ADDR, case[1], ecx=BASE + PAIR_AT, limit=CALL_LIMIT)
    return {"eax": mu.reg_read(UC_X86_REG_EAX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
            "block": bytes(machine.read(GUARDED, SPAN))}


EDGES = (0, 1, 0x7FFFFFFF, 0x80000000, WORD)


def fixed_cases():
    """The stored next, the word and the node's next at 0, 1, 0x7fffffff,
    0x80000000 and 0xffffffff, so both arms of both tests run: the negative stored
    next (the terminator), the word positive and negative, and the sum on both
    sides of the wrap."""
    return [
        (0x100, 0x200, 0x300, 0x400, None, 1),        # both words positive
        (0x80000000, 0x100, 0x200, 0x300, None, 2),   # the terminator
        (0x40, 0x80000000, 0x10, 0x20, None, 3),      # the span
        (0, 0, 0, 0, None, 4),                        # the smallest of each
        (0x7FFFFFFF, 0x7FFFFFFF, 0x80000000, 1, None, 5),
        (WORD, 1, 0x7FFFFFFF, WORD, None, 6),
        (0x80000000, WORD, 1, 0x80000000, None, 7),
    ]


def pick(rng):
    return rng.choice(EDGES) if rng.randrange(2) else rng.getrandbits(32)


def random_case(rng):
    """Random fields, three quarters of them on the edges the tests turn on."""
    return (pick(rng), pick(rng), pick(rng), pick(rng),
            None if rng.randrange(4) else pick(rng), rng.getrandbits(8))


def check(machine, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = run_case(machine, case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{ADDR:08x} inputs={case[:4]!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{ADDR:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{ADDR:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=400)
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
    machine = emu.Emu(str(exe))
    difference = check(machine, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    ran = max(args.count, len(fixed_cases()))
    print(f"ok: {ran} cases for FUN_{ADDR:08x} slink_next_link_4")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(machine, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{ADDR:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()