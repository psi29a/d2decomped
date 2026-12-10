# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x609200 node chain callback walk of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python node_chain_callback_walk.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00609200

`FUN_00609200` (77 bytes, 0x609200..0x60924c) is a fastcall on a chain head in
`ECX` with a callback in `EDX` and one stack word. It answers nothing. A null
head runs the internal error path at line `0x19c`; otherwise it reads the first
node at `[head + 0x18]` and calls the callback on each node, fastcall on the
node in `ECX` with the stack word in `EDX`, until the callback answers 0 or the
node's next at `[node + 0xc]` is null.

    00609200  PUSH EBP
    00609201  MOV EBP,ESP
    00609203  TEST ECX,ECX
    00609205  PUSH EDI
    00609206  MOV EDI,EDX                    ; the callback
    00609208  JNZ 0x00609229
    0060920a  PUSH 0x19c                     ; the line
    0060920f  CALL 0x00408090                ; the call site
    00609214  PUSH EAX
    00609215  PUSH 0x6cc837                  ; the empty file name
    0060921a  CALL 0x00408a60                ; the diagnostic
    0060921f  ADD ESP,0xc
    00609222  PUSH -0x1
    00609224  CALL 0x00681e09                ; the fatal exit
    00609229  MOV ECX,dword ptr [ECX + 0x18] ; the first node
    0060922c  TEST ECX,ECX
    0060922e  JZ 0x00609248
    00609230  PUSH EBX
    00609231  MOV EBX,dword ptr [EBP + 0x8]  ; the stack word
    00609234  PUSH ESI
    00609235  MOV ESI,dword ptr [ECX + 0xc]  ; the next node
    00609238  MOV EDX,EBX
    0060923a  CALL EDI                       ; fastcall on the node
    0060923c  TEST EAX,EAX
    0060923e  JZ 0x00609246
    00609240  TEST ESI,ESI
    00609242  MOV ECX,ESI
    00609244  JNZ 0x00609235
    00609246  POP ESI
    00609247  POP EBX
    00609248  POP EDI
    00609249  POP EBP
    0060924a  RET 0x4

The two `PUSH`es run once, before the loop, so the back edge to `0x609235` keeps
them. `ESI` holds the next node while the callback runs, which is why the walk
can end on a null next without a second test. `XrefsTo 0x609200` on 2026-12-10
lists no reference. The observables are the callback calls with their words, the
head, the nodes, the seven registers, `ESP`, the 0x20 bytes below and at the
entry `ESP` and a guard buffer. `--mutation-check` plants one defect at a time in
the model and requires each of them to be caught. Checks game.exe only.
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
                               UC_X86_REG_ESI, UC_X86_REG_EIP, UC_X86_REG_ESP)

import emu

