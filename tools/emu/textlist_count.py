# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's text-list count FUN_004fbe90 against a model written from its
disassembly.

Run: cd tools/emu && ./.venv/bin/python textlist_count.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 004fbe90

    004fbe90  TEST EAX,EAX                   ; the control block comes in EAX ...
    004fbe92  JNZ 0x004fbeb3
    004fbe94  PUSH 0x393                     ; ... a null one reports at line 0x393
    004fbe99  CALL 0x00408090                ; `MOV EAX,[ESP]; RET`: its own return word, no word taken
    004fbe9e  PUSH EAX
    004fbe9f  PUSH 0x6cc837
    004fbea4  CALL 0x00408a60                ; the report; its caller then drops three words
    004fbea9  ADD ESP,0xc
    004fbeac  PUSH -0x1
    004fbeae  CALL 0x00681e09                ; and the process ends there
    004fbeb3  CMP dword ptr [EAX],0x4        ; kind 4 or not
    004fbeb6  JZ 0x004fbebf
    004fbeb8  PUSH 0x394                     ; any other kind reports at line 0x394 ...
    004fbebd  JMP 0x004fbe99                 ; ... and joins that same report above
    004fbebf  MOV ECX,[EAX + 0x50]           ; the head of its list
    004fbec2  XOR EAX,EAX
    004fbec4  TEST ECX,ECX
    004fbec6  JZ 0x004fbed2                  ; an empty list answers nothing
    004fbec8  MOV ECX,[ECX + 0x1c]           ; the next node ...
    004fbece  ADD EAX,0x1                    ; ... counted, and so is the load that finds the end
    004fbece  TEST ECX,ECX
    004fbed0  JNZ 0x004fbec8
    004fbed2  RET                            ; EAX that count; nothing else is stored

(`Disasm 004FBE90..004FBF00`, read on 2026-12-21; the next function starts at 0x4fbee0. The kind
field is a dword at +0, the list head at +0x50 and each node's next at +0x1c. `FUN_00408090` was read
the same day: two instructions, `MOV EAX,[ESP] / RET`, so it takes no word and answers its own return
address; the report at 0x6cc837 therefore receives three words — the line number, that address and the
string. `XrefsTo 004fbe90` lists one caller, `FUN_004fc9b0` at 0x4fcb9d.)

