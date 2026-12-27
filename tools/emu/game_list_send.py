# SPDX-License-Identifier: GPL-3.0-or-later
r"""Verify FUN_0052e8e0 (game_list_send) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python game_list_send.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0052e8e0

FUN_0052e8e0 (`0x52e8e0..0x52e9a4`, one stack argument, `RET 4`) is the game
list sender net-join.md:611 describes. It saves a frame canary, then walks the
key slots at `DAT_00882d38` up to `DAT_00883d38`: an entry of 0 or -1 is
skipped, any other value is the key ECX for `server_game_find_locked`
(FUN_0052e860). A miss moves on. A hit reads the record's game-id word at
+0x28 and u16 at +0x8c, copies the name at +0x2a into a 16-byte frame buffer
with FUN_004135d0 (dst, src, 0x7fffffff), leaves the record's critical section
(LeaveCriticalSection at IAT 0x6cc214 with the word at +0x18) and sends one
S->C packet through FUN_0053b1b0 (ECX the argument it was given, EDX the
game-id word, then the u16 and the buffer). A record whose +0x18 is 0 runs
the Game.cpp line-0x1064 assert pair and exits(-1). After the loop one last
packet goes out with id 0xffff, the u16 0 and the empty string at
`0x6cc837`; the canary is checked through `__security_check_cookie` (which
leaves EAX as it was) before the RET.

## The oracle

The slot region is planted per case (a full 0x1000 bytes, holes included) and
each key's record is a real allocated block, so every field read is the
game's own. Four callees get hooked: the roster lookup (answered from a
per-case map), the name copy (which writes into the frame buffer like the
real truncated copy), the packet sender (recorded with its registers, stack
words and the string the buffer holds at send time) and LeaveCriticalSection
(via its import stub); the assert pair and exit(-1) are recorded too. The
expected trace is a Python walk of the same slots.

Fixed cases cover the mixed walk (hit, miss, -1 hole), an all-holes window, a
missing key alone, the record whose lock word is 0 (the assert chain) and an
empty name. Random cases re-roll slot placement, keys, fields, names and
holes.

`--mutation-check` flips one expectation per defect; some case catches each:
`hole_value_ignored`, `miss_find_dropped`, `copy_skipped`, `copy_max_wrong`,
`lock_assert_skipped`, `assert_line_wrong`, `leave_missing`,
`leave_word_wrong`, `packet_fields_swapped`, `terminator_id_wrong`,
`terminator_name_wrong`.

d2d has no counterpart for the client's game-list push (net-join.md).
"""
import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_EBX, UC_X86_REG_EDI, UC_X86_REG_EIP,
                               UC_X86_REG_ESI, UC_X86_REG_ESP)

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x52E8E0
SLOTS_AT = 0x882D38          # the key slots; the walk stops at SLOTS_AT + 0x1000
FIND = 0x52E860              # server_game_find_locked: ECX the key, plain RET
COPY = 0x4135D0              # (dst, src, max) truncated copy; self-cleaning
PACKET = 0x53B1B0            # S->C send: ECX client, EDX word, two stack words
LEAVE_CS_IAT = 0x6CC214      # the LeaveCriticalSection import slot
ASSERT_CALLER = 0x408090     # the assert pair's first half; cdecl, caller cleans
ERROR_REPORT = 0x408A60      # takes the file pointer and the assert's answer
EXIT_PROCESS = 0x681E09      # exits the process: the hook ends emulation for real
ASSERT_LINE = 0x1064         # the Game.cpp line number this function's assert carries
ERROR_FILE = 0x6CC837        # the empty string the report and the last packet carry
ASSERT_ANSWER = 0x1A1A1A1A   # what the assert hook hands back to the report
PACKET_ANSWER = 0x5A5A       # what the packet hook answers; EAX keeps it at the end
NAME_AT = 0x2A               # record offsets: name, game id, lock word, u16
ID_AT = 0x28
LOCK_AT = 0x18
U16_AT = 0x8C
RECORD_SIZE = 0x98

