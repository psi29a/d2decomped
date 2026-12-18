# Async data release `FUN_0040ab00`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x40ab00..0x40abd2` with Ghidra headless (Disasm, 2026-12-18).
The record it tears down is the one d2d_async_data_create (`FUN_0040a620`)
builds in names.tsv: a 0x54-byte block tagged `Asy` at +0x48, with the buffer
pointer at +0x3c after completion. frontier-ring.md describes its caller
`spritecache_async_cancel` (`FUN_005ff3a0`) calling "FUN_0040ab00 and clear
+0xb0"; `XrefsTo 0x40ab00` measured on the same date found three callers —
`d2d_spritecache_async_cancel`, `FUN_004823e0` and `FUN_0060a9d0`. The exit
helper `FUN_00681e09` was hooked at nstack 1 as align_64_plus_8.py measured; the
other callees' stack cleanups come from their own tails, re-read then too:
`FUN_0041a930` rets over one word, `FUN_0040b480` over three (and returns 1),
`FUN_0040a7f0`, `FUN_0040a4c0` and `FUN_00408a60` ret bare. The name below
follows the async_data_* family in names.tsv; the tracing agent chose it.

```sh
cd tools/emu
.venv/bin/python async_data_release.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0040ab00` | `async_data_release` | Fastcall on the record ECX, no stack argument, plain RET after POP ESI. Null record: diagnostic trio (line 0x290) then keeps going; a failed magic gate at +0x48 (& 0xfffffff0 ≠ 0x41737960) runs it with line 0x291 and re-enters through the gate after exit(-1). Bit 3 of +0x48 unlinks the record from the list headed by DAT_0075af90 via each node's +0x50. async_data_done nonzero skips the close block; zero closes the sfile at +0x3c, waits (timeout -1) on [[+0x38]] and finishes the record. Bit 1 releases the pending block: with [+0x3c] zero it runs the trio with line 0x2c3; otherwise FUN_0040b480 takes the pool from [+0x4] in ECX and the node from [+0x3c] in EDX at line 0x2c6; then +0x48 keeps its low four flag bits (`& 0xf`) and +0x3c is zeroed; finally the same helper takes [+0x4] in ECX and the record in EDX at line 0x2cd. Callers above | not compared: d2d reads asynchronously without this record type |

## The disassembly

```text
0040ab00 PUSH ESI; MOV ESI,ECX; TEST/JNZ        ; null record -> the trio at 40ab07
0040ab07 PUSH 0x290 / CALL 0x408090             ; assert_caller_address hands back its site
0040ab11 PUSH EAX / PUSH 0x6cc837 / CALL 0x408a60; ADD ESP,0xc; PUSH -1; CALL exit
0040ab26 ECX=[ESI+0x48]; AND 0xfffffff0         ; the magic gate
0040ab2e CMP 0x41737960 / JZ past               ; failure -> PUSH 0x291, JMP 40ab0c (same trio)
0040ab3d TEST AL,8 / JZ                         ; bit 3: unlink from DAT_0075af90's list
0040ab41 walk: ECX=[EAX]; ==record -> [EAX]=[record+0x50]; else EAX=&[ECX+0x50], repeat
0040ab5a CALL 0x40a7f0 (async_data_done)        ; nonzero result skips the close block
0040ab65 PUSH [+0x3c] / CALL 0x41a930           ; sfile_close_checked
0040ab6e EDX=[[+0x38]]; PUSH -1; PUSH EDX; CALL [0x6cc230]; CALL 0x40a4c0
0040ab83 TEST byte[+0x48],2 / JZ                ; the pending block
0040ab89 EDX=[+0x3c]; TEST EDX,EDX / JNZ 40ab9a ; zero handle -> PUSH 0x2c3, JMP 40ab0c
0040ab9a ECX=[+0x4]; PUSH 0, line 0x2c6; CALL 0x40b480 (node EDX=[+0x3c])
0040abae AND [+0x48],0xf; MOV [+0x3c],0        ; the low four flag bits are kept
0040abb9 ECX=[+0x4]; EDX=ESI; CALL 0x40b480 (line 0x2cd) ; final record release
0040abd0 POP ESI; RET
```

## What it does

This retires one asynchronous-data record. It validates the `Asy` tag — with a
diagnostic-and-continue that nulls and bad tags share — drops the record from
the global list of records still in flight when its bit 3 asks, waits for the
request through async_data_done and, when that reports the read still pending,
closes the sfile, releases the event handle and finishes the record. A record holding a
pending buffer releases it through the debug helper with the pool from +0x4 in
ECX and the node from +0x3c in EDX (or reports the missing buffer with line
0x2c3), masks +0x48 with 0xf so its low four flag bits survive, and hands the
record back through the same debug release helper (pool +0x4 in ECX, record in
EDX, line 0x2cd).

## Oracle

`tools/emu/async_data_release.py` hooks the diagnostic trio, both async_data
helpers, sfile_close_checked, the release helper and the WaitForSingleObject
import slot, and checks the branch structure through the recorded calls plus the
final words at +0x48, +0x3c, the list head and each node link. Seven fixed cases
cover a null record resuming through a patched gate, a bad-magic record whose
exit patch turns bit 3 on for a mid-list unlink, an unlink at the list head with
the close block skipped, a done-zero that closes and finishes, a pending release
that clears its flags, a zero-handle pending block whose trio re-enters the gate
and calls async_data_done a second time, and a minimal final-release-only
record; random cases re-roll the flag bits, the handle, the list position and
the done answers. Eleven planted defects — `null_trio_line`,
`magic_gate_always_ok`, `bad_magic_line`, `unlink_wrong_slot`,
`done_inverted`, `finish_dropped`, `wfsowait_timeout`, `pending_mask_bit4`,
`pending_zero_inverted`, `pending_no_clear` and `final_line_wrong` — each
diverge on a fixed case (the self-check proves it) and are caught at the default
count and at `--count 1`.

The exit helper's word count needed care: with its argument left in place the
function's tail would pop it into ESI, so the hook consumes one stack word, as
align_64_plus_8.py established for the same callee. The list-unlink loop has no
termination check of its own; the oracle lays the record into a short fake list
and verifies the post-state words instead of trusting events.