# SPDX-License-Identifier: GPL-3.0-or-later
r"""The Battle.net /w command on game.exe 1.14d, against a model of it.

    cd tools/emu && .venv/bin/python bnet_whisper_command.py --exe /path/to/game.exe --mutation-check

# gaps-runs: FUN_0047c1f0

FUN_0047c1f0 (`0x47c1f0..0x47c3e1`, 500 bytes, `RET 4`: one stack word — the caller's flag — with
EAX the typed line and EBX the command word being tested; its four call sites in the parser
`FUN_0047c420` at `0x47c7e2`, `0x47c7f8`, `0x47c80e` and `0x47c824` pass 1 and "/msg", "/m",
"/whisper", "/w" — StrTable? no: chat-commands.md "then a Battle.net command") turns one line into a
whisper. In order:

- `chat_prefix_compare` (`FUN_0047b3b0`, EAX the command word, the line on the stack, `RET 4`) with
  EAX = EBX; a non-zero answer returns 0 at once (`0x47c212..0x47c219`). Then the byte of the line at
  the command's length (`[EDI + strlen(EBX)]`, where ESI is that length from `0x47c1fd..0x47c20d`) has
  to be a space or the NUL, else it returns 0 too (`0x47c21f..0x47c228`). chat-commands.md:157.
- The line is copied into a frame buffer at `[ebp-0x104]` (`0x47c22e..0x47c242`) and split with
  `strtok(line, " ")` — the delimiter string is the single space at `0x712ffc`. Tokens are counted;
  the second is copied to `[ebp-0x214]` (the name) at `0x47c260..0x47c274`, straight from the token,
  and the third to `[ebp-0x430]` (the message) at `0x47c2e1..0x47c2fc` from a source recomputed as
  the token's offset into the *line copy* at `[ebp-0x104]` — made before strtok ran, so it holds no
  internal NULs and the copy runs to the line's end: the message is everything from the third token
  on, spaces included. A fourth token does not stop it.
- Fewer than three tokens: `sprintf("[ebp-0x104]", "<BattleNet>: Correct usage is: %s (name)
  (message)" at 0x6d72fc, EBX)` (`0x47c293..0x47c2ae`), 0x40 dwords copied from that buffer to
  `[ebp-0x316]`, and `FUN_0049f490([ebp-0x330])` — the on-screen notice (`FUN_0048bbe0` notice_set's
  only caller, names.tsv). Its argument is a struct in that frame: a byte 4 at +1, a byte 3 at +8 and
  the text at +0x1a (`0x47c2a0..0x47c2cf`). Then it returns 1.
- Three tokens and a non-zero flag: the roster is walked with `roster_next` (`FUN_004795a0`) and each
  entry's name read with `roster_name` (`FUN_004795c0`, entry + 0x66), compared against the name
  buffer by `__stricmp` (`0x47c304..0x47c337`). A match copies the message with
  `strncpy([ebp-0x111], [ebp-0x430], 0xff)`, writes a NUL at `[ebp-0x12]` and the name to
  `[ebp-0x11]`, then sets `[ebp-0x114] = 0x15`, `[ebp-0x113] = 2`, `[ebp-0x112] = DAT_007bb5dc` (the
  language byte) and calls the packet builder `FUN_004787b0` with ECX that struct (`0x47c373..0x47c3d2`).
- Three tokens without a match, or a zero flag: `sprintf(EDI, "%s %s %s" at 0x6d72f0, EBX, [ebp-0x214],
  [ebp-0x430])` (`0x47c339..0x47c34e`) — the command word, the name and the message back into a line —
  then `FUN_0044b7b0()` (the Battle.net state, chat_parse.py's BNET_STATE) and, when it answers
  non-null, its virtual slot at +0x14 called with ECX = EDI (`0x47c356..0x47c364`). Both return 1.

## The oracle

The CRT is not initialised for these runs (that needs MPQs), so the four string functions are hooked
and implemented here: `strtok` keeps a save pointer and writes its terminating NUL into emulated
memory as the real one does — which is what makes the line copy differ from the token buffer, the
message's whole claim — `sprintf` formats into the destination it was told, `__stricmp` compares
case-insensitively and `strncpy` copies and pads. The rest of game.exe's own code runs: the two length
computations, the token counting and copies, the roster walk, the struct the packet is built in.
Recorded per case: each hooked call with the strings it was given, the notice text, the bytes of the
packet struct, the returned EAX.

Fixed cases cover a match on a later entry with a fourth token on the line, no match, a zero flag, a
line with two tokens (the usage path), a command word followed by a letter (the gate rejects it) and a
match sent in another language; random cases re-roll all of it. `--mutation-check` plants defects in
the model: `gate_skipped`, `token_roles_swapped`, `message_from_first_token`,
`usage_text_wrong_argument`, `notice_skipped`, `packet_type_wrong`, `language_byte_wrong`,
`message_stops_at_delimiter` and `virtual_call_dropped`.

No MPQs are read. Battle.net's client is out of scope for tracing beyond what this command does to a
line (AGENTS.md section 2); d2d has no counterpart (chat-commands.md).
"""
import argparse
import random
from pathlib import Path

