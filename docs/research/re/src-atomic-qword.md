# SOURCE: the atomic qword pair — game.exe 1.14d

Rows of `build/gaps/functions.tsv` that were `untouched` on 2026-12-09, read from
the local disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`): `Disasm`
over each function's own range and `DumpBytes 0x4107d0 0x4107f0 16` for the
bytes. Two 32-bit helpers sit next to each other at `0x4107b0` and `0x4107d0`,
both built on `LOCK CMPXCHG8B` and both taking their two qword addresses in
`EDX` and `ECX` with no stack word. One of them moves a qword and the other
loads one. The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004107b0` | `qword_atomic_store_from` | Twenty-three bytes, no stack word. `PUSH EBX` and `PUSH EDI` save the two callee-saved registers, `MOV EDI,ECX` takes the address of the qword to write, `MOV EBX,[EDX]` and `MOV ECX,[EDX + 0x4]` load the pair `CMPXCHG8B` stores, and `MOV EAX,[EDI]` and `MOV EDX,[EDI + 0x4]` take the qword at `[EDI]` as the pair it compares. `LOCK CMPXCHG8B qword ptr [EDI]` therefore matches on the first pass and stores `ECX:EBX` over it; the `JNZ` back to it retries when the qword changed under those loads. `POP EDI` and `POP EBX` put the two saved registers back, `EAX` and `EDX` end holding the two halves the destination had and `ECX` the new high half, and the bare `RET` leaves `ESP` 4 bytes above the entry `ESP`. `XrefsTo 0x4107b0` on 2026-12-10 lists three `UNCONDITIONAL_CALL`s, at `0x410a11` and `0x410a6a` in `FUN_004109d0` and at `0x410ae6` in `FUN_00410a80`. | not compared |
| `FUN_004107d0` | `qword_atomic_load_into` | Twenty bytes, no stack word. `PUSH EBX` and `PUSH ESI` save the two callee-saved registers, `MOV ESI,EDX` takes the address of the qword to read, `MOV EAX,EBX` and `MOV EDX,ECX` build the pair `CMPXCHG8B` compares, and `LOCK CMPXCHG8B qword ptr [ESI]` compares `EDX:EAX` with that qword: when they are equal it stores `ECX:EBX` over it, and when they differ it leaves the memory alone and loads it into `EDX:EAX`. The comparand and the replacement are the same pair here, so the qword at `[ESI]` keeps the value it holds on either path and `EDX:EAX` ends holding that value on either path. `MOV dword ptr [ECX],EAX` and `MOV dword ptr [ECX + 0x4],EDX` then write it over the destination, low half first, so `ECX` keeps the pointer it came in with. `POP ESI` and `POP EBX` put the two saved registers back, `EAX` and `EDX` are the only registers the call changes, and the bare `RET` leaves `ESP` 4 bytes above the entry `ESP`. `XrefsTo 0x4107d0` on 2026-12-09 lists two `UNCONDITIONAL_CALL`s, at `0x410a1c` in `FUN_004109d0` and at `0x410a9a` in `FUN_00410a80`. | not compared |

## `FUN_004107d0` (`qword_atomic_load_into`)

20 bytes, `53568bf28bc38bd1f00fc70e89018951045e5bc3` (`DumpBytes 0x4107d0
0x4107f0 16`), then twelve `cc` bytes up to `0x4107f0`:

```
004107d0  PUSH EBX                       ; 53
004107d1  PUSH ESI                       ; 56
004107d2  MOV ESI,EDX                    ; 8b f2
004107d4  MOV EAX,EBX                    ; 8b c3
004107d6  MOV EDX,ECX                    ; 8b d1
004107d8  LOCK CMPXCHG8B qword ptr [ESI] ; f0 0f c7 0e
004107dc  MOV dword ptr [ECX],EAX        ; 89 01
004107de  MOV dword ptr [ECX + 0x4],EDX  ; 89 51 04
004107e1  POP ESI                        ; 5e
004107e2  POP EBX                        ; 5b
004107e3  RET                            ; c3
```

In 32-bit protected mode `CMPXCHG8B` is `0F C7 /1` with no REX prefix, so the
`LOCK` form over `[ESI]` is four bytes.

### what the two callers do with it

`FUN_004109d0` plants `0x29a` and `0` in the qword at `[EBP - 0x18]`, zeroes the
qword at `[EBP - 0x10]` and `-1` in the qword at `[EBP - 0x8]`, calls
`FUN_004107b0` with `EDX = &[EBP - 0x18]` and `ECX = &[EBP - 0x10]`, then calls
`FUN_004107d0` with `EDX = &[EBP - 0x10]` and `ECX = &[EBP - 0x8]` and compares
the two halves of `[EBP - 0x8]` with `0x29a` and `0`.

`FUN_00410a80` — which [unnamed-frontier.md](unnamed-frontier.md) reads as the
`now` value `countdown_start` adds to — calls an import through
`[0x006cc260]`, keeps its `EAX` in `ESI`, then calls this load with
`EDX = 0x75e878` and `ECX = &[EBP - 0x8]`, and subtracts the upper half of the
slot it filled from that `EAX`, comparing the difference with `0x7530`.

### the sibling that stores

`FUN_004107b0` (`qword_atomic_store_from`, the row above) is the store of the
pair: it loads the qword at `[EDX]` into `EBX:ECX`, takes the qword at `[EDI]`
as the comparand and retries until the store lands, so the write into `[ECX]` is
atomic; the two halves it loads from `[EDX]` are two separate reads, so a source
that changes between them is stored as a mixed pair. Its oracle is `tools/emu/qword_atomic_store_from.py`,
which runs the same two cells and checks the destination, the source, the two
stack windows and the seven registers against the model.

The oracle is `tools/emu/qword_atomic_load_into.py`; it runs game.exe's own code
with a source cell and a destination slot of its own:

```
cd tools/emu
.venv/bin/python qword_atomic_load_into.py --exe "$D2_GAME_EXE" --count 300
.venv/bin/python qword_atomic_load_into.py --exe "$D2_GAME_EXE" --count 1 --mutation-check
```

It checks the executable hash, requires `EIP` at the return sentinel and the
`ESP` the bare `RET` leaves, and compares the two cells, the stack windows and
the registers with the model of the reading. Most cases leave `EBX` and the
source apart so the compare fails and the load path runs; the `match` cases set
`EBX` to the source's low half and the source's high half to the destination
address, which makes the compare succeed and takes the store path, and both must
end with the same qword over the destination and the source untouched. Watched
memory is the 0x20 bytes at each cell, the 16 bytes below the entry `ESP` (where
the two pushes leave `ESI` and `EBX`) and the 16 bytes at and above it (the
return word), `ESP`, `EIP` and the seven registers. `--mutation-check` prints one
`caught` line per defect it plants in the model — the destination
(`dest_low_zero`, `dest_high_zero`, `dest_halves_swapped`, `dest_keeps_seed`,
`dest_gets_comparand`), the source (`source_low_zero`, `source_replaced`), the
registers (`eax_is_incoming`, `edx_is_incoming`, `ecx_is_zero`, `esi_is_source`,
`ebx_clobbered`, `ebp_is_frame`), the stack (`below_written`, `above_written`,
`pushes_not_saved`) and the `ESP` (`esp_off_by_four`, `esp_off_by_eight`); the
run names the count.
