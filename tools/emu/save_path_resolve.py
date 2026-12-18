# SPDX-License-Identifier: GPL-3.0-or-later
"""Verify FUN_00407050 (save_path_resolve) in game.exe 1.14d.

Run: cd tools/emu && .venv/bin/python save_path_resolve.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_00407050

`FUN_00407050` (0x407050..0x407250) is the save folder the docs describe in
character-save-read.md:15 (`MOV EDX,0x400` / `LEA ECX,[EBP-0x5f4]` /
`CALL FUN_00407050`), char-select.md:205 (the folder `FindFirstFileA`
walks for `*.d2s`), automap.md:292 and frontend-mainmenus.md:142.
`XrefsTo 0x407050` on 2026-12-18 lists sixteen call sites.

    fastcall, plain RET -- ECX the caller's buffer, EDX its size
    [ebp-0x210] the size, [ebp-0x20c] a 0x104 local, [ebp-0x108] a second 0x104 local

    0040707c  buffer[0] = 0
    0040707f  FUN_00414e50("Diablo II", "NewSavePath", 1, buffer, size)
    00407084  that read succeeded -> the tail at 0x40719f
    0040708c  GetLastError() != 2 -> the tail
    0040709b  FUN_00414e50("Diablo II", "Save Path", 0, local1, 0x104)
    004070b8  that read failed -> the tail
    004070d0  local1's strlen; its last byte cut when it is '\\'
    004070f5  GetFileAttributesA(local1): -1 -> the tail, no 0x10 bit -> the tail
    00407117  user_dir_path(local2, 0x104): 0 -> the tail
    00407128  FUN_00406de0(local1, local2)
    0040712d  1 -> FUN_004135d0(buffer, local1, size), the tail
              otherwise a trailing '\\' is added to local2 (skipped when it
              already has one or when strlen + 1 == 0x104)
    00407186  FUN_00415070("Diablo II", "NewSavePath", 1, local2)
    0040719a  FUN_004135d0(buffer, local2, size)
    0040719f  the tail: GetFileAttributesA(buffer)
              -1 -> buffer[0] = 0, then the refill block at 0x4071b5
              buffer[0] != 0 -> 0x4071fb
    004071bd  refill: user_dir_path(buffer, size), then the same trailing
              '\\' fixup on buffer (skipped when size is 0), then
              FUN_00415070("Diablo II", "NewSavePath", 1, buffer)
    004071fb  size == 0 -> the epilogue at 0x40723e (EAX 0)
    00407205  the trailing '\\' fixup on buffer once more; strlen + 1 == size
              jumps to that epilogue, otherwise FUN_00406a10(buffer) makes the
              folder chain and the epilogue at 0x40722d runs

The two registry reads are `FUN_00414e50` (five stack words, `ret 0x14`) and
the write is `FUN_00415070` (four, `ret 0x10`, unnamed-frontier.md). The
per-user folder comes from `user_dir_path` (`FUN_00406d30`, runtime-support.md:69
names it as the only caller here). `FUN_00406de0` moves the old save folder to
the new one with `MoveFileA` and a `FindFirstFileA` walk of its children and
answers 1 to keep the old folder, 2 once the new one holds it; `FUN_00406a10`
is the folder-chain maker automap.md:294 and runtime-support.md:238 describe.
`FUN_004135d0` copies a string and its NUL in at most `size` bytes and leaves
the bytes past it alone, `FUN_00413750` is strlen; both run as game.exe wrote
them.

The rig allocates the caller's buffer and answers the two registry helpers,
`user_dir_path`, the move and the folder maker from the case, and answers
`GetFileAttributesA` and `GetLastError` through their import slots. The stack
is cleared before each run, so the byte `FUN_00407050` reads at `local1 - 1`
when the "Save Path" value is empty is 0. The observables are the ordered
calls, the caller's buffer, ESP and EIP.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu
from unicorn.x86_const import (UC_X86_REG_ECX, UC_X86_REG_EDI, UC_X86_REG_EDX,
                               UC_X86_REG_EIP, UC_X86_REG_ESI, UC_X86_REG_ESP)

FUNC = 0x407050
NAME = "save_path_resolve"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
REG_GET = 0x414E50            # the registry read, five stack words (ret 0x14)
REG_SET = 0x415070            # reg_set_string, four stack words (ret 0x10)
USER_DIR = 0x406D30           # user_dir_path(buf in ESI, size in EDI)
MOVE_SAVE = 0x406DE0          # the save folder move (ECX old, EDX new)
MAKE_DIRS = 0x406A10          # the folder chain maker (ECX the path)
COOKIE_CHECK = 0x681A48       # __security_check_cookie, hooked
ATTR_SLOT = 0x6CC1B0          # the import pointer, GetFileAttributesA
ERROR_SLOT = 0x6CC1B4         # the import pointer, GetLastError
KEY = 0x6CC8B8                # "Diablo II"
VALUE_NEW = 0x6CCAF4          # "NewSavePath"
VALUE_OLD = 0x6CCAE8          # "Save Path"
NEW_NAME = b"NewSavePath"
OLD_NAME = b"Save Path"
BACKSLASH = 0x5C
DIRECTORY = 0x10              # the FILE_ATTRIBUTE_DIRECTORY bit
LOCAL_SIZE = 0x104            # the two frame locals
NOT_FOUND = 2                 # ERROR_FILE_NOT_FOUND
COOKIE = 0x749DE0             # the security cookie the epilogue checks
COOKIE_ANSWER = 0x5A5A5A      # what the hooked check answers
FILL = 0xCC                   # the caller's buffer starts filled, as a reused one does
LIMIT = 400000
M32 = 0xFFFFFFFF
KEYS = ("calls", "out", "esp", "eip")


def clip(text, limit):
    """FUN_004135d0's write: the text and its NUL in at most `limit` bytes."""
    if limit <= 0:
        return b""
    chunk = bytes(text) + b"\0"
    return chunk[:limit - 1] + b"\0" if len(chunk) > limit else chunk


