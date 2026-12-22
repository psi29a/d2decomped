#!/usr/bin/env python3
"""Save header read `FUN_0043c8a0` under Unicorn, against game.exe.

The save-folder scan (char-select.md, FUN_00438f70) lists a character when this
function reads its header: with ECX the file name and EDX the 0x22-byte stat
string out. A null first byte of the name reports line 0xe9 and exits -1. The
save folder comes from save_path_resolve (FUN_00407050), the CRT formats
"%s%s.d2s" (0x6d4230) and fopen takes it "rb"; a null handle returns 0 with
nothing written. Up to 0x2000 bytes are read through the CRT fread wrapper
(0x684782); at least 8 and the magic 0xaa55aa55 are required. The version word
at +4 picks the layout: at most 0x5b is the old one, which then also needs at
least 0x82 bytes read and a version of at least 0x47; above it the new layout
needs at least 0x14f bytes and a version of at most 0x60. Old fields: status
word +0x18, class +0x22, level +0x24, appearance +0x26, colours +0x36; new:
status +0x24, class +0x28, level +0x2b, appearance +0x88, colours +0x98. The
stat string is FUN_006bbf40's two-byte form (v|0x80, (v>>7)|0x80 — run natively
here): +0 the word 0xe; +2 eleven appearance bytes, the table at 0x70ccc8 when
the source byte is 0; +0xd class + 1 with a byte wrap; +0xe eleven colour
bytes; +0x19 the level byte; +0x1a the status word encoded; +0x1c the pair for
0; +0x1e..+0x20 0xff and +0x21 0. Any version gate failure returns 0 through
fclose; success returns 1.

Run:
    cd tools/emu && .venv/bin/python save_header_read.py --exe ../../../deps/bin/game.exe
    cd tools/emu && .venv/bin/python save_header_read.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX

# gaps-runs: 0043c8a0
FUNC = 0x43C8A0
NAME = "save_header_read"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
ASSERT = 0x408090                 # assert_caller_address, line word on the stack
REPORT = 0x408A60                 # the internal-error report
EXIT = 0x681E09                   # the CRT exit thunk, one stack word
PATH_RESOLVE = 0x407050           # save_path_resolve: ECX buffer, EDX size
SPRINTF = 0x6823FD                # _sprintf via the CRT wrapper
FOPEN = 0x68239A                  # _fopen via the CRT wrapper
FREAD = 0x684782                  # crt_fread (the fread_s wrapper, no limit)
FCLOSE = 0x681FDC                 # _fclose
RETADDR = 0x0043C8C5              # what our assert hook hands back as "the caller"
MAGIC = 0xAA55AA55
OLD_MAX = 0x5B                    # the old layout takes versions up to here
OLD_MIN_VER = 0x47
OLD_MIN_READ = 0x82
NEW_MIN_READ = 0x14F
NEW_MAX = 0x60
DEFAULTS = 0x70CCC8               # the default appearance bytes when +0 is 0
OUT_LEN = 0x22                    # the stat string's size
OUT_MARK = 0xA5                   # nonzero initial byte so a failed read cannot hide a write
LIMIT = 200_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


class Terminated(Exception):
    """FUN_00681e09 does not return."""


def u32(value):
    return value & M32


def build_header(case):
    """The file bytes a case stands for; the fields sit at the layout's offsets."""
    version = u32(case.get("version", 0x60))
    buf = bytearray(0x400)
    buf[0:4] = u32(MAGIC).to_bytes(4, "little")
    buf[4:8] = version.to_bytes(4, "little")
    old = version <= OLD_MAX
    if case.get("magic_bad"):
        buf[0:4] = (MAGIC + 1).to_bytes(4, "little")
    status = u32(case.get("status", 0x1234)) & 0xFFFF
    status_at = 0x18 if old else 0x24
    buf[status_at:status_at + 2] = status.to_bytes(2, "little")
    class_byte_at = 0x22 if old else 0x28
    buf[class_byte_at] = u32(case.get("class_byte", 7)) & 0xFF
    level_at = 0x24 if old else 0x2B
    buf[level_at] = u32(case.get("level_byte", 0x9A)) & 0xFF
    appearance_at = 0x26 if old else 0x88
    appearance = case.get("appearance", [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11])
    for index in range(11):
        buf[appearance_at + index] = u32(appearance[index]) & 0xFF
    colours_at = 0x36 if old else 0x98
    colours = case.get("colours", [0xA1, 0xB2, 0xC3, 0xD4, 0xE5, 0xF6,
                                   0x17, 0x28, 0x39, 0x4A, 0x5B])
    for index in range(11):
        buf[colours_at + index] = u32(colours[index]) & 0xFF
    return bytes(buf), old


