# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify game.exe 1.14d's net-check frontend at FUN_00434960 against a model of its disassembly.

Run: cd tools/emu && ./.venv/bin/python frontend_net_check.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00434960

    00434960  PUSH ESI                       ; ECX and EDX whatever its caller held, two registers saved
10→    00434961  PUSH EDI
    00434962  MOV ESI,EDX                    ; ... and both kept for the calls below
    00434964  MOV EDI,ECX
    00434966  CALL 0x00449b30                ; a plain `RET`: is the realm connection live?
    0043496b  TEST EAX,EAX
15→    0043496d  JNZ 0x0043498a                 ; a nonzero answer skips to the other route
    0043496f  XOR EDX,EDX
    00434971  MOV ECX,ESI                    ; ... so that helper is asked about the saved EDX
    00434973  CALL 0x00432480                ; a plain `RET`: the game type (char-enter-record-store.md:6)
    00434978  ADD EAX,-0x1
20→    0043497b  CMP EAX,0x1                    ; types 1 and 2 take this route ...
    0043497e  JA 0x0043498a
    00434980  CALL 0x00449ad0                ; ... and close the connection there
    00434985  POP EDI                        ; ... answering 0
25→    00434986  XOR EAX,EAX
    00434988  POP ESI
    00434989  RET                            ; plain: no stack word is left down below
10→    0043498a  CALL 0x0042f6e0                ; the other route: ECX and EDX as they stand here
    0043498f  XOR EDX,EDX
    00434991  MOV ECX,EDI                    ; ... then that saved ECX ...
    00434993  CALL 0x0044a7a0                ; ... and its screen before it
35→    00434998  PUSH 0x433020                  ; ... then the screen id its sibling pushes (src-frontier.md:44)
    0043499d  CALL 0x004fa590                ; one stack word, which that callee takes with it
    004349a2  POP EDI                        ; ... answering 1
    004349a3  MOV EAX,0x1
    004349a8  POP ESI
40→    004349a9  RET

(`Disasm 00434960..004349B0` and the six callees' entries, read on 2026-12-22; the function after it
starts at 0x4349b0. `frontend_mcp_check.py` hooks these same helpers — five with no stack word and
`FUN_004fa590` with one — and its row in src-frontier.md:44 names the pushed constant a screen id;
char-enter-record-store.md:6 reads `FUN_00432480`'s answer as a game type and this same wrapped
comparison at three of its four call sites. Its only caller is `FUN_0043b6b0`. Nothing here is compared
against d2d: no counterpart in components/.)

The claim is that branch: the two registers it saves, the connection question skipping the type check
when it answers nonzero, types 1 and 2 closing the connection for 0 while every other type runs the
three calls of the other route with those two register pairs — the incoming pair when the connection
question sent it there and the saved EDX with a clear flag once the type has been asked — and both
registers coming back. Observables: the six helpers' ordered log with the ECX, EDX and stack word each
received, the whole stack window round the entry point, seven registers and `ESP`. Fixed cases walk a
live connection, the two types that close it and three that do not, plus both routes side by side.
`--mutation-check` plants one defect at a time in the model: `live_test_inverted`, `live_test_dropped`,
`type_test_dropped`, `kind_range_wider`, `kind_range_narrower`, `close_call_is_missing`,
45→`other_route_calls_short`, `screen_id_is_zero`, `type_takes_the_other_word`,
`setup_takes_the_other_word`, `before_takes_the_type_words`, `close_answer_is_one`,
`other_answer_is_zero`, `esi_not_restored`, `edi_not_restored`, `edx_not_cleared`,
`push_order_swapped` and `esp_off_by_four`.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const
from unicorn.x86_const import UC_X86_REG_ESP

import emu

