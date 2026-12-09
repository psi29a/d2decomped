# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0065fd20 of game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python mod_type4_triple_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0065fd20

`FUN_0065fd20` (`0x65fd20..0x65fd61`, `DumpBytes 0x65fd20 0x65fd62 0x10`,
2026-12-09):

    0065fd20  PUSH EBP; MOV EBP,ESP              ; 55 8b ec
    0065fd23  CMP dword [EBP+0xc],0              ; 83 7d 0c 00  arg1
    0065fd27  PUSH ESI                           ; 56
    0065fd28  JZ 0x0065fd5a                      ; 74 30
    0065fd2a  MOV ESI,[EBP+0x8]                  ; 8b 75 08   arg0
    0065fd2d  TEST ESI,ESI                       ; 85 f6
    0065fd2f  JZ 0x0065fd5a                      ; 74 29
    0065fd31  CMP dword [ESI],4                  ; 83 3e 04   the word at arg0
    0065fd34  JNZ 0x0065fd5a                     ; 75 24
    0065fd36  PUSH ESI                           ; 56
    0065fd37  CALL 0x0062a8d0                    ; e8 94 ab fc ff   RET 0x4
    0065fd3c  TEST EAX,EAX                       ; 85 c0
    0065fd3e  JNZ 0x0065fd5a                     ; 75 1a        it must answer 0
    0065fd40  PUSH ESI                           ; 56
    0065fd41  CALL 0x00629930                    ; e8 ea 9b fc ff   RET 0x4
    0065fd46  TEST EAX,EAX                       ; 85 c0
    0065fd48  JZ 0x0065fd5a                      ; 74 10        it must answer nonzero
    0065fd4a  PUSH ESI                           ; 56
    0065fd4b  CALL 0x0065e4d0                    ; e8 80 e7 ff ff   RET 0x4
    0065fd50  MOV EAX,1                          ; b8 01 00 00 00
    0065fd55  POP ESI; POP EBP; RET 0x24         ; 5e 5d c2 24 00
    0065fd5a  XOR EAX,EAX                        ; 33 c0
    0065fd5c  POP ESI; POP EBP; RET 0x24         ; 5e 5d c2 24 00

Nine stack words and `RET 0x24`. `arg0` reaches all three calls, which each take
that one word and clean it with their own `RET 0x4`. The function answers 1 only
when `arg1` is nonzero, `arg0` is nonzero, the dword at `arg0` is 4, the call at
`0x62a8d0` answers 0 and the call at `0x629930` answers nonzero; the call at
`0x65e4d0` runs last and its answer is dropped. Any guard failing answers 0.

Slot 23 of the func table at `0x7462f8` (xref `0x746354`, drops.md). None of
the three callees is named yet, so the oracle hooks them and checks the chain
and the words it carries; their bodies stay with their own items.

The three callees are hooked, so the oracle checks this function's own control
flow and argument shuffle. The hooks write `EAX`, `ESP` and `EIP` only, so
`ECX` and `EDX` reach each call as the entry carried them and `EAX` reaches a
call as the previous one answered. The observables of a case: the record of
each call made with the registers and the one word it carried, the 0x14 bytes
the frame leaves under the entry ESP — the return word the last `CALL` pushed at
index 0x04, the word that call pushed at 0x08, the saved `ESI` at 0x0c and the
saved `EBP` at 0x10 — the 40 bytes at and above the entry ESP (`RET_MAGIC` and
the nine stack words, which nothing writes), `EAX`, `EBX`, `ECX`, `EDX`, `ESI`,
`EDI`, `EBP`, the ESP the `RET 0x24` leaves and `EIP == emu.RET_MAGIC`.
The rig writes the dword at `HOLDER` from the case, so a case can carry a type
word other than 4 and the answers of the first two calls cover both sides of
their gates. The fixed cases take a null `arg1`, a null `arg0`, a wrong type
word, a failing first gate and a failing second gate.
`--mutation-check` plants one defect at a time in the model: the guards
(`null_arg1_continues`, `null_arg0_continues`, `type_word_compare_is_zero`), the
words and registers of the calls (`call_word_is_arg1`, `call_a_ecx_is_arg0`,
`call_a_edx_is_arg0`, `call_b_eax_is_incoming`, `call_c_eax_is_incoming`), the
gates (`first_answer_gate_inverted`, `second_answer_gate_inverted`,
`second_call_skipped`, `third_call_skipped`), the answer and the registers
(`answer_is_zero`, `answer_is_arg0`, `esi_not_kept`, `edi_not_kept`,
`esp_off_by_four`) and the frame words (`saved_esi_word_missing`,
`saved_ebp_word_missing`, `pushes_omit_return_word`).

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
FUNC = 0x65FD20
NAME = "mod_type4_triple_check"
CHECK_A = 0x62A8D0                    # the first check, RET 0x4, one word
CHECK_B = 0x629930                    # the second check, RET 0x4, one word
CHECK_C = 0x65E4D0                    # the call whose answer is dropped, RET 0x4
STOCK = ((FUNC, "558bec837d0c00567430", "head"),
         (FUNC + 0x0A, "8b750885f67429", "the arg0 load and its test"),
         (FUNC + 0x11, "833e047524", "the type compare and its jump"),
         (FUNC + 0x16, "56e894abfcff", "the first call"),
         (FUNC + 0x1C, "85c0751a", "its test and jump"),
         (FUNC + 0x20, "56e8ea9bfcff", "the second call"),
         (FUNC + 0x26, "85c07410", "its test and jump"),
         (FUNC + 0x2A, "56e880e7ffff", "the third call"),
         (FUNC + 0x30, "b8010000005e5dc22400", "the answer and the tail"),
         (FUNC + 0x3A, "33c05e5dc22400", "the null tail"))
