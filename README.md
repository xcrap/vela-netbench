# Binary TCP download

## Workspace checkout

This repository is pinned at `apps/vela-netbench` in the [Vela workspace](https://github.com/xcrap/vela). Build and test from the workspace root so the compiler and shared fixtures match.

```sh
git clone --recurse-submodules https://github.com/xcrap/vela.git
cd vela
git -C apps/vela-netbench switch -c my-change
```

For an existing workspace, run `git submodule update --init --recursive` before starting work. Commit changes inside this repository first, then update the workspace pin when the integration tests pass.

Run from the repository root on macOS ARM64. Choose a fresh JSON path for every measurement.

```sh
python3 apps/vela-netbench/bench.py --check
python3 apps/vela-netbench/bench.py --strict --json .build/tcp.json
```

Each client takes one port number, connects to `127.0.0.1`, reads until EOF in
chunks of up to 65,536 bytes, and prints the byte count and sum of unsigned bytes.
The Python fixture listens on an ephemeral port and checks every output against
`len` and `sum` of the original bytes. Vela uses nonblocking `net` sockets and
readiness waits. Blood uses `std.sys.Net`, Rust uses `TcpStream`, C uses POSIX
sockets and PHP uses streams with a weighted byte histogram.

The Vela client requests a [512 KiB readiness batch](https://github.com/xcrap/vela/blob/main/docs/network.md)
for this EOF-terminated stream. On macOS an explicit wait can coalesce several
chunks for up to one millisecond, subject to the original five-second deadline.
The OS may reserve up to 2 MiB of receive queue per connection. The application
still reads and sums every byte using one 64 KiB buffer.

Preflight checks four invalid command lines and nine payloads per language.
They include an empty stream, NUL, malformed UTF-8, every byte value, a stream
sent in three-byte writes, and sizes one byte below, at and above the buffer
capacity. TCP can combine writes or split reads.

Each timed sample starts a fresh client process and TCP connection for the same
seeded 4 MiB plus 19 bytes. The harness shares the [application runner](https://github.com/xcrap/vela/blob/main/apps/bench.py)
and its 30 balanced rounds. Client user plus system CPU includes startup, transfer,
checksum and shutdown. Server CPU and build time are excluded. The report also
records elapsed time, peak RSS, build details, hashes and raw samples.

Strict mode exits 2 unless Vela beats both Blood and Rust by at least 3% in
median CPU time with a paired sign test passing at 0.05 / 4 per comparison.
C and PHP results are reported too.

## License

Vela Netbench is available under the [MIT License](LICENSE).
