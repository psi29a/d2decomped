# SPDX-License-Identifier: GPL-3.0-or-later
r"""Realm picking on the character screen: which realm name reaches Diablo II\\Preferred Realm.

Run: cd tools/emu && .venv/bin/python realm_pick.py [--exe /path/to/game.exe] [--mutation-check]

# gaps-runs: 0043a2b0

`FUN_0043a2b0` (realm_pick, 0x43a2b0..0x43a450) takes no stack argument and is
called once, from `FUN_0043ae30`. It zeroes `DAT_0077dac`, and returns 1 at once
when `DAT_007795ec` (a Battle.net game) isn't 1. Otherwise it loads the realms
(`FUN_00434060`) and asks their count (`FUN_00430b40`): -1 raises an error box
with string 0x14e3 and 0 one with 0x14aa, both through `FUN_0043b9a0`,
`FUN_00524a30` and `FUN_00433450` (EDX 0x4336c0), and returns 0.

With realms up it registers seven records (`FUN_0042f430`: 0x7a, 0x94, 0x95,
0x69, 0x6b, 0x6c, 0x6a in that order), and the first handle goes twice more: to
`FUN_004fd830` and then to `FUN_004fda50`, both with it in `ECX`. The handles of
records 0x94, 0x95, 0x6b and 0x6c land in `DAT_0077dd0`, `DAT_0077dd4`,
`DAT_00779d98` and `DAT_007798c`; the ones of 0x7a, 0x69 and 0x6a are dropped
after their calls. String 0x2b32 (`FUN_00524a30`) is what record 0x6a is given,
through `FUN_004fc9b0` with the words 4/0/0. Then `Diablo II\Preferred Realm` is
read into `DAT_00779a40` (`FUN_00414e50`, five words) and, when that read
succeeds and `FUN_00437a20` accepts its text, the function returns 1. Otherwise
the object at `DAT_0077abf0` is called through `[object+0x98]`; its answer's
`+0xc` and `0x7fffffff` are pushed with the object into
`BNGatewayAccess::Realm` (`FUN_005180E0`, which reads two words and returns by
popping two, so the size word stays for the next call), the name it answers is
copied over `DAT_00779a40` by `FUN_004135d0` (three words, that leftover one as
its size) and `FUN_00415070` writes that key back. When the name is not one of
the realms the count is asked again and realm 0's name (`FUN_00430b50`) goes in
its place by those same two calls — a null source when the count came back at
most zero. Either way it returns 1.

The oracle plants `DAT_007795ec` and a fake client (its `+0xc` a realm index,
its `+0x98` a hook), hooks every callee so nothing touches a socket or the
registry, and answers each from the case: the count, whether the registry read
succeeds and which texts it and `BNGatewayAccess::Realm` leave behind. Each
record gets its own handle, so which global takes which is checked, and
`DAT_0077dac` must come back 0. Checks: the call sequence with its arguments
matches the model and the five globals do. `--mutation-check` reports the
planted deviations it catches.
"""
import argparse
import hashlib
import os
import random
from pathlib import Path

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
FUNC = 0x43A2B0
STOCK = bytes.fromhex("833dec95770001")     # cmp dword ptr [DAT_007795ec], 1

BNET_G = 0x7795EC              # 1 when the game is on Battle.net
DAC_G = 0x779DAC               # zeroed at the entry
CLIENT_G = 0x77ABF0            # the Battle.net client: +0xc a realm index, +0x98 a call
DD0_G, DD4_G, D98_G, D8C_G = 0x779DD0, 0x779DD4, 0x779D98, 0x779D8C
BUFFER_G = 0x779A40            # the Diablo II\Preferred Realm buffer

REALM_LIST_LOAD = 0x434060
REALM_COUNT = 0x430B40         # DAT_0077998c's length, plain ret
REGISTER_RECORD = 0x42F430     # a record number in ECX becomes a control handle
SCROLL_RESET = 0x4FD830
SCROLL_CALLBACK = 0x4FDA50
STRING_BY_ID = 0x524A30        # tbl_string_by_id, an id in ECX
SET_LIST_TEXT = 0x4FC9B0       # ret 0xc: a control, a text and the words 4/0/0
REG_READ = 0x414E50            # ret 0x14: key, value, 0, buffer, size
REALM_KNOWN = 0x437A20         # the name in EDI is one of the realms
GATEWAY_REALM = 0x5180E0       # BNGatewayAccess::Realm, ret 8
COPY_OVER = 0x4135D0           # ret 0xc: destination, source, size
REG_SET = 0x415070             # ret 0x10: key, value, 0, buffer
REALM_NAME = 0x430B50          # realm entry's first string, an index in ECX
ERROR_BOX = 0x43B9A0           # the disconnect / error box
FRONTEND_BACK = 0x433450       # EDX 0x4336c0, ECX a string