The walk is the claim: a null list answers 0 and every load of a next pointer counts, the last one
being the load that finds the end. The three report callees are hooked (the exit's hook stops the run
where game.exe ends its process), so both error lines, the report's three words and its -1 are read
rather than assumed; nothing in this function stores anywhere. Observables: those events, the control
block and the node area whole, the stack below and above the entry `ESP`, seven registers and `ESP`.
Fixed cases walk an empty list, a one-link chain, a three-link chain, a null control block and a
control whose kind is not 4. `--mutation-check` plants one defect at a time in the model:
`kind_check_inverted`, `kind_read_one_word_up`, `line_word_is_the_other`, `report_words_wrong`,
`exit_word_not_minus_one`, `count_starts_at_one`, `end_load_not_counted`, `next_read_one_word_up`,
`head_read_one_word_up`, `head_read_one_word_down`, `empty_list_answers_one`,
`answer_is_the_head_pointer`, `ecx_left_holding_the_head`, `control_written`, `nodes_written` and
`esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x4FBE90                          # EAX the control block; no stack word, a bare RET
CALLER_ADDRESS = 0x408090                # MOV EAX,[ESP]; RET — takes no word and answers that address
REPORT = 0x408A60                        # three words: the line, that address and the string
FATAL_EXIT = 0x681E09                    # ends the process in game.exe
LINE_NULL_CONTROL = 0x393
LINE_WRONG_KIND = 0x394
REPORT_STRING = 0x6CC837
EXIT_WORD = 0xFFFFFFFF                   # PUSH -1 sign-extends to this
KIND_OFF = 0x0                           # the control's kind word; 4 is a text list
HEAD_OFF = 0x50                          # and its list head
NEXT_OFF = 0x1C                          # each node's next pointer
NODE_SIZE = 0x20                         # big enough for +0x1c and room to see what is written round it
CONTROL_SIZE = 0x80
MAX_NODES = 8
STACK_DEPTH = 0x30                       # deep enough for every word the report path pushes below it
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
CALL_LIMIT = 1000
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word; this function takes none
ESP_AFTER_RET = SP_INIT                  # a bare RET puts it back where it was
REPORT_RETURNS_TO = 0x4FBEA9             # the words that path leaves below the entry ESP
EXIT_RETURNS_TO = 0x4FBEB3
CALLER_RETURNS_TO = 0x4FBE9E
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


class Fatal(Exception):
    """The exit's call; game.exe never comes back from it."""


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as the game reads it."""
    value &= MASK32
    return value - 0x100000000 if value >= 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers a caller leaves behind; this function stores nothing of its own."""
    low = case["seed"] & 0xFFFF
    return {"eax": case["control"], "ebx": 0x2B000000 + low, "ecx": 0x43000000 + low,
            "edx": 0x55000000 + low, "esi": 0x67000000 + low, "edi": 0x79000000 + low,
            "ebp": 0x7FFE0000 + low}


def node_area(case):
    """The planted nodes: pattern between them, and every next pointer this chain has."""
    area = bytearray(pattern(MAX_NODES * NODE_SIZE, mask(case["seed"] + NODES)))
    for index in range(len(case["chain"])):
        base = index * NODE_SIZE
        value = case["chain"][index + 1] if index + 1 < len(case["chain"]) else 0
        area[NEXT_OFF + base: NEXT_OFF + base + 4] = dword(value)
    return bytes(area)


def control_bytes(case):
    """The planted control block: pattern everywhere but its kind and its list head."""
    body = bytearray(pattern(CONTROL_SIZE, mask(case["seed"] + CONTROL)))
    if case["control"]:
        body[KIND_OFF: KIND_OFF + 4] = dword(case["kind"])
        head = case["chain"][0] if case["chain"] else 0
        body[HEAD_OFF: HEAD_OFF + 4] = dword(head)
    return bytes(body)


def walks(case, mutation=None):
    """Whether the block reaches the walk: a control that is there and says kind 4."""
    if not case["control"]:
        return False
    kind_offset = {"kind_read_one_word_up": 4}.get(mutation, KIND_OFF)
    body = control_bytes(case)
    assert len(body[kind_offset: kind_offset + 4]) == 4
    kind = int.from_bytes(body[kind_offset: kind_offset + 4], "little")
    if mutation == "kind_check_inverted":
        return kind != 4
    return kind == 4


def head_shift(mutation):
    """Where the model reads the list head from, when it does not read the block's own +0x50."""
    return {"head_read_one_word_up": 4, "head_read_one_word_down": -4}.get(mutation, 0)


def count_of(case, mutation=None):
    """What the walk answers: a step for every node and one more for the load that finds the end."""
    body = control_bytes(case)
    offset = HEAD_OFF + head_shift(mutation)
    assert len(body[offset: offset + 4]) == 4
    planted_head = case["chain"][0] if case["chain"] else 0
    if int.from_bytes(body[offset: offset + 4], "little") != planted_head:
        return len(case["chain"]) + 1                  # a word that is not the head still walks once
    if not case["chain"]:
        return 0 if mutation != "empty_list_answers_one" else 1
    total = len(case["chain"])                         # its last node's null load counts too
    if mutation == "count_starts_at_one":
        total += 1
    elif mutation == "end_load_not_counted":
        total -= 1
    elif mutation == "next_read_one_word_up":          # each step reads +0x20 instead of +0x1c
        return 1
    return max(total, 0)


def answer_of(case, mutation=None):
    """EAX at the end: that count, or the head's own pointer under one defect."""
    if not walks(case, mutation):
        return REPORT_ANSWER                           # what the report's call left there
    if mutation == "answer_is_the_head_pointer":
        return mask(case["chain"][0]) if case["chain"] else 0
    return count_of(case, mutation)


REPORT_ANSWER = 0x1E7A110C                            # what the hooked report hands back


def line_of(case, mutation=None):
    """The line number the report path is given."""
    line = LINE_NULL_CONTROL if not case["control"] else LINE_WRONG_KIND
    if mutation == "line_word_is_the_other":
        return LINE_WRONG_KIND if line == LINE_NULL_CONTROL else LINE_NULL_CONTROL
    return line


def events_of(case, mutation=None):
    """The three logs of the report path and nothing on the walk; the report reads its own words
    bottom up, so it sees the string first."""
    if walks(case, mutation):
        return ()
    line = line_of(case, mutation)
    words = (REPORT_STRING, CALLER_RETURNS_TO, line)
    if mutation == "report_words_wrong":
        words = words[:2]
    exit_word = 0xFFFFFFFE if mutation == "exit_word_not_minus_one" else EXIT_WORD
    return (("caller", (line,)), ("report", words), ("exit", (exit_word,)))


def registers_of(case, mutation=None):
    """The registers it leaves: on the walk ECX ends holding that last null and nothing is stored."""
    incoming = incoming_of(case)
    outgoing = dict(incoming)
    outgoing["eax"] = answer_of(case, mutation)
    if walks(case, mutation):
        outgoing["ecx"] = 0
        if mutation == "ecx_left_holding_the_head":
            outgoing["ecx"] = mask(case["chain"][0]) if case["chain"] else incoming["ecx"]

    return {name: outgoing[name] for name in REGISTERS}


def below_window(case, mutation=None):
    """The stack below the entry `ESP`: pattern on the walk and, where the run stops there, the four
    words that path leaves — its PUSH -1 over the line number, then two call's return addresses with
    the report's string between them."""
    below = bytearray(pattern(STACK_DEPTH, mask(case["seed"])))
    if not walks(case, mutation):
        for offset, value in ((-4, EXIT_WORD), (-8, EXIT_RETURNS_TO), (-12, REPORT_STRING),
                              (-16, REPORT_RETURNS_TO)):
            below[STACK_DEPTH + offset: STACK_DEPTH + offset + 4] = dword(value)
    return bytes(below)


def above_window(case):
    """The stack above the entry `ESP`: the harness's return word, this function taking none."""
    above = bytearray(pattern(STACK_DEPTH, mask(case["seed"])))
    above[0:4] = emu.RET_MAGIC.to_bytes(4, "little")
    return bytes(above)


def block_of(key, case, mutation=None):
    """One planted block, with a defect that writes where the code stores nothing."""
    if key == "control" and not case["control"]:
        return b""                                          # nothing there to plant or to read
    body = {"control": control_bytes, "nodes": node_area}[key](case)
    if mutation == key + "_written":
        return b"\x00\x00\x00\x00" + body[4:]
    return body


def esp_of(case, mutation=None):
    """ESP where the run stops: after a bare RET, or under the exit's own return word."""
    value = ESP_AFTER_RET if walks(case, mutation) else ENTRY_ESP - 8
    return mask(value - (4 if mutation == "esp_off_by_four" else 0))


def model(case, mutation=None):
    """The observables for that control block."""
    return {"events": events_of(case, mutation),
            "control": block_of("control", case, mutation),
            "nodes": block_of("nodes", case, mutation),
            "below": below_window(case, mutation),
            "above": above_window(case),
            "registers": registers_of(case, mutation),
            "esp": esp_of(case, mutation)}


MUTATIONS = ("kind_check_inverted", "kind_read_one_word_up", "line_word_is_the_other",
             "report_words_wrong", "exit_word_not_minus_one", "count_starts_at_one",
             "end_load_not_counted", "next_read_one_word_up", "head_read_one_word_up",
             "head_read_one_word_down", "empty_list_answers_one", "answer_is_the_head_pointer",
             "ecx_left_holding_the_head", "control_written", "nodes_written", "esp_off_by_four")

NODES = emu.HEAP + 0x60000              # the node area these cases plant
CONTROL = emu.HEAP + 0x50000            # the control block they pass


class Rig:
    """One emulator; the three report callees hooked and both blocks replanted per case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.events = ()
        machine.hook(CALLER_ADDRESS, lambda current: self.on_caller_address(current), 0)
        machine.hook(REPORT, lambda current: self.on_report(current), 0)
        machine.hook(FATAL_EXIT, lambda current: self.on_fatal_exit(current), 0)

    def on_caller_address(self, machine):
        """The line its caller pushed for it; the real body answers its own return address."""
        self.events += (("caller", (mask(machine.arg(0)),)),)
        return machine.r32(machine.mu.reg_read(UC_X86_REG_ESP))       # its own return address

    def on_report(self, machine):
        """The three words that report was called with, lowest address first."""
        self.events += (("report", tuple(mask(machine.arg(index)) for index in range(3))),)
        return REPORT_ANSWER

    def on_fatal_exit(self, machine):
        """The word the process ends on."""
        raise Fatal(mask(machine.arg(0)))

    def plant(self, case):
        self.machine.mu.mem_write(NODES, node_area(case))
        if case["control"]:
            self.machine.mu.mem_write(CONTROL, control_bytes(case))
        seed = mask(case["seed"])
        self.machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, pattern(STACK_DEPTH, seed))
        self.machine.mu.mem_write(ENTRY_ESP, pattern(STACK_DEPTH, seed))

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.events = ()
        self.plant(case)
        fatal = None
        try:
            machine.call(FUNC, limit=CALL_LIMIT,
                         regs={name: mask(incoming_of(case)[name]) for name in REGISTERS})
        except Fatal as error:
            fatal = error.args[0]

        events = self.events + (() if fatal is None else (("exit", (fatal,)),))
        return {"events": events,
                "control": bytes(mu.mem_read(CONTROL, CONTROL_SIZE)) if case["control"] else b"",
                "nodes": bytes(mu.mem_read(NODES, MAX_NODES * NODE_SIZE)),
                "below": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, STACK_DEPTH)),
                "above": bytes(mu.mem_read(ENTRY_ESP, STACK_DEPTH)),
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
            if position >= 0 else f"length got={len(found)} want={len(want)}")


def case_of(seed, chain, kind=4, control=True):
    """A control block of that kind over a chain of nodes; `chain` starts with its head."""
    return {"seed": seed, "control": CONTROL if control else 0, "kind": kind, "chain": list(chain)}


def fixed_cases():
    """An empty list, a one-link chain, a three-link chain, a null control block and a control of
    another kind."""
    return (case_of(1, []), case_of(2, [NODES]), case_of(3, [NODES, NODES + NODE_SIZE]),
            case_of(4, [NODES, NODES + NODE_SIZE, NODES + 2 * NODE_SIZE]),
            case_of(5, [], control=False), case_of(6, [NODES], kind=5))


def random_case(rng):
    """Chains of any length, another kind and a null block now and then."""
    length = rng.randrange(MAX_NODES)
    head = NODES if rng.random() < 0.9 else 0            # a chain that starts nowhere at all
    chain = [NODES + index * NODE_SIZE for index in range(length)]
    if not head:
        chain = []
    kind = rng.choice((4, 4, 4, 5, 0, 3))
    return case_of(rng.getrandbits(24), chain, kind=kind, control=rng.random() > 0.1)


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"control={'null' if not case['control'] else hex(case['control'])} kind={case['kind']} "
            f"chain={[hex(node) for node in case['chain']]}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("events", "control", "nodes", "below", "above", "registers", "esp"):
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} textlist_count "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()