def text_of(chunk):
    """The bytes up to the first NUL."""
    end = chunk.find(b"\0")
    return bytes(chunk) if end < 0 else bytes(chunk[:end])


def text_at(machine, at):
    """A string in the emulated image, as bytes."""
    return machine.cstr(at).encode("latin-1")


def put(image, at, chunk):
    """One bounded write into the model's buffer image."""
    for index, byte in enumerate(chunk):
        image[at + index] = byte


def ends_with_slash(text):
    return len(text) > 0 and text[-1] == BACKSLASH


def cut_last(image, mutation):
    """0x4070d0..0x4070ec: drop one trailing backslash of the frame's local."""
    text = text_of(image)
    if mutation == "strip_off_by_one":
        return text[:len(text)]
    if mutation == "strip_dropped" or not ends_with_slash(text):
        return text
    return text[:-1]


def add_slash(image, limit, mutation):
    """The trailing-backslash fixup: the string plus '\\' and a NUL."""
    text = text_of(image)
    if mutation == "body_slash_dropped":
        return text
    if mutation != "body_slash_guard_dropped" and ends_with_slash(text):
        return text
    if mutation != "body_slash_limit_dropped" and len(text) + 1 == limit:
        return text
    return text + b"\\"


def add_slash_image(image, size, mutation):
    """The same fixup written in place into the caller's buffer."""
    text = text_of(image)
    if ends_with_slash(text) or len(text) + 1 >= len(image):
        return image
    if mutation != "tail_slash_guard_dropped" and len(text) + 1 == size:
        return image
    image[len(text)] = BACKSLASH
    if mutation != "tail_null_dropped":
        image[len(text) + 1] = 0
    return image


