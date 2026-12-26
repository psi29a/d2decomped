#!/usr/bin/env python3
"""Storm's error callback `FUN_00408660` under Unicorn, against game.exe.

error_system_init registers this function with SErrSetBlizzardErrorFunction
(runtime-support.md "The error box and the start-up of the error system"), and
error_class_report calls it once per report (names.tsv: it takes the formatted
texts). Crash-report.md documents the machinery it drives: a report object is
initialised (init_sparse_fields_808), the entry counter DAT_007076bc goes
through InterlockedIncrement — only an answer of 0 runs the body, so the first
report from -1 proceeds and a reentrant one exits — then the helper at
FUN_00401100 prepares the crash-report location for "Crash.txt", the header
block (FUN_00407a80) writes <Application>..., the summary line goes through
FUN_00401380 with "<Inspector.Summary:>" markup, a line number follows when the
caller passed one, the faulting thread's stack is dumped (FUN_00403070 with the
line callback at 0x407980), then "Registers:" (FUN_004032f0) and "Threads:"
(FUN_00403a20, skipping the passed thread id). Each attachment in the caller's
array goes through FUN_00401220 with a copy flag, FUN_004011f0 closes the file
and a 0x54-byte request is built: the pointer at DAT_0074d86c at +0, flag bit 0
from the caller's last byte at +0xc, up to sixteen pointers into the 16 KiB dump
area (0x400 per entry) and their count at +0x50. FUN_00401790 runs the reporter
with it — its answer becomes this function's return — then the counter goes back
down and the destructor FUN_004010d0 closes the file.

Run:
    cd tools/emu && .venv/bin/python storm_error_callback.py --exe ../../../deps/bin/game.exe
    cd tools/emu && .venv/bin/python storm_error_callback.py --exe ... --mutation-check
"""

import argparse
import hashlib
import random
from pathlib import Path

import emu
from unicorn.x86_const import UC_X86_REG_EBP, UC_X86_REG_ECX, UC_X86_REG_EDX

# gaps-runs: 00408660
FUNC = 0x408660
NAME = "storm_error_callback"
SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
M32 = 0xFFFFFFFF
LIMIT = 200_000

COUNTER_G = 0x7076BC           # the entry counter, -1 at start-up
RECORD_FIELD_G = 0x74D86C      # error_system_init's record; +0 of the request
INC_IAT = 0x6CC208             # InterlockedIncrement
DEC_IAT = 0x6CC204             # InterlockedDecrement
TID_IAT = 0x6CC20C             # GetCurrentThreadId

REPORT_INIT = 0x401070         # init_sparse_fields_808 on the report object
OPEN_REPORT = 0x401100         # prepares the report location: obj + "Crash.txt"
HEADER = 0x407A80              # the <Application> header block
LINE = 0x401380                # one report line, variadic; the caller cleans up
STACK_DUMP = 0x403070          # thiscall: callback, object, 0, 1, 4
REG_DUMP = 0x4032F0            # registers of one thread
THREADS_DUMP = 0x403A20        # every other thread of the process
ATTACH = 0x401220              # thiscall: path + copy flag
CLOSE_FILE = 0x4011F0          # closes the crash file
RUN_REPORTER = 0x401790        # EDX the request; launches BlizzardError.exe
DESTROY = 0x4010D0             # the destructor: closes the file if still open

CALLBACK = 0x407980            # the line callback (crash-report.md)
FMT_SUMMARY = "<Inspector.Summary:>\n%s\n<:Inspector.Summary>\n"
FMT_LINE_NUMBER = "<Inspector.LineNumber>%u\n"
FMT_ASSERTION_OPEN = "<Inspector.Assertion:>\n"
FMT_ASSERTION_CLOSE = "<:Inspector.Assertion>\n"
FMT_REGISTERS = "Registers:\n"
FMT_THREADS = "Threads:\n"

# the frame's fixed layout, as EBP-relative offsets (the disassembly's words)
OBJ_OFF = 0xFFFFB7E4           # the report object
REC_BASE_OFF = 0xFFFFB790      # the 0x54-byte request; +0xc flags, +0x10 slots,
                               # +0x50 the count
SIZE_OFF = 0xFFFFBFEC          # the dump area's size word
DUMP_DELTA = -0x4010           # the first dump chunk pointer minus EBP
SLOT_CAP = 0x10

THREAD_ID_DEFAULT = 0x1F4
REPORTER_RESULT_DEFAULT = 7


