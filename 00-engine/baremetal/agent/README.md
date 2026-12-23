# Local assistant for the AMD Ring-0 console

Boot the assembly console, ask questions and let a local model choose a
read-only diagnostic check. This works without guest Ethernet or an AMD GPU.

```text
UEFI -> llm.asm at Ring 0 -> m0> prompt and status reports
                                 |
                           COM1 serial link
                                 |
                    Python companion on the host
                                 |
                    127.0.0.1:18080 -> llama.cpp
```

**The model runs on the companion.** In QEMU this is the PC running the VM.
The guest runs without a Linux or Windows kernel. Booting that PC directly
from USB stops its Windows programs, so a physical test needs a separate
companion computer. This image has no GPU initialization, model weights,
HIP bridge or native inference engine.

For a **single-PC USB test** use the separate [onboard CPU model](../standalone/README.md).
It offers narrow diagnostic text generation without a companion and saves
logs to the stick. Run `standalone/recover.py` with `--out` to produce
a plain-text file for `agent/run.py --review`.

## Try it in QEMU

Run commands from `00-engine/baremetal`. Use Python 3.10+, NASM, QEMU
with x86-64 system emulation and 4 MiB x64 OVMF. Put the executables on
PATH. Set `OVMF_CODE` to the firmware code file if it differs from
`/usr/share/OVMF/OVMF_CODE_4M.fd`. On Windows with QEMU's bundled firmware,
use PowerShell for the initial build.

```powershell
$qemu = Split-Path (Get-Command qemu-system-x86_64.exe).Source
$env:OVMF_CODE = Join-Path $qemu 'share\edk2-x86_64-code.fd'
python -m pip install "setuptools<81" pyfatfs==1.1.0 pycdlib
python agent/build.py
```

The build runs two headless QEMU tests without a model. For live chat use
one loaded chat model on a local llama.cpp server. The companion expects
`/v1/models` and `/v1/chat/completions` with grammar support. If no server
is running, start one with your own chat GGUF in another terminal.

```sh
llama-server -m /path/to/chat.gguf --host 127.0.0.1 --port 18080
```

Double-click [start-rdna4-agent.cmd](../start-rdna4-agent.cmd) or run
`python agent/run.py --auto`. Wait for the automatic diagnosis to finish
and the next `m0>` prompt to appear. Click inside the VM and try these
commands.

```text
status
model
ask What is 17 plus 25?
diag Which network adapter did the guest find?
ask Why can I still chat if the guest has no Ethernet?
selftest
forget
shutdown
```

- `python agent/run.py` starts an interactive VM without the first diagnosis.
- `python agent/run.py --port 18084` selects another local model server.
- `python agent/run.py --auto --no-nic` demonstrates chat without Ethernet.
- `python agent/run.py --online-docs` enables `docs gpu` and `docs nic`.
  Only these operator commands retrieve the [AMD GPU table](https://rocm.docs.amd.com/en/latest/reference/gpu-specs.html)
  and [PCI ID list](https://raw.githubusercontent.com/pciutils/pciids/master/pci.ids)
  over HTTPS from the companion. Requests contain no prompts, logs or
  machine-specific queries. Internet lookups are off by default.

The default VM uses an isolated e1000 with DHCP. The assistant image
disables the guest HTTP listener. The existing network drivers do not
support Intel X550 or AX200 Wi-Fi. A missing Navi 48 is normal with
virtual VGA. Use `status`, `pci` and `net` for direct observations.

## What is autonomous

1. The launcher sends one fixed `diag` command at the first prompt. You
   can also issue `diag` with a symptom at any time.
2. The guest reports environment, USB, PCI count, GPU presence and network
   state. The local model may request one extra report from the cached PCI
   table, ACPI addresses or CPU PAT configuration. It can also stop there.
3. The companion scans the full PCI report, keeping only known device names
   so a long inventory cannot hide a supported adapter. It shows these separately
   from model advice. It sends the observations to the model for a reply.
   The guest displays the reply and returns to the prompt.

The model cannot issue shell commands, fetch URLs, change files, flash
firmware, restart the machine or run GPU tests. Its advice can be wrong.
Check the recorded observations before acting. A hang before the prompt
can only be investigated from whatever serial output was captured.

`ask` uses the latest three exchanges and recent boot observations. The
command line accepts 255 printable ASCII characters including the command.
Replies are limited to 1,024 printable characters. `forget` clears companion
chat history. Changing model IDs or starting a new boot also resets chat.

## Logs and recovery

Each launch creates a folder in `build/rdna-agent/logs/`. **The raw
`serial.log` includes typed questions, answers and hardware identifiers.**
Keep secrets out of the console. `events.log` records model identity,
observations requested, timing and errors. These files stay on the companion.
`forget` leaves them intact and does not manage the model server's own logs.

After a hang or shutdown, substitute your session folder below.

```sh
python agent/run.py --review build/rdna-agent/logs/SESSION/serial.log
```

Review reads the last 128 KiB, prints recognized observations and asks the
local model for a summary. It does not replay commands. An intentional INT3
followed by a passing Ring-0 self-test is recorded as a successful check.

If the model is unavailable, check the local port and try `model` again.
The guest allows four seconds for the companion to acknowledge each request
and up to 90 seconds per acknowledged exchange. The protocol uses request
IDs, length and checksum checks, and replies encoded outside the keyboard
character range. COM1 is also an ordinary console. Use a trusted link.

## Verification and fallback

```sh
python agent/test_companion.py
python agent/build.py
python agent/run.py --live-test
python agent/run.py --live-test --no-nic
python agent/run.py --previous --test
```

`make TARGET=amd-rdna4 agent-verify` runs the first two steps.
`make TARGET=amd-rdna4 agent-live-test` also runs the live test with Ethernet.
The live test requires a correct answer of `42` from the running model.
`--test` uses a deterministic fixture and requires no model.

Each build boots the candidate ISO twice, with and without Ethernet. Tests
cover damaged and stale responses, model identification, PCI evidence,
a long reply containing the word `shutdown`, history reset, Ring-0 self-test
and ACPI shutdown. Only a passing candidate replaces the local artifacts
in `build/rdna-agent/`. The previous ISO is kept if its SHA-256 matches
the prior build manifest. After two successful builds you can launch
`python agent/run.py --previous` to try that image. This changes only the
VM image selection. There is no automatic code editing or hardware rollback.

## Future physical test

The assistant image is `build/rdna-agent/EFI/BOOT/BOOTX64.EFI`. Use its own
FAT32 test medium if you later choose to boot it. The existing
[R9700 compute stick](../../../R9700_USB_BOOT.md) has different commands.
Building the assistant leaves that stick alone.

The target needs an enabled 16550-compatible COM1 at `0x3F8`. Confirm
the board connector and voltage levels before attaching a matching serial
link. For two RS-232 ports use a null-modem connection. A USB serial
adapter can go on the companion. The assembly console cannot use a generic
USB serial adapter as COM1. On the second computer start the model, then
run the following before powering on the target. Replace COM5 with the
companion's serial port.

```sh
python -m pip install pyserial
python agent/run.py --serial COM5
```

The companion listens at 115200 8N1. Type `diag` on the target's keyboard.
Physical serial operation and physical Radeon cold boot remain unverified.
