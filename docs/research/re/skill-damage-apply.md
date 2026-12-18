# Skill damage apply `FUN_005c7c20`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x5c7c20..0x5c7d1b` with Ghidra headless (Disasm, 2026-12-18).
Two callees already carry rows in names.tsv: `damage_len_by_etype` `FUN_0056c840`
and `skill_calc_at` `FUN_00646ca0`; the hit-record shape matches what
skill-functions.md documents for its srvdo rows (a 0x70-byte record from the
physical roll, word `+4` bits, dword `+0` ORed with Skills `+0x130`, `+0x60`
from `+0x134`). `XrefsTo 0x5c7c20` found one caller (measured 2026-12-18):
FUN_005c8ad0 at `0x5c8ba1`, which resolves a skill row through
`[[0x744304]+0xb98] + id * 0x23c` after a bound check, takes the target from
`FUN_00553540`, and passes four stack words. Callee cleanup counts were re-measured
the same date at their gap sizes: the physical roll ret 0x18, skill_calc_at
ret 0x10, FUN_0056e0c0 and damage_len_by_etype ret 8, the take-blast ret 0xc,
FUN_0057d4f0 ret 8, and the CRT zero-fill `FUN_00681ef0` returns plain with its
three words cleaned by an ADD ESP at the call site. The name below is the one the
tracing agent chose.

```sh
cd tools/emu
.venv/bin/python skill_damage_apply.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_005c7c20` | `skill_damage_apply` | EAX a skill id, ECX the row block, ESI a unit that travels as EDX; stack (first pointer, target, length, fourth word; `ret 0x10`). Zero-fills a 0x70-byte record; a signed length under 10 becomes 10 on the stack. The physical roll FUN_0056e680 leaves a flags word at +4 whose bit 0 is the hit. On a hit: `+0` OR= row[+0x130], row[+0x134] copies to `+0x60` when non-zero, skill_calc_at on row[+0x138] stores its answer at `+0xc`, then FUN_0056e0c0 runs. Then damage_len_by_etype on the clamped length, the take-blast FUN_0057dbf0(target, &record, 0x80) with the first pointer in ECX and the unit in EDX, and FUN_0057d4f0(target, 0) with the first pointer still in ECX and the unit in EDX; EAX leaves with the last answer. Caller FUN_005c8ad0 (skill-functions.md) | not compared: d2d folds this into its strike path (skill-functions.md srvdo rows) |

## The disassembly

```text
005c7c20 PUSH EBP frame; SUB 0x70; PUSH EBX / PUSH EDI   ; the record is [EBP-0x70]
005c7c28 MOV EDI,EAX          ; the skill id, the id each call below pushes
005c7c32 MOV EBX,ECX          ; the row block pointer
005c7c2f CMP [EBP+0x10],10 / JGE +3 -> the length word clamps up to 10 signed
005c7c39 PUSH 0x70 / LEA EAX,[rec] / PUSH 0 / PUSH EAX / CALL 0x681ef0   ; zero-fill; ADD ESP,0xc at 0x5c7c4c
005c7c4f PUSH 0 / PUSH &rec / PUSH [EBP+0x14] / PUSH EDI / PUSH EBX / PUSH [EBP+0xc]
005c7c55 MOV ECX,[EBP+0x8] / MOV EDX,ESI / CALL 0x56e680   ; physical roll; ret 0x18; flags land at rec+4
005c7c63 TEST byte [rec+4],1 / JZ 0x5ca3                  ; bit 0 is the hit
005c7c69 MOV ECX,[EBX+0x130] / OR [rec+0],ECX            ; the row's +0x130 field joins the flags
005c7c6f MOV EAX,[EBX+0x134] / TEST -> JZ skip            ; a zero +0x134 copies nothing
005c7c7c MOV [rec+0x60],EAX                               ; otherwise the field lands at +0x60
005c7c88 PUSH [EBP+0x14] / PUSH EDI / PUSH EAX(=row[+0x138]) / PUSH ESI / CALL 0x646ca0   ; skill_calc_at; ret 0x10
005c7c9b MOV [rec+0xc],EAX      ; the calc answer at +0xc, before the next call runs
005c7c94 PUSH [EBP+0x14] / PUSH EDI / LEA EDX,[rec] / MOV ECX,ESI / CALL 0x56e0c0          ; ret 8; answer dropped
005c7ca3 MOV EDX,[EBP+0x10] / PUSH EDI / PUSH EDX / LEA EDX,[rec] / MOV ECX,ESI / CALL 0x56c840   ; damage_len_by_etype(clamped, id); ret 8
005c7cb2 MOV EDI,[EBP+0xc] / MOV EBX,[EBP+0x8]            ; EDI the target, EBX the first pointer
005c7cb8 PUSH 0x80 / PUSH &rec / PUSH EDI / CALL 0x57dbf0   ; ECX=EBX, EDX=ESI, take-blast(target, &record, 0x80); ret 0xc
005c7ccb PUSH 0 / PUSH EDI / CALL 0x57d4f0                ; ECX=EBX, EDX=ESI, notify(target, 0); ret 8; its answer stays in EAX
005c7cd7 POP EDI / POP EBX / MOV ESP,EBP / POP EBP / RET 0x10
```

## What it does

One skill hit against one target, assembled from the row block the caller already
resolved. The length word is floored at 10 before any callee reads it back off the
stack (a signed comparison, so negatives clamp too). Whether the physical roll
reports a hit decides only the middle block: the row's `+0x130` field ORs into the
record's flag dword, its `+0x134` field becomes the record's `+0x60` word when
non-zero, and the skill's calc at `+0x138` runs with its answer stored at `+0xc`.
Both tails are unconditional: the length goes to damage_len_by_etype, then the
take-blast applies the whole record to the target with flag 0x80 (first pointer
in ECX, unit in EDX), then FUN_0057d4f0 gets a second look at the target with
zero (first pointer in ECX, unit in EDX). The function writes nothing
else; after the return EAX belongs to the last callee, and the record itself dies
with the frame.

## Oracle

`tools/emu/skill_damage_apply.py` replaces each callee: the zero-fill clears what
it is asked to, the roll stand-in writes a scripted flags word over record `+4` —
which is how the hit branch runs inside the emulator;
skill_calc_at answers a scripted value the model then expects at
`+0xc`, and the rest record their arguments together with the register inputs each
call site leaves behind (ECX/EDX). The model predicts the event list, the 28
record words after the call and EAX before anything runs, then compares them.

Six fixed cases cover a plain non-hit tail, a hit with three distinct row
fields, a hit whose `+0x134` field is zero, lengths of 3 and -7 clamped up to 10,
and a flags word carrying bit 1 alone; random cases re-roll the same inputs. Nine
planted defects are checked — `clamp_never_applied`, `hit_test_bit_wrong`,
`or_skipped_on_hit`, `sixty_from_wrong_field`, `calc_result_dropped`,
`len_arg_order_swapped`, `blast_flag_zeroed`, `notify_goes_first` and
`unit_register_lost` — each diverging on a fixed case (the self-check proves it)
and caught at the default count and at `--count 1`.