def require(condition, message):
    """Stop when game.exe's code disagrees with the claim."""
    if not condition:
        raise RuntimeError(message)


def u32(value):
    return value & M32


def s32(value):
    return value - (1 << 32) if value >= (1 << 31) else value


class Rig:
    """The emulated game with the report machinery hooked; the counter is real."""

    def __init__(self, exe):
        self.machine = emu.Emu(exe)
        self.s = {}
        machine = self.machine
        for iat, name in ((INC_IAT, "on_inc"), (DEC_IAT, "on_dec"), (TID_IAT, "on_thread_id")):
            machine.slots[machine.r32(iat)] = (name, getattr(self, name))
        machine.hook(REPORT_INIT, self.on_report_init, 0)
        machine.hook(OPEN_REPORT, self.on_open_report, 1)
        machine.hook(HEADER, self.on_header, 0)
        machine.hook(LINE, self.on_line, 0)
        machine.hook(STACK_DUMP, self.on_stack_dump, 5)
        machine.hook(REG_DUMP, self.on_reg_dump, 1)
        machine.hook(THREADS_DUMP, self.on_threads_dump, 1)
        machine.hook(ATTACH, self.on_attach, 2)
        machine.hook(CLOSE_FILE, self.on_close_file, 0)
        machine.hook(RUN_REPORTER, self.on_run_reporter, 0)
        machine.hook(DESTROY, self.on_destroy, 0)

    # ---- the entry counter and the thread id ------------------------------
    def on_inc(self, machine):
        address = machine.arg(0)
        value = u32(machine.r32(address) + 1)
        machine.w32(address, value)
        self.s["events"].append(("interlocked_increment", value))
        return (value, 1)

    def on_dec(self, machine):
        address = machine.arg(0)
        value = u32(machine.r32(address) - 1)
        machine.w32(address, value)
        self.s["events"].append(("interlocked_decrement", value))
        return (value, 1)

    def on_thread_id(self, machine):
        value = u32(self.s["case"].get("thread_id", THREAD_ID_DEFAULT))
        self.s["events"].append(("get_current_thread_id", value))
        return (value, 0)

    # ---- the report machinery ----------------------------------------------
    def on_report_init(self, machine):
        self.s["events"].append(("report_init",))
        return 0

    def on_open_report(self, machine):
        path = machine.cstr(machine.arg(0))
        self.s["events"].append(("open_crash_report", path))
        return u32(1 if self.s["case"].get("report_ok", True) else 0)

    def on_header(self, machine):
        self.s["events"].append(("report_header",))
        return 0

    def on_line(self, machine):
        fmt = machine.cstr(machine.arg(1))
        if fmt == FMT_SUMMARY:
            self.s["events"].append(("line", fmt, machine.cstr(machine.arg(2))))
        elif fmt == FMT_LINE_NUMBER:
            self.s["events"].append(("line", fmt, u32(machine.arg(2))))
        else:
            self.s["events"].append(("line", fmt))
        return 0

    def on_stack_dump(self, machine):
        self.s["events"].append(("stack_dump", u32(machine.arg(0))))
        return 0

    def on_reg_dump(self, machine):
        tid = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("dump_registers", tid))
        return 0

    def on_threads_dump(self, machine):
        # stand in for the dump: this helper leaves the area's size word behind
        ebp = u32(machine.mu.reg_read(UC_X86_REG_EBP))
        self.machine.w32((ebp + SIZE_OFF) & M32, u32(self.s["case"].get("dump_size", 0)))
        callback = u32(machine.mu.reg_read(UC_X86_REG_ECX))
        self.s["events"].append(("dump_threads", callback, u32(machine.arg(0))))
        return 0

    def on_attach(self, machine):
        path = machine.cstr(machine.arg(0))
        self.s["events"].append(("attach_copy", path, u32(machine.arg(1))))
        return 0

    def on_close_file(self, machine):
        self.s["events"].append(("close_crash_file",))
        return 0

    def on_run_reporter(self, machine):
        record = u32(machine.mu.reg_read(UC_X86_REG_EDX))
        ebp = u32(machine.mu.reg_read(UC_X86_REG_EBP))
        field = u32(machine.r32(record))
        flags = u32(machine.r32(record + 0xC))
        count = u32(machine.r32(record + 0x50))
        deltas = [u32(u32(machine.r32(record + 0x10 + 4 * i)) - ebp) for i in range(count)]
        self.s["events"].append(("run_reporter", field, flags, count, deltas))
        return u32(self.s["case"].get("reporter_result", REPORTER_RESULT_DEFAULT))

    def on_destroy(self, machine):
        self.s["events"].append(("report_destroy",))
        return 0

    # ---- one run ------------------------------------------------------------
    def run(self, case):
        machine = self.machine
        summary = case.get("summary", "the assert happened")
        attachments = case.get("attachments", [])
        self.s = {"case": case, "events": [], "summary": summary}
        blocks = []
        for text in [summary] + list(attachments):
            block = machine.alloc(len(text) + 8, zero=True)
            machine.mu.mem_write(block, text.encode("latin-1") + b"\0")
            blocks.append(block)
        summary_block = blocks[0]
        attach_base = 0
        if attachments:
            attach_base = machine.alloc(4 * len(attachments), zero=True)
            for index, block in enumerate(blocks[1:]):
                machine.w32(attach_base + 4 * index, block)

        machine.w32(COUNTER_G, u32(case.get("counter", -1)))
        machine.w32(RECORD_FIELD_G, u32(case.get("record_field", 0)))
        result = machine.call(
            FUNC, attach_base, len(attachments),
            u32(case.get("line_number", 0)), u32(case.get("flag5", 0)),
            ecx=summary_block, limit=LIMIT)
        counter = u32(machine.r32(COUNTER_G))
        return {"result": result, "events": list(self.s["events"]), "counter": counter}


