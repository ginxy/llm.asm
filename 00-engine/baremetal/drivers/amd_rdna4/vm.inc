; VMID 0 only. GC 12.0 and MMHUB 4.1, offsets in DWORDs from segment 0.
; Fields from tinygrad runtime/autogen/am/regs.py (see tinygrad-LICENSE).

%macro init_MM 0
    mov dword [r10+0x558*4],0x0  ; MC_VM_AGP_BASE
    mov dword [r10+0x557*4],0xffffff  ; MC_VM_AGP_BOT
    mov dword [r10+0x556*4],0x0  ; MC_VM_AGP_TOP
    mov rax,r14
    mov rdx,WORK_PA
    sub rax,rdx
    shr rax,18
    mov dword [r10+0x559*4],eax  ; MC_VM_SYSTEM_APERTURE_LOW_ADDR
    add eax,0x1ffc0
    mov dword [r10+0x55a*4],eax  ; MC_VM_SYSTEM_APERTURE_HIGH_ADDR
    mov dword [r10+0x4c8*4],(WORK_PA+SCRATCH)>>12  ; MC_VM_SYSTEM_APERTURE_DEFAULT_ADDR_LSB
    mov dword [r10+0x4c9*4],0x0  ; MC_VM_SYSTEM_APERTURE_DEFAULT_ADDR_MSB
    mov dword [r10+0x4f4*4],(WORK_PA+SCRATCH+4096)>>12  ; VM_L2_PROTECTION_FAULT_DEFAULT_ADDR_LO32
    mov dword [r10+0x4f5*4],0x0  ; VM_L2_PROTECTION_FAULT_DEFAULT_ADDR_HI32
    mov eax,[r10+0x4ed*4]  ; VM_L2_PROTECTION_FAULT_CNTL2
    and eax,0xfffbffff
    or eax,0x40000
    mov [r10+0x4ed*4],eax
    mov eax,[r10+0x55b*4]  ; MC_VM_MX_L1_TLB_CNTL
    and eax,0xffffe786
    or eax,0x1859
    mov [r10+0x55b*4],eax
    mov eax,[r10+0x4e4*4]  ; VM_L2_CNTL
    and eax,0xfc03f6fc
    or eax,0x80801
    mov [r10+0x4e4*4],eax
    mov eax,[r10+0x4e5*4]  ; VM_L2_CNTL2
    and eax,0xfffffffc
    or eax,0x3
    mov [r10+0x4e5*4],eax
    mov dword [r10+0x4e6*4],0x80130009  ; VM_L2_CNTL3
    mov dword [r10+0x4fd*4],0x1  ; VM_L2_CNTL4
    mov dword [r10+0x503*4],0x3fe0  ; VM_L2_CNTL5
    mov dword [r10+0x5ef*4],0x0  ; VM_CONTEXT0_PAGE_TABLE_START_ADDR_LO32
    mov dword [r10+0x5f0*4],0x4  ; VM_CONTEXT0_PAGE_TABLE_START_ADDR_HI32
    mov dword [r10+0x60f*4],0x1ff  ; VM_CONTEXT0_PAGE_TABLE_END_ADDR_LO32
    mov dword [r10+0x610*4],0x4  ; VM_CONTEXT0_PAGE_TABLE_END_ADDR_HI32
    mov dword [r10+0x5cf*4],0xf0120001  ; VM_CONTEXT0_PAGE_TABLE_BASE_ADDR_LO32
    mov dword [r10+0x5d0*4],0x7  ; VM_CONTEXT0_PAGE_TABLE_BASE_ADDR_HI32
    mov dword [r10+0x564*4],0x1aaa807  ; VM_CONTEXT0_CNTL
    mov dword [r10+0x4f7*4],0xffffffff  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_LOW_ADDR_LO32
    mov dword [r10+0x4f8*4],0xf  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_LOW_ADDR_HI32
    mov dword [r10+0x4f9*4],0x0  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_HIGH_ADDR_LO32
    mov dword [r10+0x4fa*4],0x0  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_HIGH_ADDR_HI32
    mov dword [r10+0x4fb*4],0x0  ; VM_L2_CONTEXT_IDENTITY_PHYSICAL_OFFSET_LO32
    mov dword [r10+0x4fc*4],0x0  ; VM_L2_CONTEXT_IDENTITY_PHYSICAL_OFFSET_HI32
    mov dword [r10+0x5cd*4],0xffffffff  ; VM_INVALIDATE_ENG17_ADDR_RANGE_LO32
    mov dword [r10+0x5ce*4],0x1f  ; VM_INVALIDATE_ENG17_ADDR_RANGE_HI32
    flush_vram
    wait_bit [r10+0x586*4],1  ; VM_INVALIDATE_ENG17_SEM
    mov dword [r10+0x598*4],0xf80001  ; VM_INVALIDATE_ENG17_REQ
    wait_bit [r10+0x5aa*4],1  ; VM_INVALIDATE_ENG17_ACK
    mov dword [r10+0x586*4],0x0  ; VM_INVALIDATE_ENG17_SEM
    mov eax,[r10+0x500*4]  ; VM_L2_BANK_SELECT_RESERVED_CID2
    and eax,0xfdffffff
    or eax,0x2000000
    mov [r10+0x500*4],eax
    mov eax,[r10+0x500*4]
