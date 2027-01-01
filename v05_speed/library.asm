; zxattr v0.5 - the machine code library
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

; SCAN: find the border colour hidden in the first three solid squares.
; In:   nothing
; Out:  BC = 0 to 7, or 8 if there isn't one: LET n=USR ...
; Uses: A DE HL
      scan:
000D  11 01 00     LD DE,$0001     ; D: every FLASH bit so far. E: the border,
                                   ;   after a 1
0010  21 00 58     LD HL,$5800     ; the first attribute
0013  01 00 03     LD BC,$0300     ; 768 of them
      scan_loop:
0016  7E           LD A,(HL)
0017  B2           OR D
0018  57           LD D,A          ; bit 7: does any square have FLASH on?
0019  CB 5B        BIT 3,E         ; the 1 gets here after three bits
001B  20 0E        JR NZ,scan_next
001D  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
001E  0F           RRCA            ; paper down to bits 2-0
001F  0F           RRCA
0020  0F           RRCA
0021  AE           XOR (HL)        ; 0 where they match
0022  E6 07        AND $07         ; Z if this square is solid
0024  20 05        JR NZ,scan_next
0026  7E           LD A,(HL)
0027  2F           CPL             ; FLASH off is a 1
0028  07           RLCA            ; into carry
0029  CB 13        RL E            ; and on to the end of E
      scan_next:
002B  23           INC HL          ; next square
002C  0B           DEC BC
002D  78           LD A,B
002E  B1           OR C            ; any left?
002F  20 E5        JR NZ,scan_loop
0031  0E 08        LD C,$08        ; the answer if there is none. B is already
                                   ;   0
0033  CB 7A        BIT 7,D
0035  C8           RET Z           ; no FLASH anywhere, so not one of ours
0036  7B           LD A,E
0037  91           SUB C           ; take the 1 off
0038  D8           RET C           ; not there: fewer than 3 solid squares
0039  4F           LD C,A
003A  C9           RET

; SWAP: swap ink and paper in every square. Do it twice to put them back.
; In:   nothing
; Uses: A BC E HL
      swap:
003B  21 00 58     LD HL,$5800     ; the first attribute
003E  01 00 03     LD BC,$0300     ; 768 of them
      swap_loop:
0041  7E           LD A,(HL)
0042  E6 C0        AND $C0
0044  5F           LD E,A          ; FLASH and BRIGHT stay
0045  7E           LD A,(HL)
0046  E6 07        AND $07
0048  07           RLCA
0049  07           RLCA
004A  07           RLCA            ; ink up to paper
004B  B3           OR E
004C  5F           LD E,A
004D  7E           LD A,(HL)
004E  0F           RRCA
004F  0F           RRCA
0050  0F           RRCA
0051  E6 07        AND $07         ; paper down to ink
0053  B3           OR E
0054  77           LD (HL),A
      swap_next:
0055  23           INC HL          ; next square
0056  0B           DEC BC
0057  78           LD A,B
0058  B1           OR C            ; any left?
0059  20 E6        JR NZ,swap_loop
005B  C9           RET

; FIND: read tape headers until one is for a CODE file of the right length.
; In:   POKE wanted+1 with the length divided by 256: 3 (768) or 27 (6912)
; Out:  the header, at $5B00 to $5B10 (the printer buffer)
;       "D BREAK" if BREAK is pressed
; Uses: everything
      find:
005C  CD 54 1F     CALL $1F54      ; BREAK-KEY
005F  D2 52 05     JP NC,$0552     ; report D
0062  DD 21 00 5B  LD IX,$5B00
0066  11 11 00     LD DE,$0011     ; 17 bytes
0069  AF           XOR A           ; block ID 0: a header
006A  37           SCF
006B  CD 56 05     CALL $0556      ; LD-BYTES
006E  30 EC        JR NC,find
0070  3A 00 5B     LD A,($5B00)
0073  FE 03        CP $03          ; CODE?
0075  20 E5        JR NZ,find
0077  2A 0B 5B     LD HL,($5B0B)   ; the length
007A  7D           LD A,L
007B  B7           OR A
007C  20 DE        JR NZ,find
007E  7C           LD A,H
      wanted:
007F  FE 03        CP $03          ; POKE this 3
0081  20 D9        JR NZ,find
0083  C9           RET

; MARK: hide a border colour in the first three solid squares.
; In:   POKE mark+1 with the border times 32
; Uses: A BC DE HL
      mark:
0084  11 00 03     LD DE,$0300     ; D: how many to do. E: the border, POKEd
                                   ;   in
0087  21 00 58     LD HL,$5800     ; the first attribute
008A  01 00 03     LD BC,$0300     ; 768 of them
      mark_loop:
008D  7E           LD A,(HL)       ; bits 5-3 paper, 2-0 ink
008E  0F           RRCA            ; paper down to bits 2-0
008F  0F           RRCA
0090  0F           RRCA
0091  AE           XOR (HL)        ; 0 where they match
0092  E6 07        AND $07         ; Z if this square is solid
0094  20 0D        JR NZ,mark_next
0096  CB FE        SET 7,(HL)      ; FLASH on, for a 0 and for all the other
                                   ;   solid squares
0098  7A           LD A,D
0099  B7           OR A
009A  28 07        JR Z,mark_next  ; all three done
009C  15           DEC D
009D  CB 23        SLA E
009F  30 02        JR NC,mark_next
00A1  CB BE        RES 7,(HL)      ; FLASH off is a 1
      mark_next:
