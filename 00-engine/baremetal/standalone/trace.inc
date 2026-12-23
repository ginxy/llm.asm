; The firmware owns the filesystem until ExitBootServices. Create a fresh
; 128 KiB log only on the volume that loaded this image, with explicit opt-in.
; Each sector carries an ASCII boot stamp and index for later comparison.
align 2, db 0
trace_marker: dw __utf16__('M0LOG.ON'),0
trace_title: db 'Log / ',0
trace_off: db 'Log / RAM only. Check M0LOG.ON and boot media.',13,10,0
trace_offline: db ' / firmware snapshot only. USB phase=',0
trace_on: db ' / USB checkpoints active',13,10,0
trace_error: db 'USB checkpoint failed. Log may be incomplete. Photograph the screen.',13,10,0
trace_full: db 'Log full. Initial 122880 bytes retained.',13,10,0
trace_early_msg: db 'EFI / before PCI discovery',13,10,0
trace_final_msg: db 'EFI / leaving firmware file services',13,10,0

trace_char:
    push rdx
    push rcx
    mov edx,[trace_used]
    cmp edx,TRACE_SECTORS*480
    jae .out
    lea rcx,[trace_buffer]
    mov [rcx+rdx],al
    inc dword [trace_used]
.out:
    pop rcx
    pop rdx
    ret

; rax = unsigned integer, ecx = hex digits, rdi = output
trace_hex:
    mov rdx,rax
    mov eax,16
    sub eax,ecx
    shl eax,2
    xchg eax,ecx
    rol rdx,cl
    mov ecx,eax
.loop:
    rol rdx,4
    mov al,dl
    and al,15
    add al,'0'
    cmp al,'9'
    jbe .digit
    add al,7
.digit:
    stosb
    loop .loop
    ret

trace_pack:
    lea rdi,[trace_new]
    lea rsi,[trace_buffer]
    xor r8d,r8d
.sector:
    mov rax,[trace_name]
    stosq
    mov al,':'
    stosb
    mov rax,[trace_nonce]
    mov ecx,16
    call trace_hex
    mov al,':'
    stosb
    mov eax,r8d
    mov ecx,2
    call trace_hex
    mov ax,0x0a0d
    stosw
    mov ecx,60
    rep movsq
    stosw
    inc r8d
    cmp r8d,TRACE_SECTORS
    jb .sector
    ret

trace_begin:
    lea rdi,[trace_buffer]
    mov ecx,TRACE_SECTORS*480/4
    mov eax,0x20202020
    rep stosd
    mov rdi,[handle]
    lea rsi,[loaded_guid]
    lea rdx,[protocol]
    boot_call 152
    test rax,rax
    js .done
    mov rax,[protocol]
    mov rdi,[rax+24]
    lea rsi,[fs_guid]
    lea rdx,[protocol]
    boot_call 152
    test rax,rax
    js .done
    mov rdi,[protocol]
    lea rsi,[trace_root]
    mov rax,[rdi+8]
    call efi_call
    test rax,rax
    js .done
    lea rdx,[trace_marker]
    mov ecx,1
    call .open
    test rax,rax
    js .root
    mov rdi,[trace_file]
    lea rsi,[trace_length]
    mov qword [rsi],8
    lea rdx,[trace_nonce]
    mov rax,[rdi+32]
    call efi_call
    push rax
    call .close
    pop rax
    test rax,rax
    js .root
    cmp qword [trace_length],8
    jne .root
    mov rax,'M0TRACE1'
    cmp [trace_nonce],rax
    jne .root
    rdtsc
    shl rdx,32
    or rax,rdx
    mov [trace_nonce],rax
    mov ebx,16
.try_name:
    mov rax,[trace_nonce]
    mov word [trace_name],'M0'
    lea rdi,[trace_name+2]
    mov ecx,6
    call trace_hex
    mov dword [rdi],'.LOG'
    lea rsi,[trace_name]
    lea rdi,[trace_wide]
    xor eax,eax
    mov ecx,13
.wide:
    lodsb
    stosw
    loop .wide
    ; Never reuse a previous boot's file, even on a TSC collision.
    lea rdx,[trace_wide]
    mov ecx,1
    call .open
    mov rcx,EFI_ERROR+14               ; EFI_NOT_FOUND
    cmp rax,rcx
    je .create
    test rax,rax
    js .root
    call .close
    inc qword [trace_nonce]
    dec ebx
    jnz .try_name
    jmp .root
.create:
    lea rdx,[trace_wide]
    mov rcx,EFI_ERROR+3                ; CREATE | READ | WRITE
    call .open
    test rax,rax
    js .root
    mov byte [trace_early],1
.root:
    mov rdi,[trace_root]
    mov rax,[rdi+16]
    call efi_call
.done:
    ret
.open:
    mov rdi,[trace_root]
    lea rsi,[trace_file]
    xor r8d,r8d
    mov rax,[rdi+8]
    jmp efi_call
.close:
    mov rdi,[trace_file]
    mov rax,[rdi+16]
    jmp efi_call

trace_snapshot:
    say trace_early_msg
    jmp trace_save
trace_close:
    cmp byte [trace_early],0
    je .done
    say trace_final_msg
    call trace_save
    cmp byte [trace_early],0
    je .done
    mov rdi,[trace_file]
    mov rax,[rdi+16]
    call efi_call
    test rax,rax
    jns .done
    mov byte [trace_early],0
.done:
    ret
trace_save:
    cmp byte [trace_early],0
    je .done
    call trace_pack
    mov rdi,[trace_file]
    xor esi,esi
    mov rax,[rdi+56]
    call efi_call
    test rax,rax
    js .error
    mov rdi,[trace_file]
    lea rsi,[trace_length]
    mov qword [rsi],TRACE_SECTORS*512
    lea rdx,[trace_new]
    mov rax,[rdi+40]
    call efi_call
    test rax,rax
    js .error
    cmp qword [trace_length],TRACE_SECTORS*512
    jne .error
    mov rdi,[trace_file]
    mov rax,[rdi+80]
    call efi_call
    test rax,rax
    js .error
    lea rsi,[trace_new]
    lea rdi,[trace_saved]
    mov ecx,TRACE_SECTORS*64
    rep movsq
.done:
    ret
.error:
    mov byte [trace_early],0
    jmp trace_begin.close

trace_status:
    cmp byte [trace_early],0
    jne .file
    say trace_off
    ret
.file:
    say trace_title
    say trace_name
    cmp byte [trace_live],0
    je .early
    say trace_on
    cmp dword [trace_used],TRACE_SECTORS*480
    jb .done
    say trace_full
.done:
    ret
.early:
    cmp dword [disk_phase],6
    jne .partial
    call nl
    say trace_error
    ret
.partial:
    say trace_offline
    mov eax,[disk_phase]
    call print_dec
    jmp nl
