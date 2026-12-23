# SPDX-License-Identifier: GPL-3.0-or-later
"""The 0x419790 storm request queue of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python sfile_request_queue.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: 00419790

`FUN_00419790` (0x419790..0x4198c8, RET 0x34) takes thirteen stack words and
arrives with EDI holding the file object; XrefsTo on 2026-12-19 lists three
call sites in FUN_00419c00 and one in FUN_0041aad0. storm-file.md names this
entry the request queue: requests of ".?AUREQUEST@@" linked through the head
pair {0x708364, 0x708368}, with sfile_request_release (names.tsv) covering the
unlink half that the null-allocation repair walks here.

Words 2 and 4 both zero report error 0x57 through FUN_0041c340 and answer 0
without touching anything. Otherwise EnterCriticalSection runs, then
storm_mem_alloc(0x44, ".?AUREQUEST@@", -2, 8) — measured RET 0x10, so its hook
takes four words. An answer zeroes the node's two link words; a null one instead
walks the head pair through the release formula (slot ~C when C is signed-
negative, else 0x708364 + C - [T+4], the slot taking T and [T+4] taking C back)
and clears the pair, which leaves EAX at 0x708364 used as a pseudo-node and
writes each field through a null ESI. Either way the tail relink runs — the
node takes the old head value as its prev and [[old head]+4] as its next, the
old head takes the node and 0x708364 becomes the node — then the thirteen words
land at the offsets this page's table lists (word 1 passes through an adjust
when [EDI+0x110] reads -1), the counts at [EDI+0x144] and [word6+0x4c] go up by
one, LeaveCriticalSection runs, and SetEvent on [0x779054] follows word 12. The
node comes back in EAX; zero on the other two paths. `--mutation-check` plants
one defect at a time in the model and requires each of them to be caught.
Checks game.exe only.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn import x86_const, UC_PROT_ALL
from unicorn.x86_const import UC_X86_REG_ESP

import emu


FUNC = 0x419790
NAME = "sfile_request_queue"
BASE = emu.STACK + emu.STACK_SIZE - 0x1000
N_STACK_WORDS = 13                             # RET 0x34
CALL_LIMIT = 100_000
CS_WORD = 0x779068                             # the critical section address pushed
HEAD_WORD = 0x708364                           # the requests list head pair ...
HEAD_TWO = 0x708368                            # ... first word, then second
EVENT_HANDLE_WORD = 0x779054                   # the SetEvent handle global
HANDLE_VALUE = 0x1BAD_BEEF                     # planted into it per run
ALLOC = 0x413020                               # storm_mem_alloc: RET 0x10 measured, pops four words
ASSERT = 0x41C340                              # the error reporter: RET 0x4 measured, pops one word
ERR_CODE = 0x57                                # the code the closed gate reports
IAT_ENTER = 0x6CC218                           # EnterCriticalSection
IAT_LEAVE = 0x6CC214                           # LeaveCriticalSection
IAT_TICK = 0x6CC260                            # GetTickCount
IAT_EVENT = 0x6CC130                           # SetEvent
RTTI_FILE = 0x7083F0                           # the image string ".?AUREQUEST@@" passed to alloc
REQ_SIZE = 0x44                                # the REQUEST allocation size
LINE_WORD = 0xFFFFFFFE                         # -2 as the body pushes it
FLAGS_WORD = 8                                 # the flags argument
LOW_PAGE = 0x1000                              # mapped at zero for the null-ESI writes
LOW_BASE = 0xE5E5_0000                         # the word at absolute address a is LOW_BASE + a
NODE_FILLER = b"\xC7"                          # untouched node bytes keep this pattern
EDI_FILLER = b"\xE1"                           # the file object's untouched bytes
NODE_FILLER_WORD = 0xC7C7_C7C7                 # one filler word of that pattern
WORD12_WAKE = 0x0000_FACE                      # the event word the fixed case plants
ADJUST_TABLE_WORD = 0xBADD_0001                # the word added after a downward shift
POS_C = 0x1234_5678                            # the positive slot value the node_pos shape uses
SLOT_MARK_NEG = 0xCAFE_0001                    # the planted words at both slot targets
SLOT_MARK_POS = 0xCAFE_0002
IN_ESI = 0x1A1A_1A1A                           # the incoming ESI the exit POP restores
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"


def u32(value):
    return value & 0xFFFF_FFFF


def s32(value):
    value = u32(value)
    return value - 0x1_0000_0000 if value >= 0x8000_0000 else value


def fixed_cases():
    """Shapes over the gate, both queue states, both repair branches and the counters."""
    cases = []

    def add(note, **kw):
        kw.setdefault("gate2", 1)
        kw.setdefault("gate4", 0)
        kw.setdefault("tick", 0x1234_5678)
        kw.setdefault("head", "empty")
        kw.setdefault("fail_alloc", False)
        kw.setdefault("edi_mode", "plain")
        kw.setdefault("stream", False)
        index = len(cases)
        cases.append(dict(index=index, note=note, canary=u32(0x1BAD_C0DE + index * 0x111), **kw))

    add("a typical append onto the self-pointing empty head")
    add("words two and four both zero report 0x57", gate2=0, gate4=0)
    add("word two alone opens the body", gate2=7)
    add("word four alone opens the body", gate4=9)
    add("an append after a node whose head word two is negative", head="node_neg")
    add("a null allocation repairs the negative-slot pair", fail_alloc=True, head="node_neg")
    add("a null allocation walks the positive-slot formula", fail_alloc=True, head="node_pos")
    add("a null allocation onto the empty head reads through absolute four",
        fail_alloc=True, head="empty")
    add("word twelve nonzero wakes the event", event=True)
    add("the -1 handle word adjusts word one downward", edi_mode="minus_one",
        word0=0x8000_0001)
    add("high-bit words everywhere", gate2=0x8000_0000, gate4=0x8000_0001, tick=0xD000_0000)
    add("the stream reference takes its count bump", stream=True)
    return cases


def random_case(rng, index):
    words = [u32(rng.getrandbits(32)) for _ in range(N_STACK_WORDS)]
    if rng.random() < 0.1:
        words[1] = 0                            # the closed gate occasionally
        words[3] = 0
    if rng.random() < 0.3:
        words[11] = WORD12_WAKE
    return dict(index=index, note="random", canary=u32(0x1BAD_C0DE + index * 0x111),
                tick=rng.getrandbits(32),
                head=rng.choice(("empty", "node_neg", "node_pos")),
                fail_alloc=rng.random() < 0.25,
                edi_mode="minus_one" if rng.random() < 0.3 else "plain",
                stream=rng.random() < 0.3, words=words)


def materialize_words(case):
    """The thirteen stack words for a fixed case: seeded filler plus its overrides."""
    if case.get("words") is not None:
        return list(case["words"])
    rng = random.Random(case["index"] * 7919 + 13)
    words = [u32(rng.getrandbits(32)) for _ in range(N_STACK_WORDS)]
    words[1] = u32(case["gate2"])
    words[3] = u32(case["gate4"])
    if "word0" in case:
        words[0] = u32(case["word0"])
    if case.get("event"):
        words[11] = WORD12_WAKE
    return words


class Rig:
    """One emulator with the allocation, the reporter and the four imports replaced."""

    def __init__(self, machine):
        self.m = machine
        self.log = []
        self.addr = {}
        self.script = {}
        self.words = []
        machine.mu.mem_map(0, LOW_PAGE, UC_PROT_ALL)     # absolute writes of the failure path
        for iat, name, handler in ((IAT_ENTER, "EnterCS", self.on_enter),
                                   (IAT_LEAVE, "LeaveCS", self.on_leave),
                                   (IAT_TICK, "Tick", self.on_tick),
                                   (IAT_EVENT, "Event", self.on_event)):
            stub = machine.r32(iat)                      # the import's stub address from the image
            machine.slots[stub] = (name, handler)
        machine.hook(ALLOC, self.on_alloc, 4)
        machine.hook(ASSERT, self.on_assert, 1)

    def on_enter(self, e):
        self.log.append(("ENTER", u32(e.arg(0))))
        return (0, 1)                                   # stdcall: the callee pops its word

    def on_leave(self, e):
        self.log.append(("LEAVE", u32(e.arg(0))))
        return (0, 1)

    def on_tick(self, e):
        self.log.append(("TICK",))
        return (u32(self.script["tick"]), 0)            # no arguments: nothing to pop

    def on_event(self, e):
        self.log.append(("EVENT", u32(e.arg(0))))
        return (1, 1)                                   # stdcall: the callee pops its word

    def on_alloc(self, e):
        args = tuple(u32(e.arg(i)) for i in range(4))
        self.log.append(("ALLOC",) + args)
        return u32(self.script["alloc_answer"])

    def on_assert(self, e):
        self.log.append(("ASSERT", u32(e.arg(0))))
        return 0

    def plant(self, case):
        """The objects, the three head-pair shapes and the low page; returns the words."""
        m = self.m
        node = u32(m.alloc(0x80))
        m.mu.mem_write(node, NODE_FILLER * 0x80)
        stream_obj = u32(m.alloc(0x60))
        m.mu.mem_write(stream_obj, b"\x5A" * 0x60)
        edi_obj = u32(m.alloc(0x150))
        m.mu.mem_write(edi_obj, EDI_FILLER * 0x150)
        table = u32(m.alloc(16))
        m.w32(table, ADJUST_TABLE_WORD)
        m.w32(edi_obj + 0x144, 0)                       # the count starts at zero
        m.w32(edi_obj + 0x118, table)                   # read only when the handle word is -1
        m.w32(edi_obj + 0x110, u32(-1) if case["edi_mode"] == "minus_one" else 0)
        m.w32(EVENT_HANDLE_WORD, HANDLE_VALUE)
        first = target = None
        head = case["head"]
        if head == "empty":
            m.w32(HEAD_WORD, HEAD_WORD)                 # self-pointing as in the image
            m.w32(HEAD_TWO, 0)
        else:
            first = u32(m.alloc(0x60))
            m.mu.mem_write(first, NODE_FILLER * 0x60)
            target = u32(m.alloc(16))
            if head == "node_neg":
                m.w32(target, SLOT_MARK_NEG)
                # the negative branch leaves [first+4] alone; the restore writes C over it
            else:
                m.w32(first + 4, u32(POS_C + HEAD_WORD - target))   # the slot resolves to target
                m.w32(target, SLOT_MARK_POS)
            m.w32(HEAD_WORD, first)
            m.w32(HEAD_TWO, u32(~target) if head == "node_neg" else POS_C)
        for address in range(0, 0x60, 4):
            m.w32(address, u32(LOW_BASE + address))
        words = materialize_words(case)
        words[5] = stream_obj if case["stream"] else 0  # word 6 is dereferenced when nonzero
        case["words"] = words
        self.addr = {"node": node, "stream": stream_obj, "edi": edi_obj,
                     "first": first, "target": target}
        self.script = {"tick": u32(case["tick"]),
                       "alloc_answer": 0 if case["fail_alloc"] else node}
        self.words = words
        return words


def simulate(case, rig, mutation):
    """What the run should leave: the log, the state probes and the registers."""
    m = rig.m
    words = case["words"]
    node, stream_obj, edi_obj = (rig.addr[key] for key in ("node", "stream", "edi"))
    gate_open = words[1] != 0 or words[3] != 0
    body = gate_open or mutation == "gate_runs_when_both_zero"
    log = []
    state = {}
    answer = 0
    if not body:
        if mutation != "gate_off_skips_assert":
            code = ERR_CODE + (1 if mutation == "assert_code_is_0x58" else 0)
            log.append(("ASSERT", code))
    else:
        log.append(("ENTER", CS_WORD))
        log.append(("ALLOC", REQ_SIZE, RTTI_FILE, LINE_WORD, FLAGS_WORD))
        log.append(("TICK",))                         # the 0x419852 call runs inside the body
        fail = case["fail_alloc"] and mutation != "alloc_failure_stored_as_success"
        old_head = u32(m.r32(HEAD_WORD))
        head_two = u32(m.r32(HEAD_TWO))
        first = rig.addr["first"]
        if not fail:
            # the answer relinks onto the old head value read from the first head word
            prev_source = head_two if mutation == "relink_prev_from_head_two" else old_head
            state[u32(node)] = u32(prev_source)
            state[u32(node + 4)] = u32(m.r32(old_head + 4))
            # a dropped probe would compare nothing, so the mutant expects the pre-run word
            state[u32(old_head + 4)] = (u32(m.r32(old_head + 4))
                                        if mutation == "old_head_next_not_updated"
                                        else u32(node))
            state[u32(HEAD_WORD)] = old_head if mutation == "new_head_not_installed" else u32(node)
            state[u32(node + 0x3C)] = NODE_FILLER_WORD  # nothing stores there
        else:
            # the null answer leaves EAX at the head address and walks the pair
            if old_head != 0:
                next_slot = u32(m.r32(old_head + 4))
                slot = (u32(~head_two) if s32(head_two) < 0
                        else u32(head_two + (HEAD_WORD - next_slot)))
                # a dropped probe would compare nothing, so the mutant expects the planted word
                state[u32(slot)] = (u32(m.r32(slot)) if mutation == "repair_slot_not_written"
                                    else old_head)
                state[u32(old_head + 4)] = (u32(m.r32(old_head + 4))
                                            if mutation == "restore_missing" else head_two)
            # the tail then runs with a cleared head: absolute four is read, given to the
            # second head word, and zeroed by the null ESI; 0x419827 puts the pseudo-node back
            state[u32(HEAD_WORD)] = HEAD_WORD
            state[u32(HEAD_TWO)] = u32(m.r32(4))
            state[4] = 0
            for offset in (0x0, 0x4, 0x3C):             # the unclaimed node block stays planted
                state[u32(node + offset)] = NODE_FILLER_WORD
        # the field stores run through ESI: the node on an answer, absolute addresses otherwise
        base = node if not fail else 0
        handle_word = u32(m.r32(edi_obj + 0x110))
        adjust = (handle_word == 0xFFFF_FFFF) if mutation != "adjust_inverted" \
            else handle_word != 0xFFFF_FFFF
        word_one = words[0]
        value_one = word_one
        if adjust:
            table_word = u32(m.r32(u32(m.r32(edi_obj + 0x118))))
            shifted = s32(word_one) >> 1 if mutation == "shift_is_arithmetic" else u32(word_one) >> 1
            value_one = u32(shifted + table_word)
        tick_value = u32(u32(case["tick"]) + (0 if mutation == "tick_base_dropped" else words[7]))
        fields = {0x08: words[9], 0x0C: edi_obj, 0x10: word_one, 0x14: value_one,
                  0x18: u32(tick_value), 0x1C: words[8], 0x20: words[1], 0x24: words[2],
                  0x28: words[3], 0x2C: words[4], 0x30: words[5], 0x34: words[6],
                  0x38: words[10], 0x40: words[12]}
        for offset, value in fields.items():
            state[u32(base + offset)] = u32(value)
        # the counts go up inside the body whichever way the allocation went
        state[u32(edi_obj + 0x144)] = (u32(m.r32(edi_obj + 0x144))
                                       + (0 if mutation == "file_count_skipped" else 1))
        if words[5] != 0:
            stream_base = u32(words[5])
            state[u32(stream_base + 0x4C)] = (u32(m.r32(u32(stream_base + 0x4C)))
                                              + (0 if mutation == "stream_count_skipped" else 1))
        # the old head keeps its own word 0, and the success path leaves the slot alone
        if first is not None:
            state[u32(first)] = u32(m.r32(first))
        if not fail and first is not None:
            state[u32(rig.addr["target"])] = u32(m.r32(rig.addr["target"]))
        log.append(("LEAVE", CS_WORD))
        if words[11] != 0 and mutation != "event_skipped":
            handle = HANDLE_VALUE if mutation != "event_handle_wrong" else u32(m.r32(HEAD_TWO))
            log.append(("EVENT", handle))
        answer = node if not fail else 0
    return {"log": tuple(log), "state": state,
            "registers": {"eax": u32(answer), "ebx": case["canary"],
                          "esi": IN_ESI, "edi": u32(edi_obj)}}


def describe_log(got, want):
    """A short line naming the first differing log entry."""
    for number, (g, w) in enumerate(zip(got, want, strict=False)):
        if g != w:
            return f"entry {number}: got={g!r} want={w!r}"
    return f"{len(got)} logged calls, want {len(want)}"


def describe_state(got, want):
    """A short line naming the first differing state probe."""
    for address in sorted(want):
        if got.get(address) != want[address]:
            return (f"word at 0x{address:08x}: got=0x{got.get(address, 0):08x} "
                    f"want=0x{want[address]:08x}")
    return "the state probes agree"


def check(seed, count, machine, rig, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = list(fixed_cases())
    while len(cases) < count:
        cases.append(random_case(rng, len(cases)))
    for number, case in enumerate(cases):
        words = rig.plant(case)
        want = simulate(case, rig, mutation)
        machine.call(FUNC, *words,
                     regs={"ebx": u32(case["canary"]), "esi": IN_ESI,
                           "edi": u32(rig.addr["edi"])},
                     limit=CALL_LIMIT)
        got_log = tuple(tuple(entry) for entry in rig.log)
        rig.log.clear()
        want_log = tuple(want["log"])
        if got_log != want_log:
            return (f"case {number} {case['note']}: log: "
                    f"{describe_log(got_log, want_log)}")
        got_state = {address: u32(machine.r32(address)) for address in want["state"]}
        if got_state != want["state"]:
            return (f"case {number} {case['note']}: state: "
                    f"{describe_state(got_state, want['state'])}")
        for name in want["registers"]:
            value = u32(machine.mu.reg_read(getattr(x86_const, "UC_X86_REG_" + name.upper())))
            if value != want["registers"][name]:
                return (f"case {number} {case['note']}: {name}: got=0x{value:08x} "
                        f"want=0x{want['registers'][name]:08x}")
        esp = machine.mu.reg_read(UC_X86_REG_ESP)
        if esp != BASE:
            return f"case {number}: final ESP is 0x{esp:08x}, want 0x{BASE:08x}"
    return None


MUTATIONS = (
    "gate_runs_when_both_zero",         # the body runs over a closed gate
    "gate_off_skips_assert",            # the closed gate reports nothing
    "assert_code_is_0x58",              # the reporter receives 0x58 instead of 0x57
    "alloc_failure_stored_as_success",  # the null answer still fields a node and relinks
    "repair_slot_not_written",          # the repair leaves the old head's slot alone
    "restore_missing",                  # the repaired node keeps its pre-run next word
    "relink_prev_from_head_two",        # the new node takes the second head word as its prev
    "old_head_next_not_updated",        # the old head keeps pointing where it did
    "new_head_not_installed",           # 0x708364 keeps the old head value
    "tick_base_dropped",                # node +0x18 forgets word eight's addend
    "adjust_inverted",                  # the adjust runs when the handle word is not -1
    "shift_is_arithmetic",              # the downward shift keeps the sign bit
    "event_skipped",                    # a set word twelve wakes nothing
    "event_handle_wrong",               # SetEvent receives some other handle value
    "file_count_skipped",               # the file object's count stays planted
    "stream_count_skipped",             # the stream reference's count stays planted
)


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261219)
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2_GAME_EXE")
                              or Path(emu.data_path()) / "bin" / "game.exe")
    if not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    if hashlib.sha256(Path(exe).read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    message = check(options.seed, options.count, machine, rig)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(options.seed, options.count, machine, rig, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                raise SystemExit(f"MUTATION NOT CAUGHT: {name}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()