ARGC = 9
M32 = 0xFFFFFFFF
CALL_LIMIT = 100000
WINDOW = 0x14                         # the entry ESP - 0x14 up to the saved EBP
I_CALL_RET = 0x04                     # the return word the last call pushed
I_CALL_WORD = 0x08                    # the one word that call pushed
I_SAVED_ESI = 0x0C
I_SAVED_EBP = 0x10
RET_A = FUNC + 0x1C                   # the word the first call pushes
RET_B = FUNC + 0x26                   # the word the second call pushes
RET_C = FUNC + 0x30                   # the word the third call pushes
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)    # emu.call pushes RET_MAGIC and the nine words
ESP_AFTER_RET = SP_INIT                 # RET 0x24 pops the return word and the nine words
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
SMALL = (0, 1, 2, 0x7F, 0x100, 0x7FFFFFFF, 0x80000000, M32)
HOLDER = 0x21000000                    # the arg0 block, fixed inside the mapped heap
TYPE = 4                               # the word at arg0 the chain requires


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
    """(arg0 .. arg8, the word at arg0, the first two answers, seed): a null arg1,
    the passing chain, a wrong type word, a null arg0, a failing first gate and a
    failing second gate. Enumerated before the random cases."""
    return ((0, 0, 0, 0, 0, 0, 0, 0, 0, TYPE, 0, 1, 0),
            (HOLDER, 1, 2, 3, 4, 5, 6, 7, 8, TYPE, 0, 1, 1),
            (HOLDER, 1, 2, 3, 4, 5, 6, 7, 8, 5, 0, 1, 2),
            (HOLDER, 0, 2, 3, 4, 5, 6, 7, 8, TYPE, 0, 1, 3),
            (0, 1, 2, 3, 4, 5, 6, 7, 8, TYPE, 0, 1, 4),
            (HOLDER, 1, 2, 3, 4, 5, 6, 7, 8, TYPE, 1, 1, 5),
            (HOLDER, 1, 2, 3, 4, 5, 6, 7, 8, TYPE, 0, 0, 6))


def random_case(rng):
    """Nine words from the small domain or from anywhere in the dword range, an
    arg0 that is the holder block or null, a type word around 4 and the two
    answers on both sides of their gates."""
    def word():
        return rng.choice(SMALL) if rng.getrandbits(1) else rng.getrandbits(32)
    return (HOLDER if rng.randrange(6) else 0,
            word() if rng.randrange(6) else 0, word(), word(), word(), word(),
            word(), word(), word(),
            rng.choice((TYPE, TYPE, TYPE, 0, 1, 5, M32)),
            rng.choice((0, 0, 0, 1, 2)), rng.choice((1, 1, 1, 0, 2)),
            rng.getrandbits(8))


def run_of(case, mutation=None):
    """(the arm the case reaches, the calls it makes, the answer, the return word
    the last call pushed), read off the three guards and the two gates."""
    (arg0, arg1, _a2, _a3, _a4, _a5, _a6, _a7, _a8, kind, ans_a, ans_b,
     seed) = case
    incoming = incoming_of(seed)
    if arg1 == 0 and mutation != "null_arg1_continues":
        return ("arg1", (), 0, None)
    if arg0 == 0 and mutation != "null_arg0_continues":
        return ("arg0", (), 0, None)
    want = 0 if mutation == "type_word_compare_is_zero" else TYPE
    if (kind & M32) != want:
        return ("type", (), 0, None)
    word = arg1 if mutation == "call_word_is_arg1" else arg0
    calls = (("check_a", arg0 if mutation == "call_a_ecx_is_arg0" else incoming["ecx"],
              arg0 if mutation == "call_a_edx_is_arg0" else incoming["edx"],
              incoming["eax"], word),)
    first = ans_a != 0 if mutation == "first_answer_gate_inverted" else ans_a == 0
    if not first or mutation == "second_call_skipped":
        return ("first", calls, 0, RET_A)
    calls += (("check_b", incoming["ecx"], incoming["edx"],
               incoming["eax"] if mutation == "call_b_eax_is_incoming" else ans_a,
               word),)
    second = ans_b == 0 if mutation == "second_answer_gate_inverted" else ans_b != 0
    if not second or mutation == "third_call_skipped":
        return ("second", calls, 0, RET_B)
    calls += (("check_c", incoming["ecx"], incoming["edx"],
               incoming["eax"] if mutation == "call_c_eax_is_incoming" else ans_b,
               word),)
    if mutation == "answer_is_zero":
        return ("third", calls, 0, RET_C)
    if mutation == "answer_is_arg0":
        return ("third", calls, arg0, RET_C)
    return ("third", calls, 1, RET_C)


