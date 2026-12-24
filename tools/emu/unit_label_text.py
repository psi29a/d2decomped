#!/usr/bin/env python3
"""Unit label text `FUN_00464a60` under Unicorn, against game.exe.

The function turns one client unit into the label text the cursor, portrait
and automap draw (automap.md:241; callers include unit_label_set and
portrait_name_draw). A null unit reports the internal error at line 0x99d and
exits -1; kinds {0,3,5} and anything above 5 get no text. Kind 1 keeps
FUN_00463810's answer when wide_length of it is nonzero, else falls back to
the MonStats row named by [unit+4] — the row's word at +6 goes through
FUN_00524a30 with ECX's high half preserved from the id. Kind 2 runs the
room-warp-name family: with the record flag +0x1b8 set and the mode dword
equal to 2, the unit's room and then each near room (near_rooms, three stack
words) are probed for a type-5 tile link (FUN_00464a10 on the entry's +0x74),
rooms equal to the unit's own room skipped, and the first hit becomes
room_warp_name of that room; afterwards, with the record's +0x13a flag clear,
Objects.txt +0x167 bit 0 resolves text id 0x2a39 plus a byte at [unit+0x14]+4,
and the tail answers the record pointed to by [unit+0x14]'s own name pointer
(record +0x40) unless its +0x171 is set with bit 0x80 of that byte routing to
string 0xcbe. The tail's mode switch maps {0: 0xc99, 4/5: 0xc9c, 6: 0xc9d,
else: 0xc9b}. Kind 4 reads the Items row (class id pushed on the stack) word
at +0xf4 as a text id through FUN_00524a30 with ECX's high half preserved from
the unit pointer.

Run:
    cd tools/emu && .venv/bin/python unit_label_text.py --exe ../../../deps/bin/game.exe
    cd tools/emu && .venv/bin/python unit_label_text.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EAX, UC_X86_REG_ECX, UC_X86_REG_EDX

# gaps-runs: 00464a60
FUNC = 0x464A60
NAME = "unit_label_text"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
ASSERT = 0x408090                 # assert_caller_address, line word on the stack
REPORT = 0x408A60                 # the internal-error report
EXIT = 0x681E09                   # the CRT exit thunk, one stack word
ONETYPE44 = 0x463810              # type-one read at link +44 (kind 1's first answer)
WIDELENGTH = 0x526800             # u16 units before the 0; null 0
MONSTATS = 0x451F80               # monstats_row(id)
STRGET = 0x524A30                 # string resolve, text id in ECX
UNITROOM = 0x620BB0               # the unit's room (unit pushed on the stack)
TILELINK = 0x464A10               # first type-5 unit on the +0xe8 chain (input EAX)
NEARROOMS = 0x619790              # near_rooms(query, &list, &count), three words
WARPNAMES = 0x464A30              # room_warp_name(ECX room, EDX warp unit or null)
OBJTXT167 = 0x621B00              # Objects.txt +0x167 bit 0 (unit pushed on the stack)
ITEMROW = 0x6335F0                # the Items row of a class id (stack argument)
RETADDR = 0x00464A78              # what our assert hook hands back as "the caller"
TXT167_BASE = 0x2A39              # the Objects.txt text-id base added to a byte
LIMIT = 200_000


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


class Terminated(Exception):
    """FUN_00681e09 does not return."""


def u32(value):
    return value & M32


class Rig:
    """The emulated game with each of its callees hooked; per-case scripted answers."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        machine.hook(ASSERT, self.on_assert, 0)
        machine.hook(REPORT, self.on_report, 0)
        machine.hook(EXIT, self.on_exit, 1)
        machine.hook(ONETYPE44, self.on_onetype44, 0)
        machine.hook(WIDELENGTH, self.on_widelength, 0)
        machine.hook(MONSTATS, self.on_monstats, 0)
        machine.hook(STRGET, self.on_strget, 0)
        machine.hook(UNITROOM, self.on_unitroom, 1)
        machine.hook(TILELINK, self.on_tilelink, 0)
        machine.hook(NEARROOMS, self.on_nearrooms, 3)
        machine.hook(WARPNAMES, self.on_warpenames, 0)
        machine.hook(OBJTXT167, self.on_objtxt167, 1)
        machine.hook(ITEMROW, self.on_itemrow, 1)

    def pop(self, key, default):
        """The next scripted answer, or the case-wide default when the queue runs out."""
        queue = self.s.get(key)
        if queue:
            return u32(queue.pop(0))
        return u32(default)

    def on_assert(self, machine):
        self.s["events"].append(("assert", machine.arg(0)))
        return RETADDR

    def on_report(self, machine):
        self.s["events"].append(("report", (machine.arg(0), machine.arg(1))))
        return 0x2C

    def on_exit(self, machine):
        self.s["events"].append(("exit", machine.arg(0)))
        raise Terminated()

    def on_onetype44(self, machine):
        self.s["events"].append(("onetype44", u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.pop("one_answers", self.s.get("one_x", 0))

    def on_widelength(self, machine):
        self.s["events"].append(("widelength", u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.pop("wide_answers", self.s.get("wide", 0))

    def on_monstats(self, machine):
        ident = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("monstats_row", ident))
        return self.pop("row_answers", self.s.get("row", 0))

    def on_strget(self, machine):
        ident = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("strget", ident))
        return self.pop("str_answers", self.s.get("str_value", 0x1ACE5678))

    def on_unitroom(self, machine):
        self.s["events"].append(("unit_room", u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                                 machine.arg(0)))
        return self.pop("room_answers", self.s.get("room", 0))

    def on_tilelink(self, machine):
        eax = u32(machine.mu.reg_read(UC_X86_REG_EAX))
        self.s["events"].append(("tilelink", eax))
        return self.pop("tl_answers", self.s.get("tl_default", 0))

    def on_nearrooms(self, machine):
        self.s["events"].append(("near_rooms", machine.arg(0)))
        machine.w32(machine.arg(1), u32(self.s.get("near_list", 0)))
        machine.w32(machine.arg(2), u32(self.s.get("near_count", 0)))
        return 0

    def on_warpenames(self, machine):
        self.s["events"].append(("room_warp_name", u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                                 u32(machine.mu.reg_read(UC_X86_REG_EDX))))
        return self.pop("wn_answers", self.s.get("wn_value", 0x2FACED0))

    def on_objtxt167(self, machine):
        self.s["events"].append(("objtxt167", machine.arg(0),
                                 u32(machine.mu.reg_read(UC_X86_REG_ECX))))
        return self.pop("o_answers", self.s.get("objtxt_ret", 0))

    def on_itemrow(self, machine):
        self.s["events"].append(("item_row", u32(machine.mu.reg_read(UC_X86_REG_ECX)),
                                 machine.arg(0)))
        return self.pop("i_answers", self.s.get("irow", 0))

    def run(self, case):
        """Build the synthetic blocks, call the label function, collect events."""
        machine = self.machine
        kind = u32(case.get("kind", 0))
        mode = u32(case.get("mode", 0))
        classid = u32(case.get("classid", 0x1234))
        b_byte = u32(case.get("b_byte", 0)) & 0xFF
        flags = case.get("flags", {})

        self.s = {"events": [], "one_x": case.get("one_x", 0), "wide": case.get("wide", 0),
                  "str_value": u32(case.get("str_value", 0x1ACE5678)),
                  "wn_value": u32(case.get("wn_value", 0x2FACED0)),
                  "objtxt_ret": case.get("objtxt_ret", 0), "tl_default": case.get("tl_default", 0)}
        for key in ("one_answers", "wide_answers", "row_answers", "str_answers",
                    "room_answers", "tl_answers", "wn_answers", "o_answers", "i_answers"):
            if key in case:
                self.s[key] = list(case[key])

        unit = machine.alloc(0x140, zero=True)
        data = machine.alloc(0x180, zero=True)           # the object-data block B
        record = machine.alloc(0x200, zero=True)         # what [B] points at: the flags live here
        room = machine.alloc(0x80, zero=True)            # the unit's own room
        mrow = machine.alloc(0x20, zero=True)            # a MonStats row for kind 1
        irow = machine.alloc(0x100, zero=True)           # an Items row for kind 4

        machine.w32(unit, kind)
        machine.w32(unit + 4, classid)
        machine.w32(unit + 8, u32(classid + 1))          # the mutant's wrong id source
        machine.w32(unit + 0x10, mode)
        machine.w32(unit + 0x14, data)
        machine.w32(data, record)
        machine.mu.mem_write(data + 4, bytes([b_byte]))
        machine.w32(record + 0x13A, u32(flags.get("13a", 0)))
        machine.w32(record + 0x171, u32(flags.get("171", 0)))
        machine.w32(record + 0x1B8, u32(flags.get("1b8", 0)))

        tl_source = u32(case.get("tl_source", 0xE1DE0001))
        machine.w32(room + 0x74, tl_source)

        # The near rooms: each entry is its own block; "SELF" entries are the room itself.
        near_entries = []                               # (block address, its +0x74 word)
        for name in case.get("near_rooms", []):
            if name == "SELF":
                near_entries.append((room, tl_source))
            else:
                block = machine.alloc(0x80, zero=True)
                word = u32(0xC0DE0000 + len(near_entries))
                machine.w32(block + 0x74, word)
                near_entries.append((block, word))
        if near_entries:
            array = machine.alloc(4 * len(near_entries), zero=True)
            for index, (block, _word) in enumerate(near_entries):
                machine.w32(array + 4 * index, block)
            self.s["near_list"] = array
            self.s["near_count"] = len(near_entries)

        machine.w32(mrow + 6, u32(case.get("row_word6", 0x42)) & 0xFFFF)
        machine.w32(irow + 0xF4, u32(case.get("irow_word_f4", 0x99)) & 0xFFFF)
        machine.w32(irow + 0xF0, u32(case.get("irow_word_f0", 7)) & 0xFFFF)

        self.s["row"] = case.get("mrow_addr", mrow)
        self.s["irow"] = case.get("irow_addr", irow)
        self.s["room"] = room

        ctx = {"unit": unit, "data": data, "record": record, "room": room,
               "mrow": mrow, "irow": irow, "tl_source": tl_source,
               "near_entries": near_entries}

        try:
            result = machine.call(FUNC, ecx=0 if case.get("null") else unit, limit=LIMIT)
        except Terminated:
            result = None
        return {"result": result, "events": list(self.s["events"]), "ctx": ctx}


def parse(case, mutation, ctx):
    """The model: the same control flow over the real block addresses."""
    events = []
    kind = u32(case.get("kind", 0))
    mode = u32(case.get("mode", 0))
    classid = u32(case.get("classid", 0x1234))
    b_byte = u32(case.get("b_byte", 0)) & 0xFF
    flags = case.get("flags", {})
    unit, data, record = ctx["unit"], ctx["data"], ctx["record"]
    tl_source = ctx["tl_source"]
    one_x = u32(case.get("one_x", 0))
    wide = u32(case.get("wide", 0))
    str_value = u32(case.get("str_value", 0x1ACE5678))
    row_word6 = u32(case.get("row_word6", 0x42)) & 0xFFFF
    irow_word_f4 = u32(case.get("irow_word_f4", 0x99)) & 0xFFFF
    irow_word_f0 = u32(case.get("irow_word_f0", 7)) & 0xFFFF
    wn_value = u32(case.get("wn_value", 0x2FACED0))
    tl_answers = list(case.get("tl_answers", []))
    tl_default = u32(case.get("tl_default", 0))

    def next_tl():
        if tl_answers:
            return u32(tl_answers.pop(0))
        return tl_default

    if case.get("null"):
        events += [("assert", 0x99D), ("report", (0x6CC837, RETADDR)), ("exit", M32)]
        return {"result": None, "events": events}

    if kind == 1:
        events.append(("onetype44", unit))
        events.append(("widelength", one_x))
        wrong_id = u32(classid + 1) if mutation == "monstats_id_off" else classid
        keep = wide != 0 if mutation != "wide_inverted" else wide == 0
        if keep:
            return {"result": one_x, "events": events}
        events.append(("monstats_row", wrong_id))
        ident = u32((wrong_id & 0xFFFF0000) | row_word6)
        events.append(("strget", ident))
        return {"result": str_value, "events": events}

    if kind == 4:
        events.append(("item_row", unit, classid))
        word = irow_word_f4 if mutation != "item_row_offset_f0" else irow_word_f0
        ident = u32((unit & 0xFFFF0000) | word)
        events.append(("strget", ident))
        return {"result": str_value, "events": events}

    if kind == 2:
        gate = flags.get("1b8", 0) != 0 and mode == 2
        if mutation == "warp_gate_ignores_mode":
            gate = flags.get("1b8", 0) != 0
        if gate:
            # ECX here holds [B] (the record pointer) — the flag load's register survives
            events.append(("unit_room", ctx["record"], unit))
            first = next_tl()
            events.append(("tilelink", tl_source))
            if first != 0:
                events.append(("room_warp_name", ctx["room"], first))
                return {"result": wn_value, "events": events}
            entries = list(ctx["near_entries"])
            events.append(("near_rooms", ctx["room"]))
            hit_at = None
            for index, (block, word) in enumerate(entries):
                self_entry = block == ctx["room"]
                skip = self_entry
                if mutation == "warp_self_probe_first":
                    skip = not self_entry
                elif mutation == "scan_last_skipped" and index == len(entries) - 1:
                    skip = True
                if skip:
                    continue
                tl = next_tl()
                events.append(("tilelink", word))
                if tl != 0:
                    hit_at = (block, tl)
                    break
            if hit_at is not None:
                block, tl = hit_at
                swapped = mutation == "warp_name_args_swapped"
                events.append(("room_warp_name", tl if swapped else block,
                               block if swapped else tl))
                return {"result": wn_value, "events": events}

        flag13a = flags.get("13a", 0) != 0
        if mutation == "tail_13a_inverted":
            flag13a = not flag13a
        if flag13a:
            ident = {0: 0xC99, 4: 0xC9C, 5: 0xC9C, 6: 0xC9D}.get(mode, 0xC9B)
            if mutation == "mode_zero_maps_c9b" and mode == 0:
                ident = 0xC9B
            events.append(("strget", ident))
            return {"result": str_value, "events": events}

        objtxt_ret = u32(case.get("objtxt_ret", 0))
        events.append(("objtxt167", unit, data))
        if objtxt_ret != 0 and mutation != "txt167_answer_ignored":
            base = TXT167_BASE + (1 if mutation == "txt167_id_base_off_one" else 0)
            # MOV CX keeps ECX's high half: the data block address, preserved there
            ident = u32((data & 0xFFFF0000) | (base + b_byte))
            events.append(("strget", ident))
            return {"result": str_value, "events": events}

        flag171 = flags.get("171", 0) != 0
        if mutation == "flag171_inverted":
            flag171 = not flag171
        bit = b_byte & (0x40 if mutation == "b4_bit_test_0x40" else 0x80)
        if flag171 and bit:
            events.append(("strget", 0xCBE))
            return {"result": str_value, "events": events}
        return {"result": u32(record + (0x44 if mutation == "final_offset_off" else 0x40)),
                "events": events}

    return {"result": 0, "events": events}


def compare(got, want_model):
    """The first difference between the run and the model, or None."""
    a = None if got["result"] is None else u32(got["result"])
    b = None if want_model["result"] is None else u32(want_model["result"])
    if a != b:
        return f"result: got={a!r} want={b!r}"
    if got["events"] != list(want_model["events"]):
        return f"events: got={got['events']} want={list(want_model['events'])}"
    return None


def fixed_cases():
    """One deterministic case per behaviour the disassembly pins."""
    return [
        {"null": True},                                              # 0: the error path
        {"kind": 0},                                                 # 1..3: kinds without a text
        {"kind": 5},
        {"kind": 7},
        {"kind": 1, "one_x": 0xDEADBEEF, "wide": 3},                 # 4: the answer stands
        {"kind": 1, "classid": 0xABCD0011, "row_word6": 0x1234,
         "wide": 0},                                                 # 5: MonStats name, hi bits kept
        {"kind": 1, "one_x": 5, "wide": 0, "classid": 0x77,
         "row_word6": 9},                                            # 6: an empty answer falls back
        {"kind": 2},                                                 # 7: the record's own name pointer
        {"kind": 2, "flags": {"171": 1}, "b_byte": 0xC3},            # 8: bit 0x80 routes to 0xcbe
        {"kind": 2, "flags": {"171": 1}, "b_byte": 0x40},            # 9: bit 0x40 does not
        {"kind": 2, "objtxt_ret": 1, "b_byte": 0x5A},                # 10: the Objects.txt text id
        {"kind": 2, "flags": {"13a": 1}, "mode": 0},                 # 11..15: the tail's fixed texts
        {"kind": 2, "flags": {"13a": 1}, "mode": 4},
        {"kind": 2, "flags": {"13a": 1}, "mode": 5},
        {"kind": 2, "flags": {"13a": 1}, "mode": 6},
        {"kind": 2, "flags": {"13a": 1}, "mode": 3},
        {"kind": 2, "flags": {"1b8": 1}, "mode": 2,                  # 16: the room's own tile link
         "tl_answers": [0xF1F1], "wn_value": 0x13579BDF},
        {"kind": 2, "flags": {"1b8": 1}, "mode": 2,                  # 17: scan misses, tail runs
         "tl_default": 0, "near_rooms": ["F0", "SELF", "F1"],
         "tl_answers": [0, 0]},
        {"kind": 2, "flags": {"1b8": 1}, "mode": 2,                  # 18: self skipped, a far room hits
         "near_rooms": ["F0", "SELF", "F2"],
         "tl_answers": [0, 0, 0x2222], "wn_value": 0x4B4E},
        {"kind": 2, "flags": {"1b8": 1}, "mode": 5,                  # 19: the flag without mode 2
         "near_rooms": ["F0"], "tl_default": 0},
        {"kind": 4, "classid": 0x3133, "irow_word_f4": 0x4321},      # 20: the Items row text id
    ]


def random_case(rng):
    """Randomised over the flag, mode and answer combinations the code reads."""
    kind = rng.choice([1, 1, 2, 2, 2, 4])
    case = {"kind": kind}
    if kind == 1:
        case["one_x"] = rng.randrange(1, 1 << 32)
        case["wide"] = rng.choice([0, 0, rng.randrange(1, 1 << 16)])
        case["classid"] = (rng.randrange(1 << 16) << 16) | rng.randrange(0x100)
        case["row_word6"] = rng.randrange(1 << 16)
    if kind == 4:
        case["classid"] = rng.randrange(1, 0xF00)
        case["irow_word_f4"] = rng.randrange(1 << 16)
        case["irow_word_f0"] = rng.randrange(1 << 16)
    if kind == 2:
        flags = {name: rng.choice([0, 0, 1]) for name in ("13a", "171", "1b8")}
        case["flags"] = flags
        case["mode"] = rng.choice([0, 2, 4, 5, 6, rng.randrange(1 << 4)])
        case["b_byte"] = rng.choice([0, 0x80, 0x40, 0xC3, rng.randrange(1 << 8)])
        if rng.random() < 0.4:
            case["objtxt_ret"] = 1
        if flags["1b8"] == 1 and case["mode"] == 2 and rng.random() < 0.7:
            entries = []
            for _ in range(rng.randrange(0, 3)):
                entries.append("SELF" if rng.random() < 0.4 else f"F{len(entries)}")
            if not entries or rng.random() < 0.5:
                entries.insert(rng.randrange(len(entries) + 1), "SELF")
            case["near_rooms"] = entries
            case["tl_answers"] = [rng.choice([0, 0, rng.randrange(1 << 32)])
                                  for _ in range(len(entries) + 1)]
            if rng.random() < 0.6:
                case["wn_value"] = rng.randrange(1 << 32)
        else:
            case["tl_default"] = 0
    return case


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case, mutation, got["ctx"])
        difference = compare(got, want_model)
        if difference:
            return (f"case {index} kind={case.get('kind')} flags={case.get('flags')} "
                    f"mode={case.get('mode', 0)} {difference}")
    return None


MUTATIONS = [
    "wide_inverted",
    "monstats_id_off",
    "warp_gate_ignores_mode",
    "warp_self_probe_first",
    "scan_last_skipped",
    "warp_name_args_swapped",
    "tail_13a_inverted",
    "mode_zero_maps_c9b",
    "txt167_answer_ignored",
    "txt167_id_base_off_one",
    "b4_bit_test_0x40",
    "flag171_inverted",
    "final_offset_off",
    "item_row_offset_f0",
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
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_00464a60 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00464a60.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_00464a60")


if __name__ == "__main__":
    main()