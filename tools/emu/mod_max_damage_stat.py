# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065f9d0 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mod_max_damage_stat.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065f9d0

`FUN_0065f9d0` (`0x65f9d0..0x65fa34`, 100 bytes, `DumpBytes 0x65f9d0 0x65fbd0 0x10`,
2026-12-09), byte for byte the shape of `FUN_0065f960` with three fields changed:

    0065f9d0  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0065f9d3  MOV EAX,[EBP+0xc]                  ; 8b 45 0c   arg1
    0065f9d6  TEST EAX,EAX                       ; 85 c0
    0065f9d8  JNZ 0x0065f9de                     ; 75 04
    0065f9da  POP EBP; RET 0x24                  ; 5d c2 24 00   a null arg1 answers 0
    0065f9de  PUSH ESI                           ; 56
    0065f9df  MOV ESI,[EAX+0xc]                  ; 8b 70 0c   the value it passes on
    0065f9e2  PUSH EDI                           ; 57
    0065f9e3  MOV EDI,[EBP+0x14]                 ; 8b 7d 14   arg3, the stat
    0065f9e6  CMP DI,0x16                        ; 66 83 ff 16   the low word only
    0065f9ea  JNZ 0x0065fa13                     ; 75 27
    0065f9ec  MOV EDI,[EBP+0x28]; PUSH EDI       ; 8b 7d 28 57   arg8
    0065f9f0  MOV EDI,[EBP+0x24]; PUSH EDI       ; 8b 7d 24 57   arg7
    0065f9f4  MOV EDI,[EBP+0x20]; PUSH EDI       ; 8b 7d 20 57   arg6
    0065f9f8  MOV EDI,[EBP+0x10]                 ; 8b 7d 10   arg2, kept in EDI
    0065f9fb  PUSH ESI; PUSH 0x0; PUSH 0x16      ; 56 6a 00 6a 16
    0065fa00  PUSH EDI; PUSH EAX                 ; 57 50      arg2 then arg1
    0065fa02  MOV EAX,[EBP+0x8]; PUSH EAX        ; 8b 45 08 50   arg0
    0065fa06  CALL 0x0065ee80                    ; e8 75 f4 ff ff   the max damage setter, RET 0x24
    0065fa0b  POP EDI; MOV EAX,ESI; POP ESI; POP EBP; RET 0x24
    0065fa13  MOV ECX,[EBP+0x20]; PUSH ECX       ; 8b 4d 20 51   arg6
    0065fa17  MOV ECX,[EBP+0x10]                 ; 8b 4d 10   arg2, kept in ECX
    0065fa1a  PUSH ESI; PUSH 0x0; PUSH EDI       ; 56 6a 00 57   the value, 0 and the stat
    0065fa1e  PUSH ECX                           ; 51         arg2
    0065fa1f  MOV ECX,[EBP+0x8]                  ; 8b 4d 08   arg0 into ECX
    0065fa22  PUSH EAX; PUSH EDX                 ; 50 52      arg1 then the incoming EDX
    0065fa24  MOV EDX,[EBP+0x24]                 ; 8b 55 24   arg7, loaded after the pushes
    0065fa27  CALL 0x0065ea50                    ; e8 24 f0 ff ff   the stat store, RET 0x1c
    0065fa2c  POP EDI; MOV EAX,ESI; POP ESI; POP EBP; RET 0x24

Nine stack words and `RET 0x24`. Against `FUN_0065f960` the value comes from
`[arg1+0xc]` instead of `+0x8`, the compared stat is 0x16 and the first arm calls
`FUN_0065ee80`. `ESI` holds the dword at `[arg1+0xc]` and `EDI` the stat at
`arg3`; a null `arg1` answers 0 with neither `ESI` nor `EDI` pushed. The arm
turns on the low word of `arg3`: `0x16`, the one-hand maximum damage stat
(drops.md "The stat list"), goes to `FUN_0065ee80`, the max damage setter of
drops.md, with nine words and the constants 0 and 0x16 in the middle; any other
stat goes to `FUN_0065ea50`, the store of (stat, param, value) on drops.md, with
seven words, a param of 0 and the value in `ESI`. `ECX` and `EDX` are the incoming
registers on the first arm; on the second `ECX` is the `arg0` and the incoming
`EDX` goes out as the first word, after which `arg7` is loaded into `EDX` and is
not passed. Both tails answer `ESI`.

XrefsTo (2026-12-09) gives one reference, a data slot at `0x746338`, which is
index 16 of the func table at `0x7462f8` that drops.md "A mod's Properties.txt
row" reads.

