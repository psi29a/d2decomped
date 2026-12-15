# palshift_dat_open

How a monster class gets its `palshift.dat` block loaded, `FUN_00477170`, traced against
game.exe 1.14d and modeled by an oracle that runs the real bytes.

| Address | Name | Notes | Counterpart |
| --- | --- | --- | --- |
| `FUN_00477170` | `palshift_dat_open` | ECX monster class, plain RET. Gates on `monstats_row` (null) and on an existing `palshift_find` node, builds `Data\Global\Monsters\<code stem>\Cof\palshift.dat`, opens it, fills a 0x1008 block through the thunk family, hands it to `palshift_block_apply`, links it into the cached list head at `DAT_0x7b957c` and into the per-id slot table pointed at by `DAT_0x7b9578`; returns the last `monstats_count` answer | frontier-ring.md cites the function; this file pins the path construction and the block layout |

## Evidence

Ghidra `Disasm` over `0x477170..0x47746f` on 2026-12-15 (181 instructions), cross-checked with
Ghidra's decompilation of the same range and with a run of the oracle below. The three strings
were read back from the image at `0x6d6fdc` ("Data\Global\Monsters\" plus NUL, 22 bytes),
`0x6d6fc8` ("\Cof\palshift.dat" plus NUL, 18 bytes) and `0x6d6f68` (the allocation's source tag).

Three facts that fix what the decompilation left open:

- The two code bytes at row +0x10 and +0x11 each map to zero when the byte is a space; the third
  byte at +0x12 is read but its slot in the frame is overwritten with zero before any copy, so
  the third byte leaves no trace on the path.
- The prefix copy lands on the frame's terminator slot and the code block is appended there: the
  block copy length is the index of the first zero byte plus one, which stops at the first mapped
  space, and the suffix write then covers that trailing zero. Measured paths confirm both shapes:
  codes "no" give `...\Monsters\no\Cof\...`, a leading space gives `...\Monsters\\Cof\...` with
  the second code dropped as well, since the scan stops at the first zero regardless.
- `DAT_0x7b9578` holds a pointer, not the table itself: the counter loop stores through it at
  `[DAT_0x7b9578] + 4 + id * 8`.

## What it does

The call takes the class in ECX and ends in a plain `ret`. A null `monstats_row` answer or an
existing `palshift_find` node both end it early with that callee's answer. Otherwise the built
path reaches `file_open` (0x516e46) in EDX with the stack words (&a frame local, 1); a zero
answer ends the call there and leaves EAX at 0.

On a successful open the allocation thunk (0x40b380) runs with 0x1008 in ECX and the tag string
in EDX (line word 0xf4), `memset` zeroes the block, `file_read_error_name` (0x516f85) reads 0x800
into block + 4 and `file_close` takes the handle. `palshift_block_apply` (0x477060) then gets the
class in EAX and the block in EDX; the block's first dword takes the class, its +0x1004 keeps the
old list head, and `DAT_0x7b957c` takes the block. A counter under `monstats_count` (0x45c460)
runs while its index is below the count: an id equal to the class puts the block's pointer into
the slot table, and the return value is the last count answer.

## Oracle

`tools/emu/palshift_dat_open.py` runs the real bytes with the eight callees hooked; it compares
the call log (paths included as the bytes handed to `file_open`), the answer, `DAT_0x7b957c`,
the whole block and the seeded slot-table buffer. The frame region under the entry ESP is zeroed
before each run: two of the string scans stop on a zero they find there, so an untouched frame
would leave where it stops writing undefined. Fixed cases pin each claim — a space-mapped first
code (path without any code), a second code dropped by the truncation, a class below the count
(the slot store firing) and the early-exit shapes; random cases cover the rest.