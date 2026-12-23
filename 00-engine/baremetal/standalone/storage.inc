; xHCI Bulk-Only Transport for a single USB mass-storage interface, LUN 0.
; Reserved pages between the existing HID rings and XK_DEVPOOL.
%define D_OUT 0x180
%define D_CBW 0xc000
%define D_CSW 0xc040
%define D_BUF 0xd000

c_ls: db 'ls',0
disk_unavail_msg: db 'USB FAT32 volume unavailable. Check boot media.',13,10,0
disk_dir_tag: db '  <DIR>',13,10,0
disk_bytes_tag: db ' B',13,10,0
cat_usage_msg: db 'Usage: cat <8.3-file>   (try ls or cat GUIDE.TXT)',13,10,0
cat_badname_msg: db 'Use an 8.3 root filename (try ls).',13,10,0
cat_notfound_msg: db 'File not found in USB root. Run ls.',13,10,0
cat_empty_msg: db '(empty file)',13,10,0
cat_chain_msg: db 13,10,'[read error on FAT32 chain]',13,10,0
cat_trunc_msg: db '[truncated at 32 KiB]',13,10,0
cat_more_msg: db '-- more (Space/Enter=next, a=all, q=quit) --',0
cat_more_clr: db 13,'                                            ',13,0

; Called while enumerating, before interrupts are armed. Require one
; SCSI transparent BOT interface, two bulk endpoints and no alternate mode.
disk_config:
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
    push rdi
    push rcx
    mov rdi,rsi
    xor eax,eax
    mov ecx,4096/8
    rep stosq
    pop rcx
    pop rdi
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
    push r8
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
    pop r8
    mov qword [disk_wait],0
    cmp eax,1<<24                       ; success with zero residual
    je .ok
    ; REQUEST SENSE(6) data stage may legitimately return 8..17 sense bytes (CC_SHORT_PKT).
    lea rdx,[r15+D_BUF]
    cmp r8,rdx
    jne .fail
    cmp byte [r15+D_CBW+15],0x03
    jne .fail
    mov edx,eax
    shr edx,24
    cmp edx,13                          ; CC_SHORT_PKT
    jne .fail
    and eax,0x00ffffff
    cmp eax,10                          ; at least 8 of 18 sense bytes transferred
    ja .fail
.ok:
    xor eax,eax
    ret
.fail:
    mov eax,1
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
    mov byte [rdi+12],0
    test ecx,ecx
    jz .dir_set
    cmp dl,0x2a
    je .dir_set
    mov byte [rdi+12],128
.dir_set:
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
    mov qword [r15+D_BUF],0
    mov qword [r15+D_BUF+8],0
    mov qword [r15+D_BUF+16],0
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
    je .res_ok
    cmp byte [r15+D_CBW+15],0x03
    jne .bad
    cmp dword [r15+D_CSW+8],10
    ja .bad
.res_ok:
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

; Checked FAT32 cluster -> LBA translation (r12d = start LBA, r13d = sectors/cluster).
fat_cluster_lba:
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
.bad:
    stc
    ret

; Checked FAT32 cluster advance ([disk_cluster] -> next cluster in FAT).
fat_next_cluster:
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

; FAT32 read-only traversal across all active xHCI controllers.
; No FAT, directory, partition or boot record writes.
; Only the first MBR partition or an unpartitioned volume is supported.
trace_attach:
    cmp byte [xhci_active],1
    jne .ret_early
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp,8
    mov dword [rsp],0                   ; candidate controller index
.try_ctrl:
    mov ecx,[rsp]
    cmp dword [xhci_live_count],0
    jne .from_live
    test ecx,ecx
    jnz .out
    mov r15,[xhci_dma_pa]
    jmp .check_slot
.from_live:
    cmp ecx,[xhci_live_count]
    jae .out
    lea rax,[xhci_live_dma]
    mov r15,[rax+rcx*8]
