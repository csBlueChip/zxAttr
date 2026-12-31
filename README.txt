
Your usual bloaty Claude-dump of information-dense, uninformative, mumbo-jumbo

Run the python ...It's a graphics tool for making ATTRibute art

The fun was playing with a bunch of old tricks to speed-run a loading screen.

With that said: "Share and enjoy"...

==============================================================================

zxattr 0.5.16 - README
======================

Draw ZX Spectrum pictures using only the attributes: 32 x 24 squares, two
layers (paper and ink), and FLASH swapping between them. No pixels.


RUNNING IT

  Needs Python 3.8 or later on Windows, from python.org. Nothing else.

      python zxattr.py

  Tested on Linux and Windows.


DRAWING

  Choose a layer, Paper or Ink, and draw on it. The small dots ("ghost")
  show the other layer. Press V to see the two layers flash, as they will
  on a Spectrum: they swap every 16 frames, or 0.32 seconds. The button is
  green while they do. The Ghost box beside it adds the dots there too.

  Each square has one BRIGHT setting, shared by both of its layers. That is
  how the hardware works, so painting one layer bright brightens the other.
  Black is the same either way, so painting black never changes BRIGHT.

  The three small screens on the right are clipboards. Select, copy and
  paste between them and the picture. They are not saved with the picture,
  and closing the program does not warn you about them.

  KEYS.txt lists every key and mouse command.


FILES

  name.b0.bin     The picture: 768 attribute bytes, nothing else.
                  The digit is the border colour, 0 to 7. It is part of the
                  name because the 768 bytes have no room for it. With no
                  digit, the border loads as 0.
                  FLASH is switched on for every square when loading.

  name.input.tap  A tape for a 48K Spectrum that takes input from the keys:
                  view either layer, save, load, change the border, list
                  the program. About a minute to load, with a loading
                  screen to watch for most of it. INPUT.txt lists the keys.

  name.fast.tap   The same picture as quickly as possible. About 17 seconds,
                  with no loading screen.

  name.gif        An animated GIF of the picture flashing, with its border.

  Both tapes are made together by File > Export.

  name.input.tzx  The same two tapes in the TZX format. These have shorter
  name.fast.tzx   pilot tones and gaps, which a .tap cannot describe. The
                  input one loads in about 50 seconds and the fast one in
                  about 11. Some emulators only load .tap files instantly,
                  and will play these at tape speed.
                  Both are padded to over 16 KB. They had to be: smaller
                  ones often failed on a Spectrum Next KS3 with a Pi, whose
                  .pisend is version 2.63. LOADER.txt has the details.

  BREAK resets the Spectrum while a tape is loading, and so does a tape
  error. That is deliberate: it is light copy protection, as is MERGE
  crashing. K on the input tape still lists the program, for anyone curious.

  They need the UK Sinclair 48K ROM. LOADER.txt explains how they work.

  INPUT.txt       Written beside every input tape, unless there is one already.
                  The tape's own name says READ INPUT.txt.

  File > Save all writes all six files at once: the .bin, the two .tap tapes,
  the two .tzx tapes and the .gif. You only choose the name. Clipboards are
  not included.

  File > Export all does the same without the .bin, so your picture still
  counts as unsaved.


THE RULE: THREE SOLID SQUARES

  A picture needs at least three squares whose ink and paper are the same
  colour before it can go on a tape. The tape keeps the border colour in
  them. If there are fewer, zxattr says so and does not write the tape. You
  can still save a .bin or a .gif.

  A new picture is all solid black, so most have plenty. LOADER.txt explains
  how it works.


MERGING PICTURES

  Tools > Merge puts several pictures on one tape. Add .bin files, drag the
  rows into order, and click a row to see it. MERGE writes name.input.tap and
  name.input.tzx. The first row starts as reelfull, one of the demo pictures.
  Remove it or drag it elsewhere if you like.

  It is the same input tape, with more pictures on the end. The first one
  loads by itself. Press L, or J, for each of the others. Each adds about 7
  seconds and keeps its own border. On the .tzx there is a longer gap after
  each picture, to give you time to press L.

  If the tape starts again, as it may in an emulator, L goes round and round:
  the loading screen, then each picture in turn.


