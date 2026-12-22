# SPDX-License-Identifier: GPL-3.0-or-later
"""FUN_00514ec0 on game.exe 1.14d, against a model written from its disassembly.

Run: cd tools/emu && .venv/bin/python ui_sound_play.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00514ec0

`ui_sound_play` plays one UI sound by name (0x514ec0..0x514fb0, fastcall the
name in ECX; names.tsv 00514ec0, docs/research/re/src-frontier.md):

    DAT_008817fc zero: return at once, EAX untouched
    EnterCriticalSection (slot 0x6cc218) with the section 0x8817c4
    record = DAT_00881800, the list head; null: leave and return
    the inline strcmp finds the first record whose +0 name equals the
    argument (byte for byte, case-sensitive; the next link at +0x5c)
    none: leave and return
    found: scan the eight sample slots at DAT_0x8817dc; a slot is playable
    when its +0x34 channel count equals the record's +0x58 and
    sample_key_get (FUN_00515710, the key at +0x1c) answers 0. The first
    playable slot runs:
        sample_reset (FUN_00516140)
        sample_load_wav (FUN_005155d0): the sample, the record's +0x50
          data and its +0x54 size
        FUN_005157b0 with 0xff (the mix step)
        sample_play (FUN_005156a0)
    LeaveCriticalSection (slot 0x6cc214) with the section 0x8817c4; the
    return EAX is the leave's answer on each path past the gate.

The two import slots are taken over (one word each, the section recorded)
and the five callees hooked: sample_key_get performs its real effect (it
answers the +0x1c key it reads), the rest record their arguments and answer
1 (the mix records its 0xff level). The fixtures seed the globals region
per case — the gate, the eight sample slots and the list head — with record
blocks (0x85 bytes, as ui_sound_load builds them) and sample blocks (first
word non-zero) filled from a pattern that holds no zero byte. The state
observable reads the globals region back, so a stray store shows.
`--mutation-check` plants one defect per run; a mutant must be caught by a
fixed case. Fixed fixtures cover the gate at 0, the null list, a name that
matches nothing, the channel-count gate and the busy-key gate across the
slots, the free slot at the array's end, an exhausted scan, a
three-record chain, the case-sensitive compare and the empty name.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x514EC0                  # ui_sound_play
KEY_GET = 0x515710               # sample_key_get: answers the +0x1c key
RESET = 0x516140                 # sample_reset
LOAD_WAV = 0x5155D0              # sample_load_wav: fastcall plus the size word
MIX = 0x5157B0                   # the mix step (volume 0xff from here)
PLAY = 0x5156A0                  # sample_play
ENTER_IMPORT = 0x6CC218          # the EnterCriticalSection slot
LEAVE_IMPORT = 0x6CC214          # the LeaveCriticalSection slot
SECTION = 0x8817C4               # the sound lock's section address
SAMPLES = 0x8817DC               # the eight sample slots
GATE = 0x8817FC                  # the sound-up gate word
LIST = 0x881800                  # the record list head
SLOT_COUNT = 8
RECORD_SIZE = 0x85
SAMPLE_SIZE = 0x60
DATA_SIZE = 0x40
FIRST_WORD_OFF = 0x0             # a zero first word would assert inside sample_key_get
OTHER_OFF = 0x18                 # a dword beside the key: the key_field_wrong mutant reads it
KEY_OFF = 0x1C
CHAN_OFF = 0x34                  # the sample's channel count
REC_DATA_OFF = 0x50
REC_SIZE_OFF = 0x54
REC_CHAN_OFF = 0x58
NEXT_OFF = 0x5C
MIX_LEVEL = 0xFF
SEED = 0x5A                      # the pattern seed of the fresh blocks
CALL_LIMIT = 100000


def pattern(size, seed=SEED):
    """A block with no zero byte in it, so a missed store shows anywhere."""
    return bytes((((i * 7 + seed) & 0x7F) | 0x80) for i in range(size))


class Rig:
    """One emulator; the case seeds the globals region, the records and the
    eight samples, and the hooks record the calls."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.calls = []
        self.leave_answer = 0
        machine = self.machine
        stands = (emu.STUB + 16 * (len(machine.slots) + 1),
                  emu.STUB + 16 * (len(machine.slots) + 2))
        machine.slots[stands[0]] = ("EnterCriticalSection", self.on_enter)
        machine.slots[stands[1]] = ("LeaveCriticalSection", self.on_leave)
        machine.w32(ENTER_IMPORT, stands[0])
        machine.w32(LEAVE_IMPORT, stands[1])
        machine.hook(KEY_GET, self.on_key, 0)
        machine.hook(RESET, self.on_reset, 0)
        machine.hook(LOAD_WAV, self.on_load, 1)
        machine.hook(MIX, self.on_mix, 0)
        machine.hook(PLAY, self.on_play, 0)

    def on_enter(self, e):
        self.calls.append(("enter", e.arg(0)))
        return (0, 1)

    def on_leave(self, e):
        self.calls.append(("leave", e.arg(0)))
        return (self.leave_answer, 1)

    def on_key(self, e):
        sample = e.mu.reg_read(UC_X86_REG_ECX)
        self.calls.append(("key", sample))
        return e.r32(sample + KEY_OFF)          # the real effect: the +0x1c key

    def on_reset(self, e):
        self.calls.append(("reset", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1

    def on_load(self, e):
        self.calls.append(("load", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 1

    def on_mix(self, e):
        self.calls.append(("mix", e.mu.reg_read(UC_X86_REG_ECX),
                           e.mu.reg_read(UC_X86_REG_EDX)))
        return 1

    def on_play(self, e):
        self.calls.append(("play", e.mu.reg_read(UC_X86_REG_ECX)))
        return 1

    def setup(self, spec):
        """A spec: the gate word, the name, the record chain (name, channels,
        size), the eight samples (channels, key) and the leave answer. The
        globals region, the records and the samples are seeded here."""
        m = self.machine
        self.calls = []
        self.leave_answer = spec["leave_answer"]
        m.w32(GATE, spec["gate"])
        samples = []
        for i, s in enumerate(spec["samples"]):
            addr = m.alloc(SAMPLE_SIZE, zero=False)
            m.mu.mem_write(addr, pattern(SAMPLE_SIZE, SEED + 0x11 * i))
            m.w32(addr + FIRST_WORD_OFF, 1)
            m.w32(addr + OTHER_OFF, 0)
            m.w32(addr + KEY_OFF, s["key"])
            m.w32(addr + CHAN_OFF, s["channels"])
            samples.append(dict(s, addr=addr))
        for i, s in enumerate(samples):
            m.w32(SAMPLES + 4 * i, s["addr"])
        chain = spec["records"]
        addrs = [m.alloc(RECORD_SIZE, zero=False) for _ in chain]
        records = {}
        for i, (rspec, addr) in enumerate(zip(chain, addrs)):
            m.mu.mem_write(addr, pattern(RECORD_SIZE, SEED + 0x2B + i))
            m.mu.mem_write(addr, rspec["name"] + b"\x00")
            data = m.alloc(DATA_SIZE, zero=False)
            m.mu.mem_write(data, pattern(DATA_SIZE, SEED + 0x57 + i))
            nxt = addrs[i + 1] if i + 1 < len(addrs) else 0
            m.w32(addr + REC_DATA_OFF, data)
            m.w32(addr + REC_SIZE_OFF, rspec["size"])
            m.w32(addr + REC_CHAN_OFF, rspec["channels"])
            m.w32(addr + NEXT_OFF, nxt)
            records[addr] = {"name": rspec["name"], "data": data,
                             "size": rspec["size"], "channels": rspec["channels"],
                             "next": nxt}
        list_head = addrs[0] if addrs else 0
        m.w32(LIST, list_head)
        name_buf = m.alloc(len(spec["name"]) + 1, zero=False)
        m.mu.mem_write(name_buf, spec["name"] + b"\x00")
        return {"gate": spec["gate"], "name": spec["name"], "name_buf": name_buf,
                "records": records, "list": list_head, "samples": samples,
                "leave_answer": spec["leave_answer"],
                "state_expect": tuple(s["addr"] for s in samples)
                + (spec["gate"], list_head)}

    def run(self, case):
        """The call; the function has no fatal path of its own."""
        eax = self.machine.call(FUNC, ecx=case["name_buf"], limit=CALL_LIMIT)
        eip = self.machine.mu.reg_read(UC_X86_REG_EIP)
        if eip != emu.RET_MAGIC:
            raise RuntimeError(f"did not return (EIP {eip:#x})")
        return eax

    def observe(self, case, eax):
        m = self.machine
        words = tuple(m.r32(SAMPLES + 4 * i) for i in range(SLOT_COUNT))
        words += (m.r32(GATE), m.r32(LIST))
        return {"calls": list(self.calls), "eax": eax, "state": words}


def rec(name, channels=2, size=0x40):
    return {"name": name, "channels": channels, "size": size}


def samp(channels=2, key=0):
    return {"channels": channels, "key": key, "other": 0}


def case(gate, name, records, samples, leave_answer):
    return {"gate": gate, "name": name, "records": records, "samples": samples,
            "leave_answer": leave_answer}


def fixed_cases():
    """The gate at 0; the null list; a name that matches nothing; the play
    through a channel-mismatched and a busy slot; the free slot at the
    array's end; an exhausted scan with a size-equal channel; a
    three-record chain playing the first slot; the case-sensitive compare;
    the empty name."""
    return [
        case(0, b"click", [], [samp() for _ in range(SLOT_COUNT)], 0x55AA0001),
        case(1, b"click", [], [samp() for _ in range(SLOT_COUNT)], 0x55AA0002),
        case(1, b"click", [rec(b"menu"), rec(b"options")],
             [samp() for _ in range(SLOT_COUNT)], 0x55AA0003),
        case(1, b"click", [rec(b"click", channels=2, size=0x40)],
             [samp(3), samp(2, key=0x11223344), samp(2), samp(1), samp(1),
              samp(1), samp(1), samp(1)], 0x55AA0004),
        case(1, b"click", [rec(b"click", channels=2)],
             [samp(1), samp(1), samp(1), samp(1), samp(2, key=0x11),
              samp(2, key=0x22), samp(2, key=0x33), samp(2)], 0x55AA0005),
        case(1, b"click", [rec(b"click", channels=2, size=1)],
             [samp(1), samp(2, key=0x11), samp(2, key=0x22), samp(2, key=0x33),
              samp(2, key=0x44), samp(2, key=0x55), samp(2, key=0x66),
              samp(2, key=0x77)], 0x55AA0006),
        case(1, b"click", [rec(b"alpha"), rec(b"beta"), rec(b"click", channels=2)],
             [samp(2), samp(2, key=0x11), samp(2, key=0x22), samp(2, key=0x33),
              samp(2, key=0x44), samp(2, key=0x55), samp(2, key=0x66),
              samp(2, key=0x77)], 0x55AA0007),
        case(1, b"click", [rec(b"Click", channels=2)],
             [samp() for _ in range(SLOT_COUNT)], 0x55AA0008),
        case(1, b"", [rec(b"", channels=2)],
             [samp(2)] + [samp(1) for _ in range(SLOT_COUNT - 1)], 0x55AA0009),
    ]


NAMES = (b"click", b"menu", b"options", b"alpha", b"beta", b"", b"Click")


def random_case(rng):
    """A gate up 9 times in 10, 0..3 records with pool names, the argument
    name drawn from the pool and the record names (so a match is common),
    and eight samples with random channel counts, 60% of them free."""
    gate = 0 if rng.random() < 0.1 else 1
    records = [rec(rng.choice(NAMES), channels=rng.randrange(3),
                   size=rng.randrange(0x100))
               for _ in range(rng.randrange(0, 4))]
    pool = list(NAMES) + [r["name"] for r in records]
    name = rng.choice(pool)
    samples = [samp(channels=rng.randrange(3),
                    key=0 if rng.random() < 0.6 else rng.getrandbits(32) | 1)
               for _ in range(SLOT_COUNT)]
    return case(gate, name, records, samples, rng.getrandbits(32) | 1)


def model(case, mutation=None):
    """What the function should do, from the disassembly and the case only."""
    calls = []
    state = case["state_expect"]
    if case["gate"] == 0 and mutation != "gate_check_dropped":
        return {"calls": calls, "eax": 0, "state": state}
    section = SECTION + 4 if mutation == "enter_section_wrong" else SECTION
    calls.append(("enter", section))
    rec_at = case["list"]
    found = None
    while rec_at != 0:
        r = case["records"][rec_at]
        hit = (r["name"] != case["name"] if mutation == "name_match_inverted"
               else r["name"] == case["name"])
        if hit:
            found = rec_at
            break
        if mutation == "name_walk_stops_early":
            break
        rec_at = r["next"]
    if found is not None:
        r = case["records"][found]
        slot = 1 if mutation == "slot_scan_off_by_one" else 0
        limit = 7 if mutation == "slot_bound_short" else SLOT_COUNT
        chosen = None
        while slot < limit:
            s = case["samples"][slot]
            chan = r["size"] if mutation == "channel_field_wrong" else r["channels"]
            if s["channels"] == chan:
                calls.append(("key", s["addr"]))
                key = s["other"] if mutation == "key_field_wrong" else s["key"]
                free = (key != 0 if mutation == "key_check_inverted"
                        else key == 0)
                if free:
                    chosen = slot
                    break
            slot += 1
        if chosen is not None:
            s = case["samples"][chosen]
            if mutation != "reset_skipped":
                calls.append(("reset", s["addr"]))
            if mutation == "load_args_swapped":
                calls.append(("load", s["addr"], r["size"], r["data"]))
            else:
                calls.append(("load", s["addr"], r["data"], r["size"]))
            level = 0xFE if mutation == "mix_level_wrong" else MIX_LEVEL
            calls.append(("mix", s["addr"], level))
            calls.append(("play", s["addr"]))
    if mutation != "leave_omitted":
        calls.append(("leave", SECTION))
    eax = 0 if mutation == "eax_is_zero" else case["leave_answer"]
    return {"calls": calls, "eax": eax, "state": state}


MUTATIONS = ("gate_check_dropped", "enter_section_wrong", "name_match_inverted",
             "name_walk_stops_early", "slot_scan_off_by_one", "slot_bound_short",
             "channel_field_wrong", "key_check_inverted", "key_field_wrong",
             "reset_skipped", "load_args_swapped", "mix_level_wrong",
             "leave_omitted", "eax_is_zero")

OBSERVABLES = ("calls", "eax", "state")


def brief(value, limit=240):
    """A bounded repr, so a long value still fits in one message."""
    text = repr(value)
    return text if len(text) <= limit else text[:limit] + "...)"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model, else None."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    rig.cases_run = len(cases)                      # what the ok line reports
    for number, spec in enumerate(cases):
        try:
            case = rig.setup(spec)
            eax = rig.run(case)
            got = rig.observe(case, eax)
        except RuntimeError as err:
            return f"case {number} FUN_{FUNC:08x} spec={spec!r}: {err}"
        want = model(case, mutation)
        for name in OBSERVABLES:
            if got[name] != want[name]:
                return (f"case {number} FUN_{FUNC:08x} spec={spec!r} {name}: "
                        f"got={brief(got[name])} want={brief(want[name])}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261216)
    parser.add_argument("--count", type=int, default=60)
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
    rig = Rig(str(exe))
    difference = check(rig, args.seed, args.count)
    if difference:
        raise SystemExit(f"FAIL {difference}")
    print(f"ok: {rig.cases_run} cases for FUN_{FUNC:08x} ui_sound_play")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")


if __name__ == "__main__":
    main()