CALL_LIMIT = 40000


class Fatal(Exception):
    """Raised when the exit hook fires, so a case can assert it happened."""

    def __init__(self, value):
        super().__init__(f"exit({value:#x})")
        self.value = value


def _u32(v):
    return v & 0xFFFFFFFF


class Rig:
    """Runs FUN_0052e8e0 on game.exe with every callee replaced by a recorder."""

    def __init__(self, machine):
        self.m = machine
        self.events = []
        self.answers = {}          # key value -> record address or 0

        machine.hook(FIND, self.on_find, 0)
        machine.hook(COPY, self.on_copy, 3)
        machine.hook(PACKET, self.on_packet, 2)
        # the import stubs are dispatched through slots directly; a machine.hook
        # trampoline there would never run because _stub answers first
        leave_stub = next(a for a, (name, _) in machine.slots.items()
                          if name == "LeaveCriticalSection")
        machine.slots[leave_stub] = ("LeaveCriticalSection", self.on_leave)
        machine.hook(ASSERT_CALLER, self.on_assert, 0)
        machine.hook(ERROR_REPORT, self.on_error, 0)
        machine.hook(EXIT_PROCESS, self.on_exit, 0)

    def reset(self, case):
        self.events = []
        self.answers = {key: (value or 0) for key, value in case["_answers"].items()}

    def on_find(self, m):
        key = _u32(m.mu.reg_read(emu.UC_X86_REG_ECX))
        self.events.append(("find", key))
        return self.answers.get(key, 0)

    def on_copy(self, m):
        dst, src, size = m.arg(0), m.arg(1), m.arg(2)
        text = m.cstr(src)
        m.mu.mem_write(dst, text.encode("latin-1")[:size - 1] + b"\0")
        ebp = _u32(m.mu.reg_read(emu.UC_X86_REG_EBP))
        self.events.append(("copy", _u32(dst) - ebp, src, size))
        return 0

    def on_packet(self, m):
        ecx = _u32(m.mu.reg_read(emu.UC_X86_REG_ECX))
        edx = _u32(m.mu.reg_read(emu.UC_X86_REG_EDX))
        word, buf = _u32(m.arg(0)), _u32(m.arg(1))
        self.events.append(("packet", ecx, edx, word, m.cstr(buf)))
        return PACKET_ANSWER

    def on_leave(self, m):
        self.events.append(("leave", _u32(m.arg(0))))
        return 0, 1                    # the slot form: eax and the popped word count

    def on_assert(self, m):
        self.events.append(("assert", _u32(m.arg(0))))
        return ASSERT_ANSWER

    def on_error(self, m):
        self.events.append(("error", _u32(m.arg(0)), _u32(m.arg(1))))
        return 0

    def on_exit(self, m):
        value = _u32(m.arg(0))
        self.events.append(("exit", value))
        raise Fatal(value)


def prepare(machine, case):
    """Plant the slot region and every record; fill in the answer map."""
    region = bytearray(0x1000)
    answers = {}
    for entry in case["entries"]:
        offset = 4 * entry["index"]
        region[offset:offset + 4] = (entry["value"] & 0xFFFFFFFF).to_bytes(4, "little")
        record = entry["record"]
        if record is None:
            answers[entry["value"]] = None
            continue
        addr = _u32(machine.alloc(RECORD_SIZE))
        machine.w32(addr + ID_AT, record["id"])
        machine.w32(addr + LOCK_AT, record["lock"])
        machine.w32(addr + U16_AT, record["u16"])
        name = record["name"].encode("latin-1")
        machine.mu.mem_write(addr + NAME_AT, name + b"\0")
        entry["_addr"] = addr
        answers[entry["value"]] = addr
    machine.mu.mem_write(SLOTS_AT, bytes(region))
    case["_answers"] = answers