%endmacro

%macro init_GC 0
    mov dword [r8+0x1618*4],0x0  ; MC_VM_AGP_BASE
    mov dword [r8+0x1617*4],0xffffff  ; MC_VM_AGP_BOT
    mov dword [r8+0x1616*4],0x0  ; MC_VM_AGP_TOP
    mov rax,r14
    mov rdx,WORK_PA
    sub rax,rdx
    shr rax,18
    mov dword [r8+0x1619*4],eax  ; MC_VM_SYSTEM_APERTURE_LOW_ADDR
    add eax,0x1ffc0
    mov dword [r8+0x161a*4],eax  ; MC_VM_SYSTEM_APERTURE_HIGH_ADDR
    mov dword [r8+0x15a8*4],(WORK_PA+SCRATCH)>>12  ; MC_VM_SYSTEM_APERTURE_DEFAULT_ADDR_LSB
    mov dword [r8+0x15a9*4],0x0  ; MC_VM_SYSTEM_APERTURE_DEFAULT_ADDR_MSB
    mov dword [r8+0x15d4*4],(WORK_PA+SCRATCH+4096)>>12  ; VM_L2_PROTECTION_FAULT_DEFAULT_ADDR_LO32
    mov dword [r8+0x15d5*4],0x0  ; VM_L2_PROTECTION_FAULT_DEFAULT_ADDR_HI32
    mov eax,[r8+0x15cd*4]  ; VM_L2_PROTECTION_FAULT_CNTL2
    and eax,0xfffbffff
    or eax,0x40000
    mov [r8+0x15cd*4],eax
    mov eax,[r8+0x161b*4]  ; MC_VM_MX_L1_TLB_CNTL
    and eax,0xffffe786
    or eax,0x1859
    mov [r8+0x161b*4],eax
    mov eax,[r8+0x15c4*4]  ; VM_L2_CNTL
    and eax,0xfc03f6fc
    or eax,0x80801
    mov [r8+0x15c4*4],eax
    mov eax,[r8+0x15c5*4]  ; VM_L2_CNTL2
    and eax,0xfffffffc
    or eax,0x3
    mov [r8+0x15c5*4],eax
    mov dword [r8+0x15c6*4],0x80130009  ; VM_L2_CNTL3
    mov dword [r8+0x15dd*4],0x1  ; VM_L2_CNTL4
    mov dword [r8+0x15e3*4],0x3fe0  ; VM_L2_CNTL5
    mov dword [r8+0x16af*4],0x0  ; VM_CONTEXT0_PAGE_TABLE_START_ADDR_LO32
    mov dword [r8+0x16b0*4],0x4  ; VM_CONTEXT0_PAGE_TABLE_START_ADDR_HI32
    mov dword [r8+0x16cf*4],0x1ff  ; VM_CONTEXT0_PAGE_TABLE_END_ADDR_LO32
    mov dword [r8+0x16d0*4],0x4  ; VM_CONTEXT0_PAGE_TABLE_END_ADDR_HI32
    mov dword [r8+0x168f*4],0xf0120001  ; VM_CONTEXT0_PAGE_TABLE_BASE_ADDR_LO32
    mov dword [r8+0x1690*4],0x7  ; VM_CONTEXT0_PAGE_TABLE_BASE_ADDR_HI32
    mov dword [r8+0x1624*4],0x1aaa807  ; VM_CONTEXT0_CNTL
    mov dword [r8+0x15d7*4],0xffffffff  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_LOW_ADDR_LO32
    mov dword [r8+0x15d8*4],0xf  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_LOW_ADDR_HI32
    mov dword [r8+0x15d9*4],0x0  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_HIGH_ADDR_LO32
    mov dword [r8+0x15da*4],0x0  ; VM_L2_CONTEXT1_IDENTITY_APERTURE_HIGH_ADDR_HI32
    mov dword [r8+0x15db*4],0x0  ; VM_L2_CONTEXT_IDENTITY_PHYSICAL_OFFSET_LO32
    mov dword [r8+0x15dc*4],0x0  ; VM_L2_CONTEXT_IDENTITY_PHYSICAL_OFFSET_HI32
    mov dword [r8+0x168d*4],0xffffffff  ; VM_INVALIDATE_ENG17_ADDR_RANGE_LO32
    mov dword [r8+0x168e*4],0x1f  ; VM_INVALIDATE_ENG17_ADDR_RANGE_HI32
    flush_vram
    mov dword [r8+0x1658*4],0xf80001  ; VM_INVALIDATE_ENG17_REQ
    wait_bit [r8+0x166a*4],1  ; VM_INVALIDATE_ENG17_ACK
%endmacro