THE DEMO PICTURES, BY CLAUDE

  Reelmouth is a cassette who eats his own tape. Both pictures are drawn for
  FLASH: every part that moves does so by swapping ink and paper.

      demo/reelmouth/munching.b0.bin   chewing. The loading screen on every
                                       input tape, which adds a bar with
                                       READ INPUT.txt on it
      demo/reelmouth/reelfull.b0.bin   after dinner

  To see them as intended, choose Tools > Merge, press MERGE and load the
  tape. He eats while the program loads, and then reelfull loads over him
  from the top down.


OPENING A TAPE

  Open, and the folder button on a clipboard, also read .tap and .tzx files:

    - tapes exported by this program, with their border colour. The loading
      screen is ignored
    - pictures saved on a Spectrum by the input tape, with or without a header
    - a standard SCREEN$, keeping only its attributes
    - merged tapes: this opens the first picture. Use Browse tape for others

  If a tape holds several pictures, the best match is used: a CODE file
  saved from the right address, then a block with no header, then anything
  else of the right length. Programs and arrays are ignored.


THE TAPE BROWSER

  If a tape has no obvious picture, a window opens so you can look for one.
  File > Browse tape opens it for any tape, which is also how to choose
  between several pictures.

  Pick a block from the table, then move the slider. It sets where in the
  block the picture starts, and the preview shows what is there. The box
  beside it is the same position in hex.

  Tick "Render full SCREEN$" to look for a whole screen, pixels and all. The
  position is then the start of its 6912 bytes. Ticking or unticking keeps
  the same attributes in view.

  Load takes the 768 attributes you can see. The pixels are only there to
  help you find them. The border is set to 0, unless the
  block is exactly 768 bytes and has one hidden in it.

  Many games compress or scramble their pictures. Those will only look like
  noise.

  A .tzx can also hold recordings of a tape signal, or custom encodings. The
  table lists them, but this program cannot read what is in them.


SAVING ON THE SPECTRUM

  The input tape can save and load pictures two ways: with a standard tape
  header (Symbol Shift + S and L), or headerless (S and L). Files with a
  header can also be loaded from BASIC with LOAD "" CODE.


A TRICK WE LEFT OUT: THE HIDDEN NUMBER

  BASIC stores every number in a program twice: the digits you see, and
  five hidden bytes holding the value. LIST shows the digits. RUN uses the
  hidden bytes. Normally they agree, but they do not have to.

  The first fast tape used this. Its listing said

      RANDOMIZE USR 0

  which ought to reset the Spectrum. But the bytes on the tape were

      192              USR
      48               the character "0": all that LIST shows
      14               "a hidden number follows"
      0 0 208 92 0     the value: 208 + 92 x 256 = 23760

  so it really called 23760, where the machine code was.

  It works, and it is a fine way to puzzle anyone who lists your program.
  But if they type the listing in, or just edit that line, BASIC works out
  the hidden bytes again from the digits. Then it really is USR 0, and the
  machine resets. It only saved one byte, so the fast tape now gives the
  real address.


WHAT IS IN THE ZIP

  zxattr.py         the program
  loader.boot.bas   the input tape's first program, as text
  loader.input.bas   the input tape's main program, as text
  loader.fast.bas   the fast tape's BASIC, as text
  README.txt        this file
  HISTORY.txt       what has changed
  KEYS.txt          keys and mouse commands
  INPUT.txt         the input tape's keys, on one page 32 columns wide
  LOADER.txt        how the tapes work, step by step
  library.asm       the input tape's machine code, with comments. Every
                    routine can be lifted out and used somewhere else
  TRICKS.txt        all the tricks they use, in one list
  BEEPS.txt         how the BBC start-up beeps were measured and copied
  KEYWORDS.txt      Spectrum keywords and control codes, for loader names
  demo/reelmouth    two pictures by Claude