import checked_emu
import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

FUNC = 0x47C1F0                # the /w command's handler
PREFIX_COMPARE = 0x47B3B0      # chat_prefix_compare(EAX a prefix, the line on the stack), ret 4
STRTOK = 0x68264F              # strtok(text or null, delimiters), cdecl
SPRINTF = 0x6823FD             # sprintf(dest, format, ...), cdecl
ROSTER_NEXT = 0x4795A0         # roster_next(ECX an entry): the next one, the first from a null
ROSTER_NAME = 0x4795C0         # roster_name(ECX an entry): its name at +0x66
STRICMP = 0x6841E9             # __stricmp(first, second), cdecl
STRNCPY = 0x687330             # strncpy(dest, source, count), cdecl
NOTICE = 0x49F490              # the on-screen notice (notice_set's only caller)
SEND_CHAT = 0x4787B0           # the packet builder
BNET_STATE = 0x44B7B0          # the Battle.net state object
USAGE_FORMAT = 0x6D72FC        # "<BattleNet>: Correct usage is: %s (name) (message)"
WHISPER_FORMAT = 0x6D72F0      # "%s %s %s"
DELIMITER = b" "               # the string at 0x712ffc
LANGUAGE_BYTE = 0x7BB5DC       # DAT_007bb5dc: the language a whisper goes out with
PACKET_KIND = 0x15             # [ebp-0x114]
PACKET_TYPE = 2                # [ebp-0x113]
NOTICE_TEXT_AT = 0x1A         # where the usage text sits in that struct
PACKET_OFFSET = 0x114
NOTICE_SECOND_AT = 0x8      # the struct's second marker byte
NOTICE_FIRST_MARK = 4           # the byte at +1 of the notice's argument struct
NOTICE_SECOND_MARK = 3          # and the one at +8; the text starts at +0x1a
ROSTER_NAME_AT = 0x66
M32 = 0xFFFFFFFF


def _u32(value):
    return value & M32


def cstr(machine, address):
    out = bytearray()
    while (byte := machine.read(address + len(out), 1)[0]):
        out.append(byte)
    return bytes(out)


