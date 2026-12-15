# AMD RDNA 4 (`gfx1201`, Radeon AI PRO R9700 — PCI `1002:7551`)

## Immediately Deployable Production Stack (`variants/`)

On Windows and Linux today, full **`Qwen4-35B-A3B`** inference (UD-Q5_K_XL, CPU PLE offload, MTP speculative decoding) plus the portable split-pane `llm.asm` OS UI, Raspberry Pi thin-client/kiosk, and `ggml-rpc` cluster live in [`variants/`](../../variants/README.md):

```powershell
# Windows (Radeon AI PRO R9700 — Vulkan default, optional ROCm 10 via setup-rocm.ps1)
.\variants\portable\deploy.ps1 -WithOsUi
```

```bash
# Linux (ROCm / Vulkan)
./variants/portable/deploy.sh --with-os-ui
```

Measured benchmarks on `AMD Radeon AI PRO R9700` (32 GiB VRAM, ReBAR, `gfx1201`) are recorded in [`variants/portable/BENCHMARKS.md`](../../variants/portable/BENCHMARKS.md).

## Native `00-engine` Porting Delta (`gfx1100` -> `gfx1201`)

The upstream Linux-static AMD engine in [`../gfx1100/`](../gfx1100/README.md) runs **dense Qwen3** over raw Linux `/dev/kfd` (`amdkfd`) using hand-assembled RDNA 3 machine code (`rdna3.inc`). Porting that native engine to RDNA 4 (`gfx1201`) requires:

1. **ISA Encoding Pack (`rdna4.inc`):** RDNA 4 (`gfx1201`) changes SOPP/VOP/VBUFFER/GLOBAL/DS encodings and wait-counter instructions (`s_wait_loadcnt` / `s_wait_dscnt` replacing legacy `s_waitcnt`) relative to `gfx1100`, verified byte-for-byte against `llvm-mc -mcpu=gfx1201`.
2. **KFD Bring-Up (`../gfx1032/kfd.asm`):** Extend `gfx_target_version` acceptance to `120000..120199` and emit `RSRC1_GFX12` / `RSRC2_GFX12` HSA kernel descriptors (Wave32).
3. **Qwen4 Architecture Kernels:** Add Gated DeltaNet recurrence, BF16 GEMV/GEMM, 256-expert MoE router + grouped expert GEMV/GEMM, 4-stream Hyper-Connections, PLE n-gram gather, and MTP head (none of which are in `gfx1100` yet).
4. **Bare-Metal UEFI (`baremetal/drivers/amd_rdna4/`):** Cold-boot PSP, SMU, MES, MEC, SDMA, and GPUVM page tables behind [`baremetal/hal/gpu_ops.inc`](../baremetal/hal/gpu_ops.inc).
