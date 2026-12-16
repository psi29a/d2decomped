# name_list_row_pick — FUN_005c19a0 (game.exe 1.14d)

`FUN_005c19a0` (270 bytes, `RET 4` at 0x5c19d8 and 0x5c1a9d) takes the item
on the stack and a selector in ECX and picks one row of the name table the
getter `FUN_00634250` hands out (the table at `0x96caa0`, rows 0x48 bytes,
as drops.md reads it), returning that row's index in the table plus 1:

```asm
005c19a0  PUSH EBP / MOV EBP,ESP / EAX = 0x1008 / CALL FUN_006831b0
          ; stack reservation with page probing: ESP ends 0x1008 lower
005c19ad  PUSH EBX / PUSH ESI / EBX = ECX (the selector)
005c19b1  ESI = FUN_00634250 ()      ; [T] row count, [T+4] table base,
                                     ; [T+8] section a, [T+0xc] section b
          selector 0: cur = [T+8], else cur = [T+0xc]; cur null: return 0
          count1 = (cur - base) / 72      ; magic 0x38e38e39, toward zero
          selector 0: count2 = ([T+0xc] - [T+8]) / 72, else
          count2 = (72*[T] - cur + base) / 72 ; count2 <= 0: return 0
          scan: walk = cur, i = 0; while i < count2: when
          FUN_0065e710 (item, walk) is non-zero and fewer than 511 rows
          (0x1ff) are kept, keep (i + count1, walk); walk += 0x48, i += 1
          kept none: return 0
          FUN_00627d90 (item): the record word [item] == 4 and non-null:
          [item+0x14] + 4, else 0
          FUN_00472280 (kept, ECX that pointer, EDX 0): the LCG qword:
          st = lo*0x6ac690c5 + hi, stored back; the index is the low 32
          bits of st modulo kept (DIV runs with EDX zeroed; a power-of-two
          kept count takes a mask branch, the same result). The first of
          the two pushed arguments stays on the stack and the callee's
          RET 4 pops the second, so kept is the count
          index >= kept (unreachable): return 0; else the kept index + 1
```

Callers keep only AX (`MOVZX`), so the failure paths, which zero the low
word of EAX, leave the high word as whatever the last call left; the index
plus 1 is what drops.md calls "the row's index in the whole table + 1, so a
prefix's id counts on past the 155 suffixes". The selector pairs with
`name_list_pick_by_quality` (`FUN_005c1bc0`, which picks between this and
`FUN_005c1ab0` by the item's quality word) and the rare roll
(`FUN_005c1bf0` / `FUN_005c1e80` call it with ECX 1 then 0 over the two
sections, `item_rare_roll` likewise). A kept count above 511 is cut at 511
(`CMP EDI, 0x1ff`). Verified against a model 2026-12-16.

## Oracle

`tools/emu/name_list_row_pick.py` runs game.exe's own code. Three callees
are hooked: the stack reservation (its stub stack adjustment set to
-0x1008/4 words, so ESP ends where the real trampoline leaves it, and the
size argument must be 0x1008), the table getter (answers the case's table
fixture) and the row filter (answers per row offset from the case's allow
map, so no row memory is read). `FUN_00627d90` and `FUN_00472280` run for
real against the fixtures: the item block carries the word 4 at +0 and the
seed pointer at +0x14, the seed block the LCG qword. A case with kept rows
and an item word other than 4 would fault on a null read inside
`FUN_00472280`, so those cases keep the filter rejecting each row. The
observables are the return value masked to AX, the seed qword after the run
and the filter call count. Thirteen fixed cases take the prefix-range pick,
the suffix-range pick, a null section a and b, an empty and a reversed
range, no row passing, the 511 cap, a non-4 record word with no row passing,
a single row, unaligned section offsets (the division rounds toward zero), a
multi-row pick and a large selector value; each of the twenty planted
mutants is caught by a fixed case, so `--count 1` covers the set.

Trace date: 2026-12-16.