KEY_STRING = "Diablo II"       # at 0x6cc8b8
VALUE_STRING = "Preferred Realm"       # at 0x6d4c5c, the sub-key the read and the write name
BACK_CODE = 0x4336C0           # the code pointer FUN_00433450 is given
COPY_SIZE = 0x7FFFFFFF
BUFFER_SIZE = 0x100
NO_REALMS_ID, NO_GATEWAY_ID = 0x14AA, 0x14E3    # the two error strings
LIST_TEXT_ID = 0x2B32
RECORDS = (0x7A, 0x94, 0x95, 0x69, 0x6B, 0x6C, 0x6A)   # the order they are registered
RECORD_GLOBALS = {0x94: DD0_G, 0x95: DD4_G, 0x6B: D98_G, 0x6C: D8C_G}   # record -> its handle's global

PREFILL = 0xA5A5A5A5


class CaseFailure(Exception):
    pass


class Texts:
    """One planted text per label, so a hook's answer can be read back and named."""

    LABELS = ("no_realms", "no_gateway", LIST_TEXT_ID, "buffer", "gateway")

    def __init__(self, machine):
        self.addresses = {}
        self.words = {}
        for label in self.LABELS:
            text = f"#{label}" + (f":{label:x}" if isinstance(label, int) else "")
            address = machine.alloc(0x40)
            machine.mu.mem_write(address, (text + "\0").encode("latin-1"))
            self.addresses[label] = address
            self.words[address] = text

    def of(self, address):
        """The planted text at an address, or "" for a null source."""
        return self.words.get(address, "")


class Case:
    """What the run is asked and what its callees answer."""

    def __init__(self, bnet, count, reg_read, known_answers, gateway_index, base):
        self.bnet = bnet
        self.count = count
        self.reg_read = reg_read
        self.known_answers = list(known_answers)
        self.gateway_index = gateway_index
        self.base = base
        self.known_calls = 0


NAMED_CASES = (                                              # one per leg of the function
    ("not on Battle.net", Case(0, 5, 1, [1, 1, 1], 3, 0x1000)),
    ("the realms are gone", Case(1, 0, 1, [1, 1, 1], 3, 0x2000)),
    ("no gateway to ask", Case(1, -1, 0, [0, 0, 0], 4, 0x3000)),
    ("a count that is neither", Case(1, -2, 0, [0, 0, 0], 5, 0x4000)),
    ("finishes on the saved name", Case(1, 4, 1, [1, 0, 0], 6, 0x5000)),
    ("the gateway's realm is not one of them", Case(1, 3, 0, [0, 0, 0], 7, 0x6000)),
    ("takes the realm's own name", Case(1, 4, 1, [0, 1, 0], 1, 0x7000)),
    ("the saved name would end it, unread", Case(1, 2, 0, [1, 0, 0], 2, 0x8000)),
)


def make_case(rng):
    return Case(rng.choice((0, 1, 1, 1)), rng.choice((0, -1, -2, 1, 3, 40)),
                rng.choice((0, 1)), [rng.choice((0, 1)) for _ in range(3)],
                rng.randrange(0, 8), rng.randrange(0x1000, 0x9000, 0x100))


