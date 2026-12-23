; Navi 48 after ExitBootServices. Use only firmware-assigned resources
; mapped by build_tables. No PCI reprogramming, GPU reset or DMA.
gpu_probe:
    say rdna_banner
    mov r12,[gpu_pci_record]
    test r12,r12
    jz .absent
    mov eax,[r12+4]
    call gpu_match_pci_id
    test rax,rax
    jz .absent
    movsxd rdi,dword [rax+GPU_PCI_NAME_OFF]
    lea rax,[gpu_pci_id_table]
    add rdi,rax
    call puts
    field rdna_bar0,[r12+8]
    field rdna_bar2,[r12+24]
    field rdna_bar5,[r12+48]
    call nl
    lea rdx,[bar_lengths]
    lea rax,[pci_list]
    sub rdx,rax
    add rdx,r12
    mov rdi,[gpu_ecam]
    mov rsi,r12
    call rdna_discover
    mov rdi,rax
    call puts
    lea rax,[rdna_ok]
    cmp rdi,rax
    jne .done
    say rdna_vram
    mov rax,[rdna_bytes]
    shr rax,20
    call print_dec
    call nl
    field rdna_gc,[rdna_gc_base]
    field rdna_psp,[rdna_mp0_base]
    field rdna_smu,[rdna_mp1_base]
    field rdna_sdma,[rdna_sdma_base]
    call nl
    mov rax,[fb]
    sub rax,[r12+8]
    jc .other
    add rax,[fb_size]
    jc .other
    cmp rax,[rdna_bytes]
    ja .other
    ; Only touch a pixel in the console we own. Restore it before printing
    ; the result. The display aperture may be write-combining.
    mov rdi,[fb]
    mov ecx,[rdi]
    mov eax,ecx
    xor eax,0x0055aa55
    mov [rdi],eax
    mfence
    mov edx,[rdi]
    mov [rdi],ecx
    mfence
    cmp [rdi],ecx
    jne .readback
    cmp edx,eax
    jne .readback
    say rdna_display
.done:
    ret
.readback:
    say rdna_readback
    ret
.other:
    say rdna_other
    ret
.absent:
    say rdna_absent
    ret

%include "drivers/amd_rdna4/discovery.inc"