FUNC = 0x434960                          # ECX and EDX; two registers saved, `RET` plain
CONNECTION_LIVE = 0x449B30               # a plain `RET`: the realm connection's handle or 0
GAME_TYPE = 0x432480                     # a plain `RET`: the game type of a string and a flag
CONNECTION_CLOSE = 0x449AD0              # a plain `RET`
SCREEN_BEFORE = 0x42F6E0                 # a plain `RET`
SCREEN_SETUP = 0x44A7A0                  # a plain `RET`
SCREEN_NEXT = 0x4FA590                   # one stack word, which it takes with it
SCREEN_ID = 0x433020                     # the constant pushed for that last call

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
MASK32 = 0xFFFFFFFF
SP_INIT = emu.STACK + emu.STACK_SIZE - 0x1000
ENTRY_ESP = SP_INIT - 4                  # the harness's return word and nothing else
ESP_AFTER_RET = ENTRY_ESP + 4            # its own plain `RET` lifts that off
STACK_DEPTH = 0x20                       # a window either side: two pushes and one word go down here
REGISTERS = ("eax", "ebx", "ecx", "edx", "esi", "edi", "ebp")


def pattern(size, seed):
    """Bytes with no zero in them, so a written zero shows anywhere."""
    return bytes((((index * 7 + seed) & 0x7F) | 0x80) for index in range(size))


def mask(value):
    return value & MASK32


def signed(value):
    """That word read as a signed game type."""
    value = mask(value)
    return value - 0x100000000 if value & 0x80000000 else value


def dword(value):
    return mask(value).to_bytes(4, "little")


def incoming_of(case):
    """The registers its caller leaves behind: ECX and EDX are whatever it held."""
    low = case["seed"] & 0xFFFF
    return {"eax": mask(0x0F00CA00 + low), "ebx": mask(0x2B000000 + low), "ecx": mask(case["ecx"]),
            "edx": mask(0x55000000 + low) if case["seed"] & 1 else mask(case["edx"]),
            "esi": mask(0x67000000 + low), "edi": mask(0x11000000 + low),
            "ebp": mask(0x7FFE0000 + low)}


def saved_words(case):
    """The two words this function keeps: the incoming EDX in ESI and the incoming ECX in EDI."""
    incoming = incoming_of(case)
    return mask(incoming["edx"]), mask(incoming["ecx"])


def checks_type(case, mutation=None):
    """Whether the game-type helper is asked: only when the connection question answers 0."""
    live = mask(case["live"]) != 0
    if mutation == "live_test_dropped":
        return True
    return (not live) if mutation != "live_test_inverted" else live


def closes_connection(case, mutation=None):
    """Whether that route closes the connection: only when the type is one of those two."""
    if not checks_type(case, mutation):
        return False
    kind = mask(case["kind"])
    if mutation == "type_test_dropped":
        return True
    low = (kind - 1) & MASK32
    if mutation == "kind_range_wider":
        return low <= 2
    if mutation == "kind_range_narrower":
        return kind == 1
    return low <= 1


def calls_of(case, mutation=None):
    """The helpers' log in order: each with the ECX, EDX and stack word it received."""
    incoming = incoming_of(case)
    saved_edx, own_ecx = saved_words(case)
    entries = [("live", mask(incoming["ecx"]), mask(incoming["edx"]))]
    if checks_type(case, mutation):
        other = mask(incoming["ecx"]) if mutation == "type_takes_the_other_word" else saved_edx
        entries.append(("type", other, 0))                   # the saved EDX with its flag cleared
    if closes_connection(case, mutation):
        missing = mutation == "close_call_is_missing"
        return tuple(entry for entry in entries + [("close", saved_edx, 0)] if not missing
                     or entry[0] != "close")
    before = (saved_edx, 0) if checks_type(case, mutation) or mutation == "before_takes_the_type_words" \
        else (mask(incoming["ecx"]), mask(incoming["edx"]))
    entries.append(("before", before[0], before[1]))
    setup = saved_edx if mutation == "setup_takes_the_other_word" else own_ecx
    entries.append(("setup", setup, 0))
    if mutation == "other_route_calls_short":
        return tuple(entries)
    entries.append(("next", mask(incoming["ecx"]), 0,
                    SCREEN_ID if mutation != "screen_id_is_zero" else 0))
    return tuple(entries)


