; RS64, VMID 0, MEC1/pipe0/queue0. Never dequeue an existing HQD.
    mov dword [compute_stage],4
    call trace_compute
    wait_eq [r8+0xf40*4],0       ; CP_STAT
    wait_bit [r9+0x4e7c*4],0x80000000 ; RLC_RLCS_BOOTLOAD_STATUS
    init_GC
    mov dword [r9+0x900*4],4
    test dword [r8+0x1fab*4],1
    jnz .occupied
    mov dword [r9+0x900*4],0
    ; All three pinned RS64 ucode headers have the same start PC >> 2.
%macro rs64 5
    mov dword [%1+%2*4],0xc00
    mov dword [%1+%3*4],0x1c000
    or dword [r9+%4*4],(1<<%5)
    and dword [r9+%4*4],~(1<<%5)
%endmacro
    rs64 r8,0x1e44,0x1e59,0x803,18  ; PFP
    rs64 r8,0x1e45,0x1e79,0x803,20  ; ME
    mov dword [r9+0x900*4],4
    rs64 r9,0x2900,0x2938,0x2904,16 ; MEC
    mov dword [r9+0x900*4],0
    or dword [r9+0x19a2*4],0x20000000 ; TCP_CNTL
    mov dword [r9+0x4c00*4],1    ; RLC_CNTL
    or dword [r9+0x4c80*4],3     ; SRM enable and auto increment
    mov dword [r9+0x982*4],15    ; RLC_SPM_MC_CNTL
    mov dword [r11+0xc0*4],1     ; RCC_DOORBELL_APER_EN
    mov dword [r11+0x1cb*4],0x30000007
    mov dword [r11+0x1ce*4],0x3000000d
    or dword [r8+0xda0*4],255
    mov dword [r9+0x9e4*4],0xc00c ; SH_MEM_CONFIG
    mov dword [r9+0x9e3*4],0x10002
    mov dword [r8+0x1dfc*4],0
    mov dword [r8+0x1dfd*4],0xf8
    mov eax,[r9+0x2904*4]
    and eax,~0x40010000
    or eax,0x04000000
    mov [r9+0x2904*4],eax
    call compute_delay
    call compute_delay
    call compute_delay

    mov dword [compute_stage],5
    call trace_compute
    ; v12_compute_mqd. The HQD register image starts at DWORD 128.
    lea rdi,[r13+MQD]
    mov dword [rdi],0xc0310800
%assign se 0
%rep 8
    mov dword [rdi+(23+se+(se>=2)+(se>=4)*16)*4],-1
%assign se se+1
%endrep
    lea rax,[r14+MQD]
    mov [rdi+128*4],rax
    mov dword [rdi+132*4],0x5501
    mov dword [rdi+133*4],2
    mov dword [rdi+134*4],15
    mov dword [rdi+135*4],0x111
    mov rax,(WORK_VA+PQ)>>8
    mov [rdi+136*4],rax
    mov rax,WORK_VA+PTRS
    mov [rdi+139*4],rax
    add rax,8
    mov [rdi+141*4],rax
    mov dword [rdi+143*4],0x40000018  ; 64-bit doorbell #3
    mov dword [rdi+145*4],0x509       ; 4 KiB ring
    mov dword [rdi+149*4],0x300000
    mov dword [rdi+160*4],0x20004000
    mov dword [rdi+162*4],0x100
    mov rax,(WORK_VA+EOP)>>8
    mov [rdi+165*4],rax
    mov dword [rdi+167*4],9
    lea rsi,[compute_payload]
    lea rdi,[r13+KERNELS]
    mov ecx,8192/8
    rep movsq
    mov rax,WORK_VA+INT_OUT
    mov [r13+KARGS],rax
    mov dword [r13+KARGS+8],17
    add rax,4096
    mov [r13+KARGS+64],rax
    add rax,4096
    mov [r13+KARGS+72],rax
    add rax,4096
    mov [r13+KARGS+80],rax
    mov dword [r13+KARGS+88],1024
    mov dword [r13+KARGS+92],__float32__(1.0e-5)
    ; Regenerate the input pair from the index on both sides of dispatch.
    ; A corrupt kernel must not be able to change the CPU's reference.