FUNC = 0x609200
NAME = "node_chain_callback_walk"
LINE = 0x19C                                # the line the error path pushes
ADDRESS_CALL = 0x408090                     # FUN_00408090, hands back its call site
REPORT = 0x408A60                           # FUN_00408a60, the diagnostic
TEXT = 0x6CC837                             # DAT_006cc837, the empty file name
OTHER_TEXT = emu.HEAP + 0x80000             # a stand-in the model can claim instead
FATAL_EXIT = 0x681E09                       # FUN_00681e09, exit(-1)
SITE = 0x609214                             # the address FUN_00408090 hands back
REPORT_RETURN = 0x60921F                    # the address the diagnostic CALL left
EXIT_RETURN = 0x609229                      # the address the exit CALL left
CALL_RET_WORD = 0x60923C                    # the address the CALL EDI left
CALLBACK = emu.STUB + 0x8000                # a slot the oracle answers from
HEAD = emu.HEAP + 0x100000                  # the chain head ECX holds
HEAD_SIZE = 0x40
HEAD_NEXT = 0x18                            # the first node inside the head
NODES = emu.HEAP + 0x300000                 # the node area
NODE_SIZE = 0x20
NODE_COUNT = 9
NODE_NEXT = 0xC                             # the next node inside a node
GUARD = emu.HEAP + 0x40000                  # a buffer the entry must not touch
GUARD_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
STOCK = bytes.fromhex("558bec"            # PUSH EBP, MOV EBP,ESP
                      "85c9"              # TEST ECX,ECX
                      "57"                # PUSH EDI
                      "8bfa"              # MOV EDI,EDX
                      "751f"              # JNZ 0x609229
                      "689c010000"        # PUSH 0x19c
                      "e87ceedfff"        # CALL FUN_00408090
                      "50"                # PUSH EAX
                      "6837c86c00"        # PUSH 0x6cc837
                      "e841f8dfff"        # CALL FUN_00408a60
                      "83c40c"            # ADD ESP,0xc
                      "6aff"              # PUSH -0x1
                      "e8e08b0700"        # CALL FUN_00681e09
                      "8b4918"            # MOV ECX,[ECX+0x18]
                      "85c9"              # TEST ECX,ECX
                      "7418"              # JZ 0x609248
                      "53"                # PUSH EBX
                      "8b5d08"            # MOV EBX,[EBP+0x8]
                      "56"                # PUSH ESI
                      "8b710c"            # MOV ESI,[ECX+0xc]
                      "8bd3"              # MOV EDX,EBX
                      "ffd7"              # CALL EDI
                      "85c0"              # TEST EAX,EAX
                      "7406"              # JZ 0x609246
                      "85f6"              # TEST ESI,ESI
                      "8bce"              # MOV ECX,ESI
                      "75ef"              # JNZ 0x609235
                      "5e"                # POP ESI
                      "5b"                # POP EBX
                      "5f"                # POP EDI
                      "5d"                # POP EBP
                      "c20400")           # RET 0x4
assert len(STOCK) == 0x60924D - FUNC, f"STOCK is {len(STOCK)} bytes"
MASK = 0xFFFFFFFF
CALL_LIMIT = 20000
STACK_WINDOW = 0x20
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 8                   # the return word plus one word
ESP_AFTER_RET = ENTRY_ESP + 4 + 4         # RET 0x4 pops the return and the word
ARG_VALUE = 4                             # ENTRY_ESP + 0x4, the stack word
SAVED_EBP = 0x1C                          # ENTRY_ESP - 0x4
SAVED_EDI = 0x18                          # ENTRY_ESP - 0x8
SAVED_EBX = 0x14                          # ENTRY_ESP - 0xc
SAVED_ESI = 0x10                          # ENTRY_ESP - 0x10
CALL_RET = 0xC                            # ENTRY_ESP - 0x14, the CALL EDI word
EXIT_WORD = 0x14                          # ENTRY_ESP - 0xc, the PUSH -0x1 word
EXIT_RET = 0x10                           # ENTRY_ESP - 0x10, the exit CALL's word
TEXT_WORD = 0xC                           # ENTRY_ESP - 0x14, the file name
REPORT_RET = 0x8                          # ENTRY_ESP - 0x18, the diagnostic's word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")
ENTRY_REGISTERS = ("eax", "ebx", "esi", "edi", "ebp")   # what regs supplies
REGISTER = {"eax": UC_X86_REG_EAX, "ebx": UC_X86_REG_EBX, "ecx": UC_X86_REG_ECX,
            "edx": UC_X86_REG_EDX, "esi": UC_X86_REG_ESI, "edi": UC_X86_REG_EDI,
            "ebp": UC_X86_REG_EBP}


class Fatal(Exception):
    """Raised inside the FUN_00681e09 hook, which the real code does not pass."""


def pattern(size, seed):
    """A block with no zero byte in it, so a written 0 shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


def dword(value):
    return struct.pack("<I", value & MASK)


def incoming_of(seed):
    """The five registers the entry sees beyond ECX and EDX."""
    low = seed & 0xFFFF
    return {"eax": 0x1A000000 + low, "ebx": 0x2B000000 + low,
            "esi": 0x5E000000 + low, "edi": 0x6F000000 + low,
            "ebp": 0x7FFE0000 + low}


def text_of(mutation):
    return OTHER_TEXT if mutation == "text_is_not_empty" else TEXT


def node_at(index):
    return NODES + index * NODE_SIZE


def next_of(index, total):
    """The word a node's +0xc holds: the next node, or 0 past the last one."""
    return node_at(index + 1) if index + 1 < total else 0


