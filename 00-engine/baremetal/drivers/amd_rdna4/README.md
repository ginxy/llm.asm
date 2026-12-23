# Navi 48 Ring-0 boot

This target boots x86-64 UEFI straight into the shared assembly console. It
uses the display mode and VRAM configuration left by the board firmware.
There is no Linux or Windows kernel, KFD, NVIDIA GSP, model file or ROCm
runtime in the image.

The PCI table covers Radeon AI PRO R9700 (`1002:7551`) and RX 9070 series
(`1002:7550`). **Experimental, tested with emulation only.** The current
endpoint is the `m0>` shell. The driver does not start the PSP, SMU, MES,
MEC or SDMA firmware, install GPUVM mappings, submit compute work or run
Qwen. Those steps and native gfx1201 kernels remain necessary for parity
with the NVIDIA inference OS.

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
32 GiB VRAM aperture fixtures. Neither test drives a physical Radeon.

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
