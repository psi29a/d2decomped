# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x425850 SHA-1 block transform of game.exe 1.14d against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python sha1_block.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00425850

`FUN_00425850` (1339 bytes, 0x425850..0x425d8b) is the SHA-1 block
transform. thiscall: ECX the context (five state dwords at +0x0..+0x10),
EDX a pointer to a 64-byte block; a plain RET with no stack argument. The
body carries no call: the schedule, the four round groups and the final
add are inline. The flow:

- W[0..15]: the loop at 0x425863..0x4258ef (EAX 0..0x10, step 4) builds
  16 big-endian words, W[k] = BE(block[4k..4k+3]); the byte loads
  interleave (ESI carries each word's third byte, loaded before the word
  is built) but the semantics is that load.
- W[16..79]: the loop at 0x4258f5..0x42591a walks the array with EDX and
  stores W[i] = ROL1(W[i-3] ^ W[i-8] ^ W[i-14] ^ W[i-16]).
- State load at 0x42591c: ESI = h0, EDX = h1, [EBP-0xc] = h2,
  [EBP-0x4] = h3, [EBP-0x10] = h4.
- 80 rounds in four groups of 20, the group loop counters EAX
  0 -> 0x14 -> 0x28 -> 0x3c -> 0x50 with five unrolled round bodies per
  group; each body reads W[EAX..EAX+4] from the local array at EBP-0x158
  and zeroes the consumed slot (local, unobservable):
  - group 0: f = (b & c) | (~b & d), K = 0x5a827999
  - group 1: f = b ^ c ^ d, K = 0x6ed9eba1
  - group 2: f = Maj(b, c, d), K = 0x8f1bbcdc
  - group 3: f = b ^ c ^ d, K = 0xca62c1d6
  Each round: temp = ROL5(a) + f + e + W[t] + K, then the working values
  rotate a, b, c, d, e = temp, a, ROL30(b), c, d (they live in rotating
  registers, so the f expression reads them in a different order per
  round).
- Final add at 0x425d55..0x425d83: the five final working values are
  added mod 2^32 to the five state words; EAX is reloaded from
  [EBP-0x18], so the context pointer is the return.

Callers: `FUN_00425dd0` (sha1_update) calls it at 0x425e25 and 0x425e46
(XrefsTo, 2026-12-12), once per 64-byte buffer. The four round-step
helpers `FUN_00425730`..`FUN_004257f0` carry the same constants in call
form (source-frontier.md).

Provenance: disassembled 2026-12-12 with Ghidra headless (`Disasm
0x425850 0x425d90`, `XrefsTo 0x425850`). The slices:

    00425850  PUSH EBP
    00425851  MOV EBP,ESP
    00425853  SUB ESP,0x158
    00425859  PUSH EBX
    0042585a  PUSH ESI
    0042585b  PUSH EDI
    0042585c  MOV EDI,ECX
    0042585e  MOV dword ptr [EBP + -0x18],EDI
    00425861  XOR EAX,EAX
    00425863  XOR ECX,ECX
    00425865  MOV CH,byte ptr [EDX]
    00425867  MOVZX ESI,byte ptr [EDX + 0x2]
    0042586b  ADD EAX,0x4
    0042586e  ADD EDX,0x10
    00425871  MOV CL,byte ptr [EDX + -0xf]
    00425874  SHL ECX,0x8
    00425877  OR ECX,ESI
    00425879  MOVZX ESI,byte ptr [EDX + -0xd]
    0042587d  SHL ECX,0x8
    00425880  OR ECX,ESI
    00425882  MOV dword ptr [EBP + EAX*0x4 + 0xfffffe98],ECX
    ...
    00425900  MOV ECX,dword ptr [EDX + 0x2c]
    00425903  XOR ECX,dword ptr [EDX + 0x18]
    00425906  ADD EAX,0x1
    00425909  XOR ECX,dword ptr [EDX + -0x8]
    0042590c  ADD EDX,0x4
    0042590f  XOR ECX,dword ptr [EDX + -0x4]
    00425912  ROL ECX,0x1
    00425914  CMP EAX,0x50
    00425917  MOV dword ptr [EDX + 0x34],ECX
    0042591a  JL 0x00425900
    ...
    00425935  MOV EBX,dword ptr [EBP + -0xc]
    00425938  AND EBX,EDX
    0042593a  MOV EDI,EDX
    0042593c  NOT EDI
    0042593e  AND EDI,dword ptr [EBP + -0x4]
    00425941  MOV ECX,ESI
    00425943  OR EDI,EBX
    00425945  ROL ECX,0x5
    00425948  ADD ECX,EDI
    0042594a  ADD ECX,dword ptr [EBP + EAX*0x4 + 0xfffffea8]
    00425951  MOV EDI,dword ptr [EBP + -0x10]
    00425954  LEA ECX,[EDI + ECX*0x1 + 0x5a827999]
    0042595b  ROL EDX,0x1e
    ...
    00425d55  MOV EAX,dword ptr [EBP + -0x18]
    00425d58  MOV ECX,dword ptr [EAX]
    00425d5a  ADD ECX,ESI
    00425d5c  MOV dword ptr [EAX],ECX
    ...
    00425d87  MOV ESP,EBP
    00425d89  POP EBP
    00425d8a  RET

