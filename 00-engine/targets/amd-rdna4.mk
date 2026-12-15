# AMD RDNA 4 — Radeon AI PRO R9700 (1002:7551) / RX 9000 Series (gfx1201)
#
# Status:
#   - Production Windows/Linux inference + portable llm.asm OS + Raspberry Pi
#     thin-client / ggml-rpc deployments live under:
#       variants/README.md
#       variants/portable/deploy.ps1   (Windows: Vulkan default + ROCm 10 option)
#       variants/portable/deploy.sh    (Linux: ROCm / Vulkan)
#   - Bare-metal UEFI Ring-0 cold boot (PSP/SMU/MES/SDMA behind baremetal/hal/gpu_ops.inc)
#     and native Linux amdkfd gfx1201 ISA kernels are NOT implemented yet.
#     Do not pass TARGET=amd-rdna4 to `make -C baremetal iso`.

TARGET_NAME       := amd-rdna4
GPU_VENDOR        := amd
GPU_ISA           := gfx1201
GPU_PCI_SAMPLE    := 0x75511002
GSP_FIRMWARE      ?=
BAREMETAL_DEFINES := -DQWEN4_ENGINE -DGPU_TARGET_GFX1201
