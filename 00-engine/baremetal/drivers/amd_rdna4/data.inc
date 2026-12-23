align 8, db 0
gpu_pci_id_table:
    dd 0x75511002, 0, rdna_pro-gpu_pci_id_table, rdna_arch-gpu_pci_id_table, rdna_na-gpu_pci_id_table, 0
    dd 0x75501002, 0, rdna_rx-gpu_pci_id_table, rdna_arch-gpu_pci_id_table, rdna_na-gpu_pci_id_table, 0
    dd 0
rdna_pro: db 'Radeon AI PRO R9700',0
rdna_rx: db 'Radeon RX 9070 series',0
rdna_arch: db 'gfx1201',0
rdna_na: db 'n/a',0

rdna_title: db 'llm.asm    /    AMD RDNA 4    /    UEFI x86-64',13,10,13,10,0
rdna_ready: db 'Ring 0 active    ExitBootServices OK    Private GDT, IDT and CR3',13,10,0
rdna_banner: db 'GPU discovery',13,10,0
rdna_absent: db 'No supported AMD Navi 48 display controller',13,10,0
rdna_disabled: db 'AMD PCI memory decoding disabled',13,10,0
rdna_invalid: db 'Invalid AMD BAR0/BAR5 resources',13,10,0
rdna_memory: db 'Invalid RCC_CONFIG_MEMSIZE',13,10,0
rdna_small: db 'Full VRAM aperture required for discovery. Enable ReBAR.',13,10,0
rdna_bad_ip: db 'Invalid AMD IP discovery table',13,10,0
rdna_wrong_gc: db 'Expected GC 12.0.1',13,10,0
rdna_ok: db 'AMD IP discovery OK / GC 12.0.1',13,10,0
rdna_vram: db 'VRAM MiB=',0
rdna_bar0: db ' BAR0 VRAM=',0
rdna_bar2: db ' BAR2 doorbells=',0
rdna_bar5: db ' BAR5 MMIO=',0
rdna_readback: db 'AMD VRAM pixel readback failed',13,10,0
rdna_display: db 'AMD VRAM scanout write/read/restore OK',13,10,0
rdna_other: db 'GOP framebuffer outside AMD VRAM',13,10,0
rdna_gc: db 'GC register base (dwords)=',0
rdna_psp: db ' MP0=',0
rdna_smu: db ' MP1=',0
rdna_sdma: db ' SDMA0=',0
k_ui_you: db 'm0> ',0
