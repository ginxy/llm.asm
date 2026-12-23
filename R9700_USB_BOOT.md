# Boot the R9700 test from a USB stick

[Print the one-page checklist](00-engine/baremetal/drivers/amd_rdna4/R9700-checklist.pdf) or open it on a separate device before shutting down.

Use this guide for the **physical ASUS Pro WS WRX80E-SAGE SE WIFI** with a Threadripper PRO 3955WX and a 32 GiB Radeon AI PRO R9700. The board also has an ASPEED display controller. The test runs directly from UEFI in x86-64 Ring 0, without starting Windows or Linux.

**On the first boot**, reach `m0>`, run `selftest`, `gpu` and `preflight`, photograph the output, then shut down. Save the active `compute` test for a separate cold start. No model runs on this stick. The QEMU-only `infer` command requires the Windows helper and is absent here.

## 1. Check Windows recovery access first

On this workstation, Windows reported Secure Boot enabled and the local EFI file was unsigned. Expect normal Secure Boot policy to reject it. Drive encryption status could not be read from the non-elevated session.

1. Save your work and back up anything important. In Windows, open **System Information** (`msinfo32`) and record BIOS Mode and Secure Boot State. The observed motherboard firmware version was 1901.
2. In **Terminal as administrator**, run `manage-bde.exe -status C:`. If BitLocker or Device Encryption is in use, confirm you can retrieve the matching 48-digit recovery key from another device before changing firmware settings. Keep it private and separate from the USB stick. If you cannot establish encryption status or recovery access, leave the firmware settings alone and use [QEMU](00-engine/baremetal/drivers/amd_rdna4/README.md#test-the-r9700-from-qemu-on-windows) for now.
3. Plan to restore any temporary firmware changes before returning to Windows. On a managed machine, follow the owner's trusted boot policy. Do not clear the TPM, delete Secure Boot keys, or change the storage controller mode.

See Microsoft's [drive status commands](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/manage-bde), [recovery key guidance](https://support.microsoft.com/en-gb/windows/security/encryption/find-your-bitlocker-recovery-key) and [Secure Boot guidance](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/disabling-secure-boot?view=windows-10).

## 2. Prepare the stick in File Explorer

Use an empty, spare USB flash drive with a **FAT32** volume. A small 8 or 16 GB stick is convenient. Check its drive letter, capacity and file system under **This PC > Properties**. Unplug other removable storage to avoid confusion. If it is already FAT32, skip formatting. If necessary, format only the verified empty USB volume as FAT32 in File Explorer. Formatting erases the selected volume. If Windows offers only NTFS or exFAT, use a smaller stick. Leave the computer's internal drives and EFI system partition alone.

From the repository root, open **`00-engine\baremetal\build\R9700-USB.zip`** on the development machine. Extract it to a temporary folder. Copy the contents of that folder to the **root** of the empty USB volume. If the destination already has an `EFI` directory, use a different empty stick. The ZIP is a local build artifact. A fresh clone needs the [native compute build](00-engine/baremetal/drivers/amd_rdna4/README.md#build-locally) and the pinned firmware files.

Compare the root of the stick with this layout. Replace `X:` with the actual USB volume.

```text
X:\
  EFI\
    BOOT\
      BOOTX64.EFI
  LICENSE
  LICENSE.amdgpu
  tinygrad-LICENSE
```

Only `\EFI\BOOT\BOOTX64.EFI` is needed by the firmware. Keep the notices with this copy. The native EFI embeds the GPU firmware components and two tiny test programs. If using the local build folder directly, copy `00-engine\baremetal\build\r9700\EFI` to the USB root. Do not use `r9700-hip` or `amd-rdna4` for this test. No ISO, disk image, ZIP, model weights, QEMU, DLLs, Windows bootloader or installer belong in the boot path. Avoid an extra `r9700` or `EFI` directory above `BOOT`.

**Verify the copy.** In PowerShell at the repository root, change `X` to the actual USB letter. These commands only read files.

```powershell
$usb = 'X'
Get-Volume -DriveLetter $usb | Format-Table DriveLetter, DriveType, FileSystem, Size
$source = '.\00-engine\baremetal\build\r9700\EFI\BOOT\BOOTX64.EFI'
$target = "$($usb):\EFI\BOOT\BOOTX64.EFI"
$original = Get-FileHash -Algorithm SHA256 -LiteralPath $source -ErrorAction Stop
$copy = Get-FileHash -Algorithm SHA256 -LiteralPath $target -ErrorAction Stop
if ($copy.Hash -ne $original.Hash) { throw 'EFI copy mismatch. Stop here.' }
$copy.Hash
```

The tested local file is 2,442,752 bytes. Its SHA-256 is `6D4FB61E9FCB1F43B64E861378E27BEA35B41197C47CCA0AFCB4447E16C52328`. A later rebuild can change the hash. Always compare with the exact trusted build you copied. This check verifies the copy, not the identity of a third-party download.

## 3. Select the USB boot on this ASUS board

1. Safely eject the stick. Use a wired keyboard on a rear USB port, preferably without a hub. Connect a monitor directly to the R9700. Keep access to the motherboard's ASPEED display output if possible. External COM1 recording at **115200 baud, 8N1** is useful if the screen goes blank. A phone photo is enough for the first pass.
2. Save work, close applications and shut down Windows fully. Insert the stick, power on, and press **Delete** or **F2** at the ASUS logo for Setup. Record the original settings before editing them.
3. Keep UEFI boot. Under **Advanced > PCI Subsystem Settings**, verify **Above 4G Decoding = Enabled** and **Re-Size BAR Support = Auto**. The native test needs a full 32 GiB BAR0. The GPU's advertised VRAM size alone does not establish this. Let the guest's `gpu` output confirm it.
4. Prefer a trusted signed build if available. For this unsigned build, if you accept a temporary reduction in boot protection and have checked recovery access in section 1, the ASUS setting is **Boot > Secure Boot > OS Type > Other OS**. Keep the keys intact. Do not enable legacy boot. Save only the intended changes. If your menu differs, consult the board manual before proceeding.
5. Press **F8** at the ASUS logo and select **UEFI** for the flash drive by its name. **Boot Override** in Setup is another one-time choice. Leave Windows Boot Manager as the normal default. If the machine starts Windows, the test has not run. For a true cold start after changing settings, shut down fully first.

See the [ASUS board BIOS manual](https://dlcdnets.asus.com/pub/ASUS/mb/SocketTRX4/Pro_WS_WRX80E-SAGE_SE_WIFI/E18120_PRO_WS_WRX80E-SAGE_SE_WIFI_BIOS_Manual_EM_WEB.pdf) on pages 5, 25, 57 and 60, and [ASUS Secure Boot settings](https://rog.asus.com/support/faq/1044664/).

## 4. First pass with no compute initialization

Expect an AMD RDNA 4 banner, `ExitBootServices OK`, a USB keyboard status line and `m0>`. Enter these commands **one at a time**. Photograph the screen after each one.

| Command | What to look for |
| --- | --- |
| `selftest` | An intentional breakpoint, exception vector 3, followed by `Ring-0 selftest PASS`. This checks the CPU environment. |
| `gpu` | R9700, BAR0/BAR2/BAR5, `AMD IP discovery OK / GC 12.0.1` and `VRAM MiB=32768`. The probe may test and restore one display pixel. |
| `preflight` | `R9700 preflight PASS. No GPU writes issued.` The preflight command checks the layout and idle state without programming the GPU. |
| `shutdown` | Wait for power-off. Photograph any error before intervening. |

A framebuffer outside AMD VRAM may indicate that the ASPEED controller owns the display. Check GPU discovery separately. If `preflight` is unknown, verify the boot file. If the screen mentions **Windows host HIP**, you selected the wrong build. If the device is absent, the BAR is too small, the GPU is busy, any check fails, or the system hangs, **stop**. Save the exact output, including `stage` and `detail`, plus the last visible line. Avoid repeated retries or forcing past a check.

## 5. Optional active test on a second cold start

**This command is experimental and has not been validated on a physical R9700.** It may blank the screen, hang the machine or require a power cycle. It assumes exclusive use of a fixed 2 MiB VRAM region that could overlap firmware-private data. Preflight cannot eliminate that risk. Use a dedicated test window and only proceed if you can tolerate a hard power-off.

Start from power off, select the stick with **F8**, repeat `selftest`, `gpu` and `preflight`, and only after all three succeed enter `compute` **once**. A successful test should print the following line.

```text
R9700 compute PASS / 1024 integers + 1024 RMSNorm floats
```

That would demonstrate direct dispatch and result checking after UEFI handoff on this board. It would not demonstrate standalone model inference. Record the result, `stage`, `detail` and any last `Gxxxxxxxx` serial marker. See the [stage table](00-engine/baremetal/drivers/amd_rdna4/README.md#physical-test-sequence). Use `shutdown` and a full power cycle after any active attempt. If the machine is unresponsive, a forced power-off may be necessary. Do not use a warm reboot as evidence of cold initialization.

## 6. Restore Windows

With power off, remove the stick. Enter Setup first, restore the original firmware settings including Secure Boot, save and start Windows Boot Manager. Check Secure Boot State in `msinfo32` and the drive status again. If Windows requests recovery, use the matching saved key privately. The test requires no permanent boot entry or installation to the internal disk.

The local ZIP contents were checked on a temporary FAT32 volume in QEMU. That test verified the boot path, USB shell, missing-GPU handling, reset and shutdown. It could not test the ASUS firmware, physical USB stick or Radeon.
