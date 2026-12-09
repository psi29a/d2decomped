# The bounded slot getter of a stride-8 buffer

`FUN_00555d00` (region 0x555d00..0x555d14, 21 bytes) takes the index in EAX, the buffer base in ECX and one dword on
the stack (`ret 4`). It answers with a pointer into that buffer when the signed index is at or under the count, and
with 0 when it is over:

| Address | Name | What it does | XrefsTo / callers | d2d |
|---|---|---|---|---|
| `0x555d00` | `counted_pair_slot` | EAX the index, ECX the base, one stack dword the count (`ret 4`). Signed compare: over the count gives 0; at or under it gives `base + index * 8`, computed by LEA so the product truncates to the low 32 bits. Writes no memory. XrefsTo found no reference and a scan of the initialized data sections for absolute dwords found no pointer (measured 2026-12-09) | none located; the neighbour `counted_pair_push` fills stride-8 buffers this way, which suggests the family but proves nothing with no caller |

## The disassembly

```asm
00555d00  push ebp
00555d01  mov  ebp,esp
00555d03  cmp  eax,[ebp+8]              ; the count on the stack, compared as signed values
00555d06  jle  0x555d0e
00555d08  xor  eax,eax                  ; over the count: no entry
00555d0a  pop  ebp
00555d0b  ret  0x4
00555d0e  lea  eax,[ecx+rax*8]          ; base + index * 8, low 32 bits
00555d11  pop  ebp
00555d12  ret  0x4
```

## What belongs to it

Nothing: no call reaches this code and no data pointer names it (both measured 2026-12-09, XrefsTo plus the dword
scan). The nearest traced neighbour is `FUN_00555cd0` (`counted_pair_push`, on this branch): it writes two dwords into
a stride-8 buffer at a counted index. That makes this getter's likely role reading the same kind of buffer, but with
no caller the contents of the entries are not established, so the doc records only the arithmetic and the bound, both
read from the instructions above.

## Oracle notes

- `tools/emu/counted_pair_slot.py` runs the function over a patterned buffer that is compared afterwards (this function
  writes no memory), with indices at the bound and one either side of it, both signs of large values against counts of
  zero and of half the range, so the signed compare shows: index `0x80000000` under count 3 is inside for this function
  and would be outside under an unsigned bound. ESP lands back on the caller's start (`ret 4` over the frame and its
  argument) and EBP holds the caller's value again. Five mutants cover an unbounded model, an unsigned bound, a bound
  one entry loose, a stride of 4 and a dropped base; the run catches them at the default count and at `--count 1`.

```sh
cd tools/emu
.venv/bin/python counted_pair_slot.py --exe /path/to/game.exe --mutation-check
```