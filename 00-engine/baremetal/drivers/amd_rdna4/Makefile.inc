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
	rm -rf build/amd-rdna4
	rm -f build/rdna4-boot.png build/rdna4-test.png build/rdna4-test.log
	rm -f build/amd-rdna4.flags build/rdna4-qemu.log build/llm-asm-amd-rdna4.iso build/llm-asm-amd-rdna4-usb.img
