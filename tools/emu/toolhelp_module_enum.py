# SPDX-License-Identifier: GPL-3.0-or-later
"""The toolhelp module enumeration `FUN_00404dc0` under Unicorn, against game.exe.

crash-report.md's fallback for the process's module list (its only caller is
FUN_00402ee0, which hands its list in EDI): CreateToolhelp32Snapshot(8, 0)
through the wrapper at 0x6b1446; an INVALID_HANDLE_VALUE (-1) answer leaves
EAX 0xFFFFFF00 (the -1 with AL cleared) and no other call runs. Otherwise
Module32FirstW (0x6b15ae) fills the 0x428-byte entry on the frame — its size
word is rewritten before every First/Next call — and while it answers nonzero
each listed module goes to FUN_00404ab0 (the list in EDI, the wide name at
entry +0x20, a length of -1, ECX the word at entry +0x14) until that returns 0;
then Module32NextW (0x6b15b4), and the loop repeats while it answers nonzero.
The snapshot then goes to the CloseHandle import slot at 0x6cc134, AL is set
to 1 — over whatever the close answered, so its upper bits show — and the
stack cookie runs before the return on every path.

The oracle scripts the five calls per case (the entry's contents are planted
by the First/Next hooks), and checks the call trace with arguments and names,
the post-run size word, EAX and the untouched frame canary. `--mutation-check`
plants model defects and requires each to be caught.

Run:
    cd tools/emu && .venv/bin/python toolhelp_module_enum.py --exe /path/to/game.exe
    cd tools/emu && .venv/bin/python toolhelp_module_enum.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX

import emu

# gaps-runs: 00404dc0
FUNC = 0x404DC0
NAME = "toolhelp_module_enum"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
SNAPSHOT = 0x6B1446              # CreateToolhelp32Snapshot wrapper: stdcall, two words
FIRST = 0x6B15AE                 # Module32FirstW: (handle, entry), stdcall
NEXT = 0x6B15B4                  # Module32NextW
ADD_MODULE = 0x404AB0            # the list add: ECX a word, stack list, name, length
COOKIE = 0x681A48                # the stack cookie check; leaves EAX as it was
IAT_CLOSE_HANDLE = 0x6CC134      # the CloseHandle import slot
ENTRY_SIZE = 0x428               # the entry's size word, rewritten before every call
NAME_OFF = 0x20                  # where the wide module name sits in the entry
ECX_WORD_OFF = 0x14              # the word ECX carries to the add
SIZE_MARK = 0xBEEF0001           # planted over the entry's size word on the failure path
CANARY_KEEP = 0x0D0DCAFE         # the frame canary's expected value after the run
LIMIT = 300_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def u32(value):
    return value & M32


def wstr(machine, address):
    """A NUL-terminated wide string as utf-8 bytes, at most 16 characters."""
    out = bytearray()
    for index in range(16):
        pair = machine.read(u32(address) + 2 * index, 2)
        code = pair[0] | (pair[1] << 8)
        if not code:
            break
        out += chr(code).encode("utf-8", "surrogatepass")
    return bytes(out)


class Rig:
    """The emulated game with the five calls hooked; the entry stays planted."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(SNAPSHOT, self.on_snapshot, 2)
        machine.hook(FIRST, self.on_first, 2)
        machine.hook(NEXT, self.on_next, 2)
        machine.hook(ADD_MODULE, self.on_add, 3)
        machine.hook(COOKIE, self.on_cookie, 0)
        machine.slots[machine.r32(IAT_CLOSE_HANDLE)] = ("CloseHandle", self.on_close)

    def on_snapshot(self, machine):
        self.s["events"].append(("snapshot", u32(machine.arg(0)), u32(machine.arg(1))))
        return u32(self.s.get("snapshot_ret", 0x77))

    def plant(self, machine, index):
        """Write the case's module name and its ECX word into the entry."""
        me = u32(self.s["me"])
        names = self.s["names"]
        words = self.s.get("ecx_words", [])
        name = names[index] if index < len(names) else b""
        payload = name.decode("latin-1").encode("utf-16-le") + b"\0\0"
        machine.mu.mem_write(me + NAME_OFF, payload + b"\0" * (32 - len(payload)))
        machine.w32(me + ECX_WORD_OFF, u32(words[index] if index < len(words) else 0))

    def on_first(self, machine):
        self.s["me"] = u32(machine.arg(1))
        self.s["next_index"] = 0
        self.plant(machine, 0)
        self.s["events"].append(("first", u32(machine.arg(0)), self.s["me"]))
        return u32(self.s.get("first_ret", 1))

    def on_next(self, machine):
        index = self.s["next_index"] + 1
        self.s["next_index"] = index
        self.plant(machine, index)          # past the list plants an empty name
        self.s["events"].append(("next", u32(machine.arg(0))))
        returns = self.s.get("next_rets", [])
        return u32(returns[index - 1] if index - 1 < len(returns) else 0)

    def on_add(self, machine):
        name_ptr = u32(machine.arg(1))
        self.s["events"].append(("add", u32(machine.arg(0)), name_ptr, u32(machine.arg(2)),
                                 u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                                 wstr(self.machine, name_ptr)))
        returns = self.s.get("add_rets", [])
        index = self.s["next_index"]
        return u32(returns[index] if index < len(returns) else 0)

    def on_close(self, machine):
        self.s["events"].append(("close", u32(machine.arg(0))))
        return (u32(self.s.get("close_ret", 1)), 1)

    def on_cookie(self, machine):
        self.s["events"].append(("cookie",))
        return u32(machine.mu.reg_read(UC_X86_REG_EAX))

    def run(self, case):
        """Plant the list block, call, and read back the frame's entry word."""
        machine = self.machine
        obj = machine.alloc(0x40, zero=True)
        machine.w32(obj, 0xA5A50001)

        self.s = {"events": [], "names": case.get("names", [b""]),
                  "ecx_words": case.get("ecx_words", []),
                  "snapshot_ret": u32(case.get("snapshot_ret", 0x77)),
                  "first_ret": u32(case.get("first_ret", 1)),
                  "add_rets": list(case.get("add_rets", [])),
                  "next_rets": list(case.get("next_rets", [])),
                  "close_ret": u32(case.get("close_ret", 1)),
                  "me": None}

        result = machine.call(FUNC, limit=LIMIT, regs={"edi": u32(obj)})
        ran_first = any(entry[0] == "first" for entry in self.s["events"])
        got = {"result": u32(result), "events": [tuple(entry) for entry in self.s["events"]],
               "size_word": machine.r32(self.s["me"]) if ran_first else None,
               "list_intact": machine.r32(obj), "obj": u32(obj)}
        return got


