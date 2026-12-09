# FUN_00586c40 — `stack_arg3_byte_zeroed`

A 15-byte leaf between two Act 5 quest helpers, traced to a single byte store.

## The disassembly (0x586c40..0x586c4c)

| Address | Bytes | What it does |
| --- | --- | --- |
| `00586c40` | `push ebp` | standard frame setup |
| `00586c41` | `mov ebp,esp` | pins the frame |
| `00586c43` | `mov eax,[ebp+0x10]` | loads the **third** stack argument; a caller that pushes three dwords then `call`s leaves it there once the saved-EBP slot is counted |
| `00586c46` | `mov byte ptr [eax],0` | stores one zero byte at that pointer |
| `00586c49` | `xor al,al` | forces the low register byte to zero |
| `00586c4b` | `pop ebp` | frame teardown |
| `00586c4c` | `ret 0xc` | returns with the caller cleaning three dwords |

Ghidra decompiles it as `*param_3 = 0; return param_3 & 0xFFFFFF00`, naming the
pointer argument third and ignoring params 1 and 2. The returned EAX is therefore
the pointer with its low byte cleared: `(ptr & 0xFFFFFF00)`.

## What belongs to it

- Nothing reachable: `XrefsTo 0x586c40` prints no reference, and a scan of
  absolute dwords across the data sections finds no stored pointer either. The
  function sits directly after `FUN_00586b50` (`block_for`, ported) and directly
  before `FUN_00586c50` (Malah's "!" check, ported — quests-act5.md), but neither
  of its neighbours nor any table mentions it. The creation site is unknown; this
  entry records the behaviour so a future table hit can land here instead of
  re-tracing it.

## The oracle

`tools/emu/stack_arg3_byte_zeroed.py` runs game.exe's own code (the function calls
nothing, so no hook is installed) and compares the guard / buffer / guard span and
returned EAX against a model written from the disassembly above. Each case fills
the span with deterministic junk, then calls the function with two junk dwords and
the target address as the third argument; offsets reach into both guards so an
out-of-bounds store would show up as a span diff. Fixed cases cover each boundary
(`-16`, `-8`, `-1`, `0`, mid-buffer, last buffer byte, `+96` guard start) plus a
deterministic random tail; mutants:

| Mutant | Claimed bug | Caught by |
| --- | --- | --- |
| `return_zero` | EAX is 0 instead of the masked pointer | any case with a nonzero masked pointer |
| `return_raw_pointer` | the `xor al,al` did not happen | cases whose pointer low byte is nonzero |
| `clears_arg2` | the store names argument two | span diff on the first stored case |
| `no_write` | the store is skipped | span diff where junk was nonzero |

Each of the four mutants is caught at the default count and at `--count 1`.