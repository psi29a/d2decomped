# SPDX-License-Identifier: GPL-3.0-or-later
"""The Smack floor tile bind FUN_006bb870 of game.exe 1.14d, against a model
transcribed from its disassembly.

Run: cd tools/emu && .venv/bin/python smack_floor_bind.py --exe /path/to/game.exe --mutation-check
(no shebang; the sha256 of the exe is checked)

# gaps-runs: FUN_006bb870

`FUN_006bb870` (387 bytes, 0x6bb870..0x6bba00) is the Smack floor tile driver's
bind, the floor twin of Glide's documented in video-drivers.md: "Bind: as
Glide's (fatal 0x1ef, 0x1fc / 0x1fd; floor 0x191, 0x19c / 0x19d, 0 without
blocks), but the pixels go through a staging object". ECX carries the driver and
the function is a plain RET. Its one caller is `FUN_006b9170`
(`smack_floor_tile`, names.tsv), which reads the answer as "0 returns at once".

The flow the disassembly gives:

- `FUN_005fdea0`(driver, 1, 0) takes a slot out of the driver's pool; the three
  stack words are the caller's (`ret 0xc`). A 0 answer jumps to the epilogue and
  returns 0 with nothing else run.
- The owner word at +0x42 is read as an unsigned short and tested against its
  own sign bit. Bit 15 set runs the assert trio (line 0x191, the empty string at
  0x6cc837, `exit(-1)`); zero asks `FUN_006bb520`(the pool header at 0x96fc9c)
  for a slot and stores its answer back into +0x42; a positive value takes the
  reuse path at 006bb9b7.
- The fresh path checks the index twice: signed `index - 1 < 0` is fatal at line
  0x19c, `index - 1 >= [0x96fc9c]` is fatal at line 0x19d. Both jump into the
  same assert trio.
- A 0x7c-byte staging block is built on the frame: its word 0 is set to 0x7c and
  `FUN_00681ef0`(block + 4, 0x78, 0) zeroes the rest. The driver goes into the
  node's +4 word, the node being `[0x96fcb4] + index * 24 - 0x18`. The object at
  [0x989bf8] is then locked through the table at [object] + 0x64 with
  (object, 0, the block, 0x21, 0), five words the callee pops. A nonzero answer
  is logged by `FUN_006b20e0`(0x6fc2a4, the code) and the call continues.
- The block's byte at +4 must carry bit 3, or line 0x1ad is fatal. Then
  `FUN_006bb720`((block + 0x10) >> 1, driver, the block's +0x24 word, three
  stack words) decodes the tile's blocks into the locked surface.
- The object is unlocked through [object] + 0x80 with (object, 0), two words the
  callee pops; a nonzero answer is logged by `FUN_006b20e0`(0x6fc284, the code).
- With [0x96f3a8] sharing a bit with [0x6ce290] the present runs through
  `FUN_006b38a0`(the node's +8 object, [0x9702b8], the object at [0x989bf8]),
  one stack word the callee pops. Otherwise the table at [the node's +0xc
  object] + 0x14 is called with (that object, the object at [0x989bfc]), two
  words the callee pops. Either way the node's +0xc word becomes the answer.
- The object at [0x970e78] is asked through [object] + 0x98 with (object, 0, the
  answer), three words the callee pops, and the function answers 1 whatever that
  call returned.

The reuse path skips the staging block, the lock and the decode: it runs
`FUN_006bb2d0`(the pool header, the owner word) and takes the node's +0xc word as
the answer. Both paths meet at the +0x98 call and the answer 1.

The path selector is a `TEST [0x96f3a8],EAX` at 006bb97e, so it is a bit test
against the mask at 0x6ce290, not an equality; the docs phrase the same test as
"`DAT_0096f3a8` has 0x400". The oracle plants the two words directly, which
covers both a shared bit and a clear one.

Provenance: disassembled 2026-12-29 with Ghidra headless (`Disasm 0x6bb870
0x6bba00`, `Disasm 0x6bb520 0x6bb720`, `Disasm 0x6bb720 0x6bb870`,
`Disasm 0x6bb2d0 0x6bb520`, `Disasm 0x6b38a0 0x6b39b0`, `Disasm 0x6b3730
0x6b38a0`, `Disasm 0x6bb5e0 0x6bb640`, `Disasm 0x6bb640 0x6bb720`,
`Disasm 0x6b20e0 0x6b2140`, `Disasm 0x681ef0 0x681f60`, `Disasm 0x681e09
0x681e60`, `Disasm 0x408090 0x4080d0`, `Disasm 0x408a60 0x408aa0`,
`Disasm 0x6b5d40 0x6b5d90`, `Disasm 0x6b6100 0x6b6160`, `Disasm 0x6b7420
0x6b7470`, `Disasm 0x6b4e80 0x6b4fa0`); XrefsTo
0x6bb870 gives the one site 006b9176 in `FUN_006b9170`. XrefsTo on 0x989bf8 and
0x970e78 shows `FUN_006bb5e0` making the pair through `FUN_006b3730` and
`FUN_006bb640` releasing it, which fixes the object indirection: each global
holds an object whose word 0 is a vtable. XrefsTo on 0x6ce290 lists the ten
sites that read the mask, `FUN_006b5d40` and `FUN_006b72a0` among them; the
`TEST [0x96f3a8],EAX` shape is the same at 006b612e and 006b7446. XrefsTo on
0x6b3730 lists the seven sites that make an object pair, `FUN_006b7110` and
`FUN_006bb5e0` among them.

## The oracle

Each case plants a driver, a pool header, a node array and the four objects
(the lock / unlock object at 0x989bf8, the +0x98 object at 0x970e78, the
staging object at 0x989bfc and one per node), runs FUN_006bb870 with the slot
helper, the two pool helpers, the decoder, the present helper, the error logger
and the assert trio hooked, and compares the answer, whether the assert trio
ended the run, the owner word, the pool's two words, the node's +4 / +8 / +0xc
words and the ordered callee log with the model. The hooks keep the pool's own
bookkeeping, the decoder's walk and the error logger's body out of the claim's
reach, so the model owns the branch structure, the fatal lines and the return
value; the lock slot fills the staging block the bit 3 test and the decoder read
from, which is what makes those two branches reachable. Cases cover a fresh
owner word, a reused one, the two fatal index checks, a lock failure, an unlock
failure, a missing bit 3, both present paths and random drivers.

Twelve mutants are planted in the model: `zero_answer_dropped`,
`owner_negative_fatal_line`, `owner_reuse_skipped`, `index_low_fatal_line`,
`index_high_fatal_line`, `node_stride_wrong`, `node_bias_wrong`,
`bit3_test_dropped`, `decode_pitch_dropped`, `unlock_message_swapped`,
`present_path_swapped` and `answer_not_one`. Each is caught at the default count
and at --count 1.

d2d draws its floor tiles through its own renderer, so this function has no
counterpart by name; replaced.tsv records it as such.
"""
import argparse
import hashlib
import os
import random
import struct
from pathlib import Path

