; The first GOP on a workstation may belong to the BMC. Keep that GOP
; available as a fallback, but look for an active scanout inside AMD BAR0.
; No SetMode, reset or reallocation of the firmware display is required.
rdna_select_gop:
    mov r15,[protocol]
    mov rax,[r15+24]
    test rax,rax
    jz fail
    mov rcx,[rax+24]
    mov [fb],rcx
    mov rcx,[rax+32]
    mov [fb_size],rcx
    push r15
    call discover_acpi
    call scan_pci
    call read_bar_resources
    pop r15
    mov r12,[gpu_pci_record]
    test r12,r12
    jz .done
    lea rax,[pci_list]
    mov r13,r12
    sub r13,rax
    lea rax,[bar_lengths]
    mov r13,[rax+r13+8]
    cmp qword [r12+8],0
    je .done
    test r13,r13
    jz .done
    mov edi,2                       ; LocateHandleBuffer(ByProtocol)
    lea rsi,[gop_guid]
    xor edx,edx
    lea rcx,[handle_count]
    lea r8,[pci_handles]
    boot_call 312
    test rax,rax
    js .done
    xor ebx,ebx
.next:
    cmp rbx,[handle_count]
    jae .free
    mov rax,[pci_handles]
    mov rdi,[rax+rbx*8]
    inc rbx
    lea rsi,[gop_guid]
    lea rdx,[protocol]
    boot_call 152                   ; HandleProtocol
    test rax,rax
    js .next
    mov rax,[protocol]
    mov rax,[rax+24]
    test rax,rax
    jz .next
    mov rdx,[rax+8]
    test rdx,rdx
    jz .next
    cmp dword [rdx+4],320
    jb .next
    cmp dword [rdx+8],200
    jb .next
    cmp dword [rdx+12],2            ; skip PixelBltOnly
    ja .next
    mov rcx,[rax+24]
    sub rcx,[r12+8]
    jc .next
    cmp qword [rax+32],0
    je .next
    add rcx,[rax+32]
    jc .next
    cmp rcx,r13
    ja .next
    mov r15,[protocol]
    mov eax,[r12]
    mov [gop_owner],rax
.free:
    mov rdi,[pci_handles]
    boot_call 72
    checked
.done:
    mov [protocol],r15
    ret
