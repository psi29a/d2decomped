# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065fa40 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mod_param_damage_stat.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065fa40

`FUN_0065fa40` (`0x65fa40..0x65fade`, 159 bytes, `DumpBytes 0x65f9d0 0x65fbd0 0x10`,
2026-12-09):

    0065fa40  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0065fa43  SUB ESP,0x8                        ; 83 ec 08   two locals
    0065fa46  PUSH EDI                           ; 57
    0065fa47  MOV EDI,[EBP+0xc]                  ; 8b 7d 0c   arg1, the mod block
    0065fa4a  TEST EDI,EDI                       ; 85 ff
    0065fa4c  MOV [EBP-0x4],EDX                  ; 89 55 fc  keep the incoming EDX
    0065fa4f  MOV [EBP-0x8],ECX                  ; 89 4d f8  keep the incoming ECX
    0065fa52  JNZ 0x0065fa5d                     ; 75 09
    0065fa54  XOR EAX,EAX; POP EDI; MOV ESP,EBP; POP EBP; RET 0x24
                                                 ;             a null arg1 answers 0
    0065fa5d  PUSH EBX; MOV EBX,[EBP+0x8]        ; 53 8b 5d 08   arg0
    0065fa61  PUSH ESI                           ; 56
    0065fa62  MOV ESI,[EDI+0x4]                  ; 8b 77 04   the param
    0065fa65  TEST ESI,ESI                       ; 85 f6
    0065fa67  JNZ 0x0065fa89                     ; 75 20      a param of its own is used
    0065fa69  MOV EAX,[EDI+0xc]                  ; 8b 47 0c
    0065fa6c  MOV EDX,[EDI+0x8]                  ; 8b 57 08
    0065fa6f  PUSH EAX                           ; 50
    0065fa70  MOV ECX,EBX                        ; 8b cb      arg0
    0065fa72  CALL 0x0065e9e0                    ; e8 69 ef ff ff   the value draw, RET 0x4
    0065fa77  MOV ESI,EAX                        ; 8b f0
    0065fa79  TEST ESI,ESI                       ; 85 f6
    0065fa7b  JNZ 0x0065fa86                     ; 75 09
    0065fa7d  POP ESI; POP EBX; POP EDI; MOV ESP,EBP; POP EBP; RET 0x24
                                                 ;             a draw of 0 answers 0
    0065fa86  MOV EDX,[EBP-0x4]                  ; 8b 55 fc  the incoming EDX back
    0065fa89  MOV EAX,[EBP+0x14]                 ; 8b 45 14   arg3, the stat
    0065fa8c  CMP AX,0x16                        ; 66 3d 16 00   the low word only
    0065fa8f  JNZ 0x0065fabc                     ; 75 2a
    0065fa92  MOV ECX,[EBP+0x28]                 ; 8b 4d 28   arg8
    0065fa95  MOV EAX,[EBP+0x24]                 ; 8b 45 24   arg7
    0065fa98  PUSH ECX                           ; 51         arg8
    0065fa99  MOV ECX,[EBP+0x20]                 ; 8b 4d 20   arg6
    0065fa9c  PUSH EAX                           ; 50         arg7
    0065fa9d  MOV EAX,[EBP+0x10]                 ; 8b 45 10   arg2
    0065faa0  PUSH ECX                           ; 51         arg6
    0065faa1  MOV ECX,[EBP-0x8]                  ; 8b 4d f8  the incoming ECX
    0065faa4  PUSH ESI                           ; 56         the value
    0065faa5  PUSH 0x0; PUSH 0x16                ; 6a 00 6a 16
    0065faa9  PUSH EAX                           ; 50         arg2
    0065faaa  PUSH EDI                           ; 57         arg1
    0065faab  PUSH EBX                           ; 53         arg0
    0065faac  CALL 0x0065ee80                    ; e8 cf f3 ff ff   the max damage setter, RET 0x24
    0065fab1  MOV EAX,ESI; POP ESI; POP EBX; POP EDI; MOV ESP,EBP; POP EBP; RET 0x24
    0065fabc  MOV ECX,[EBP+0x20]; PUSH ECX       ; 8b 4d 20 51   arg6
    0065fac0  PUSH ESI; PUSH 0x0; PUSH EAX       ; 56 6a 00 50   the value, 0 and the stat
    0065fac4  MOV EAX,[EBP+0x10]                 ; 8b 45 10   arg2
    0065fac7  PUSH EAX                           ; 50
    0065fac8  PUSH EDI                           ; 57         arg1
    0065fac9  PUSH EDX                           ; 52         the incoming EDX
    0065faca  MOV EDX,[EBP+0x24]                 ; 8b 55 24   arg7, loaded after the pushes
    0065facd  MOV ECX,EBX                        ; 8b cb      arg0
    0065facf  CALL 0x0065ea50                    ; e8 7c ef ff ff   the stat store, RET 0x1c
    0065fad4  MOV EAX,ESI; POP ESI; POP EBX; POP EDI; MOV ESP,EBP; POP EBP; RET 0x24

