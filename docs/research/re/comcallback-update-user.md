# SRC: ComCallback event 9 listed-user update — game.exe 1.14d

Row of `build/gaps/functions.tsv` carrying status `cited` on 2026-12-22
(`python3 tools/gaps.py`): `004480d0` (113 bytes, `SRC/Src/ComCallback.cpp`;
cited in `comcallback.md`).

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_004480d0` | `comcallback_update_user` | 113 bytes (`0x004480d0..0x00448140`), thiscall `RET 8`, one callee (`FUN_00447fd0`). Walks the singly-linked list at `[0x798f34]` (`next` at `+0xb0`), comparing the C-string at `node+4` against `[EBP+8]` with an inline 2-byte-unrolled `strcmp`. On the first exact match, calls `FUN_00447fd0(ECX=node, EDX=orig_ecx, EAX=[EBP+0xc], stack0=[EBP+8])` and returns `1`; otherwise returns `0`. Verified by `tools/emu/comcallback_update_user.py --mutation-check` | not ported |

## `FUN_004480d0` (`comcallback_update_user`)

| Range | Instructions | Meaning |
|---|---|---|
| `0x004480d0..0x004480e5` | `MOV EAX,[0x798f34]` / `MOV EDX,ECX` / `JE 0x448123` | save `ECX` into `EDX` and bail with `0` on empty list |
| `0x004480e6..0x00448122` | inline `strcmp(node+4, [EBP+8])` / `MOV ECX,[ECX+0xb0]` | scan list for exact case-sensitive C-string match |
| `0x00448123..0x00448140` | miss returns `0`; hit pushes `name`, calls `FUN_00447fd0` with `EAX=[EBP+0xc]` and returns `1` | dispatch update or report not found (`RET 8`) |

## Verification

```sh
cd tools/emu
.venv/bin/python comcallback_update_user.py --exe /path/to/game.exe --mutation-check
```
