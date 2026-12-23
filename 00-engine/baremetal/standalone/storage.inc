; xHCI Bulk-Only Transport for a single USB mass-storage interface, LUN 0.
; Reserved pages between the existing HID rings and XK_DEVPOOL.
%define D_OUT 0x180
%define D_CBW 0xc000
%define D_CSW 0xc040
%define D_BUF 0xd000

; Called while enumerating, before interrupts are armed. Require one
; SCSI transparent BOT interface, two bulk endpoints and no alternate mode.
disk_config:
    cmp byte [trace_early],1
    jne .bad
    cmp dword [r14+D_IN+XP_SLOT],0
    jne .bad
    lea rsi,[r15+XK_BUF]
    cmp byte [rsi+4],1
    jne .bad
    cmp word [rsi],0x0209
    jne .bad
    cmp dword [rsi+9],0x00000409
    jne .bad
    cmp dword [rsi+13],0x50060802
    jne .bad
    movzx edi,word [rsi+2]
    cmp edi,512
    ja .bad
    add rdi,rsi
    add rsi,18
    mov dword [r14+D_OUT+XP_DCI],0
    mov dword [r14+D_IN+XP_DCI],0
.parse:
    cmp rsi,rdi
    je .parsed
    lea rax,[rsi+7]
    cmp rax,rdi
    ja .bad
    cmp word [rsi],0x0507
    jne .bad
    cmp byte [rsi+3],2
    jne .bad
    movzx eax,byte [rsi+2]
    lea rbx,[r14+D_OUT]
    test al,128
    jz .dir
    lea rbx,[r14+D_IN]
.dir:
    and eax,15
    jz .bad
    add eax,eax
    test byte [rsi+2],128
    jz .dci
    inc eax
.dci:
    mov [rbx+XP_DCI],eax
    movzx eax,word [rsi+4]
    cmp eax,512
    je .size
    cmp eax,1024
    jne .bad
.size:
    mov [rbx+XP_MPS],eax
    add rsi,7
    lea rax,[rsi+6]
    cmp rax,rdi
    ja .parse
    cmp word [rsi],0x3006               ; SuperSpeed companion
    jne .parse
    add rsi,6
    jmp .parse
.parsed:
    cmp dword [r14+D_OUT+XP_DCI],0
    je .bad
    cmp dword [r14+D_IN+XP_DCI],0
    je .bad
    movzx r8d,byte [r15+XK_BUF+5]
    shl r8d,16
    or r8d,0x900
    xor r9d,r9d
    xor r10d,r10d
    call xk_ctrl_xfer
    test eax,eax
    jnz .bad
    lea rdi,[r15+XK_INCTX]
    mov ecx,4096/8
    xor eax,eax
    rep stosq
    mov dword [r15+XK_INCTX+4],1
    mov rsi,[r14+XS_DEVCTXP]
    mov edi,[r14+XS_CSZ]
    lea rdi,[r15+XK_INCTX+rdi]
    mov eax,[r14+D_OUT+XP_DCI]
    cmp eax,[r14+D_IN+XP_DCI]
    cmovb eax,[r14+D_IN+XP_DCI]
    shl eax,27
    mov edx,[rsi]
    and edx,0x07ffffff
    or eax,edx
    stosd
    add rsi,4
    movsd
    movsd
    movsd
    lea rbx,[r14+D_OUT]
    lea rsi,[r15+0xa000]
    mov edx,2
    call .endpoint
    lea rbx,[r14+D_IN]
    lea rsi,[r15+0xb000]
    mov edx,6
    call .endpoint
    lea r8,[r15+XK_INCTX]
    xor r9d,r9d
    mov r10d,[r14+XS_SLOT]
    shl r10d,24
    or r10d,12<<10
    call xk_cmd
    test eax,eax
    jnz .bad
    mov eax,[r14+XS_SLOT]
    mov [r14+D_IN+XP_SLOT],eax
    mov [r14+D_OUT+XP_SLOT],eax
    xor eax,eax
    ret
.bad:
    mov eax,1
    ret
.endpoint:
    mov [rbx+XP_RING],rsi
    mov dword [rbx+XP_IDX],0
    mov dword [rbx+XP_CYC],1
    mov eax,[rbx+XP_DCI]
    bts [r15+XK_INCTX+4],eax
    inc eax
    imul eax,[r14+XS_CSZ]
    lea rdi,[r15+XK_INCTX+rax]
    mov eax,[rbx+XP_MPS]
    shl eax,16
    lea eax,[rax+rdx*8+6]
    mov [rdi+4],eax
    or rsi,1
    mov [rdi+8],rsi
    mov dword [rdi+16],512
    ret

