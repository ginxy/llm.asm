; Experimental single-PF R9700 cold start. No EFI calls or host-memory DMA.
; Register layout and protocol adapted from tinygrad runtime/support/am
; at 7fddbdc19be8cb303b821841280d72b9785f3961 (see tinygrad-LICENSE).
; Use only on a dedicated cold-booted board. Never reset a live engine.
WORK_PA equ 0x7f0000000          ; 256 MiB below end of 32 GiB VRAM
WORK_VA equ 0x400000000000       ; GPU virtual, VMID 0
; First MiB is PSP staging. Offsets below are relative to WORK_PA.
PSP_RING equ 0x100000
PSP_CMD  equ 0x110000
PSP_DONE equ 0x111000
SMU_DATA equ 0x114000
ROOT_PT  equ 0x120000
SCRATCH  equ 0x124000
MQD      equ 0x130000
PQ       equ 0x131000
PTRS     equ 0x132000
EOP      equ 0x133000
KERNELS  equ 0x140000
KARGS    equ 0x142000
INT_OUT  equ 0x143000
RMS_X    equ 0x144000
RMS_W    equ 0x145000
RMS_OUT  equ 0x146000

c_preflight: db 'preflight',0
compute_ready: db 'R9700 preflight PASS. No GPU writes issued.',13,10,0
c_compute: db 'compute',0
compute_skip: db 'Compute unavailable. Requires a cold R9700 with full ReBAR.',13,10
              db 'QEMU virtual VGA cannot run the native driver.',13,10
              db 'For a Windows HIP test use start-r9700-compute.cmd.',13,10,0
compute_layout: db 'Compute stopped. Unsupported IP or memory layout.',13,10,0
compute_busy: db 'Compute refused. GPU already in use or not ready.',13,10,0
compute_once: db 'Compute already attempted. Power cycle required.',13,10,0
compute_error: db 'Compute stopped. Power cycle before retry.',13,10,0
compute_pass: db 'R9700 compute PASS / 1024 integers + 1024 RMSNorm floats',13,10,0
compute_step: db ' stage=',0
compute_value: db ' detail=',0
compute_start: db 'Experimental R9700 cold start',13,10,0

rdna_preflight:
    mov byte [compute_dry],1
    jmp rdna_report
rdna_compute:
    mov byte [compute_dry],0
    say compute_start
%ifdef RDNA_STANDALONE
    call trace_flush
%endif
rdna_report:
    push rbp
    call rdna_run
    pop rbp
    mov rdi,rax
    call puts
    say compute_step
    mov eax,[compute_stage]
    call hex
    say compute_value
    mov eax,[compute_detail]
    call hex
    call nl
    ret

; All waits are bounded even without a usable ACPI timer. No subroutine
; frames may be outstanding when jumping to compute_failed.
%ifndef RDNA_POLL_LIMIT
%define RDNA_POLL_LIMIT 10000000
%endif
%macro wait_bit 2
    mov ecx,RDNA_POLL_LIMIT
%%again:
    mov eax,%1
    cmp eax,-1
    je compute_failed
    test eax,%2
    jnz %%done
    pause
    dec ecx
    jnz %%again
    jmp compute_failed
%%done:
%endmacro

%macro wait_eq 2
    mov ecx,RDNA_POLL_LIMIT
%%again:
    mov eax,%1
    cmp eax,%2
    je %%done
    pause
    dec ecx
    jnz %%again
    jmp compute_failed
%%done:
%endmacro

%macro flush_vram 0
    mfence
    mov dword [rbp],0             ; NBIO HDP flush remap
    mfence
%endmacro
%include "drivers/amd_rdna4/vm.inc"

; Select a checked discovery segment, keeping the entire register range
; inside BAR5. 64-bit discovery entries must fit the direct MMIO window.
%macro ip_window 5
    mov dword [compute_stage],0x400000+%2
    mov dword [compute_detail],0
    mov rsi,[compute_ip+%2*8]
    test rsi,rsi
    jz .layout
    mov eax,[rsi+4]
    and eax,0xffffff
    mov [compute_detail],eax
    cmp eax,%3
    jne .layout
    cmp byte [rsi+3],%4
    jbe .layout
    mov eax,[compute_stride]
    imul eax,%4
    mov edx,[rsi+rax+8]
    cmp dword [compute_stride],8
    jne %%narrow
    cmp dword [rsi+rax+12],0
    jne .layout
%%narrow:
    test edx,edx
    jz .layout
    lea rax,[rdx*4+(%5+1)*4]
    cmp rax,rcx
    ja .layout
    lea %1,[rdi+rdx*4]
%endmacro

; Retain the last attempted stage on COM1 even if the display disappears.
; Do not use GOP during device programming.
trace_compute:
    push rax
    push rcx
    push rdx
    mov al,'G'
    call emit_serial_only
    mov edx,[compute_stage]
    mov ecx,8
.hex:
    rol edx,4
    mov eax,edx
    and eax,15
    add al,'0'
    cmp al,'9'
    jbe .out
    add al,7
.out:
    call emit_serial_only
    loop .hex
    mov al,13
    call emit_serial_only
    mov al,10
    call emit_serial_only
%ifdef RDNA_STANDALONE
    call trace_stage
%endif
    pop rdx
    pop rcx
    pop rax
    ret

