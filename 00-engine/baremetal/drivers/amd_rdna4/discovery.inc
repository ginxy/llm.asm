; RDI = ECAM, RSI = pci_list record, RDX = corresponding bar_lengths record.
; Returns a status string. Only rdna_ok makes the discovery results valid.
rdna_discover:
    lea rax,[rdna_absent]
    test rdi,rdi
    jz .ret
    mov ecx,[rdi]
    cmp ecx,[rsi+4]
    jne .ret
    cmp byte [rdi+11],3
    jne .ret
    lea rax,[rdna_disabled]
    test byte [rdi+4],2
    jz .ret
    lea rax,[rdna_invalid]
    mov ecx,[rdi+16]
    and ecx,7
    cmp ecx,4                       ; 64-bit memory BAR0
    jne .ret
    test byte [rdi+36],7            ; 32-bit memory BAR5
    jnz .ret
    mov r8,[rsi+8]
    mov r9,[rsi+48]
    test r8,r8
    jz .ret
    test r9,r9
    jz .ret
    mov rcx,[rdi+16]
    and rcx,-16
    cmp rcx,r8
    jne .ret
    mov ecx,[rdi+36]
    and ecx,-16
    cmp rcx,r9
    jne .ret
    cmp qword [rdx+48],(0xde3+1)*4
    jb .ret
    ; RCC_CONFIG_MEMSIZE is in MiB and has a fixed index before discovery.
    lea rax,[rdna_memory]
    mov ecx,[r9+0xde3*4]
    test ecx,ecx
    jz .ret
    cmp ecx,65536
    ja .ret
    shl rcx,20
    mov [rdna_bytes],rcx
    lea rax,[rdna_small]
    cmp [rdx+8],rcx
    jb .ret
    add r8,rcx
    jc .ret
    ; Snapshot VRAM once so every checked offset refers to stable bytes.
    lea rsi,[r8-65536]
    lea rdi,[rdna_table]
    mov ecx,RDNA_TABLE_BYTES/4
    rep movsd
    jmp rdna_parse
.ret:
    ret

; AMD discovery.h: binary_header v0/v1/v2, IP_DISCOVERY table 0.
; All offsets (including die offsets) are relative to the binary header.
RDNA_TABLE_BYTES equ 10240
rdna_parse:
    lea r8,[rdna_table]
    cmp dword [r8],0x28211407
    jne .bad
    movzx r9d,word [r8+10]
    cmp r9d,24
    jb .bad
    cmp r9d,RDNA_TABLE_BYTES
    ja .bad
    lea rsi,[r8+10]
    lea ecx,[r9-10]
    call .sum
    cmp ax,[r8+8]
    jne .bad
    lea rdi,[r8+12]
    cmp word [r8+4],2
    jb .v1
    ja .bad
    cmp word [r8+12],0
    je .bad
    add rdi,4
.v1:
    movzx eax,word [rdi]
    lea r10,[r8+rax]
    lea rdx,[rdi+8]
    cmp r10,rdx
    jb .bad
    add r9,r8
    lea rdx,[r10+80]
    cmp rdx,r9
    ja .bad
    cmp dword [r10],0x53445049      ; IPDS
    jne .bad
    movzx ecx,word [r10+6]
    cmp ecx,80
    jb .bad
    lea rdx,[r10+rcx]
    cmp rdx,r9
    ja .bad
    mov r9,rdx                      ; exclusive IP table end
    mov rsi,r10
    call .sum
    cmp ax,[rdi+2]
    jne .bad
    ; Navi 48 is a single die. Reject unexpected layouts.
    cmp word [r10+12],1
    jne .bad
    movzx eax,word [r10+16]
    lea rsi,[r8+rax]
    lea rax,[r10+80]
    cmp rsi,rax
    jb .bad
    lea rax,[rsi+4]
    cmp rax,r9
    ja .bad
    movzx ecx,word [rsi+2]
    add rsi,4
    mov r11d,4
    cmp word [r10+4],4
    ja .bad
    jb .start
    test byte [r10+78],1
    jz .start
    mov r11d,8
.start:
%ifdef RDNA_COMPUTE
    push rcx
    lea rdi,[compute_ip]
    xor eax,eax
    mov ecx,256
    rep stosq
    pop rcx
    mov [compute_stride],r11d
%endif
    xor edi,edi                     ; GC instance 0 found
    mov qword [rdna_mp0_base],0
    mov qword [rdna_mp1_base],0
    mov qword [rdna_sdma_base],0
.next:
    test ecx,ecx
    jz .end
    lea rdx,[rsi+8]
    cmp rdx,r9
    ja .bad
    movzx eax,byte [rsi+3]
    imul eax,r11d
    add rdx,rax
    cmp rdx,r9
    ja .bad
    test eax,eax
    jz .skip
    cmp byte [rsi+2],0
    jne .skip
    mov eax,[rsi+8]
    cmp r11d,4
    je .base
    mov rax,[rsi+8]
.base:
%ifdef RDNA_COMPUTE
    ; Remember instance zero records in the checked snapshot. A new probe
    ; starts with an empty index. Duplicate hardware IDs are ambiguous.
    movzx r8d,word [rsi]
    cmp r8d,256
    jae .unindexed
    push rax
    lea rax,[compute_ip]
    cmp qword [rax+r8*8],0
    jne .duplicate
    mov [rax+r8*8],rsi
    pop rax
    jmp .unindexed
.duplicate:
    pop rax
    jmp .bad
.unindexed:
%endif
    cmp word [rsi],11               ; GC_HWID
    jne .mp0
    cmp word [rsi+4],12             ; major 12, minor 0
    jne .wrong
    cmp byte [rsi+6],1
    jne .wrong
    mov [rdna_gc_base],rax
    mov edi,1
.mp0:
    cmp word [rsi],255
    jne .mp1
    mov [rdna_mp0_base],rax
.mp1:
    cmp word [rsi],1
    jne .sdma
    mov [rdna_mp1_base],rax
.sdma:
    cmp word [rsi],42
    jne .skip
    mov [rdna_sdma_base],rax
.skip:
    mov rsi,rdx
    dec ecx
    jmp .next
.end:
    test edi,edi
    jz .wrong
    lea rax,[rdna_ok]
    ret
.wrong:
    lea rax,[rdna_wrong_gc]
    ret
.bad:
    lea rax,[rdna_bad_ip]
    ret
.sum:
    xor eax,eax
.byte:
    movzx edx,byte [rsi]
    add eax,edx
    inc rsi
    dec ecx
    jnz .byte
    ret
