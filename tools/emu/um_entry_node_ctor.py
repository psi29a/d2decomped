# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00610630 of game.exe 1.14d, an 88-byte node constructor, against a model
written from its disassembly.

Run: cd tools/emu && .venv/bin/python um_entry_node_ctor.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00610630

`FUN_00610630` (`0x610630..0x610688`, 88 bytes, `DumpBytes 0x610630 0x610640 0x1`,
2026-12-09):

    00610630  PUSH EBP                          ; 55
    00610631  MOV EBP,ESP                       ; 8b ec
    00610633  MOV EAX,[EBP+0x10]                ; 8b 45 10   the third stack word
    00610636  PUSH ESI                          ; 56
    00610637  PUSH EDI                          ; 57
    00610638  OR EAX,0x8                        ; 83 c8 08
    0061063b  PUSH EAX                          ; 50
    0061063c  MOV EDI,ECX                       ; 8b f9     EDI = this
    0061063e  MOV ECX,[EBP+0xc]                 ; 8b 4d 0c   the second stack word
    00610641  PUSH -0x2                         ; 6a fe
    00610643  PUSH 0x74362c                     ; 68 2c 36 74 00
    00610648  ADD ECX,0x1c                      ; 83 c1 1c
    0061064b  PUSH ECX                          ; 51
    0061064c  CALL 0x00413020                   ; storm_mem_alloc
    ...
    0061067b  CALL 0x0060e890                   ; stpl_list_link_node_2
    ...
    00610685  RET 0xc                           ; c2 0c 00

The three stack words are `w0` at `[EBP+8]`, `w1` at `[EBP+0xc]` and `w2` at
`[EBP+0x10]`, and `RET 0xc` means the callee cleans them, so the hooks take 3
stack words. The body:

* `FUN_00413020` (`storm_mem_alloc`, names.tsv:59, `SMemAlloc(size, file, line,
  flags)`, `RET 0x10` at `0x4130ef`) is called with `ECX` and its first stack word
  both set to `w1 + 0x1c`, then the string at `0x74362c` which `DumpBytes` reads
  `.?AUmMappingEntryPointNode`, then `-2`, then `w2 | 8`.
* When that call gives back a non-null pointer, the six dwords at `+0x4`, `+0x8`,
  `+0xc`, `+0x10`, `+0x14` and `+0x18` are zeroed and the pointer goes to `ESI`;
  on null `ESI` is 0 and the buffer is left alone.
* When `w0` is not 0, `FUN_0060e890` (`stpl_list_link_node_2`, names.tsv:2221,
  `RET 0xc` at `0x60e900`) is called with `ECX` = `this` and the stack words
  `ESI`, `w0` and `0`. Its answer is dropped.
* `ESI` comes back in `EAX`.

XrefsTo (2026-12-09) lists no call site for `FUN_00610630`.

The observables of a case: the two hook events (the `ECX` and the stack words of
each call), the 0x20-byte stack region under the entry ESP, the 16 bytes at and
above it (`RET_MAGIC` and the three words, which the callees pop but do not
change), the node buffer the alloc answer points at, `EAX`, `EBX`, `ECX`, `EDX`,
`ESI`, `EDI`, `EBP`, the ESP the `RET 0xc` leaves and `EIP == emu.RET_MAGIC`. The
fixed cases cover `w0` on 0 and on 1, an alloc answer that is null and one that
is a buffer, and `w1`/`w2` on the sign edges, so a lost flag bit, an off-by-one
size, a skipped zeroing and a link that ran when it should not all differ.

`--mutation-check` plants one defect at a time in the model: the alloc
(`alloc_not_called`, `alloc_size_off_by_eight`, `alloc_flag_bit_lost`,
`alloc_arg_order_swapped`, `alloc_size_is_zero`), the node
(`node_null_despite_alloc`, `node_words_not_zeroed`, `node_last_word_kept`,
`node_words_shifted`), the link (`link_not_called`, `link_called_on_null_word`,
`link_arg_order_swapped`, `link_arg_is_zero`), the answer and registers
(`eax_is_zero`, `eax_is_this`, `ecx_not_zeroed`, `esi_not_kept`,
`ebx_not_kept`, `ebp_not_restored`, `esp_off_by_four`), the stack (`return_word_missing`,
`argument_word_clobbered`, `saved_ebp_word_missing`) and the heap sentinel
(`heap_written`).

`d2d` has no counterpart of this constructor (not compared).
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

