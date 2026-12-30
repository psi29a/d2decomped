# config_value_store — FUN_00415000

The write half of the guarded config forwarders, the counterpart of
`config-value-load.md` (FUN_00414de0). Callers found with XrefsTo (2026-12-15):
`SaveAndUnload` at `0x517f5d`, `d2d_bnftp_get_patch` at `0x520080`, two calls in
`FUN_00520e50` and two in `FUN_005212d0`. The patch-list caller writes the value
`Patches` under the subkey `Patch` with flags `0x82`, an empty string and a size
of 1.

## Shape

106 bytes, `RET 0x14`, so five stack words and callee cleanup of 20 bytes.

| Slot | Frame | Role |
| --- | --- | --- |
| arg0 | `[EBP+0x8]` | subkey, carried in ECX to `reg_set_value` |
| arg1 | `[EBP+0xc]` | value name, read into ESI then carried in EDX |
| arg2 | `[EBP+0x10]` | flags, carried in EBX |
| arg3 | `[EBP+0x14]` | data pointer |
| arg4 | `[EBP+0x18]` | data size |

The value name is arg1, read into ESI at `0x415012` and handed to EDX at `0x41505d`.

## The guard

The same four `NEG`/`SBB` terms as FUN_00414de0, each yielding −1 for a nonzero
operand: arg0 and arg1 non-null, and the first byte of each nonzero. A zero mask
pushes `0x57`, calls `FUN_0041c340`, answers 0 and returns; both strings are read
before the branch, so a null pointer faults inside the guard.

## The forward

* EAX = arg3, or the empty string at `0x6cc837` when arg3 is null.
* The registry value type comes from the flags: `EAX = flags & 0x80`, `OR 0x60`,
  `SHR 5`, so flag 0x80 gives 7 (`REG_MULTI_SZ`) and the rest give 3 (`REG_BINARY`).
* ECX = arg0, EDX = arg1, EBX = arg2, and the stack gets the type, the data and
  the size, which is what `FUN_00414c70` (`reg_set_value`, names.tsv row 94) takes
  under its `RET 0xc`: it passes them on to `RegSetValueExA` as `dwType`,
  `lpData` and `cbData`.
* EBX, ESI and EBP come back as they arrived.

## Verification

`tools/emu/config_value_store.py` hooks both callees and compares the recorded
registers and stack words, the answer, the leftover ESP, the stop address and the
three preserved registers against a model. Twelve fixed cases cover both guard
legs, the two value types, a low flag bit, a null data pointer, a zero size and
three answers from the registry writer; 20 more are random. `--mutation-check`
plants 19 defects in the model — the empty-string terms dropped, two extra terms
the guard does not test, the error word changed, the guard call dropped, its
answer changed, two wrong default data pointers, two swapped data and size words,
three wrong value types, three wrong forwarded registers and a changed answer —
and requires each to be caught.

```
cd tools/emu
(ulimit -v 8000000; timeout 600 .venv/bin/python -u config_value_store.py \
    --exe ../../../deps/bin/game.exe --mutation-check)
```

Reports `ok: 32 cases for FUN_00415000 config_value_store`, then 19 `caught` lines
and `mutants ok`.