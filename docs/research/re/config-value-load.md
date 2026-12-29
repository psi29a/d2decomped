# config_value_load — FUN_00414de0

A guarded forwarder from the Battle.net config readers onto Storm's registry
value loader. `gateway-ini.md` lists it as the read entry point used by
`GetGatewayList("Configuration", ...)`, which runs it twice: once with a zero
buffer to learn the size, then again with the allocated buffer to fill it.

## Shape

99 bytes, `RET 0x18`, so six stack words and callee cleanup of 24 bytes. Callers
found with XrefsTo (2026-12-14): `0x5181d6` and `0x51820e` inside
`GetGatewayList`, `0x5100f4` in `FUN_00510020`, `0x51eddd` in `d2d_patch_apply`
and `0x6b4fa8` in `FUN_006b4e80`.

| Slot | Frame | Role at the call site in GetGatewayList |
| --- | --- | --- |
| arg0 | `[EBP+0x8]` | subkey, the string at `0x6dec7c` (`Configuration`) |
| arg1 | `[EBP+0xc]` | value name, and its slot is the type out |
| arg2 | `[EBP+0x10]` | flags, `0x82` in both phases |
| arg3 | `[EBP+0x14]` | data buffer, null in phase 1 |
| arg4 | `[EBP+0x18]` | buffer size, 0 in phase 1 |
| arg5 | `[EBP+0x1c]` | size in/out pointer, `&[EBP-0x4]` in phase 1 |

## The guard

The four terms are folded into EAX with `NEG`/`SBB`/`AND`, which yields `-1` for
a nonzero operand:

```
MOVZX EDX,byte ptr [ECX]   ; ECX = arg0, the subkey
MOV EAX,ECX ; NEG EAX ; SBB EAX,EAX      ; arg0 nonzero
NEG DL      ; SBB EDX,EDX                ; *arg0 nonzero
AND EAX,EDX
MOV EDX,EDI ; NEG EDX ; SBB EDX,EDX      ; arg1 nonzero   (EDI = arg1)
AND EAX,EDX
MOVZX EDX,byte ptr [EDI] ; NEG DL ; SBB EDX,EDX           ; *arg1 nonzero
AND EAX,EDX
JNZ  0x414e1a
```

A zero mask falls through to `PUSH 0x57 ; CALL 0x41c340`, then `XOR EAX,EAX` and
the return: Storm's last error is set to `0x57` (ERROR_INVALID_PARAMETER) and the
answer is 0. Both byte reads happen before the branch, so a null subkey or a null
value name faults inside the guard rather than being reported through it. An
empty string is the input the guard actually rejects.

## The forward

Past the guard the body saves EBX and ESI, then:

* ESI = arg5, or `&arg0` — the caller's own subkey slot — when arg5 is null.
* ECX = `&arg1`, the address of the caller's value-name slot, which
  `reg_load_value` writes its type out through.
* EDX = arg3, the data buffer.
* EBX = arg1, the value name.
* Stack, pushed in order: arg4 (buffer size), arg2 (flags), arg0 (subkey).

`CALL 0x414b00` (`reg_load_value`, names.tsv row 93) takes exactly those four
registers and those three words, and its `RET 0xc` consumes them. The wrapper's
own `RET 0x18` then drops the six caller words. EBX, ESI, EDI and EBP come back
as they arrived.

## Verification

`tools/emu/config_value_load.py` hooks both callees, so the oracle compares the
recorded register and stack arguments, the answer, the leftover ESP, the stop
address and the four preserved registers against a model. Twelve fixed cases
cover both guard legs, the size pointer default, a null data buffer, a zero
buffer size and three answers from the registry helper; 20 more are random.
`--mutation-check` plants 17 defects in the model — the empty-string terms
dropped, two extra terms the guard does not test, the error word changed, the
guard call dropped, its answer changed, three wrong size pointers, four wrong
forwarded words, a swapped stack pair and a changed answer — and requires each
to be caught.

```
cd tools/emu
(ulimit -v 8000000; timeout 600 .venv/bin/python -u config_value_load.py \
    --exe ../../../deps/bin/game.exe --mutation-check)
```

Reports `ok: 32 cases for FUN_00414de0 config_value_load`, then 17 `caught`
lines and `mutants ok`.