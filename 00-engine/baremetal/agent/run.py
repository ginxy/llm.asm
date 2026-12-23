"""Run the assembly console in QEMU, or connect a second PC to its COM1."""
import argparse
from datetime import datetime
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from threading import Thread
import time

from companion import Companion, LocalModel, FAILURES, packet

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build" / "rdna-agent"
LOGS = BUILD / "logs"


class Fixture:
    """Only selected by --test. Exercises both diagnostic rounds without a model."""
    last_tokens = 0

    def identify(self):
        return "TEST FIXTURE"

    def complete(self, model, messages, select=False):
        if select:
            return "pci"
        if "Diagnose using" in messages[0]["content"]:
            if "1234:1111 QEMU virtual VGA" not in messages[-1]["content"]:
                raise ValueError("Missing guest PCI evidence")
            return "Fixture received PCI evidence"
        return "Fixture reply\r\nshutdown\r\n" + "Z" * 1200


def session_dir():
    LOGS.mkdir(parents=True, exist_ok=True)
    path = LOGS / datetime.now().strftime("%Y%m%d-%H%M%S-%f")
    path.mkdir(mode=0o700)
    print("Session log", path, flush=True)
    return path


def serve(read, send, folder, model, online=False):
    with (folder / "serial.log").open("wb", buffering=0) as serial, \
            (folder / "events.log").open("w", encoding="utf8") as events:
        def event(msg):
            print(datetime.now().isoformat(timespec="seconds"), msg, file=events, flush=True)

        agent = Companion(model, event, online)
        try:
            while chunk := read():
                serial.write(chunk)
                agent.feed(chunk, send)
        except (BrokenPipeError, OSError) as exc:
            event(f"Transport closed: {exc}")
        finally:
            event("Session ended")


def exercise(vm, log, live, ethernet):
    def wait(marker, start=0):
        limit = time.monotonic() + (185 if live else 35)
        while time.monotonic() < limit:
            data = log.read_bytes()[start:] if log.exists() else b""
            if marker in data:
                return data
            if vm.poll() is not None or b"M0 ERROR" in data:
                break
            time.sleep(0.08)
        raise RuntimeError(f"Missing {marker!r}. Check {log}")

    boot = wait(b"m0> ")
    for message in (b"ExitBootServices OK", b"USB: xHCI HID input ready",
                    b"Local assistant via COM1", b"(DHCP)" if ethernet else b"offline mode"):
        if message not in boot:
            raise RuntimeError(f"Missing {message!r} in {log}")
    if b"Bearer " in boot or b":8080" in boot:
        raise RuntimeError("Unexpected HTTP service banner")
    checks = [
        ("model", b"Companion model / "),
        ("diag inspect the PCI network adapter", b"Collecting network status" if live
         else b"Fixture received PCI evidence"),
        ("ask What is 17 plus 25? Answer only with the number.", b"42" if live
         else b"Fixture reply shutdown ZZZ"),
        ("forget", b"Conversation cleared"),
        ("selftest", b"Ring-0 selftest PASS"),
    ]
    if not live:
        checks.insert(0, ("docs nic", b"Assistant reply rejected"))
    for cmd, expected in checks:
        offset = log.stat().st_size
        for ch in cmd.encode() + b"\n":
            vm.stdin.write(bytes([ch]))
            vm.stdin.flush()
            time.sleep(0.012)
        data = wait(b"m0> ", offset)
        if (expected not in data or b"unavailable or busy" in data
                or (b"reply rejected" in data and cmd != "docs nic")):
            raise RuntimeError(f"{cmd} failed. Check {log}")
        if cmd.startswith(("diag", "ask")):
            answer = data.partition(b"Assistant / ")[2].split(b"\r")[0]
            if not live and cmd.startswith("ask") and (len(answer) != 1024 or not answer.endswith(b"...")):
                raise RuntimeError(f"Truncated response. Check {log}")
            if not answer or (live and cmd.startswith("ask") and answer.strip() != b"42"):
                raise RuntimeError(f"Unexpected model reply. Check {log}")
        print(cmd.split()[0], "PASS", flush=True)
    vm.stdin.write(b"shutdown\n")
    vm.stdin.flush()
    wait(b"ACPI S5 shutdown")
    if vm.wait(timeout=12):
        raise RuntimeError("QEMU shutdown failed")


