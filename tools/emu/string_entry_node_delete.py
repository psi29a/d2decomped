# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_0060ffa0 of game.exe 1.14d, the teardown of a StringEntryNode: run the
stpl cleanup on the node then free it with its type tag, against a model written
from its disassembly.

Run: cd tools/emu && .venv/bin/python string_entry_node_delete.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_0060ffa0

`FUN_0060ffa0` is 34 bytes. `DumpBytes 0x60ffa0 0x60ffc0 32` on 2026-12-10:

    0060ffa0: 55 8b ec 56 8b 75 08 8b ce e8 32 eb ff ff 6a 00 6a fe 68 4c 36 74
    0060ffb0: 00 56 e8 93 26 e0 ff 5e 5d c2 04 00

    0060ffa0  PUSH EBP
    0060ffa1  MOV EBP,ESP
    0060ffa3  PUSH ESI
    0060ffa4  MOV ESI,dword ptr [EBP + 0x8]     ; the node
    0060ffa7  MOV ECX,ESI
    0060ffa9  CALL 0x0060eae0                   ; ignorelist_node_cleanup_2
    0060ffa e PUSH 0x0
    0060ffb0 PUSH -0x2
    0060ffb2 PUSH 0x74364c                      ; ".?AUStringEntryNode@@"
    0060ffb7 PUSH ESI
    0060ffb8 CALL 0x00412650                    ; SMemFree
    0060ffbd POP ESI
    0060ffbe POP EBP
    0060ffbf RET 0x4

So a cdecl function of one stack word, the node. It runs the stpl.h cleanup
`FUN_0060eae0` (`ignorelist_node_cleanup_2`, a copy of `FUN_0060ea10`: chat-
ignorelist.md "Node teardown") with the node in `ECX` and nothing else, throws
away whatever it returns, and then calls `SMemFree` (`FUN_00412650`,
source-list.md) with four stack words: the node, the tag pointer `0x74364c`,
`-2` and `0`. The string at `0x74364c` is `".?AUStringEntryNode@@"`, the same
tag shape the ignorelist teardowns in chat-ignorelist.md pass with `-2`, and
`0x60f610` (`stpl_bucket_array_free`) names the container as
`TSExplicitList<StringEntry>`. `SMemFree`'s result is the value this function
returns; nothing reads `EAX` between the two calls.

`XrefsTo 0x60ffa0` on 2026-12-10 lists one data reference, `006e62b4`, in a
region the gap map carries no function for, so the oracle runs the original code
and hooks both callees.

Observables: the two hooked calls in order, the registers at the return, the
0x20 bytes of the node and the stack windows under and above the entry `ESP`.
`--mutation-check` plants one defect at a time in the model: the cleanup call
(`cleanup_call_skipped`, `cleanup_answer_used`, `cleanup_ecx_is_incoming`,
`cleanup_esp_delta_zero`, `cleanup_return_site_zero`), the free call
(`free_call_skipped`, `free_node_is_incoming_eax`, `free_tag_is_zero`,
`free_flag_is_minus_one`, `free_fourth_word_is_one`, `free_args_reversed`,
`free_esp_delta_zero`, `free_return_site_zero`), the answer (`free_answer_
ignored`, `eax_is_zero`), the registers (`ecx_is_incoming`, `esi_not_restored`,
`ebp_not_restored`, `edx_clobbered`, `ebx_clobbered`, `edi_clobbered`), the
memory (`node_window_written`, `below_written`, `above_written`,
`saved_registers_missing`) and an `ESP` off by four or by eight.

`d2d` has no counterpart of this teardown (not compared).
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
FUNC = 0x0060FFA0
NAME = "string_entry_node_delete"
CLEANUP = 0x0060EAE0                        # ignorelist_node_cleanup_2
FREE = 0x00412650                           # SMemFree
TAG = 0x0074364C                            # the node's type tag
TAG_TEXT = b".?AUStringEntryNode@@"
CLEANUP_RETURN_SITE = 0x0060FFAE            # the word the first CALL pushes
FREE_RETURN_SITE = 0x0060FFBD               # the word the second CALL pushes
FLAG = -2 & 0xFFFFFFFF                      # the third word of the free
LAST_WORD = 0                               # the fourth word of the free
NODE = emu.HEAP + 0xC000                    # the node the stack word points at
NODE_WINDOW = 0x20
STOCK = ((FUNC, "558bec568b75088bcee832ebffff6a006afe684c36740056e89326e0ff"
                 "5e5dc20400", "body"),)