def add_slash_dirs(image, size, mutation):
    """The fixup at 0x407205. A path that ends in a slash keeps it and still
    reaches FUN_00406a10; the size limit jumps to the epilogue instead."""
    text = text_of(image)
    if ends_with_slash(text):
        return text
    if mutation != "dirs_slash_guard_dropped" and len(text) + 1 == size:
        return None
    if len(text) + 1 >= len(image):
        return text
    image[len(text)] = BACKSLASH
    if mutation != "dirs_null_dropped":
        image[len(text) + 1] = 0
    return text_of(image)


def set_call(text, mutation):
    """The FUN_00415070 call the body and the refill block both make."""
    name = OLD_NAME if mutation == "set_value_name_dropped" else NEW_NAME
    flags = 0 if mutation == "set_flags_dropped" else 1
    return ("set", (name, flags, text))


def parse(case, mutation, rig):
    """The model: the same path game.exe takes, its calls and its buffer."""
    (size, first, first_text, err, second, second_text, attr_local, attr_out,
     user_dir, user_dir_ok, move, refill_dir, refill_ok, dirs) = case
    calls = []
    image = bytearray(bytes((FILL,)) * rig.snap)
    slot = [0]

    def next_attr():
        value = (attr_local, attr_out)[slot[0]] if slot[0] < 2 else -1
        slot[0] += 1
        return value

    if mutation != "first_zero_dropped":
        put(image, 0, b"\0")

    calls.append(("get", (NEW_NAME, 0 if mutation == "first_get_flags_dropped" else 1,
                          size, first)))
    if first and mutation != "first_get_write_dropped":
        put(image, 0, clip(first_text, size))

    if first == 0 or mutation == "first_gate_dropped":
        calls.append(("lerror", (err,)))
        if err == (0 if mutation == "lerror_two_dropped" else NOT_FOUND) or mutation == "lerror_gate_dropped":
            cap = 0x100 if mutation == "second_get_size_wrong" else LOCAL_SIZE
            calls.append(("get", (OLD_NAME, 1 if mutation == "second_get_flags_wrong" else 0,
                                  cap, second)))
            if second or mutation == "second_gate_dropped":
                local1 = bytearray(clip(second_text, cap))
                folder = cut_last(local1, mutation)
                value = next_attr()
                calls.append(("attr", (folder, value)))
                missing = value == -1 and mutation != "attr_missing_dropped"
                is_dir = (value & DIRECTORY) != 0 or mutation == "attr_dir_dropped"
                if not missing and is_dir:
                    calls.append(("udir", (0x100 if mutation == "udir_size_wrong" else LOCAL_SIZE,
                                           user_dir_ok, user_dir)))
                    if user_dir_ok or mutation == "udir_gate_dropped":
                        local2_text = text_of(clip(user_dir, LOCAL_SIZE))
                        calls.append(("move", (folder, local2_text, move)))
                        if move == 1 and mutation != "move_gate_inverted":
                            if mutation != "body_copy_dropped":
                                bound = 0x104 if mutation == "keep_copy_size_wrong" else size
                                put(image, 0, clip(folder, bound))
                        else:
                            local2 = bytearray(clip(user_dir, LOCAL_SIZE))
                            local2 = bytearray(add_slash(local2, LOCAL_SIZE, mutation))
                            if mutation != "set_call_dropped":
                                calls.append(set_call(text_of(local2), mutation))
                            if mutation != "body_copy_dropped":
                                put(image, 0, clip(text_of(local2), size))

    value = next_attr()
    calls.append(("attr", (text_of(image), value)))
    if value == -1 and mutation != "tail_attr_missing_skipped":
        put(image, 0, b"\0")
        refill = True
    else:
        refill = text_of(image) == b"" or mutation == "tail_empty_gate_dropped"

    if refill:
        calls.append(("udir", (0x400 if mutation == "tail_user_dir_size_wrong" else size,
                               refill_ok, refill_dir)))
        put(image, 0, clip(refill_dir, size))
        if size or mutation == "tail_zero_size_dropped":
            add_slash_image(image, size, mutation)
        if mutation != "tail_set_dropped":
            calls.append(set_call(text_of(image), mutation))

    if size or mutation == "dirs_zero_size_dropped":
        moved = add_slash_dirs(image, size, mutation)
        if moved is not None and mutation != "dirs_call_dropped":
            calls.append(("dirs", (moved, dirs)))

    return finish(rig, calls, image)