Nine stack words and `RET 0x24`. `arg1` is a block whose `+4` word is the param:
a param of its own is the value, a 0 param draws one through `FUN_0065e9e0` (the
value draw of drops.md, `RET 0x4`, one word, `ECX` the `arg0` and `EDX` the block's
`+8`), and a draw of 0 answers 0 without touching the stat. A null `arg1` answers
0. XrefsTo (2026-12-09) gives one reference, the data slot at `0x74633c`, index 17
of the func table at `0x7462f8` that drops.md reads, and drops.md "each func draws
only when it needs one" lists 17 as "the param (0: a draw)".

The stat then picks the arm on its low word: `0x16`, the one-hand maximum damage
stat, goes to `FUN_0065ee80` with nine words and the constants 0 and 0x16 in the
middle; another stat goes to `FUN_0065ea50`, the store, with seven words, a param
of 0 and the stat itself in the fourth place. `ECX` and `EDX` are the incoming
registers on the first arm; on the second `ECX` is the `arg0` and the incoming
`EDX` goes out as the first word, after which `arg7` is loaded into `EDX` and is
not passed. Both tails answer the value.

The three callees are hooked, so the oracle checks this function's own control
flow and argument shuffle and leaves their bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of the calls made in order with the registers and the stack words each
carried, the 0x40 bytes the frame leaves under the entry ESP: the return word the
last `CALL` pushed at index 0x00, the words that call carried above it, the saved
`ESI` at 0x28, `EBX` at 0x2c, `EDI` at 0x30, the kept `ECX` at 0x34, the kept `EDX`
at 0x38 and the saved `EBP` at 0x3c, the 40 bytes at and above the entry ESP
(`RET_MAGIC` and the nine stack words, which nothing writes), `EAX`, `EBX`, `ECX`,
`EDX`, `ESI`, `EDI`, `EBP`, the
ESP the `RET 0x24` leaves and `EIP == emu.RET_MAGIC`.
The fixed cases take a null `arg1`, a param with the stat 0x16 and with another
stat, a draw that answers 0, a draw followed by each arm, and wide dwords, so an
arm taken for the wrong stat, a word dropped from a call and a skipped draw all
differ.

`--mutation-check` plants one defect at a time in the model: the paths
(`null_item_still_draws`, `draw_skipped_for_a_zero_param`, `draw_zero_still_runs_on`,
`max_arm_not_taken`, `store_arm_not_taken`), the words (`max_stat_is_the_stat_word`,
`max_drops_arg8`, `max_param_is_not_zero`, `max_value_is_the_incoming_esi`,
`store_p0_is_arg0`, `store_drops_arg6`, `store_param_is_not_zero`,
`store_edx_is_incoming`, `draw_word_is_the_high`, `draw_ecx_is_the_incoming`), the
answer (`answer_is_zero`, `answer_is_arg0`), the registers and ESP
(`ecx_is_incoming_on_the_store_arm`, `esi_not_kept`, `edi_not_kept`,
`esp_off_by_four`) and the frame words (`pushes_omit_return_word`,
`saved_edi_word_missing`, `saved_ecx_word_missing`, `saved_edx_word_missing`,
`saved_esi_word_missing`, `saved_ebx_word_missing`, `saved_ebp_word_missing`).

