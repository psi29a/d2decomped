# Residue decode `FUN_00522ae0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x522ae0..0x522ba7` with Ghidra headless (Disasm, 2026-12-18).
Three callees carry rows in names.tsv: `residue_chain_encode` `FUN_00522650`,
`scaled_word_sum_walk` `FUN_005225E0` and `nibble_round_mix` `FUN_00522980`; the
fourth, `FUN_005226d0`, is unnamed. frontier-ring.md documents the encode half
and names this function as its sole caller of it; length-keyed-entry-build.md
and slot-string-pair-check.md both route strings of length 0x1a through this
"residue decode", and src-guarded-forward.md describes guarded_forward
`FUN_0051df90` forwarding into it with two stack words. Callee cleanup counts
were re-measured the same date: residue_chain_encode returns plain (the call
site pushes nothing), scaled_word_sum_walk ret 0xc over its three words,
nibble_round_mix ret 4 over its one word, FUN_005226d0 takes EDX only. The name
below is the one the tracing agent chose; it follows the docs' "residue decode"
for this pair.

```sh
cd tools/emu
.venv/bin/python residue_decode.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00522ae0` | `residue_decode` | ECX a source pointer (null takes the early-out path), EDX an output word, stack (a packed-word output pointer, a 10-byte struct; `ret 0x8`). Canaried frame; the chain helper writes a 52-byte window, 52 walk calls consume it top-down into an accumulator at EBP-0x48 with the constant scales ECX=4/EDX=5, then nibble_round_mix runs once over the four dwords and FUN_005226d0 takes the accumulator in EDX. Stores: *EDX gets v>>10 (v the first dword), a packed word ((v & 0x3ff) << 16) \| (second dword >> 16) into the first stack pointer, and the struct takes acc2's low word at +0, acc3 at +2, acc4 at +6; EAX answers acc3 | not compared: d2d decodes these strings inside its save-game loader |

## The disassembly

```text
00522ae0 PUSH EBP frame; SUB 0x50           ; canary at [EBP-4] from [0x749de0], checked via FUN_00681a48
00522af0 TEST ECX,ECX / JZ epilogue         ; null source -> answer the raw first stack word in EAX
00522b05 TEST EBX,EBX (EBX = second stack word) / JZ epilogue   ; zero struct takes the same path
00522b0f LEA EDX,[EBP-0x38] / CALL 0x522650 ; residue_chain_encode on ECX, writes a 52-byte window
00522b19 MOV ESI,0x34 loop                  ; 52 passes: byte at EBP-0x39+ESI, top down to bottom
00522b37 PUSH byte / LEA EDX,[EBP-0x48] / PUSH &acc / PUSH &acc / ECX=4 / EDX=5 / CALL 0x5225e0
00522b53 LEA ECX,[EBP-0x48] / PUSH / CALL 0x522980   ; nibble_round_mix once over the four dwords
00522b5c LEA EDX,[EBP-0x48] / CALL 0x5226d0          ; unnamed, takes the accumulator address
00522b64 MOV EAX,[acc] / SHR 0xa -> [EDX_in]         ; *out1 = v >> 10
00522b71 acc2: ((v & 0x3ff) << 16) | (acc2 >> 16) -> first stack pointer   ; the packed word
00522b88 MOV word [struct],CX / [struct+2] = acc3 / [struct+6] = acc4      ; struct stores
00522ba7 RET 0x8                     ; EAX leaves holding acc3 from the body path
```

## What it does

The function turns a source region into one decoded value and three side
outputs, in the shape the length-0x1a string entries need. The chain helper
first converts the source into a 52-byte window inside the frame. The loop then
calls scaled_word_sum_walk 52 times from the top down with ECX=4 (dword count),
EDX=5 (scale), the accumulator pointer twice on the stack and the current byte
as the initial carry. The helper multiplies each of the four accumulator dwords
by 5 in turn, adds the incoming carry, stores the low dword into the second
pointer's array and passes the high dword as the next carry, returning the
final high word in EAX; the oracle replaces this helper with a stand-in, so
its arithmetic is not validated by the comparison. nibble_round_mix runs one pass over the four, and the
unnamed helper takes the accumulator block. The outputs are pure arithmetic on
those dwords: a shifted value into EDX's target, a packed 32-bit word into the
first stack pointer, and three struct stores; the answer is the third dword.
Either guard — a null source or a zero struct argument — skips the whole body
and answers the first stack word itself, having stored nothing.

## Oracle

`tools/emu/residue_decode.py` replaces the four callees and records their words
plus the register inputs; the chain stand-in writes a scripted window so the
walk order is observable byte by byte, the walk stand-in multiplies each byte
by the scale it receives, the mix stand-in XORs the dwords with a scripted mask
so the stored outputs test the shift-and-pack arithmetic, and the FUN_005226d0
stand-in echoes the accumulator word into its third slot, which is how the
answer stays data-dependent. Six fixed cases cover a rising-pattern happy path,
a null source, a zero struct (both answering the raw first stack word with the
outputs untouched), a zero window that leaves only the mask in the packing,
high bytes and a repeating window; random cases re-roll the window and which
argument is null. Nine planted defects — `chain_missing`, `walk_count_off`,
`byte_order_forward`, `early_outs_ignored`, `packed_word_swapped`,
`out1_shift_wrong`, `struct_offsets_drifted`, `mask_xor_dropped` and
`answer_is_acc1` — each diverge on a fixed case (the self-check proves it) and
are caught at the default count and at `--count 1`.

The early-out paths were confirmed by running them: with ECX zero the function
stores nothing and EAX still leaves holding the first stack word, loaded before
the guard test.