%macro rms_input_pair 0
    mov eax,ecx
    xor edx,edx
    mov edi,17
    div edi
    sub edx,8
    cvtsi2ss xmm0,edx
    mulss xmm0,[one_eighth]
    mov eax,ecx
    xor edx,edx
    mov edi,5
    div edi
    inc edx
    cvtsi2ss xmm1,edx
    mulss xmm1,[quarter]
%endmacro
    xor ecx,ecx
    pxor xmm2,xmm2
.inputs:
    rms_input_pair
    movss [r13+RMS_X+rcx*4],xmm0
    movss [r13+RMS_W+rcx*4],xmm1
    mov dword [r13+RMS_OUT+rcx*4],0x7fc00000 ; even zero outputs must be written
    mulss xmm0,xmm0
    addss xmm2,xmm0
    inc ecx
    cmp ecx,1024
    jb .inputs
    mulss xmm2,[inv_n]
    addss xmm2,[epsilon]
    sqrtss xmm2,xmm2
    lea rdi,[r13+PQ]
    lea rsi,[packet_start]
    mov ecx,packet_dw
    rep movsd
    ; Patch RSRC1/2/3 from each original AMD kernel descriptor.
%macro patch_kd 3
    lea rsi,[compute_payload+%2]
    mov rax,[rsi+48]
    mov [r13+PQ+%1-packet_start],rax
    or dword [r13+PQ+%1-packet_start+4],%3
    mov eax,[rsi+44]
    mov [r13+PQ+%1-packet_start+16],eax
%endmacro
    patch_kd hello_rsrc,0,0
    patch_kd rms_rsrc,4096,0x8000 ; one LDS allocation unit
    flush_vram
    mov dword [r9+0x900*4],4
    test dword [r8+0x1fab*4],1
    jnz .occupied
    lea rdi,[r8+0x1fa9*4]
    lea rsi,[r13+MQD+128*4]
    mov ecx,56
    rep movsd
    mov dword [r8+0x1fab*4],1
    mov dword [r9+0x900*4],0
    mov dword [compute_stage],6
    call trace_compute
    mov qword [r13+PTRS+8],packet_dw
    flush_vram
    mov qword [rbx+24],packet_dw
    wait_eq [r13+PTRS+24],0x1201
    wait_eq [r13+PTRS+16],0x1201
    mfence
    mov dword [compute_stage],7
    call trace_compute
    xor ecx,ecx
.check:
    lea eax,[rcx+rcx*2+17]
    cmp [r13+INT_OUT+rcx*4],eax
    jne .mismatch
    rms_input_pair
    movd eax,xmm0
    cmp eax,[r13+RMS_X+rcx*4]
    jne .mismatch
    movd eax,xmm1
    cmp eax,[r13+RMS_W+rcx*4]
    jne .mismatch
    mulss xmm0,xmm1
    divss xmm0,xmm2
    subss xmm0,[r13+RMS_OUT+rcx*4]
    movd eax,xmm0
    and eax,0x7fffffff
    cmp eax,[epsilon]            ; rejects NaNs and infinities too
    jae .mismatch
    inc ecx
    cmp ecx,1024
    jb .check
    lea rax,[compute_pass]
    ret
.mismatch:
    mov eax,ecx
    jmp compute_failed
.occupied:
    mov dword [r9+0x900*4],0
    jmp .busy

one_eighth: dd 0.125
quarter: dd 0.25
inv_n: dd 0.0009765625
epsilon: dd 1.0e-5

; PM4 SET_SH_REG offsets are relative to 0x2c00. Wave32, 256 threads.
%macro dispatch 5
    dd 0xc0027600,0x20c
    dq (WORK_VA+KERNELS+%1+256)>>8
    dd 0xc0027600,0x212
%2: dq 0
    dd 0xc0017600,0x228,0
    dd 0xc0037600,0x21b,0,0,0
    dd 0xc0027600,0x240
    dq WORK_VA+KARGS+%3
    dd 0xc0017600,0x215,0
    dd 0xc0087600,0x204,0,0,0,256,1,1,0,0
    dd 0xc0031500,%4,1,1,0x8005
    ; RELEASE_MEM, cache writeback/invalidate, no interrupt
    dd 0xc0064900,0x70f514,0x40000000
    dq WORK_VA+PTRS+%5
    dq 0x1201
    dd 0
%endmacro
packet_start:
    dispatch 0,hello_rsrc,0,4,24
    dispatch 4096,rms_rsrc,64,1,16
packet_dw equ ($-packet_start)/4
