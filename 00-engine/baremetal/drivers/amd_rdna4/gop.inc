; The first GOP on a workstation may belong to a virtual ConSplitter (BltOnly,
; no linear framebuffer) or to the BMC. Upgrade an unusable initial GOP to the
; first physical linear framebuffer, and prefer an active scanout inside AMD BAR0.
; No SetMode, reset or reallocation of the firmware display is required.
rdna_select_gop:
    mov r15,[protocol]
    mov rax,[r15+24]
    test rax,rax
    jz fail
    xor ebp,ebp                     ; 1 once r15 holds a valid linear framebuffer GOP
    mov rdx,[rax+8]
    test rdx,rdx
    jz .init_fb
    cmp dword [rdx+4],320
    jb .init_fb
    cmp dword [rdx+8],200
    jb .init_fb
    cmp dword [rdx+12],2
    ja .init_fb
    cmp qword [rax+24],0
    je .init_fb
    cmp qword [rax+32],0
    je .init_fb
    mov ebp,1
.init_fb:
    mov rcx,[rax+24]
    mov [fb],rcx
    mov rcx,[rax+32]
    mov [fb_size],rcx
    push r15
    push rbp
    call discover_acpi
    call scan_pci
    call read_bar_resources
    pop rbp
    pop r15
    xor r13d,r13d                   ; AMD BAR0 length (0 if absent/unassigned)
    mov r12,[gpu_pci_record]
    test r12,r12
    jz .chk_need_scan
    cmp qword [r12+8],0
    je .chk_need_scan
    lea rax,[pci_list]
    mov r13,r12
    sub r13,rax
    lea rax,[bar_lengths]
    mov r13,[rax+r13+8]
.chk_need_scan:
    test r13,r13
    jnz .scan_gops
    test ebp,ebp
    jnz .done
.scan_gops:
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
    cmp qword [rax+24],0
    je .next
    cmp qword [rax+32],0
    je .next
    test ebp,ebp
    jnz .chk_amd
    ; Upgrade from virtual BltOnly ConSplitter to first physical linear GOP.
    mov r15,[protocol]
    mov ebp,1
    call .find_owner
.chk_amd:
    test r13,r13
    jz .free
    mov rcx,[rax+24]
    sub rcx,[r12+8]
    jc .next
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
.find_owner:
    push rbx
    push r12
    push r13
    mov r8,[rax+24]
    mov r9,[rax+32]
    add r9,r8
    jc .owner_done
    lea r12,[pci_list]
    lea r13,[bar_lengths]
    mov ecx,[pci_count]
.owner_dev:
    test ecx,ecx
    jz .owner_done
    xor ebx,ebx
.owner_bar:
    mov rdx,[r13+8+rbx*8]
    test rdx,rdx
    jz .owner_nxt_bar
    mov rsi,[r12+8+rbx*8]
    cmp r8,rsi
    jb .owner_nxt_bar
    add rdx,rsi
    jc .owner_nxt_bar
    cmp r9,rdx
    ja .owner_nxt_bar
    mov edx,[r12]
    mov [gop_owner],rdx
    jmp .owner_done
.owner_nxt_bar:
    inc ebx
    cmp ebx,6
    jb .owner_bar
    add r12,64
    add r13,64
    dec ecx
    jmp .owner_dev
.owner_done:
    pop r13
    pop r12
    pop rbx
    ret
