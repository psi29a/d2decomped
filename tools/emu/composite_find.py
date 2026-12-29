# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's composite find FUN_005035f0 against a model written from its disassembly.

Run: cd tools/emu && ./.venv/bin/python composite_find.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 005035f0

    005035f0  TEST EAX,EAX                   ; EAX a pointer to the list's head word, EDX the mode ...
    005035f2  JNZ 0x00503613                 ; ... and ESI the weapon class code
    005035f4  PUSH 0x4b0                     ; a null pointer reports at line 0x4b0
    005035f9  CALL 0x00408090                ; `MOV EAX,[ESP]; RET`: its own return word, no word taken
    005035fe  PUSH EAX                       ; ... and that address itself (the next instruction)
    005035ff  PUSH 0x6cc837                  ; the report's file string, last of the three words
    00503604  CALL 0x00408a60                ; ... which this call takes two of; its caller drops three
    00503609  ADD ESP,0xc                    ; the line word goes with them
    0050360c  PUSH -0x1
    0050360e  CALL 0x00681e09                ; and the process ends there
    00503613  MOV EAX,dword ptr [EAX]        ; the head word of that list
    00503615  TEST EAX,EAX
    00503617  JZ 0x00503633                  ; an empty list answers nothing
    00503620  MOV ECX,dword ptr [EAX]        ; the node's cache entry ...
    00503622  CMP dword ptr [ECX + 0x4],EDX  ; ... its mode at +4 ...
    00503625  JNZ 0x0050362c
    00503627  CMP dword ptr [ECX + 0xc],ESI  ; ... and its weapon class code at +0xc
    0050362a  JZ 0x00503635                  ; both equal: that node is the answer
    0050362c  MOV EAX,dword ptr [EAX + 0x4]  ; else the next node ...
    0050362f  TEST EAX,EAX
    00503631  JNZ 0x00503620                 ; ... and on until one runs out
    00503633  XOR EAX,EAX                    ; nothing matched: the answer is null
    00503635  RET                            ; a node address, or null; nothing else is stored

(`Disasm 005035F0..00503640`, read on 2026-12-22; the next function starts at 0x503640. A node is
`FUN_00503640`'s eight-byte entry: `+0` its cache entry and `+4` the next node, pushed there at
0x50371b..0x503723 with `MOV EAX,[EBP+8]; MOV ECX,[EAX]; MOV [ESI+4],ECX; MOV [EAX],ESI`. That cache
entry is the 0x20-byte COF cache entry of `FUN_00503340` (names.tsv:1774). `XrefsTo 005035f0` lists three
callers, `FUN_00503640` at 0x503679, `FUN_00503a50` at 0x503ac4 and `FUN_00503ba0` at 0x503cbf; the
first passes `[EBP+8]`, which is `composite_set_look`'s four-byte block whose word it zeroes at
0x504fd6, and the second loads `[EDI+0xb8]` — that block, not a node. A null cache entry reads through
page 0, mapped here so those words are zeros: with both keys zero such a node matches. Nothing here is
compared against d2d: no counterpart in components/.)

The claim is that walk and its two keys, that an empty list answers null while a null pointer goes to the
report above instead, and what the function leaves in the registers. Observables: the three callees' own log, the whole arena
holding the list and its entries, the stack around `ESP`, seven registers and `ESP`. Fixed cases walk an
empty list, a match at the first node, three nodes of which two match on one key only and the last on
both, a null pointer and a node with a null cache entry. `--mutation-check` plants one defect at a time in the model:
`container_not_dereferenced`, `head_read_one_word_up`, `head_read_one_word_down`,
`entry_field_off_by_four`, `mode_field_off_by_four`, `class_field_off_by_four`, `class_test_dropped`,
`mode_test_dropped`, `match_when_the_keys_differ`, `null_entry_node_never_matches`,
`no_match_answers_the_head`, `chain_step_off_by_four`, `line_word_wrong`, `report_words_wrong`,
`report_takes_three_words`, `exit_word_not_minus_one`, `esi_clobbered`, `edx_clobbered`,
`arena_written` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import UC_PROT_ALL, x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x5035F0                          # EAX the list's head-word pointer; a bare RET after the walk
CALLER_ADDRESS = 0x408090                # `MOV EAX,[ESP]; RET`: answers its own return address
REPORT = 0x408A60                        # two words above it, and its caller drops three more
FATAL_EXIT = 0x681E09                    # the process ends on this call
LINE_WORD = 0x4B0                        # the line its null pointer reports at; its caller sees it
FILE_STRING = 0x6CC837                   # the report's file string, pushed last of the three
CALLER_RETURN = FUNC + 0xE               # FUN_00408090 answers the PUSH that follows its call
REPORT_RETURNS_TO = 0x503613             # where the exit's own return word points
REPORT_ANSWER = 0x5A1C0FEE               # what the hooked report hands back (nothing reads it)
MODE_OFF = 0x4                           # inside a cache entry: its mode ...
CLASS_OFF = 0xC                          # ... and its weapon class code
ENTRY_OFF = 0x0                          # inside a node: its cache entry ...
NEXT_OFF = 0x4                           # ... and the next node
NODE_SIZE = 8
ENTRY_SIZE = 0x20
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 2000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word; this function takes no stack word
ESP_AFTER_RET = SP_INIT                  # a bare RET puts it back where it was
STACK_DEPTH = 0x20                       # a window either side of that word
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def dword(value):
    return mask(value).to_bytes(4, "little")