def fixed_cases():
    """Five shapes: a null head, an empty chain, a full walk, a walk stopped on
    the second node and a walk stopped on the only node."""
    return [(True, 3, None, 0x55, 111),
            (False, 0, None, 0x66, 112),
            (False, 3, None, 0x77, 113),
            (False, 3, 1, 0x88, 114),
            (False, 1, 0, 0x99, 115)]


def random_case(rng):
    """The null head, the chain length, the stopping index, the word and the
    seed."""
    return (rng.randrange(8) == 0, rng.randrange(6),
            rng.choice((None, None, 0, 1, 2, 3, 5)), rng.getrandbits(32),
            rng.getrandbits(24))


def head_of(case):
    """The head buffer: the first node at +0x18 and the pattern elsewhere."""
    (head_null, count, stop, value, seed) = case
    image = bytearray(pattern(HEAD_SIZE, seed))
    first = 0 if (head_null or count <= 0) else node_at(0)
    image[HEAD_NEXT:HEAD_NEXT + 4] = dword(first)
    return bytes(image)


def nodes_of(case):
    """The node area: each node's +0xc holds the next one, the last a null."""
    (head_null, count, stop, value, seed) = case
    image = bytearray(pattern(NODE_SIZE * NODE_COUNT, seed))
    for index in range(max(0, count)):
        image[index * NODE_SIZE + NODE_NEXT:
              index * NODE_SIZE + NODE_NEXT + 4] = dword(next_of(index, count))
    return bytes(image)


def walk_of(case, mutation):
    """The callback calls, the node `ECX` holds when the walk ends and the answer
    the callback gave last. `None` for the answer means the walk made no call.
    `ECX` keeps the node the callback last ran on when the callback answers 0,
    and 0 when the chain ran out, because `MOV ECX,ESI` only runs past a non-zero
    answer."""
    (head_null, count, stop, value, seed) = case
    total = max(0, count)
    if mutation == "first_node_is_skipped":
        order = list(range(1, total))
    elif mutation == "chain_is_reversed":
        order = list(range(total))[::-1]
    else:
        order = list(range(total))
    if mutation == "last_node_still_has_a_next":
        order = order + [total]
    if mutation == "stop_is_ignored":
        stop = None
    if mutation == "stop_is_off_by_one" and stop is not None:
        stop = stop + 1
    calls = []
    end = 0
    answer = None
    for index in order:
        node = HEAD if mutation == "callback_node_is_not_walked" else node_at(index)
        argument = 0 if mutation == "callback_argument_is_not_the_value" else value
        calls.append(("call", (node, argument)))
        answer = 0 if (stop is not None and index == stop) else 1
        if answer == 0:
            end = node
            break
    if mutation == "callback_call_missing":
        calls = []
    return tuple(calls), end, answer


def error_model(case, mutation):
    """What a null head leaves: the three error path calls, the words they left
    and the registers at the exit."""
    (head_null, count, stop, value, seed) = case
    incoming = incoming_of(seed)
    registers = dict(incoming)
    registers["ecx"] = 0                  # the null head the entry was handed
    registers["edx"] = CALLBACK           # the callback the entry was handed
    registers["edi"] = CALLBACK           # MOV EDI,EDX ran, and the path has no POP EDI
    registers["eax"] = 0                  # the diagnostic answers 0, then the exit
    registers["ebp"] = ENTRY_ESP - 4      # MOV EBP,ESP, and the path has no POP
    calls = []
    if mutation != "address_call_missing":
        calls.append(("address", (SITE,)))
    if mutation != "report_call_missing":
        line = LINE
        if mutation == "line_is_plus_one":
            line = LINE + 1
        if mutation == "line_is_not_0x19c":
            line = LINE + 2
        calls.append(("report", (text_of(mutation), SITE, line)))
    if mutation != "exit_call_missing":
        calls.append(("exit", (0 if mutation == "exit_word_is_not_minus_one"
                               else MASK,)))
    below = bytearray(pattern(STACK_WINDOW, seed))
    if mutation != "saved_ebp_missing":
        below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
    if mutation != "saved_edi_missing":
        below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
    below[EXIT_WORD:EXIT_WORD + 4] = dword(
        0 if mutation == "exit_word_is_not_minus_one" else MASK)
    below[EXIT_RET:EXIT_RET + 4] = dword(EXIT_RETURN)
    below[TEXT_WORD:TEXT_WORD + 4] = dword(text_of(mutation))
    below[REPORT_RET:REPORT_RET + 4] = dword(REPORT_RETURN)
    return {"calls": tuple(calls), "ended": "exit", "registers": registers,
            "esp": ENTRY_ESP - 0x10, "below": bytes(below)}