class Rig:
    """Runs the real function with every callee hooked and each answer from the case."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.mu = self.machine.mu
        self.rows = []
        self.case = None
        self.handles = {}
        head = bytes(self.mu.mem_read(FUNC, len(STOCK)))
        if head != STOCK:
            raise CaseFailure(f"FUN_{FUNC:08x} does not open with the {head.hex()} this oracle reads")
        for held, word in ((0x6CC8B8, KEY_STRING), (0x6D4C5C, VALUE_STRING)):
            if self.machine.cstr(held) != word:
                raise CaseFailure(f"{held:#x} holds {self.machine.cstr(held)!r}, not {word!r}")
        self.texts = Texts(self.machine)
        self.client = self.machine.alloc(0xC0)       # DAT_0077abf0's object
        self.gateway = self.machine.alloc(0xC0)      # the object its +0x98 answers
        self.query_address = self.machine.alloc(0x10)
        nstack = {SET_LIST_TEXT: 3, REG_READ: 5, GATEWAY_REALM: 2, COPY_OVER: 3, REG_SET: 4}
        for address, handler in ((REALM_LIST_LOAD, self.on_realms), (REALM_COUNT, self.on_count),
                                 (REGISTER_RECORD, self.on_record), (SCROLL_RESET, self.on_scroll_reset),
                                 (SCROLL_CALLBACK, self.on_scroll_callback), (STRING_BY_ID, self.on_string),
                                 (SET_LIST_TEXT, self.on_list_text), (REG_READ, self.on_reg_read),
                                 (REALM_KNOWN, self.on_known), (GATEWAY_REALM, self.on_gateway_realm),
                                 (COPY_OVER, self.on_copy_over), (REG_SET, self.on_reg_set),
                                 (REALM_NAME, self.on_realm_name), (ERROR_BOX, self.on_error),
                                 (FRONTEND_BACK, self.on_back), (self.query_address, self.on_query)):
            self.machine.hook(address, handler, nstack.get(address, 0))

    # ---- what the hooks read ------------------------------------------
    def cstr(self, address):
        return self.machine.cstr(address) if address else ""

    def handle(self, index):
        """The handle the case's records get, one per registration."""
        return self.case.base + 0x100 * index

    # ---- one hook per callee ------------------------------------------
    def on_realms(self, machine):
        self.rows.append(("realms",))
        return 0

    def on_count(self, machine):
        self.rows.append(("count",))
        return self.case.count & 0xFFFFFFFF

    def on_record(self, machine):
        number = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        handle = self.handle(len(self.handles))
        self.handles[number] = handle
        self.rows.append(("record", number, handle))
        return handle

    def on_scroll_reset(self, machine):
        self.rows.append(("scroll_reset", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        return 0

    def on_scroll_callback(self, machine):
        self.rows.append(("scroll_callback", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        return 0

    def on_string(self, machine):
        identifier = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        label = {NO_REALMS_ID: "no_realms", NO_GATEWAY_ID: "no_gateway", LIST_TEXT_ID: LIST_TEXT_ID}[identifier]
        self.rows.append(("string", identifier, self.texts.of(self.texts.addresses[label])))
        return self.texts.addresses[label]

    def on_list_text(self, e):
        machine = e.mu
        self.rows.append(("list_text", machine.reg_read(emu.UC_X86_REG_ECX),
                          self.texts.of(machine.reg_read(emu.UC_X86_REG_EDX)), e.arg(0), e.arg(1), e.arg(2)))
        return 0

    def on_reg_read(self, e):
        """The registry read: it leaves its text in the buffer when it succeeds."""
        self.rows.append(("reg_read", self.cstr(e.arg(0)), self.cstr(e.arg(1)), e.arg(2), e.arg(3), e.arg(4)))
        if self.case.reg_read:
            self.machine.mu.mem_write(e.arg(3), (self.texts.of(self.texts.addresses["buffer"]) + "\0").encode())
        return self.case.reg_read

    def on_known(self, machine):
        name = self.machine.cstr(machine.mu.reg_read(emu.UC_X86_REG_EDI))
        answers = self.case.known_answers
        answer = answers[self.case.known_calls] if self.case.known_calls < len(answers) else 0
        self.case.known_calls += 1
        self.rows.append(("known", name, answer))
        return answer

    def on_query(self, machine):
        """The call through the client's +0x98: it answers the gateway object in EAX."""
        self.rows.append(("query", machine.mu.reg_read(emu.UC_X86_REG_ECX)))
        return self.gateway

    def on_gateway_realm(self, e):
        """BNGatewayAccess::Realm: the object it is handed, its index and the leftover word."""
        self.rows.append(("gateway_realm", e.arg(0), e.arg(1), e.arg(2)))
        return self.texts.addresses["gateway"]

    def on_copy_over(self, e):
        """The source text copied over the destination, which keeps it readable."""
        source = self.texts.of(e.arg(1))
        self.machine.mu.mem_write(e.arg(0), (source + "\0").encode("latin-1"))
        self.rows.append(("copy_over", e.arg(0), source, e.arg(2)))
        return 0

    def on_reg_set(self, e):
        self.rows.append(("reg_set", self.cstr(e.arg(0)), self.cstr(e.arg(1)), e.arg(2), e.arg(3)))
        return 1

    def on_realm_name(self, machine):
        index = machine.mu.reg_read(emu.UC_X86_REG_ECX)
        self.rows.append(("realm_name", index))
        return self.texts.addresses[LIST_TEXT_ID]

    def on_error(self, machine):
        self.rows.append(("error",))
        return 0

    def on_back(self, machine):
        self.rows.append(("back", self.texts.of(machine.mu.reg_read(emu.UC_X86_REG_ECX)),
                          machine.mu.reg_read(emu.UC_X86_REG_EDX)))
        return 0

    # ---- one run -------------------------------------------------------
    def run(self, case):
        self.case = case
        self.handles.clear()
        self.rows.clear()
        case.known_calls = 0
        self.machine.w32(BNET_G, case.bnet)
        self.machine.w32(CLIENT_G, self.client)
        self.machine.w32(self.client + 0x98, self.query_address)
        self.machine.w32(self.gateway + 0xC, case.gateway_index)
        for slot in (DAC_G, DD0_G, DD4_G, D98_G, D8C_G):
            self.machine.w32(slot, PREFILL)
        self.machine.mu.mem_write(BUFFER_G, b"\0" * 0x40)
        eax = self.machine.call(FUNC, limit=400_000)
        globals_after = {slot: self.machine.r32(slot) for slot in (DAC_G, DD0_G, DD4_G, D98_G, D8C_G)}
        return eax, list(self.rows), globals_after


class Model:
    """The rows and globals one case should produce, with mutation hooks."""

    def __init__(self, texts, objects, mutation=None):
        self.texts = texts
        self.client = objects["client"]
        self.gateway = objects["gateway"]
        self.query = objects["query"]
        self.m = mutation

    def build(self, case):
        mutation, texts = self.m, self.texts
        rows = []
        untouched = {DD0_G: PREFILL, DD4_G: PREFILL, D98_G: PREFILL, D8C_G: PREFILL}
        battle_net = case.bnet != 1 if mutation == "bnet_test_inverted" else case.bnet == 1
        if not battle_net:
            return [], {DAC_G: 0, **untouched}
        rows.append(("realms",))
        rows.append(("count",))
        count = case.count
        if count in (-1, 0) or mutation == "error_test_dropped":
            identifier = NO_GATEWAY_ID if count == -1 else NO_REALMS_ID
            if mutation == "error_string_swapped":
                identifier = NO_GATEWAY_ID if identifier == NO_REALMS_ID else NO_REALMS_ID
            if mutation == "count_check_signed_off":
                identifier = NO_REALMS_ID
            label = {NO_REALMS_ID: "no_realms", NO_GATEWAY_ID: "no_gateway"}[identifier]
            rows += [("error",), ("string", identifier, texts.of(texts.addresses[label])),
                     ("back", texts.of(texts.addresses[label]), BACK_CODE)]
            return rows, {DAC_G: 0, **untouched}

        numbers = list(RECORDS)
        if mutation == "record_order_swapped":
            numbers[1], numbers[2] = numbers[2], numbers[1]
        elif mutation == "record_skipped":
            numbers.remove(0x69)
        step = 0x80 if mutation == "handles_apart" else 0x100

        issued = 0
        stored = {}
        slots = dict(RECORD_GLOBALS)                        # which global takes which record
        if mutation == "stored_slots_swapped":
            slots[0x94], slots[0x95] = slots[0x95], slots[0x94]
        dropped = {"one_handle_not_stored": D98_G, "last_handle_not_stored": D8C_G}.get(mutation)

        def register(number):
            nonlocal issued
            handle = case.base + step * issued
            rows.append(("record", number, handle))
            issued += 1
            return handle

        first = register(numbers[0])
        rows += [("scroll_reset", first), ("scroll_callback", first)]
        for number in numbers[1:-1]:
            handle = register(number)
            slot = slots.get(number)
            if slot is not None:
                stored[slot] = PREFILL if slot == dropped else handle
        list_text = texts.of(texts.addresses[LIST_TEXT_ID])
        rows.append(("string", LIST_TEXT_ID, list_text))     # record 0x6a's own handle goes nowhere
        rows.append(("list_text", register(numbers[-1]), list_text, 4, 0, 0))

        rows.append(("reg_read", KEY_STRING, VALUE_STRING, 0, BUFFER_G, BUFFER_SIZE))
        answers = case.known_answers
        first_known = answers[0] if answers else 0
        if case.reg_read:                     # the saved name is only looked at when the read worked
            rows.append(("known", texts.of(texts.addresses["buffer"]), first_known))
        early_exit = bool(case.reg_read) and bool(first_known)
        if mutation == "early_exit_ignores_registry":
            early_exit = bool(first_known)
        elif mutation == "early_exit_never_taken":
            early_exit = False
        if early_exit:
            return rows, {DAC_G: 0, **untouched, **stored}

        if mutation != "gateway_query_skipped":
            rows.append(("query", self.query))
        gateway_text = texts.of(texts.addresses["gateway"])
        rows += [("gateway_realm", self.gateway, case.gateway_index, COPY_SIZE),
                 ("copy_over", BUFFER_G, gateway_text, COPY_SIZE),
                 ("reg_set", KEY_STRING, VALUE_STRING, 0, BUFFER_G)]
        next_answer = 1 if case.reg_read else 0      # the registry's answer is only asked for when read
        second_known = answers[next_answer] if len(answers) > next_answer else 0
        rows.append(("known", gateway_text, second_known))
        accepted = bool(second_known) and mutation != "second_answer_ignored"
        if accepted:                              # the realm's own name is one of the realms
            return rows, {DAC_G: 0, **untouched, **stored}

        rows.append(("count",))
        source = texts.of(texts.addresses[LIST_TEXT_ID]) if count > 0 else ""
        if count > 0 or mutation == "count_check_always_taken":
            rows.append(("realm_name", 0))
        rows += [("copy_over", BUFFER_G, source, COPY_SIZE),
                 ("reg_set", KEY_STRING, VALUE_STRING, 0, BUFFER_G)]
        return rows, {DAC_G: 0, **untouched, **stored}


MUTANTS = (
    ("takes the Battle.net test the other way round", "bnet_test_inverted"),
    ("lets a zero count through to the records", "error_test_dropped"),
    ("shows the other error string", "error_string_swapped"),
    ("reads the count as unsigned, so -1 is not an error", "count_check_signed_off"),
    ("registers 0x95 before 0x94", "record_order_swapped"),
    ("skips record 0x69", "record_skipped"),
    ("hands out handles 0x80 apart", "handles_apart"),
    ("leaves one record's handle out of its global", "one_handle_not_stored"),
    ("swaps two of the four stored slots", "stored_slots_swapped"),
    ("leaves record 0x6a's handle out of DAT_007798c", "last_handle_not_stored"),
    ("finishes on a name without reading the registry first", "early_exit_ignores_registry"),
    ("never finishes early", "early_exit_never_taken"),
    ("skips the call through the client's +0x98", "gateway_query_skipped"),
    ("takes the second answer even when it says no", "second_answer_ignored"),
    ("writes the name whatever the count came back", "count_check_always_taken"),
)


def check_case(rig, case, mutation=None):
    """One case: the call sequence and the five globals against the model."""
    eax, rows, globals_after = rig.run(case)
    objects = {"client": rig.client, "gateway": rig.gateway, "query": rig.query_address}
    want_rows, want_globals = Model(rig.texts, objects, mutation).build(case)
    if rows != want_rows:
        raise CaseFailure(f"the call sequence: got {rows}, expected {want_rows}")
    if globals_after != want_globals:
        got = {f"{k:#x}": f"{v:#x}" for k, v in globals_after.items()}
        exp = {f"{k:#x}": f"{v:#x}" for k, v in want_globals.items()}
        raise CaseFailure(f"the globals: got {got}, expected {exp}")
    error_path = case.bnet == 1 and case.count in (-1, 0)     # the two paths that answer 0
    want_answer = 0 if error_path else 1
    if eax != want_answer:
        raise CaseFailure(f"it returned {eax:#x}, expected {want_answer:#x}")


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--count", type=int, default=40)
    parser.add_argument("--seed", type=int, default=20261223)
    parser.add_argument("--mutation-check", action="store_true")
    args = parser.parse_args()
    if args.count <= 0:
        raise SystemExit("--count must be greater than 0")

    exe = args.exe
    if exe is None:
        env = os.environ.get("D2_GAME_EXE")
        exe = Path(env) if env else Path(emu.data_path()) / "bin" / "game.exe"
    if hashlib.sha256(exe.read_bytes()).hexdigest() != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d")

    rig = Rig(str(exe))
    rng = random.Random(args.seed)
    cases = list(NAMED_CASES)
    while len(cases) < args.count:
        cases.append(("random", make_case(rng)))

    for number, (name, case) in enumerate(cases):
        try:
            check_case(rig, case)
        except CaseFailure as err:
            raise SystemExit(f"case {number} {name} failed: {err}") from None
    print(f"ok: {len(cases)} cases for FUN_{FUNC:08x} realm_pick")

    if args.mutation_check:
        for description, mutation in MUTANTS:
            caught = None
            for name, case in cases:
                try:
                    check_case(rig, case, mutation)
                except CaseFailure as err:
                    caught = f"{name}: {err}"
                    break
            if caught is None:
                raise CaseFailure(f"mutant {description} ({mutation}) was not caught")
            print(f"mutant {description}: caught — {caught}")
        print("mutants ok")


if __name__ == "__main__":
    main()