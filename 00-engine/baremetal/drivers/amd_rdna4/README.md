# Navi 48 Ring-0 boot

This target boots x86-64 UEFI straight into the shared assembly console. It
uses the display mode and VRAM configuration left by the board firmware.
There is no Linux or Windows kernel, KFD, NVIDIA GSP, model file or ROCm
runtime in the image.

The PCI table covers Radeon AI PRO R9700 (`1002:7551`) and RX 9070 series
(`1002:7550`). The RX 9070 XT is RDNA 4 `gfx1201` with 16 GiB of VRAM.
The discovery tests cover this layout with a synthetic device. Both the
HIP test and native compute command remain restricted to the R9700.
The standard image ends at the `m0>` shell and leaves
the GPU firmware and compute queues alone. A separate [experimental R9700
image](#r9700-compute-experiment) adds a native first-dispatch test.
**Physical cold boot and native GPU submission are unverified.**

The [standalone CPU edition](../../standalone/README.md) embeds a small
neural language model and generates diagnostic text in NASM after handoff.
It can record boot and console output on the USB stick. Use
`make TARGET=amd-rdna4 standalone-verify` or add the native R9700 experiment
with `make TARGET=amd-rdna4 standalone-r9700-verify AMD_FW_DIR=/path/to/amdgpu`.
The latter calls preflight automatically. Active `compute` stays manual.
Native Radeon model inference is still pending.

The separate [local assistant](../../agent/README.md) image adds interactive
`ask` and read-only `diag` commands over COM1. The companion runs the model
and can review a captured boot log after shutdown. Build it with
`make TARGET=amd-rdna4 agent-verify` from `00-engine/baremetal`. The
assistant runs in QEMU with or without Ethernet and leaves GPU initialization
disabled.

The [Windows HIP test](#test-the-r9700-from-qemu-on-windows) boots a separate
image in QEMU. Its guest runs the Ring-0 shell without an OS kernel. The
host OS and AMD driver execute the two GPU programs on the physical card.
A `Host HIP PASS` verifies that route only. The [physical test](#physical-test-sequence)
would instead submit the GPU programs directly from the EFI runtime.

## Build from 00-engine/baremetal

For both the standalone EFI and the separate Linux KFD engine, use
`make -C 00-engine TARGET=amd-rdna4` from the repository root on Linux.
Both files go into `00-engine/bin/amd-rdna4/`. For the EFI alone, use
the commands below from `00-engine/baremetal`.

NASM 2.16+, GNU Make and Bash are enough to build the EFI executable.

```sh
make TARGET=amd-rdna4
# build/amd-rdna4/EFI/BOOT/BOOTX64.EFI
```

On Windows with NASM on PATH, use PowerShell directly.

```powershell
New-Item -ItemType Directory -Force build/amd-rdna4/EFI/BOOT
nasm -Wall -Werror -w-reloc-abs-dword -w-reloc-abs-qword -DGPU_TARGET_GFX1201 -f bin loader.asm -o build/amd-rdna4/EFI/BOOT/BOOTX64.EFI
```

Optional removable media and verification use Python 3.10-3.13. In a virtual
environment install the packaging libraries and the Unicorn test emulator.
The setuptools pin supplies pkg_resources for pyfatfs.

```sh
python -m pip install 'setuptools<81' pyfatfs==1.1.0 pycdlib unicorn
make TARGET=amd-rdna4 media
# build/llm-asm-amd-rdna4-usb.img (unpartitioned FAT16 removable volume)
# build/llm-asm-amd-rdna4.iso     (UEFI El Torito)
```

The equivalent Python entry point is
`python drivers/amd_rdna4/media.py EFI_PATH OUTPUT_PATH`. Add `--iso` for optical media.

## Smoke tests

Install qemu-system-x86_64 and 4 MiB OVMF. Set `OVMF_CODE` to the x64 code
file if it differs from `/usr/share/OVMF/OVMF_CODE_4M.fd`.

- `make TARGET=amd-rdna4 boot` boots the EFI folder directly with TCG.
- `make TARGET=amd-rdna4 verify` builds and boots both media formats,
  checks shell input and a Ring-0 breakpoint, and runs the probe tests.
- On Windows run `python tests/rdna4_probe.py` and
  `python tests/rdna4_boot.py` after building the EFI. The latter also
  accepts `--disk PATH`, `--iso PATH` or `--vga-fixture`.

The QEMU tests use standard VGA. One test matches that adapter in a private
copy to exercise GOP enumeration and rejection of incompatible BARs. The
Unicorn tests run the driver's assembly on synthetic, read-only PCI, MMIO and
16 GiB and 32 GiB VRAM aperture fixtures. Neither test drives a physical Radeon.

## Test the R9700 from QEMU on Windows

No USB stick is needed for this test. The QEMU-only image has a virtual
VGA display. Its shell asks a local helper to run two fixed tests on the
Windows R9700 through HIP. The helper accepts three fixed requests on
the private serial pipe. It checks the GPU, runs local NASM kernels or
asks an existing local server for one model completion.
The VM does not own the card or test PCI initialization.

From `00-engine/baremetal`, with QEMU, NASM and Python on PATH, the
packaging libraries above, AMD HIP 7 and COMGR 3, run the following.
Set `OVMF_CODE` to the x64 OVMF code file when running Python directly.

```sh
make TARGET=amd-rdna4 hip-iso
python tests/rdna4_boot.py --host-hip --interactive
```

On Windows, double-click `start-r9700-compute.cmd` after building the
ISO. It uses QEMU's bundled OVMF if `OVMF_CODE` is unset. Launching the
ISO directly omits the host helper. No AMD firmware download is required
for this test. The launcher selects SDL software display on Windows.

1. At `m0>`, enter `gpu`. Expect `QEMU virtual VGA / no Radeon passthrough`.
2. Enter `preflight`. Look for `Host HIP ready / AMD Radeon AI PRO R9700`.
3. Enter `compute`. Look for `Host HIP PASS / 1024 integers + 1024 RMSNorm floats`.
4. Optionally enter `infer` with a [local server](#test-hosted-model-inference) running.
5. Enter `selftest` and then `shutdown`. Read the guest log in
   `build/rdna4-hip-qemu.log` and the GPU results in `build/rdna4-hip-host.log`.

Use `make TARGET=amd-rdna4 hip-verify` to automate the checks except `infer`.
If HIP fails, check the host log for missing DLLs, NASM or an unexpected
HIP device 0. A guest link timeout requires restarting the launcher.

### Test hosted model inference

The `infer` command sends a fixed arithmetic prompt to a local llama.cpp
server. The QEMU guest has no network device. The Windows helper reads the
single model ID from `127.0.0.1:18080/v1/models` and requests a completion
from `/v1/chat/completions`. It checks the returned model ID and token count,
logs both on the host and returns the two-digit answer over COM1. The
guest compares that number with the sum. It accepts no arbitrary prompts
or server addresses. A server error leaves the shell available. If the
host log reports a timeout, wait for a free inference slot and retry.

The tested server ran Qwen4-35B-A3B UD-Q4_K_M on Vulkan0 (Radeon AI PRO
R9700) with `per_layer_token_embd` on the CPU. An existing llama.cpp server
with a single model on that port can be reused. If needed, start a compatible build
of llama-server in another terminal, with a model that fits available memory.
For example, on the tested R9700 use the first GGUF shard in place of
`MODEL.gguf` and keep both shards together.

```powershell
llama-server.exe -m "MODEL.gguf" --alias qwen4 --host 127.0.0.1 --port 18080 -dev Vulkan0 -ngl 999 -ot per_layer_token_embd=CPU -c 4096 --reasoning-budget 0
```

Run `infer` in the shell or run
`python tests/rdna4_boot.py --host-hip --model-test` from the host for
the automated sequence, including the two R9700 HIP checks.
The expected reply is `Host model returned 42 / PASS`. Qwen4 generated
four tokens on the tested system. Nemotron Labs Cascade 3 30B A3B
(`cascade-fast`) returned the same result with three tokens. This checks one hosted completion. It does not exercise native
GPU initialization, standalone model loading or an interactive chat.

## See the boot screen in a virtual machine

From `00-engine/baremetal`, after building the ISO, run

```sh
python tests/rdna4_boot.py --iso build/llm-asm-amd-rdna4.iso --interactive
```

On Windows, put the QEMU directory on PATH and set `$env:OVMF_CODE` to
the bundled `share/edk2-x86_64-code.fd`. This uses a fresh firmware image
and emulated USB keyboard. No physical disk or GPU is attached. A normal
boot shows the Ring-0 banner, USB status, a missing Navi 48 message,
offline network status and the `m0>` prompt. Try `selftest` and then
`shutdown`. The serial log goes to `build/rdna4-qemu.log`.

Use `--capture` in place of `--interactive` for an automated run with
PS/2 disabled. It types commands through the USB keyboard, saves
`build/rdna4-boot.png` and `build/rdna4-test.png` from QEMU's display,
reboots using the UEFI runtime service, checks for a second shell with USB
input, then verifies ACPI shutdown. Requires a PNG-capable QEMU build.
Automated runs log to `build/rdna4-test.log`. Interactive ISO boots use
a private copy, so a rebuild can safely run alongside the VM.

Testing PCI discovery against a physical R9700 inside a VM requires
assigning the actual device to the guest, for example with Linux KVM
and VFIO on a dedicated host. Firmware, PCI resource allocation and
device power state can differ from a physical power-on. A full cold
boot still needs the machine's own UEFI and a powered-off start.

## On a dedicated machine

Use an AVX-capable x86-64 CPU with UEFI GOP, ACPI MCFG, Above 4G decoding
and full-size Resizable BAR. Use a firmware policy that permits locally
built EFI executables. Copy the EFI folder onto a spare FAT32 USB volume
and select its UEFI entry in the one-time boot menu. This does not require
installing a boot entry or overwriting an OS disk.

1. Connect a display to the Radeon and make it the firmware display if
   possible. The loader prefers an active GOP within the first matching
   Radeon BAR0 and otherwise retains the default GOP. COM1 mirrors the console.
2. After `ExitBootServices`, look for `AMD IP discovery OK / GC 12.0.1`,
   VRAM size in MiB, and the register bases. An absent optional IP reports
   zero. The GPU command checks one console pixel and restores it only if
   the framebuffer lies in that card's VRAM. A BMC scanout is reported separately.
3. At `m0>`, run `pci`, `gpu`, `pat` and `selftest`. The last command
   intentionally reports exception vector 3 and should return to the prompt
   with `Ring-0 selftest PASS`. It tests the CPU and console independently
   of GPU discovery. Save COM1 output for bring-up. Use `shutdown` to exit.

The probe reads RCC_CONFIG_MEMSIZE through BAR5 and snapshots 10 KiB at
VRAM end minus 64 KiB. It checks the binary and IP table checksums and bounds
before reporting hardware blocks. It never enables bus mastering on the GPU,
writes doorbells or resets the card. A missing board, limited aperture or
invalid table leaves the shell available.

Register and format references include [AMD discovery.h](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/amd/include/discovery.h),
[amdgpu discovery](https://github.com/torvalds/linux/blob/master/drivers/gpu/drm/amd/amdgpu/amdgpu_discovery.c)
and [tinygrad's AMD discovery routine](https://github.com/tinygrad/tinygrad/blob/master/tinygrad/runtime/support/am/amdev.py).

## R9700 compute experiment

This optional build is for a dedicated, cold-booted 32 GiB Radeon AI PRO
R9700. It expects GC 12.0.1, MMHUB 4.1.0, NBIF 6.3.1, MP0 and MP1 14.0.2,
and SDMA 7.0.0 or 7.0.1. The version and register checks are conservative.
Actual discovery records, firmware state and reserved VRAM on a specific
board need physical validation. A mismatch stops the experiment.

### Build locally

From `00-engine/baremetal`, point `AMD_FW_DIR` at the uncompressed
`amdgpu` directory of [linux-firmware at the pinned revision](https://gitlab.com/kernel-firmware/linux-firmware/-/tree/0a6871b19abf5d6e024b5d208b101ae53e7fa0de/amdgpu).
The exact nine filenames and SHA-256 digests are in [firmware.py](firmware.py).
It checks every digest before using the component offsets. The two SDMA
images allow selection by the chip's discovery record. AMD firmware is
excluded from Git and embedded only in the locally generated compute media.
Keep the AMD firmware terms with any copies of the firmware.

```sh
make TARGET=amd-rdna4 compute AMD_FW_DIR=/path/to/linux-firmware/amdgpu
make TARGET=amd-rdna4 compute-verify AMD_FW_DIR=/path/to/linux-firmware/amdgpu
```

The output files are `build/r9700/EFI/BOOT/BOOTX64.EFI`,
`build/llm-asm-r9700-compute.iso` and `build/llm-asm-r9700-compute-usb.img`.
The regular `make TARGET=amd-rdna4 verify` needs no AMD firmware.

### Test boundaries

- QEMU starts both media types, checks that the two commands decline to
  run with standard VGA, and exercises the shell, USB keyboard and reset.
- Unicorn runs the NASM control flow against synthetic discovery records,
  MMIO and VRAM. The fixture checks firmware selection, page entries, queue
  addresses, packets, results and error handling. The CPU regenerates RMSNorm
  inputs by index and checks both input buffers after dispatch. Every output
  starts as a NaN so a skipped write fails even where zero is expected.
  Fixtures include clobbered inputs and an unwritten zero. The simulator supplies the responses
  and result vectors itself. It cannot establish hardware compatibility.
- On Windows with NASM, AMD HIP 7 and COMGR 3, run
  `python tests/rdna4_hip.py` from the same directory. It uses the installed
  AMD driver on device 0, wraps the same NASM kernels in loadable code
  objects and compares both outputs against CPU references. This tests the
  GPU instructions independently of native device initialization.

### Physical test sequence

The [R9700 USB boot guide](../../../../R9700_USB_BOOT.md) covers the ASUS WRX80 machine, Secure Boot, recovery access, FAT32 layout, copy verification and the two test passes.

**The active command may hang the card or the machine, blank the display,
or require a full power cycle.** Save work first and use a dedicated test
system with COM1 capture if possible. Use a spare FAT32 USB stick. Copy the
**EFI folder** from `build/r9700/` to its root so the stick contains
`EFI/BOOT/BOOTX64.EFI`. The `r9700-hip` folder is for QEMU only.
Avoid overwriting an existing EFI folder. No installer or disk imaging
tool is needed for this file copy. Power off, then select the USB stick's
UEFI entry from the one-time boot menu. Leave the host OS drives untouched.

1. Run `selftest`, `gpu`, then `preflight`. The last command performs the
   compute checks without writing GPU registers or allocating GPU memory.
   Record the entire output, including any stage and detail fields.
2. Only after `R9700 preflight PASS`, use `compute` to attempt one native
   initialization. The command repeats the checks. It assumes exclusive use
   of a 2 MiB VRAM range starting 256 MiB below the end of the card. It
   checks GOP overlap, but cannot prove the absence of private firmware
   allocations. It refuses an existing PSP ring or enabled VMID 0.
3. The driver stages signed PSP and IP components, initializes the SMU,
   sets up GPUVM and a single MEC queue, and rings BAR2 doorbell 3.
   It uses local VRAM and polling. No host DMA buffers, interrupts, MES
   scheduler, or model weights are configured. The expected successful
   result is `R9700 compute PASS / 1024 integers + 1024 RMSNorm floats`.
4. Save the serial log. Use `shutdown` and power cycle after the active
   test. The driver leaves the queue configured and prevents another
   attempt in that session. A timeout does not undo hardware changes.

COM1 emits a G followed by eight hexadecimal digits before each active stage.
Stages are hexadecimal. The detail field contains the last observed
value on most failures.

| Stage | Meaning |
| --- | --- |
| 400000 + hardware ID | Discovery check. Detail packs revision, minor, major from high to low byte. |
| 500000 through 500004 | Apertures, existing PSP ring, MMVM, GCVM, PSP readiness |
| 1 through 3 | Local page tables and MMHUB, PSP bootloader, PSP ring |
| 060000 + type, 200000, 210000 | Load IP firmware, load TOC, autoload RLC |
| 300000 + message | SMU handshake |
| 4, 5, 6 | Graphics initialization, queue setup, completion fence |
| 7 | CPU output comparison. A failure reports the first incorrect index. |

The driver follows [tinygrad's AMD initialization sequence](https://github.com/tinygrad/tinygrad/blob/7fddbdc19be8cb303b821841280d72b9785f3961/tinygrad/runtime/support/am/ip.py)
and [firmware parser](https://github.com/tinygrad/tinygrad/blob/7fddbdc19be8cb303b821841280d72b9785f3961/tinygrad/runtime/support/am/amdev.py).
See [tinygrad-LICENSE](tinygrad-LICENSE). The runtime is entirely NASM.