`d2d` has no counterpart of this handler (not compared).
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_ESP, UC_X86_REG_EIP)

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x65FA40
NAME = "mod_param_damage_stat"
DRAW_CALL = 0x65E9E0                  # the value draw of drops.md, RET 0x4
MAX_CALL = 0x65EE80                   # the max damage setter of drops.md, RET 0x24
STORE_CALL = 0x65EA50                 # the stat store of drops.md, RET 0x1c
STAT = 0x16                           # the one-hand maximum damage stat
STOCK = ((FUNC, "558bec83ec08578b7d0c85ff8955fc894df87509", "head"),
         (FUNC + 0x14, "33c05f8be55dc22400", "null answer"),
         (FUNC + 0x22, "8b7704", "param load"),
         (FUNC + 0x32, "e869efffff", "draw call"),
         (FUNC + 0x4c, "663d1600", "stat compare"),
         (FUNC + 0x6c, "e8cff3ffff", "max call"),
         (FUNC + 0x71, "8bc65e5b5f8be55dc22400", "max tail"),
         (FUNC + 0x8f, "e87cefffff", "store call"),
         (FUNC + 0x94, "8bc65e5b5f8be55dc22400", "store tail"))
ARGC = 9
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x40                        # the return word of the max arm to the saved EBP
I_SAVED_ESI = 0x28
I_SAVED_EBX = 0x2C
I_SAVED_EDI = 0x30
I_LOCAL_ECX = 0x34
I_LOCAL_EDX = 0x38
I_SAVED_EBP = 0x3C
RET_DRAW = FUNC + 0x37               # the word the draw call pushes as its return
RET_MAX = FUNC + 0x71                # the word the max damage call pushes as its return
RET_STORE = FUNC + 0x94              # the word the stat store call pushes as its return
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the nine words
ESP_AFTER_RET = SP_INIT                   # RET 0x24 pops the return word and the nine words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
HOLDER = 0x21000000                  # the arg1 block, fixed inside the mapped heap
SEED_INDEX = 13


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    """One stack word, little endian."""
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the caller had."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def fixed_cases():
    """(arg0 .. arg8, the param, the draw low and high words, the answer the draw
    gives, seed): a null arg1, a zero param that still draws, a param under each
    stat, a param with a stat whose low word is 0x16 under a high word of its own,
    a draw that answers 0, a draw under each stat and wide dwords. Enumerated
    before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            (0x11111111, HOLDER, 0x22222222, 0x16, 0x33333333, 0, 0x44444444,
             0x55555555, 0x66666666, 0, 0xCAFEBABE, 0xDEADBEEF, 1, 8),
            (0x12121212, HOLDER, 0x34343434, 0x16, 0x56565656, 0, 0x78787878,
             0x9A9A9A9A, 0xBCBCBCBC, 0, 0xDEADBEEF, 0xCAFEBABE, 0, 9),
            (0x11111111, HOLDER, 0x22222222, 0x16, 0x33333333, 1, 0x44444444,
             0x55555555, 0x66666666, 0x77777777, 0x12340000, 0, 0, 1),
            (0x88888888, HOLDER, 0x99999999, 0x15, 0, 2, 0xAAAAAAAA, 0xBBBBBBBB,
             0xCCCCCC, 0xDDDDDDDD, 0x00010001, 0, 0, 2),
            (0x12340016, HOLDER, 0x56780000, 0x00020016, 3, 3, 1, 2, 3, 4, 5, 0, 0, 3),
            (0x66666666, HOLDER, 0x77777777, 0x21, 4, 4, 5, 6, 7, 8, 9, 0, 0, 4),
            (0, HOLDER, 0, 0x16, 5, 5, 6, 7, 8, 9, 0xAAAAAAAA, 0xBBBBBBBB, 0xCCCCCCCC, 5),
            (0xEEEEEEEE, HOLDER, 0x0F0F0F0F, 0x15, 6, 0, 0x10101010, 0x20202020,
             0x30303030, 0x40404040, 0x50505050, 0x60606060, 0x70707070, 6),
            (M32, HOLDER, M32, M32, M32, 0x80000000, 1, M32, 0, 0x7FFFFFFF, M32,
             M32, M32, 7))


def random_case(rng):
    """Nine words from the small domain or from anywhere in the dword range, an
    arg1 that is the holder block or null, a param and a draw answer from the
    small domain, a stat whose low word is 0x16 once in three."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    stat = (0x16 | (rng.getrandbits(16) << 16)) if rng.randrange(3) == 0 else word()
    return (word(), HOLDER if rng.randrange(6) else 0, word(), stat, word(), word(),
            word(), word(), word(), rng.choice(SMALL), rng.getrandbits(32),
            rng.getrandbits(32), rng.choice(SMALL), rng.getrandbits(8))


