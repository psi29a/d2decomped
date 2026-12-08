# Head-field deleter `FUN_0041d330`

`game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`), read from the
disassembly of `0x41d330..0x41d338` with `objdump -d`, 2026-12-08. `XrefsTo 0x41d330` found
four callers, all exception-cleanup fragments in the region around `0x6c9ef0` (measured
2026-12-08); no stored pointer to it exists in the image. The name below is the one the
tracing agent chose; the callee is already named `sbig_delete`.

```sh
cd tools/emu
.venv/bin/python sbig_delete_head.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Reading | d2d |
|---|---|---|---|
| `FUN_0041d330` | `sbig_delete_head` | Nine bytes, plain RET: `MOV EAX,[ECX]` / `PUSH EAX` / `CALL FUN_00424e40`. Forwards the dword at offset 0 of the object in ECX to `sbig_delete`, which runs `FUN_00421d80` on a non-null pointer before freeing it, and passes the callee's EAX back through. XrefsTo: 4 cleanup fragments (measured 2026-12-08) | no counterpart found in the tree |

## The disassembly

```text
0041d330 MOV EAX,[ECX]          ; the object's first dword
0041d332 PUSH EAX               ; one stack argument for the callee
0041d333 CALL 0x424e40          ; sbig_delete (ret $4 consumes the push)
0041d338 RET                    ; EAX from sbig_delete passes through
```

## What it does

A destructor-shaped forwarder: ECX points at an object whose first member is an SBig-managed
pointer, and the thunk deletes that member. The four callers are MSVC-style exception-handling
cleanup blocks (`MOV -0x10(%ebp),%ecx / JMP 0x41d330` or `LEA ecx,[ebp-0x14] / JMP`) sitting
beside rethrow fragments that call `FUN_00681a48` and jump to `FUN_00683372` with type-info
tables such as `0x700d40`; they pass local object addresses, so each cleanup destroys the
head field of a live C++ object during unwinding. Because the thunk dereferences ECX without
checking it, a NULL object would fault; every in-image caller passes a valid pointer. The
forwarded value itself may be NULL — `sbig_delete` tests for that and skips the free — so the
thunk hands 0 through verbatim.

The oracle hooks `sbig_delete` to record the pointer it receives instead of letting the real
free run, then checks the forwarded value and the EAX pass-through against a two-line model;
planted bugs (reading offset 4, forwarding the object pointer itself) are both caught on the
default runs.