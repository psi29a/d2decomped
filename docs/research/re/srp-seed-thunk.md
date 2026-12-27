# The SRP seed thunk, `FUN_00528620`

One-line summary: load the context's first word into ECX and tail-call to it with the caller's stack and registers untouched.

Verified on game.exe 1.14d (`sha256 631066c1…adaaf`) on 2026-12-22 with
`Disasm 0x528620 0x52862f`, `XrefsTo 0x528620` (one reference) plus a local disassembly of
the landing. The oracle is `tools/emu/srp_seed_thunk.py`; it runs game.exe's own code:

```sh
cd tools/emu && .venv/bin/python srp_seed_thunk.py --exe /path/to/game.exe --mutation-check
```

| Address | Name | Behaviour | Port status |
| --- | --- | --- | --- |
| `FUN_00528620` | `srp_seed_thunk` | Eleven bytes: `push ebp`, `mov ebp,esp`, `mov ecx,[ecx]`, `pop ebp`, `jmp 0x00527dd0`. The context's first word replaces the context in ECX; each of the other registers and the stack ride through to the landing as one tail call | no counterpart: d2d has no SRP client yet (not ported) |

## Disassembly

```
00528620  push ebp                   ; the caller's frame pointer goes down ...
00528621  mov ebp,esp                ; ... and becomes the frame base for one word
00528623  mov ecx,[ecx]              ; the context's first word replaces the context
00528625  pop ebp                    ; the caller's frame pointer comes back untouched
00528626  jmp 0x00527dd0             ; the rest runs as one tail call — the push/pop pair is balanced
```

The push/pop pair is balanced: at the landing ESP sits exactly where the call left it, with the
return word and the caller's stack word above it. The only stale word left behind is the saved
EBP under the entry ESP.

## The call site

`XrefsTo 0x528620` reports one reference, from srp_context_init (FUN_00521b50), documented in
srp-context-init.md:

```
00521b71  CALL dword ptr [0x006cc260] ; GetTickCount (KERNEL32, imported by name)
00521b77  PUSH EAX                    ; its return value becomes the seed word
00521b78  MOV ECX,0x88273c           ; the static SRP context
00521b7d  CALL 0x00528620             ; this thunk: (context, seed)
```

The context is .bss (zero at load); srp_context_init has filled it through FUN_005285a0 before
this call. The target reads the seed from [EBP+8], which is why the wrapper keeps the stack as
the caller left it.

## The oracle

`tools/emu/srp_seed_thunk.py` checks that the stock bytes of the thunk are what the item claims
and that its jmp names 0x527dd0, then runs the game's own eleven bytes with one emulator: the
landing at 0x527dd0 is replaced by a handler that reports the registers as they arrive there,
the return word and the caller's stack word above ESP, and the state of the context, object and
buffer blocks, then answers with a value of its own. Per case the harness hands the thunk a
context whose first word is an object pointer, one preset value in each register, and a stack
word that is either a tick-like number or a real buffer address (half the cases). The model is
written from the eleven bytes and the inputs alone, including the saved EBP under the entry ESP.

Re-check:

```sh
"$GHIDRA_INSTALL_DIR/support/analyzeHeadless" \
    tools/ghidra/project D2Decomp -process game.exe -noanalysis -readOnly \
    -scriptPath tools/ghidra/scripts -postScript Disasm 0x528620 0x52862f /tmp/d.txt
```