def run_of(case, mutation=None):
    """(the calls the case makes in order, the block the last of them left under
    the frame, ECX, EDX and EAX at the return), read off the param and the stat."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, param, draw_lo, draw_hi,
     draw_answer, seed) = case
    incoming = incoming_of(seed)
    if arg1 == 0:
        if mutation == "null_item_still_draws":
            return (("draw", arg0, draw_hi, draw_lo),), (RET_DRAW, draw_lo), \
                arg0, draw_hi, draw_answer
        return (), (), incoming["ecx"], incoming["edx"], 0
    value = param
    seen = ()
    pushed = ()
    if param == 0:
        if mutation != "draw_skipped_for_a_zero_param":
            lo = draw_hi if mutation == "draw_word_is_the_high" else draw_lo
            ecx = incoming["ecx"] if mutation == "draw_ecx_is_the_incoming" else arg0
            seen += (("draw", ecx, draw_hi, lo),)
            pushed = (RET_DRAW, lo)
            value = draw_answer
            if value == 0 and mutation != "draw_zero_still_runs_on":
                return seen, pushed, arg0, draw_hi, 0
    take_max = (arg3 & 0xFFFF) == STAT
    if mutation == "max_arm_not_taken":
        take_max = False
    elif mutation == "store_arm_not_taken":
        take_max = True
    if take_max:
        stat = arg3 if mutation == "max_stat_is_the_stat_word" else STAT
        middle = 1 if mutation == "max_param_is_not_zero" else 0
        held = (incoming["esi"] if mutation == "max_value_is_the_incoming_esi"
                else value)
        last = 0 if mutation == "max_drops_arg8" else arg8
        words = (arg0, arg1, arg2, stat, middle, held, arg6, arg7, last)
        seen += (("max", incoming["ecx"], incoming["edx"]) + words,)
        return seen, (RET_MAX,) + words, incoming["ecx"], incoming["edx"], value
    first = arg0 if mutation == "store_p0_is_arg0" else incoming["edx"]
    middle = 1 if mutation == "store_param_is_not_zero" else 0
    last = 0 if mutation == "store_drops_arg6" else arg6
    words = (first, arg1, arg2, arg3, middle, value, last)
    ecx = incoming["ecx"] if mutation == "ecx_is_incoming_on_the_store_arm" else arg0
    # the incoming EDX goes out as p0 and is then reloaded with arg7 before the call
    edx = incoming["edx"] if mutation == "store_edx_is_incoming" else arg7
    seen += (("store", ecx, edx) + words,)
    return seen, (RET_STORE,) + words, ecx, edx, value


def frame_image(seed, incoming, pushed, saved_esi=True, saved_ebx=True,
                saved_edi=True, saved_ecx=True, saved_edx=True, saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the return word
    the last `CALL` pushed, the words that call carried above it, the saved `ESI`,
    `EBX` and `EDI`, the kept `ECX` and `EDX` and the saved `EBP`."""
    data = bytearray(pattern(WINDOW, seed))
    start = I_SAVED_ESI - 4 * len(pushed)     # the block sits directly under the saved ESI
    for index, word in enumerate(pushed):
        data[start + 4 * index:start + 4 * index + 4] = dword(word)
    for index, name, keep in ((I_SAVED_ESI, "esi", saved_esi),
                              (I_SAVED_EBX, "ebx", saved_ebx),
                              (I_SAVED_EDI, "edi", saved_edi),
                              (I_LOCAL_ECX, "ecx", saved_ecx),
                              (I_LOCAL_EDX, "edx", saved_edx),
                              (I_SAVED_EBP, "ebp", saved_ebp)):
        if keep:
            data[index:index + 4] = dword(incoming[name])
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, param, draw_lo, draw_hi,
     draw_answer, seed) = case
    incoming = incoming_of(seed)
    calls, pushed, ecx, edx, eax = run_of(case, mutation)
    if mutation == "pushes_omit_return_word" and pushed:
        pushed = pushed[1:]
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_is_arg0":
        eax = arg0
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, pushed,
                            saved_esi=arg1 != 0 and mutation != "saved_esi_word_missing",
                            saved_ebx=arg1 != 0 and mutation != "saved_ebx_word_missing",
                            saved_edi=mutation != "saved_edi_word_missing",
                            saved_ecx=mutation != "saved_ecx_word_missing",
                            saved_edx=mutation != "saved_edx_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing"),
        "above": above_image((arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8)),
        "eax": eax & M32,
        "ebx": incoming["ebx"],
        "ecx": ecx & M32,
        "edx": edx & M32,
        "esi": 0x7A061C if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("null_item_still_draws", "draw_skipped_for_a_zero_param",
             "draw_zero_still_runs_on", "max_arm_not_taken", "store_arm_not_taken",
             "max_stat_is_the_stat_word", "max_drops_arg8", "max_param_is_not_zero",
             "max_value_is_the_incoming_esi",
             "store_p0_is_arg0", "store_drops_arg6", "store_param_is_not_zero",
             "store_edx_is_incoming", "draw_word_is_the_high",
             "draw_ecx_is_the_incoming",
             "answer_is_zero", "answer_is_arg0",
             "ecx_is_incoming_on_the_store_arm", "esi_not_kept", "edi_not_kept",
             "esp_off_by_four", "pushes_omit_return_word", "saved_esi_word_missing",
             "saved_ebx_word_missing", "saved_edi_word_missing",
             "saved_ecx_word_missing", "saved_edx_word_missing",
             "saved_ebp_word_missing")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "calls":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"call {i}: got={left!r} want={right!r} (count {len(got)}/{len(want)})"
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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[SEED_INDEX]:02x} "
                        f"{key}: {describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the three callees hooked; each case refills the arg1 block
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
        self.answer = 0
        self.draw = 0
        machine.hook(DRAW_CALL, self.on_draw, 1)
        machine.hook(MAX_CALL, self.on_max, 9)
        machine.hook(STORE_CALL, self.on_store, 7)

    def on_draw(self, machine):
        """Record the registers and the one word the value draw carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(1))
        self.seen += (("draw", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.draw

    def on_max(self, machine):
        """Record the registers and the nine words the max damage call carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(9))
        self.seen += (("max", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.answer

    def on_store(self, machine):
        """Record the registers and the seven words the stat store carried."""
        mu = machine.mu
        words = tuple(machine.arg(i) for i in range(7))
        self.seen += (("store", mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX)) + words,)
        return self.answer

    def run(self, case):
        """(arg0 .. arg8, the param, the draw words, the draw answer, seed): call
        the function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, param, draw_lo,
         draw_hi, draw_answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.answer = param if param else draw_answer
        self.draw = draw_answer
        mu.mem_write(HOLDER + 4, dword(param))
        mu.mem_write(HOLDER + 8, dword(draw_hi))
        mu.mem_write(HOLDER + 0xC, dword(draw_lo))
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
    print(f"ok: {max(args.count, fixed)} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
