# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_0066aa80 (anim_data_record_find) in stock game.exe 1.14d.

    cd tools/emu && .venv/bin/python anim_data_record_find.py --exe /path/to/game.exe --mutation-check

# gaps-runs: 0066aa80

FUN_0066aa80 (`0x66aa80..0x66aafd`, `ret 0x10`) reads the timing of one
AnimData.d2 record and its event frame, by name. The four stack words are a
name buffer (the COF name the callers build — FUN_0066aa20 passes the address
of an out slot built by FUN_0064fa00, unnamed-frontier.md:518) and three out
pointers; its only caller is FUN_0062a710 at 0x62a7bb (XrefsTo on 2026-12-17,
/tmp/t533_xref.txt).

1. `FUN_0066a8f0(name)` (plain RET, the AnimTbls lookup of datatbls.md:257)
   takes the name in EBX: it uppercases the buffer in place, sums its bytes to
   a bucket (& 0xff) and walks that bucket's chain. A zero answer means no
   record.
2. No record — `FUN_00611d20()` (the getter of the global at 0x96c8a4,
   datatbls.md:257/:862) answers the header, and the defaults come out:
   `+0x40c` nFrames 0x800 and `+0x410` nAnimSpeed 0x100 (datatbls.md:420),
   *out2 = the frame count, *out3 = the speed, *out4 reads *out2 back (the
   stored word again) and the return is 0.
