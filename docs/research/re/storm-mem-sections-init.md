# The memory-section init `FUN_00411CD0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from
the disassembly of `0x411cd0..0x411d31` (97 bytes) with the Ghidra `Disasm`
script, 2026-12-22.  The persistent oracle is
`tools/emu/storm_mem_sections_init.py`:

```sh
cd tools/emu && .venv/bin/python storm_mem_sections_init.py --exe /path/to/game.exe --mutation-check
```

`FUN_00411CD0` is the one-time init of the Storm tracked allocator: it reads
the two debug switches out of the registry and initializes the 256 bucket
`CRITICAL_SECTION`s that `SMemAlloc` (`FUN_00413020`, `chat-ignorelist.md`)
enters per bucket.  `XrefsTo 0x411cd0` on 2026-12-22 lists 16 sites, among them
the allocator itself and `storm_init` (`FUN_0041bee0`, `source-storm-init.md`),
which calls it as the first of its three calls.  d2d has no counterpart of the
row below.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00411CD0` | `storm_mem_sections_init` | No argument, plain `ret`.  The word at `DAT_007788d0` set returns at once; otherwise the registry reader `FUN_00414f10` reads `"Internal"` / `"Debug Memory"` into `DAT_007784c4` and `"Internal"` / `"Protect Memory"` into `DAT_00776cbc`, then `InitializeCriticalSection` runs on the 0x100 sections at `0x776cc0` (stride 0x18), `DAT_007788d0` is set to 1 and the three saved registers are restored.  XrefsTo: 16 (2026-12-22) | no counterpart |

## The disassembly

```text
00411cd0  CMP dword ptr [0x007788d0],0x0
00411cd7  JNZ 0x00411d30
00411cd9  PUSH EBX
00411cda  PUSH ESI
00411cdb  PUSH EDI
00411cdc  PUSH 0x7784c4
00411ce1  PUSH 0x0
00411ce3  PUSH 0x6cecbc
00411ce8  PUSH 0x6cecb0
00411ced  CALL 0x00414f10
00411cf2  PUSH 0x776cbc
00411cf7  PUSH 0x0
00411cf9  PUSH 0x6ceca0
00411cfe  PUSH 0x6cecb0
00411d03  CALL 0x00414f10
00411d08  MOV EBX,dword ptr [0x006cc210]
00411d0e  MOV ESI,0x776cc0
00411d13  MOV EDI,0x100
00411d18  PUSH ESI
00411d19  CALL EBX
00411d1b  ADD ESI,0x18
00411d1e  SUB EDI,0x1
00411d21  JNZ 0x00411d18
00411d23  POP EDI
00411d24  POP ESI
00411d25  MOV dword ptr [0x007788d0],0x1
00411d2f  POP EBX
00411d30  RET
```

The guard is `DAT_007788d0`, the word the allocator tests before it calls this
function (`chat-ignorelist.md` step 1: a guard still 0 after the call is fatal).
It is written to 1 after the sections run, so a second entry — from another
caller, or from the allocator itself — returns without touching anything.

The two `CALL 0x00414f10` sites push four words each, in this order: the output
pointer, a 0, the value name and the key.  `FUN_00414F10` is the registry dword
reader the option loaders use (`frontier-ring.md`, `menu.md`); it reads its
arguments back through `[EBP+8]`, `[EBP+0xc]`, `[EBP+0x10]` and `[EBP+0x14]` and
ends in `RET 0x10` at `0x414f74`, so the callee removes the four words.  The
pushed constants are the strings the image holds, read back with
`DumpBytes 0x6ceca0 0x6cecd0 0x10`:

```text
006ceca0: 50 72 6f 74 65 63 74 20 4d 65 6d 6f 72 79 00 00   "Protect Memory"
006cecb0: 49 6e 74 65 72 6e 61 6c 00 00 00 00               "Internal"
006cecbc: 44 65 62 75 67 20 4d 65 6d 6f 72 79 00 00 00 00   "Debug Memory"
```

Both reads therefore ask the key `Diablo II` for `"Debug Memory"` and for
`"Protect Memory"`, and store the answers into `DAT_007784c4` and
`DAT_00776cbc` — the two dwords `debug_mem_flags` (`FUN_00411D40`,
`debug-mem-flags.md`) writes back from the command line, and that the
allocator reads as its debug switches.

`0x6cc210` is the `InitializeCriticalSection` slot of the PE import directory;
the loop then walks `ESI` from `0x776cc0` with a stride of 0x18 for 0x100
iterations, which is the bucket lock array `storm_bucket_lock_lookup`
(`FUN_00411740`) and `storm_handle_lock` (`FUN_00411710`) index with
`0x776cc0 + bucket * 0x18` (`unnamed-frontier.md`).

## The oracle

`tools/emu/storm_mem_sections_init.py` runs game.exe's own code and compares
the runs with a Python model written from the disassembly above.  It hooks the
registry reader at `0x414f10` — recording the four words of each call and
writing a chosen answer through the output pointer, so the two globals show
what the read produced — and replaces the `InitializeCriticalSection` import
slot with a handler that records the section pointer it is entered with.  Each
case rewrites the guard, the two switch dwords and six neighbouring dwords
(`0x776cb8`, `0x776cc0`, `0x776cc4`, `0x7784c0`, `0x7784c8`) with sentinels,
calls the function with junk in EBX, ESI and EDI, and compares the ordered call
log, the watched dwords, the junk values EBX/ESI/EDI leave with, the ESP after
the `ret` and EIP == `emu.RET_MAGIC`.

The fixed cases cover the guard at 0, at 1 and at 2, the reader answering 0, 1,
a non-zero value that is not 1 and the extremes, and the section array starting
at `0x776cc0` with a stride of 0x18 for 0x100 entries.  The random cases draw
the guard, the two answers and the junk registers.  `--mutation-check` plants 14
defects in the model (the guard test ignored, the guard left at 0 or written as
2, the two value names swapped, the second read asking for the wrong key, that
read skipped, a third read added, the two output pointers swapped, a non-zero
flags word, both reads answered from the first answer, both answers forced to 0,
the stride at 0x1c, 0xff sections and the array offset by one section) and each
of them is caught, at the default count and at `--count 1`.