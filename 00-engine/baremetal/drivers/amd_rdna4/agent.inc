; Local serial assistant. COM1 is a trusted physical console. Model text
; never enters the command parser, even when it arrives after a timeout.
; Reply bytes all have bit 7 set. read_line_dual ignores these at m0>.
c_model: db 'model',0
c_forget: db 'forget',0
c_status: db 'status',0
ag_title: db 'Local assistant / waiting for companion...',13,10,0
ag_off: db 'No reply on COM1. Check the companion and local model.',13,10,0
ag_bad: db 'Assistant reply rejected. Console still available.',13,10,0
ag_reply: db 'Assistant / ',0
ag_vm: db 'Boot environment: virtual CPU',13,10,0
ag_hw: db 'Boot environment: physical CPU reported',13,10,0
ag_pci: db 'PCI devices=',0
ag_usb: db '  USB keyboard=',0
ag_found: db 'Navi 48 PCI ID present. GPU initialization deferred.',13,10,0
ag_missing: db 'No Navi 48 PCI ID. Assistant does not require a GPU.',13,10,0
ag_header: db 30,'M0A1 ',0
ag_evidence: db 'evidence',0
ag_begin: db 'begin',0
ag_net: db 'Collecting network status',13,10,0
ag_acpi: db 'Collecting ACPI addresses',13,10,0
ag_pci_list: db 'Collecting cached PCI inventory',13,10,0
ag_cpu: db 'Collecting CPU configuration',13,10,0

gpu_probe:
    cmp qword [gpu_pci_record],0
    je .none
    say ag_found
    ret
.none:
    say ag_missing
    ret

agent_status:
    cmp byte [is_hypervisor],0
    je .board
    say ag_vm
    jmp .inventory
.board:
    say ag_hw
.inventory:
    say ag_pci
    mov eax,[pci_count]
    call print_dec
    say ag_usb
    movzx eax,byte [xhci_active]
    call print_dec
    call nl
    call gpu_probe
    jmp net_print_status

; Only diag grants a small, fixed budget of diagnostic reads.
agent_request:
    call agent_exchange
    jmp shell
agent_exchange:
    cmp byte [serial_present],0
    je .offline
    mov byte [agent_budget],0
    cmp dword [cmdline],'diag'
    jne .issue
    mov byte [agent_budget],2
.issue:
    say ag_title
    rdtsc
    lea rdi,[agent_id]
    mov ecx,8
.hex:
    rol eax,4
    mov edx,eax
    and edx,15
    add dl,'0'
    cmp dl,'9'
    jbe .save
    add dl,7
.save:
    mov [rdi],dl
    inc rdi
    loop .hex
    lea rsi,[cmdline]
.send:
    call agent_frame
    ; Wait at most 4 seconds for a companion, then 90 seconds for the
    ; local model. The deadline cannot be extended by garbage or retries.
    call net_now_ms
    mov r12,rax
    mov r13d,4000
    mov r14d,-1
.poll:
    call net_now_ms
    sub rax,r12
    cmp rax,r13
    jae .offline
    mov dx,0x3fd
    in al,dx
    test al,1
    jnz .byte
    call net_poll
    mov ecx,100
.spin:
    pause
    loop .spin
    jmp .poll
.byte:
    mov dx,0x3f8
    in al,dx
    cmp al,0x83
    je .ack
    cmp al,0x81
    je .start
    cmp r14d,-1
    je .poll
    cmp al,0x82
    je .end
    cmp al,0xa0
    jb .bad
    cmp al,0xfe
    ja .bad
    cmp r14d,1037
    jae .bad
    and al,0x7f
    lea rdi,[agent_response]
    mov [rdi+r14],al
    inc r14d
    jmp .poll
.ack:
    mov r13d,90000
    jmp .poll
.start:
    xor r14d,r14d
    jmp .poll
.end:
    ; Trailer has 12-bit length and 12-bit additive checksum. Each is
    ; two printable 6-bit quantities, least significant first.
    cmp r14d,13
    jb .bad
    sub r14d,4
    lea rdi,[agent_response]
    xor ecx,ecx
    xor eax,eax
.sum:
    movzx edx,byte [rdi+rcx]
    add eax,edx
    inc ecx
    cmp ecx,r14d
    jb .sum
    mov edx,eax
    and eax,63
    shr edx,6
    and edx,63
    shl edx,8
    or eax,edx
    shl eax,16
    mov edx,ecx
    and edx,63
    shr ecx,6
    shl ecx,8
    or eax,edx
    or eax,ecx
    add eax,0x20202020
    cmp eax,[rdi+r14]
    jne .bad
    mov byte [rdi+r14],0
    mov rax,[agent_id]
    cmp rax,[rdi]
    jne .discard
    mov al,[rdi+8]
    cmp al,'='
    je .display
    cmp r14d,9
    jne .bad
    cmp byte [agent_budget],0
    je .bad
    dec byte [agent_budget]
    mov bl,al
    lea rsi,[ag_begin]
    call agent_frame
    cmp bl,'N'
    je .network
    cmp bl,'P'
    je .pci
    cmp bl,'A'
    je .acpi
    cmp bl,'C'
    jne .bad
    say ag_cpu
    call report_pat
    jmp .report
.network:
    say ag_net
    call agent_status
    jmp .report
.pci:
    say ag_pci_list
    call report_pci
    jmp .report
.acpi:
    say ag_acpi
    call report_acpi
.report:
    lea rsi,[ag_evidence]
    jmp .send
.discard:
    mov r14d,-1
    jmp .poll
.display:
    say ag_reply
    lea rdi,[agent_response+9]
    call puts
    jmp nl
.bad:
    say ag_bad
    ret
.offline:
    say ag_off
    ret

; Emit RS M0A1 <8 hex digits> <request> CR LF on COM1 only.
agent_frame:
    push rsi
    lea rsi,[ag_header]
    call .string
    lea rsi,[agent_id]
    mov ecx,8
.tag:
    lodsb
    call emit_serial_only
    loop .tag
    mov al,' '
    call emit_serial_only
    pop rsi
    call .string
    mov al,13
    call emit_serial_only
    mov al,10
    jmp emit_serial_only
.string:
    lodsb
    test al,al
    jz .done
    call emit_serial_only
    jmp .string
.done:
    ret