.check_slot:
    inc dword [rsp]
    test r15,r15
    jz .try_ctrl
    lea r14,[r15+XK_ST]
    cmp dword [r14+D_IN+XP_SLOT],0
    je .try_ctrl
    mov dword [disk_base],0
    mov dword [disk_index],0
    mov byte [disk_mounted],0
    mov dword [disk_phase],1
    call disk_ready
    jc .try_ctrl
    xor eax,eax
    mov dl,0x25                       ; READ CAPACITY(10)
    mov ecx,8
    call disk_scsi
    jc .try_ctrl
    lea rbp,[r15+D_BUF]
    cmp dword [rbp+4],0x00020000      ; 512 byte logical block, big endian
    jne .try_ctrl
    mov eax,[rbp]
    bswap eax
    cmp eax,-1                          ; requires READ CAPACITY(16)
    je .try_ctrl
    mov [disk_last],eax
    mov dword [disk_phase],2
    xor eax,eax
    call disk_read
    jc .try_ctrl
    cmp word [rbp+510],0xaa55
    jne .try_ctrl
    cmp dword [rbp+82],'FAT3'
    je .volume
    mov al,[rbp+450]
    cmp al,0x0b
    je .mbr
    cmp al,0x0c
    jne .try_ctrl
.mbr:
    mov eax,[rbp+454]
    test eax,eax
    jz .try_ctrl
    cmp eax,[disk_last]
    ja .try_ctrl
    mov [disk_base],eax
    mov ecx,[rbp+458]                   ; MBR partition length in sectors
    test ecx,ecx
    jz .try_ctrl
    dec ecx
    add ecx,eax
    jc .try_ctrl
    cmp ecx,[disk_last]
    ja .try_ctrl
    mov [disk_last],ecx
    call disk_read
    jc .try_ctrl
.volume:
    mov dword [disk_phase],3
    cmp word [rbp+510],0xaa55
    jne .try_ctrl
    cmp word [rbp+11],512
    jne .try_ctrl
    cmp dword [rbp+17],0                ; no fixed root or 16-bit sector count
    jne .try_ctrl
    cmp word [rbp+22],0
    jne .try_ctrl
    cmp dword [rbp+82],'FAT3'
    jne .try_ctrl
    mov eax,[rbp+32]                    ; BPB_TotSec32 within partition
    test eax,eax
    jz .try_ctrl
    dec eax
    add eax,[disk_base]
    jc .try_ctrl
    cmp eax,[disk_last]
    ja .try_ctrl
    mov [disk_last],eax
    movzx eax,byte [rbp+13]
    test eax,eax
    jz .try_ctrl
    lea edx,[rax-1]
    test eax,edx
    jnz .try_ctrl
    mov [disk_spc],eax
    movzx eax,word [rbp+14]
    test eax,eax
    jz .try_ctrl
    add eax,[disk_base]
    jc .try_ctrl
    mov [disk_fat],eax
    cmp dword [rbp+36],0
    je .try_ctrl
    add eax,[rbp+36]
    jc .try_ctrl
    mov [disk_fat_end],eax
    test word [rbp+40],0x80
    jz .mirrored
    test word [rbp+40],15               ; never follow an inactive FAT
    jnz .try_ctrl
.mirrored:
    movzx eax,byte [rbp+16]
    test eax,eax
    jz .try_ctrl
    cmp eax,2
    ja .try_ctrl
    mul dword [rbp+36]
    test edx,edx
    jnz .try_ctrl
    add eax,[disk_fat]
    jc .try_ctrl
    cmp eax,[disk_last]
    ja .try_ctrl
    mov [disk_data],eax
    mov eax,[rbp+44]
    mov [disk_root_clus],eax
    mov [xhci_disk_dma],r15
    mov byte [disk_mounted],1
    cmp byte [trace_early],1
    jne .out                            ; read-only FAT32 mounted for ls/cat; logging disabled
    mov [disk_cluster],eax
    mov dword [disk_budget],256
    mov dword [disk_phase],4
.root:
    call fat_cluster_lba
    jc .unmount_try_next
.sector:
    dec dword [disk_budget]
    js .unmount_try_next
    mov eax,r12d
    call disk_read
    jc .unmount_try_next
    mov rdi,rbp
    mov ecx,16