; rbx = pipe, r8 = DMA buffer, r9d = exact byte count. Preserve r12-r15.
disk_bulk:
    mov rdi,[rbx+XP_RING]
    lea rsi,[rbx+XP_IDX]
    mov eax,[rsi]
    shl eax,4
    add rax,rdi
    mov [disk_wait],rax
    mov dword [disk_status],0
    mov r10d,(1<<10)|(1<<5)|(1<<2)
    call xk_ring_enq
    mov rax,[r14+XS_DB]
    mov ecx,[rbx+XP_SLOT]
    mov edx,[rbx+XP_DCI]
    sfence
    mov [rax+rcx*4],edx
    mov ebx,10000
.wait:
    call xhci_kbd_poll
    mov eax,[disk_status]
    test eax,eax
    jnz .result
    mov ecx,100
    call xk_udelay
    dec ebx
    jnz .wait
.result:
    mov qword [disk_wait],0
    cmp eax,1<<24                       ; success with zero residual
    setne al
    movzx eax,al
    ret

; eax = logical sector, dl = opcode, ecx = transfer length.
disk_read:
    mov dl,0x28
    mov ecx,512
disk_scsi:
    lea rdi,[r15+D_CBW]
    mov dword [rdi],'USBC'
    inc dword [disk_tag]
    mov esi,[disk_tag]
    mov [rdi+4],esi
    mov [rdi+8],ecx
    mov byte [rdi+12],128
    cmp dl,0x2a
    jne .in
    mov byte [rdi+12],0
.in:
    mov byte [rdi+14],10
    cmp dl,0x03                         ; REQUEST SENSE(6)
    ja .long
    mov byte [rdi+14],6
.long:
    mov [rdi+15],dl
    bswap eax
    mov [rdi+17],eax
    cmp dl,0x03
    jne .blocks
    mov byte [rdi+19],18
.blocks:
    mov byte [rdi+23],0
    cmp ecx,512
    jne .cbw
    mov byte [rdi+23],1
.cbw:
    lea rbx,[r14+D_OUT]
    mov r8,rdi
    mov r9d,31
    call disk_bulk
    test eax,eax
    jnz .bad
    mov r9d,[r15+D_CBW+8]
    test r9d,r9d
    jz .csw
    lea rbx,[r14+D_IN]
    cmp byte [r15+D_CBW+12],128
    je .data
    lea rbx,[r14+D_OUT]
.data:
    lea r8,[r15+D_BUF]
    call disk_bulk
    test eax,eax
    jnz .bad
.csw:
    lea rbx,[r14+D_IN]
    lea r8,[r15+D_CSW]
    mov r9d,13
    call disk_bulk
    test eax,eax
    jnz .bad
    cmp dword [r15+D_CSW],'USBS'
    jne .bad
    mov eax,[disk_tag]
    cmp eax,[r15+D_CSW+4]
    jne .bad
    cmp dword [r15+D_CSW+8],0
    jne .bad
    cmp byte [r15+D_CSW+12],0
    je .ok
    cmp byte [r15+D_CBW+15],0         ; TUR may report UNIT ATTENTION
    jne .bad
    cmp byte [r15+D_CSW+12],1
    jne .bad
    mov eax,1                           ; TUR check condition, request sense
    clc
    ret
.ok:
    xor eax,eax
    clc
    ret
.bad:
    stc
    ret

; A successful REQUEST SENSE only describes the last failure. A fresh
; TEST UNIT READY must actually succeed before capacity or sector I/O.
disk_ready:
    mov r12d,12
.try:
    xor eax,eax
    xor edx,edx
    xor ecx,ecx
    call disk_scsi
    jc .bad
    test eax,eax
    jz .ok
    xor eax,eax
    mov dl,3
    mov ecx,18
    call disk_scsi
    jc .bad
    mov al,[r15+D_BUF]
    and al,0x7f
    cmp al,0x70                         ; current fixed-format sense
    je .fixed
    cmp al,0x72                         ; current descriptor-format sense
    jne .bad
    mov al,[r15+D_BUF+1]
    jmp .key
.fixed:
    mov al,[r15+D_BUF+2]
.key:
    and al,15
    cmp al,2                            ; NOT READY
    je .retry
    cmp al,6                            ; UNIT ATTENTION
    jne .bad
.retry:
    dec r12d
    jz .bad
    mov ecx,100
    call xk_mdelay
    jmp .try
