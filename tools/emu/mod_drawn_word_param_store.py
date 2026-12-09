# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065fbf0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mod_drawn_word_param_store.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065fbf0

`FUN_0065fbf0` (`0x65fbf0..0x65fc3c`, `DumpBytes 0x65fbf0 0x65fc40 0x10`,
2026-12-09):

    0065fbf0  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0065fbf3  PUSH EBX                           ; 53
    0065fbf4  PUSH ESI                           ; 56
    0065fbf5  MOV ESI,[EBP+0xc]                  ; 8b 75 0c   arg1
    0065fbf8  TEST ESI,ESI                       ; 85 f6
    0065fbfa  MOV EBX,EDX                        ; 8b da     the incoming EDX
    0065fbfc  JNZ 0x0065fc06                     ; 75 08
    0065fbfe  POP ESI; XOR EAX,EAX               ; 5e 33 c0
    0065fc01  POP EBX; POP EBP; RET 0x24         ; 5b 5d c2 24 00   a null arg1 answers 0
    0065fc06  MOV EAX,[ESI+0xc]                  ; 8b 46 0c
    0065fc09  MOV EDX,[ESI+0x8]                  ; 8b 56 08
    0065fc0c  PUSH EDI                           ; 57
    0065fc0d  MOV EDI,[EBP+0x8]                  ; 8b 7d 08   arg0
    0065fc10  PUSH EAX                           ; 50         the word at arg1 + 0xc
    0065fc11  MOV ECX,EDI                        ; 8b cf
    0065fc13  CALL 0x0065e9e0                    ; e8 c8 ed ff ff   the draw, RET 0x4
    0065fc18  MOV ECX,[EBP+0x20]                 ; 8b 4d 20   arg6
    0065fc1b  MOVZX EDX,word [ESI+0x4]           ; 0f b7 56 04  the word at arg1 + 4
    0065fc1f  PUSH ECX                           ; 51
    0065fc20  MOV ECX,[EBP+0x10]                 ; 8b 4d 10   arg2
    0065fc23  PUSH EAX                           ; 50         the draw
    0065fc24  MOV EAX,[EBP+0x14]                 ; 8b 45 14   arg3
    0065fc27  PUSH EDX                           ; 52
    0065fc28  MOV EDX,[EBP+0x24]                 ; 8b 55 24   arg7
    0065fc2b  PUSH EAX                           ; 50
    0065fc2c  PUSH ECX                           ; 51
    0065fc2d  PUSH ESI                           ; 56
    0065fc2e  PUSH EBX                           ; 53
    0065fc2f  MOV ECX,EDI                        ; 8b cf
    0065fc31  CALL 0x0065ea50                    ; e8 1a ee ff ff   the stat store, RET 0x1c
    0065fc36  POP EDI; POP ESI; POP EBX          ; 5f 5e 5b
    0065fc39  POP EBP; RET 0x24                  ; 5d c2 24 00

Nine stack words and `RET 0x24`. A null `arg1` answers 0. Otherwise the draw of
`FUN_0065e9e0` runs on `arg0` with the dword at `[arg1+0x8]` in `EDX` and the
dword at `[arg1+0xc]` as its one stack word, and its answer takes the value slot
of the stat store of drops.md: seven words `(the incoming EDX, arg1, arg2, arg3,
the word at arg1 + 4, the draw, arg6)` with `arg0` in `ECX` and `arg7` in `EDX`,
that word carried zero-extended from its low half. `ESI` keeps `arg1` and `EDI`
keeps `arg0` across the store, and the tail answers whatever the store answered.

Slot 22 of the func table at `0x7462f8` (xref `0x746350`, drops.md). It carries
the shape of `FUN_0065fb50` with the store's fifth word read out of the `arg1`
block instead of out of the stack, and `FUN_0065fba0` sign-extends its own.