The two callees are hooked, so the oracle checks this function's own control flow
and argument shuffle and leaves the callees' bodies to their own items; the hooks
leave `ECX` and `EDX` as the call carried them. The observables of a case: the
record of the call made with the registers and the stack words it carried, the
0x34 bytes the frame leaves under the entry ESP: the return word the `CALL` pushed
at the bottom of that block, the words the call carried above it, the saved `EDI`
at - 0xc, the saved `ESI` at - 0x8 and the saved `EBP` at the entry ESP - 4, the
40 bytes at and above the entry ESP (`RET_MAGIC` and the nine stack words, which
nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`, `EDI`, `EBP`, the ESP the
`RET 0x24` leaves and `EIP == emu.RET_MAGIC`.
The fixed cases take a null `arg1`, the stat 0x16, the stat 0x15, a stat whose low
word is 0x16 with a high word of its own, a zero value and wide dwords, so an arm
taken for the wrong stat and a word dropped from a call all differ.

`--mutation-check` plants one defect at a time in the model: the arms
(`null_item_still_calls`, `max_arm_not_taken`, `store_arm_not_taken`), the words
(`max_stat_is_the_stat_word`, `max_drops_arg8`, `max_param_is_not_zero`,
`store_p0_is_arg0`, `store_drops_arg6`, `store_param_is_not_zero`,
`store_edx_is_incoming`), the answer (`answer_is_zero`, `answer_is_arg0`), the
registers and ESP (`ecx_is_incoming_on_the_store_arm`, `esi_not_kept`,
`edi_not_kept`, `esp_off_by_four`) and the frame words (`pushes_omit_return_word`,
`saved_edi_word_missing`, `saved_esi_word_missing`, `saved_ebp_word_missing`).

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
FUNC = 0x65F9D0
NAME = "mod_max_damage_stat"
MAX_CALL = 0x65EE80                   # the max damage setter of drops.md, RET 0x24
STORE_CALL = 0x65EA50                 # the stat store of drops.md, RET 0x1c
STAT = 0x16                           # the one-hand maximum damage stat
STOCK = ((FUNC, "558bec8b450c85c075045dc22400", "head"),
         (FUNC + 0x0F, "8b700c", "value load"),
         (FUNC + 0x16, "6683ff16", "stat compare"),
         (FUNC + 0x36, "e875f4ffff", "max call"),
         (FUNC + 0x3B, "5f8bc65e5dc22400", "max tail"),
         (FUNC + 0x57, "e824f0ffff", "store call"),
         (FUNC + 0x5C, "5f8bc65e5dc22400", "store tail"))
ARGC = 9
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x34                        # EBP-0x30 up to and including the saved EBP
I_SAVED_EDI = 0x28
I_SAVED_ESI = 0x2C
I_SAVED_EBP = 0x30
RET_MAX = FUNC + 0x3B                # the word the max damage call pushes as its return
RET_STORE = FUNC + 0x5C              # the word the stat store call pushes as its return
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the nine words
ESP_AFTER_RET = SP_INIT                   # RET 0x24 pops the return word and the nine words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
HOLDER = 0x21000000                  # the arg1 block, fixed inside the mapped heap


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
    """(arg0 .. arg8, the value at arg1 + 0xc, seed): a null arg1, the stat 0x16,
    the stat 0x15, a stat whose low word is 0x16 under a high word of its own, a
    zero value and wide dwords. Enumerated before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0),
            (0x11111111, HOLDER, 0x22222222, 0x16, 0x33333333, 1, 0x44444444,
             0x55555555, 0x66666666, 0x77777777, 1),
            (0x88888888, HOLDER, 0x99999999, 0x15, 0, 2, 0xAAAAAAAA, 0xBBBBBBBB,
             0xCCCCCC, 0xDDDDDDDD, 2),
            (0x12340016, HOLDER, 0x56780000, 0x00010016, 3, 3, 1, 2, 3, 4, 3),
            (0xEEEEEEEE, HOLDER, 0x0F0F0F0F, 0x21, 4, 4, 5, 6, 7, 8, 4),
            (0, HOLDER, 0, 0x16, 5, 5, 6, 7, 8, 9, 5),
            (M32, HOLDER, M32, M32, M32, 0x80000000, 1, M32, 0, 0x7FFFFFFF, 6))


def random_case(rng):
    """Nine words from the small domain or from anywhere in the dword range, an
    arg1 that is the holder block or null, a stat whose low word is 0x16 once in
    three and a value from the small domain."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    stat = (0x16 | (rng.getrandbits(16) << 16)) if rng.randrange(3) == 0 else word()
    return (word(), HOLDER if rng.randrange(6) else 0, word(), stat, word(),
            word(), word(), word(), word(), rng.choice(SMALL), rng.getrandbits(8))


def run_of(case, mutation=None):
    """(the call the case makes, the words it pushes, ECX and EDX at the return),
    read off the arm the stat picks."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, value, seed) = case
    incoming = incoming_of(seed)
    if arg1 == 0:
        if mutation == "null_item_still_calls":
            return (("store", arg0, incoming["edx"], incoming["edx"], arg1, arg2,
                     arg3, 0, value, arg6),), (), incoming["ecx"], incoming["edx"]
        return (), (), incoming["ecx"], incoming["edx"]
    take_max = (arg3 & 0xFFFF) == STAT
    if mutation == "max_arm_not_taken":
        take_max = False
    elif mutation == "store_arm_not_taken":
        take_max = True
    if take_max:
        stat = arg3 if mutation == "max_stat_is_the_stat_word" else STAT
        param = 1 if mutation == "max_param_is_not_zero" else 0
        last = 0 if mutation == "max_drops_arg8" else arg8
        words = (arg0, arg1, arg2, stat, param, value, arg6, arg7, last)
        call = ("max", incoming["ecx"], incoming["edx"]) + words
        return (call,), (RET_MAX,) + words, incoming["ecx"], incoming["edx"]
    first = arg0 if mutation == "store_p0_is_arg0" else incoming["edx"]
    param = 1 if mutation == "store_param_is_not_zero" else 0
    last = 0 if mutation == "store_drops_arg6" else arg6
    words = (first, arg1, arg2, arg3, param, value, last)
    ecx = incoming["ecx"] if mutation == "ecx_is_incoming_on_the_store_arm" else arg0
    # the incoming EDX goes out as p0 and is then reloaded with arg7 before the call
    edx = incoming["edx"] if mutation == "store_edx_is_incoming" else arg7
    call = ("store", arg0, edx) + words
    return (call,), (RET_STORE,) + words, ecx, edx


def frame_image(seed, incoming, pushed, saved_edi=True, saved_esi=True,
                saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the return word
    the `CALL` pushed, the words that call carried above it, and above them the
    saved `EDI`, `ESI` and `EBP`."""
    data = bytearray(pattern(WINDOW, seed))
    start = I_SAVED_EDI - 4 * len(pushed)     # the pushes sit directly under the saved EDI
    for index, word in enumerate(pushed):
        data[start + 4 * index:start + 4 * index + 4] = dword(word)
    if saved_edi:
        data[I_SAVED_EDI:I_SAVED_EDI + 4] = dword(incoming["edi"])
    if saved_esi:
        data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, value, seed) = case
    incoming = incoming_of(seed)
    calls, pushed, ecx, edx = run_of(case, mutation)
    if mutation == "pushes_omit_return_word" and pushed:
        pushed = pushed[1:]
    null_arm = arg1 == 0 and mutation != "null_item_still_calls"
    if null_arm:
        eax = 0
    else:
        eax = value
    if mutation == "answer_is_zero":
        eax = 0
    elif mutation == "answer_is_arg0":
        eax = arg0
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, pushed,
                            saved_edi=not null_arm and mutation != "saved_edi_word_missing",
                            saved_esi=not null_arm and mutation != "saved_esi_word_missing",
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

MUTATIONS = ("null_item_still_calls", "max_arm_not_taken", "store_arm_not_taken",
             "max_stat_is_the_stat_word", "max_drops_arg8", "max_param_is_not_zero",
             "store_p0_is_arg0", "store_drops_arg6", "store_param_is_not_zero",
             "store_edx_is_incoming",
             "answer_is_zero", "answer_is_arg0",
             "ecx_is_incoming_on_the_store_arm", "esi_not_kept", "edi_not_kept",
             "esp_off_by_four", "saved_edi_word_missing", "saved_esi_word_missing",
             "saved_ebp_word_missing", "pushes_omit_return_word")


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[10]:02x} {key}: "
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
        self.answer = 0
        machine.hook(MAX_CALL, self.on_max, 9)
        machine.hook(STORE_CALL, self.on_store, 7)

    def on_max(self, machine):
        """Record the registers and the nine words the min damage call carried."""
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
        """(arg0 .. arg8, the value at arg1 + 0xc, seed): call the function and read
        back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, value, seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.answer = value
        mu.mem_write(HOLDER + 0xc, dword(value))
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