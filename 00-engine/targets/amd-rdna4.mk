# AMD RDNA 4 — Radeon AI PRO R9700 (1002:7551) / RX 9070 series (1002:7550)
#
# Status:
#   - Production Windows/Linux inference + portable llm.asm OS + Raspberry Pi
#     thin-client / ggml-rpc deployments live under:
#       variants/README.md
#       variants/portable/deploy.ps1   (Windows: Vulkan default + ROCm 10 option)
#       variants/portable/deploy.sh    (Linux: ROCm / Vulkan)
#   - UEFI Ring-0 shell and hardware discovery. No GPU compute yet.

TARGET_NAME       := amd-rdna4
GPU_VENDOR        := amd
GPU_DRIVER        := amd_rdna4
GPU_ISA           := gfx1201
GPU_PCI_SAMPLE    := 0x75511002
GSP_FIRMWARE      ?=
BAREMETAL_DEFINES := -DGPU_TARGET_GFX1201
