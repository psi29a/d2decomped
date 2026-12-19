# SRP and SHA source markers — game.exe 1.14d

Evidence is from stock `Game.exe` 1.14d (SHA-256
`631066c1649c4ea9ffe48bf97e24c00bca1f7a6759c21150f1a79982589adaaf`),
opened in Ghidra through REA. The decompiler output is a guide to the
machine code, not recovered source. The source marker and function ranges
are recorded in `game-srcfiles.tsv` and `game-functions.tsv` at D2Decomped
revision `b2b1977c43c5925cdbddbed068af63f46b420c6a`.

## SRP state allocation: `FUN_00528500` (`.\\SRP.cpp:0x157`)

The constructor asks `FUN_00413020` for `0x4c` bytes with the source marker
`.\\SRP.cpp`, line `0x157`, and flags zero. If allocation succeeds, it
initializes the block through `FUN_00527dc0` and stores the returned state
pointer through its first argument. If allocation fails, it writes null to
that output. The initializer clears dwords at offsets `0` and `0x48`.
`tools/emu/srp_sha.py` checks both allocation outcomes against the stock
binary.

## Interleaved SHA-1: `FUN_0052a120` (`.\\SHA.cpp:0xc8`)

The function takes a byte count on the stack, an input pointer in EDX, and
an output pointer in ECX. It removes leading zero bytes, drops one more
leading byte when the remaining length is odd, then hashes the even and
odd byte lanes independently with SHA-1. The 20-byte digests are
interleaved into a 40-byte result (`even[0], odd[0], even[1], odd[1], ...`).
The implementation uses an internal SHA context and the standard SHA-1
round constants. Its temporary lane buffer is allocated through
`FUN_00413020` with `.\\SHA.cpp:0xc8` and released through
`FUN_00412650` with `.\\SHA.cpp:0xef`. If allocation fails, it returns
without writing the output.

`FUN_00528760` calls this helper while constructing the SRP client proof;
the proof handler at `FUN_005220b0` and password-change path also reach that
code. `docs/design/battlenet.md` describes the surrounding NLS SRP exchange.

The executable oracle in `tools/emu/srp_sha.py` compares the output with
Python's SHA-1 implementation over boundary lengths and zero-prefix cases.
This establishes the helper behavior on this binary; it does not establish
SRP session compatibility or network-interaction parity.

## The rest of SRP.cpp and SHA.cpp

Read from the disassembly (capstone over game.exe); the client entry
`FUN_005286d0` carries an oracle of its own (srp-client-start.md), the rest
was not run. Big numbers are Storm SBig handles (source-module.md,
source-sbig-api.md); bytes go in and out little-endian, 32 at a time.
This is the NLS exchange battlenet.md describes (0x52..0x58), with no
multiplier on the verifier: B = v + g^b.

**The SBig wrappers** (fastcall, ECX first, EDX second, then the stack).
`FUN_0052a240` (u): a new number set to u. `FUN_0052a270` (bytes, n): a
new number from n bytes. `FUN_0052a2a0` (number, out, n): exports at most
n bytes and zero-fills the rest, returning the count written.
`FUN_0052a2e0` (a, b): `sbig_compare`. `FUN_0052a2f0` (a, u): a compared
with u (a temporary). `FUN_0052a330` (out, a, n): a << n. `FUN_0052a350`,
`FUN_0052a3b0`, `FUN_0052a410`, `FUN_0052a4b0` (out, a, b): a + b, a − b,
a × b, a mod b; `FUN_0052a370`, `FUN_0052a3d0`, `FUN_0052a430`,
`FUN_0052a470` (out, a, u): a + u, a − u, a × u, a ÷ u. `FUN_0052a4d0`
(a, u): a mod u as a dword (four bytes exported). `FUN_0052a560` (out, a,
b, m): a × b mod m. `FUN_0052a590` (out, base, exp, m) and
`FUN_0052a5b0` (out, base, u, m): `FUN_00425330`'s power. `FUN_0052a600`:
`sbig_delete`.

**SHA-1.** `FUN_00528c90` (ECX the five-word state, EAX a 64-byte block)
is the compression, unrolled: big-endian words, the constants
0x5a827999, 0x6ed9eba1, 0x8f1bbcdc and 0xca62c1d6, twenty rounds each.
Its callers are `FUN_00529f80` (`0x529fda`, `0x529ffc`), the update
`sha1_final_b` (`FUN_0052a040`) names; `FUN_00529f50` (`sha1_init_b`) sets
the standard IVs and zeroes the 64-bit bit counter.

`tools/emu/sha1_pool_helpers.py` (`cd tools/emu && uv run python
sha1_pool_helpers.py --exe <game.exe> [--mutation-check]`) runs all seven
helpers natively with zero hooks (`FUN_00527dc0`, `FUN_00527e70`,
`FUN_005284f0`, `FUN_00528c90`, `FUN_00529f50`, `FUN_00529f80`,
`FUN_0052a040`: 29 cases against `hashlib.sha1` and a FIPS 180-4 reference,
15 target mutations caught; `d2d` not compared).

**The random pool** (the 0x4c-byte state `FUN_00528500` allocates).
`FUN_00527dd0` (ECX state, stack seed): `+0xc` = SHA-1 of {`_time32`,
the seed, `rand()` after `srand(seed)`} (12 bytes), copied to `+0x20`;
`+0x34`..`+0x48` = 0. `FUN_00527e70` (ECX &state, out, n; `ret 8`):
n bytes from the 20 at `+0x34`, `+0x48` counting what is left; when they
run out, `+0x34` = SHA-1(`+0xc`, `+0x34`, `+0x20`) and the count 20.

