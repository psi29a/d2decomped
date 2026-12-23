# Fog's sockets (`Src/Safesock.cpp`, 0x40d880 .. 0x40e250) — game.exe 1.14d

A thin TCP client over Winsock 1.1: one record per connection, a lock
around `recv` and the address calls, an optional reader thread. The
Battle.net client (bnclient.md) and the realm connection
(mcp-connect.md) use it; game-calls.tsv lists the direct callers. The file name
is the debug allocator's (`".\Src\Safesock.cpp"`, `0x6cde4c`).

Read from the Ghidra decompile (`python3 tools/ghidra/fn.py <addr>`) and
the bytes of `FUN_0040d8e0`'s returns. No oracle ran: all of it is
**cited**. d2d has no counterpart: it has no Battle.net or realm client,
and its own LAN games use `components/net`.

## The record (0x78 bytes)

| Offset | Meaning |
|---|---|
| +0x0 | connected |
| +0x4 | the connect is still pending (non-blocking) |
| +0x8 | the `SOCKET` |
| +0xc | the lock (`CRITICAL_SECTION`) |
| +0x24 | the reader thread's handle |
| +0x28 | its id |
| +0x2c | closing: set by the close, read by `recv` and the poll |
| +0x30 | the last error's kind: 1 `WSAStartup`, 2 `socket`, 3 `connect`, 4 `recv` or `select`, 5 `closesocket` |
| +0x34 | the last `WSAGetLastError` |
| +0x38 | a name, 0x40 bytes (`"UNKNOWN"` when none is given) |

## The functions

In address order.

- **`FUN_0040d880`** (ECX = a socket): `closesocket`.
- **`FUN_0040d890`**: `WSAStartup(1.1)`, the result dropped (winsock-startup.md)
- **`FUN_0040d8e0`** (`fastcall`: ECX = the address text, EDX = the port;
  stack: a thread procedure, its argument, the name, flags; `ret 0x10`)
  connects.
  - It allocates the record (line 0xcc), clears it, copies the name,
    makes the lock and calls `WSAStartup(1.1)`.
  - The socket is TCP with `TCP_NODELAY` 1, `SO_KEEPALIVE` 1 and
    `SO_SNDTIMEO` 3000 ms. Flag bit 0 makes it non-blocking (`FIONBIO`),
    and then `WSAEWOULDBLOCK` or `WSAEINPROGRESS` from `connect` is not a
    failure: the record stays pending. A blocking connect sets connected.
  - When the global `0x75d040` holds no address (empty, or `inet_addr`
    gives 0), it stores the socket's own address there
    (`getsockname`, `inet_ntoa`).
  - With a thread procedure it starts it (`CreateThread`) and keeps the
    handle and id.
  - It returns the record. On a failure it stores the error kind and
    code, deletes the lock, frees the record (lines 0xdf, 0xf3, 0x123)
    and returns 0.
- **`FUN_0040dbd0`** (ECX = the record) closes: sets closing under the
  lock, waits up to 5 s for the thread and closes its handle, closes the
  socket (error kind 5 on a failure), deletes the lock and frees the
  record (line 0x183).
- **`FUN_0040dc60`** (ECX = the record, EDX = a buffer; stack: its size):
  0 for no record or a closing one; else `recv` under the lock, and a
  result of 0 or less stores error kind 4. Returns `recv`'s result.
- **`FUN_0040dd80`** (ECX = the record, EDX = the bytes; stack: the
  count): `send`, without the lock. On `WSAETIMEDOUT` it logs `"ERROR:
  Disconnecting socket due to WSAETIMEDOUT"`, closes the socket and
  returns 0; the record keeps the closed socket and its flags.
- **`FUN_0040ddd0`** / **`FUN_0040dde0`** (ECX = the record) take and
  leave the lock.
- **`FUN_0040ddf0`** (ECX = the record): whether data waits. Only for a
  connected record that isn't closing: `select` on read and error with a
  100 ms timeout. An error stores kind 4 and gives 0; the socket in the
  error set gives 0; in the read set 1. `select` reporting a socket in
  neither set is the internal error, line 0x22e.
- **`FUN_0040dee0`** / **`FUN_0040df20`** (ECX = the record, EDX = a
  `sockaddr`; stack: its size): `getpeername` / `getsockname` under the
  lock; whether it worked.
- **`FUN_0040e0b0`** (ECX = the record, EDX and the stack: two out
  dwords): the error kind and code; returns 1.
- **`FUN_0040e1a0`** (ECX = the record, EDX = the value): `FIONBIO`;
  returns 1.
- **`FUN_0040e230`** (three stack arguments): `FUN_0040d8e0` with them
  and flags 0, a blocking connect.

## No caller

No call, jump or pointer reaches these (stubs.md): **`FUN_0040e1d0`**
and **`FUN_0040e200`** (`FIONBIO` 1 and 0).

## Re-check

```sh
python3 tools/ghidra/fn.py 0040d8e0 0040dbd0 0040dc60 0040dd80 0040ddf0
uv run --project tools/emu python tools/emu/disasm.py 40d8e0   # xor eax,eax after each free; mov eax,esi; ret 0x10
```

## Plumbing d2d does its own way

Nothing to port: `replaced.tsv` has a row for each.

| Functions | What | In d2d |
|---|---|---|
| `FUN_0040e0d0` | dotted quad or gethostbyname, callers FUN_00434790 and FUN_0052a680 (both the TCP/IP join); d2d: TcpConnection::connect's getaddrinfo, AF_INET, first address (tcp.cpp) | opens, names and closes sockets in components/net/tcp.cpp (TcpConnection, TcpListener) |