def parse(case, mutation):
    """The model: which helpers run in which order and what comes back."""
    events = []
    counter0 = u32(case.get("counter", -1))
    entered = (u32(counter0 + 1) == 0)
    if mutation == "inc_gate_inverted":
        entered = not entered
    events += [("report_init",), ("interlocked_increment", u32(counter0 + 1))]

    opened = entered
    ok = case.get("report_ok", True)
    if opened:
        events.append(("open_crash_report", "Crash.txt"))
    ran_body = entered and (ok or mutation == "open_fail_ignored")

    if not ran_body:
        final = u32(u32(counter0 + 1) - 1)
        events += [("interlocked_decrement", final), ("report_destroy",)]
        return {"result": 0, "events": events, "counter": final}

    # the body
    summary = case.get("summary", "the assert happened")
    line_number = u32(case.get("line_number", 0))
    thread_id = u32(case.get("thread_id", THREAD_ID_DEFAULT))
    events.append(("report_header",))
    events.append(("line", FMT_SUMMARY, summary))
    emit_number = (line_number != 0)
    if mutation == "line_number_gate_inverted":
        emit_number = not emit_number
    if emit_number:
        events.append(("line", FMT_LINE_NUMBER, line_number))
    events.append(("line", FMT_ASSERTION_OPEN,))
    events += [("get_current_thread_id", thread_id), ("stack_dump", CALLBACK)]
    events.append(("line", FMT_ASSERTION_CLOSE,))

    registers = [("line", FMT_REGISTERS,), ("dump_registers", thread_id)]
    skip = 0 if mutation == "threads_skip_tid_zeroed" else thread_id
    threads = [("line", FMT_THREADS,), ("dump_threads", CALLBACK, skip)]
    if mutation == "registers_threads_swapped":
        events += threads + registers
    else:
        events += registers + threads

    attachments = list(case.get("attachments", []))
    count = max(0, s32(u32(case.get("dump_size", 0))))
    if mutation != "slot_cap_dropped":
        count = min(count, SLOT_CAP)
    delta = u32(DUMP_DELTA + (1 if mutation == "slot_delta_base_off" else 0))
    deltas = [u32(delta + 0x400 * i) for i in range(count)]

    if mutation != "close_before_attach":
        for path in attachments:
            events.append(("attach_copy", path, 1))
        events.append(("close_crash_file",))
    else:
        events.append(("close_crash_file",))
        for path in attachments:
            events.append(("attach_copy", path, 1))
    if mutation == "attach_count_off_by_one":
        extra = attachments[0] if attachments else None
        events.append(("attach_copy", extra, 1))

    flags = u32(case.get("flag5", 0)) != 0 or mutation == "reporter_flags_always_one"
    events.append(("run_reporter", u32(case.get("record_field", 0)),
                   u32(1 if flags else 0), count, deltas))
    final = u32(u32(counter0 + 1) - 1)
    if mutation != "decrement_missing":
        events.append(("interlocked_decrement", final))
    events.append(("report_destroy",))
    result = 0 if mutation == "result_not_forwarded" \
        else u32(case.get("reporter_result", REPORTER_RESULT_DEFAULT))
    return {"result": result, "events": events,
            "counter": u32(counter0 + 1) if mutation == "decrement_missing" else final}