The two callees are hooked, so the oracle checks this function's own control
flow and argument shuffle and leaves their bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of each call made with the registers and the stack words it carried, the
0x30 bytes the frame leaves under the entry ESP — the return word the store
`CALL` pushed at index 0x00, the seven words it carried above it, the saved
`EDI` at 0x20, `ESI` at 0x24, `EBX` at 0x28 and `EBP` at 0x2c — the 40 bytes at
and above the entry ESP (`RET_MAGIC` and the nine stack words, which nothing
writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the `RET 0x24`
leaves and `EIP == emu.RET_MAGIC`.
The rig writes the `arg1` block at `HOLDER` from the case seed: the word at
`+4` alternates between a low half below and above 0x8000, so a dropped
zero-extension and a read of the high half both differ, and the two dwords the
draw reads differ from each other and from that word. The fixed cases take a
null `arg1`, the store arm, a zero draw and a zero store answer and wide
dwords, so a dropped word and a wrong answer all differ.
`--mutation-check` plants one defect at a time in the model: the guard
(`null_arg1_still_draws`), the words of the draw (`draw_word_is_at8`,
`draw_ecx_is_incoming`, `draw_edx_is_incoming`, `draw_eax_is_not_the_word`), the
words of the store (`store_p0_is_arg0`, `store_p1_is_arg2`, `store_p3_is_arg4`,
`store_p4_is_arg4`, `store_p4_is_not_zero_extended`,
`store_p4_is_the_high_word`, `store_p4_is_the_atc_word`, `store_p5_is_at8`,
`store_p6_is_arg5`, `store_ecx_is_incoming`, `store_edx_is_arg4`), the answer
and the registers (`answer_is_zero`, `answer_is_arg0`, `answer_is_the_draw`,
`esi_not_kept`, `edi_not_kept`, `esp_off_by_four`) and the frame words
(`pushes_omit_return_word`, `saved_edi_word_missing`, `saved_esi_word_missing`,
`saved_ebx_word_missing`, `saved_ebp_word_missing`).

`d2d` has no counterpart of this handler (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_EAX, UC_X86_REG_EBX, UC_X86_REG_EBP,
                               UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EDI,
                               UC_X86_REG_ESI, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65FBF0
NAME = "mod_drawn_word_param_store"
DRAW_CALL = 0x65E9E0                   # the draw, RET 0x4, one word
STORE_CALL = 0x65EA50                  # the stat store of drops.md, RET 0x1c, seven words
STOCK = ((FUNC, "558bec53568b750c85f68bda7508", "head"),
         (FUNC + 0x0E, "5e33c05b5dc22400", "null tail"),
         (FUNC + 0x16, "8b460c8b5608", "the two loads"),
         (FUNC + 0x1C, "578b7d08", "the edi push and load"),
         (FUNC + 0x20, "508bcfe8c8edffff", "the draw call"),
         (FUNC + 0x28, "8b4d20", "arg6"),
         (FUNC + 0x2B, "0fb75604", "the zero-extended word at arg1 + 4"),
         (FUNC + 0x2F, "518b4d10", "the arg6 push and arg2"),
         (FUNC + 0x33, "508b4514", "the draw push and arg3"),
         (FUNC + 0x37, "528b5524", "the word push and arg7"),
         (FUNC + 0x3B, "50515653", "the rest of the pushes"),
         (FUNC + 0x3F, "8bcfe81aeeffff", "the store call"),
         (FUNC + 0x46, "5f5e5b5dc22400", "store tail"))
ARGC = 9
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x30                          # the store return word up to the saved EBP
I_SAVED_EDI = 0x20
I_SAVED_ESI = 0x24
I_SAVED_EBX = 0x28
I_SAVED_EBP = 0x2C
RET_STORE = FUNC + 0x46                # the word the stat store call pushes
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)    # emu.call pushes RET_MAGIC and the nine words
ESP_AFTER_RET = SP_INIT                 # RET 0x24 pops the return word and the nine words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
HOLDER = 0x21000000                    # the arg1 block, fixed inside the mapped heap
AT4 = 0x99AABBCC                       # the seed of the dword the rig writes at arg1 + 4
AT8 = 0x11223344                       # the seed of the dword it writes at arg1 + 8
ATC = 0x55667788                       # the seed of the dword it writes at arg1 + 0xc


def block_word(seed):
    """The dword the rig writes at arg1 + 4: its low half falls below 0x8000 on
    an odd seed and above it on an even one, and its halves differ."""
    return (AT4 + seed * 0x8001) & M32


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(arg0 .. arg8, the draw's answer, the store's answer, seed): a null arg1,
    the store arm on both halves of the seed parity that moves the block word at
    `arg1 + 4` across 0x8000, a zero draw with a zero store answer and wide
    dwords. Enumerated before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            (0x11111111, HOLDER, 0x22222222, 0x33333333, 4, 5, 0x44444444,
             0x55555555, 0x66666666, 0x77777777, 0x88888888, 1),
            (0x99999999, HOLDER, 0, 0xAAAAAAAA, 0x8001FFFF, 0, 0xCCCCCC,
             0xDDDDDDDD, 0, 0, 0, 2),
            (M32, HOLDER, M32, M32, 1, 2, 3, M32, 0, 0x80000000, 1, 3),
            (0, HOLDER, 7, 8, 9, 10, 11, 12, 13, 0, 0x7FFFFFFF, 4))


