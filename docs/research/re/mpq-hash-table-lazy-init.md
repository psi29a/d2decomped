# The MPQ hash-table lazy-initialisation gate, `FUN_00415b90`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), Ghidra
headless `Disasm 0x415b90 0x415bb0`, `Disasm 0x415390 0x415480`, the four call
sites of `XrefsTo 0x415b90` and `Disasm 0x41bac0 0x41bb00`,
`Disasm 0x419355 0x419375`, `Disasm 0x4183b5 0x4183d5` and
`Disasm 0x4191c0 0x4191e0` on 2026-12-22. The oracle is
`tools/emu/mpq_hash_table_lazy_init.py`; it runs game.exe's own code with the
tail-jump target hooked:

```sh
cd tools/emu && .venv/bin/python mpq_hash_table_lazy_init.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00415b90` | `mpq_hash_table_lazy_init` | With the block pointer at `[0x779048]` null it passes 0x100001 in EAX and tail-jumps to `FUN_00415390`, so that function's answer comes back; with the pointer set it returns leaving EAX as its caller had it | no counterpart found in d2d (not compared) |

## The twenty bytes

```
CMP dword ptr [0x00779048],0x0    ; 83 3d 48 90 77 00
JNZ 0x00415ba3                    ; 75 0a
MOV EAX,0x100001                  ; b8 01 00 10 00
JMP 0x00415390                    ; e9 ed f7 ff ff   (tail jump: no stack words)
RET                               ; c3
```

`DAT_0x779048` is the block the MPQ name hash `FUN_00415330` (`mpq_name_hash`)
reads through its `+0` word and that the MPQ dword decryptor `FUN_004152d0` reads
from `+0x1000`; mpq-hash-lookup.md:50-53 records both. The tail-jump target
`FUN_00415390` takes that value in EAX, re-reads `[0x779048]`, and when it is still
null allocates `0x1400` bytes through `FUN_00413020` (`storm_mem_alloc`, names.tsv:
`(size, file, line, flags)`) with the file pointer at 0x6cf084 — that string reads
`.\SOURCE\SFILE.CPP` and the line word is 0x340 — stores the block back and then
fills per-bucket values derived from EAX with the multiplier 0x7d (the same fold
`mpq_name_hash` walks per character). The gate itself makes no write of its own:
it only decides which of the two paths runs.

## Callers

| Site | Caller | Context |
|---|---|---|
| 0x41bac9 | `d2d_sfile_open_plain` (names.tsv) | Right after EnterCriticalSection on 0x779068; the answer is dropped |
| 0x419361 | `FUN_004192f0` | mpq-hash-lookup.md lists it as the SFileOpenFileEx member-name hash user; same critical section, answer dropped |
| 0x4183c0 | `FUN_00418390` | Answer dropped, then `FUN_00417f10` runs |
| 0x4191c7 | `FUN_00419180` | Answer dropped, then the argument comparison and the error path at `[0x6cc218]`/`[0x6cc214]` |

Each of the four sites has just taken the file critical section at 0x779068 through
`[0x6cc218]`, so the gate runs under that lock and its purpose is to make the block
exist before archive code reads it. The answer goes unused there: each call site is
followed by unrelated work.

## The oracle

`tools/emu/mpq_hash_table_lazy_init.py` hooks `FUN_00415390`, so neither the
allocation nor the seed fill runs, and sets `[0x779048]` per case to 0 or to a heap
pointer. Each case presets EAX with a distinctive value and calls the gate with no
stack arguments; the observables are the answer that comes back, the value the hook
received, the block pointer afterwards, the return word on the stack and ESP. The
five fixed cases cover both branches of the check, an answer equal to the seed value,
a zeroed EAX on the set path and a null block whose target answers zero; random cases
draw blocks that include 0 and addresses inside the image plus preset values that may
themselves be 0x100001. Thirteen mutations are caught at the default count and at
`--count 1`: running on both paths, skipping the call, a wrong seed value (0x100000 and
0), the seed unobserved, the block pointer reported as the allocation size or as zero
or bumped by it, the answer dropped on the null path, EAX cleared on the set path,
the return word missing and ESP off by four or eight after the `RET`.