def finish(rig, calls, image):
    """The cookie call both epilogues make, then the observables."""
    calls.append(("cookie", (rig.cookie,)))
    machine = rig.machine
    return {"calls": tuple(calls),
            "out": bytes(image),
            "esp": emu.STACK + emu.STACK_SIZE - 0x1000,
            "eip": machine.mu.reg_read(UC_X86_REG_EIP)}


class Rig:
    """The emulated game with the caller's buffer allocated and the folder
    helpers answered. `FUN_004135d0` and `FUN_00413750` run for real."""

    def __init__(self, exe):
        self.machine = machine = emu.Emu(exe)
        self.cookie = machine.r32(COOKIE)
        self.calls = []
        self.attr_i = 0
        self.attrs = ()
        self.last_attr = -1
        self.error = 0
        self.first = (1, b"")
        self.second = (1, b"")
        self.user_dir = b""
        self.user_dir_ok = 1
        self.refill_dir = b""
        self.refill_ok = 1
        self.move = 1
        self.dirs = 1
        self.snap = 0
        self.out = 0
        machine.hook(REG_GET, self.on_get, 5)
        machine.hook(REG_SET, self.on_set, 4)
        machine.hook(USER_DIR, self.on_user_dir, 0)
        machine.hook(MOVE_SAVE, self.on_move, 0)
        machine.hook(MAKE_DIRS, self.on_dirs, 0)
        machine.hook(COOKIE_CHECK, self.on_cookie, 0)
        for slot, name in ((ATTR_SLOT, "attr"), (ERROR_SLOT, "lerror")):
            stub = machine.r32(slot)
            machine.slots[stub] = (machine.slots[stub][0], self.import_call(name))

    def import_call(self, name):
        def handler(machine):
            self.calls.append((name, self.import_args(name, machine)))
            return (self.import_answer(name), 1 if name == "attr" else 0)
        return handler

    def import_args(self, name, machine):
        if name == "attr":
            return (text_at(machine, machine.arg(0)), self.next_attr())
        return (self.error,)

    def import_answer(self, name):
        if name == "attr":
            return self.last_attr
        return self.error

    def next_attr(self):
        value = self.attrs[self.attr_i] if self.attr_i < len(self.attrs) else -1
        self.attr_i += 1
        self.last_attr = value
        return value

    def on_get(self, machine):
        value = text_at(machine, machine.arg(1))
        flags = machine.arg(2)
        out = machine.arg(3)
        size = machine.arg(4)
        answer, text = self.first if value == NEW_NAME else self.second
        self.calls.append(("get", (value, flags, size, answer)))
        if answer and size > 0:
            machine.mu.mem_write(out, clip(text, size))
        return answer

    def run(self, case):
        """One run of FUN_00407050 with the case installed."""
        self.install(case)
        size = case[0]
        self.machine.call(FUNC, ecx=self.out, edx=size, limit=LIMIT)
        machine = self.machine
        return {"calls": tuple(self.calls),
                "out": machine.read(self.out, self.snap),
                "esp": machine.mu.reg_read(UC_X86_REG_ESP),
                "eip": machine.mu.reg_read(UC_X86_REG_EIP)}

    def on_set(self, machine):
        self.calls.append(("set", (text_at(machine, machine.arg(1)), machine.arg(2),
                                   text_at(machine, machine.arg(3)))))
        return 1

    def on_user_dir(self, machine):
        """The frame's local gets one folder, the caller's buffer the other."""
        register = machine.mu.reg_read
        buf = register(UC_X86_REG_ESI)
        size = register(UC_X86_REG_EDI)
        if buf == self.out:
            text, answer = self.refill_dir, self.refill_ok
        else:
            text, answer = self.user_dir, self.user_dir_ok
        self.calls.append(("udir", (size, answer, text)))
        machine.mu.mem_write(buf, clip(text, size))
        return answer

    def on_move(self, machine):
        register = machine.mu.reg_read
        self.calls.append(("move", (text_at(machine, register(UC_X86_REG_ECX)),
                                    text_at(machine, register(UC_X86_REG_EDX)), self.move)))
        return self.move

    def on_dirs(self, machine):
        path = text_at(machine, machine.mu.reg_read(UC_X86_REG_ECX))
        self.calls.append(("dirs", (path, self.dirs)))
        return self.dirs

    def on_cookie(self, machine):
        self.calls.append(("cookie", (machine.mu.reg_read(UC_X86_REG_ECX),)))
        return COOKIE_ANSWER

    def install(self, case):
        (size, first, first_text, err, second, second_text, attr_local, attr_out,
         user_dir, user_dir_ok, move, refill_dir, refill_ok, dirs) = case
        machine = self.machine
        machine.mu.mem_write(emu.STACK + emu.STACK_SIZE - 0x4000, b"\0" * 0x4000)
        self.snap = max(size, 1) + 0x40
        self.out = machine.alloc(self.snap)
        machine.mu.mem_write(self.out, bytes((FILL,)) * self.snap)
        self.calls = []
        self.attr_i = 0
        self.attrs = (attr_local, attr_out)
        self.error = err
        self.first = (first, bytes(first_text))
        self.second = (second, bytes(second_text))
        self.user_dir = bytes(user_dir)
        self.user_dir_ok = user_dir_ok
        self.refill_dir = bytes(refill_dir)
        self.refill_ok = refill_ok
        self.move = move
        self.dirs = dirs


