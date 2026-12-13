# The argument's sign picks one of two registered callbacks `FUN_004693b0`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the Ghidra disassembly
of `0x4693b0..0x469413` on 2026-12-13. `XrefsTo 0x4693b0` listed one call site, `0x44c441` inside
`FUN_0044c400` (`cursor_step_by_record_delta`, measured 2026-12-13).

```sh
cd tools/emu
.venv/bin/python callback_for_sign.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004693b0` | `callback_for_sign` | One signed value in ECX, no stack argument, plain `ret`. A positive value takes `DAT_007a7404`, a negative one takes `DAT_007a7408`, zero reaches neither. A null slot returns; a slot that fails `IsBadCodePtr` reports the internal error with line `0x383` (positive side) or `0x38b` (negative side) and then `FUN_00681e09(-1)`; otherwise the function tail-jumps into the slot. XrefsTo: 1 site (measured 2026-12-13) | not compared |

## The disassembly

```text
4693b0 TEST ECX,ECX / JLE 4693ed        ; the sign test, signed
4693b4 MOV EAX,[0x7a7404] / TEST EAX,EAX / JZ 469410
4693bd PUSH EAX / CALL dword ptr [0x6cc34c]   ; IsBadCodePtr, stdcall
4693c4 TEST EAX,EAX / JZ 4693e7         ; a good pointer skips the report
4693c8 PUSH 0x383
4693cd CALL 0x408090                    ; assert_caller_address
4693d2 PUSH EAX / PUSH 0x6cc837 / CALL 0x408a60
4693dd ADD ESP,0xc                      ; the caller pops the three words
4693e0 PUSH -1 / CALL 0x681e09          ; crt_exit
4693e7 JMP dword ptr [0x7a7404]         ; the tail jump
4693ed JGE 469410                       ; ecx == 0 reaches the ret
4693ef MOV EAX,[0x7a7408] / ... / PUSH 0x38b / JMP 4693cd
46940a JMP dword ptr [0x7a7408]
469410 RET
```

The negative arm pushes `0x38b` and jumps back into the positive arm's report at `0x4693cd`, so the
two sides share the reporter, the tag `&DAT_0x6cc837` and the exit; only the line and the slot differ.

## Where the two slots come from

`FUN_004694a0` zeroes `DAT_007a7404` and `DAT_007a7408` among nine other dwords when it resets the
key-control state, and `d2d_keyconfig_assign` (`0x469c20`) writes `DAT_007a7408`. The neighbours
`DAT_007a7410` and `DAT_007a7414` are the press slots the sibling dispatchers read — see
[press-callback-dispatch.md](press-callback-dispatch.md) and
[release-callback-dispatch.md](release-callback-dispatch.md) — so this pair sits in the same block of
control-handler slots that [controls.md](controls.md) describes.

The one caller in the image hands it a cursor value: `cursor_step_by_record_delta` adds the record's
signed delta word to `DAT_007a06f8` and, once that value reaches `0x78`, divides it by six and calls
here with the quotient, then zeroes `DAT_007a06f8`
([cursor-step-by-record-delta.md](cursor-step-by-record-delta.md)). So the positive and negative arms
are the two directions of that rescaled cursor.

## Oracle

`tools/emu/callback_for_sign.py` puts a stand-in at each slot and lets the real code run. Each
stand-in returns its own value, so the answer says which slot the tail jump went through; `IsBadCodePtr`,
the assert helper, the report and the exit are replaced too, and the exit stand-in raises, which is
what game.exe's `crt_exit` does.

Fixed cases hold a positive argument, a negative one, the zero argument, an empty positive slot, an
empty negative slot and a bad pointer on each side; random cases draw a signed argument, slots that
are empty or hold a stand-in, and a random `IsBadCodePtr` answer. Eleven planted bugs are checked —
an unsigned sign test, the zero argument taking the positive slot, the two slots traded, a dropped
null check, an inverted `IsBadCodePtr` result, a wrong tag or line in the report, a dropped report, a
wrong exit value, a dropped exit and a jump to the other stand-in — and each is caught at `--count 1`
as well as on the default run.

One limit is stated rather than probed away: the tail jump lands on a stand-in, so what the registered
handler does with the argument is outside this trace.