FUNC = 0x610630
NAME = "um_entry_node_ctor"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK_AT = FUNC
STOCK = "558bec8b4510" "56" "57" "83c808" "50" "8bf9" "8b4d0c"
ALLOC = 0x413020                    # storm_mem_alloc, RET 0x10 at 0x4130ef
ALLOC_STACK = 4
LINK = 0x60E890                     # stpl_list_link_node_2, RET 0xc at 0x60e900
LINK_STACK = 3
TAG = 0x74362C                      # ".?AUmMappingEntryPointNode"
LINE = 0xFFFFFFFE                   # the PUSH -0x2
FLAG_BIT = 0x8                      # the OR EAX,0x8
SIZE_EXTRA = 0x1C                   # the ADD ECX,0x1c
ALLOC_RET = FUNC + 0x21             # 0x610651, the word after the CALL at 0x61064c
LINK_RET = FUNC + 0x50              # 0x610680, the word after the CALL at 0x61067b
NODE = 0x28
ZEROED = 6                          # the dwords at +0x4 .. +0x18
ARGC = 3
MASK = 0xFFFFFFFF
CALL_LIMIT = 1000000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000     # where emu.Emu.call starts
ENTRY_ESP = SP_INIT - 4 * (1 + ARGC)      # emu.call pushes RET_MAGIC and the three words
ESP_AFTER_RET = SP_INIT               # the RET 0xc over the return word and its three words
BELOW, FRAME = 0x20, 0x20             # the watched stack region under the entry ESP
EDGE = 0x10
WINDOW = NODE + 2 * EDGE
SCRATCH = 0x80


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


class Rig:
    """One emulator with both callees hooked; each case re-rolls the answers and
    refills the stack region, the node buffer and the sentinel."""

    def __init__(self, exe, mutation=None):
        self.machine = emu.Emu(exe)
        machine = self.machine
        stock = bytes.fromhex(STOCK)
        if bytes(machine.read(STOCK_AT, len(stock))) != stock:
            raise SystemExit(f"FUN_{FUNC:08x} does not start with the {len(stock)} bytes the oracle rebuilds")
        machine.hook(ALLOC, self.on_alloc, ALLOC_STACK)
        machine.hook(LINK, self.on_link, LINK_STACK)
        self.mutation = mutation
        self.window = machine.alloc(WINDOW)
        self.scratch = machine.alloc(SCRATCH)
        self.node = self.window + EDGE
        self.events = ()
        self.alloc_answer = 0
        self.link_answer = 0

    def on_alloc(self, machine):
        self.events += (("alloc", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0),
                         machine.arg(1), machine.arg(2), machine.arg(3)),)
        return self.alloc_answer

    def on_link(self, machine):
        self.events += (("link", machine.mu.reg_read(UC_X86_REG_ECX), machine.arg(0),
                         machine.arg(1), machine.arg(2)),)
        return self.link_answer

    def run(self, case):
        """(this, w0, w1, w2, eax, ebx, edx, esi, edi, ebp, alloc_kind, link,
        seed): set the state, call the function, and return what it did and left
        behind."""
        (this, w0, w1, w2, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in,
         alloc_kind, link_answer, seed) = case
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.alloc_answer = 0 if alloc_kind == 0 else self.node
        self.link_answer = link_answer
        machine.mu.mem_write(ENTRY_ESP - BELOW, pattern(FRAME, seed & 0x7F))
        machine.mu.mem_write(self.window, pattern(WINDOW, (seed + 2) & 0x7F))
        machine.mu.mem_write(self.scratch, pattern(SCRATCH, (seed + 3) & 0x7F))
        machine.call(FUNC, w0, w1, w2, ecx=this, edx=edx_in,
                     regs={"eax": eax_in, "ebx": ebx_in, "esi": esi_in,
                           "edi": edi_in, "ebp": ebp_in}, limit=CALL_LIMIT)
        return {
            "events": self.events,
            "frame": bytes(machine.read(ENTRY_ESP - BELOW, FRAME)),
            "stack": bytes(machine.read(ENTRY_ESP, 4 * (1 + ARGC))),
            "window": bytes(machine.read(self.window, WINDOW)),
            "scratch": bytes(machine.read(self.scratch, SCRATCH)),
            "eax": mu.reg_read(UC_X86_REG_EAX),
            "ebx": mu.reg_read(UC_X86_REG_EBX),
            "ecx": mu.reg_read(UC_X86_REG_ECX),
            "edx": mu.reg_read(UC_X86_REG_EDX),
            "esi": mu.reg_read(UC_X86_REG_ESI),
            "edi": mu.reg_read(UC_X86_REG_EDI),
            "ebp": mu.reg_read(UC_X86_REG_EBP),
            "esp": mu.reg_read(UC_X86_REG_ESP),
            "eip": mu.reg_read(UC_X86_REG_EIP),
        }


