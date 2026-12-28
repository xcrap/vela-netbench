#!/usr/bin/env python3
"""Compare binary TCP stream length and byte sum on loopback."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import platform
import random
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE.parent))
import bench as apps  # noqa: E402

ALPHA = 0.05 / (len(apps.LANGS) - 1)
# Seeded binary input includes NUL, malformed UTF-8 and a short final chunk.
DATA = random.Random(19053).randbytes(4 * 1024 * 1024 + 19)
FRAGMENTED = b"a\xff\x00" * 29
INPUTS = [b"", b"\x00", b"\xff", bytes(range(256)), FRAGMENTED,
          DATA[:65535], DATA[:65536], DATA[:65537], DATA]


class Fixture(socketserver.BaseRequestHandler):
    def handle(self):
        data = self.server.payload
        self.request.settimeout(5)
        if self.server.streams > 1:
            # No reader may receive a byte until all four have connected.
            self.server.barrier.wait(timeout=5)
        if self.server.fragment:
            for i in range(0, len(data), 3):
                self.request.sendall(data[i:i+3])
        else:
            self.request.sendall(data)


def answer(data):
    return f"bytes {len(data)}\nsum {sum(data)}\n".encode()


def build(language, work, source):
    if language in ("rust", "vela", "blood"):
        # Keep the Blood package and its build store private to this run.
        return apps.build(source.name.removeprefix("vela-"), language, work)
    if language == "php":
        script = source / "main.php"
        return ("php", script), {"source_bytes": script.stat().st_size,
                                 "build_wall_ns": None, "executable_bytes": None}
    exe = work / "c"
    start = time.perf_counter_ns()
    subprocess.run(["clang", *apps.C_FLAGS, source / "main.c", "-o", exe], check=True)
    return exe, {"build_wall_ns": time.perf_counter_ns() - start, "executable_bytes": exe.stat().st_size}


def benchmark(server, binaries, builds, check):
    port = str(server.server_address[1])
    invalid = [[], ["0"], ["65536"], ["bad"]]
    for name, exe in binaries.items():
        for args in invalid:
            apps.validate(exe, args, None, name)
    for data in INPUTS:
        server.payload = data
        server.fragment = data is FRAGMENTED
        expected = answer(data) * server.streams
        for name, exe in binaries.items():
            apps.validate(exe, [port], expected, f"{name} {len(data)} bytes")
    count = len(INPUTS) + len(invalid)
    print(f"TCP ({server.streams} streams) passed {count} cases per language", flush=True)
    if check:
        return
    server.payload, server.fragment = DATA, False
    expected = answer(DATA) * server.streams
    case = {"builds": builds, "preflight_cases": count, "input_bytes": len(DATA) * server.streams,
            "streams": server.streams, "bytes_per_stream": len(DATA),
            "input_sha256": hashlib.sha256(DATA).hexdigest(),
            "output": expected.decode(), "samples": []}
    for i in range(apps.ROUNDS):
        order = apps.ORDERS[i % len(apps.ORDERS)]
        sample = {lang: apps.measure(binaries[lang], port, expected) for lang in order}
        case["samples"].append({"round": i, "order": order, "results": sample})
    for metric in ("cpu_ns", "wall_ns", "peak_rss_bytes"):
        times = {lang: [s["results"][lang][metric] for s in case["samples"]]
                 for lang in apps.LANGS}
        case[metric] = {lang: apps.stats(values) for lang, values in times.items()}
        if metric == "cpu_ns":
            case["vs"] = {lang: apps.compare(times["vela"], times[lang], alpha=ALPHA)
                          for lang in apps.LANGS[1:]}
    return case


def environment(source):
    def version(*args):
        return subprocess.check_output(args, cwd=ROOT, text=True).splitlines()[0]

    sources = [ROOT / "vela", HERE.parent / "bench.py", ROOT / "bench/run.py", HERE / "bench.py"]
    for pattern in ("main.*", "blood/*.blood"):
        sources.extend(source.glob(pattern))
    sources.extend(apps.package_sources())
    return {
        "os": platform.platform(), "architecture": platform.machine(),
        "cpu": version("sysctl", "-n", "machdep.cpu.brand_string"),
        "vela": version("./vela", "--version"),
        "blood": version("blood", "--version"), "rust": version("rustc", "--version"),
        "php": version("php", "-v"),
        "clang": version("clang", "--version"), "python": platform.python_version(),
        "rust_flags": apps.RUST_FLAGS,
        "blood_flags": apps.BLOOD_FLAGS, "BLOOD_CPU": "native",
        "c_flags": apps.C_FLAGS, "source_sha256": {str(src.relative_to(ROOT)): apps.sha(src)
                                            for src in sorted(sources)},
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="check outputs without benchmarking")
    parser.add_argument("--vela-only", action="store_true", help="only with --check")
    parser.add_argument("--strict", action="store_true", help="require wins against Rust and Blood")
    parser.add_argument("--json", type=Path)
    parser.add_argument("--fanout", action="store_true", help="four concurrent streams behind a connection barrier")
    args = parser.parse_args()
    source = apps.app_dir("fanout") if args.fanout else HERE
    if args.vela_only and not args.check:
        parser.error("--vela-only requires --check")
    if args.check and (args.json or args.strict):
        parser.error("--check cannot be combined with --json or --strict")
    if args.json and args.json.exists():
        parser.error("choose a new path for --json")
    os.environ["PATH"] += os.pathsep + os.pathsep.join([
        os.path.expanduser("~/.cargo/bin"), os.path.expanduser("~/Library/Developer/Blood/bin"),
        "/opt/homebrew/opt/lld@22/bin",
    ])
    langs = ("vela",) if args.vela_only else apps.LANGS
    env = None if args.check else environment(source)
    with tempfile.TemporaryDirectory(prefix="vela-net-") as directory:
        work = Path(directory)
        binaries, builds = {}, {}
        for lang in langs:
            binaries[lang], builds[lang] = build(lang, work, source)
        server_type = socketserver.ThreadingTCPServer if args.fanout else socketserver.TCPServer
        with server_type(("127.0.0.1", 0), Fixture) as server:
            server.streams = 4 if args.fanout else 1
            server.barrier = threading.Barrier(server.streams)
            server.payload, server.fragment = b"", False
            thread = threading.Thread(target=server.serve_forever, args=(.02,), daemon=True)
            thread.start()
            try:
                case = benchmark(server, binaries, builds, args.check)
            finally:
                server.shutdown()
                thread.join(5)
    if args.check:
        return 0
    passed = all(case["vs"][lang]["verdict"] == "win" for lang in apps.STRICT)
    report = {"time_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
              "environment": env, "rounds": apps.ROUNDS, "strict_languages": apps.STRICT,
              "primary_clock": "child_user_plus_system_cpu_ns", "minimum_fraction": apps.MARGIN,
              "per_comparison_alpha": ALPHA, "strict_pass": passed, "cases": {("fanout" if args.fanout else "tcp"): case}}
    apps.display(report)
    if args.json:
        with args.json.open("x") as stream:
            stream.write(json.dumps(report, indent=2) + "\n")
    return 2 if args.strict and not passed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        sys.exit(f"TCP benchmark failed: {error}")
