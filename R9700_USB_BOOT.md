# Boot the R9700 test from a USB stick

[Print the one-page checklist](00-engine/baremetal/drivers/amd_rdna4/R9700-checklist.pdf) or open it on a separate device before shutting down.

Use this guide for the **physical ASUS Pro WS WRX80E-SAGE SE WIFI** with a Threadripper PRO 3955WX and a 32 GiB Radeon AI PRO R9700. The board also has an ASPEED display controller. The test runs directly from UEFI in x86-64 Ring 0, without starting Windows or Linux.

**On the first boot**, let the automatic sequence finish, type `log`, try
`ask boot` and use `shutdown`. The [standalone R9700 edition](00-engine/baremetal/standalone/README.md)
runs a small diagnostic model on the CPU, checks GPU discovery and preflight,
and records USB checkpoints. No second computer or model server is needed.
Active GPU initialization stays manual. The older compute-only image has no
onboard model or USB logging.

## 1. Check Windows recovery access first

On this workstation, Windows reported Secure Boot enabled and the local EFI file was unsigned. Expect normal Secure Boot policy to reject it. Drive encryption status could not be read from the non-elevated session.

1. Save your work and back up anything important. In Windows, open **System Information** (`msinfo32`) and record BIOS Mode and Secure Boot State. The observed motherboard firmware version was 1901.
2. In **Terminal as administrator**, run `manage-bde.exe -status C:`. If BitLocker or Device Encryption is in use, confirm you can retrieve the matching 48-digit recovery key from another device before changing firmware settings. Keep it private and separate from the USB stick. If you cannot establish encryption status or recovery access, leave the firmware settings alone and use [QEMU](00-engine/baremetal/drivers/amd_rdna4/README.md#test-the-r9700-from-qemu-on-windows) for now.
3. Plan to restore any temporary firmware changes before returning to Windows. On a managed machine, follow the owner's trusted boot policy. Do not clear the TPM, delete Secure Boot keys, or change the storage controller mode.

See Microsoft's [drive status commands](https://learn.microsoft.com/en-us/windows-server/administration/windows-commands/manage-bde), [recovery key guidance](https://support.microsoft.com/en-gb/windows/security/encryption/find-your-bitlocker-recovery-key) and [Secure Boot guidance](https://learn.microsoft.com/en-us/windows-hardware/manufacture/desktop/disabling-secure-boot?view=windows-10).

## 2. Prepare the stick in File Explorer

Use an empty, spare USB flash drive with a **FAT32** volume. A small 8 or 16 GB stick is convenient. Check its drive letter, capacity and file system under **This PC > Properties**. Unplug other removable storage to avoid confusion. If it is already FAT32, skip formatting. If necessary, format only the verified empty USB volume as FAT32 in File Explorer. Formatting erases the selected volume. If Windows offers only NTFS or exFAT, use a smaller stick. Leave the computer's internal drives and EFI system partition alone.

For a prepared stick, verify the layout below and skip copying if it
already matches. To prepare a new empty stick, extract the local
`00-engine/baremetal/build/R9700-Standalone-USB.zip` to its root.
On a fresh clone use the [standalone R9700 build](00-engine/baremetal/standalone/README.md#build-and-verify)
with the [pinned firmware](00-engine/baremetal/drivers/amd_rdna4/README.md#build-locally).
Copy the EFI directory from `build/standalone/r9700/` and `M0LOG.ON`
from `build/standalone/`. Keep the license notices. For native logging
use a single BOT stick with 512-byte logical sectors on the first MBR
FAT32 partition or a FAT32 disk without a partition table. Attach the
keyboard and drive to the same xHCI controller, preferably adjacent rear
ports. Disconnect unrelated USB storage.

Compare the root of the stick with this layout. Replace `X:` with the actual USB volume.

```text
X:\
  EFI\
    BOOT\
      BOOTX64.EFI
  M0LOG.ON
  GUIDE.TXT
  LICENSE
  LICENSE.amdgpu
  tinygrad-LICENSE
  R9700-checklist.pdf
```

The EFI includes CPU weights, AMD firmware and two test programs.
The marker's first eight ASCII bytes are `M0TRACE1`. Without it, there is
no persistent transcript. No ISO, ZIP, Windows executable or separate
weights are needed on the stick. To compare with the exact local build,
run these commands from the repository root.

```powershell
$usb = 'X'
Get-Volume -DriveLetter $usb | Format-Table DriveLetter, DriveType, FileSystem, Size
$source = '.\00-engine\baremetal\build\standalone\r9700\EFI\BOOT\BOOTX64.EFI'
$target = "$($usb):\EFI\BOOT\BOOTX64.EFI"
$original = Get-FileHash -Algorithm SHA256 -LiteralPath $source -ErrorAction Stop
$copy = Get-FileHash -Algorithm SHA256 -LiteralPath $target -ErrorAction Stop
if ($copy.Hash -ne $original.Hash) { throw 'EFI copy mismatch. Stop here.' }
$copy.Hash
```

Compare against the local build you trust. Rebuilding the model or changing
the assembly can change the checksum. A matching hash verifies the copy.

To run an automated pre-reboot cold-start check against your workstation's live
ACPI tables, 64-bit PCI BARs, xHCI controller topology and prepared USB stick
(plus a 3-controller split-xHCI QEMU cold boot of the stick's boot files), run:

```powershell
python 00-engine/baremetal/standalone/test_coldstart.py --usb "$($usb):/"
```

This verifies the software path, USB layout and firmware tables from Windows.
Actual motherboard UEFI handoff and untouched cold R9700 silicon state still
require the powered-off boot below.

## 3. Select the USB boot on this ASUS board

1. Safely eject the stick. Use a wired keyboard on a rear USB port, preferably without a hub. Connect a monitor directly to the R9700. Keep access to the motherboard's ASPEED display output if possible. External COM1 recording at **115200 baud, 8N1** is useful if the screen goes blank. A phone photo is enough for the first pass.
2. Save work, close applications and shut down Windows fully. Insert the stick, power on, and press **Delete** or **F2** at the ASUS logo for Setup. Record the original settings before editing them.
3. Keep UEFI boot. Under **Advanced > PCI Subsystem Settings**, verify **Above 4G Decoding = Enabled** and **Re-Size BAR Support = Auto**. The native test needs a full 32 GiB BAR0. The GPU's advertised VRAM size alone does not establish this. Let the guest's `gpu` output confirm it.
4. Prefer a trusted signed build if available. For this unsigned build, if you accept a temporary reduction in boot protection and have checked recovery access in section 1, the ASUS setting is **Boot > Secure Boot > OS Type > Other OS**. Keep the keys intact. Do not enable legacy boot. Save only the intended changes. If your menu differs, consult the board manual before proceeding.
5. Press **F8** at the ASUS logo and select **UEFI** for the flash drive by its name. **Boot Override** in Setup is another one-time choice. Leave Windows Boot Manager as the normal default. If the machine starts Windows, the test has not run. For a true cold start after changing settings, shut down fully first.

See the [ASUS board BIOS manual](https://dlcdnets.asus.com/pub/ASUS/mb/SocketTRX4/Pro_WS_WRX80E-SAGE_SE_WIFI/E18120_PRO_WS_WRX80E-SAGE_SE_WIFI_BIOS_Manual_EM_WEB.pdf) on pages 5, 25, 57 and 60, and [ASUS Secure Boot settings](https://rog.asus.com/support/faq/1044664/).

## 4. One-pass offline test

Wait for the `m0>` prompt. Check the final `Log /` line. **USB checkpoints
active** means the driver saved data after the firmware handoff. If you see
**firmware snapshot only**, **RAM only** or a checkpoint error, photograph
the screen. An early snapshot may still exist. Keep the stick connected.

| Automatic check | Expected observation |
| --- | --- |
| Ring 0 | `ExitBootServices OK`, keyboard status, intentional exception vector 3 and `Ring-0 selftest PASS` |
| CPU model | A generated sentence and `CPU inference PASS` |
| GPU discovery | R9700, BARs, `AMD IP discovery OK / GC 12.0.1` and `VRAM MiB=32768` on a compatible board |
| GPU readiness | `R9700 preflight PASS. No GPU writes issued.` or a refusal with stage and detail |
| Network | An offline result is expected on unsupported X550 or Wi-Fi hardware |

A separate ASPEED framebuffer does not by itself mean Radeon discovery
failed. The probe may test and restore one console pixel. If preflight fails,
leave compute alone. Run the following commands individually. The log
includes typed text, so keep secrets out of the console.

```text
log
cat GUIDE.TXT
ask boot
infer
shutdown
```

Wait for power-off. Return to Windows following section 6. Keep the
stick available for log recovery. Each boot creates its own file.

## 5. Optional active test on a second cold start

**This command is experimental and has not been validated on a physical R9700.** It may blank the screen, hang the machine or require a power cycle. It assumes exclusive use of a fixed 2 MiB VRAM region that could overlap firmware-private data. Preflight cannot eliminate that risk. Use a dedicated test window and only proceed if you can tolerate a hard power-off.

Start from power off, select the stick with **F8**, verify the automatic self-test, GPU probe and preflight results, and only after all three succeed enter `compute` **once**. A successful test should print the following line.

```text
R9700 compute PASS / 1024 integers + 1024 RMSNorm floats
```

That would demonstrate direct dispatch and result checking after UEFI handoff on this board. Model generation on this image remains on the CPU. Record the result, `stage`, `detail` and any last `Gxxxxxxxx` serial marker. See the [stage table](00-engine/baremetal/drivers/amd_rdna4/README.md#physical-test-sequence). Use `shutdown` and a full power cycle after any active attempt. If the machine is unresponsive, a forced power-off may be necessary. Do not use a warm reboot as evidence of cold initialization.

## 6. Restore Windows

With power off, remove the stick. Enter Setup first, restore the original firmware settings including Secure Boot, save and start Windows Boot Manager. Check Secure Boot State in `msinfo32` and the drive status again. If Windows requests recovery, use the matching saved key privately. The test requires no permanent boot entry or installation to the internal disk.

## 7. Recover the log

Reconnect the stick after Windows starts. With the actual drive letter,
run this from the repository root or ask the coding assistant to inspect
the latest boot log on the stick.

```powershell
python 00-engine/baremetal/standalone/recover.py X:/
```

If the reader reports a missing or inconsistent sector, use the actual
filename in the following command. It exports only the complete sectors
before the first damaged header and marks the transcript as partial.

```powershell
python 00-engine/baremetal/standalone/recover.py X:/M0ABCDEF.LOG --salvage --out 00-engine/baremetal/build/recovered
```

Each new `M0xxxxxx.LOG` holds up to 120 KiB of console text in a 128 KiB file.
[Recovery instructions](00-engine/baremetal/standalone/README.md#recover-a-session)
explain how to extract a transcript. A lockup may interrupt a checkpoint
and leave an incomplete file. Keep a photo if the machine stops early. QEMU validated the
software path, including two consecutive USB boots. Actual ASUS firmware,
physical storage and native Radeon operation still need testing.
