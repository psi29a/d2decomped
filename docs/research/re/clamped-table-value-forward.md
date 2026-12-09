# Clamp a byte, take the table word it picks, forward two words and that value

`FUN_005706a0` (region 0x5706a0..0x5706ce, 48 bytes) takes a byte in AL and two dwords on the stack (`ret 8`). It
clamps the byte to 4, picks that index's word from a five-dword table, and calls `FUN_0057eb10` with the two stack
words in ECX and EDX and the picked value pushed.

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x5706a0` | `clamped_table_value_forward` | Byte in AL, two dwords on the stack (`ret 8`). Clamps AL to 4 (5 and up become 4; the re-check against `[0x7326b4]`, which holds 5, then cannot fail after that clamp), reads `DAT_0x6e1520[index]` ({1, 15, 20, 26, 32} in .rdata, read 2026-12-09) and calls `FUN_0057eb10(ECX = first word, EDX = second word, stack: that value)`. Writes no memory; the engine's answer is not read. XrefsTo found no reference and a scan of the initialized data sections for absolute dwords found none (measured 2026-12-09) | none located; nothing in d2d cites it either |

## The disassembly

```asm
005706a0  push ebp / mov ebp,esp
005706a3  cmp  al,5 / jc keep          ; a byte below 5 stays
005706a7  mov  al,4                    ; from there up it becomes 4
005706a9keep: movzx ecx,al
005706ac  cmp  ecx,[ds:0x7326b4] / jl ok   ; that word holds 5 in .data
005706b4  xor  al,al                   ; (with the clamp above it cannot fire)
005706b6ok: mov    ecx,[ebp+8]         ; the first stack word travels in ECX
005706b9      movzx  edx,al
005706bc      mov    eax,[edx*4 + ds:0x6e1520]   ; the table word this index picks
005706c3      mov    edx,[ebp+0xc]     ; the second stack word travels in EDX
005706c6      push   eax               ; and that value becomes FUN_0057eb10's third argument
005706c7      call   FUN_0057eb10
005706cc  pop ebp / ret 8
```

## What belongs to it

- `FUN_0057eb10` (cited in stats.md:85 and char-panel.md:339, gaps row "cited") is the engine this forwards to. Read
  from its decompile on 2026-12-09: it acts on a unit given by its second word whose type word at +0 is 0 or 1 while
  stat 0xc (level) stays under its third word; for the first type it compares stat 0xd (experience) against
  `FUN_00611800(class, third word)` and adds the shortfall through `FUN_0057e510`. So the picked table value plays the
  part of a level target in that code. Its monster-side branch was not traced further; nothing here claims more.
- The five words {1, 15, 20, 26, 32} sit in .rdata right before the `.\ITEMS\UnitMgr...` string starts (dumped 2026-
  12-09). Their names are not established anywhere found; the doc records the words as read.

## How it is reached

Nothing: XrefsTo lists no reference, and a scan of the initialized data sections for absolute dwords to this address
found none (both measured 2026-12-09). Its shape mirrors the tail of `d2d_unit_start_stats` (`FUN_005706d0`, stats.md
"Starting stats from a class record"), which clamps its stack byte the same way and picks from the same table inline;
this copy exists as a standalone with no caller in this binary, so who would have called it is unknown.

## d2d

No counterpart found: `unit_start_stats`-style code in d2decomped applies CharStats gains directly (rules), without an
intermediate clamped-table forwarder.

## Oracle notes

- `tools/emu/clamped_table_value_forward.py` hooks the engine (`__fastcall`, its third word on the stack) and records
  ECX, EDX and that word per call; cases put AL at each side of the clamp (0, 4, 5, 6, 0xF5, 0xFF) with first and
  second words whose low bytes differ from AL, plus a case where an index taken from ECX's byte would coincide. A
  watched block confirms this function writes no memory; ESP lands back on the caller's start after `ret 8`. Five
  mutants cover swapped engine words, a dropped second word, an index taken from the first stack word, a pushed zero
  instead of the table word, and a dropped engine call; the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python clamped_table_value_forward.py --exe /path/to/game.exe --mutation-check
```