ARENA_BASE = emu.HEAP + 0x100000         # the arena these cases plant ...
ARENA_SIZE = 0x4000
CONTAINER_OFF = 0x200                    # ... its one-word list head ...
NODES_OFF = 0x400                        # ... its nodes and ...
ENTRIES_OFF = 0x800                      # ... their cache entries
MAX_NODES = 8


def container_of(case):
    """The pointer the argument carries: that block, or null for the report path."""
    return mask(ARENA_BASE + CONTAINER_OFF) if case["container"] else 0


def nodes_of(case):
    """The addresses of its nodes, in list order; an empty list has none."""
    return [mask(ARENA_BASE + NODES_OFF + index * NODE_SIZE) for index in range(len(case["nodes"]))]


def entry_of(case, index):
    """That node's cache entry, or null when the case leaves it null."""
    if case["nodes"][index]["entry"] is None:
        return 0
    return mask(ARENA_BASE + ENTRIES_OFF + index * ENTRY_SIZE)


def arena_of(case):
    """The planted arena: pattern everywhere with the head word, its nodes and their entries over it."""
    image = bytearray(pattern(ARENA_SIZE, mask(case["seed"] + ARENA_BASE)))
    addresses = nodes_of(case)
    if case["container"]:
        image[CONTAINER_OFF: CONTAINER_OFF + 4] = dword(addresses[0] if addresses else 0)
    for index, node in enumerate(case["nodes"]):
        base = NODES_OFF + index * NODE_SIZE
        following = addresses[index + 1] if index + 1 < len(addresses) else 0
        image[base: base + NODE_SIZE] = dword(entry_of(case, index)) + dword(following)
        given = node["keys"]
        for field, value in enumerate(given):
            word = ENTRIES_OFF + index * ENTRY_SIZE + (MODE_OFF if field == 0 else CLASS_OFF)
            image[word: word + 4] = dword(value)
    return bytes(image)


def read_word(image, address):
    """That arena word; an address the mutant chains reach outside it reads as null."""
    offset = mask(address - ARENA_BASE)
    if offset >= ARENA_SIZE:
        return 0
    assert len(image[offset: offset + 4]) == 4
    return int.from_bytes(image[offset: offset + 4], "little")


def entry_word(image, entry, offset):
    """A cache entry's word; a null one reads page 0, which is zeros."""
    return 0 if entry == 0 else read_word(image, entry + offset)


def keys_of(case):
    """The two words it looks for."""
    mode, code = case["keys"]
    return mask(mode), mask(code)


def walk(case, mutation=None):
    """(the node it answers, ECX it leaves), null for none, and `None` for the report path."""
    image = arena_of(case)
    if not case["container"]:
        return None
    container = container_of(case)
    shift = {"head_read_one_word_up": 4, "head_read_one_word_down": -4}.get(mutation, 0)
    first = read_word(image, container + shift)
    node = container if mutation == "container_not_dereferenced" else first
    step = NEXT_OFF + (4 if mutation == "chain_step_off_by_four" else 0)
    entry_shift = NODE_SIZE if mutation == "entry_field_off_by_four" else 0
    mode_shift = 4 if mutation == "mode_field_off_by_four" else 0
    code_shift = 4 if mutation == "class_field_off_by_four" else 0
    wanted = keys_of(case)
    last_entry = incoming_of(case)["ecx"]       # ECX is the cache entry of the node last read
    while node:
        entry = read_word(image, node + ENTRY_OFF + entry_shift)
        last_entry = entry
        found = entry_word(image, entry, MODE_OFF + mode_shift) == wanted[0]
        matched = entry_word(image, entry, CLASS_OFF + code_shift) == wanted[1]
        if mutation == "class_test_dropped":
            matched = True
        if mutation == "mode_test_dropped":
            found = True
        if mutation == "match_when_the_keys_differ":
            found, matched = not found, not matched
        if mutation == "null_entry_node_never_matches" and entry == 0:
            node = read_word(image, node + step)
            continue
        if found and matched:
            return mask(node), mask(entry)
        node = read_word(image, node + step)
    answer = mask(container) if mutation == "no_match_answers_the_head" else 0
    return answer, mask(last_entry)