from unicorn.x86_const import UC_X86_REG_ECX, UC_X86_REG_EDX, UC_X86_REG_EIP

import emu

SHA256 = "631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf"
NAME = "smack_floor_bind"
FUNC = 0x6BB870
SLOT_HELPER = 0x5FDEA0          # FUN_005fdea0: ECX the driver, three stack words
POOL_GET = 0x6BB520             # FUN_006bb520: ECX the pool header, plain RET
POOL_USE = 0x6BB2D0             # FUN_006bb2d0: ECX the pool header, EDX an index
DECODE = 0x6BB720               # FUN_006bb720: ECX (block+0x10) >> 1, three stack words
ERROR_LOG = 0x6B20E0            # FUN_006b20e0: ECX a message, EDX a code
PRESENT_A = 0x6B38A0            # FUN_006b38a0: ECX an object, EDX the device, one stack word
ASSERT_LINE = 0x408090          # the assert trio's first call: hands back its stack word
ASSERT_REPORT = 0x408A60        # the assert trio's second call: two stack words
FATAL_EXIT = 0x681E09           # the assert trio's exit(-1)
FATAL_STRING = 0x6CC837         # the empty string the assert trio is given
POOL = 0x96FC9C                 # the floor tile pool's header
NODE_ARRAY = 0x96FCB4           # the node array the index picks a node out of
DEVICE_A = 0x989BF8             # the lock / unlock object
DEVICE_B = 0x970E78             # the +0x98 object
STAGING_OBJECT = 0x989BFC       # the second present path's argument
PITCH_GLOBAL = 0x9702B8         # the floor tile's pitch, the first present path's stack word
PRESENT_FLAG = 0x96F3A8         # the device's capability word, tested against the mask
MASK = 0x6CE290                 # the mask word the capability word is tested with
LOCK_MESSAGE = 0x6FC2A4         # "Failed to lock memory surface"
UNLOCK_MESSAGE = 0x6FC284       # "Failed to unlock memory surface"
OWNER_WORD = 0x42               # the driver's owner word
NODE_BYTES = 24                 # the node stride the LEA chain gives
NODE_BIAS = 0x18                # the LEA chain's -0x18
FLAG_BYTE = 0x4                 # the block byte the bit 3 test reads
PITCH_WORD = 0x10               # the block word the decoder's first argument comes from
COUNT_WORD = 0x24               # the block word the decoder's third argument is
FATAL_LINE_OWNER, FATAL_LINE_LOW, FATAL_LINE_HIGH = 0x191, 0x19C, 0x19D
FATAL_LINE_BIT3 = 0x1AD
NODE_COUNT = 8                  # the nodes a case plants
CALL_LIMIT = 400_000

MUTATIONS = ("zero_answer_dropped", "owner_negative_fatal_line",
             "owner_reuse_skipped", "index_low_fatal_line",
             "index_high_fatal_line", "node_stride_wrong",
             "node_bias_wrong", "bit3_test_dropped",
             "decode_pitch_dropped", "unlock_message_swapped",
             "present_path_swapped", "answer_not_one")


def _s16(value):
    value &= 0xFFFF
    return value - 0x10000 if value & 0x8000 else value


def node_address(array, index, mutation=None):
    """The node the index picks: [0x96fcb4] + index * 24 - 0x18."""
    stride = NODE_BYTES + 8 if mutation == "node_stride_wrong" else NODE_BYTES
    bias = 0x10 if mutation == "node_bias_wrong" else NODE_BIAS
    return (array + index * stride - bias) & 0xFFFFFFFF


def node_words(node, case, driver=None):
    """The node's three words: the driver the function writes at +4, the +8
    texture the first present path passes on and the +0xc object the second one
    passes on and the tail hands back. The +8 and +0xc words are the case's; the
    function only writes +4, and only on the fresh path, where `driver` is the
    driver it stores. An owner word outside the planted block reads as zeroed
    memory."""
    index = (node - case["node_array"]) // NODE_BYTES
    if 0 <= index < NODE_COUNT:
        return [driver or 0, case["node_textures"][index], case["node_objects"][index]]
    return [0, 0, 0]


def model(case, mutation=None):
    """(answer, owner word, pool counters, node words, log).

    The log carries what each hooked callee was handed, in the order the calls
    happen: ECX, EDX and the stack words. The node's +4 word is written by the
    function itself before the lock, so it is reported as an observable.
    """
    log = []
    driver = case["driver"]
    owner = _s16(case["owner"])
    # The two pool helpers are hooked, so the header keeps the words the case
    # planted; only those two are observable. The next free index the get helper
    # answers with is the count word the case planted.
    pool = {"size": case["pool"]["size"], "count": case["pool"]["count"]}
    index = _s16(pool["count"])
    # The node the owner word picks, read before the run: a fatal line ends the
    # function before it writes anything, so its words stay as the case planted.
    node = node_address(case["node_array"], owner)
    words = node_words(node, case)

    def fatal(line):
        # The node is read from the owner word the run leaves behind, which on
        # the fresh path is the index the get helper answered with, so the words
        # are recomputed here. The driver word is kept when the caller has
        # already recorded the store the function made before it died.
        node = node_address(case["node_array"], owner)
        words[:] = node_words(node, case, driver if words[0] else None)
        log.append(("assert_line", line))
        log.append(("assert_report", FATAL_STRING, line))
        log.append(("exit", -1))
        return -1, owner, pool, words, log

    log.append(("slot", driver, driver, 1))
    if case["slot_ret"] == 0:
        return (1 if mutation == "zero_answer_dropped" else 0,
                owner, pool, words, log)

    if owner & 0x8000:
        line = FATAL_LINE_LOW if mutation == "owner_negative_fatal_line" else FATAL_LINE_OWNER
        return fatal(line)

    fresh = owner == 0
    if fresh:
        owner = index + 1                              # FUN_006bb520 answers index + 1
        log.append(("pool_get", index))
        if index < 0:
            line = FATAL_LINE_HIGH if mutation == "index_low_fatal_line" else FATAL_LINE_LOW
            return fatal(line)
        if index >= pool["size"]:
            line = FATAL_LINE_LOW if mutation == "index_high_fatal_line" else FATAL_LINE_HIGH
            return fatal(line)
    else:
        if mutation != "owner_reuse_skipped":
            log.append(("pool_use", pool["size"], owner))

    node = node_address(case["node_array"], owner, mutation)
    words[:] = node_words(node, case, driver if fresh else None)

    if fresh:
        pitch = case["block_pitch"] if mutation == "decode_pitch_dropped" else case["block_pitch"] >> 1
        log.append(("lock", case["device_a"], 0, 0x21, 0, case["lock_ret"]))
        if case["lock_ret"]:
            log.append(("error", LOCK_MESSAGE, case["lock_ret"]))
        if not case["lock_flags"] & 0x8 and mutation != "bit3_test_dropped":
            # The +4 word is already written by the time the bit 3 test runs, so
            # this fatal leaves the driver in the node.
            words[:] = node_words(node, case, driver)
            return fatal(FATAL_LINE_BIT3)
        log.append(("decode", pitch, driver, case["block_count"]))
        log.append(("unlock", case["device_a"], 0, case["unlock_ret"]))
        if case["unlock_ret"]:
            message = LOCK_MESSAGE if mutation == "unlock_message_swapped" else UNLOCK_MESSAGE
            log.append(("error", message, case["unlock_ret"]))

    if fresh:
        path = "present_a" if case["present_flag"] & case["mask"] else "present_b"
        if mutation == "present_path_swapped":
            path = "present_b" if path == "present_a" else "present_a"
        if path == "present_a":
            log.append(("present_a", words[1], case["device_a"], case["pitch_global"]))
        else:
            log.append(("present_b", words[2], case["staging_object"]))
    log.append(("tail", case["device_b"], 0, words[2]))
    return (0 if mutation == "answer_not_one" else 1, owner, pool, words, log)