def expected(case, mutation=None):
    """(events, expected EAX or None when the process exits); a claim bends one."""
    events = []
    fatal = None
    walk = sorted(case["entries"], key=lambda e: e["index"])   # the slot order, not the list's
    for entry in walk:
        key = entry["value"]
        hole = key in (0, 0xFFFFFFFF)
        if hole and mutation != "hole_value_ignored":
            continue
        events.append(("find", key))
        record = entry["record"]
        if record is None:
            if mutation == "miss_find_dropped":
                events.pop()
            continue
        addr = entry["_addr"]
        if mutation != "copy_skipped":
            size = 0x100 if mutation == "copy_max_wrong" else 0x7FFFFFFF
            events.append(("copy", -0x14, addr + NAME_AT, size))
        if record["lock"] == 0 and mutation != "lock_assert_skipped":
            line = 0x1065 if mutation == "assert_line_wrong" else ASSERT_LINE
            events += [("assert", line), ("error", ERROR_FILE, ASSERT_ANSWER)]
            fatal = 0xFFFFFFFF
            events.append(("exit", fatal))
            break
        if mutation != "leave_missing":
            word = addr if mutation == "leave_word_wrong" else record["lock"]
            events.append(("leave", word))
        id_word, u16_word = record["id"], record["u16"]
        if mutation == "packet_fields_swapped":
            id_word, u16_word = u16_word, id_word
        events.append(("packet", case["client"], id_word, u16_word, record["name"]))

    if fatal is not None:                 # exit(-1) ends the walk: no last packet
        return events, None
    id_word = 0xFFFE if mutation == "terminator_id_wrong" else 0xFFFF
    name = " game" if mutation == "terminator_name_wrong" else ""
    events.append(("packet", case["client"], id_word, 0, name))
    return events, PACKET_ANSWER


def describe(case):
    hits = sum(1 for e in case["entries"] if e["record"])
    holes = sum(1 for e in case["entries"] if e["value"] in (0, 0xFFFFFFFF))
    return f"client={case['client']:#x} entries={len(case['entries'])} hits={hits} holes={holes}"


def name_text(rng):
    alphabet = [chr(code) for code in range(ord("A"), ord("z") + 1)]
    length = rng.randrange(0, 16)
    return "".join(rng.choice(alphabet) for _ in range(length))


def fixed_cases(machine):
    """One shape per branch; the records carry distinguishable fields."""
    def entry(index, value, **fields):
        record = None
        if fields:
            record = {"id": fields.get("id", 0), "u16": fields.get("u16", 0),
                      "lock": fields.get("lock", 1), "name": fields.get("name", "")}
        return {"index": index, "value": value, "record": record}

    cases = []
    client = _u32(machine.alloc(0x40))

    mixed = [entry(0, 0x110001, id=0xBEEF, u16=7, name="alpha"),
             entry(1, 0xFFFFFFFF, ),                          # a -1 hole
             entry(2, 0x120003),                               # a key with no record
             entry(3, 0x130005, id=0x4242, u16=9, lock=0x2710, name=""),
             ]
    cases.append({"client": client, "entries": mixed})

    holes = [entry(0, 0), entry(1, 0xFFFFFFFF), entry(2, 0)]
    cases.append({"client": client, "entries": holes})

    cases.append({"client": client,
                  "entries": [entry(0, 0x140007)]})             # one miss, then the last packet

    locked = [entry(0, 0x150009, id=0x99, u16=3, lock=0, name="gamma")]
    cases.append({"client": client, "entries": locked})         # the +0x18 == 0 assert chain

    return cases


def random_case(machine, rng):
    entries = []
    used_indexes, used_values = set(), set()
    for _ in range(rng.randrange(0, 9)):
        index = rng.randrange(0, 64)
        if index in used_indexes:
            continue
        used_indexes.add(index)
        if rng.randrange(10) < 2:
            value = rng.choice((0, 0xFFFFFFFF))
            entries.append({"index": index, "value": value, "record": None})
            continue
        while True:
            value = (rng.getrandbits(24) << 8) | 1
            if value not in used_values:
                used_values.add(value)
                break
        record = None
        if rng.randrange(10) >= 2:
            record = {"id": rng.getrandbits(16), "u16": rng.getrandbits(16),
                      "lock": rng.choice((rng.getrandbits(32) | 1,
                                          rng.getrandbits(32) | 1, 0)),
                      "name": name_text(rng)}
        entries.append({"index": index, "value": value, "record": record})
    return {"client": _u32(machine.alloc(0x40)) if rng.randrange(2) else rng.getrandbits(32) | 1,
            "entries": entries}