def answer_of(case, mutation=None):
    """What it answers: 0 where the connection was closed and 1 on the other route."""
    if closes_connection(case, mutation):
        return 0 if mutation != "close_answer_is_one" else 1
    return 1 if mutation != "other_answer_is_zero" else 0


def write(image, address, value):
    """One word of that planted stack at that address."""
    offset = address - (ENTRY_ESP - STACK_DEPTH)
    image[offset: offset + 4] = dword(value)


def plant_image(case):
    """The stack as this case plants it: pattern with the harness's return word in it."""
    image = bytearray(pattern(2 * STACK_DEPTH, mask(case["seed"])))
    write(image, ENTRY_ESP, emu.RET_MAGIC)
    return image


RETURN_AT = {"live": 0x0B, "type": 0x18, "close": 0x25, "before": 0x2F, "setup": 0x38,
             "next": 0x42}                    # each call's return word, as an offset into this function


def expected_stack(case, mutation=None):
    """The stack after the call: pattern with its two saved registers and each call's word over them."""
    image = bytearray(plant_image(case))
    incoming = incoming_of(case)
    first, second = ("esi", "edi") if mutation != "push_order_swapped" else ("edi", "esi")
    write(image, ENTRY_ESP - 4, incoming[first])              # the two registers it pushes at entry ...
    write(image, ENTRY_ESP - 8, incoming[second])             # ... and no other word of its own
    entries = calls_of(case, mutation)
    for entry in entries:
        write(image, ENTRY_ESP - 0xC, mask(FUNC + RETURN_AT[entry[0]]))
    if any(entry[0] == "next" for entry in entries):
        write(image, ENTRY_ESP - 0xC, entries[-1][-1])                # its pushed screen id over it ...
        write(image, ENTRY_ESP - 0x10, mask(FUNC + 0x42))            # ... and that call's return word
    return bytes(image)


def registers_of(case, mutation=None):
    """The registers it leaves: its answer over EAX and the last pair it moved in below it."""
    outgoing = dict(incoming_of(case))
    incoming = incoming_of(case)
    saved_edx, own_ecx = saved_words(case)
    outgoing["eax"] = answer_of(case, mutation)
    if closes_connection(case, mutation):
        outgoing["ecx"] = saved_edx                           # the pair its own MOV left in place ...
    else:
        outgoing["ecx"] = own_ecx                             # ... or that route's saved ECX
    outgoing["edx"] = mask(incoming["edx"]) if mutation == "edx_not_cleared" else 0
    if mutation == "esi_not_restored":
        outgoing["esi"] = saved_edx                           # what ESI held before its POP put it back
    if mutation == "edi_not_restored":
        outgoing["edi"] = own_ecx                             # what EDI held before its POP
    return {name: outgoing[name] for name in REGISTERS}


def model(case, mutation=None):
    """The observables for that case."""
    return {"calls": calls_of(case, mutation), "stack": expected_stack(case, mutation),
            "registers": registers_of(case, mutation),
            "esp": mask(ESP_AFTER_RET - (4 if mutation == "esp_off_by_four" else 0))}


MUTATIONS = ("live_test_inverted", "live_test_dropped", "type_test_dropped", "kind_range_wider",
             "kind_range_narrower", "close_call_is_missing", "other_route_calls_short",
             "screen_id_is_zero", "type_takes_the_other_word", "setup_takes_the_other_word",
             "before_takes_the_type_words", "close_answer_is_one", "other_answer_is_zero",
             "esi_not_restored", "edi_not_restored", "edx_not_cleared", "push_order_swapped",
             "esp_off_by_four")