def stack_window(case, mutation=None):
    """The stack as this case plants it: pattern either side of the harness's return word."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    image[STACK_DEPTH: STACK_DEPTH + 4] = emu.RET_MAGIC.to_bytes(4, "little")
    if not case["container"]:
        # the four words those pushes leave, deepest last: the exit's return word and the report's two
        pushed = ((0x4, 0xFFFFFFFF), (0x8, REPORT_RETURNS_TO), (0xC, FILE_STRING),
                  (0x10, REPORT_RETURNS_TO - 0xA))
        for depth, word in pushed:
            image[STACK_DEPTH - depth: STACK_DEPTH - depth + 4] = dword(word)
    return bytes(image)


def events_of(case, mutation=None):
    """The three callees' own log; a null pointer is the only way in."""
    if case["container"]:
        return ()
    if mutation == "report_takes_three_words":
        report = (mask(FILE_STRING), mask(CALLER_RETURN), mask(LINE_WORD))
    elif mutation == "report_words_wrong":
        report = (mask(CALLER_RETURN), mask(FILE_STRING))
    else:
        report = (mask(FILE_STRING), mask(CALLER_RETURN))
    line = {"line_word_wrong": LINE_WORD + 4}.get(mutation, LINE_WORD)   # the word its caller pushed
    exit_word = 0 if mutation == "exit_word_not_minus_one" else 0xFFFFFFFF
    return (("caller", (mask(line),)), ("report", report), ("exit", (mask(exit_word),)))


def arena_image(case, mutation=None):
    """The arena after the call: nothing in it is stored over, unless the model says so."""
    image = bytearray(arena_of(case))
    if mutation == "arena_written":
        image[CONTAINER_OFF: CONTAINER_OFF + 4] = dword(0)
    return bytes(image)


def incoming_of(case):
    """The registers a caller leaves behind; this function stores none of its own."""
    low = case["seed"] & 0xFFFF
    mode, code = keys_of(case)
    return {"eax": container_of(case), "ebx": mask(0x2B000000 + low), "ecx": mask(0x43000000 + low),
            "edx": mode, "esi": code, "edi": mask(0x79000000 + low), "ebp": mask(0x7FFE0000 + low)}


def registers_of(case, mutation=None):
    """The registers it leaves: its own EAX answer and every other word as it came in."""
    outgoing = dict(incoming_of(case))
    if not case["container"]:
        outgoing["eax"] = REPORT_ANSWER                       # the report's own answer, unread
    else:
        answer, last_entry = walk(case, mutation)
        outgoing["eax"] = answer
        outgoing["ecx"] = last_entry                          # the cache entry of the node last read
    if mutation == "esi_clobbered":
        outgoing["esi"] = mask(0x6700DEAD + (case["seed"] & 0xFFFF))
    if mutation == "edx_clobbered":
        outgoing["edx"] = mask(0x5500BEEF + (case["seed"] & 0xFFFF))
    return {name: outgoing[name] for name in REGISTERS}


def esp_of(case, mutation=None):
    """ESP where the run stops: after a bare RET, or under the exit's own return word."""
    value = ESP_AFTER_RET if case["container"] else ENTRY_ESP - 8
    return mask(value - (4 if mutation == "esp_off_by_four" else 0))


def model(case, mutation=None):
    """The observables for that case."""
    return {"events": events_of(case, mutation),
            "arena": arena_image(case, mutation),
            "stack": stack_window(case, mutation),
            "registers": registers_of(case, mutation),
            "esp": esp_of(case, mutation)}


MUTATIONS = ("container_not_dereferenced", "head_read_one_word_up", "head_read_one_word_down",
             "entry_field_off_by_four", "mode_field_off_by_four", "class_field_off_by_four",
             "class_test_dropped", "mode_test_dropped", "match_when_the_keys_differ",
             "null_entry_node_never_matches", "no_match_answers_the_head", "chain_step_off_by_four",
             "line_word_wrong", "report_words_wrong", "report_takes_three_words",
             "exit_word_not_minus_one", "esi_clobbered", "edx_clobbered", "arena_written",
             "esp_off_by_four")

MODES = (0x6, 0x7, 0x1F)                 # keys the cases and their random ones draw from
CODES = (0x3, 0x5, 0x40)


class Fatal(Exception):
    """The report path ends the process at FUN_00681e09."""