def fixed_cases():
    """(this, w0, w1, w2, eax, ebx, edx, esi, edi, ebp, alloc_kind, link, seed):
    w0 on 0 and on 1 against a null and a live alloc answer, then w1 and w2 on
    the sign edges."""
    small = [(w0, kind) for w0 in (0, 1) for kind in (0, 1)]
    cases = [(0x30000000 + index, w0, 0x100 + index, 0x20 + index,
              0x0B000000 + index, 0x0C000000 + index, 0x60000000 + index,
              0x40000000 + index, 0x10000000 + index, 0x7FFE0000 + index,
              kind, 0x50000000 + index * 16 + 3, index)
             for index, (w0, kind) in enumerate(small)]
    cases.append((0x31000000, 1, MASK, 0x80000000, 0x0D000000, 0x0E000000,
                  0x61000000, 0x41000000, 0x11000000, MASK, 1, 0x51000019, 0x40))
    cases.append((0x32000000, 0, 0x7FFFFFFF, 0x7FFFFFFF, 0x0F000000, 0x12000000,
                  0x62000000, 0x42000000, 0x13000000, 0x80000000, 0, 0x52000021, 0x41))
    return cases


def random_case(rng):
    """Random words with w0 on 0 or 1 once out of two times, a null alloc answer
    once out of three, and a link answer that differs from them."""
    w0 = rng.choice((0, 1)) if rng.randrange(2) == 0 else rng.getrandbits(32)
    return (rng.getrandbits(32), w0, rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32), rng.getrandbits(32),
            rng.getrandbits(32), rng.getrandbits(32),
            rng.choice([0x7FFE1234, rng.getrandbits(32)]),
            0 if rng.randrange(3) == 0 else 1,
            0x40000000 + rng.getrandbits(24), rng.getrandbits(8))


def frame_image(case, ebp_in, node, keep=True):
    """The stack under the entry ESP as the call should leave it. The pushes of
    the two calls stay where they were written: with w0 the alloc's four words,
    the return word of the alloc and then the three words and the return word of
    the link when it runs."""
    (this, w0, w1, w2, _eax, _ebx, _edx, esi_in, edi_in, _ebp, kind, _link,
     seed) = case
    data = bytearray(pattern(FRAME, seed & 0x7F))
    if keep:
        data[0x1C:0x20] = dword(ebp_in)
    data[0x18:0x1C] = dword(case[7])          # the PUSH ESI of the entry, the incoming ESI
    data[0x14:0x18] = dword(edi_in)           # the PUSH EDI of the entry
    size = (w1 + SIZE_EXTRA) & MASK
    data[0x00:0x04] = dword(ALLOC_RET)        # the return word the alloc CALL left
    if w0:
        data[0x10:0x14] = dword(0)            # the PUSH ECX of the link, the 0
        data[0x0C:0x10] = dword(w0)           # the PUSH EAX of the link
        data[0x08:0x0C] = dword(0 if kind == 0 else node)
        data[0x04:0x08] = dword(LINK_RET)     # the return word the link CALL left
    else:
        data[0x10:0x14] = dword((w2 | FLAG_BIT) & MASK)
        data[0x0C:0x10] = dword(LINE)
        data[0x08:0x0C] = dword(TAG)
        data[0x04:0x08] = dword(size)
    return bytes(data)


def stack_image(words, clobber=None, drop_return=False):
    """The words at and above the entry ESP as the call should leave it: the
    return address the caller pushed and the three words, which the callees pop
    and leave as they came."""
    data = b"" if drop_return else dword(emu.RET_MAGIC)
    for index, value in enumerate(words):
        data += dword(0 if clobber == index else value)
    return data


def model(case, mutation=None, node=0):
    """What the function should do, from the disassembly and the case inputs only:
    the answers are inputs of the model, never values read back from a hook."""
    (this, w0, w1, w2, eax_in, ebx_in, edx_in, esi_in, edi_in, ebp_in,
     kind, link_answer, seed) = case
    held = node if kind == 1 else 0
    if mutation == "node_null_despite_alloc":
        node = 0
    size = (w1 + SIZE_EXTRA) & MASK
    if mutation == "alloc_size_off_by_eight":
        size = (w1 + SIZE_EXTRA - 8) & MASK
    elif mutation == "alloc_size_is_zero":
        size = 0
    flags = (w2 | FLAG_BIT) & MASK
    if mutation == "alloc_flag_bit_lost":
        flags = w2 & MASK
    events = []
    allocate = mutation != "alloc_not_called"
    if allocate:
        words = (size, TAG, LINE, flags)
        if mutation == "alloc_arg_order_swapped":
            words = (TAG, size, LINE, flags)
        events.append(("alloc", size, words[0], words[1], words[2], words[3]))
    linked = w0 != 0
    if mutation == "link_not_called":
        linked = False
    elif mutation == "link_called_on_null_word":
        linked = True
    if linked:
        first, second = held, w0
        if mutation == "link_arg_order_swapped":
            first, second = w0, node
        elif mutation == "link_arg_is_zero":
            first = 0
        events.append(("link", this, first, second, 0))
    answer = held
    if mutation == "eax_is_zero":
        answer = 0
    elif mutation == "eax_is_this":
        answer = this
    window = bytearray(pattern(WINDOW, (seed + 2) & 0x7F))
    if kind == 1:
        first, count = 4, ZEROED
        if mutation == "node_words_not_zeroed":
            count = 0
        elif mutation == "node_last_word_kept":
            count = ZEROED - 1
        elif mutation == "node_words_shifted":
            first = 8
        for index in range(first, first + 4 * count, 4):
            window[EDGE + index:EDGE + index + 4] = dword(0)
    ecx_out = this if (w0 or mutation == "ecx_not_zeroed") else 0
    scratch = pattern(SCRATCH, (seed + 3) & 0x7F)
    if mutation == "heap_written":
        scratch = scratch[:8] + b"\x00" + scratch[9:]
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp -= 4
    return {
        "events": tuple(events),
        "frame": frame_image(case, ebp_in, node, keep=mutation != "saved_ebp_word_missing"),
        "stack": stack_image((w0, w1, w2),
                             clobber=1 if mutation == "argument_word_clobbered" else None,
                             drop_return=mutation == "return_word_missing"),
        "window": bytes(window),
        "scratch": scratch,
        "eax": answer,
        "ebx": 0 if mutation == "ebx_not_kept" else ebx_in,
        "ecx": ecx_out,               # the XOR ECX,ECX, or the MOV ECX,EDI of the link
        "edx": edx_in,
        "esi": 0 if mutation == "esi_not_kept" else esi_in,   # POP ESI puts it back
        "edi": edi_in,
        "ebp": 0 if mutation == "ebp_not_restored" else ebp_in,
        "esp": esp,
    }


OBSERVABLES = ("events", "frame", "stack", "window", "scratch", "eax", "ebx",
               "ecx", "edx", "esi", "edi", "ebp", "esp")

MUTATIONS = ("alloc_not_called", "alloc_size_off_by_eight", "alloc_flag_bit_lost",
             "alloc_arg_order_swapped", "alloc_size_is_zero", "node_null_despite_alloc",
             "node_words_not_zeroed", "node_last_word_kept", "node_words_shifted",
             "link_not_called", "link_called_on_null_word", "link_arg_order_swapped",
             "link_arg_is_zero", "eax_is_zero", "eax_is_this", "ecx_not_zeroed",
             "esi_not_kept", "ebx_not_kept", "ebp_not_restored", "esp_off_by_four",
             "return_word_missing", "argument_word_clobbered",
             "saved_ebp_word_missing", "heap_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("frame", "stack", "window", "scratch"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if key == "events":
        for i in range(max(len(got), len(want))):
            left = got[i] if i < len(got) else None
            right = want[i] if i < len(want) else None
            if left != right:
                return f"{key}[{i}]: got={left!r} want={right!r}"
        return f"count got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rig = Rig(str(exe), mutation)
    rng = random.Random(seed)
    cases = fixed_cases()
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation, rig.node)
        for key in OBSERVABLES:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={case!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
        if got["esp"] != ESP_AFTER_RET:
            return (f"case {number} FUN_{FUNC:08x} left esp={got['esp']:08x} "
                    f"want={ESP_AFTER_RET:08x}")
    return None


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