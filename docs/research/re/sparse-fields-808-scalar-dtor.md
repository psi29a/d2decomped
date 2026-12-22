# SOURCE: Scalar deleting destructor for vtable `0x006ff984` (`FUN_00401090`) — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `00401090` (57 bytes; counterpart of
`init_sparse_fields_808` at `0x00401070`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_00401090` | `sparse_fields_808_scalar_dtor` | 57 bytes (`0x00401090..0x004010c8`), `__thiscall void*(ECX=this, flags)`, `RET 4`, two cdecl callees (`FUN_00681fdc`, `FUN_004053f0`). Writes vtable `0x006ff984` to `[this]`. If `[this+4]` is non-zero, passes it to `FUN_00681fdc` and clears `[this+4]` to `0`. If `(flags & 1) != 0`, passes `this` to `FUN_004053f0`. Returns `this` in `EAX`. Verified by `tools/emu/sparse_fields_808_scalar_dtor.py --mutation-check` | not ported |

## `FUN_00401090` (`sparse_fields_808_scalar_dtor`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x00401090..0x004010a1` | `mov dword ptr [esi], 0x6ff984`; test `[esi+4]` | install vtable and check buffer pointer |
| `0x004010a3..0x004010b2` | `FUN_00681fdc([esi+4])`; `mov [esi+4], 0` | free non-null member buffer and zero slot |
| `0x004010b3..0x004010c8` | `test byte ptr [ebp+8], 1`; `FUN_004053f0(esi)`; return `esi` | conditionally delete `this` and return `this` |

## Verification

```sh
cd tools/emu
.venv/bin/python sparse_fields_808_scalar_dtor.py --exe /path/to/game.exe --mutation-check
```