class Rig:
    """One emulator; the three report callees hooked and the arena replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.mu.mem_map(0, 0x1000, UC_PROT_ALL)            # a null cache entry reads as zeros
        machine.hook(CALLER_ADDRESS, lambda current: self.on_caller_address(current), 0)
        machine.hook(REPORT, lambda current: self.on_report(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_fatal_exit(current), 0)

    def on_caller_address(self, machine):
        """The line its caller pushed; the real body answers its own return address."""
        self.events += (("caller", (mask(machine.arg(0)),)),)
        return mask(machine.r32(machine.mu.reg_read(UC_X86_REG_ESP)))

    def on_report(self, machine):
        """The two words that report was called with, lowest address first."""
        self.events += (("report", (mask(machine.arg(0)), mask(machine.arg(1)))),)
        return REPORT_ANSWER

    def on_fatal_exit(self, machine):
        """The word the process ends on."""
        raise Fatal(mask(machine.arg(0)))

    def plant(self, case):
        self.machine.mu.mem_write(ARENA_BASE, arena_of(case))
        self.machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, stack_window(case, None))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.plant(case)
        fatal = None
        try:
            machine.call(FUNC, limit=CALL_LIMIT,
                         regs={name: incoming_of(case)[name] for name in REGISTERS})
        except Fatal as error:
            fatal = error.args[0]

        events = self.events + (() if fatal is None else (("exit", (fatal,)),))
        return {"events": events,
                "arena": bytes(mu.mem_read(ARENA_BASE, ARENA_SIZE)),
                "stack": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "events":
        return f"got={found!r} want={want!r}"
    if key == "registers":
        for name in want:
            if found[name] != want[name]:
                return f"{name}: got={found[name]:#x} want={want[name]:#x}"
        return "the registers differ with no field naming it"
    if key == "esp":
        return f"got={found:#x} want={want:#x}"
    length = min(len(found), len(want))
    position = next((offset for offset in range(length) if found[offset] != want[offset]), -1)
    return (f"byte {position:#x}: got={found[position]:#02x} want={want[position]:#02x}"
            if position >= 0 else f"length got={len(found)} want={want}")


def case_of(seed, nodes, keys=(0x6, 0x3), container=True):
    """A list of those nodes and the two words looked for."""
    return {"seed": seed, "container": container, "nodes": list(nodes), "keys": tuple(keys)}


def node_with(mode, code):
    """One node: its cache entry carries those two words."""
    return {"entry": True, "keys": (mode, code)}


def fixed_cases():
    """An empty list, a first-node match, three nodes of which two match on one key only and the last on
    both, a null pointer and a node whose cache entry is null with both keys zero."""
    empty = case_of(1, [])
    first = case_of(2, [node_with(0x6, 0x3), node_with(0x7, 0x40), node_with(0x6, 0x5)])
    near = case_of(3, [node_with(0x6, 0x5), node_with(0x7, 0x40), node_with(0x6, 0x40)],
                   keys=(0x6, 0x40))
    null_pointer = case_of(4, [node_with(0x6, 0x3)], container=False)
    null_entry = case_of(5, [{"entry": None, "keys": (0, 0)}, node_with(0x7, 0x40)], keys=(0, 0))
    return (empty, first, near, null_pointer, null_entry)


def random_case(rng):
    """Any number of nodes, any of them matching and a null pointer now and then."""
    count = rng.randrange(0, MAX_NODES + 1)
    match = rng.randrange(count) if count else -1
    mode, code = rng.choice(MODES), rng.choice(CODES)
    nodes = []
    for index in range(count):
        keys = (mode, code) if index == match else (rng.choice(MODES), rng.choice(CODES))
        entry = None if rng.random() < 0.15 else True
        nodes.append({"entry": entry, "keys": keys})
    return case_of(rng.getrandbits(24), nodes, keys=(mode, code), container=rng.random() >= 0.2)


def describe_case(case):
    """One line naming the case's own inputs."""
    if not case["container"]:
        return "null list pointer"
    given = "{0:#x},{1:#x}".format(*case["keys"])
    parts = []
    for index, node in enumerate(case["nodes"]):
        words = "null" if node["entry"] is None else "{0:#x},{1:#x}".format(*node["keys"])
        parts.append(f"{index}:{words}")
    return f"keys={given} {' '.join(parts) or 'empty list'}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "arena", "stack", "registers", "esp"):
            if got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} {describe_case(case)} {key}: "
                        f"{describe(key, got[key], want[key])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=1000)
    parser.add_argument("--mutation-check", action="store_true")
    arguments = parser.parse_args()
    if arguments.count < 1:
        raise SystemExit("--count must be at least 1")
    exe = arguments.exe
    if exe is None:
        environment = os.environ.get("D2_GAME_EXE") or os.environ.get("D2D_GAME_EXE")
        exe = Path(environment) if environment else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    difference = check(rig, arguments.seed, arguments.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    fixed = len(fixed_cases())
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} composite_find "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()