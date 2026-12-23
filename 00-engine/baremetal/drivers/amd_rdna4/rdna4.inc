; Navi 48 after ExitBootServices. Use only firmware-assigned resources
; mapped by build_tables. No PCI reprogramming, GPU reset or DMA.
; The shared large font leaves room for 64 columns at 1056 pixels.
rdna_console_init:
    mov dword [background],0x000a0f18
    cmp dword [width],1056
    jb .title
    cmp dword [height],480
    jb .title
    mov byte [font_scale],2
    mov dword [cursor_x],16
    mov dword [cursor_y],16
.title:
    mov eax,[foreground]
    push rax
    cmp dword [pixel_format],2
    je .print
    mov dword [foreground],0x0066dddd
    cmp dword [pixel_format],1
    je .print
    mov dword [foreground],0x00dddd66
.print:
    say rdna_title
    pop rax
    mov [foreground],eax
    say rdna_ready
    ret

%include "drivers/amd_rdna4/discovery.inc"
%ifdef RDNA_AGENT
%ifdef RDNA_TEST_COMMANDS
    %error Agent and compute targets must remain separate
%endif
%include "drivers/amd_rdna4/agent.inc"
%elifdef RDNA_HOST_HIP
%ifdef RDNA_COMPUTE
    %error Host HIP and native compute are separate images
%endif
gpu_probe:
    say hip_info
    ret
%include "drivers/amd_rdna4/host_hip.inc"
%else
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

%ifdef RDNA_COMPUTE
%include "drivers/amd_rdna4/compute.inc"
%endif
%endif