.entry:
    cmp byte [rdi],0
    je .unmount_try_next
    mov rax,[trace_name]
    cmp [rdi],rax
    jne .skip
    cmp word [rdi+8],'LO'
    jne .skip
    cmp byte [rdi+10],'G'
    jne .skip
    test byte [rdi+11],0x1f
    jnz .unmount_try_next
    cmp dword [rdi+28],TRACE_SECTORS*512
    jne .unmount_try_next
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
    call fat_next_cluster
    jc .unmount_try_next
    cmp dword [disk_cluster],0x0ffffff8
    jb .root
    jmp .unmount_try_next
.file:
    mov dword [disk_phase],5
    call fat_cluster_lba
    jc .unmount_try_next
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
    call fat_next_cluster
    jc .unmount_try_next
    jmp .file
.ready:
    ; A cycle, cross-linked continuation or overlong chain cannot end here.
    call fat_next_cluster
    jc .unmount_try_next
    cmp dword [disk_cluster],0x0ffffff8
    jb .unmount_try_next
    mov dword [disk_phase],6
    mov byte [trace_live],1
    add rsp,8
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    jmp trace_flush
.unmount_try_next:
    mov byte [disk_mounted],0
    mov qword [xhci_disk_dma],0
    jmp .try_ctrl
.out:
    add rsp,8
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
.ret_early:
    ret

; Only changed sectors of the newly allocated file can be written. Compare
; all 512 bytes against our own last snapshot immediately before WRITE(10).
; Read the sector back before advancing the RAM copy. Fail closed on change.
trace_flush:
    cmp byte [trace_live],1
    jne .out
    cmp byte [trace_busy],0
    jne .out
    push rbx
    push r12
    push r13
    push r14
    push r15
    mov byte [trace_busy],1
    call trace_pack
    mov r15,[xhci_disk_dma]
    test r15,r15
    jnz .have_dma
    mov r15,[xhci_dma_pa]
.have_dma:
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
    jmp .pop
.error:
    mov byte [trace_live],0
    mov byte [trace_busy],0
    say trace_error
.pop:
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbx
.out:
    ret

disk_has_keyboard:
    cmp byte [xhci_active],0
    je .out
    cmp byte [xhci_has_kbd],0
    jne .out
    mov rax,[xhci_dma_pa]
    test rax,rax
    jz .out
    cmp dword [rax+XK_ST+XS_PIPE_K+XP_SLOT],0
.out:
    ret

; Read-only listing of 8.3 entries in the FAT32 root directory. Zero writes.
disk_ls:
    cmp byte [disk_mounted],1
    je .mounted
    say disk_unavail_msg
    ret
.mounted:
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp,32
    mov r15,[xhci_disk_dma]
    lea r14,[r15+XK_ST]
    lea rbp,[r15+D_BUF]
    mov eax,[disk_root_clus]
    mov [disk_cluster],eax
    mov dword [disk_budget],256
.root:
    call fat_cluster_lba
    jc .done
.sector:
    dec dword [disk_budget]
    js .done
    mov eax,r12d
    call disk_read
    jc .done
    xor ebx,ebx
.entry:
    mov eax,ebx
    shl eax,5
    lea rsi,[rbp+rax]
    cmp byte [rsi],0
    je .done
    cmp byte [rsi],0xe5
    je .next_ent
    mov dl,[rsi+11]
    test dl,0x0e                        ; skip hidden, system, volume label and LFN
    jnz .next_ent
    mov r8d,[rsi+28]                    ; byte size
    mov r9b,dl                          ; attributes
    lea rdi,[rsp]
    xor ecx,ecx
.stem:
    cmp ecx,8
    jae .stem_end
    mov al,[rsi+rcx]
    cmp al,' '
    je .stem_end
    stosb
    inc ecx
    jmp .stem
.stem_end:
    test r9b,0x10
    jz .chk_ext
    mov al,'/'
    stosb
    jmp .pad
.chk_ext:
    cmp word [rsi+8],'  '
    jne .has_ext
    cmp byte [rsi+10],' '
    je .pad
.has_ext:
    mov al,'.'
    stosb
    xor ecx,ecx
.ext:
    cmp ecx,3
    jae .pad
    mov al,[rsi+8+rcx]
    cmp al,' '
    je .pad
    stosb
    inc ecx
    jmp .ext
.pad:
    lea rax,[rsp+14]
    cmp rdi,rax
    jae .term
    mov al,' '
    stosb
    jmp .pad
