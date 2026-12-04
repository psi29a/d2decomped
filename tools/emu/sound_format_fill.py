# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00516720 (sound_format_fill) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python sound_format_fill.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 00516720

FUN_00516720 is a fastcall filler of a 20-byte sound-format blob. ECX points at
the blob, EDX carries the value; it writes (in disassembly order): the dword at
+0x00, the dword at +0x0c and the word at +0x10 zeroed, then word[+0x00] = 1,
word[+0x02] = DX (little-endian), dword[+0x04] = 0x5622 (22050, D2's sound sample rate), and
with t = (EDX << 1): word[+0x0c] = t's low 16 bits, then — after MOVZX EAX,AX
zero-extends those same 16 bits into EAX — dword[+0x08] = ((t & 0xFFFF)) *
0x5622. word[+0x0e] = 0x10. The two bytes at
+0x12..+0x13 are never written. Plain `ret`; EAX holds the product ((t & 0xFFFF)) *
0x5622 at the return.

Callers (measured 2026-12-04): FUN_005140d0 at 0x51430a, the DirectSound init
that gates on DAT_0x881770 and fixes EDX to 1; FUN_005153c0 at 0x5153df, which
passes EDX in {1, 2} depending on bit 0 of its argument.

The oracle fills a guarded buffer with a known pattern, calls the function for
each value and requires every byte of the window to match an independent model
built from EDX alone — the tail bytes at +0x12..+0x13 must still show the
pattern, and both guard regions must be untouched. `--mutation-check` plants
one defect at a time in the model and requires it to be caught.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
ADDR = 0x516720
SAMPLE_RATE = 0x5622          # 22050 Hz, D2's sound sample rate

GUARD = 16                    # guard bytes on each side of the blob
BLOB_SIZE = 0x14              # the function writes up to +0x13 inclusive


def model_blob(edx, mutation):
    """The 20-byte window after the call, built from EDX alone."""
    t = (edx << 1) & 0xFFFFFFFF
    masked = (t & 0xFFFF) if mutation != "widen_before_imul" else t     # bug: multiplies unmasked
    product = (masked * SAMPLE_RATE) & 0xFFFFFFFF
    word_c = t if mutation != "word_c_byte_mask" else t & 0xFF     # bug: one byte of the word
    rate = (SAMPLE_RATE - 1) if mutation == "sample_rate_off_one" else SAMPLE_RATE
    out = (1).to_bytes(2, "little")
    out += (edx & 0xFFFF).to_bytes(2, "little")                     # DX: low byte first, then high
    out += rate.to_bytes(4, "little")
    out += product.to_bytes(4, "little")
    out += (word_c & 0xFFFF).to_bytes(2, "little")
    out += (0x11 if mutation == "word_e_wrong" else 0x10).to_bytes(2, "little")
    out += (0).to_bytes(2, "little")
    return bytes(out)


MODEL_BLOB_SIZE = 0x12        # the function writes through +0x11; +0x12..+0x13 keep the pattern


def expected_window(pattern, edx, mutation):
    """Guard + model blob + pattern tail + guard; tail_written also fills +0x12..+0x13."""
    blob = bytearray(model_blob(edx, mutation))
    if mutation == "tail_written":                                 # bug: writes +0x12..+0x13
        blob += bytes((edx & 0xFF, (edx >> 8) & 0xFF))
    return pattern[:GUARD] + bytes(blob) + pattern[GUARD + MODEL_BLOB_SIZE:]


def expected_return(edx, mutation):
    if mutation == "returns_tag_word":                              # bug: EAX ends as 1
        return 1
    return (((edx << 1) & 0xFFFF) * SAMPLE_RATE) & 0xFFFFFFFF


def fixed_values():
    """Byte-domain boundaries plus values that expose the mask-then-multiply order."""
    return [0, 1, 2, 127, 128, 254, 255, 256, 511, 0x7FFFFFFF, 0xFFFFFFFE, 0xFFFFFFFF]


def random_values(rng):
    values = [rng.randrange(256) for _ in range(4)]                 # around the byte boundaries
    values += [rng.randrange(0, 1 << 32) for _ in range(4)]         # any dword, incl. huge t
    return values


def run_case(machine, buffer, pattern, edx):
    """Call with ECX at buffer; return (whole window bytes, EAX)."""
    machine.mu.mem_write(buffer, pattern)
    eax = machine.call(ADDR, ecx=buffer + GUARD, edx=edx & 0xFFFFFFFF, limit=10_000)
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise AssertionError("did not return (EIP)")
    got = machine.read(buffer, GUARD + BLOB_SIZE + GUARD)
    return got, eax


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rng = random.Random(args.seed)
    window_size = GUARD + BLOB_SIZE + GUARD
    pattern = bytes((i * 7 + 5) & 0xFF for i in range(window_size))
    buffer = machine.alloc(window_size)
    values = fixed_values() + random_values(rng)
    while len(values) < args.count:
        values.append(rng.randrange(0, 1 << 32))

    def compare(edx, mutation):
        got_window, eax = run_case(machine, buffer, pattern, edx & 0xFFFFFFFF)
        want = expected_window(pattern, edx & 0xFFFFFFFF, mutation)
        want_ret = expected_return(edx & 0xFFFFFFFF, mutation)
        for index in range(len(want)):
            if got_window[index] != want[index]:
                where = "guard" if index < GUARD or index >= GUARD + BLOB_SIZE else f"blob+0x{index - GUARD:02x}"
                return (f"edx=0x{edx & 0xFFFFFFFF:08x} {where}: got=0x{got_window[index]:02x} "
                        f"want=0x{want[index]:02x}")
        if eax != want_ret:
            return f"edx=0x{edx & 0xFFFFFFFF:08x} eax: got=0x{eax:08x} want=0x{want_ret:08x}"
        return None

    failures = 0
    for edx in values[:args.count]:
        message = compare(edx, None)
        if message is not None:
            print(f"FAIL {message}")
            failures += 1
    if failures:
        raise SystemExit(f"{failures} cases failed")
    print(f"ok: {min(args.count, len(values))} cases of FUN_00516720 (sound_format_fill)")

    if args.mutation_check:
        for mutation in ("widen_before_imul", "word_c_byte_mask", "sample_rate_off_one",
                         "tail_written", "returns_tag_word"):
            caught = None
            for edx in values[:args.count]:
                message = compare(edx, mutation)
                if message is not None:
                    caught = message
                    break
            if caught is None:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught {mutation}: {caught}")


if __name__ == "__main__":
    main()