def random_case(rng):
    """Nine words from the small domain or from anywhere in the dword range, an
    arg1 that is the holder block or null and the two answers from the small
    domain once in three."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (word(), HOLDER if rng.randrange(6) else 0, word(), word(),
            (word() & 0xFFFF) | (rng.getrandbits(16) << 16), word(), word(),
            word(), word(), word(), word(), rng.getrandbits(8))




def sign_word(value):
    """The low word of a dword, sign-extended: what a MOVSX would leave."""
    low = value & 0xFFFF
    return (low - 0x10000) & M32 if low & 0x8000 else low


def run_of(case, mutation=None):
    """(the arm the case takes, the calls it makes, the words the store leaves in
    the frame, ECX / EDX / EAX at the exit), read off the null test."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, draw, store, seed) = case
    incoming = incoming_of(seed)
    if arg1 == 0 and mutation != "null_arg1_still_draws":
        return ("null", (), (), incoming["ecx"], incoming["edx"], 0)
    at8 = (AT8 + seed) & M32
    atc = (ATC + seed) & M32
    word = at8 if mutation == "draw_word_is_at8" else atc
    draw_ecx = incoming["ecx"] if mutation == "draw_ecx_is_incoming" else arg0
    draw_edx = incoming["edx"] if mutation == "draw_edx_is_incoming" else at8
    draw_eax = incoming["eax"] if mutation == "draw_eax_is_not_the_word" else atc
    calls = (("draw", draw_ecx, draw_edx, draw_eax, word),)
    p0 = arg0 if mutation == "store_p0_is_arg0" else incoming["edx"]
    p1 = arg2 if mutation == "store_p1_is_arg2" else arg1
    p3 = arg4 if mutation == "store_p3_is_arg4" else arg3
    rec = block_word(seed)
    if mutation == "store_p4_is_arg4":
        p4 = arg4
    elif mutation == "store_p4_is_not_zero_extended":
        p4 = sign_word(rec & 0xFFFF)
    elif mutation == "store_p4_is_the_high_word":
        p4 = (rec >> 16) & 0xFFFF
    elif mutation == "store_p4_is_the_atc_word":
        p4 = (ATC + seed) & M32
    else:
        p4 = rec & 0xFFFF
    p5 = at8 if mutation == "store_p5_is_at8" else draw
    p6 = arg5 if mutation == "store_p6_is_arg5" else arg6
    store_ecx = incoming["ecx"] if mutation == "store_ecx_is_incoming" else arg0
    store_edx = arg4 if mutation == "store_edx_is_arg4" else arg7
    words = (p0, p1, arg2, p3, p4, p5, p6)
    calls += (("store", store_ecx, store_edx, arg3) + words,)
    return ("store", calls, (RET_STORE,) + words, store_ecx, store_edx, store)