rdna_run:
    cld
    lea rax,[compute_once]
    cmp byte [compute_used],0
    jne .ret
    mov dword [compute_stage],0
    mov dword [compute_detail],0
    mov rsi,[gpu_pci_record]
    lea rax,[compute_skip]
    test rsi,rsi
    jz .ret
    cmp dword [rsi+4],0x75511002
    jne .ret
    lea rdx,[bar_lengths]
    lea rcx,[pci_list]
    sub rdx,rcx
    add rdx,rsi
    mov rdi,[gpu_ecam]
    push rdx
    call rdna_discover
    pop rdx
    lea rcx,[rdna_ok]
    cmp rax,rcx
    jne .ret
    mov rax,0x800000000
    cmp [rdna_bytes],rax
    jne .layout
    mov rsi,[gpu_pci_record]
    mov rdi,[gpu_ecam]
    mov rbx,[rsi+24]
    test rbx,rbx
    jz .layout
    mov rax,[rdi+24]
    mov ecx,eax
    and ecx,7
    cmp ecx,4
    jne .layout
    and rax,-16
    cmp rax,rbx
    jne .layout
    cmp qword [rdx+24],32
    jb .layout
    mov r13,WORK_PA
    add r13,[rsi+8]
    lea rax,[r13+0x200000]
    cmp [fb],rax
    jae .clear
    mov rax,[fb]
    add rax,[fb_size]
    jc .layout
    cmp rax,r13
    ja .layout
.clear:
    mov rdi,[rsi+48]
    mov rcx,[rdx+48]
    cmp rcx,0x100000
    ja .layout
    ip_window r8,11,0x01000c,0,0x1fe0
    ip_window r9,11,0x01000c,1,0x4e7c
    ip_window r10,34,0x000104,0,0x610
    ip_window r11,108,0x010306,2,0x1ce
    ip_window r12,255,0x02000e,0,0x91
    ip_window r15,1,0x02000e,0,0x29a
    mov dword [compute_stage],0x40002a
    mov dword [compute_detail],0
    mov rsi,[compute_ip+42*8]
    test rsi,rsi
    jz .layout
    mov eax,[rsi+4]
    and eax,0xffffff
    mov [compute_detail],eax
    cmp word [rsi+4],7
    jne .layout
    movzx eax,byte [rsi+6]
    cmp eax,1
    ja .layout
    inc eax
    mov [compute_sdma],eax
    mov dword [compute_stage],0x500000
    mov dword [compute_detail],0
    ; Packet offsets are relative to SH_REG_START, so require the
    ; standard GC segment zero. Reject virtual functions.
    lea rax,[rdi+0x1260*4]
    cmp r8,rax
    jne .layout
    test byte [rdi+0xde5*4],1
    jnz .layout
    mov ebp,[r11+0x12d*4]
    test ebp,ebp
    jz .layout
    test ebp,3
    jnz .layout
    lea rax,[rbp+4]
    cmp rax,rcx
    ja .layout
    add rbp,rdi
    mov r14d,[r10+0x554*4]
    and r14d,0xffffff
    mov eax,[r10+0x555*4]
    and eax,0xffffff
    sub eax,r14d
    cmp eax,2047
    jne .layout
    shl r14,24
    mov rax,WORK_PA
    add r14,rax
    mov dword [compute_stage],0x500001
    cmp dword [r12+(64+71)*4],0  ; existing PSP ring
    jne .busy
    mov dword [compute_stage],0x500002
    test dword [r10+0x564*4],1   ; MMVM_CONTEXT0_CNTL
    jnz .busy
    mov dword [compute_stage],0x500003
    test dword [r8+0x1624*4],1   ; GCVM_CONTEXT0_CNTL
    jnz .busy
    mov dword [compute_stage],0x500004
    cmp dword [r12+(64+81)*4],-1
    je .busy
    jmp .ready_check
.layout:
    lea rax,[compute_layout]
.ret:
    ret
.busy:
    lea rax,[compute_busy]
    ret
.ready_check:
    cmp dword [r12+(64+81)*4],0
    jne .begin
    mov eax,[r12+(64+35)*4]
    cmp eax,-1
    je .busy
    test eax,0x80000000
    jz .busy
.begin:
    mov dword [compute_stage],0
    lea rax,[compute_ready]
    cmp byte [compute_dry],0
    jne .ret
    mov byte [compute_used],1
    mov dword [compute_stage],1
    call trace_compute
    mov rdi,r13
    xor eax,eax
    mov ecx,0x200000/8
    rep stosq
    ; Four levels relative to CONTEXT0_START. Map only the range from
    ; the queue through the last output buffer, with no system PTEs.
    mov rax,WORK_PA+ROOT_PT+4097
    mov [r13+ROOT_PT],rax
    add rax,4096
    mov [r13+ROOT_PT+4096],rax
    add rax,4096
    mov [r13+ROOT_PT+8192],rax
    lea rdi,[r13+ROOT_PT+12288+PQ/4096*8]
    mov rax,0x80c0000000000071 | (WORK_PA+PQ)
    mov ecx,(RMS_OUT-PQ)/4096+1
.pt:
    stosq
    add rax,4096
    loop .pt
    flush_vram
    mov rax,WORK_PA+ROOT_PT+4097
    cmp [r13+ROOT_PT],rax
    jne compute_failed
    init_MM
    %include "drivers/amd_rdna4/psp.inc"
    %include "drivers/amd_rdna4/queue.inc"

compute_failed:
    mov [compute_detail],eax
    lea rax,[compute_error]
    ret

; Allow at least 20 ms at up to 6 GHz. RDTSC uses only caller scratch.
compute_delay:
    rdtsc
    mov ecx,eax
.delay:
    pause
    rdtsc
    sub eax,ecx
    cmp eax,120000000
    jb .delay
    ret

align 16, db 0
compute_payload: incbin "build/rdna4.bin"
compute_end:
