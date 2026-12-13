# The battle.net poll step `FUN_00441500`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x441500..0x44199c` with the Ghidra `Disasm` script, 2026-12-13.
`XrefsTo 0x441500` found no caller; the one reference in the image is the
`PUSH 0x441500` at `0x441fa1` inside `FUN_00441b70`, which hands the address to
`FUN_004fa590`, the loop driver the chat dialog and the main menus also use
(chatdlg.md, frontend-mainmenus.md). The name below is the one the tracing agent
chose.

```sh
cd tools/emu
.venv/bin/python bnet_poll.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00441500` | `bnet_poll` | One stack word it leaves unread (`RET 4`): one poll of the battle.net client. Answers 1 when it did work and 0 when it did not. See the sections below | no counterpart found in the tree |

## The prologue

`SetRect` (through the import at `0x6cc498`) fills a 20-byte local from the four
constants `0x91`, `0xb`, `0x28f` and `0x47`. `FUN_004f97b0` then looks at that
local and the answer picks a word to send: nonzero takes `DAT_0077bc18`, zero
takes `DAT_0077bc14`, and `FUN_004f9160` gets the word.

With the state word `DAT_0077bbe4` equal to 2 and the pending word
`DAT_0077bbf0` nonzero, `GetTickCount` less that word decides. A difference of
`0x7530` or less carries on. Past it the state goes to 0, `FUN_00524a30(0x1415)`
and `FUN_0043fb50` report the timeout with a format word of 0, and the pending
word clears.

## The work flag and the dispatch

`FUN_00447a10` OR-ed with `FUN_00449b70` is the work flag, kept in the stack
frame at `[EBP-4]`. The state word then picks a block: 1 to `0x44176f`, 2 to
`0x44165e`, 3 to `0x4415c2`, anything else straight to the tail at `0x441844`.

### State 1 — the handshake

`FUN_00449b30` has to be nonzero. `FUN_00449bd0` gives a word that must be
nonzero and equal to the peer word `DAT_0077bbdc`, then `FUN_00449c00` gives the
command. A command above `0x20` reports the string `0x1414`; otherwise the byte
map at `0x441a60` indexes the five-entry table at `0x441a4c`.

Command 0 (`0x4417b7`) is the handshake step: the state goes to 2, the serial
word `DAT_0070cd60` is raised by one with a wrap to zero skipped, stored back,
handed to `FUN_0044a4e0` with `client + 0x1f` and `client + 0x245`, stored as the
new peer word and reported through the interface slot `+0x34` with the empty
string `0x6cc837`. The four other targets report `0x1411` to `0x1414`.
Each target that reports clears the state first.

### State 2 — the command switch

The same packet test and the same peer test, then the command against `0x7d` and
the byte map at `0x4419cc` indexing the twelve-entry table at `0x44199c`.

Command 0 is the accept at `0x44190c`: the dword `client + 0x19` becomes 3, the
word from `FUN_00449be0` lands at `+0x1d`, the dword from `FUN_00449de0` at
`+0x229`, and the NUL-terminated string from `FUN_00449bc0` is copied byte by
byte, terminator included, to `+0x37`. Those three fields are the join data of
the MCP 04 reply: the token, the game hash and the D2GS address string
(docs/design/battlenet.md). The word `DAT_0077bda0` is set to 1, the
interface slot `+0x3c` runs with `client + 0x1f` and `client + 0x245`, then
`FUN_004f9160(0)` and `FUN_004f9190` run and the poll answers 1 from there.

The other targets clear the state and report. Seven of them carry a fixed string
(`0x1427` to `0x142a`, `0x1426`, `0x2775`, `0x2776`, and `0x1415` for the
over-limit arm). Three pick it at run time: `0x4416ce` takes `0x5522` or `0x14f4`
from bit 0x20 of the client word `+0x1ef`, `0x4416f6` takes `0x5521` or `0x14f3`
from the same bit, and `0x44171f` takes `0x2ab1` or `0x2ab2` from the client byte
`+0x3c2`.

### State 3 — the incoming packet

`FUN_00449b30` has to be nonzero, then `FUN_00449d50` gives the packet. The word
at `+4` decides: zero ends the block, a word that is not the peer word
`DAT_0077bbdc` goes to `0x441644`, where a word equal to `DAT_0077bbe0` runs
`FUN_00442eb0(packet)` and the packet is dropped either way.

On the peer word the command from `FUN_00449c00` picks: `0x33` runs
`FUN_00442c20`, `0x32` runs `FUN_00443130` then `FUN_004413e0(1)`, a nonzero
dword at `+0` runs `FUN_00442c20` and anything else runs `FUN_00442b90(packet)`.
Each of those four drops the packet afterwards.

## The tail

Three timers run against the tick. `DAT_0077bdc0` with the limit `0x3a98` adds
its wrapped difference, raises the work flag, calls the interface slot `+0x30`
and then `FUN_004413e0` — unless bits 0x8 and 0x4 are both set in the client word
`+0x1ef`, in which case the ask is skipped. When the ask does run and the client
byte `+0x22d` is set, `FUN_00449b30` is asked again and the argument is 1 only
when that answer is zero. While the state is 3, `DAT_0077bdbc` runs the same
`0x3a98` limit into `FUN_00445020`. `DAT_0077bdb8` runs a `0x3e8` limit into
`FUN_00442e00`.

`FUN_0043e3a0` closes the poll. With no timer fired the poll answers 0. With the
work flag set it jumps back to the dispatch at `0x441591`, so one call can run a
state block twice; otherwise it answers 1.

## The tables

Both command tables were read out of the image at `0x44199c` and `0x441a4c`; the
oracle loads them at startup rather than hard-coding them.

| Table | Entries | Byte map | Indexes |
|---|---|---|---|
| `0x44199c` | `0x44190c`, `0x4416b0`, `0x4416a6`, `0x4416ba`, `0x4416c4`, `0x441747`, `0x4416ce`, `0x4416f6`, `0x441751`, `0x44175b`, `0x44171f`, `0x441765` | `0x4419cc`, `0x7e` bytes: 0 to 0, `0x2a` to 1, `0x2b` to 2, `0x2c` to 3, `0x2d` to 4, `0x5b` to 5, `0x5d` to 6, `0x5e` to 7, `0x75` to 8, `0x76` to 9, `0x7c` to 10, anything else to 11 | the command, guarded by `CMP EAX,0x7d` |
| `0x441a4c` | `0x4417b7`, `0x441813`, `0x44181a`, `0x441821`, `0x441828` | `0x441a60`, `0x21` bytes: 0 to 0, 1 to 29 to 4, `0x1e` to 1, `0x1f` to 2, `0x20` to 3 | the command, guarded by `CMP EAX,0x20` |

## The oracle

`tools/emu/bnet_poll.py` hooks the two helpers behind the local, the tick and
`SetRect` imports, the two work flags, the packet readers, the three report
helpers, the interface vtable slots and the timer callees. It compares the call
trace, the return value, thirteen globals, three client fields and the copied
name. The 28 planted bugs drop the packet and peer tests, both table indexes and
both over-limit ids, the serial wrap and its two stores, the interface call, the
accept stores and the name copy, the three timer thresholds and the timer store,
the client mask, the work flag, the poll close and the state clear; 31 fixed
cases catch them one at a time.