"""

import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EIP

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x425850
END = 0x425D8B
NAME = "sha1_block"
CALL_LIMIT = 500_000
M32 = 0xFFFFFFFF
SENTINEL = bytes(((i * 131 + 7) & 0xFF) for i in range(0x40))

STOCK = bytes.fromhex(
    "558bec81ec580100005356578bf9897de833c033c98a2a0fb6720283c00483c2"
    "108a4af1c1e1080bce0fb672f3c1e1080bce898c8598feffff33c98a6af40fb6"
    "72f68a4af5c1e1080bce0fb672f7c1e1080bce0fb672fa898c859cfeffff33c9"
    "8a6af88a4af9c1e1080bce0fb672fbc1e1080bce0fb672fe898c85a0feffff33"
    "c98a6afc8a4afdc1e1080bce0fb672ffc1e1080bce83f810898c85a4feffff0f"
    "8c6effffff8d948570feffff8d6424008b4a2c334a1883c001334af883c20433"
    "4afcd1c183f850894a347ce48b47088b4f0c8b378b57048945f48b47108945f0"
    "894dfc33c08b5df423da8bfaf7d7237dfc8bce0bfbc1c10503cf038c85a8feff"
    "ff8b7df08d8c0f9979825ac1c21e8955f88b5df823de8bfef7d7237df48bd10b"
    "fbc1c20503d78b7dfcc78485a8feffff00000000039485acfeffffc1c61e8d94"
    "179979825a8bf98bd923de8955fcc1c205f7d7237df88975ec8b75f40bfb8b5d"
    "fc03d7c78485acfeffff00000000039485b0feffffc1c11e8dbc169979825a89"
    "4df023cb8bf3f7d62375ec8bd70bf18b4df8c1c20503d6c78485b0feffff0000"
    "0000039485b4feffffc1c31e8bf7f7d62375f08d94119979825a895dfc23df0b"
    "f38bcac1c10503ce8b75ecc78485b4feffff00000000038c85b8feffffc78485"
    "b8feffff00000000c1c71e83c00583f8148db40e9979825a897df40f8ce4feff"
    "ff8b5dfc33df33da8bcec1c10503cb038c85a8feffff8b5df0c1c21e8955f88d"
    "8c0ba1ebd96e8bdf335df88bd133dec1c20503d38b5dfcc78485a8feffff0000"
    "0000039485acfeffffc1c61e8975ec8d9413a1ebd96e8955fc8b5dfcc1c2058b"
    "f13375f8c78485acfeffff000000003375ec83c00503d60394859cfeffffc1c1"
    "1e8dbc17a1ebd96e8bf133f33375ec8bd7c1c20503d68b75f8c784859cfeffff"
    "00000000039485a0feffffc1c31e8d9416a1ebd96e894df033cb33cf8bf2c1c6"
    "0503f18b4decc78485a0feffff0000000003b485a4feffffc78485a4feffff00"
    "000000c1c71e83f828895dfc8db431a1ebd96e0f8c08ffffff897df48d642400"
    "8b5df40bfa237dfc23da0bfb03bc85a8feffff8bce037df0c1c105c1c21e8955"
    "f88b5df823de0bd62355f48d8c0fdcbc1b8f0bd3c78485a8feffff0000000003"
    "9485acfeffff8bf90355fcc1c705c1c61e8d943adcbc1b8f8bf90bfe237df88b"
    "d923de0bfbc78485acfeffff0000000003bc85b0feffff8955fc037df4c1c205"
    "c1c11e8bd90b5dfc8975ec23de8bf1894df08b4dfc23f10bde8dbc17dcbc1b8f"
    "c78485b0feffff00000000039c85b4feffff8bd7035df8c1c205c1c11e894dfc"
    "0bcf234df08d9413dcbc1b8f8b5dfc23df0bcbc78485b4feffff00000000038c"
    "85b8feffff8bf2034decc1c605c78485b8feffff00000000c1c71e83c00583f8"
    "3c8db431dcbc1b8f897df40f8ceffeffff8b5dfc33df8b7df433da039c85a8fe"
    "ffff8bce035df0c1c105c1c21e8955f8337df88d8c0bd6c162ca33fec78485a8"
    "feffff0000000003bc85acfeffff8bd1037dfcc1c205c1c61e8975ec8bf13375"
    "f88dbc17d6c162ca3375ecc78485acfeffff0000000003b485b0feffff8bd703"
    "75f4c1c205c1c11e894df033cf334dec8d9c16d6c162ca8b75f0c78485b0feff"
    "ff00000000038c85b4feffff8bd3034df8c1c205c1c71e33f733f3c78485b4fe"
    "ffff0000000003b485b8feffff8d9411d6c162ca0375ec8bcac1c105c1c31ec7"
    "8485b8feffff0000000083c00583f850897dfc8db40ed6c162ca8bfb895df40f"
    "8c0cffffff8b45e88b0803ce89088b480403ca8b55fc8948048b480803cf8948"
    "088b480c03ca8b55f089480c8b48105f03ca5e8948105b8be55dc3"
)
assert len(STOCK) == END - FUNC


def _rol(value, count):
    return ((value << count) | (value >> (32 - count))) & M32


def _schedule(block, mutation):
    """W[0..79]: the big-endian load then the ROL1 expansion."""
    order = "little" if mutation == "schedule_le" else "big"
    words = [int.from_bytes(block[4 * i:4 * i + 4], order) for i in range(16)]
    for i in range(16, 80):
        taps = [words[i - 3], words[i - 8], words[i - 16]]
        if mutation != "schedule_missing_tap":
            taps.append(words[i - 14])
        w = taps[0] ^ taps[1] ^ taps[2]
        for extra in taps[3:]:
            w ^= extra
        words.append(_rol(w, 2 if mutation == "schedule_rol2" else 1))
    return words


def model(case, mutation=None):
    """The 80-round compression the disassembly spells out, with the
    five state words added back; the context pointer is the return."""
    state = case["state"]
    words = _schedule(case["block"], mutation)
    a, b, c, d, e = state
    rounds = 79 if mutation == "round_count_79" else 80
    for t in range(rounds):
        if (t < 19) if mutation == "group_boundary_19" else (t < 20):
            if mutation == "ch_taps_swapped":
                f = (b & d) | ((~b & M32) & c)
            elif mutation == "ch_or_missing":
                f = b & c
            else:
                f = (b & c) | ((~b & M32) & d)
            k = 0x5A827999 - 1 if mutation == "k0_off" else 0x5A827999
        elif t < 40:
            f = (b ^ c) if mutation == "parity_missing_tap" else (b ^ c ^ d)
            k = 0x6ED9EBA1 + 1 if mutation == "k1_off" else 0x6ED9EBA1
        elif t < 60:
            if mutation == "maj_missing_cd":
                f = (b & c) | (b & d)
            else:
                f = (b & c) | (b & d) | (c & d)
            k = 0x8F1BBCDC - 1 if mutation == "k2_off" else 0x8F1BBCDC
        else:
            f = (b ^ c) if mutation == "parity_missing_tap" else (b ^ c ^ d)
            k = 0xCA62C1D6 + 1 if mutation == "k3_off" else 0xCA62C1D6
        if mutation == "w_index_off":
            w = words[t + 1] if t < 79 else words[79]
        else:
            w = words[t]
        shift = 4 if mutation == "rol5_wrong" else 5
        temp = (_rol(a, shift) + f + e + w + k) & M32
        e = d
        d = c
        c = _rol(b, 29 if mutation == "rol30_wrong" else 30)
        b = a
        a = temp
    final = [a, b, c, d, e]
    if mutation == "final_swap":
        final[0], final[1] = final[1], final[0]
    if mutation == "final_skip_h4":
        final[4] = 0
    out = bytearray()
    for i in range(5):
        out += ((state[i] + final[i]) & M32).to_bytes(4, "little")
    out += SENTINEL[0x14:]
    return {"eax_minus_ctx": 0, "ctx": bytes(out)}


MUTATIONS = (
    "rol5_wrong",
    "rol30_wrong",
    "ch_taps_swapped",
    "ch_or_missing",
    "parity_missing_tap",
    "maj_missing_cd",
    "k0_off",
    "k1_off",
    "k2_off",
    "k3_off",
    "schedule_missing_tap",
    "schedule_rol2",
    "schedule_le",
    "w_index_off",
    "round_count_79",
    "group_boundary_19",
    "final_swap",
    "final_skip_h4",
)


class Rig:
    """One emulator: no hook, the function runs on its own bytes; the
    context region (five state words, then a sentinel) and the block are
    set per run."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        if bytes(self.machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} "
                             f"body bytes the oracle rebuilds")

    def run(self, case):
        machine = self.machine
        ctx = machine.alloc(0x40)
        for index, word in enumerate(case["state"]):
            machine.w32(ctx + 4 * index, word)
        for offset in range(0x14, 0x40):
            machine.mu.mem_write(ctx + offset, bytes([SENTINEL[offset]]))
        block = machine.put(case["block"])
        eax = machine.call(FUNC, ecx=ctx, edx=block, limit=CALL_LIMIT)
        return {"eax_minus_ctx": eax - ctx,
                "ctx": bytes(machine.read(ctx, 0x40))}


