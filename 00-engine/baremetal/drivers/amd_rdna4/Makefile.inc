# Keep NVIDIA payloads and generated files out of the standalone RDNA image.
RDNA_DIR := build/amd-rdna4
RDNA_EFI := $(RDNA_DIR)/EFI/BOOT/BOOTX64.EFI
RDNA_MEDIA := drivers/amd_rdna4/media.py
RDNA_DEPS := $(wildcard *.inc hal/*.inc $(DRV_DIR)/*.inc drivers/net_*/*.inc drivers/usb_xhci/*.inc net/*.inc)
PYTHON ?= python3

.PHONY: all efi iso usb-img media boot verify clean force
all efi: $(RDNA_EFI)

build/amd-rdna4.flags: force
	mkdir -p build
	@printf '%s\n' '$(TARGET_DEFINES) $(NASMFLAGS)' > $@.tmp
	@cmp -s $@ $@.tmp 2>/dev/null && rm -f $@.tmp || mv -f $@.tmp $@

$(RDNA_EFI): loader.asm $(RDNA_DEPS) build/amd-rdna4.flags
	mkdir -p $(@D)
	nasm -Wall -Werror -w-reloc-abs-dword -w-reloc-abs-qword $(TARGET_DEFINES) $(NASMFLAGS) -f bin $< -o $@

iso: $(RDNA_EFI)
	$(PYTHON) $(RDNA_MEDIA) $< "$(ISO_OUT)" --iso

usb-img: $(RDNA_EFI)
	$(PYTHON) $(RDNA_MEDIA) $< "$(USB_OUT)"

media: iso usb-img

boot: $(RDNA_EFI)
	$(PYTHON) tests/rdna4_boot.py

verify: media
	$(PYTHON) tests/rdna4_probe.py
	$(PYTHON) tests/rdna4_boot.py --vga-fixture
	$(PYTHON) tests/rdna4_boot.py --disk "$(USB_OUT)"
	$(PYTHON) tests/rdna4_boot.py --iso "$(ISO_OUT)" --capture

clean:
	rm -rf build/amd-rdna4 build/r9700 build/r9700-hip
	rm -f build/llm-asm-r9700-hip.iso build/rdna4-hip-qemu.log build/rdna4-hip-host.log
	rm -f build/rdna4.bin $(COMPUTE_ISO) $(COMPUTE_USB)
	rm -f build/rdna4-boot.png build/rdna4-test.png build/rdna4-test.log
	rm -f build/amd-rdna4.flags build/rdna4-qemu.log build/llm-asm-amd-rdna4.iso build/llm-asm-amd-rdna4-usb.img

# Deliberately separate from all, media and verify. Revalidate local firmware
# on every build, including after changing AMD_FW_DIR.
.PHONY: compute compute-verify
COMPUTE_EFI := build/r9700/EFI/BOOT/BOOTX64.EFI
COMPUTE_ISO := build/llm-asm-r9700-compute.iso
COMPUTE_USB := build/llm-asm-r9700-compute-usb.img

compute:
	@test -n "$(AMD_FW_DIR)" || { echo "Set AMD_FW_DIR to the pinned amdgpu firmware directory"; exit 1; }
	mkdir -p $(dir $(COMPUTE_EFI))
	$(PYTHON) drivers/amd_rdna4/firmware.py "$(AMD_FW_DIR)" build/rdna4.bin
	nasm -Wall -Werror -w-reloc-abs-dword -w-reloc-abs-qword $(TARGET_DEFINES) $(NASMFLAGS) -DRDNA_COMPUTE -f bin loader.asm -o $(COMPUTE_EFI)
	$(PYTHON) $(RDNA_MEDIA) $(COMPUTE_EFI) "$(COMPUTE_ISO)" --iso
	$(PYTHON) $(RDNA_MEDIA) $(COMPUTE_EFI) "$(COMPUTE_USB)"

compute-verify: compute
	$(PYTHON) tests/rdna4_compute.py
	$(PYTHON) tests/rdna4_boot.py --disk "$(COMPUTE_USB)" --compute
	$(PYTHON) tests/rdna4_boot.py --iso "$(COMPUTE_ISO)" --compute --capture

# QEMU-only shell. The Windows helper runs two local, fixed HIP tests.
.PHONY: hip-iso hip-verify
HIP_EFI := build/r9700-hip/EFI/BOOT/BOOTX64.EFI
hip-iso:
	mkdir -p $(dir $(HIP_EFI))
	nasm -Wall -Werror -w-reloc-abs-dword -w-reloc-abs-qword $(TARGET_DEFINES) $(NASMFLAGS) -DRDNA_HOST_HIP -f bin loader.asm -o $(HIP_EFI)
	$(PYTHON) $(RDNA_MEDIA) $(HIP_EFI) build/llm-asm-r9700-hip.iso --iso

hip-verify: hip-iso
	$(PYTHON) tests/rdna4_boot.py --host-hip

# Independent local assistant. Each new image must boot with and without a NIC.
.PHONY: agent agent-verify agent-live-test
agent:
	$(PYTHON) agent/build.py

agent-verify:
	$(PYTHON) agent/test_companion.py
	$(PYTHON) agent/build.py

agent-live-test: agent-verify
	$(PYTHON) agent/run.py --live-test

# CPU inference and opt-in USB recording. The firmware-free build is the default.
.PHONY: standalone standalone-verify standalone-r9700 standalone-r9700-verify standalone-coldstart standalone-checks standalone-weights
STANDALONE := build/standalone
STANDALONE_NASM := nasm -Wall -Werror -w-reloc-abs-dword -w-reloc-abs-qword $(TARGET_DEFINES) $(NASMFLAGS) -DRDNA_STANDALONE

standalone-weights:
	$(PYTHON) standalone/train.py $(STANDALONE)

standalone: standalone-weights
	mkdir -p $(STANDALONE)/EFI/BOOT
	$(STANDALONE_NASM) -f bin loader.asm -o $(STANDALONE)/EFI/BOOT/BOOTX64.EFI

standalone-checks: standalone-weights
	$(PYTHON) standalone/test_recover.py
	$(PYTHON) standalone/test_hardware.py

standalone-verify: standalone standalone-checks
	$(PYTHON) standalone/test_boot.py $(STANDALONE)/EFI/BOOT/BOOTX64.EFI

standalone-r9700: standalone-weights
	@test -n "$(AMD_FW_DIR)" || { echo "Set AMD_FW_DIR to the pinned amdgpu firmware directory"; exit 1; }
	mkdir -p $(STANDALONE)/r9700/EFI/BOOT
	$(PYTHON) drivers/amd_rdna4/firmware.py "$(AMD_FW_DIR)" build/rdna4.bin
	$(STANDALONE_NASM) -DRDNA_COMPUTE -f bin loader.asm -o $(STANDALONE)/r9700/EFI/BOOT/BOOTX64.EFI

standalone-r9700-verify: standalone-r9700 standalone-checks
	$(PYTHON) tests/rdna4_compute.py
	$(PYTHON) standalone/test_boot.py --r9700 $(STANDALONE)/r9700/EFI/BOOT/BOOTX64.EFI
	$(PYTHON) standalone/test_coldstart.py --offline $(STANDALONE)/r9700/EFI/BOOT/BOOTX64.EFI

standalone-coldstart: standalone-r9700
	$(PYTHON) standalone/test_coldstart.py $(STANDALONE)/r9700/EFI/BOOT/BOOTX64.EFI