class Rig:
    """The emulated game with the CRT side hooked; the encoder runs natively."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        machine.hook(PATH_RESOLVE, self.on_path_resolve, 0)
        machine.hook(SPRINTF, self.on_sprintf, 0)
        machine.hook(FOPEN, self.on_fopen, 0)
        machine.hook(FREAD, self.on_fread, 0)
        machine.hook(FCLOSE, self.on_fclose, 0)

    def on_assert(self, machine):
        self.s["events"].append(("assert", machine.arg(0)))
        return RETADDR

    def on_report(self, machine):
        self.s["events"].append(("report", (machine.arg(0), machine.arg(1))))
        return 0x2C

    def on_exit(self, machine):
        self.s["events"].append(("exit", machine.arg(0)))
        raise Terminated()

    def on_path_resolve(self, machine):
        buf = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        size = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        self.s["a_path"] = buf
        self.s["events"].append(("path_resolve", buf, size))
        directory = self.s.get("directory", b"C:\\Save\\")
        machine.mu.mem_write(buf, directory + b"\0" * (size - len(directory)))
        return 1

    def on_sprintf(self, machine):
        dst = machine.arg(0)
        fmt = machine.read(machine.arg(1), 8).split(b"\0")[0]
        first = machine.read(machine.arg(2), 64).split(b"\0")[0]
        second = machine.read(machine.arg(3), 64).split(b"\0")[0]
        self.s["events"].append(("sprintf", dst, fmt, first, second))
        formatted = first + second + b".d2s"
        machine.mu.mem_write(dst, formatted + b"\0")
        self.s["a_name"] = dst
        return len(formatted)

    def on_fopen(self, machine):
        name = machine.read(machine.arg(0), 64).split(b"\0")[0]
        mode = machine.read(machine.arg(1), 8).split(b"\0")[0]
        self.s["events"].append(("fopen", name, mode))
        return u32(self.s.get("handle", 0x5A5A) if not self.s.get("open_fails") else 0)

    def on_fread(self, machine):
        self.s["a_file"] = machine.arg(0)
        self.s["events"].append(("fread", machine.arg(1), machine.arg(2), machine.arg(3)))
        data, _old = self.s["header"]
        count = u32(self.s.get("read_count", 0x400))
        machine.mu.mem_write(machine.arg(0), data[:min(count, len(data))])
        return count

    def on_fclose(self, machine):
        self.s["events"].append(("fclose", machine.arg(0)))
        return 0

    def run(self, case):
        """Place the name and out buffer, call the read, collect events."""
        machine = self.machine
        directory = case.get("directory", b"C:\\Save\\")
        name = case.get("name", b"Hero")
        handle = u32(case.get("handle", 0x5A5A))
        out = machine.alloc(OUT_LEN + 16, zero=True)
        machine.mu.mem_write(out, bytes((OUT_MARK,)) * OUT_LEN)

        self.s = {"events": [], "directory": directory, "handle": handle,
                  "open_fails": case.get("open_fails", False),
                  "read_count": u32(case.get("read_count", 0x400)),
                  "header": build_header(case)}

        empty = case.get("null_name")        # the gate reads the first byte itself
        if empty:
            name = b""
        name_block = machine.alloc(len(name) + 8, zero=True)
        machine.mu.mem_write(name_block, name + b"\0")

        try:
            result = machine.call(FUNC, ecx=name_block, edx=out, limit=LIMIT)
        except Terminated:
            result = None
        ctx = {key: self.s.get(key) for key in ("a_path", "a_name", "a_file")}
        got = {"result": result, "events": list(self.s["events"]), "ctx": ctx,
               "out": bytes(machine.read(out, OUT_LEN)), "out_guard": machine.r32(out + OUT_LEN)}
        return got


def parse(case, mutation, ctx):
    """The model: which gates run and what comes back."""
    events = []
    directory = case.get("directory", b"C:\\Save\\")
    name = case.get("name", b"Hero")
    handle = u32(case.get("handle", 0x5A5A))
    formatted = directory + name + b".d2s"

    if case.get("null_name"):
        events += [("assert", 0xE9), ("report", (0x6CC837, RETADDR)), ("exit", M32)]
        return {"result": None, "events": events, "out": None}

    events.append(("path_resolve", ctx["a_path"], 0x400))
    events.append(("sprintf", ctx["a_name"], b"%s%s.d2s", directory, name))
    if case.get("open_fails"):
        events.append(("fopen", formatted, b"rb"))
        return {"result": 0, "events": events, "out": None}
    events.append(("fopen", formatted, b"rb"))

    version = u32(case.get("version", 0x60))
    count = u32(case.get("read_count", 0x400))
    old_max = OLD_MAX if mutation != "old_upper_off_by_one" else OLD_MAX - 1
    read_min_new = NEW_MIN_READ if mutation != "new_min_read_off" else NEW_MIN_READ - 1

    events.append(("fread", 1, 0x2000, handle))
    if count < 8:
        events.append(("fclose", handle))
        return {"result": 0, "events": events, "out": None}
    if case.get("magic_bad") and mutation != "magic_check_skipped":
        events.append(("fclose", handle))
        return {"result": 0, "events": events, "out": None}

    header, _old = build_header(case)
    defaults = bytes(DEFAULTS_BYTES)
    old_layout = version <= old_max
    if mutation == "layouts_swapped_old":
        old_layout = version > OLD_MAX              # the mutant reads new offsets for old files
    status = u32(case.get("status", 0x1234)) & 0xFFFF
    class_byte = u32(case.get("class_byte", 7)) & 0xFF

    if old_layout:
        low_version = version < (OLD_MIN_VER + (mutation == "old_min_version_off"))
        if count < OLD_MIN_READ or low_version:
            events.append(("fclose", handle))
            return {"result": 0, "events": events, "out": None}
    else:
        high = version > (NEW_MAX + (mutation == "new_max_off"))
        if count < read_min_new or high:
            events.append(("fclose", handle))
            return {"result": 0, "events": events, "out": None}

    # the successful write, from the file bytes at the layout's offsets
    out = bytearray()
    out += bytes([0x8E, 0x80])                       # FUN_006bbf40 of the word 0xe
    appearance_at = (0x26 if old_layout else 0x88) + (1 if mutation == "appearance_offset_off" else 0)
    appearance = header[appearance_at:appearance_at + 11]
    use_defaults = appearance[0] == 0 and mutation != "default_marker_zeroed"
    out += defaults if use_defaults else bytes(appearance)
    out += bytes([class_byte if mutation == "class_no_wrap" else (class_byte + 1) & 0xFF])
    colours_at = (0x36 if old_layout else 0x98) + (1 if mutation == "colours_offset_off" else 0)
    out += header[colours_at:colours_at + 11]
    level_at = (0x24 if old_layout else 0x2B) + (1 if mutation == "level_offset_off" else 0)
    out += bytes([header[level_at]])
    shift = 8 if mutation == "status_second_shift_8" else 7
    out += bytes([status & 0xFF | 0x80, (status >> shift) & 0xFF | 0x80])
    out += bytes([0x80, 0x80])                       # the pair for the word 0
    out += bytes([0xFF, 0xFF, 0xFF, 0x00])

    events.append(("fclose", handle))
    return {"result": 1, "events": events, "out": bytes(out[:OUT_LEN])}


DEFAULTS_BYTES = None               # filled by main from the real table's bytes


def compare(got, want_model):
    """The first difference between the run and the model, or None."""
    a = None if got["result"] is None else u32(got["result"])
    b = None if want_model["result"] is None else u32(want_model["result"])
    if a != b:
        return f"result: got={a!r} want={b!r}"
    if got["events"] != list(want_model["events"]):
        return f"events:\n  got ={got['events']}\n  want={list(want_model['events'])}"
    want_out = want_model["out"]
    if want_out is None:
        want_out = bytes((OUT_MARK,)) * OUT_LEN
    if got["out"] != want_out:
        for index, (x, y) in enumerate(zip(got["out"], want_out)):
            if x != y:
                return f"out byte {index:#x}: got=0x{x:02x} want=0x{y:02x}"
        return f"out length: got={len(got['out'])} want={len(want_out)}"
    if got["out_guard"] != 0:
        return "out guard word past the 0x22 bytes was written"
    return None


def fixed_cases():
    """One deterministic case per gate and field offset."""
    return [
        {"null_name": True},                                        # 0: the error path
        {"open_fails": True},                                       # 1: no file, nothing written
        {"version": 0x50, "read_count": 0x90},                      # 2: the old layout succeeds
        {"version": 0x47, "read_count": 0x82},                      # 3: both old boundaries pass
        {"version": 0x46, "read_count": 0x90},                      # 4: the version too low
        {"version": 0x50, "read_count": 0x81},                      # 5: the read too short
        {"version": 0x5B, "read_count": 0x200,                      # 6: the old upper boundary
         "status": 0xABCD, "class_byte": 3, "level_byte": 0x44},
        {"version": 0x60, "read_count": 0x150},                     # 7: the new layout succeeds
        {"version": 0x5C, "read_count": 0x14F},                     # 8: both new boundaries pass
        {"version": 0x61, "read_count": 0x200},                     # 9: the version too high
        {"version": 0x60, "read_count": 0x14E},                     # 10: the new read short by one
        {"magic_bad": True, "version": 0x60, "read_count": 0x200},  # 11: the wrong magic
        {"version": 0x60, "read_count": 7},                         # 12: fewer than 8 bytes
        {"version": 0x50, "read_count": 0x90,                       # 13: the default appearance
         "appearance": [0, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11]},
        {"version": 0x60, "read_count": 0x150, "class_byte": 0xFF}, # 14: the class byte wraps
        {"version": 0x50, "read_count": 0x90,                       # 15: distinct field values
         "status": 0x2A31, "class_byte": 0x7E, "level_byte": 0xB7},
        {"version": 0x60, "read_count": 0x150,                      # 16: new offsets hold
         "status": 0x9C37, "class_byte": 0x41, "level_byte": 0x5D},
        {"version": 0x5B, "read_count": 0x200, "status": 0xFFFF,    # 17: the encoder's high bits
         "class_byte": 0, "level_byte": 0},
    ]


def random_case(rng):
    """Randomised versions, counts and field bytes around every gate."""
    version = rng.choice([rng.randrange(0x40, 0x70), OLD_MAX, OLD_MIN_VER, NEW_MAX + 1])
    case = {"version": version}
    old = version <= OLD_MAX
    read_gate, version_floor = (OLD_MIN_READ, OLD_MIN_VER) if old else (NEW_MIN_READ, None)
    case["read_count"] = rng.choice([read_gate, max(0, read_gate - 1), rng.randrange(8, 0x400)])
    if rng.random() < 0.2:
        case["magic_bad"] = True
    if rng.random() < 0.15:
        case["open_fails"] = True
        return case
    case["status"] = rng.randrange(1 << 16)
    case["class_byte"] = rng.choice([rng.randrange(1 << 8), 0xFF, 0])
    case["level_byte"] = rng.randrange(1 << 8)
    case["appearance"] = [0 if rng.random() < 0.3 else rng.randrange(1, 256)
                          for _ in range(11)]
    case["colours"] = [rng.randrange(1 << 8) for _ in range(11)]
    return case


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    global DEFAULTS_BYTES
    rng = random.Random(seed)
    if DEFAULTS_BYTES is None:
        DEFAULTS_BYTES = bytes(rig.machine.read(DEFAULTS, 11))
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case, mutation, got["ctx"])
        difference = compare(got, want_model)
        if difference:
            return (f"case {index} version={case.get('version')} "
                    f"read_count={hex(case.get('read_count', 0x400))} {difference}")
    return None


MUTATIONS = [
    "old_upper_off_by_one",
    "old_min_version_off",
    "new_min_read_off",
    "magic_check_skipped",
    "layouts_swapped_old",
    "class_no_wrap",
    "level_offset_off",
    "status_second_shift_8",
    "default_marker_zeroed",
    "appearance_offset_off",
    "colours_offset_off",
    "new_max_off",
]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261221)
    parser.add_argument("--count", type=int, default=80)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_0043c8a0 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_0043c8a0.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_0043c8a0")


if __name__ == "__main__":
    main()