def frame_image(seed, incoming, pushed, saved_edi=True, saved_esi=True,
                saved_ebx=True, saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the return word
    the store `CALL` pushed, the seven words it carried above it, and above them
    the saved `EDI`, `ESI`, `EBX` and `EBP`."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    if saved_ebx:
        data[I_SAVED_EBX:I_SAVED_EBX + 4] = dword(incoming["ebx"])
    if saved_esi:
        data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    if saved_edi:
        data[I_SAVED_EDI:I_SAVED_EDI + 4] = dword(incoming["edi"])
    for index, word in enumerate(pushed or ()):
        data[4 * index:4 * index + 4] = dword(word)
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, draw, store, seed) = case
    incoming = incoming_of(seed)
    arm, calls, pushed, ecx, edx, eax = run_of(case, mutation)
    if mutation == "pushes_omit_return_word" and pushed:
        pushed = pushed[1:]
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_is_arg0":
        eax = arg0
    elif mutation == "answer_is_the_draw":
        eax = draw
    null_arm = arm == "null"
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, pushed,
                            saved_edi=not null_arm and mutation != "saved_edi_word_missing",
                            saved_esi=mutation != "saved_esi_word_missing",
                            saved_ebx=mutation != "saved_ebx_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing"),
        "above": above_image((arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8)),
        "eax": eax & M32,
        "ebx": incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": 0x2C0E10 if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("null_arg1_still_draws", "draw_word_is_at8", "draw_ecx_is_incoming",
             "draw_edx_is_incoming", "draw_eax_is_not_the_word",
             "store_p0_is_arg0", "store_p1_is_arg2", "store_p3_is_arg4",
             "store_p4_is_arg4", "store_p4_is_not_zero_extended",
             "store_p4_is_the_high_word", "store_p4_is_the_atc_word",
             "store_p5_is_at8", "store_p6_is_arg5",
             "store_ecx_is_incoming", "store_edx_is_arg4",
             "answer_is_zero", "answer_is_arg0", "answer_is_the_draw", "esi_not_kept",
             "edi_not_kept", "esp_off_by_four", "pushes_omit_return_word",
             "saved_edi_word_missing", "saved_esi_word_missing",
             "saved_ebx_word_missing", "saved_ebp_word_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return (f"call {i}: got={left!r} want={right!r} "
                        f"(count {len(got)}/{len(want)})")
        return f"count got={len(got)} want={len(want)}"
    if key in ("frame", "above"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe))
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[11]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the two callees hooked; each case refills the arg1 block
    and the stack region under the frame."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        self.seen = ()
        self.draw = 0
        self.store = 0
        machine.hook(DRAW_CALL, self.on_draw, 1)
        machine.hook(STORE_CALL, self.on_store, 7)

    def on_draw(self, machine):
        """Record the registers and the one word the draw call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(1))
        self.seen += (("draw", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX))
                      + words,)
        return self.draw

    def on_store(self, machine):
        """Record the registers and the seven words the stat store carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(7))
        self.seen += (("store", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX))
                      + words,)
        return self.store

    def run(self, case):
        """(arg0 .. arg8, the draw's answer, the store's answer, seed): call the
        function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, draw, store,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.draw = draw
        self.store = store
        if arg1:
            mu.mem_write(HOLDER + 4, dword(block_word(seed)))
            mu.mem_write(HOLDER + 8, dword((AT8 + seed) & M32))
            mu.mem_write(HOLDER + 0xC, dword((ATC + seed) & M32))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(WINDOW, (seed + 1) & 0x7F))
        incoming = incoming_of(seed)
        machine.call(FUNC, arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8,
                     regs={name: incoming[name] for name in ("eax", "ebx", "ecx",
                                                              "edx", "esi", "edi",
                                                              "ebp")},
                     limit=CALL_LIMIT)
        result = {"calls": self.seen,
                  "frame": bytes(mu.mem_read(ENTRY_ESP - WINDOW, WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, 4 * (1 + ARGC))),
                  "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP)}
        result.update(dict((name, mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=300)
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
    fixed = len(fixed_cases())
    difference = check(exe, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()