# Standalone AMD console with a CPU model and USB logs

This image runs a small diagnostic language model on the x86-64 CPU after
`ExitBootServices`. It needs no OS kernel, companion, network, GPU compute,
external model file or installed runtime. The same boot exercises USB,
the CPU, Radeon discovery and networking. The R9700 edition also performs
a read-only preflight. Active GPU initialization requires a separate
operator command.

## First test

Follow the [USB boot guide](../../../R9700_USB_BOOT.md) and wait for the
`m0>` prompt. A typical successful recording includes these lines.

```text
ExitBootServices OK
USB: xHCI HID input ready
Log / M0xxxxxx.LOG / USB checkpoints active
Ring-0 selftest PASS
Onboard CPU model / 33504 FP32 parameters / NASM / no server
CPU > I run on the CPU in assembly. My small diagnostic model is inside the EFI image.
CPU inference PASS / greedy decoding
```

The CPU self-test deliberately issues INT3. Vector 3 followed by PASS is
expected. The generated token sequence must match a reference fingerprint
for inference to pass. Check `log` again before shutdown. A missing Radeon
is normal on QEMU virtual VGA. If a physical GPU is missing, capture the log
and stop before active testing.

| At the prompt | Result |
| --- | --- |
| `model` | Show where the network runs and its parameter count |
| `infer` | Repeat deterministic CPU generation and verify the token sequence |
| `ask boot`, `ask keyboard`, `ask gpu`, `ask logs` | Generate guidance for a single topic |
| `diag` | Report network status and use detected PCI, keyboard and link state to select diagnostic prompts |
| `log` | Show the current filename and whether post-handoff recording is active |
| `ls`, `cat <file>` | Read-only FAT32 root directory listing and 8.3 text viewer (for example `cat GUIDE.TXT`) |
| `clear` | Clear the console viewport (`Up`/`Down` arrows recall recent commands) |
| `gpu`, `net`, `selftest` | Repeat hardware checks |
| `preflight` | R9700 edition only. Inspect prerequisites without programming the GPU |
| `shutdown` | Save the final checkpoint and request ACPI power-off |

## What the model can do

[train.py](train.py) uses NumPy on the build machine to train a conditional
next-word network with 33,504 FP32 parameters on 12 short diagnostic examples.
The 85 recognized input words and 120 output tokens are defined by this
corpus. [model.inc](model.inc) tokenizes ASCII, averages known input
embeddings, adds the previous token and position embeddings, applies a
96-unit ReLU layer, and computes all logits using SSE. Greedy decoding
feeds each generated word back until EOS or 24 steps.

This is a narrow inference test. Expect familiar answers from the training
examples. Mixed topics can generate nonsense and unknown words are ignored.
The model cannot run commands, edit code or reason about arbitrary failures.
Use the [companion](../agent/README.md) for open-ended chat and log analysis.
Neither edition runs a large language model on the Radeon.

## Build and verify

From `00-engine/baremetal`, install Python 3.10+, NumPy, NASM, GNU Make,
QEMU and 4 MiB OVMF. Follow the [AMD build instructions](../drivers/amd_rdna4/README.md)
for the firmware path and OVMF settings. The first target needs no AMD blobs.

```sh
python -m pip install numpy unicorn "setuptools<81" pyfatfs==1.1.0
make TARGET=amd-rdna4 standalone-verify
make TARGET=amd-rdna4 standalone-r9700-verify AMD_FW_DIR=/path/to/linux-firmware/amdgpu
```

Copy the selected EFI folder and the marker to the root of an appropriate
FAT32 USB test drive. Keep the applicable license files with the image.

| File under `build/standalone/` | Purpose |
| --- | --- |
| `EFI/BOOT/BOOTX64.EFI` | Standard CPU model and discovery |
| `r9700/EFI/BOOT/BOOTX64.EFI` | Same features plus pinned R9700 firmware and the optional compute experiment |
| `M0LOG.ON` | Opt in to recording. First eight ASCII bytes must be `M0TRACE1` |
| `GUIDE.TXT` | Plain-text on-device boot checklist readable via `cat GUIDE.TXT` |

[test_hardware.py](test_hardware.py) runs the assembled code in Unicorn
with a stuck timer, unavailable USB registers, controller startup and
shutdown timeouts, temporary and persistent storage errors, and fragmented
or invalid FAT chains. Run `make TARGET=amd-rdna4 standalone-checks` for
these tests and the recovery tests without starting QEMU.