def run_vm(iso, model, *, test=False, live=False, ethernet=True, auto=False, online=False):
    sys.path.insert(0, str(ROOT / "tests"))
    from rdna4_vm import qemu_args

    interactive = not (test or live)
    if not iso.is_file():
        raise SystemExit(f"Missing {iso}. Build the agent target first.")
    folder = session_dir()
    log = folder / "serial.log"
    with tempfile.TemporaryDirectory() as tmp:
        disk = Path(tmp) / "agent.iso"
        shutil.copyfile(iso, disk)
        drive = f"media=cdrom,readonly=on,file={disk}"
        args = qemu_args(tmp, drive, interactive=interactive, ethernet=ethernet)
        args += ["-name", "llm.asm - Local assistant", "-serial", "stdio"]
        if not interactive:
            args += ["-display", "none", "-no-reboot"]
        with subprocess.Popen(args, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as vm:
            def send(data):
                if test and data.startswith(b"\x81"):
                    if b"Online references disabled" in bytes(x & 127 for x in data):
                        # Corrupt one checksum byte to exercise the guest rejection path.
                        data = data[:-2] + bytes([data[-2] ^ 1]) + data[-1:]
                    elif b"Companion model /" in bytes(x & 127 for x in data):
                        # Stale replies must be discarded while waiting for the right tag.
                        tag = b"00000000" if data[1:9] != bytes([0xB0])*8 else b"11111111"
                        data = packet(tag, "=", "stale reply") + data
                # Windows stdio can overrun the emulated 16-byte UART FIFO.
                for i in range(0, len(data), 8):
                    vm.stdin.write(data[i:i+8])
                    vm.stdin.flush()
                    if i + 8 < len(data):
                        time.sleep(0.004)

            worker = Thread(target=serve, args=(lambda: vm.stdout.read1(4096), send, folder, model, online), daemon=True)
            worker.start()
            try:
                if interactive:
                    if auto:
                        deadline = time.monotonic() + 45
                        while vm.poll() is None and time.monotonic() < deadline:
                            if log.exists() and log.read_bytes().endswith(b"m0> "):
                                send(b"diag\n")
                                break
                            time.sleep(0.05)
                    if vm.wait():
                        raise RuntimeError(f"QEMU failed. Check {log}")
                else:
                    exercise(vm, log, live, ethernet)
            finally:
                if vm.poll() is None:
                    vm.kill()
                worker.join(timeout=2)


def physical(port, model, online):
    try:
        import serial
    except ImportError:
        raise SystemExit("Install pyserial on the companion PC: python -m pip install pyserial")
    with serial.Serial(port, 115200, timeout=0.2, write_timeout=3) as uart:
        def read():
            while True:
                chunk = uart.read(max(1, min(4096, uart.in_waiting)))
                if chunk:
                    return chunk

        def send(data):
            # Pace 8-byte bursts so a polled 16-byte 16550 RX FIFO cannot overrun.
            for i in range(0, len(data), 8):
                uart.write(data[i:i+8])
                uart.flush()
                if i + 8 < len(data):
                    time.sleep(0.004)

        serve(read, send, session_dir(), model, online)


def review(path, model):
    # Replay observations only. Recorded protocol frames cannot request actions.
    agent = Companion(model, lambda _: None)
    with path.open("rb") as src:
        offset = max(0, path.stat().st_size - 131072)
        src.seek(offset)
        if offset > 0:
            src.readline()  # discard partial mid-line prefix after a tail seek
        for line in src:
            agent.observe(line)
    if not agent.facts:
        raise SystemExit("No recognized diagnostics in the selected log.")
    print("Recorded observations")
    for fact in dict.fromkeys(agent.facts):
        print(" ", fact)
    answer = agent.answer(b"00000000", "Summarize only the recorded results. End at the last recorded stage.", review=True)
    print("Model advice /", bytes(x & 127 for x in answer[10:-5]).decode())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--serial", metavar="PORT", help="Real 115200 8N1 link from another machine")
    mode.add_argument("--review", type=Path, help="Analyze a captured serial log without starting a VM")
    mode.add_argument("--test", action="store_true", help="QEMU protocol smoke test with a fixture")
    mode.add_argument("--live-test", action="store_true", help="QEMU test with the actual local model")
    mode.add_argument("--auto", action="store_true", help="Run one diagnosis at the first QEMU prompt")
    parser.add_argument("--online-docs", action="store_true", help="Enable operator-only AMD and PCI reference lookups")
    parser.add_argument("--port", type=int, default=18080, help="Loopback llama.cpp port")
    parser.add_argument("--no-nic", action="store_true", help="Boot without the isolated e1000")
    parser.add_argument("--previous", action="store_true", help="Boot the last verified fallback ISO")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("Invalid TCP port")
    if (args.serial or args.review) and (args.no_nic or args.previous):
        parser.error("--no-nic and --previous apply only to QEMU")
    model = Fixture() if args.test else LocalModel(args.port)
    if args.serial:
        try:
            physical(args.serial, model, args.online_docs)
        except OSError as exc:
            raise SystemExit(f"Cannot connect to {args.serial}: {exc}") from None
    elif args.review:
        try:
            review(args.review, model)
        except FAILURES as exc:
            raise SystemExit(f"Cannot review this log: {exc}") from None
    else:
        run_vm(BUILD / ("previous.iso" if args.previous else "console.iso"), model,
               test=args.test, live=args.live_test, ethernet=not args.no_nic,
               auto=args.auto, online=args.online_docs and not args.test)


if __name__ == "__main__":
    main()