class Rig:
    """Runs FUN_0047c1f0 on game.exe with the string functions and the UI hooks installed."""

    def __init__(self, exe=None):
        self.machine = checked_emu.CheckedEmu(str(exe) if exe else None)
        self.log = []
        self.case = None
        self.token_save = 0
        self.roster_step = 0
        self.install()

    def reset(self, case):
        self.case, self.log = case, []
        self.token_save, self.roster_step, self.virtual_seen = 0, 0, []

    def make_state_block(self):
        """The Battle.net state object's block and the stub its virtual slot at +0x14 holds."""
        block = self.machine.alloc(0x40)
        stub = self.machine.alloc(8)
        self.machine.mu.mem_write(stub, b"\xb8\x2a\x00\x00\x00\xc3")     # mov eax, 0x2a; ret
        self.machine.w32(block + 0x14, stub)
        return block, stub

    def install(self):
        machine = self.machine
        machine.hook(PREFIX_COMPARE, self.on_prefix, 1)
        machine.hook(STRTOK, self.on_strtok, 0)
        machine.hook(SPRINTF, self.on_sprintf, 0)
        machine.hook(ROSTER_NEXT, self.on_roster_next, 0)
        machine.hook(ROSTER_NAME, self.on_roster_name, 0)
        machine.hook(STRICMP, self.on_stricmp, 0)
        machine.hook(STRNCPY, self.on_strncpy, 0)
        machine.hook(NOTICE, self.on_notice, 0)
        machine.hook(SEND_CHAT, self.on_send, 0)
        machine.hook(BNET_STATE, self.on_state, 0)
        self.state_block, stub = self.make_state_block()
        self.stub_address = stub
        machine.hook(stub, self.on_virtual_call, 0)

    # the string functions, implemented here because these runs have no CRT initialised
    def on_strtok(self, current):
        """One strtok step: it keeps a save pointer and NUL-terminates in memory as the real one does."""
        text = _u32(current.arg(0))
        start = text if text else self.token_save
        data = bytearray(cstr(self.machine, start)) if start else bytearray()
        offset = 0
        while offset < len(data) and data[offset] in DELIMITER:
            offset += 1
        end = offset
        while end < len(data) and data[end] not in DELIMITER:
            end += 1
        token = 0
        if offset < len(data):
            self.machine.mu.mem_write(start + end, b"\x00")     # the real strtok does this too
            token = start + offset
            self.token_save = start + end + 1
        return _u32(token)

    def on_sprintf(self, current):
        """Formats into the destination it was given and records what it formatted."""
        destination, format_at = _u32(current.arg(0)), _u32(current.arg(1))
        values = [_u32(current.arg(at + 2)) for at in range(cstr(self.machine, format_at).count(b"%s"))]
        text = cstr(self.machine, format_at).replace(b"%s", b"\x00").split(b"\x00")
        built = bytearray()
        for at, piece in enumerate(text):
            built += piece
            if at < len(values):
                built += cstr(self.machine, values[at])
        self.machine.mu.mem_write(destination, bytes(built) + b"\x00")
        self.log.append(("sprintf", [cstr(self.machine, value) for value in values]))
        return _u32(len(built))

    def on_stricmp(self, current):
        """Compares two C strings ignoring case; only the sign decides the walk."""
        first = cstr(self.machine, _u32(current.arg(0))).lower()
        second = cstr(self.machine, _u32(current.arg(1))).lower()
        self.log.append(("stricmp", first, second))
        if first == second:
            return 0
        return -1 if first < second else 1

    def on_strncpy(self, current):
        """Copies and zero-pads to the count, as strncpy does."""
        destination, source = _u32(current.arg(0)), _u32(current.arg(1))
        count = _u32(current.arg(2))
        text = cstr(self.machine, source)[:count] + b"\x00"
        self.machine.mu.mem_write(destination, text.ljust(count, b"\x00")[:count])
        self.log.append(("strncpy", text.rstrip(b"\x00")))
        return destination

    # the game's own helpers, answered from the case
    def on_prefix(self, current):
        self.log.append(("prefix", cstr(self.machine, _u32(current.mu.reg_read(UC_X86_REG_EAX))),
                         cstr(self.machine, _u32(current.arg(0)))))
        return _u32(self.case["prefix_answer"])

    def on_roster_next(self, current):
        entries = self.case["roster_addresses"]
        step = self.roster_step
        self.roster_step += 1
        self.log.append(("roster_next", step))
        return _u32(entries[step] if step < len(entries) else 0)

    def on_roster_name(self, current):
        entry = _u32(current.mu.reg_read(UC_X86_REG_ECX))
        self.log.append(("roster_name", cstr(self.machine, entry + ROSTER_NAME_AT)))
        return entry + ROSTER_NAME_AT

    def on_notice(self, current):
        """The notice's argument is a struct: two marker bytes and the text at +0x1a."""
        argument = _u32(current.mu.reg_read(UC_X86_REG_ECX))
        first = self.machine.read(argument + 1, 1)[0]
        second = self.machine.read(argument + NOTICE_SECOND_AT, 1)[0]
        self.log.append(("notice", first, second, cstr(self.machine, argument + NOTICE_TEXT_AT)))
        return 0

    def on_send(self, current):
        struct = _u32(current.mu.reg_read(UC_X86_REG_ECX))
        self.log.append(("send", bytes(self.machine.read(struct, 0x40))))
        return 0

    def on_state(self, current):
        """The Battle.net state object, or null when the case says there is none."""
        answers = bool(self.case["state_answers"])
        self.log.append(("state", answers))
        return _u32(self.state_block) if answers else 0

    def on_virtual_call(self, current):
        """The object's slot at +0x14: called with ECX the line it formatted."""
        self.log.append(("virtual",))