def model(case, mutation=None):
    """What the entry should leave: the calls, the two buffers, the registers,
    `ESP` and the two stack windows."""
    (head_null, count, stop, value, seed) = case
    incoming = incoming_of(seed)
    if head_null and mutation != "head_null_runs_on":
        shared = error_model(case, mutation)
    else:
        registers = dict(incoming)
        calls, end, answer = walk_of(case, mutation)
        registers["eax"] = incoming["eax"] if answer is None else answer
        registers["edx"] = value if calls else CALLBACK
        registers["ecx"] = end
        below = bytearray(pattern(STACK_WINDOW, seed))
        if mutation != "saved_ebp_missing":
            below[SAVED_EBP:SAVED_EBP + 4] = dword(incoming["ebp"])
        if mutation != "saved_edi_missing":
            below[SAVED_EDI:SAVED_EDI + 4] = dword(incoming["edi"])
        if calls:
            if mutation != "saved_ebx_missing":
                below[SAVED_EBX:SAVED_EBX + 4] = dword(incoming["ebx"])
            if mutation != "saved_esi_missing":
                below[SAVED_ESI:SAVED_ESI + 4] = dword(incoming["esi"])
            if mutation != "callback_return_word_missing":
                below[CALL_RET:CALL_RET + 4] = dword(CALL_RET_WORD)
        esp = ENTRY_ESP + 12 if mutation == "ret_is_not_8" else ESP_AFTER_RET
        shared = {"calls": calls, "ended": "return", "registers": registers,
                  "esp": esp, "below": bytes(below)}
    for name in REGISTERS:
        if mutation == f"{name}_clobbered":
            shared["registers"][name] = 0
    head = head_of(case)
    nodes = nodes_of(case)
    if mutation == "head_written":
        head = b"\x00" * 4 + head[4:]
    if mutation == "nodes_written":
        nodes = b"\x00" * 4 + nodes[4:]
    shared["head"] = head
    shared["nodes"] = nodes
    shared["above"] = above_of(case, mutation)
    shared["guard"] = guard_of(case, mutation)
    return shared


def above_of(case, mutation):
    """The 0x20 bytes at the entry ESP: the return word and the stack word."""
    (head_null, count, stop, value, seed) = case
    above = bytearray(pattern(STACK_WINDOW, seed))
    if mutation == "return_word_written":
        above[0:4] = dword(0)
    else:
        above[0:4] = dword(emu.RET_MAGIC)
    above[ARG_VALUE:ARG_VALUE + 4] = dword(value)
    if mutation == "above_word_written":
        above[8:12] = dword(0)
    return bytes(above)


def guard_of(case, mutation):
    """The guard buffer, which the entry must leave alone."""
    guard = pattern(GUARD_SIZE, case[4])
    if mutation == "guard_written":
        guard = b"\x00" * 4 + guard[4:]
    return bytes(guard)


MUTATIONS = ("head_null_runs_on", "first_node_is_skipped", "chain_is_reversed",
             "last_node_still_has_a_next", "stop_is_ignored", "stop_is_off_by_one",
             "callback_call_missing", "callback_argument_is_not_the_value",
             "callback_node_is_not_walked", "address_call_missing",
             "report_call_missing", "exit_call_missing", "line_is_not_0x19c",
             "line_is_plus_one", "text_is_not_empty", "exit_word_is_not_minus_one",
             "eax_clobbered", "ebx_clobbered", "ecx_clobbered", "edx_clobbered",
             "esi_clobbered", "edi_clobbered", "ebp_clobbered", "saved_ebp_missing",
             "saved_edi_missing", "saved_ebx_missing", "saved_esi_missing",
             "callback_return_word_missing", "ret_is_not_8", "above_word_written",
             "return_word_written", "head_written", "nodes_written",
             "guard_written")


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "registers":
        for name in want:
            if got[name] != want[name]:
                return (f"{name}: got=0x{got[name]:08x} want=0x{want[name]:08x}")
        return "registers differ but no field does"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    if isinstance(got, bytes) and isinstance(want, bytes):
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return (f"first difference at +0x{index:x}: got=0x{got[index]:02x} "
                        f"want=0x{want[index]:02x} (length {len(got)}/{len(want)})")
        return f"length got={len(got)} want={len(want)}"
    return f"got={got!r} want={want!r}"