00A3  23           INC HL          ; next square
00A4  0B           DEC BC
00A5  78           LD A,B
00A6  B1           OR C            ; any left?
00A7  20 E4        JR NZ,mark_loop
00A9  C9           RET

; TABLE: two bytes for each routine, so BASIC can call USR (table+0), (table+2)
;        and so on. Not needed if you call the routines directly.
      table:
00AA  18 10        JR save         ; +0
00AC  18 1A        JR on           ; +2
00AE  18 1C        JR off          ; +4
00B0  18 89        JR swap         ; +6
00B2  18 A8        JR find         ; +8
00B4  18 2A        JR screen       ; +10
00B6  18 35        JR zero         ; +12
00B8  18 40        JR raw          ; +14
00BA  18 C8        JR mark         ; +16

; SAVE: save the attributes as one of our pictures, with no header.
; In:   nothing. There is no "Start tape" message
; Uses: everything
      save:
00BC  DD 21 00 58  LD IX,$5800     ; the attributes
00C0  11 00 03     LD DE,$0300     ; 768 of them
00C3  3E BC        LD A,$BC        ; block ID 188: one of our pictures
00C5  C3 C2 04     JP $04C2        ; SA-BYTES

; ON:   turn FLASH on in every square.
; OFF:  turn it off.
; In:   nothing
; Uses: A BC D HL
      on:
00C8  16 80        LD D,$80
00CA  18 02        JR flag
      off:
00CC  16 00        LD D,$00
      flag:
00CE  21 00 58     LD HL,$5800     ; the first attribute
00D1  01 00 03     LD BC,$0300     ; 768 of them
      flag_loop:
00D4  7E           LD A,(HL)
00D5  E6 7F        AND $7F
00D7  B2           OR D
00D8  77           LD (HL),A
      flag_next:
00D9  23           INC HL          ; next square
00DA  0B           DEC BC
00DB  78           LD A,B
00DC  B1           OR C            ; any left?
00DD  20 F5        JR NZ,flag_loop
00DF  C9           RET

; SCREEN: load a whole SCREEN$, once FIND has found its header.
; In:   nothing
; Out:  "R Tape loading error" if it fails
      screen:
00E0  DD 21 00 40  LD IX,$4000
00E4  11 00 1B     LD DE,$1B00     ; 6912 bytes
00E7  3E FF        LD A,$FF        ; block ID 255: ordinary data
00E9  37           SCF
00EA  C3 02 08     JP $0802        ; LD-BLOCK: load, or report R

; ZERO: clear the pixels and leave the attributes.
; In:   nothing
; Uses: BC DE HL
      zero:
00ED  21 00 40     LD HL,$4000
00F0  11 01 40     LD DE,$4001
00F3  01 FF 17     LD BC,$17FF     ; 6143
00F6  75           LD (HL),L       ; L is 0
00F7  ED B0        LDIR
00F9  C9           RET

; RAW:  load the next of our pictures, letting everything else go past.
; In:   nothing
; Out:  "D BREAK" if BREAK is pressed, "R Tape loading error" if it is damaged
; Uses: everything
      raw:
00FA  CD 54 1F     CALL $1F54      ; BREAK-KEY
00FD  D2 52 05     JP NC,$0552     ; report D
0100  DD 21 00 58  LD IX,$5800     ; the attributes
0104  11 00 03     LD DE,$0300     ; 768 of them
0107  3E BC        LD A,$BC        ; block ID 188: one of our pictures
0109  37           SCF
010A  CD 56 05     CALL $0556      ; LD-BYTES
010D  D8           RET C           ; loaded
010E  7A           LD A,D
010F  FE 03        CP $03          ; still 768 to go: the ROM gave up at the
                                   ;   block ID
0111  28 E7        JR Z,raw        ; so try the next one
0113  C3 06 08     JP $0806        ; report R

; SAVECODE: save the attributes with a header, as CODE 22528,768.
; In:   call it with USR, or with BC = its own address: that is how it finds
;       the header below, wherever it is. There is no "Start tape" message.
;       POKE header+1 onwards to change the name
; Uses: everything
      savecode:
0116  21 0E 00     LD HL,$000E     ; from savecode to header
0119  09           ADD HL,BC
011A  E5           PUSH HL
011B  DD E1        POP IX
011D  21 00 58     LD HL,$5800     ; what to save
0120  E5           PUSH HL
0121  C3 84 09     JP $0984        ; SA-CONTRL, just after "Start tape, then
                                   ;   press any key"
      header:
0124  03           DB $03          ; CODE
0125  DB           DB $DB          ; the name: FLASH, in one byte
0126  20 20 20     DB $20,$20,$20  ; and nine spaces
0129  20 20 20     DB $20,$20,$20
012C  20 20 20     DB $20,$20,$20
012F  00 03        DB $00,$03      ; length 768
0131  00 58        DB $00,$58      ; start 22528
0133  00 80        DB $00,$80      ; LOAD ignores these

; ERRORS: where BREAK goes, so that BASIC carries on. Not to be called. Put its
; address on the stack, where the ROM's own is ($1303, 3 below RAMTOP),
; and the address of that in ERR SP.
;       The ROM has just taken this address off the stack. LD SP puts it back,
;       so it is never below the stack, where an interrupt would write over it.
      errors:
0135  ED 7B 3D 5C  LD SP,($5C3D)   ; ERR SP
0139  C3 7D 1B     JP $1B7D        ; STMT-R-1: the next statement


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