.term:
    mov byte [rdi],0
    push r8
    push r9
    lea rdi,[rsp+16]
    call puts
    pop r9
    pop r8
    test r9b,0x10
    jz .file_sz
    say disk_dir_tag
    jmp .next_ent
.file_sz:
    mov eax,r8d
    call print_dec
    say disk_bytes_tag
.next_ent:
    inc ebx
    cmp ebx,16
    jb .entry
    inc r12d
    dec r13d
    jnz .sector
    call fat_next_cluster
    jc .done
    cmp dword [disk_cluster],0x0ffffff8
    jb .root
.done:
    add rsp,32
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    ret

; Read-only viewer for an 8.3 file in the FAT32 root directory. Zero writes.
; rsi = NUL-terminated filename argument.
disk_cat:
    push rbx
    push rbp
    push r12
    push r13
    push r14
    push r15
    sub rsp,32
.skip_ws:
    cmp byte [rsi],' '
    jne .chk_arg
    inc rsi
    jmp .skip_ws
.chk_arg:
    cmp byte [rsi],0
    jne .parse_name
    say cat_usage_msg
    jmp .out
.parse_name:
    lea rdi,[rsp]
    mov ecx,11
    mov al,' '
    rep stosb
    xor ecx,ecx                         ; stem length 0..8
.p_stem:
    mov al,[rsi]
    test al,al
    jz .p_done
    cmp al,' '
    je .p_trail
    cmp al,'.'
    je .p_dot
    cmp al,'/'
    je .bad_name
    cmp al,'\'
    je .bad_name
    cmp ecx,8
    jae .bad_name
    call .upper
    mov [rsp+rcx],al
    inc ecx
    inc rsi
    jmp .p_stem
.p_dot:
    test ecx,ecx
    jz .bad_name
    inc rsi
    xor ecx,ecx                         ; ext length 0..3
.p_ext:
    mov al,[rsi]
    test al,al
    jz .p_done
    cmp al,' '
    je .p_trail
    cmp al,'.'
    je .bad_name
    cmp al,'/'
    je .bad_name
    cmp al,'\'
    je .bad_name
    cmp ecx,3
    jae .bad_name
    call .upper
    mov [rsp+8+rcx],al
    inc ecx
    inc rsi
    jmp .p_ext
.p_trail:
    cmp byte [rsi],' '
    jne .chk_end
    inc rsi
    jmp .p_trail
.chk_end:
    cmp byte [rsi],0
    jne .bad_name
.p_done:
    cmp byte [rsp],' '
    je .bad_name
    cmp byte [disk_mounted],1
    je .find_file
    say disk_unavail_msg
    jmp .out
.bad_name:
    say cat_badname_msg
    jmp .out
.find_file:
    mov r15,[xhci_disk_dma]
    lea r14,[r15+XK_ST]
    lea rbp,[r15+D_BUF]
    mov eax,[disk_root_clus]
    mov [disk_cluster],eax
    mov dword [disk_budget],256
.dir_clus:
    call fat_cluster_lba
    jc .not_found
.dir_sec:
    dec dword [disk_budget]
    js .not_found
    mov eax,r12d
    call disk_read
    jc .not_found
    xor ebx,ebx
.dir_ent:
    mov eax,ebx
    shl eax,5
    lea rdi,[rbp+rax]
    cmp byte [rdi],0
    je .not_found
    test byte [rdi+11],0x1e             ; regular file only
    jnz .dir_nxt
    mov rax,[rsp]
    cmp [rdi],rax
    jne .dir_nxt
    mov ax,[rsp+8]
    cmp [rdi+8],ax
    jne .dir_nxt
    mov al,[rsp+10]
    cmp [rdi+10],al
    je .found_file
.dir_nxt:
    inc ebx
    cmp ebx,16
    jb .dir_ent
    inc r12d
    dec r13d
    jnz .dir_sec
    call fat_next_cluster
    jc .not_found
    cmp dword [disk_cluster],0x0ffffff8
    jb .dir_clus
.not_found:
    say cat_notfound_msg
    jmp .out
.found_file:
    mov eax,[rdi+28]
    test eax,eax
    jnz .non_empty
    say cat_empty_msg
    jmp .out
