# The table entry build `FUN_005243e0`

Read from the disassembly of game.exe 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), traced
2026-12-13. `frontier-ring.md` places `FUN_005242f0` as `inverse_mod_65537`
and `FUN_00524360` as `copy_and_expand_words`; `unnamed-frontier.md` places
`FUN_00524540` as `record_882878_fold`, `FUN_00524740` as
`table_882878_clear` and `FUN_00524760` as `table_882878_forward`. This is the
function that sits between the expansion and the fold.

The oracle is `tools/emu/record_882878_build.py`; it runs game.exe's own code
and calls `FUN_005242f0` for each word the entry inverts, so the model predicts
the 52 words from the 52 inputs and the permutation:

```sh
cd tools/emu && .venv/bin/python record_882878_build.py --exe /path/to/game.exe --mutation-check
```

## The reading

`0x5243e0..0x52453c`, thiscall with no stack argument and a plain `ret`: `ECX`
points at a 52-word record it reads and `EDX` receives a 52-word entry, the
0x68 bytes one slot of the table at `DAT_0x882878` holds.

```text
005243e6  EAX = DAT_00749de0 ^ EBP                      ; the stack cookie
005243f2  ESI = ECX                                     ; the record
005243f4  EAX = record[0] ; ESI += 2
005243fa  EBX = record[2] ; EDI = record[1] ; ESI += 2
00524405  ECX = record[3] ; ESI += 2
0052440c  [EBP-0x78] = EDX                              ; the entry pointer
0052440f  [EBP-0x70] = EAX                              ; record[0], held for the call
00524412  EDI = -record[1] ; EBX = -record[2]
00524416  EAX = FUN_005242f0(ECX = record[3])
0052441e  [EBP-0xa] = EDI ; [EBP-0x6] = EAX ; [EBP-0x8] = EBX
00524430  EAX = FUN_005242f0(ECX = [EBP-0x70])          ; record[0]
00524435  [EBP-0xc] = EAX
00524439  [EBP-0x70] = 7                                ; seven rounds
00524440  round: EAX = record[ESI] ; CX = record[ESI+2] ; EDX = record[ESI+4]
          EBX = record[ESI+6] ; EAX = -record[ESI+8] ; EBX = -record[ESI+6+1]
00524455  EDI walks down by two before each store       ; the entry fills downward
0052447f  EAX = FUN_005242f0(ECX = record[ESI+9])
005244a0  EAX = FUN_005242f0(ECX = record[ESI+6])
005244a5  [EBP-0x70] -= 1 ; JNZ 0x524440
005244ae  tail: the last four words of the record, six stores
005244e1  EAX = FUN_005242f0(ECX = record[51])
005244fe  EAX = FUN_005242f0(ECX = record[48])
00524507  EAX = EBP-0x6c ; ECX = 0x34                   ; 52 words
00524510  copy: [EDX] = [EAX] ; [EAX] = 0 ; EAX += 2 ; EDX += 2 ; JNZ
00524534  CALL FUN_00681a48                             ; __security_check_cookie
0052453c  RET
```

The entry fills from its top slot downward. The four head words of the record
land at the top: word 0 inverted, words 1 and 2 negated, word 3 inverted, so
they occupy slots 48 to 51 read upward. Seven rounds then take the record from
word 4, six words a round, and each round writes slots 42 down to 6 in this
order read upward: the inverse of the round's third word, the negation of its
fifth, the negation of its fourth, the inverse of its sixth, then its first and
second words as they stand. Round 0 therefore reads words 4 to 9 and fills
slots 42 to 47, and round 6 reads words 40 to 45 and fills slots 6 to 11. The
bottom six slots come from the tail: the inverse of word 48, the negation of
word 49, the negation of word 50, the inverse of word 51, then words 46 and 47
as they stand.

The inverse is `FUN_005242f0`, called at six sites (`0x524416`, `0x524430`,
`0x52447f`, `0x5244a0`, `0x5244e1`, `0x5244fe`), and the negation is a 16-bit
`NEG`. The scratch the stores build sits at `[EBP-0x6c..EBP-0x6]`, and the last
loop copies its 52 words up to `EDX` while zeroing the scratch behind it, so
the record the caller passed in stays as it was and the entry is what lands at
`DAT_0x882878 + index * 0x68`.

## What belongs to it

The caller is `FUN_00524780`, the one call `XrefsTo 0x5243e0` lists (measured
2026-12-13, at `0x5247eb`). It takes an index in `ECX`, a selector in `EDX` and
a pointer to four dwords on the stack, copies those dwords into a local block,
and then branches on the selector. With the selector zero it runs
`FUN_00524360` (`copy_and_expand_words`) over the block into a local scratch and
hands that scratch to `FUN_005243e0`; with the selector nonzero it runs
`FUN_00524360` straight onto the table entry, so the entry is the raw expansion
and this function does not run. The scratch is therefore the 52 words
`copy_and_expand_words` writes, and the two functions are a pair: one spreads
eight words over 52 slots, the other permutes those slots and applies the
inverse and the negation.

The entry is what `FUN_00524540` (`record_882878_fold`) reads, through
`FUN_00524760` (`table_882878_forward`), and `FUN_00524740`
(`table_882878_clear`) clears 0x138 bytes of the table, which is three slots of
the 0x68 stride this function writes.

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005243e0` | `record_882878_build` | Thiscall, no stack argument, plain `ret`. `ECX` points at a 52-word record and `EDX` receives a 52-word entry, the 0x68 bytes one slot of the table at `DAT_0x882878` holds. The entry fills from its top slot downward: the record's first four words land at the top with the first inverted, the second and third negated and the fourth inverted; seven rounds of six words read the record from word 4 and write the inverse of the round's third word, the negation of its fifth, the negation of its fourth, the inverse of its sixth and then its first and second words as they stand, round 0 filling slots 42 to 47 down to round 6 filling slots 6 to 11; the bottom six slots take the inverse of word 48, the negation of word 49, the negation of word 50, the inverse of word 51 and then words 46 and 47 as they stand. The inverse is `FUN_005242f0` at six call sites and the negation is a 16-bit `NEG`. A final loop copies the 52 scratch words up to `EDX` and zeroes the scratch, so the record passed in stays as it was. Sole caller `FUN_00524780` at `0x5247eb` (XrefsTo, measured 2026-12-13), which runs `FUN_00524360` over a block of four dwords into a scratch first when its selector is zero. Run: `cd tools/emu && .venv/bin/python record_882878_build.py --exe /path/to/game.exe --mutation-check` | not compared |