.bad:
    stc
    ret
.ok:
    clc
    ret

; FAT32 read-only traversal. No FAT, directory, partition or boot record writes.
; Only the first MBR partition or an unpartitioned volume is supported.
trace_attach:
    cmp byte [trace_early],1
    jne .out
    cmp byte [xhci_active],1
    jne .out
    mov r15,[xhci_dma_pa]
    lea r14,[r15+XK_ST]
    cmp dword [r14+D_IN+XP_SLOT],0
    je .out
    mov dword [disk_phase],1
    call disk_ready
    jc .out
    xor eax,eax
    mov dl,0x25                       ; READ CAPACITY(10)
    mov ecx,8
    call disk_scsi
    jc .out
    lea rbp,[r15+D_BUF]
    cmp dword [rbp+4],0x00020000      ; 512 byte logical block, big endian
    jne .out
    mov eax,[rbp]
    bswap eax
    cmp eax,-1                          ; requires READ CAPACITY(16)
    je .out
    mov [disk_last],eax
    mov dword [disk_phase],2
    xor eax,eax
    call disk_read
    jc .out
    cmp word [rbp+510],0xaa55
    jne .out
    cmp dword [rbp+82],'FAT3'
    je .volume
    mov al,[rbp+450]
    cmp al,0x0b
    je .mbr
    cmp al,0x0c
    jne .out
.mbr:
    mov eax,[rbp+454]
    test eax,eax
    jz .out
    cmp eax,[disk_last]
    ja .out
    mov [disk_base],eax
    mov ecx,[rbp+458]                   ; MBR partition length in sectors
    test ecx,ecx
    jz .out
    dec ecx
    add ecx,eax
    jc .out
    cmp ecx,[disk_last]
    ja .out
    mov [disk_last],ecx
    call disk_read
    jc .out
.volume:
    mov dword [disk_phase],3
    cmp word [rbp+510],0xaa55
    jne .out
    cmp word [rbp+11],512
    jne .out
    cmp dword [rbp+17],0                ; no fixed root or 16-bit sector count
    jne .out
    cmp word [rbp+22],0
    jne .out
    cmp dword [rbp+82],'FAT3'
    jne .out
    mov eax,[rbp+32]                    ; BPB_TotSec32 within partition
    test eax,eax
    jz .out
    dec eax
    add eax,[disk_base]
    jc .out
    cmp eax,[disk_last]
    ja .out
    mov [disk_last],eax
    movzx eax,byte [rbp+13]
    test eax,eax
    jz .out
    lea edx,[rax-1]
    test eax,edx
    jnz .out
    mov [disk_spc],eax
    movzx eax,word [rbp+14]
    test eax,eax
    jz .out
    add eax,[disk_base]
    jc .out
    mov [disk_fat],eax
    cmp dword [rbp+36],0
    je .out
    add eax,[rbp+36]
    jc .out
    mov [disk_fat_end],eax
    test word [rbp+40],0x80
    jz .mirrored
    test word [rbp+40],15               ; never follow an inactive FAT
    jnz .out
.mirrored:
    movzx eax,byte [rbp+16]
    test eax,eax
    jz .out
    cmp eax,2
    ja .out
    mul dword [rbp+36]
    test edx,edx
    jnz .out
    add eax,[disk_fat]
    jc .out
    cmp eax,[disk_last]
    ja .out
    mov [disk_data],eax
    mov eax,[rbp+44]
    mov [disk_cluster],eax
    mov dword [disk_budget],256
    mov dword [disk_phase],4
.root:
    call .cluster
    jc .out
.sector:
    dec dword [disk_budget]
    js .out
    mov eax,r12d
    call disk_read
    jc .out
    mov rdi,rbp
    mov ecx,16
.entry:
    cmp byte [rdi],0
    je .out
    mov rax,[trace_name]
    cmp [rdi],rax
    jne .skip
    cmp word [rdi+8],'LO'
    jne .skip
    cmp byte [rdi+10],'G'
    jne .skip
    test byte [rdi+11],0x1f
    jnz .out
    cmp dword [rdi+28],TRACE_SECTORS*512
    jne .out
    movzx eax,word [rdi+20]
    shl eax,16
    mov ax,[rdi+26]
    mov [disk_cluster],eax
    jmp .file
.skip:
    add rdi,32
    loop .entry
    inc r12d
    dec r13d
    jnz .sector
    call .next
    jc .out
    jmp .root
.file:
    mov dword [disk_phase],5
    call .cluster
    jc .out
