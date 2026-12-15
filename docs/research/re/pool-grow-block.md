# A pointer is brought inside its pool block by `FUN_0040a1f0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the disassembly of
`0x40a1f0..0x40a384` with `objdump -d`, 2026-12-15.

```text
0040a1fc MOV ESI,ECX / TEST ECX,ECX      ; a pool; zero takes the default at 0x74f104
0040a213 TEST EDI,EDI                   ; the pointer argument
0040a21f CALL FUN_0040a080              ; null pointer: allocate it directly and answer
0040a251 CALL FUN_004099d0              ; lookup in the pool's sorted block list
0040a26d CALL FUN_004098b0              ; miss: resize a big block under the pool's lock
0040a283 CMP EDI,ECX / JAE               ; below the block key? resize again
0040a2ab MOV ESI,[EAX+0x14]             ; sub-structure pointer
0040a2b3 IDIV DWORD PTR [ESI+0x18]      ; (pointer - key) / divisor, signed, truncated
0040a2b9 CMP EBX,[ESI+0x1c] / JL        ; quotient against the slot bound
0040a2e7 CALL ds:EnterCriticalSection   ; under the sub-structure's lock
0040a2fe TEST [EBX*4+0x6ce268],EAX      ; in-use bitmap, index masked with 0x1f
0040a33b CALL FUN_0040a080              ; wide request: allocate the new block (size = first stack word)
0040a356 CALL FUN_006829c0              ; range check on the pair
0040a369 CALL pool_free_block           ; the old block leaves through it
```

Four hundred and nine bytes, `RET 0xc`: ECX a pool (the default `0x74f104` when zero), EDX a pointer,
and three stack dwords that reach `pool_free_block` and the diagnostic lines as file/line claims. The
function is the pool-aware core of the growing allocator: runtime-support.md records `FUN_004098b0`
as the helper it calls to resize a big block under the pool's lock, and exceptions.md describes its
two callers — the pool-free growing wrapper `FUN_0040b3f0` and the pool-carrying one at `0x40b4b0`,
which datatbls.md models as the realloc of the table buffers.

A null pointer runs straight to `FUN_0040a080` and returns its answer when non-zero. Otherwise the
pointer is looked up in the pool's sorted block list; a miss resizes with `FUN_004098b0`. A hit below
the block key does the same. At or above it, the offset from the key is divided by `[sub+0x18]`
(`sub = [handle+0x14]`) and the truncated quotient must stay under `[sub+0x1c]`; out of range, the
block resizes again. In range, the sub-structure's critical section is entered, the quotient selects
a word of the table at `[[handle+4]]` shifted right by five, its bit `quotient & 0x1f` is tested in
the in-use bitmap based at `0x6ce268`, and a set bit with the divisor at or above the first stack
word hands the pointer back. Below that threshold the function allocates through `FUN_0040a080`,
hands the pair to `FUN_006829c0`, frees the old block through `pool_free_block` and returns the new
one. Each failure runs the diagnostic triad — `assert_caller_address`, the report against the empty
string at `0x6cc837`, `-1` into the exit thunk — and the exit thunk ends the process, so the stock
lookup runs once. The oracle's `fatal` handler returns `FATAL_RETURN` instead of exiting, so its
retry cases are oracle-only and a run there can pass that point more than once.

One quirk matters for anyone replaying it: the resize sites take their pool argument from ESI, which
the target overwrites along the way — with `[handle+0x14]` on an at-or-above-key pass, and with the
third stack word once the wide path runs. Later loop-back resizes therefore receive those values as
the pool.

```sh
cd tools/emu
.venv/bin/python pool_grow_block.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040a1f0` | `pool_grow_block` | ECX a pool (default `0x74f104` when zero), EDX a pointer, three stack dwords. A null pointer allocates via `FUN_0040a080`; otherwise the block list lookup decides between resizes through `FUN_004098b0` and an in-range bitmap check under the sub-structure's lock. The wide path reallocates when the divisor is below the first stack word, range-checks through `FUN_006829c0` and frees the old block through `pool_free_block`. Failure paths run the assert triad and end in the exit thunk. Callers `FUN_0040b3f0` (pool-free) and `0x40b4b0` (pool-carrying, datatbls.md). Oracle: `tools/emu/pool_grow_block.py` | no counterpart found in the tree; d2d owns its memory |

## What belongs to it

`pool_free_block` (`00409ab0`, src-frontier.md) clears the same in-use masks at `0x6ce268` /
`0x6ce2e8` that this function's bitmap test reads, and `alloc_checked` (`0040b430`) wraps the bare
allocation helper `FUN_0040a080`. The lookup, resize and size-class helpers around it (`004099d0`,
`004098b0`, `pool_size_class` at `004091b0`) form the block-list machinery the docs already trace.