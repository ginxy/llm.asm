; R12 = MP0 segment 0, R15 = MP1 segment 0. Bootloader, sOS KM
; ring, then SMU. Signed payloads are copied verbatim to a 1 MiB MC window.
%define C2P(n) [r12+(64+n)*4]
    mov dword [compute_stage],2
    call trace_compute
    lea rsi,[compute_payload+8192]
    cmp dword C2P(81),0
    jne .skip_sos
.bl:
    mov eax,[rsi]
    test eax,eax
    jz .sos
    wait_bit C2P(35),0x80000000
    mov edx,[rsi]
    mov ecx,[rsi+4]
    add rsi,12
    mov rdi,r13
    rep movsb
    flush_vram
    mov rax,r14
    shr rax,20
    mov C2P(36),eax
    mov C2P(35),edx
    cmp edx,0x20000             ; final LOAD_SOSDRV changes the handshake
    je .sos
    wait_bit C2P(35),0x80000000
    test ax,ax
    jnz compute_failed
    jmp .bl
.skip_sos:
    mov eax,[rsi+4]
    lea rsi,[rsi+rax+12]
    cmp dword [rsi],0
    jne .skip_sos
.sos:
    mov dword [compute_stage],3
    call trace_compute
    wait_bit C2P(81),-1
    wait_bit C2P(64),0x80000000
    wait_eq C2P(71),0
    lea rax,[r14+PSP_RING]
    mov C2P(69),eax
    shr rax,32
    mov C2P(70),eax
    mov dword C2P(71),65536
    mov dword C2P(64),0x20000
    call compute_delay
    wait_bit C2P(64),0x80000000
    test ax,ax
    jnz compute_failed
.component:
    lea rdi,[r13+PSP_CMD]
    xor eax,eax
    mov ecx,1024/8
    rep stosq
    mov edx,[rsi]
    mov ecx,[rsi+4]
    mov eax,[rsi+8]
    add rsi,12
    test ecx,ecx
    jz .autoload
    test eax,eax
    jz .load
    cmp eax,[compute_sdma]
    je .load
    add rsi,rcx
    jmp .component
.load:
    mov [r13+PSP_CMD+28],r14
    mov [r13+PSP_CMD+36],ecx
    mov [r13+PSP_CMD+40],edx
    mov rdi,r13
    rep movsb
    mov eax,6                    ; LOAD_IP_FW
    test edx,edx
    jnz .submit
    mov eax,32                   ; LOAD_TOC, MP0 14.0.2 owns its TMR
    jmp .submit
.autoload:
    mov eax,33                   ; AUTOLOAD_RLC
.submit:
    mov [r13+PSP_CMD+8],eax
    shl eax,16
    or edx,eax
    mov [compute_stage],edx
    call trace_compute
    mov eax,C2P(67)
    cmp eax,0x3ff0
    ja compute_failed
    test al,15
    jnz compute_failed
    lea rdi,[r13+PSP_RING+rax*4]
    lea rdx,[r14+PSP_CMD]
    mov [rdi],rdx
    lea rdx,[r14+PSP_DONE]
    mov [rdi+12],rdx
    lea edx,[rax+1]
    mov [rdi+20],edx
    flush_vram
    add eax,16
    and eax,0x3fff
    mov C2P(67),eax
    wait_eq [r13+PSP_DONE],edx
    mov eax,[r13+PSP_CMD+864]
    test eax,eax
    jnz compute_failed
    cmp dword [r13+PSP_CMD+8],33
    jne .component
%undef C2P

%macro smu_send 1
    mov dword [compute_stage],0x300000+%1
    call trace_compute
    mov dword [r15+0x29a*4],0    ; response
    mov [r15+0x292*4],eax        ; argument
    mov dword [r15+0x282*4],%1
    wait_eq [r15+0x29a*4],1
%endmacro
    lea rax,[r14+SMU_DATA]
    shr rax,32
    smu_send 14                  ; SetDriverDramAddrHigh
    lea rax,[r14+SMU_DATA]
    smu_send 15                  ; SetDriverDramAddrLow
    xor eax,eax
    smu_send 6                   ; EnableAllSmuFeatures
