; zxattr v0.6 - the machine code library
;
; Everything here works at any address. The only fixed addresses in it are in
; the ROM, the system variables, the printer buffer and the screen. So load the
; whole thing anywhere, or copy out just the routines that you want.
;
; The offsets are from .org. In zxattr's loader, that is 60000.
;
; For the 48K Spectrum with the UK Sinclair ROM. Call the routines from BASIC
; with USR, or from machine code with CALL. The ones that can stop with an
; error report need BASIC's stack, and those that use the ROM need IY as BASIC
; left it, at $5C3A.
;
; A "solid" square is one whose ink and paper are the same colour.

.org  $0000

; LOAD: load the next block, if it is one of our pictures, over the attributes.
; In:   nothing
; Out:  "R Tape loading error" if it isn't, or if it is damaged
      load:
0000  DD 21 00 58  LD IX,$5800     ; the attributes
0004  11 00 03     LD DE,$0300     ; 768 of them
0007  3E BC        LD A,$BC        ; block ID 188: one of our pictures
0009  37           SCF             ; load, not verify
000A  C3 02 08     JP $0802        ; LD-BLOCK in the ROM: load, or report R

; SCAN: find the border colour hidden in the first five solid squares.
; In:   nothing
; Out:  BC = 0 to 7, or 8 if there isn't one: LET n=USR ...
; Uses: A E HL
;       The first two squares are a flag, FLASH off and then on. The other
;       three are the border. FLASH off is a 1. So with the 1 that E starts
;       with, a border makes 48 to 55, and anything else isn't one.
      scan:
000D  1E 01        LD E,$01
000F  21 00 58     LD HL,$5800     ; the first attribute
      scan_loop:
0012  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
0013  0F           RRCA            ; paper down to bits 2-0
0014  0F           RRCA
0015  0F           RRCA
0016  AE           XOR (HL)        ; 0 where they match
0017  E6 07        AND $07         ; Z if this square is solid
0019  20 09        JR NZ,scan_next
001B  7E           LD A,(HL)
001C  2F           CPL             ; FLASH off is a 1
001D  07           RLCA            ; into carry
001E  CB 13        RL E            ; and on to the end of E
0020  CB 6B        BIT 5,E
0022  20 06        JR NZ,scan_done ; that was the fifth
      scan_next:
0024  23           INC HL          ; next square
0025  7C           LD A,H
0026  FE 5B        CP $5B          ; past the last one, at $5AFF?
0028  20 E8        JR NZ,scan_loop
      scan_done:
002A  7B           LD A,E
002B  D6 30        SUB $30         ; 48
002D  01 08 00     LD BC,$0008     ; the answer if there is none
0030  B9           CP C
0031  D0           RET NC
0032  4F           LD C,A
0033  C9           RET

; TEXT: PRINT the text hidden in the solid squares after the border.
; In:   nothing
; Out:  the text, in the colours that were already there
; Uses: A BC DE HL. Prints as it goes, so it needs no buffer.
;       First come 5 bits: the flag and the border, as in SCAN. Then 8 for
;       the length, and 8 for each character. A 1 goes into E ahead of them,
;       and drops out when there are enough.
      text:
0034  3E FF        LD A,$FF
0036  32 8E 5C     LD ($5C8E),A    ; MASK P: keep the colours on the screen
0039  3E 02        LD A,$02
003B  CD 01 16     CALL $1601      ; CHAN-OPEN: PRINT goes to the main screen
003E  AF           XOR A
003F  32 6B 5C     LD ($5C6B),A    ; DF SZ: no lower screen, so rows 22 and 23
                                   ;   work
0042  FD CB 01 C6  SET 0,(IY+$01)  ; FLAGS: no space needed before the first
                                   ;   keyword
0046  01 21 18     LD BC,$1821
0049  CD D9 0D     CALL $0DD9      ; CL-SET: PRINT AT 0,0
004C  1E 08        LD E,$08        ; the 1, five bits from the top
004E  0E 02        LD C,$02        ; 2 flag and border, 1 length, below that
                                   ;   text
0050  21 00 58     LD HL,$5800     ; the first attribute
      text_loop:
0053  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
0054  0F           RRCA            ; paper down to bits 2-0
0055  0F           RRCA
0056  0F           RRCA
0057  AE           XOR (HL)        ; 0 where they match
0058  E6 07        AND $07         ; Z if this square is solid
005A  20 22        JR NZ,text_next
005C  7E           LD A,(HL)
005D  2F           CPL             ; FLASH off is a 1
005E  07           RLCA
005F  CB 13        RL E
0061  30 1B        JR NC,text_next ; not enough bits yet
0063  7B           LD A,E          ; a whole byte
0064  1E 01        LD E,$01        ; start the next: the 1, eight bits from
                                   ;   the top
0066  0D           DEC C
0067  28 11        JR Z,length     ; that was the length
0069  CB 79        BIT 7,C
006B  20 08        JR NZ,print
006D  E6 18        AND $18         ; that was the flag and the border
006F  FE 10        CP $10
0071  28 0B        JR Z,text_next
0073  18 0F        JR done         ; no flag, so nothing is hidden here
      print:
0075  D7           RST $10
0076  10 06        DJNZ text_next
0078  18 0A        JR done
      length:
007A  47           LD B,A
007B  B7           OR A
007C  28 06        JR Z,done       ; no text
      text_next:
007E  23           INC HL          ; next square
007F  7C           LD A,H
0080  FE 5B        CP $5B          ; past the last one, at $5AFF?
0082  20 CF        JR NZ,text_loop
      done:
0084  3E 02        LD A,$02
0086  32 6B 5C     LD ($5C6B),A    ; DF SZ back to normal
0089  AF           XOR A
008A  32 8E 5C     LD ($5C8E),A    ; MASK P too
008D  C9           RET

; SWAP: swap ink and paper in every square. Do it twice to put them back.
; In:   nothing
; Uses: A E HL
      swap:
008E  21 00 58     LD HL,$5800     ; the first attribute
      swap_loop:
0091  7E           LD A,(HL)
0092  E6 C0        AND $C0
0094  5F           LD E,A          ; FLASH and BRIGHT stay
0095  7E           LD A,(HL)
0096  E6 07        AND $07
0098  07           RLCA
0099  07           RLCA
009A  07           RLCA            ; ink up to paper
009B  B3           OR E
009C  5F           LD E,A
009D  7E           LD A,(HL)
009E  0F           RRCA
009F  0F           RRCA
00A0  0F           RRCA
00A1  E6 07        AND $07         ; paper down to ink
00A3  B3           OR E
00A4  77           LD (HL),A
      swap_next:
00A5  23           INC HL          ; next square
00A6  7C           LD A,H
00A7  FE 5B        CP $5B          ; past the last one, at $5AFF?
00A9  20 E6        JR NZ,swap_loop
00AB  C9           RET

; FIND: read tape headers until one is for a CODE file of the right length.
; In:   POKE wanted+1 with the length divided by 256: 3 (768) or 27 (6912)
; Out:  the header, at $5B00 to $5B10 (the printer buffer)
;       "D BREAK" if BREAK is pressed
; Uses: everything
      find:
00AC  CD 54 1F     CALL $1F54      ; BREAK-KEY
00AF  D2 52 05     JP NC,$0552     ; report D
00B2  DD 21 00 5B  LD IX,$5B00
00B6  11 11 00     LD DE,$0011     ; 17 bytes
00B9  AF           XOR A           ; block ID 0: a header
00BA  37           SCF
00BB  CD 56 05     CALL $0556      ; LD-BYTES
00BE  30 EC        JR NC,find
00C0  3A 00 5B     LD A,($5B00)
00C3  FE 03        CP $03          ; CODE?
00C5  20 E5        JR NZ,find
00C7  2A 0B 5B     LD HL,($5B0B)   ; the length
00CA  7D           LD A,L
00CB  B7           OR A
00CC  20 DE        JR NZ,find
00CE  7C           LD A,H
      wanted:
00CF  FE 03        CP $03          ; POKE this 3
00D1  20 D9        JR NZ,find
00D3  C9           RET

; MARK: hide a border colour in the first five solid squares, after the flag.
; In:   POKE mark+1 with 128 + 8 x the border
; Uses: A DE HL
      mark:
00D4  11 80 05     LD DE,$0580     ; D: how many to do. E: what to hide, POKEd
                                   ;   in
00D7  21 00 58     LD HL,$5800     ; the first attribute
      mark_loop:
00DA  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
00DB  0F           RRCA            ; paper down to bits 2-0
00DC  0F           RRCA
00DD  0F           RRCA
00DE  AE           XOR (HL)        ; 0 where they match
00DF  E6 07        AND $07         ; Z if this square is solid
00E1  20 0A        JR NZ,mark_next
00E3  CB FE        SET 7,(HL)      ; FLASH on is a 0
00E5  CB 23        SLA E
00E7  30 02        JR NC,mark_on
00E9  CB BE        RES 7,(HL)      ; FLASH off is a 1
      mark_on:
00EB  15           DEC D
00EC  C8           RET Z           ; all five done
      mark_next:
00ED  23           INC HL          ; next square
00EE  7C           LD A,H
00EF  FE 5B        CP $5B          ; past the last one, at $5AFF?
00F1  20 E7        JR NZ,mark_loop
00F3  C9           RET

; PLAIN: FLASH on in every square. Clears anything hidden.
; In:   nothing
; Uses: A HL
      plain:
00F4  21 00 58     LD HL,$5800     ; the first attribute
      plain_loop:
00F7  CB FE        SET 7,(HL)
      plain_next:
00F9  23           INC HL          ; next square
00FA  7C           LD A,H
00FB  FE 5B        CP $5B          ; past the last one, at $5AFF?
00FD  20 F8        JR NZ,plain_loop
00FF  C9           RET

; TABLE: two bytes for each routine, so BASIC can call USR (table+0), (table+2)
;        and so on. Not needed if you call the routines directly.
      table:
0100  18 12        JR save         ; +0
0102  18 1C        JR on           ; +2
0104  18 1E        JR off          ; +4
0106  18 86        JR swap         ; +6
0108  18 A2        JR find         ; +8
010A  18 32        JR screen       ; +10
010C  18 3D        JR zero         ; +12
010E  18 48        JR raw          ; +14
0110  18 C2        JR mark         ; +16
0112  18 E0        JR plain        ; +18

; SAVE: save the attributes as one of our pictures, with no header.
; In:   nothing. There is no "Start tape" message
; Uses: everything
      save:
0114  DD 21 00 58  LD IX,$5800     ; the attributes
0118  11 00 03     LD DE,$0300     ; 768 of them
011B  3E BC        LD A,$BC        ; block ID 188: one of our pictures
011D  C3 C2 04     JP $04C2        ; SA-BYTES

; ON:   turn FLASH on in every square that isn't solid.
; OFF:  turn it off.
; In:   nothing
; Uses: A D HL
      on:
0120  16 80        LD D,$80
0122  18 02        JR flag
      off:
0124  16 00        LD D,$00
      flag:
0126  21 00 58     LD HL,$5800     ; the first attribute
      flag_loop:
0129  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
012A  0F           RRCA            ; paper down to bits 2-0
012B  0F           RRCA
012C  0F           RRCA
012D  AE           XOR (HL)        ; 0 where they match
012E  E6 07        AND $07         ; Z if this square is solid
0130  28 05        JR Z,flag_next  ; leave it: something may be hidden there
0132  7E           LD A,(HL)
0133  E6 7F        AND $7F
0135  B2           OR D
0136  77           LD (HL),A
      flag_next:
0137  23           INC HL          ; next square
0138  7C           LD A,H
0139  FE 5B        CP $5B          ; past the last one, at $5AFF?
013B  20 EC        JR NZ,flag_loop
013D  C9           RET

; SCREEN: load a whole SCREEN$, once FIND has found its header.
; In:   nothing
; Out:  "R Tape loading error" if it fails
      screen:
013E  DD 21 00 40  LD IX,$4000
0142  11 00 1B     LD DE,$1B00     ; 6912 bytes
0145  3E FF        LD A,$FF        ; block ID 255: ordinary data
0147  37           SCF
0148  C3 02 08     JP $0802        ; LD-BLOCK: load, or report R

; ZERO: clear the pixels and leave the attributes.
; In:   nothing
; Uses: BC DE HL
      zero:
014B  21 00 40     LD HL,$4000
014E  11 01 40     LD DE,$4001
0151  01 FF 17     LD BC,$17FF     ; 6143
0154  75           LD (HL),L       ; L is 0
0155  ED B0        LDIR
0157  C9           RET

; RAW:  load the next of our pictures, letting everything else go past.
; In:   nothing
; Out:  "D BREAK" if BREAK is pressed, "R Tape loading error" if it is damaged
; Uses: everything
      raw:
0158  CD 54 1F     CALL $1F54      ; BREAK-KEY
015B  D2 52 05     JP NC,$0552     ; report D
015E  DD 21 00 58  LD IX,$5800     ; the attributes
0162  11 00 03     LD DE,$0300     ; 768 of them
0165  3E BC        LD A,$BC        ; block ID 188: one of our pictures
0167  37           SCF
0168  CD 56 05     CALL $0556      ; LD-BYTES
016B  D8           RET C           ; loaded
016C  7A           LD A,D
016D  FE 03        CP $03          ; still 768 to go: the ROM gave up at the
                                   ;   block ID
016F  28 E7        JR Z,raw        ; so try the next one
0171  32 10 5B     LD ($5B10),A    ; not 188, to say that the picture is
                                   ;   spoilt
0174  C3 06 08     JP $0806        ; report R

; SAVECODE: save the attributes with a header, as CODE 22528,768.
; In:   call it with USR, or with BC = its own address: that is how it finds
;       the header below, wherever it is. There is no "Start tape" message.
;       POKE header+1 onwards to change the name
; Uses: everything
      savecode:
0177  21 0E 00     LD HL,$000E     ; from savecode to header
017A  09           ADD HL,BC
017B  E5           PUSH HL
017C  DD E1        POP IX
017E  21 00 58     LD HL,$5800     ; what to save
0181  E5           PUSH HL
0182  C3 84 09     JP $0984        ; SA-CONTRL, just after "Start tape, then
                                   ;   press any key"
      header:
0185  03           DB $03          ; CODE
0186  DB           DB $DB          ; the name: FLASH, in one byte
0187  20 20 20     DB $20,$20,$20  ; and nine spaces
018A  20 20 20     DB $20,$20,$20
018D  20 20 20     DB $20,$20,$20
0190  00 03        DB $00,$03      ; length 768
0192  00 58        DB $00,$58      ; start 22528
0194  00 BC        DB $00,$BC      ; LOAD ignores these. 188 says that the
                                   ;   picture is ours

; ERRORS: where BREAK goes, so that BASIC carries on. Not to be called. Put its
; address on the stack, where the ROM's own is ($1303, 3 below RAMTOP),
; and the address of that in ERR SP.
;       The ROM has just taken this address off the stack. LD SP puts it back,
;       so it is never below the stack, where an interrupt would write over it.
      errors:
0196  ED 7B 3D 5C  LD SP,($5C3D)   ; ERR SP
019A  C3 7D 1B     JP $1B7D        ; STMT-R-1: the next statement


.org  $0000

; HEX DECODER: turn DATA "CD541F" and so on, anywhere in a BASIC program, into
; bytes.
; In:   RANDOMIZE a first, to leave the address for the bytes in SEED
;       BASIC lines must start with DATA, and hold one string of capitals
; Uses: A BC DE HL
      decode:
0000  2A 53 5C     LD HL,($5C53)   ; PROG: the first line of the program
0003  ED 5B 76 5C  LD DE,($5C76)   ; SEED: where the bytes go
      line:
0007  7E           LD A,(HL)       ; the high byte of the line number
0008  FE 40        CP $40
000A  D0           RET NC          ; over 16383: the end of the program
000B  23           INC HL
000C  23           INC HL
000D  4E           LD C,(HL)
000E  23           INC HL
000F  46           LD B,(HL)       ; the length of the line
0010  23           INC HL
0011  E5           PUSH HL
0012  09           ADD HL,BC
0013  E3           EX (SP),HL      ; keep the address of the next line
0014  7E           LD A,(HL)
0015  FE E4        CP $E4          ; DATA?
0017  20 23        JR NZ,next
0019  23           INC HL          ; the quote
      byte:
001A  0E 01        LD C,$01        ; a 1, to drop out after eight bits
      digit:
001C  23           INC HL
001D  7E           LD A,(HL)
001E  D6 30        SUB $30         ; "0"
0020  38 1A        JR C,next       ; it was the closing quote
0022  FE 0A        CP $0A
0024  38 02        JR C,number
0026  D6 07        SUB $07         ; "A" to "F" are 10 to 15
      number:
0028  CB 21        SLA C
002A  CB 21        SLA C
002C  CB 21        SLA C
002E  CB 21        SLA C           ; room for four bits
0030  CB 10        RL B            ; bit 0 of B: did the 1 drop out?
0032  B1           OR C
0033  4F           LD C,A
0034  CB 40        BIT 0,B
0036  28 E4        JR Z,digit      ; no: that was the first digit
0038  12           LD (DE),A
0039  13           INC DE
003A  18 DE        JR byte
      next:
003C  E1           POP HL
003D  18 C8        JR line