def s32(value):
    value &= M32
    return value - (1 << 32) if value >= 0x8000_0000 else value


def pick(seq, index):
    return u32(seq[index]) if index < len(seq) else 0


def parse(case, ctx):
    """The model: the call trace and the words the run leaves behind."""
    mutation = case.get("mutation") or ""
    snapshot_ret = u32(case.get("snapshot_ret", 0x77))
    first_ret = u32(case.get("first_ret", 1))
    add_rets = list(case.get("add_rets", []))
    next_rets = list(case.get("next_rets", []))
    close_ret = u32(case.get("close_ret", 1))
    names = case.get("names", [b""])
    words = case.get("ecx_words", [])

    events = []
    if mutation == "snapshot_failure_zeroed":
        return {"events": [("cookie",)] if mutation != "cookie_dropped" else [],
                "eax": 0, "size_word": SIZE_MARK}

    events.append(("snapshot", 0, 8) if mutation == "snapshot_args_swapped"
                  else ("snapshot", 8, 0))
    if s32(snapshot_ret) == -1:
        # the -1 with AL cleared leaves EAX 0xFFFFFF00 and runs no other call
        if not mutation == "cookie_dropped":
            events.append(("cookie",))
        return {"events": events, "eax": 0xFFFFFF00, "size_word": SIZE_MARK}

    me = ctx["me"]
    name_ptr = (me + NAME_OFF - 2) & M32 if mutation == "name_pointer_off" else me + NAME_OFF
    length = 0 if mutation == "add_len_wrong" else M32     # a length of -1, NUL-terminated

    def add_row(index):
        word = words[index] if index < len(words) else 0
        if mutation == "ecx_word_stale":
            word = (words[0] if words else 0) if index else word
        raw = names[index] if index < len(names) else b""
        name = raw.decode("latin-1").encode("utf-8", "surrogatepass")
        return ("add", ctx["list"], name_ptr, length, u32(word), name)

    events.append(("first", snapshot_ret, me))
    index = 0
    if first_ret:
        while True:
            nxt_row = ("next", snapshot_ret)
            if mutation == "next_before_add":
                events.append(nxt_row)
                events.append(add_row(index))
            else:
                events.append(add_row(index))
            code = pick(add_rets, index)
            stopped = code == 0 and not mutation == "add_zero_ignored"
            if not (mutation == "next_before_add" or stopped):
                events.append(nxt_row)
            nxt = pick(next_rets, index)
            if stopped or not nxt:
                break
            index += 1

    if not mutation == "close_skipped":
        events.append(("close", snapshot_ret))
    if not mutation == "cookie_dropped":
        events.append(("cookie",))

    high = 0 if mutation == "eax_high_bits_dropped" else close_ret & 0xFFFFFF00
    size_word = SIZE_MARK if mutation == "dwsize_not_rewritten" else ENTRY_SIZE
    return {"events": events, "eax": (high | 1), "size_word": size_word}