class Rig:
    """One emulator; the six helpers hooked and every case's stack replanted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        machine = self.machine
        self.case = None
        self.calls = ()
        machine.hook(CONNECTION_LIVE, lambda current: self.answer(current, "live", "live"), 0)
        machine.hook(GAME_TYPE, lambda current: self.answer(current, "type", "kind"), 0)
        machine.hook(CONNECTION_CLOSE, lambda current: self.note(current, "close", ()), 0)
        machine.hook(SCREEN_BEFORE, lambda current: self.answer(current, "before", "before"), 0)
        machine.hook(SCREEN_SETUP, lambda current: self.note(current, "setup", ()), 0)
        machine.hook(SCREEN_NEXT, lambda current: self.note(current, "next", (machine.arg(0),)), 1)

    def words(self, machine):
        """The two registers that helper was handed."""
        return (mask(machine.mu.reg_read(x86_const.UC_X86_REG_ECX)),
                mask(machine.mu.reg_read(x86_const.UC_X86_REG_EDX)))

    def note(self, machine, name, extra):
        self.calls += ((name,) + self.words(machine) + extra,)

    def answer(self, machine, name, key):
        """Log that call under its own name and hand back the answer this case picked for it."""
        self.note(machine, name, ())
        return mask(self.case[key])

    def run(self, case):
        """Plant the case, call and gather the observables."""
        machine = self.machine
        mu = machine.mu
        self.case = case
        self.calls = ()
        machine.mu.mem_write(ENTRY_ESP - STACK_DEPTH, bytes(plant_image(case)))
        incoming = incoming_of(case)
        machine.call(FUNC, regs={name: incoming[name] for name in REGISTERS})
        return {"calls": self.calls,
                "stack": bytes(mu.mem_read(ENTRY_ESP - STACK_DEPTH, 2 * STACK_DEPTH)),
                "registers": {name: mask(mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
                              for name in REGISTERS},
                "esp": mask(mu.reg_read(UC_X86_REG_ESP))}


def describe(key, found, want):
    """One line naming the first difference of that observable."""
    if key == "calls":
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


def case_of(seed, live=0, kind=1, before=0, ecx=0x11, edx=0x22):
    """One call: the two words and the answer of each helper that has one."""
    return {"seed": seed, "live": mask(live), "kind": mask(kind), "before": mask(before),
            "ecx": mask(ecx), "edx": mask(edx)}


def fixed_cases():
    """A live connection, the two types that close it and three that do not."""
    return (case_of(1, live=1, kind=1), case_of(2, live=0, kind=1), case_of(3, live=0, kind=2),
            case_of(4, live=0, kind=0), case_of(5, live=0, kind=3), case_of(6, live=0, kind=-1),
            case_of(7, live=0xFFFFFFFF, kind=1), case_of(8, live=0, kind=2, before=1))


def random_case(rng):
    """Any two words, any of those answers and any game type including a negative one."""
    return case_of(rng.getrandbits(24), live=rng.choice((0, 0, 1, 2, 0xFFFFFFFF)),
                   kind=rng.choice((0, 1, 1, 2, 2, 3, 7, 0xFFFFFFFF, -1)),
                   before=rng.choice((0, 1, 0x100)), ecx=rng.choice((0, 0x11, 0x7795D4)),
                   edx=rng.choice((0, 0x22, SCREEN_ID)))


def describe_case(case):
    """One line naming the case's own inputs."""
    return (f"live={case['live']:#x} kind={signed(case['kind'])} before={case['before']:#x} "
            f"ecx={case['ecx']:#x} edx={case['edx']:#x}")


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; a message on the first difference, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, case in enumerate(cases):
        got = rig.run(case)
        want = model(case, mutation)
        for key in ("calls", "stack", "registers", "esp"):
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
    print(f"ok: {max(arguments.count, fixed)} cases for FUN_{FUNC:08x} frontend_net_check "
          f"({fixed} of them fixed)")
    if arguments.mutation_check:
        for mutation in MUTATIONS:
            difference = check(rig, arguments.seed, arguments.count, mutation)
            if not difference:
                raise SystemExit(f"MUTATION NOT CAUGHT: {mutation}")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {difference[:140]}")


if __name__ == "__main__":
    main()