def case(size=0x400, first=1, first_text=b"C:\\Saved Games\\Diablo II\\Save", err=NOT_FOUND,
         second=1, second_text=b"D:\\Diablo II\\Save", attr_local=DIRECTORY, attr_out=DIRECTORY,
         user_dir=b"C:\\Users\\d2d\\Documents\\Diablo II", user_dir_ok=1, move=1,
         refill_dir=b"C:\\Users\\d2d\\Documents\\Diablo II", refill_ok=1, dirs=1):
    return (size, first, first_text, err, second, second_text, attr_local, attr_out,
            user_dir, user_dir_ok, move, refill_dir, refill_ok, dirs)


def fixed_cases():
    """The two gates, the fallback read, the folder check, the move answers,
    the trailing-backslash guards and the zero size."""
    return [
        case(),                                                  # the read hit, a folder tail
        case(first_text=b""),                                    # an empty value in the buffer
        case(first=0, err=NOT_FOUND, move=1),                    # the fallback, the move kept
        case(first=0, err=NOT_FOUND, move=2),                    # the fallback, the move done
        case(first=0, err=NOT_FOUND, move=2,
             user_dir=b"C:\\Users\\d2d\\Documents\\Diablo II\\"),  # the guard on a folder path
        case(first=0, err=NOT_FOUND, move=2,
             user_dir=b"C:\\" + b"y" * 256),                     # strlen + 1 == 0x104
        case(first=0, err=5),                                    # the read missed with another error
        case(first=0, err=NOT_FOUND, second=0),                  # the fallback value is missing
        case(first=0, err=NOT_FOUND, second_text=b"D:\\Diablo II\\Save\\"),  # a trailing slash
        case(first=0, err=NOT_FOUND, second_text=b""),           # an empty fallback value
        case(first=0, err=NOT_FOUND, attr_local=-1),             # the folder is not there
        case(first=0, err=NOT_FOUND, attr_local=0x80),           # a file, not a directory
        case(first=0, err=NOT_FOUND, user_dir_ok=0),             # no per-user folder
        case(first=0, err=NOT_FOUND, attr_out=-1),               # the buffer's folder is gone
        case(size=0),                                            # the caller passed no size
        case(size=0, first=0, err=NOT_FOUND, move=2),            # a zero size through the body
        case(size=4, first=0, err=NOT_FOUND, attr_out=-1,
             refill_dir=b"ab"),                                  # strlen + 1 == size at the tail
        case(size=1, first_text=b""),                            # a one byte buffer
        case(first_text=b"C:\\Save\\"),                          # the value already ends in a slash
    ]


MUTATIONS = (
    "first_zero_dropped", "first_get_flags_dropped", "first_get_write_dropped",
    "first_gate_dropped", "lerror_gate_dropped", "lerror_two_dropped",
    "second_get_flags_wrong", "second_get_size_wrong", "second_gate_dropped",
    "strip_dropped", "strip_off_by_one",
    "attr_missing_dropped", "attr_dir_dropped",
    "udir_size_wrong", "udir_gate_dropped",
    "move_gate_inverted", "keep_copy_size_wrong", "body_copy_dropped",
    "body_slash_dropped", "body_slash_guard_dropped", "body_slash_limit_dropped",
    "set_value_name_dropped", "set_flags_dropped", "set_call_dropped",
    "tail_attr_missing_skipped", "tail_empty_gate_dropped",
    "tail_user_dir_size_wrong", "tail_zero_size_dropped",
    "tail_slash_guard_dropped", "tail_null_dropped", "tail_set_dropped",
    "dirs_zero_size_dropped", "dirs_slash_guard_dropped", "dirs_null_dropped",
    "dirs_call_dropped",
)


def random_case(rng):
    """Random sizes, values, answers and the two per-user folders."""
    alphabet = b"ABCXYZ\\_.0123456789:"
    def text(top):
        return bytes(rng.choice(alphabet) for _ in range(rng.randrange(0, top)))
    return case(
        size=rng.choice((0, 1, 2, 4, 0x104, 0x400, rng.randrange(0, 0x500))),
        first=rng.choice((0, 1, 1, 1)),
        first_text=text(60),
        err=rng.choice((NOT_FOUND, NOT_FOUND, 2, 3, 5, 0x7F)),
        second=rng.choice((0, 0, 1, 1, 1)),
        second_text=text(60),
        attr_local=rng.choice((-1, -1, 0, DIRECTORY, 0x30, 0x80)),
        attr_out=rng.choice((-1, 0, DIRECTORY, DIRECTORY, 0x30)),
        user_dir=text(0x110),
        user_dir_ok=rng.choice((0, 1, 1, 1)),
        move=rng.choice((1, 2, 2, 0)),
        refill_dir=text(0x50),
        refill_ok=rng.choice((0, 1, 1, 1)),
        dirs=rng.choice((0, 1, 1)),
    )


def describe(key, got, want):
    """A short line naming the first difference of one observable."""
    if key == "out":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return (f"byte {index}: got={left if left is None else hex(left)} "
                        f"want={right if right is None else hex(right)}")
    if key == "calls":
        for index in range(max(len(got), len(want))):
            left = got[index] if index < len(got) else None
            right = want[index] if index < len(want) else None
            if left != right:
                return f"call {index}: got={left!r} want={right!r}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def check(rig, seed, count, mutation=None):
    """Run the fixed cases then random ones; return a message on the first
    difference between the run and the model."""
    rng = random.Random(seed)
    cases = fixed_cases()
    while len(cases) < count:
        cases.append(random_case(rng))
    for number, spec in enumerate(cases):
        got = rig.run(spec)
        want = parse(spec, mutation, rig)
        for key in KEYS:
            if want[key] is not None and got[key] != want[key]:
                return (f"case {number} FUN_{FUNC:08x} inputs={spec!r} {key}: "
                        f"{describe(key, got[key], want[key])}")
        if got["eip"] != emu.RET_MAGIC:
            return f"case {number} FUN_{FUNC:08x} did not return: eip={got['eip']:08x}"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--count", type=int, default=200)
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
    print(f"ok: {max(args.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} ({NAME})")
    if args.mutation_check:
        for mutation in MUTATIONS:
            caught = check(rig, args.seed, args.count, mutation)
            if not caught:
                raise SystemExit(f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_{FUNC:08x}.{mutation}: {caught[:140]}")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()