def verify(machine, rig, case, mutation=None):
    """One real call against the model, or against a bent model when given."""
    prepare(machine, case)
    rig.reset(case)
    label = describe(case) + (f" [{mutation}]" if mutation else "")

    want_events, want_eax = expected(case, mutation)
    try:
        eax = machine.call(FUNC, case["client"], limit=CALL_LIMIT,
                           regs={"esi": 0xE51E51E5, "edi": 0xED1ED1ED,
                                 "ebx": 0xEB3EB3EB})
        fatal = None
    except Fatal as err:
        eax, fatal = 0, err.value

    if rig.events != want_events:
        raise CaseFailure(f"{label}: events {rig.events}, model says {want_events}")
    if fatal is not None:
        if fatal != 0xFFFFFFFF:
            raise CaseFailure(f"{label}: exit value {fatal:#x}, want -1")
        return
    if machine.mu.reg_read(UC_X86_REG_EIP) != emu.RET_MAGIC:
        raise CaseFailure(f"{label}: the call did not return")
    for reg, keep in ((UC_X86_REG_ESI, 0xE51E51E5), (UC_X86_REG_EDI, 0xED1ED1ED),
                      (UC_X86_REG_EBX, 0xEB3EB3EB)):
        got = machine.mu.reg_read(reg)
        if got != keep:
            raise CaseFailure(f"{label}: kept {keep:#x} shows {got:#x}")
    if _u32(eax) != _u32(want_eax):
        raise CaseFailure(f"{label}: EAX {eax:#x}, the model says {_u32(want_eax):#x}")
    sp = machine.mu.reg_read(UC_X86_REG_ESP)
    entry_sp = emu.STACK + emu.STACK_SIZE - 0x1000 - 8   # RET_MAGIC plus one argument
    if sp != entry_sp + 8:                               # RET 4 pops the return word too
        raise CaseFailure(f"{label}: ESP {sp:#x}, the stub wants {entry_sp + 8:#x}")


class CaseFailure(Exception):
    pass


CLAIMS = (
    "hole_value_ignored",
    "miss_find_dropped",
    "copy_skipped",
    "copy_max_wrong",
    "lock_assert_skipped",
    "assert_line_wrong",
    "leave_missing",
    "leave_word_wrong",
    "packet_fields_swapped",
    "terminator_id_wrong",
    "terminator_name_wrong",
)


def main():
    parser = argparse.ArgumentParser(description="the client's game-list push")
    parser.add_argument("--exe", type=Path, required=True, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe
    if not exe.is_file():
        raise SystemExit(f"no {exe}")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    if digest != GAME_SHA256:
        raise SystemExit(f"unexpected game.exe ({digest})")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rng = random.Random(args.seed)
    cases = fixed_cases(machine) + [random_case(machine, rng) for _ in range(args.count)]

    for number, case in enumerate(cases):
        try:
            verify(machine, rig, case)
        except CaseFailure as err:
            raise SystemExit(
                f"case {number} {describe(case)} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} game_list_send")

    if args.mutation_check:
        for claim in CLAIMS:
            found = None
            for number, case in enumerate(cases):
                try:
                    verify(machine, rig, case, claim)
                except CaseFailure as err:
                    found = (number, describe(case), str(err))
                    break
            if found is None:
                raise SystemExit(f"mutant {claim} was not caught")
            number, _desc, note = found
            print(f"caught FUN_{FUNC:08x}.{claim} — case {number}: {note}")
        print("mutants ok")


if __name__ == "__main__":
    main()