def compare(got, want):
    """The first difference between the run and the model, or None."""
    a = u32(got["result"])
    b = u32(want["result"])
    if a != b:
        return f"result: got={a!r} want={b!r}"
    if got["events"] != list(want["events"]):
        return f"events:\n  got ={got['events']}\n  want={list(want['events'])}"
    if got["counter"] != want["counter"]:
        return f"counter: got={got['counter']:#x} want={want['counter']:#x}"
    return None


def fixed_cases():
    """One deterministic case per gate."""
    return [
        {"counter": 5},                                                # 0: a reentrant call exits at once
        {},                                                            # 1: the minimal first report
        {"report_ok": False},                                          # 2: the location fails, nothing is reported
        {"line_number": 0x1234, "attachments": ["C:\\a.txt", "C:\\b.txt"],  # 3: everything at once
         "dump_size": 20, "flag5": 1, "record_field": 0x6CD1C0, "reporter_result": 3},
        {"line_number": 0, "attachments": [], "dump_size": 3},         # 4: no line number, three chunks
        {"dump_size": -2},                                             # 5: a negative size stores nothing
        {"dump_size": 16},                                             # 6: the slot cap exactly
        {"dump_size": 17},                                             # 7: one past the cap
        {"flag5": 1, "summary": "a second text follows (%s)"},         # 8: the flag byte alone
        {"counter": -1, "reporter_result": 0},                         # 9: a reporter answer of 0 forwards as 0
    ]


def random_case(rng):
    """Randomised counters, sizes, attachments and answers around each gate."""
    case = {}
    if rng.random() < 0.15:
        case["counter"] = rng.choice([-1, u32(rng.randrange(0, 4))])
    case["report_ok"] = rng.random() > 0.2
    case["summary"] = rng.choice([
        "the assert happened",
        "a second text follows (%s)",
        "quote: \"x\" backslash \\\\ and %s",
    ])
    case["line_number"] = rng.choice([0, rng.randrange(1, 0x10000)])
    count = rng.choice([0, 0, rng.randrange(1, 3)])
    case["attachments"] = [f"C:\\dir{i}\\file.txt" for i in range(count)]
    case["dump_size"] = rng.choice([-2, -1, 0, rng.randrange(1, 24), 16, 17])
    case["flag5"] = rng.randrange(0, 2)
    case["record_field"] = rng.randrange(0, 0x900000)
    case["reporter_result"] = rng.randrange(0, 10)
    case["thread_id"] = rng.choice([THREAD_ID_DEFAULT, rng.randrange(0, 0x10000)])
    return case


def check(rig, seed, count, mutation=None):
    """The fixed cases and then the random ones; returns the first difference."""
    rng = random.Random(seed)
    cases = fixed_cases() + [random_case(rng) for _ in range(count)]
    for index, case in enumerate(cases):
        got = rig.run(case)
        want_model = parse(case, mutation)
        difference = compare(got, want_model)
        if difference:
            return f"case {index} {case!r} {difference}"
    return None


MUTATIONS = [
    "inc_gate_inverted",          # a reentrant call runs the body; the first one exits
    "open_fail_ignored",          # a failed location still reports
    "line_number_gate_inverted",  # the line number is printed for zero or skipped otherwise
    "attach_count_off_by_one",    # one attachment too many
    "registers_threads_swapped",  # the two dump blocks trade places
    "close_before_attach",        # the file closes before the attachments
    "reporter_flags_always_one",  # flag bit 0 set whatever the caller passed
    "slot_cap_dropped",           # more than sixteen chunk pointers stored
    "slot_delta_base_off",        # the chunk pointers start one dword off
    "decrement_missing",          # the entry counter never goes back down
    "result_not_forwarded",       # the reporter's answer lost on the way out
    "threads_skip_tid_zeroed",    # the thread dump skips nothing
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
    print(f"ok: {len(fixed_cases()) + options.count} cases for FUN_00408660 ({NAME})")

    if options.mutation_check:
        caught = 0
        for mutation in MUTATIONS:
            note = check(rig, options.seed, options.count, mutation)
            require(note is not None, f"FAIL mutation {mutation} not caught")
            print(f"caught FUN_00408660.{mutation}: {note}")
            caught += 1
        print(f"ok: {caught} mutations caught for FUN_00408660")


if __name__ == "__main__":
    main()