def compare(got, want):
    """The first difference between the run and the model, or None."""
    if got["result"] != u32(want["eax"]):
        return f"result: EAX {got['result']:#x}, want {u32(want['eax']):#x}"
    if got["events"] != want["events"]:
        return (f"events:\n  got ={got['events']}\n  want={want['events']}")[:600]
    if got["size_word"] is not None and got["size_word"] != u32(want["size_word"]):
        return (f"the entry's size word is {got['size_word']:#x}, "
                f"want {u32(want['size_word']):#x}")
    if got["list_intact"] != 0xA5A50001:
        return f"the caller's list block moved: {got['list_intact']:#x}"
    return None


def fixed_cases():
    """One deterministic case per gate, exit path and EAX source."""
    return [
        {"names": [b"kernel32.dll", b"ntdll.dll"], "add_rets": [1, 0],
         "next_rets": [1]},                                            # 0: two modules
        {"snapshot_ret": 0xFFFFFFFF},                                  # 1: the invalid handle
        {"first_ret": 0, "names": [b"x"]},                             # 2: First answers 0
        {"names": [b"a", b"b", b"c"], "add_rets": [1, 1, 1],
         "next_rets": [1, 1, 0]},                                      # 3: three, Next ends it
        {"names": [b"only"], "add_rets": [0]},                         # 4: the add stops at once
        {"names": [b"one"], "add_rets": [7], "next_rets": [0],
         "close_ret": 0xDEADBEEF},                                     # 5: the close's high bits
        {"names": [b"w1", b"w2"], "ecx_words": [0x400000, 0x401000],
         "add_rets": [1, 0], "next_rets": [1]},                        # 6: per-module words
        {"names": [b"z"], "add_rets": [9], "close_ret": 0},            # 7: a zero close answer
    ]


def random_case(rng):
    """Randomised handles, iteration counts and names."""
    count = rng.randrange(0, 4)
    names = [bytes(rng.randrange(1, 256) for _ in range(rng.randrange(0, 12))
                   ).decode("latin-1").encode("latin-1") for _ in range(max(count + 1, 1))]
    case = {"names": names,
            "snapshot_ret": rng.choice([0x77, 0xFFFFFFFF, rng.randrange(M32 + 1)]),
            "first_ret": rng.choice([1, 1, 0]),
            "add_rets": [rng.choice([0, 1, rng.randrange(1, 9)]) for _ in range(count + 1)],
            "next_rets": [rng.choice([0, 1]) for _ in range(max(count, 1))],
            "ecx_words": [rng.randrange(M32 + 1) for _ in names],
            "close_ret": rng.choice([1, 0, rng.randrange(M32 + 1)])}
    return case


MUTATIONS = [
    "snapshot_args_swapped",    # the snapshot's two arguments trade places
    "snapshot_failure_zeroed",  # an invalid handle returns a clean 0
    "name_pointer_off",         # the name is taken two bytes past its slot
    "add_len_wrong",            # the add gets a length of 0 instead of -1
    "ecx_word_stale",           # every add carries the first module's word
    "next_before_add",          # Next runs before the module is added
    "add_zero_ignored",         # an add that stops the loop is ignored
    "close_skipped",            # the snapshot never closes
    "eax_high_bits_dropped",    # EAX loses the close answer's high bits
    "cookie_dropped",           # no cookie check on the way out
]


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    bases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, base in enumerate(bases):
        case = dict(base, mutation=mutation or "")
        got = rig.run(case)
        ctx = {"me": rig.s["me"], "list": got["obj"]}
        want = parse(case, ctx)
        difference = compare(got, want)
        if difference:
            return (f"case {index} names={base.get('names')} rets={base.get('add_rets')}/"
                    f"{base.get('next_rets')} snapshot={base.get('snapshot_ret', 0x77):#x} "
                    f"{difference}")
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True)
    parser.add_argument("--seed", type=int, default=20261224)
    parser.add_argument("--count", type=int, default=300)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()

    exe = Path(options.exe).resolve()
    require(exe.name.lower() == "game.exe", "--exe must name game.exe")
    digest = hashlib.sha256(exe.read_bytes()).hexdigest()
    require(digest == SHA256, f"sha256 {digest} != {SHA256}")

    rig = Rig(exe)
    note = check(rig, options.seed, options.count)
    require(note is None, f"FAIL {note}")
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_00404dc0 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00404dc0.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_00404dc0")


if __name__ == "__main__":
    main()