def frame_image(seed, incoming, calls, ret, saved_esi=True, saved_ebp=True):
    """The stack under the entry ESP as the call should leave it: the return word
    the last `CALL` pushed, the one word it carried, and above them the saved
    `ESI` and `EBP`. A case that reaches no call leaves the two lower words as
    the rig wrote them."""
    data = bytearray(pattern(WINDOW, seed))
    if saved_ebp:
        data[I_SAVED_EBP:I_SAVED_EBP + 4] = dword(incoming["ebp"])
    if saved_esi:
        data[I_SAVED_ESI:I_SAVED_ESI + 4] = dword(incoming["esi"])
    if calls:
        data[I_CALL_WORD:I_CALL_WORD + 4] = dword(calls[-1][4])
        if ret is not None:
            data[I_CALL_RET:I_CALL_RET + 4] = dword(ret)
    return bytes(data)


def above_image(args):
    """The words at and above the entry ESP: the return address the caller pushed
    and the nine stack words, which nothing writes."""
    return dword(emu.RET_MAGIC) + b"".join(dword(word) for word in args)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case inputs only."""
    (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, _kind, _ans_a, _ans_b,
     seed) = case
    incoming = incoming_of(seed)
    arm, calls, answer, ret = run_of(case, mutation)
    if mutation == "pushes_omit_return_word":
        ret = None
    return {
        "calls": calls,
        "frame": frame_image(seed, incoming, calls, ret,
                            saved_esi=mutation != "saved_esi_word_missing",
                            saved_ebp=mutation != "saved_ebp_word_missing"),
        "above": above_image((arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8)),
        "eax": answer & M32,
        "ebx": incoming["ebx"],
        "ecx": incoming["ecx"],
        "edx": incoming["edx"],
        "esi": 0x7A0E14 if mutation == "esi_not_kept" else incoming["esi"],
        "edi": 0 if mutation == "edi_not_kept" else incoming["edi"],
        "ebp": incoming["ebp"],
        "esp": ESP_AFTER_RET - 4 if mutation == "esp_off_by_four" else ESP_AFTER_RET,
    }


OBSERVABLES = ("calls", "frame", "above", "eax", "ebx", "ecx", "edx", "esi",
               "edi", "ebp", "esp")

MUTATIONS = ("null_arg1_continues", "null_arg0_continues", "type_word_compare_is_zero",
             "call_word_is_arg1", "call_a_ecx_is_arg0", "call_a_edx_is_arg0",
             "call_b_eax_is_incoming", "call_c_eax_is_incoming",
             "first_answer_gate_inverted", "second_answer_gate_inverted",
             "second_call_skipped", "third_call_skipped",
             "answer_is_zero", "answer_is_arg0", "esi_not_kept", "edi_not_kept",
             "esp_off_by_four", "saved_esi_word_missing", "saved_ebp_word_missing",
             "pushes_omit_return_word")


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[12]:02x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


class Rig:
    """One emulator with the three callees hooked; each case refills the arg0 word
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
        self.ans_a = 0
        self.ans_b = 0
        machine.hook(CHECK_A, self.on_a, 1)
        machine.hook(CHECK_B, self.on_b, 1)
        machine.hook(CHECK_C, self.on_c, 1)

    def record(self, machine, name):
        """Append one call record: the registers it carried and its one word."""
        mu = machine.mu
        self.seen += ((name, mu.reg_read(UC_X86_REG_ECX),
                       mu.reg_read(UC_X86_REG_EDX), mu.reg_read(UC_X86_REG_EAX),
                       machine.arg(0)),)

    def on_a(self, machine):
        """The first check answers what the case says."""
        self.record(machine, "check_a")
        return self.ans_a

    def on_b(self, machine):
        """The second check answers what the case says."""
        self.record(machine, "check_b")
        return self.ans_b

    def on_c(self, machine):
        """The last call answers 0; the function drops its answer."""
        self.record(machine, "check_c")
        return 0

    def run(self, case):
        """(arg0 .. arg8, the word at arg0, the first two answers, seed): call the
        function and read back what it did and left behind."""
        (arg0, arg1, arg2, arg3, arg4, arg5, arg6, arg7, arg8, kind, ans_a, ans_b,
         seed) = case
        machine = self.machine
        mu = machine.mu
        self.seen = ()
        self.ans_a = ans_a
        self.ans_b = ans_b
        if arg0:
            mu.mem_write(HOLDER, dword(kind))
        mu.mem_write(ENTRY_ESP - WINDOW, pattern(WINDOW, seed))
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