def token_starts(line):
    """Where each space-separated token of a line begins: strtok's own walking order."""
    starts, offset = [], 0
    while offset < len(line):
        while offset < len(line) and line[offset] in DELIMITER:
            offset += 1
        if offset >= len(line):
            break
        starts.append(offset)
        while offset < len(line) and line[offset] not in DELIMITER:
            offset += 1
    return starts


def model(case, mutation=None):
    """What the run must produce: the call log and the returned EAX."""
    line, command = case["line"], case["command"]
    log = []

    log.append(("prefix", command, line))                                    # 0x47c212: the check itself
    if not case["prefix_answer"] and mutation != "gate_skipped":            # 0x47c219: not this word
        after = line[len(command):len(command) + 1]
        if after not in (b"", b" "):                                         # 0x47c228: nor at a word end
            return log, 0
    starts = token_starts(line)

    name = line[starts[1]:line.find(b" ", starts[1])] if len(starts) > 1 and \
        line.find(b" ", starts[1]) >= 0 else (line[starts[1]:] if len(starts) > 1 else b"")
    message = line[starts[2]:] if len(starts) > 2 else b""      # the copy runs to the line's NUL
    if mutation == "message_from_first_token":
        message = line[starts[0]:] if starts else b""
    if mutation == "message_stops_at_delimiter" and len(starts) > 2:
        stop = line.find(b" ", starts[2])
        message = line[starts[2]:stop] if stop >= 0 else message

    if len(starts) < 3:                                                     # 0x47c293: the usage path
        argument = command if mutation != "usage_text_wrong_argument" else line
        text = b"<BattleNet>: Correct usage is: " + argument + b" (name) (message)"
        log.append(("sprintf", [argument]))
        if mutation != "notice_skipped":
            log.append(("notice", NOTICE_FIRST_MARK, NOTICE_SECOND_MARK, text))
        return log, 1

    if case["flag"]:                                                        # 0x47c2fe: the roster walk
        compared = name if mutation != "token_roles_swapped" else message
        for step, entry in enumerate(case["roster"]):
            log.append(("roster_next", step))
            log.append(("roster_name", entry))
            log.append(("stricmp", entry.lower(), compared.lower()))
            if entry.lower() == compared.lower():
                log.append(("strncpy", message))
                kind, packet_type = PACKET_KIND, PACKET_TYPE
                language = case["language"]
                if mutation == "packet_type_wrong":
                    packet_type += 1
                if mutation == "language_byte_wrong":
                    language = 0
                body = bytes([kind, packet_type, language]) + message + b"\x00"
                log.append(("send", body + b"\x00" * (0x40 - len(body))))
                return log, 1
        log.append(("roster_next", len(case["roster"])))                    # the call that ends it

    first = command if mutation != "token_roles_swapped" else message
    second = name if mutation != "token_roles_swapped" else command
    log.append(("sprintf", [first, second, message]))
    state = case["state_answers"]
    log.append(("state", bool(state)))
    if state and mutation != "virtual_call_dropped":
        log.append(("virtual",))
    return log, 1


def build(machine, case):
    """Writes the case's line, command word and roster entries into memory."""
    line = machine.put(case["line"] + b"\x00")
    command = machine.put(case["command"] + b"\x00")
    case["roster_addresses"] = []
    for entry in case["roster"]:
        block = machine.alloc(0x100)
        machine.mu.mem_write(block + ROSTER_NAME_AT, entry + b"\x00")
        case["roster_addresses"].append(block)
    return line, command