def fixed_cases():
    """The published SHA-1 of "abc" as one block, the zero and the 0xff
    degenerate shapes, a ramp block and edge-value states."""
    abc = (b"abc" + b"\x80" + b"\x00" * 52 + (24).to_bytes(8, "big"))
    assert len(abc) == 64
    cases = [
        {"state": [0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476,
                   0xC3D2E1F0],
         "block": abc},
        {"state": [0] * 5, "block": bytes(64)},
        {"state": [M32] * 5, "block": b"\xff" * 64},
        {"state": [0x80000000, 0x7FFFFFFF, 1, 0, 0xDEADBEEF],
         "block": bytes((i * 7 + 3) & 0xFF for i in range(64))},
        {"state": [1, M32, 0x80000000, 0x01010101, 0xFEFEFEFE],
         "block": bytes(63) + b"\x01"},
    ]
    # tie the model to the published SHA-1 state of "abc"
    words = [int.from_bytes(model(cases[0])["ctx"][4 * i:4 * i + 4], "little")
             for i in range(5)]
    if words != [0xA9993E36, 0x4706816A, 0xBA3E2571, 0x7850C26C, 0x9CD0D89D]:
        raise SystemExit("model does not match the published SHA-1 of 'abc'")
    return cases


def random_case(rng):
    """A random context state and a random 64-byte block."""
    return {
        "state": [rng.randrange(1 << 32) for _ in range(5)],
        "block": rng.randbytes(64),
    }


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "ctx":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"offset {index}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x}")
        return f"len got={len(got)} want={len(want)}"
    return f"got={got:#x} want={want:#x}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the
    model key by key. Return a message on the first difference, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {options.count} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()