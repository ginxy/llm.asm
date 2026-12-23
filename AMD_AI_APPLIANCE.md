# Building a compact AMD inference appliance

**Start on the existing WRX80 workstation.** Its Threadripper PRO 3955WX, 96 GiB of RAM, 32 GiB R9700 and second display controller are enough to test the main uncertainty. Can the assembly runtime start the physical GPU, submit work and read back the correct results after UEFI hands over control? The [USB test guide](R9700_USB_BOOT.md) covers that experiment.

The [standalone diagnostic image](00-engine/baremetal/standalone/README.md)
now demonstrates on-device CPU inference and records boot output to FAT32
USB in QEMU. Its small model runs without Ethernet or a second computer.
That provides a diagnostic path while Radeon dispatch and large-model
execution are still under development.

## What the software contributes

The motherboard firmware powers up the platform, trains DRAM, enumerates PCI devices and sets up a display. The GPU also has its own firmware. Our x86-64 UEFI application inherits that initial state, exits boot services and takes responsibility for CPU memory mappings, exceptions, input and GPU control. It can form the **boot and execution layer** of a dedicated appliance. Keep `BOOTX64.EFI` on removable media or an EFI system partition. Never flash it into the motherboard or GPU.

[NVIDIA's hardware guide](https://docs.nvidia.com/dgx/dgx-spark/hardware.html) describes DGX Spark as a 150 × 150 × 50.5 mm machine with an integrated Grace Blackwell CPU/GPU, 128 GB of unified memory at 273 GB/s, NVMe and 10 GbE. It runs [Linux-based DGX OS](https://docs.nvidia.com/dgx/dgx-spark/dgx-os.html). Compact shared-memory hardware and OS-independent inference are separate design goals.

| Option | Memory layout | Best reason to choose it |
| --- | --- | --- |
| Existing WRX80 + R9700 | 96 GiB host RAM and 32 GiB separate VRAM | Validate the current native GPU port without buying hardware. |
| Compact x86 board + R9700 | Replaceable DRAM and 32 GiB separate VRAM | Reuse the GPU code and keep the accelerator replaceable. Validate the new board's firmware and I/O. |
| Ryzen AI Max+ 395 board | Up to 128 GB shared, with up to 96 GB assignable to graphics in supported configurations | Closest of these designs to Spark's compact shared-memory layout. The integrated RDNA 3.5 GPU needs a different native driver. |

For the integrated route, the [Framework Desktop Mainboard](https://frame.work/products/framework-desktop-mainboard-amd-ryzen-ai-max-300-series/) can be used in a standalone build. [AMD describes the available memory split](https://www.amd.com/en/blogs/2025/amd-ryzen-ai-max-395-processor-breakthrough-ai-.html). Graphics memory comes out of the shared total. Validate allocation options in the chosen board firmware before planning model capacity.

## How I would wire the discrete GPU design

```mermaid
flowchart LR
    fw["Board UEFI"] --> cpu["x86-64 CPU and PCIe root complex"]
    cpu --- ram["System DRAM"]
    cpu -->|"PCIe x16"| gpu["R9700 and 32 GiB GDDR6"]
    cpu -->|"PCIe x4"| disk["NVMe model store"]
    cpu --- io["Chipset and USB xHCI"]
    io --- boot["USB or internal EFI boot volume"]
    io --- nic["Ethernet controller"]
    cpu -. "COM1 logs" .-> mgmt["Optional management SBC or BMC"]
    mgmt -. "Management LAN" .-> laptop["Operator console"]
```

The **main board is the PCIe host**. The CPU's root complex connects the GPU and SSD as endpoints. Firmware assigns address ranges, then the runtime discovers them through PCI configuration space. The GPU fetches work from queues and stores the model in local VRAM. Keeping weights resident avoids sending them over PCIe for every token. The model store and network service in this diagram are proposed features.

An additional single-board computer (SBC) is optional. Its best job would be independent serial capture, health monitoring and recovery when the main machine hangs. Check whether the board's management controller already provides the needed console access. An Arm SBC as the main host would also require a CPU architecture port. One GPU and one SSD can connect directly to the host without a PCIe switch or a custom backplane.

### Parts for a smaller second build

| Component | Proposed choice and acceptance check |
| --- | --- |
| CPU and board | A 65 W class [Ryzen 7 9700X](https://www.amd.com/en/products/processors/desktops/ryzen/9000-series/amd-ryzen-7-9700x.html) and an AM5 Mini-ITX or micro-ATX board. Require UEFI GOP, xHCI, above-4G decoding, full ReBAR and a recovery console. |
| PCIe | Budget 16 CPU lanes for the GPU and four for the first NVMe drive. Verify the exact board's slot wiring with the intended M.2 sockets populated. A physical x16 slot can carry fewer lanes. |
| RAM and storage | Start with 64–96 GiB of supported DRAM and a 2 TB NVMe SSD for weights and rollback images. Use a separate boot volume during bring-up. |
| Power and cooling | [AMD specifies](https://www.amd.com/en/products/graphics/workstations/radeon-ai-pro/ai-9000-series/amd-radeon-ai-pro-r9700.html) 300 W board power and recommends at least a 750 W PSU for the R9700. Check the actual partner card's connector, dimensions and power requirements. Allow intake, exhaust and cable clearance. Measure sustained temperatures before shrinking the case. |
| Network | Prefer onboard Ethernet on Mini-ITX. Select a NIC by its supported PCI ID. Verify the native driver before relying on that port for remote access. |

The [current ASUS board](https://www.asus.com/motherboards-components/motherboards/all-series/pro-ws-wrx80e-sage-se-wifi/techspec/) has PCIe 4.0 x16 slots. Windows reported an x16 GPU link here. Plan for the host's Gen 4 ceiling even though the card supports Gen 5. **Resizable BAR lets the CPU address VRAM. It does not combine 96 GiB of RAM and 32 GiB of VRAM into a coherent 128 GiB GPU pool.**

If a custom PCB becomes worthwhile, start with a vendor-supported x86 compute module and a carrier. Select the module by its exposed PCIe lanes and firmware options. Validate power sequencing, reference clocks, reset signals, high-speed routing, signal integrity and thermal behavior with the supplier. Avoid committing to a custom layout until the workload and enclosure requirements are measured.

## From power-on to the first token

1. **UEFI handoff.** Boot the native EFI from FAT32. Record the board's display and PCI resources, establish the private CPU stack, page tables and exception handlers, and reach the shell. This works under QEMU.
2. **Native GPU dispatch.** Require repeatable cold starts on the R9700, correct integer and RMSNorm results, bounded failure handling and serial diagnostics. The Windows-assisted kernels and simulated device tests have passed. Physical native dispatch remains unverified.
3. **Model loading.** Start with a small dense Qwen3 model and short context. Read a bounded, validated model payload into reserved host RAM through UEFI file services before `ExitBootServices`. Preserve it in the private page tables and upload weights once. To swap models after boot, add a native storage driver or pre-stage additional payloads.
4. **Inference.** Use the [gfx1201 kernels and Linux engine](00-engine/kernels/gfx1201/README.md) as references. Replace Linux KFD allocation and submission with native operations. Implement a VRAM allocator that respects firmware reservations, transfers, synchronization, tokenization, KV caching, attention, matrix operations and sampling. Compare first-token logits and a deterministic sequence against a reference run of the same weights.
5. **Appliance operation.** Add temperature and power monitoring, shutdown and watchdog recovery, trusted updates and rollback, then a supported NIC. Start with a local serial prompt. Add a restricted LAN interface after local inference is stable. Keep management access independent of model traffic.

### Why start with a small model

Eight billion parameters at exactly four bits each occupy about 3.73 GiB before quantization metadata, higher-precision tensors, workspace and cache. As an example, with 32 layers, eight KV heads, head dimension 128 and two bytes per element, the KV cache for an 8,192-token sequence takes `2 × 32 × 8 × 128 × 8192 × 2 = 1 GiB`. Use the real model's architecture and tensor sizes for the final budget.

The local Qwen4-35B-A3B UD-Q4_K_M shards total roughly 32.8 GiB on disk. The tested hosted configuration kept some tensors on the CPU. A smaller model that fits entirely in VRAM lets us isolate native GPU execution before developing CPU offload.

**Acceptance test for native Radeon inference.** Start from power off with no host helper, model server or network. Load known weights, process a fixed prompt and reproduce a reference token sequence on the physical Radeon. The standalone `infer` command verifies a small CPU model. The separate HIP image uses the same command name to query a host server. The native USB `compute` command attempts two GPU programs. The physical GPU still needs to pass the full inference test.