[test_boot.py](test_boot.py) boots a disposable MBR FAT32 USB device on
Q35/OVMF, checks every training topic, reads the saved transcript, boots
again with PS/2 disabled, types over USB HID and checks that the previous
file is unchanged. It also tests missing opt-in and externally modified
sectors. The R9700 suite requires an automatic preflight refusal on
virtual VGA, verifies that refusal in the saved log and checks the manual
preflight command. Both suites reject unexpected active compute markers.
No physical disk, passthrough GPU or model server is used.

[test_coldstart.py](test_coldstart.py) captures the live workstation's ACPI
tables (`FACP`, `MCFG`, `IVRS`, `DSDT`), 64-bit R9700 ReBAR apertures, multi-xHCI
controller layout and USB descriptors (or a deterministic WRX80+R9700 fixture
with `--offline`), runs the assembled `BOOTX64.EFI` routines against that twin
in Unicorn, verifies `--usb X:/` when mounted, and boots a 3-controller
split-xHCI QEMU VM (`i8042=off`) where keyboard and storage sit on separate
PCIe xHCI controllers.

## Recover a session

From the repository root, substitute the current USB drive letter.

```powershell
python 00-engine/baremetal/standalone/recover.py X:/
python 00-engine/baremetal/standalone/recover.py X:/M0ABCDEF.LOG --out 00-engine/baremetal/build/recovered
```

The first command prints selected observations for each boot. The second
extracts a plain-text transcript without overwriting an existing export.
If a damaged or truncated recording fails that check, try
`python 00-engine/baremetal/standalone/recover.py X:/M0ABCDEF.LOG --salvage --out 00-engine/baremetal/build/recovered`.
The reader stops at the first missing, short or mismatched sector and labels
the recovered prefix `.partial.txt`. An unreadable first sector leaves no
prefix. Headers identify the boot and sector order. They cannot verify
the text inside a sector or detect every torn write.

The optional [companion review](../agent/README.md) accepts that text file.
**Logs include console input, hardware identifiers and addresses.** Avoid
secrets. Review the file before sharing. No dump of RAM, model weights or
other USB files is collected. Remove the marker to disable future recording.

### Recording limits

- [UEFI file services](https://uefi.org/specs/UEFI/2.10/13_Protocols_Media_Access.html)
  create a new 128 KiB file on the boot volume. Firmware snapshots precede
  PCI discovery and the final memory-map transaction. No EFI file calls
  occur after handoff.
- [storage.inc](storage.inc) uses xHCI and [USB Bulk-Only Transport](https://www.usb.org/sites/default/files/usbmassbulk_10.pdf)
  to locate the same file. Use a direct USB 2 high-speed or USB 3 port, a
  single BOT drive with 512-byte sectors, FAT32 on the first MBR partition
  (0B/0C) or an unpartitioned FAT32 disk. Multiple PCIe xHCI controllers are
  supported simultaneously, so the keyboard and USB stick may sit on different
  xHCI controllers. GPT and UAS-only devices are unsupported. Disconnect
  unrelated USB storage where possible.
- The native driver walks the FAT chain read-only. Every changed sector must
  match the entire prior snapshot, including boot stamp and sector number,
  immediately before writing. Each write is read back. A mismatch stops
  recording. Leave the drive connected throughout. The stamps detect mix-ups
  and are not authentication or a guarantee against hardware failure.
  A controller with unverified register ranges is skipped. Storage detection
  retries briefly after reset, including when the keyboard is already ready.
  Before recording, the driver checks the partition and FAT32 volume limits,
  the selected FAT and the end of the allocated file chain.
- The first 120 KiB of console text fits. Checkpoints follow USB startup,
  self-test, model generation, GPU discovery, preflight and each completed
  command. Active compute stage markers and fatal exceptions trigger
  best-effort saves. Normal shutdown also requests a device cache flush.
  A sudden hang or power loss can lose the latest output. Failures before
  the first firmware save can leave an empty file or no file.
- `RAM only` means no usable firmware snapshot. `firmware snapshot only`
  means USB recording did not take over. Phase 0 indicates no usable
  controller or storage interface, 1 device readiness, 2 partition lookup,
  3 FAT32 geometry, 4 directory search and 5 cluster mapping. A checkpoint
  can fail after updating only part of the file. Photograph the
  screen or use COM1 at 115200 8N1 when recording is unavailable.