class Rig:
    """One emulator: the bind's callees hooked and the three device objects
    built once. Each object is an 8-byte body whose word 0 points at a table of
    stub slots, the shape the disassembly walks with MOV ECX,[EAX]; CALL [ECX+n].
    The slot handlers read their arguments through emu.arg, which skips the
    return address the stub puts on top of the stack."""

    def __init__(self, exe):
        self.machine = emu.Emu(str(exe))
        self.live = None
        self.device_a = self.object([(0x64, 5, "lock"), (0x80, 2, "unlock")])
        self.device_b = self.object([(0x98, 3, "tail")])
        self.staging_object = self.object([(0x14, 2, "present_b")])
        self.node_object = self.object([(0x14, 2, "node_present")])
        self.install()

    def object(self, entries):
        """A device object: an 8-byte body whose word 0 points at a table of
        stub slots. Each slot answers through on_device_call."""
        machine = self.machine
        table = machine.alloc(0xC0)
        body = machine.alloc(8)
        machine.w32(body, table)
        for offset, words, who in entries:
            slot = emu.STUB + 16 * (len(machine.slots) + 1)
            machine.slots[slot] = (f"{who}_{offset:x}",
                                   lambda e, w=words, n=who: self.on_device_call(e, w, n))
            machine.w32(table + offset, slot)
        return body

    def install(self):
        machine = self.machine
        machine.hook(SLOT_HELPER, self._slot, 3)
        machine.hook(POOL_GET, self._pool_get, 0)
        machine.hook(POOL_USE, self._pool_use, 0)
        machine.hook(DECODE, self._decode, 3)
        machine.hook(ERROR_LOG, self._error, 0)
        machine.hook(PRESENT_A, self._present_a, 1)
        machine.hook(ASSERT_LINE, self._assert_line, 0)
        machine.hook(ASSERT_REPORT, self._assert_report, 0)
        machine.hook(FATAL_EXIT, self._exit, 1)

    def _slot(self, e):
        """The slot helper: ECX the driver, two stack words."""
        state = self.live
        state["log"].append(("slot", e.mu.reg_read(UC_X86_REG_ECX), e.arg(0), e.arg(1)))
        return state["slot_ret"]

    def _pool_get(self, e):
        """The pool's get: ECX the pool header. It answers the next free index
        plus one, which is the owner word the function stores back. A case can
        plant a count of -1, which is how the low index check is reached."""
        state = self.live
        index = _s16(state["pool"]["count"])           # the pool's next free index
        state["log"].append(("pool_get", index))
        return index + 1

    def _pool_use(self, e):
        """The pool's use: ECX the pool header, EDX an index."""
        state = self.live
        state["log"].append(("pool_use", e.r32(POOL), e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def _decode(self, e):
        """The decoder: ECX (block + 0x10) >> 1, two stack words."""
        state = self.live
        state["log"].append(("decode", e.mu.reg_read(UC_X86_REG_ECX),
                             e.arg(0), e.arg(1)))
        return 0

    def _error(self, e):
        """The error logger: ECX a message, EDX a code."""
        state = self.live
        state["log"].append(("error", e.mu.reg_read(UC_X86_REG_ECX),
                             e.mu.reg_read(UC_X86_REG_EDX)))
        return 0

    def _present_a(self, e):
        """The first present path: ECX the node's +8 object, EDX the device,
        one stack word. The log carries the registers and the stack word the
        hook received."""
        state = self.live
        state["log"].append(("present_a", e.mu.reg_read(UC_X86_REG_ECX),
                             e.mu.reg_read(UC_X86_REG_EDX), e.arg(0)))
        return 0

    def _assert_line(self, e):
        """The assert trio's first call: it hands back the line it was given."""
        self.live["log"].append(("assert_line", e.arg(0)))
        return e.arg(0)

    def _assert_report(self, e):
        """The assert trio's second call: the string and the line."""
        self.live["log"].append(("assert_report", e.arg(0), e.arg(1)))
        return 0

    def _exit(self, e):
        """The assert trio's exit(-1): the log ends here."""
        self.live["log"].append(("exit", _s16(e.arg(0))))
        raise SystemExit(-1)

    def on_device_call(self, e, words, who):
        """The lock slot leaves the staging block's words for the bit 3 test and
        the decoder; the other slots only answer. Each entry names the object the
        disassembly hands the call, so a log line reads as an argument list."""
        state = self.live
        if who == "lock":
            block = e.arg(2)
            e.w32(block + FLAG_BYTE, state["lock_flags"])
            e.w32(block + PITCH_WORD, state["block_pitch"])
            e.w32(block + COUNT_WORD, state["block_count"])
            state["log"].append(("lock", e.arg(0), e.arg(1), e.arg(3), e.arg(4),
                                 state["lock_ret"]))
            return (state["lock_ret"], words)
        if who == "unlock":
            state["log"].append(("unlock", e.arg(0), e.arg(1), state["unlock_ret"]))
            return (state["unlock_ret"], words)
        if who == "tail":
            state["log"].append(("tail", e.arg(0), e.arg(1), e.arg(2)))
            return (0, words)
        if who == "node_present":
            state["log"].append(("present_b", e.arg(0), e.arg(1)))
            return (0, words)
        state["log"].append((who, e.arg(0), e.arg(1), e.arg(2)))
        return (0, words)

    def run(self, case):
        m = self.machine
        driver = m.alloc(0x80)
        m.mu.mem_write(driver + OWNER_WORD, struct.pack("<H", case["owner"] & 0xFFFF))
        # One block of nodes: the LEA chain gives [0x96fcb4] + owner * 24 - 0x18,
        # so the node for owner k sits at array + (k - 1) * 24. A negative owner
        # word reaches below the block, into the heap's own words.
        block = m.alloc(NODE_BYTES * NODE_COUNT + 0x100)
        for index in range(NODE_COUNT):
            m.w32(block + index * NODE_BYTES + 8, case["node_textures"][index])
            m.w32(block + index * NODE_BYTES + 0xC, case["node_objects"][index])
        self.node_block = block
        before = m.read(block, NODE_BYTES * NODE_COUNT)
        m.w32(POOL, case["pool"]["size"])
        m.w32(POOL + 4, case["pool"]["count"])
        m.w32(NODE_ARRAY, block)
        m.w32(PITCH_GLOBAL, case["pitch_global"])
        m.w32(PRESENT_FLAG, case["present_flag"])
        m.w32(MASK, case["mask"])
        m.w32(DEVICE_A, self.device_a)
        m.w32(DEVICE_B, self.device_b)
        m.w32(STAGING_OBJECT, self.staging_object)
        case["driver"] = driver
        case["node_array"] = block
        case["device_a"] = self.device_a
        case["device_b"] = self.device_b
        case["staging_object"] = self.staging_object
        self.live = {
            "log": [], "slot_ret": case["slot_ret"], "pool": dict(case["pool"]),
            "device_a": self.device_a,
            "lock_ret": case["lock_ret"], "unlock_ret": case["unlock_ret"],
            "lock_flags": case["lock_flags"], "block_pitch": case["block_pitch"],
            "block_count": case["block_count"],
        }
        try:
            eax = m.call(FUNC, ecx=driver, limit=CALL_LIMIT)
        except SystemExit as stop:
            eax, terminated = stop.code, True
        else:
            terminated = False
        return {
            "eax": eax,
            "terminated": terminated,
            "owner": _s16(m.r16(driver + OWNER_WORD)),
            "pool": {"size": m.r32(POOL), "count": _s16(m.r32(POOL + 4))},
            "node": node_address(m.r32(NODE_ARRAY), _s16(m.r16(driver + OWNER_WORD))),
            "node_block_before": before,
            "node_block_after": m.read(block, NODE_BYTES * NODE_COUNT),
            "log": self.live["log"],
        }


def describe(key, got, want):
    """A short line naming the first difference of an observable."""
    if key == "log":
        for index in range(min(len(got), len(want))):
            if got[index] != want[index]:
                return f"entry {index}: got={got[index]!r} want={want[index]!r}"
        return f"got={len(got)} entries want={len(want)}"
    if isinstance(got, int) and isinstance(want, int):
        return f"got=0x{got:08x} want=0x{want:08x}"
    return f"got={got!r} want={want!r}"


def _case(owner, present_flag, slot_ret=1, lock_ret=0, unlock_ret=0,
          lock_flags=0x8, block_pitch=0x40, block_count=0x20, mask=MASK,
          pitch_global=0x200, pool=None, node_textures=None, node_objects=None):
    return {
        "driver": None, "node_array": None, "device_a": None, "device_b": None,
        "staging_object": None,
        "owner": owner, "present_flag": present_flag, "mask": mask,
        "pitch_global": pitch_global, "slot_ret": slot_ret,
        "lock_ret": lock_ret, "unlock_ret": unlock_ret,
        "lock_flags": lock_flags, "block_pitch": block_pitch,
        "block_count": block_count,
        "pool": pool or {"count": 0, "size": 8},
        "node_textures": node_textures or [0x1000 + i for i in range(NODE_COUNT)],
        "node_objects": node_objects or [None] * NODE_COUNT,
    }


def fixed_cases():
    """Shapes covering the two paths, the fatal lines, the lock and unlock
    failures, the missing bit 3 and the pitch halving."""
    cases = []
    # 0: a fresh owner word, the second present path
    cases.append(_case(0, 0))
    # 1: a fresh owner word, the first present path
    cases.append(_case(0, MASK))
    # 2: index 0 of the pool, reused
    cases.append(_case(1, 0, node_textures=[0x2000] + [0x1000 + i for i in range(NODE_COUNT - 1)]))
    # 3: the reuse path with an owner word carrying bit 15
    cases.append(_case(-3, 0))
    # 4: a reused index with the first present path
    cases.append(_case(2, MASK))
    # 5: the slot helper answers 0: nothing else runs
    cases.append(_case(0, 0, slot_ret=0))
    # 6: the lock fails, the error message 0x6fc2a4
    cases.append(_case(0, 0, lock_ret=0x88760005))
    # 7: the unlock fails, the error message 0x6fc284
    cases.append(_case(0, MASK, unlock_ret=0x80004001))
    # 8: the lock answers without flag bit 3: fatal 0x1ad
    cases.append(_case(0, 0, lock_flags=0x0))
    # 9: an odd pitch, so the decoder's halving shows
    cases.append(_case(0, 0, block_pitch=0x123))
    # 10: the index one past the pool's count: fatal 0x19d
    cases.append(_case(0, 0, pool={"count": 1, "size": 1}))
    # 10b: a negative index out of the pool: fatal 0x19c
    cases.append(_case(0, 0, pool={"count": -1, "size": 8}))
    # 11: a reused index with an odd pitch and an empty block count
    cases.append(_case(-5, MASK, block_pitch=0x1F, block_count=0))
    return cases


def random_case(rng):
    """A random owner word, present flag, pool and lock behaviour."""
    return _case(
        rng.choice((0, 1, 2, 5, -1, -3, -300, rng.randrange(-32768, 32768))),
        rng.choice((0, 1, MASK)),
        slot_ret=rng.choice((1, 1, 1, 0)),
        lock_ret=rng.choice((0, 0, 0, 0x88760005, 0x80004001)),
        unlock_ret=rng.choice((0, 0, 0, 0x88760104)),
        lock_flags=rng.choice((0x8, 0x8, 0x0, 0x9)),
        block_pitch=rng.choice((0, 2, 0x40, rng.randrange(0, 512))),
        block_count=rng.choice((0, 1, 0x20)),
        pool={"count": rng.choice((0, 1, 3)), "size": rng.choice((1, 4, 8))},
        node_textures=[rng.randrange(1 << 32) for _ in range(NODE_COUNT)],
        node_objects=[None] * NODE_COUNT,
    )


def check(exe, seed, count, mutation=None):
    """Run the fixed cases then random ones; compare the run against the model
    key by key. Return a message on the first difference, else None."""
    rig = Rig(exe)
    rng = random.Random(seed)
    cases = list(fixed_cases())
    cases.extend(random_case(rng) for _ in range(max(0, count - len(cases))))
    for number, case in enumerate(cases):
        case["node_objects"] = [rig.node_object] * NODE_COUNT
        got = rig.run(case)
        want = model(case, mutation)
        answers, owner, pool, words, log = want
        node = node_address(case["node_array"], owner, mutation)
        words_got = node_words_got(rig, node, case["node_array"])
        if words_got is None:
            if got["node_block_before"] != got["node_block_after"]:
                return (f"case {number} FUN_{FUNC:08x} node words: the planted "
                        f"array changed for the node {node:#x} outside it")
            words_got = (0, 0, 0)
        observed = {
            "eax": got["eax"],
            "terminated": got["terminated"],
            "owner": got["owner"],
            "pool": got["pool"],
            "node words": words_got,
            "log": got["log"],
        }
        expected = {
            "eax": answers,
            "terminated": log[-1][0] == "exit" if log else False,
            "owner": owner,
            "pool": pool,
            "node words": (words[0], words[1], words[2]),
            "log": log,
        }
        for key in expected:
            if observed[key] != expected[key]:
                return (f"case {number} FUN_{FUNC:08x} {key}: "
                        f"{describe(key, observed[key], expected[key])}")
        eip = rig.machine.mu.reg_read(UC_X86_REG_EIP)
        if not got["terminated"] and eip != emu.RET_MAGIC:
            return (f"case {number} FUN_{FUNC:08x} did not return: "
                    f"eip=0x{eip:08x}")
    return None


def m_read(rig, address):
    return rig.machine.r32(address)


def node_words_got(rig, node, array):
    """The three words of the node, or None when the node lies outside the
    planted array: there is no mapped memory to read, and the array itself is
    compared with its state before the call instead."""
    index = (node - array) // NODE_BYTES
    if not 0 <= index < NODE_COUNT:
        return None
    return (m_read(rig, node + 4), m_read(rig, node + 8), m_read(rig, node + 0xC))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--exe", type=Path, help="game.exe 1.14d")
    parser.add_argument("--seed", type=int, default=20261229)
    parser.add_argument("--count", type=int, default=24)
    parser.add_argument("--mutation-check", action="store_true")
    options = parser.parse_args()
    exe = options.exe or Path(os.environ.get("D2D_GAME_EXE", ""))
    if not exe or not Path(exe).is_file():
        raise SystemExit("pass --exe /path/to/game.exe (1.14d)")
    digest = hashlib.sha256(Path(exe).read_bytes()).hexdigest()
    if digest != SHA256:
        raise SystemExit(f"{exe} is not game.exe 1.14d (sha256 {digest})")
    message = check(exe, options.seed, options.count)
    if message:
        raise SystemExit(f"FAIL {message}")
    print(f"ok: {max(options.count, len(fixed_cases()))} cases for FUN_{FUNC:08x} {NAME} "
          f"({len(fixed_cases())} of them fixed)")
    if options.mutation_check:
        for name in MUTATIONS:
            message = check(exe, options.seed, options.count, name)
            if message:
                print(f"caught FUN_{FUNC:08x}.{name}: {message}")
            else:
                print(f"MUTATION NOT CAUGHT: {name}")
                raise SystemExit(f"FUN_{FUNC:08x}.{name} is not caught")
        print(f"ok: {len(MUTATIONS)} mutations caught for FUN_{FUNC:08x}")


if __name__ == "__main__":
    main()