# pool-system-create

The static pool system table, `FUN_00409dd0`, traced against game.exe 1.14d and modeled by
an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_00409dd0` | `pool_system_create` | Three stack words (plain RET): an out pointer, a name and a slot count. A null out pointer clears `[0x74f0e8, +0xbea4]`, initializes the global section at `0x74f0ec` and sets the flag; the call then recycles or takes one 0x17cc entry of the table at `0x74f104` and fills its slots | traced here; the users are in runtime-support.md and src-frontier.md |

## Evidence

`objdump -d -M intel` over `0x409dd0..0x409fe9` on 2026-12-15, cross-checked with Ghidra's
decompilation of the same range. The pointer table at `0x6cc210`, `0x6cc214`, `0x6cc218`
and `0x6cc224` resolves to InitializeCriticalSection, LeaveCriticalSection,
EnterCriticalSection and RaiseException; the thunk at `0x681ef0` is the memset entry. The
copy helper `FUN_004135d0` was probed on its own through the emulator: a null argument logs
code 87 through `FUN_0041c340` and copies nothing, otherwise it writes the string plus one
terminating zero and answers the number of bytes written.

Three facts the disassembly fixes:

- The clear for a null out pointer runs to `0x75af8c`, so it also drops the class counter at
  `0x75af64` and the free list (count `0x75af88`, indices from `0x75af68`).
- Eight entries is the ceiling: the ninth request leaves the global section, logs
  "Insufficient pre-allocated pool systems" through `FUN_00409020` and raises
  `0xe0000001` before returning 0.
- The slot count reads its word signed, so a value with the top bit set also gives one slot;
  otherwise it is the bit length of the argument minus one, less three. The largest count a
  32-bit word can ask for is 28, which leaves the over-forty assert path unreachable here.

## What it does

Each entry lays its slots out at `0x30` bytes: a section at `+0x20` that gets initialized but
not entered, a seed at `+0x38` (0x10 for the first slot, then `1 << (j+4)`), a quota word at
`+0x3c` and a capacity at `+0x40`. The quota comes from 0x80000 split into whole chunks when
the seed is over 0xf4240 or the seed times 0x100 reaches 0x40000, from the constant 0x100 on
the branch where that product stays below 0x40000 but reaches 0x10000, and from 0x10000 split
into whole chunks below that. Before the loop `+0x1c` takes the slot count and `+0x7a8` a
zero; after it the tail memset covers `+0x7ac` for 0xffc bytes, which stops short of the name
field at `+0x17ac`.

## What belongs to it

The table's readers are documented elsewhere: `pool_size_class` (`FUN_004091b0`) turns a size
into a slot count, `pool_block_add` and `pool_block_remove` maintain the sorted list at
`+0x7a8`, and `pool_release_empty` walks the sub-pools of the global entry. The error logger
`FUN_00409020` and the copy helper `FUN_004135d0` are called here for the first time in this
file's notes; both keep their own behaviour out of this entry's scope.

## Oracle

    cd tools/emu && .venv/bin/python pool_system_create.py --exe /path/to/game.exe --count 300
    cd tools/emu && .venv/bin/python pool_system_create.py --exe /path/to/game.exe --mutation-check

The oracle runs `FUN_00409dd0` on real bytes with the memset thunk, the logger and the copy
helper's reject path stubbed, plants the flag, the class counter and the free list per case,
fills a sentinel over the eight table entries plus an out word, and compares that table byte
by byte, those globals, the out word, EAX and ESP against a model transcribed from the
disassembly. It also compares a log of the section imports taken, each memset destination
with its byte and count, the logger strings and any RaiseException.