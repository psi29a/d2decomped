# SOURCE: the character fold — game.exe 1.14d

One row of `build/gaps/functions.tsv` read from the local disassembly of game.exe
1.14d (SHA-256 `631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`):
`Disasm` over the function's own range and `DumpBytes 0x51dcd0 0x51dd10 0x10
/tmp/char-upper-bit-fold.txt` for its bytes (`grep -nE '^0051dc'
build/gaps/functions.tsv` lists the row). The
entry folds one ASCII character with the CRT helper `FUN_00685385` and then mixes
either three bits taken out of a dword or one bit of its stack word into it,
depending on where the folded character lands. The oracle is
[tools/emu/char_upper_bit_fold.py](../../../tools/emu/char_upper_bit_fold.py).
The **d2d** column is as in [game-frontier.md](game-frontier.md).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0051dcd0` | `char_upper_bit_fold` | One stack word, cleaned by the entry (`ret 4`). The character arrives in `ESI` and the bit source in `EDI`, both in registers. `MOVSX EAX,byte ptr [ESI]` sign-extends the byte and `PUSH EAX` hands it to `FUN_00685385`, the CRT ASCII case fold: `CMP dword ptr [0x0096dfe4],0x0` gates it, the flag reads zero in the emulator, and `LEA ECX,[EAX + -0x61]` / `CMP ECX,0x19` / `JA` leaves anything outside `'a'..'z'` alone while `ADD EAX,-0x20` upper-cases a lower case letter. `MOV BL,byte ptr [EBP + 0x8]` picks up the argument's low byte while the callee runs. `CMP AL,0x37` splits on the folded character read as a signed byte: at or below `'7'` the low three bits of `[EDI]` are `AND`ed with `0x7`, `XOR`ed with `AL` and written over the character, and `SHR dword ptr [EDI],0x3` spends them; above `'7'` a second compare against `'A'` decides — at or above it the folded character stands, below it `(argument & 1) ^ AL` is written instead. `MOV byte ptr [ESI],AL` at `0x51dce5` stores the fold before either branch, so it is the only write on the keep path. `XrefsTo 0x51dcd0` on 2026-12-10 lists no reference. | not compared |

## `FUN_0051dcd0` (`char_upper_bit_fold`)

58 bytes, `558bec0fbe06538a5d0850e8a576160083c4043c3788067f118a0f80e10732c8880ec12f035b5dc20400 3c417d0780e30132d8881e5b5dc20400`
(`DumpBytes 0x51dcd0 0x51dd10 0x10 /tmp/char-upper-bit-fold.txt`):

```
0051dcd0  PUSH EBP                        ; 55
0051dcd1  MOV EBP,ESP                     ; 8b ec        the frame pointer
0051dcd3  MOVSX EAX,byte ptr [ESI]        ; 0f be 06    the character
0051dcd6  PUSH EBX                        ; 53
0051dcd7  MOV BL,byte ptr [EBP + 0x8]     ; 8a 5d 08    the argument's low byte
0051dcda  PUSH EAX                        ; 50
0051dcdb  CALL 0x00685385                 ; e8 a5 76 16 00
0051dce0  ADD ESP,0x4                     ; 83 c4 04    cdecl, the caller cleans
0051dce3  CMP AL,0x37                     ; 3c 37
0051dce5  MOV byte ptr [ESI],AL           ; 88 06       the fold, stored either way
0051dce7  JG 0x0051dcfa                   ; 7f 11       signed, above '7'
0051dce9  MOV CL,byte ptr [EDI]           ; 8a 0f
0051dceb  AND CL,0x7                      ; 80 e1 07
0051dcee  XOR CL,AL                       ; 32 c8
0051dcf0  MOV byte ptr [ESI],CL           ; 88 0e
0051dcf2  SHR dword ptr [EDI],0x3         ; c1 2f 03    the source gives up three bits
0051dcf5  POP EBX                         ; 5b
0051dcf6  POP EBP                         ; 5d
0051dcf7  RET 0x4                         ; c2 04 00
0051dcfa  CMP AL,0x41                     ; 3c 41
0051dcfc  JGE 0x0051dd05                  ; 7d 07       signed, at or above 'A'
0051dcfe  AND BL,0x1                      ; 80 e3 01
0051dd01  XOR BL,AL                       ; 32 d8
0051dd03  MOV byte ptr [ESI],BL           ; 88 1e
0051dd05  POP EBX                         ; 5b
0051dd06  POP EBP                         ; 5d
0051dd07  RET 0x4                         ; c2 04 00
```

The signed compare against `0x37` is what puts the high bytes on the bit-source
path: `AL = 0x80` reads as `-128`, which is below `0x37`, so a byte with its high
bit set spends three bits of the source rather than keeping itself. The fold runs
first, which is why the letters end up on the keep path — `'a'..'z'` become
`'A'..'Z'` and then read at or above `0x41`. The bytes `0x38..0x40` are the only
ones that mix in the argument's low bit: above `'7'` and below `'A'`.

`ECX` is scratch here. The callee's `LEA ECX,[EAX + -0x61]` writes it, the bit
path's `MOV CL,byte ptr [EDI]` and the `AND`/`XOR` pair write its low byte, and
the entry restores `EBX` and `EBP` only, so the oracle claims `EAX`, `EBX`,
`EDX`, `ESI`, `EDI` and `EBP` and leaves `ECX` out.

`tools/emu/char_upper_bit_fold.py` runs the real callee un-hooked and claims the
sign-extended input through the word `PUSH EAX` leaves at `ENTRY_ESP - 0xc` (for
`'k'` that word still holds `'k'`) and the fold result through `EAX` (for `'k'`
that is `'K'`), so the case fold is covered by the run rather than restated. Run
`cd tools/emu && .venv/bin/python char_upper_bit_fold.py --exe /path/to/game.exe
--mutation-check` and it prints the case and mutation totals; `--mutation-check`
plants one defect at a time and requires each to be caught.