.non_empty:
    movzx edx,word [rdi+20]
    shl edx,16
    mov dx,[rdi+26]
    mov [disk_cluster],edx
    mov dword [rsp+20],0                ; lines on current page
    mov byte [rsp+24],1                 ; interactive pager enabled
    mov byte [rsp+25],10                ; previous byte emitted
    mov byte [rsp+26],0                 ; truncated flag
    cmp eax,32768
    jbe .sz_ok
    mov eax,32768
    mov byte [rsp+26],1
.sz_ok:
    mov [rsp+16],eax                    ; remaining bytes to display
    mov dword [disk_budget],64
.f_clus:
    call fat_cluster_lba
    jc .chain_err
.f_sec:
    dec dword [disk_budget]
    js .f_done
    mov eax,r12d
    call disk_read
    jc .chain_err
    mov ecx,[rsp+16]
    cmp ecx,512
    jbe .chunk_ok
    mov ecx,512
.chunk_ok:
    sub [rsp+16],ecx
    mov [rsp+12],ecx                    ; current sector byte limit
    xor ebx,ebx
.f_byte:
    cmp ebx,[rsp+12]
    jae .sec_done
    movzx eax,byte [rbp+rbx]
    inc ebx
    cmp al,13
    je .ch_cr
    cmp al,10
    je .ch_lf
    cmp al,9
    je .ch_tab
    cmp al,32
    jb .ch_dot
    cmp al,126
    ja .ch_dot
    mov [rsp+25],al
    call emit
    jmp .f_byte
.ch_dot:
    mov byte [rsp+25],'.'
    mov al,'.'
    call emit
    jmp .f_byte
.ch_tab:
    mov byte [rsp+25],' '
    mov al,' '
    call emit
    mov al,' '
    call emit
    jmp .f_byte
.ch_cr:
    mov byte [rsp+25],13
    call emit
    jmp .f_byte
.ch_lf:
    cmp byte [rsp+25],13
    je .emit_lf
    mov al,13
    call emit
.emit_lf:
    mov byte [rsp+25],10
    mov al,10
    call emit
    inc dword [rsp+20]
    cmp byte [rsp+24],0
    je .f_byte
    cmp dword [rsp+20],22
    jb .f_byte
    ; Only pause if unread bytes remain after this newline.
    cmp ebx,[rsp+12]
    jb .do_more
    cmp dword [rsp+16],0
    je .f_byte
.do_more:
    mov dword [rsp+20],0
    mov eax,[trace_used]
    push rax
    say cat_more_msg
    call read_key_dual
    mov edx,eax
    push rdx
    say cat_more_clr
    pop rdx
    pop rax
    mov [trace_used],eax                ; keep interactive pager prompt out of saved log
    cmp dl,'q'
    je .out
    cmp dl,'Q'
    je .out
    cmp dl,27
    je .out
    cmp dl,'a'
    je .all_pages
    cmp dl,'A'
    jne .f_byte
.all_pages:
    mov byte [rsp+24],0
    jmp .f_byte
.sec_done:
    cmp dword [rsp+16],0
    je .f_done
    inc r12d
    dec r13d
    jnz .f_sec
    call fat_next_cluster
    jc .chain_err
    cmp dword [disk_cluster],0x0ffffff8
    jb .f_clus
.f_done:
    cmp byte [rsp+25],10
    je .chk_trunc
    call nl
.chk_trunc:
    cmp byte [rsp+26],0
    je .out
    say cat_trunc_msg
    jmp .out
.chain_err:
    say cat_chain_msg
.out:
    add rsp,32
    pop r15
    pop r14
    pop r13
    pop r12
    pop rbp
    pop rbx
    ret
.upper:
    cmp al,'a'
    jb .up_ret
    cmp al,'z'
    ja .up_ret
    sub al,32
.up_ret:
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
    push rbx
    push r14
    push r15
    mov r15,[xhci_disk_dma]
    test r15,r15
    jnz .sync
    mov r15,[xhci_dma_pa]
.sync:
    lea r14,[r15+XK_ST]
    xor eax,eax
    mov dl,0x35                         ; best-effort SYNCHRONIZE CACHE(10)
    xor ecx,ecx
    call disk_scsi
    pop r15
    pop r14
    pop rbx
.out:
    ret