class Rig:
    """One emulator running the entry with the callback and the three error-path
    callees hooked and the head, the nodes and the guard the case seeds."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        if bytes(machine.read(FUNC, len(STOCK))) != STOCK:
            raise SystemExit(f"FUN_{FUNC:08x} does not carry the {len(STOCK)} body "
                             f"bytes the oracle rebuilds")
        self.calls = []
        self.exit_esp = 0
        self.stop = None
        machine.slots[CALLBACK] = ("callback", self.on_callback)
        machine.hook(ADDRESS_CALL, self.on_address, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(FATAL_EXIT, self.on_exit, 0)

    def on_callback(self, current):
        """The callback is a fastcall on the node in ECX with the word in EDX."""
        mu = current.mu
        self.calls.append(("call", (mu.reg_read(UC_X86_REG_ECX),
                                    mu.reg_read(UC_X86_REG_EDX))))
        index = len(self.calls) - 1
        answer = 0 if (self.stop is not None and index == self.stop) else 1
        return (answer, 0)

    def on_address(self, current):
        """FUN_00408090: four bytes that hand back the address their CALL left."""
        site = current.r32(current.mu.reg_read(UC_X86_REG_ESP))
        self.calls.append(("address", (site,)))
        return site

    def on_report(self, current):
        """FUN_00408a60: the file name, the call site and the line, and 0."""
        self.calls.append(("report", tuple(current.arg(index)
                                           for index in range(3))))
        return 0

    def on_exit(self, current):
        """FUN_00681e09: the fatal exit, which the real code does not pass."""
        self.exit_esp = current.mu.reg_read(UC_X86_REG_ESP)
        self.calls.append(("exit", (current.arg(0),)))
        raise Fatal(current.arg(0))

    def run(self, case):
        """(the null head, the chain length, the stopping index, the word, the
        seed)."""
        machine = self.machine
        mu = machine.mu
        (head_null, count, stop, value, seed) = case
        incoming = incoming_of(seed)
        self.calls = []
        self.exit_esp = 0
        self.stop = stop
        mu.mem_write(HEAD, head_of(case))
        mu.mem_write(NODES, nodes_of(case))
        mu.mem_write(GUARD, pattern(GUARD_SIZE, seed))
        mu.mem_write(ENTRY_ESP - STACK_WINDOW, pattern(STACK_WINDOW, seed))
        mu.mem_write(ENTRY_ESP, pattern(STACK_WINDOW, seed))
        ended = "return"
        try:
            machine.call(FUNC, value, limit=CALL_LIMIT,
                         ecx=0 if head_null else HEAD, edx=CALLBACK,
                         regs=dict((name, incoming[name])
                                   for name in ENTRY_REGISTERS))
        except Fatal:
            ended = "exit"
        return {"calls": tuple(self.calls), "ended": ended,
                "head": bytes(mu.mem_read(HEAD, HEAD_SIZE)),
                "nodes": bytes(mu.mem_read(NODES, NODE_SIZE * NODE_COUNT)),
                "registers": dict((name, mu.reg_read(REGISTER[name]))
                                  for name in REGISTERS),
                "esp": (self.exit_esp if ended == "exit" else
                        mu.reg_read(UC_X86_REG_ESP)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_WINDOW,
                                           STACK_WINDOW)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_WINDOW)),
                "guard": bytes(mu.mem_read(GUARD, GUARD_SIZE))}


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
        for key in want:
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} head_null={case[0]} "
                        f"count={case[1]} stop={case[2]} "
                        f"{key}: {describe(key, got[key], want[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if got["ended"] != "exit" and eip != emu.RET_MAGIC:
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