3. A record answers 1 with *out2 = record+8, *out3 = record+0xc — the same two
   fields the header defaults sit at — and *out4 = the first index below
   min(record+8, 0x90) whose flag byte at record+0x10+i is set: the event
   (hit) frame d2d reads into `AnimTiming.action` (gamedata.hpp "event frame
   (the hit)"), or the bound itself when none is set.

## The oracle

The two callees are hooked — the lookup uppercases the name buffer as it logs,
so its in-place write is checked too — and the record and header are planted in
emu memory; the model computes the three out words, the return and the log.

`--mutation-check` flips one prediction per defect, walking the fixed list
first so `--count 1` reaches it.

No counterpart in d2d as one function: the timing side feeds `timing_of`'s
cache (gamedata.cpp) and the event frame is read by the COF loader.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBX

GAME_SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x66AA80
LOOKUP = 0x66A8F0              # FUN_0066a8f0(name in EBX): the AnimTbls lookup, plain RET
HEADER_GET = 0x611D20          # FUN_00611d20(): returns [0x96c8a4], the header block
FRAMES_OFF = 0x40C             # the header's default nFrames (0x800)
SPEED_OFF = 0x410              # the header's default nAnimSpeed (0x100)
REC_FRAMES = 0x8               # a record's frame-count word
REC_SPEED = 0xC                # a record's animation-speed word
EVENT_BASE = 0x10              # its per-frame event flag bytes
EVENT_CAP = 0x90               # the scan stops here whatever the count says
DEFAULT_FRAMES = 0x800
DEFAULT_SPEED = 0x100
CALL_LIMIT = 5000


class CaseFailure(Exception):
    pass


def _u32(v):
    return v & 0xFFFFFFFF


def _upper(s):
    out = bytearray()
    for b in s:
        c = chr(b)
        if "a" <= c <= "z":
            c = c.upper()
        out.append(ord(c))
    return bytes(out)


class Rig:
    def __init__(self, machine):
        self.machine = machine
        self.log = []                    # (kind, arguments) in call order
        self.answers = {}                # the lookup's record and the header

    def install(self):
        m = self.machine

        def lookup(e):
            name = _u32(e.mu.reg_read(UC_X86_REG_EBX))
            raw = bytearray()
            for b in e.read(name, 64):
                if not b:
                    break
                raw.append(b)
            up = _upper(bytes(raw))
            e.mu.mem_write(name, bytes(up) + b"\0" * (len(raw) - len(up) + 1))
            self.log.append(("lookup", name))
            return _u32(self.answers["record"])

        def header(e):
            self.log.append(("header"))
            return _u32(self.answers["header"])

        m.hook(LOOKUP, lookup, 0)
        m.hook(HEADER_GET, header, 0)


def build(machine, seed, **overrides):
    """A name buffer, a planted record and a planted header."""
    rng = random.Random(seed)
    name = _u32(machine.alloc(0x20))
    text = rng.choice(("smoketrail", "MissileFire1", "".join(
        chr(rng.randrange(ord("A"), ord("z") + 1)) for _ in range(rng.randrange(1, 6)))))
    flags = bytes(rng.choice((0, 0, rng.randrange(1, 256))) for _ in range(EVENT_CAP))
    flags += bytes(EVENT_CAP)                     # zeroed past the cap: the mutant scan reads up to frames
    cfg = {"name": name, "text": text,
           "record": rng.random() < 0.8,
           "frames": rng.choice((0, 1, 3, 4, EVENT_CAP + rng.randrange(1, 0x40))),
           "speed": rng.choice((0, 0x40, 0x100)),
           "flags": flags,
           "default_frames": rng.choice((DEFAULT_FRAMES, 0x7BE)),
           "default_speed": rng.choice((DEFAULT_SPEED, 0x64))}
    cfg.update(overrides)
    machine.mu.mem_write(name, cfg["text"].encode("latin-1") + b"\0")

    record = _u32(machine.alloc(EVENT_BASE + len(flags) + EVENT_CAP))
    machine.w32(record + REC_FRAMES, _u32(cfg["frames"]))
    machine.w32(record + REC_SPEED, _u32(cfg["speed"]))
    machine.mu.mem_write(record + EVENT_BASE, bytes(cfg["flags"]))
    header = _u32(machine.alloc(0x4A4))
    machine.w32(header + FRAMES_OFF, _u32(cfg["default_frames"]))
    machine.w32(header + SPEED_OFF, _u32(cfg["default_speed"]))
    return dict(cfg, record_word=record if cfg["record"] else 0, header_word=header)


def arm(rig, cfg):
    rig.answers = {"record": _u32(cfg["record_word"]), "header": _u32(cfg.get("header_word", 0))}


def expected(machine, cfg, claim):
    """The call log, the three out words and the answer."""
    name = _u32(cfg["name"])
    log = [("lookup", name)]
    after = text_after(cfg, claim)
    if not cfg["record"]:
        log.append(("header"))
        frames = _u32(cfg["default_frames"])
        speed = _u32(cfg["default_speed"])
        slot = 0 if claim == "default_echo_dropped" else frames
        return log, (frames, speed, slot), after, 1 if claim == "miss_returns_one" else 0
    record = _u32(cfg["record_word"])
    frames = _u32(machine.r32(record + REC_FRAMES))
    speed = _u32(machine.r32(record + REC_SPEED))
    if claim == "timing_words_swapped":
        out_frames, out_speed = speed, frames
    else:
        out_frames, out_speed = frames, speed
    flags = cfg["flags"]
    limit = frames if claim == "cap_dropped" else EVENT_CAP
    slot = min(frames, limit)          # the count itself, or 0x90 once the cap bites first
    for i in range(min(frames, limit)):
        marked = flags[i] != 0 if claim != "event_test_inverted" else flags[i] == 0
        if marked:
            slot = i
            break
    return log, (out_frames, out_speed, slot), after, 1


def text_after(cfg, claim):
    up = _upper(cfg["text"].encode("latin-1"))
    return up if claim != "uppercasing_skipped" else cfg["text"].encode("latin-1")


def verify(machine, rig, cfg, claim=None):
    rig.log.clear()
    out2 = _u32(machine.alloc(4))
    out3 = _u32(machine.alloc(4))
    out4 = _u32(machine.alloc(4))
    want_log, (want_f, want_s, want_slot), want_text, want_ret = expected(machine, cfg, claim or "")
    ret = _u32(machine.call(FUNC, _u32(cfg["name"]), out2, out3, out4,
                            regs={"ebx": 0x5A5A5A5A}, limit=CALL_LIMIT))
    if ret != want_ret:
        raise CaseFailure(f"return: got {ret} want {want_ret}")
    if rig.log != want_log:
        raise CaseFailure(f"call log: got {rig.log} want {want_log}")
    for out, want in ((out2, want_f), (out3, want_s), (out4, want_slot)):
        got = _u32(machine.r32(out))
        if got != want:
            raise CaseFailure(f"out word: got {got:#x} want {want:#x}")
    name = _u32(cfg["name"])
    raw = bytearray()
    for b in machine.read(name, 64):
        if not b:
            break
        raw.append(b)
    if bytes(raw) != want_text:
        raise CaseFailure(f"name after the lookup: got {bytes(raw)!r} want {want_text!r}")
    ebx = _u32(machine.mu.reg_read(UC_X86_REG_EBX))
    if ebx != 0x5A5A5A5A:
        raise CaseFailure(f"EBX not restored: got {ebx:#x}")
    return False


def run_case(machine, rig, cfg, claim=None):
    try:
        verify(machine, rig, cfg, claim=claim)
    except CaseFailure as err:
        raise SystemExit(f"case failed: {err}") from None


# deterministic fixed cases: each name forces the fields that exercise one path
FIXED = (
    ("record_found_event_set", {"record": True, "frames": 4, "speed": 0x100,
                                "flags": bytes((0, 0, 7, 9) + (200,) * (EVENT_CAP - 4))}),
    ("record_all_flags_clear", {"record": True, "frames": 3, "speed": 0x40,
                                "flags": bytes(EVENT_CAP)}),
    ("record_zero_count", {"record": True, "frames": 0, "speed": 0x100}),
    ("record_over_cap", {"record": True, "frames": EVENT_CAP + 0x30, "speed": 0x64,
                         "flags": bytes((0,) * (EVENT_CAP + 0x18) + (0xF0,) * 0x18)}),
    ("no_record_defaults", {"record": False}),
    ("mixed_case_name_found", {"record": True, "text": "MissileFire2",
                               "frames": 2, "speed": 0xFF,
                               "flags": bytes((5,) + (0,) * (EVENT_CAP - 1))}),
)

CLAIMS = ("miss_returns_one", "event_test_inverted", "cap_dropped",
          "default_echo_dropped", "timing_words_swapped", "uppercasing_skipped")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=60)
    parser.add_argument("--seed", type=int, default=20261217)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")
    exe = args.exe
    env_var = os.environ.get("D2_GAME_EXE")
    if exe is None:
        exe = Path(env_var) if env_var else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != GAME_SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    machine = emu.Emu(str(exe))
    rig = Rig(machine)
    rig.install()

    fixed = []
    for index, (name, over) in enumerate(FIXED):
        cfg = build(machine, 671_085 + index * 61, **over)
        arm(rig, cfg)
        run_case(machine, rig, cfg, None)
        fixed.append((name, cfg))
    made = len(fixed)

    seed = args.seed
    while made < args.count:
        cfg = build(machine, seed + made)
        arm(rig, cfg)
        try:
            verify(machine, rig, cfg)
        except CaseFailure as err:
            raise SystemExit(f"random case failed (seed {seed + made}): {err}") from None
        made += 1
    print(f"ok: {made} cases for FUN_0066aa80 anim_data_record_find")

    if args.mutation_check:
        for claim in CLAIMS:
            caught = False
            probe = 0
            while not caught and probe < 60:      # fixed cases first, then random probes
                cfg = dict(fixed[probe][1]) if probe < len(fixed) else build(machine, seed + 8000 + probe)
                arm(rig, cfg)
                try:
                    verify(machine, rig, cfg, claim=claim)
                except CaseFailure:
                    caught = True
                probe += 1
            if not caught:
                raise SystemExit(f"mutant {claim} was not caught")
            print(f"caught FUN_0066aa80.{claim}")
        print("mutants ok")


if __name__ == "__main__":
    main()