.map:
    mov eax,[disk_index]
    lea rdi,[trace_lba]
    mov [rdi+rax*4],r12d
    inc dword [disk_index]
    cmp dword [disk_index],TRACE_SECTORS
    je .ready
    inc r12d
    dec r13d
    jnz .map
    call .next
    jc .out
    jmp .file
.ready:
    ; A cycle, cross-linked continuation or overlong chain cannot end here.
    call .next
    jc .out
    cmp dword [disk_cluster],0x0ffffff8
    jb .out
    mov dword [disk_phase],6
    mov byte [trace_live],1
    jmp trace_flush
.out:
    ret
.cluster:
    mov eax,[disk_cluster]
    cmp eax,0x0ffffff0
    jae .bad
    sub eax,2
    jc .bad
    mov r13d,[disk_spc]
    mul r13d
    test edx,edx
    jnz .bad
    add eax,[disk_data]
    jc .bad
    mov r12d,eax
    dec eax
    add eax,r13d
    jc .bad
    cmp eax,[disk_last]
    ja .bad
    clc
    ret
.next:
    mov eax,[disk_cluster]
    shr eax,7
    add eax,[disk_fat]
    jc .bad
    cmp eax,[disk_fat_end]
    jae .bad
    call disk_read
    jc .bad
    mov eax,[disk_cluster]
    and eax,127
    mov eax,[rbp+rax*4]
    and eax,0x0fffffff
    mov [disk_cluster],eax
    clc
    ret
.bad:
    stc
    ret

; Only changed sectors of the newly allocated file can be written. Compare
; all 512 bytes against our own last snapshot immediately before WRITE(10).
; Read the sector back before advancing the RAM copy. Fail closed on change.
trace_flush:
    cmp byte [trace_live],1
    jne .out
    cmp byte [trace_busy],0
    jne .out
    mov byte [trace_busy],1
    call trace_pack
    mov r15,[xhci_dma_pa]
    lea r14,[r15+XK_ST]
    xor r12d,r12d
.next:
    lea rsi,[trace_saved]
    lea rdi,[trace_new]
    add rsi,r12
    add rdi,r12
    mov ecx,64
    repe cmpsq
    je .skip
    mov eax,r12d
    shr eax,9
    lea rdi,[trace_lba]
    mov r13d,[rdi+rax*4]
    mov eax,r13d
    call disk_read
    jc .error
    lea rsi,[trace_saved]
    add rsi,r12
    lea rdi,[r15+D_BUF]
    mov ecx,64
    repe cmpsq
    jne .error
    lea rdi,[r15+D_BUF]
    lea rsi,[trace_new]
    add rsi,r12
    mov ecx,64
    rep movsq
    mov eax,r13d
    mov dl,0x2a
    mov ecx,512
    call disk_scsi
    jc .error
    mov eax,r13d
    call disk_read
    jc .error
    lea rdi,[r15+D_BUF]
    lea rsi,[trace_new]
    add rsi,r12
    mov ecx,64
    repe cmpsq
    jne .error
    lea rsi,[r15+D_BUF]
    lea rdi,[trace_saved]
    add rdi,r12
    mov ecx,64
    rep movsq
.skip:
    add r12d,512
    cmp r12d,TRACE_SECTORS*512
    jb .next
    mov byte [trace_busy],0
.out:
    ret
.error:
    mov byte [trace_live],0
    mov byte [trace_busy],0
    say trace_error
    ret

disk_has_keyboard:
    cmp byte [xhci_active],0
    je .out
    mov rax,[xhci_dma_pa]
    cmp dword [rax+XK_ST+XS_PIPE_K+XP_SLOT],0
.out:
    ret

; Keep register state intact at the optional compute driver's serial markers.
; Suppress GOP even on a logging failure during active GPU programming.
trace_stage:
    push rbx
    push rbp
    push rsi
    push rdi
    push r8
    push r9
    push r10
    push r11
    push r12
    push r13
    push r14
    push r15
    movzx eax,byte [draw_enabled]
    push rax
    mov byte [draw_enabled],0
    call trace_flush
    pop rax
    mov [draw_enabled],al
    pop r15
    pop r14
    pop r13
    pop r12
    pop r11
    pop r10
    pop r9
    pop r8
    pop rdi
    pop rsi
    pop rbp
    pop rbx
    ret

trace_finish:
    call trace_flush
    cmp byte [trace_live],1
    jne .out
    xor eax,eax
    mov dl,0x35                         ; best-effort SYNCHRONIZE CACHE(10)
    xor ecx,ecx
    call disk_scsi
.out:
    ret