M32 = 0xFFFFFFFF
CALL_LIMIT = 1000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                     # one stack word on entry
ESP_AFTER_RET = ENTRY_ESP + 8               # RET 0x4
CLEANUP_DELTA = -12                         # EBP, ESI then the return word
FREE_DELTA = -28                            # the four words, then the return word
INITIAL = 0x33330000                        # what the node's first dword holds
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """A block with no zero byte in it, so a stored 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & M32)


def incoming_of(seed):
    """The registers the thunk is entered with; the node is the stack word and
    the rest one distinct value each so a dropped one shows."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low, "ecx": 0x3C000000 + low,
            "edx": 0x4D000000 + low, "esi": 0x5E000000 + low,
            "edi": 0x6F000000 + low, "ebp": 0x7FFE0000 + low}


def node_of(seed):
    """The 0x20 bytes of the node as they go in."""
    block = bytearray(pattern(NODE_WINDOW, seed))
    block[0:4] = dword(INITIAL + (seed & 0xFFFF))
    block[4:8] = dword(0x44550000 + (seed & 0xFFFF))
    return bytes(block)


def cleanup_event(seed, cleanup_answer, mutation):
    """The record of the hooked cleanup, from the case inputs alone."""
    site, delta = CLEANUP_RETURN_SITE, CLEANUP_DELTA
    ecx = NODE
    if mutation == "cleanup_esp_delta_zero":
        delta = 0
    if mutation == "cleanup_return_site_zero":
        site = 0
    if mutation == "cleanup_ecx_is_incoming":
        ecx = incoming_of(seed)["ecx"]
    return ("cleanup", site, delta, ecx, cleanup_answer)


def free_words(seed, mutation):
    """The four stack words the free is entered with, in order."""
    words = [NODE, TAG, FLAG, LAST_WORD]
    if mutation == "free_node_is_incoming_eax":
        words[0] = incoming_of(seed)["eax"]
    if mutation == "free_tag_is_zero":
        words[1] = 0
    if mutation == "free_flag_is_minus_one":
        words[2] = M32
    if mutation == "free_fourth_word_is_one":
        words[3] = 1
    if mutation == "free_args_reversed":
        words = list(reversed(words))
    return tuple(words)


def free_event(seed, free_answer, mutation):
    """The record of the hooked free, from the case inputs alone."""
    site, delta = FREE_RETURN_SITE, FREE_DELTA
    if mutation == "free_esp_delta_zero":
        delta = 0
    if mutation == "free_return_site_zero":
        site = 0
    return ("free", site, delta) + free_words(seed, mutation) + (free_answer,)


def fixed_cases():
    """(seed, cleanup answer, free answer): five entry states."""
    return ((0, 0, 0), (1, 0x77, 1), (2, 1, 0x2A), (3, M32, 0x80000000),
            (4, 0x12345678, 0xDEADBEEF))


def random_case(rng):
    """A seed and two answers of their own."""
    return (rng.getrandbits(24), rng.getrandbits(32), rng.getrandbits(32))


def model(case, mutation):
    """What the thunk should do, from the disassembly and the case inputs only:
    clean the node up, then free it with its tag and return what the free gave
    back."""
    (seed, cleanup_answer, free_answer) = case
    incoming = incoming_of(seed)
    registers = {name: incoming[name] for name in REGISTERS}
    if mutation == "eax_is_zero":
        registers["eax"] = 0
    elif mutation == "free_answer_ignored":
        registers["eax"] = 0
    elif mutation == "cleanup_answer_used":
        registers["eax"] = cleanup_answer
    else:
        registers["eax"] = free_answer
    # MOV ECX,ESI is not put back, and the hooked cleanup leaves ECX alone, so
    # the node survives in ECX to the return.
    if mutation == "ecx_is_incoming":
        registers["ecx"] = incoming["ecx"]
    else:
        registers["ecx"] = NODE
    if mutation == "esi_not_restored":
        registers["esi"] = 0
    if mutation == "ebp_not_restored":
        registers["ebp"] = 0
    for name in ("edx", "ebx", "edi"):
        if mutation == name + "_clobbered":
            registers[name] = 0
    events = []
    if mutation != "cleanup_call_skipped":
        events.append(cleanup_event(seed, cleanup_answer, mutation))
    if mutation != "free_call_skipped":
        events.append(free_event(seed, free_answer, mutation))
    below = bytearray(pattern(STACK_WINDOW, seed))
    below[4:8] = dword(FREE_RETURN_SITE)
    below[8:12] = dword(NODE)
    below[12:16] = dword(TAG)
    below[16:20] = dword(FLAG)
    below[20:24] = dword(LAST_WORD)
    below[24:28] = dword(incoming["esi"])
    below[28:32] = dword(incoming["ebp"])
    if mutation == "saved_registers_missing":
        below[24:32] = pattern(STACK_WINDOW, seed)[24:32]
    below = bytes(below)
    above = dword(emu.RET_MAGIC) + dword(NODE) + pattern(STACK_WINDOW, seed)[8:]
    if mutation == "below_written":
        below = dword(0) + below[4:]
    if mutation == "above_written":
        above = dword(0) + above[4:]
    node = node_of(seed)
    if mutation == "node_window_written":
        node = pattern(NODE_WINDOW, seed)
    esp = ESP_AFTER_RET
    if mutation == "esp_off_by_four":
        esp = ENTRY_ESP + 4
    if mutation == "esp_off_by_eight":
        esp = ENTRY_ESP
    return {"events": tuple(events), "esp": esp, "node": node,
            "below": below, "above": above, **registers}


OBSERVABLES = ("events", "esp", "node", "below", "above",
               "eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")

MUTATIONS = ("cleanup_call_skipped", "cleanup_answer_used", "cleanup_ecx_is_incoming",
             "cleanup_esp_delta_zero", "cleanup_return_site_zero", "free_call_skipped",
             "free_node_is_incoming_eax", "free_tag_is_zero", "free_flag_is_minus_one",
             "free_fourth_word_is_one", "free_args_reversed", "free_esp_delta_zero",
             "free_return_site_zero", "free_answer_ignored", "eax_is_zero",
             "ecx_is_incoming", "esi_not_restored", "ebp_not_restored",
             "edx_clobbered", "ebx_clobbered", "edi_clobbered", "node_window_written",
             "below_written", "above_written", "saved_registers_missing",
             "esp_off_by_four", "esp_off_by_eight")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key in ("below", "above", "node"):
        for i in range(min(len(got), len(want))):
            if got[i] != want[i]:
                return (f"first difference at +0x{i:x}: got=0x{got[i]:02x} "
                        f"want=0x{want[i]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator with both callees hooked; each case refills the windows."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        for at, stock, what in STOCK:
            want = bytes.fromhex(stock)
            if bytes(machine.read(at, len(want))) != want:
                raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(want)} "
                                 f"{what} bytes the oracle rebuilds")
        want = TAG_TEXT + b"\x00"
        if bytes(machine.read(TAG, len(want))) != want:
            raise SystemExit(f"0x{TAG:08x} does not carry the tag {TAG_TEXT!r}")
        machine.hook(CLEANUP, self.on_cleanup, 0)
        machine.hook(FREE, self.on_free, 4)
        self.cleanup_answer = 0
        self.free_answer = 0
        self.events = ()

    def on_cleanup(self, machine):
        """The hooked cleanup: record how it is entered with, then answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("cleanup", machine.r32(esp), esp - ENTRY_ESP,
                         mu.reg_read(UC_X86_REG_ECX), self.cleanup_answer),)
        return self.cleanup_answer

    def on_free(self, machine):
        """The hooked free: record its four words, then answer."""
        mu = machine.mu
        esp = mu.reg_read(UC_X86_REG_ESP)
        self.events += (("free", machine.r32(esp), esp - ENTRY_ESP,
                         machine.r32(esp + 4), machine.r32(esp + 8),
                         machine.r32(esp + 12), machine.r32(esp + 16),
                         self.free_answer),)
        return self.free_answer

    def run(self, case):
        """(seed, cleanup answer, free answer): run the thunk and read back what
        it left."""
        (seed, cleanup_answer, free_answer) = case
        machine = self.machine
        mu = machine.mu
        incoming = incoming_of(seed)
        self.cleanup_answer = cleanup_answer
        self.free_answer = free_answer
        self.events = ()
        mu.mem_write(NODE, node_of(seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        machine.call(FUNC, NODE, limit=CALL_LIMIT,
                     regs=dict((name, incoming[name]) for name in REGISTERS))
        result = {"events": self.events, "esp": mu.reg_read(UC_X86_REG_ESP),
                  "eip": mu.reg_read(UC_X86_REG_EIP),
                  "node": bytes(mu.mem_read(NODE, NODE_WINDOW)),
                  "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                             STACK_WINDOW)),
                  "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW))}
        result.update(dict((name, mu.reg_read(getattr(x86_const,
                                                      "UC_X86_REG_" + name.upper())))
                           for name in REGISTERS))
        return result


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
                return (f"case {number} FUN_{FUNC:08x} seed=0x{case[0]:08x} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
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
    print(f"ok: {args.count} cases for FUN_{FUNC:08x} {NAME} ({fixed} of them fixed)")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(exe, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())