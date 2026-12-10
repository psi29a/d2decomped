# FUN_005dc8e0 — `unit_below_bound`

A guarded candidate filter with no recorded call site (XrefsTo came back empty,
measured 2026-12-10; the TODO lists zero callers). It takes EDX a second unit and
two stack dwords: a candidate pointer at [ebp+8] and a bound word's address at
[ebp+0xc]; it cleans 0x8 bytes.

## The disassembly (0x5dc8e0..0x5dc912)

| Address  | Instruction                                | Role                                          |
|----------|--------------------------------------------|-----------------------------------------------|
| 0x5dc8eb | `CMP dword ptr [ESI],0x1`                  | the candidate's first dword must be 1         |
| 0x5dc8f7 | `CMP dword ptr [ESI+0x10],0x0`             | its +0x10 dword must be zero                  |
| 0x5dc8ff | `CALL FUN_005dc380(ECX=candidate)`         | near_distance (named in tools/emu/ai_near_search.py) |
| 0x5dc904 | `CMP EAX,[ECX]` / `SBB EAX,EAX`            | unsigned compare against `*[ebp+0xc]`         |
| 0x5dc90b | `AND EAX,ESI`                              | below the bound the candidate, else null      |

A null candidate short-circuits to null before any dereference. The fastcall's second
parameter arrives in EDX untouched from this function's own incoming value, so the
second unit is whatever the caller left in EDX at entry.

## The oracle

`tools/emu/unit_below_bound.py` hooks FUN_005dc380 (a plain-RET fastcall with no
stack cleanup) with a synthetic distance landing below, on or above the bound and
checks the returned dword, the call count and the EDX near_distance received. The
null-candidate branch runs without a fault because the function checks before it
dereferences. Mutants `off_by_one`, `unsigned_to_signed` and `gate_ignored` plant an
inclusive bound, a signed comparison and dropped gates in the model; each is caught at
the default count and at `--count 1`.

The unit record's field meanings here are unverified against data tables: the gate's
first-dword-is-1 test matches no named struct yet, since this region (0x5dc3xx–0x5dd0xx)
had no named entries before this batch.