def fixed_cases():
    """One case per path through the function."""
    def case(line, flag, roster=(), language=0x19, state=True):
        return {"line": line, "command": b"/w", "flag": flag, "prefix_answer": 0,
                "roster": list(roster), "language": language, "state_answers": state}

    return [
        case(b"/w Bob hello there", 1, (b"Alice", b"Bob")),                 # a match with a fourth token
        case(b"/w Carol hi", 1, (b"Dave",)),                                 # no match: the line goes out
        case(b"/w Erin hi", 0, (b"Erin",)),                                  # a zero flag skips the walk
        case(b"/w Bob", 1, (b"Alice",)),                                     # two tokens: the usage text
        {"line": b"/wxyz Bob hi", "command": b"/w", "flag": 1, "prefix_answer": 0, "roster": [],
         "language": 0x19, "state_answers": True},                           # a word inside a word
        case(b"/w Frank yo", 1, (b"Bob", b"Frank"), language=7),             # a match with another language
    ]


def random_case(rng):
    names = [bytes(rng.choice(b"abcdefg") for _ in range(rng.randrange(1, 6))) for _ in range(rng.randrange(0, 3))]
    spoken = bytes(rng.choice(b"hijk") for _ in range(rng.randrange(1, 8)))
    return {"line": f"/w {names[0].decode() if names else 'Al'} {spoken.decode()}".encode(),
            "command": b"/w", "flag": rng.choice((0, 1)), "prefix_answer": 0, "roster": names,
            "language": rng.randrange(0, 256), "state_answers": bool(rng.randrange(0, 2))}


def compare(rig, seed, count, mutation=None):
    """Runs the fixed and the random cases; returns the first difference or None."""
    rng = random.Random(seed)
    fixed = fixed_cases()
    for number in range(max(count, len(fixed))):
        one = fixed[number] if number < len(fixed) else random_case(rng)
        line, command = build(rig.machine, one)
        rig.reset(one)
        rig.machine.w32(LANGUAGE_BYTE, _u32(one["language"]))
        got = rig.machine.call(FUNC, one["flag"], regs={"eax": line, "ebx": command})
        want_log, want_eax = model(one, mutation)
        if list(rig.log) != [tuple(entry) for entry in want_log]:
            got_log, want = list(rig.log), [tuple(entry) for entry in want_log]
            for at in range(max(len(got_log), len(want))):
                have = got_log[at] if at < len(got_log) else None
                expected = want[at] if at < len(want) else None
                if have != expected:
                    return f"case {number}: call {at} is {have}, the model says {expected}"
            return f"case {number}: {len(got_log)} calls against the expected {len(want)}"
        if _u32(got) != _u32(want_eax):
            return f"case {number}: EAX is {got}, the model says {want_eax}"
    return None


MUTATIONS = [
    "gate_skipped",                # a line that is not this command still goes on
    "token_roles_swapped",         # the name and the message traded
    "message_from_first_token",    # the message taken from the command word instead
    "usage_text_wrong_argument",   # the usage text naming the whole line instead of the command
    "notice_skipped",              # the usage path prints nothing
    "packet_type_wrong",           # the packet's type byte off by one
    "language_byte_wrong",         # the language byte sent as zero
    "message_stops_at_delimiter",  # the message taken as one token instead of the rest of the line
    "virtual_call_dropped",        # the Battle.net object's slot +0x14 not called
]


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d (default: bin/game.exe in the data folder emu.py finds)")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()

    exe = args.exe or Path(emu.data_path()) / "bin" / "game.exe"
    rig = Rig(exe)
    difference = compare(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    total = max(args.count, len(fixed_cases()))
    print(f"ok: {total} FUN_{FUNC:08x} Battle.net whisper command cases, 0 differences")
    if args.mutation_check:
        for name in MUTATIONS:
            caught = compare(rig, args.seed, args.count, name)
            if not caught:
                raise SystemExit(f"FAIL mutation {name} was not caught")
            print(f"caught {name}: {caught[:140]}")


if __name__ == "__main__":
    main()