**The context** (`0x88273c`, a pointer to {set, g, N}).
`FUN_00521b50` (called at `0x51d229` by the Battle.net connect `FUN_0051d1c0`,
after its "Connecting to Battle.net..." log) sets g and N from
`0x730164` / `0x73016c` (lengths `[0x730168]`, `[0x73018c]`) with
`FUN_005285a0` (ECX &context, g length, g, N length, N; `ret 0x10`:
frees old ones, set = 1, returns it) and seeds the pool with
`GetTickCount` (`FUN_00528620` → `FUN_00527dd0`). `FUN_00521b90` frees
them (`FUN_00528630`: both numbers, set = 0; called at `0x51c487`).
`FUN_005284f0`: the set
flag. `FUN_00528550` (ECX &context; g length out, g out, N length out, N
out): exports both, 32 bytes each, 0 when not set; no caller.

**The math** (ECX the context unless noted):

- `FUN_00527f40` (salt[32], user, password, out; `ret 0x10`): x =
  SHA-1(salt, SHA-1(user ":" password)) as a number (the separator is
  the string at `[0x730adc]`).
- `FUN_00528010` (out, e): g^e mod N.
- `FUN_00528030` (&number, out; `ret 8`): u = the first four bytes of
  SHA-1 of the number's 32 bytes, big-endian.
- `FUN_005280c0` (&a, &B, &x, &S; `ret 0x10`), the client's S: 0 when
  B ≥ N, B = 0 or u = 0; else (B − g^x, adding N first when B < g^x)
  ^ (a + u × x) mod N, and 1.
- `FUN_005281d0` (&A, &B, &b, &v, &S; `ret 0x14`), the server's S: u
  from B; t = v^u × A mod N; 0 when t ≤ 1 or t + 1 = N; else S = t^b mod N
  and 1.
- `FUN_005282a0` (user, salt, A, B, K[40], out; `ret 0x18`): M1 =
  SHA-1(SHA-1(N) xor SHA-1(g), SHA-1(user), salt, A, B, K), with N and g
  as 32 bytes each.
- `FUN_00528480` (A, M1, K, out; `ret 0x10`): M2 = SHA-1(A, M1, K).
- K is `FUN_0052a120` (above) of S's 32 bytes.

**The client** (a record: user `+0`, password `+0x20`, a `+0x40`, A
`+0x60`, K `+0x80`, M1 `+0xa8`):

- `FUN_00528660` (user, password, salt out, verifier out; `ret 0x10`):
  32 random bytes of salt, v = g^x mod N exported. Called by the account create,
  change and upgrade (`0x5221a6`, `0x52229d`, `0x5223d2`).
- `FUN_005286d0` (`srp_client_start`; ECX the context at `0x88273c`, then
  record, user, password; `ret 0xc`): both copied in with the uncapped
  `FUN_004135d0`, 32 random bytes of a, A = g^a mod N exported to `+0x60`.
  Called at `0x521ff6` (0x53 logon) and `0x5222ba`. Run:
  `tools/emu/srp_client_start.py` (srp-client-start.md).
- `FUN_00528760` (record, salt, B): 0 for B = 0; else x, S, K and M1
  into the record (cited above).
- `FUN_00528890` (record, M2 from the server): 1 when it equals
  SHA-1(A, M1, K). Called at `0x5224cb`, the 0x54 check.

**The server** (a record: salt `+0`, v `+0x20`, user `+0x40`, A `+0x60`,
b `+0x80`, B `+0xa0`, K `+0xc0`, M1 `+0xe8`, M2 `+0xfc`). No call, jump
or pointer reaches its four entries (byte scan), so only a server build
would use them:

- `FUN_00528970` (record, user, salt, v, A): copies them in; 1 when A is
  not 0.
- `FUN_005289f0` (record): 32 random bytes of b; B = g^b + v, minus N
  while above N (so B = N stays N).
- `FUN_00528ac0` (record, M1 from the client): S (`FUN_005281d0`, its
  only caller), K, M1; 1 when the client's M1 equals it.
- `FUN_00528c60` (record): M2 into `+0xfc`.

## The logon step: `FUN_005221f0` (ECX the user, EDX a password, one stack word)

Cited. `logon_word_send_pick` (`FUN_0051c350`, its reply word 1 branch, after
`FUN_00520c00` clears the two reply arrays at index 0x56) calls it and answers with the 0
it returns. The body zeroes the record at `0x882680` (`0xbc` bytes,
`FUN_0041d300`) and the counter at `0x882538`, copies ECX, EDX and the stack
word into `0x100`-byte buffers with `FUN_004135d0` and uppercases those three
buffers (`FUN_004141e0`: a-z to A-Z, the other bytes as they are).
`FUN_00528660` then runs on the uppercased user and the *stack* password,
writing a salt at `0x882640` and a verifier at `0x882660`; `FUN_005286d0` runs
on the uppercased user and the *EDX* password and leaves A at `0x8826e0`. A
last copy of the user name, in its own case, lands `0x20` bytes past that A,
and `FUN_0051c5c0` sends id `0x55` with A, that copy and its NUL, a size of
`strlen + 0x21`.

Re-check: `cd tools/emu && .venv/bin/python bnet_logon_srp_send.py --exe
/path/to/game.exe --mutation-check` (17 mutants caught, run 2026-12-15).

The SBig wrapper `FUN_0052a270` (bytes, n) above is run by `tools/emu/sbig_from_bytes_forward.py`: `cd tools/emu && .venv/bin/python sbig_from_bytes_forward.py --exe /path/to/game.exe --mutation-check`. Its two callees are hooked, and the comparison covers the order of the two calls, the words each receives (`SBigNew` the address of a frame slot, `SBigFromBinary` the fresh handle, the bytes and the count) and the handle the function answers with. Nine planted defects are caught (run 2026-12-19).
