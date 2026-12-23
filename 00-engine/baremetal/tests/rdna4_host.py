"""Windows HIP and local model test helper for the QEMU-only image. No guest-supplied code."""
from http.client import HTTPConnection, HTTPException
import json
from pathlib import Path
import subprocess
import sys
from threading import Thread
import time


# Only these two requests can start a process. The separate model request
# uses a fixed loopback address and prompt. No guest code or paths.
REQUESTS = {
    b"\x1eR9700:PROBE\r\n": (["--probe"], b"\xa1"),
    b"\x1eR9700:TEST\r\n": ([], b"\xa2"),
}


MODEL_REQUEST = b"\x1eR9700:INFER\r\n"


def infer(diagnostics):
    """Request one deterministic completion from the local llama.cpp server."""
    client = HTTPConnection("127.0.0.1", 18080, timeout=15)
    prompt = "What is 17 plus 25? Reply with just the number."
    try:
        client.request("GET", "/v1/models", headers={"Connection": "close"})
        listing = client.getresponse()
        if listing.status != 200:
            raise ValueError(f"Model list returned HTTP {listing.status}")
        models = json.loads(listing.read(65536))["data"]
        client.close()
        if len(models) != 1:
            raise ValueError("Expected a single local model")
        model = models[0]["id"]
        if not isinstance(model, str) or not model:
            raise ValueError("Missing model ID")
        body = json.dumps({"model": model, "messages": [{"role": "user", "content": prompt}],
                           "temperature": 0, "max_tokens": 24, "stream": False})
        client.request("POST", "/v1/chat/completions", body, {"Content-Type": "application/json", "Connection": "close"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError(f"Model server returned HTTP {response.status}")
        result = json.loads(response.read(65536))
        answer = result["choices"][0]["message"]["content"].strip()
        tokens = result["usage"]["completion_tokens"]
        if result["model"] != model or tokens < 1:
            raise ValueError("Expected a matching model completion with generated tokens")
        if not (len(answer) == 2 and answer.isascii() and answer.isdecimal()):
            raise ValueError("Expected a two-digit model answer")
        print(f"Host {model!r} generated {tokens} tokens. {prompt} -> {answer}", file=diagnostics, flush=True)
        return bytes([0x80 + int(answer)])
    except (OSError, HTTPException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        print(f"Host model request failed: {error}", file=diagnostics, flush=True)
        return b"\xff"
    finally:
        client.close()


def run_test(request, diagnostics):
    args, reply = REQUESTS[request]
    command = [sys.executable, str(Path(__file__).with_name("rdna4_hip.py")), *args]
    try:
        proc = subprocess.run(command, stdin=subprocess.DEVNULL, stdout=diagnostics,
                              stderr=subprocess.STDOUT, timeout=20)
    except (OSError, subprocess.TimeoutExpired) as error:
        print(error, file=diagnostics, flush=True)
        return b"\xaf"
    return reply if proc.returncode == 0 else b"\xaf"


def serve(vm, serial, diagnostics):
    pending = b""
    while chunk := vm.stdout.read1(4096):
        serial.write(chunk)
        serial.flush()
        lines = (pending + chunk).split(b"\n")
        pending = lines.pop()[-128:]
        for line in lines:
            request = line + b"\n"
            if request in REQUESTS or request == MODEL_REQUEST:
                reply = infer(diagnostics) if request == MODEL_REQUEST else run_test(request, diagnostics)
                if vm.poll() is not None:
                    return
                try:
                    vm.stdin.write(reply)
                    vm.stdin.flush()
                except BrokenPipeError:
                    return


def run_vm(args, interactive, model_test=False):
    log = Path("build/rdna4-hip-qemu.log")
    host = Path("build/rdna4-hip-host.log")
    if not interactive:
        args += ["-display", "none", "-no-reboot"]
    with log.open("wb") as serial, host.open("w") as diagnostics, subprocess.Popen(
            args + ["-serial", "stdio"], stdin=subprocess.PIPE, stdout=subprocess.PIPE) as vm:
        worker = Thread(target=serve, args=(vm, serial, diagnostics), daemon=True)
        worker.start()

        def wait_for(expected, start=0):
            deadline = time.monotonic() + 45
            while time.monotonic() < deadline:
                data = log.read_bytes()[start:]
                if expected in data:
                    return
                failures = (b"Host HIP failed", b"Host link unavailable", b"Check host model", b"unexpected answer")
                if vm.poll() is not None or any(marker in data for marker in failures):
                    break
                time.sleep(0.1)
            raise RuntimeError(f"Missing {expected!r}. Check {log} and {host}.")

        try:
            if not interactive:
                wait_for(b"m0> ")
                commands = [
                    (b"gpu", b"QEMU virtual VGA / no Radeon passthrough"),
                    (b"preflight", b"Host HIP ready / AMD Radeon AI PRO R9700"),
                    (b"compute", b"Host HIP PASS / 1024 integers + 1024 RMSNorm floats"),
                    (b"selftest", b"Ring-0 selftest PASS"),
                    (b"shutdown", b"ACPI S5 shutdown"),
                ]
                if model_test:
                    commands.insert(3, (b"infer", b"Host model returned 42 / PASS"))
                for command, result in commands:
                    start = log.stat().st_size
                    vm.stdin.write(command + b"\n")
                    vm.stdin.flush()
                    wait_for(result, start)
                    if command != b"shutdown":
                        wait_for(b"m0> ", start)
            if vm.wait(timeout=None if interactive else 10):
                raise RuntimeError(f"QEMU exited with code {vm.returncode}. See {log}.")
            if not interactive:
                print("QEMU + Windows host HIP PASS")
                if model_test:
                    print("Host model inference PASS")
        finally:
            if vm.poll() is None:
                vm.kill()
            worker.join(timeout=22)
