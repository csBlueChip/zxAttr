
Your usual bloaty Claude-dump of information-dense, uninformative, mumbo-jumbo

Run the python ...It's a graphics tool for making ATTRibute art

The fun was playing with a bunch of old tricks to speed-run a loading screen.

With that said: "Share and enjoy"...

==============================================================================
zxattr v0.8 - README
====================

Draw ZX Spectrum pictures using the attributes: 32 x 24 squares, two layers
(paper and ink), and FLASH swapping between them. Then PRINT on top of them.


RUNNING IT

  This is the same program as v07, written again in C++ with Qt so that it
  runs faster. It works the same way and makes the same files.

  Double-click zxattr.exe. It needs the .dll files and folders beside it, and
  nothing else.


BUILDING IT

  It was written for Qt 6.12.1, with the MinGW 64-bit kit.

    1. In Qt Creator, open CMakeLists.txt.
    2. Choose the kit "Desktop Qt 6.12.1 MinGW 64-bit", and Release.
    3. Press Ctrl+R to build it and run it.

  Qt Creator knows where Qt is, but Windows doesn't. To make a folder that
  runs on any PC:

    1. Copy zxattr.exe from the build folder to a new, empty one.
    2. In the Start menu, open "Qt 6.12.1 (MinGW 64-bit)". It is a prompt.
    3. Go to the new folder, and type:

           windeployqt --release zxattr.exe

  Qt is free to give away like this, under the LGPL. If you pass the folder on,
  say that it uses Qt, and where to get it: https://www.qt.io


THE BUTTONS ALONG THE TOP

  NEW         a new picture         SAVE        save
  OPEN #      open one              SCREEN$     export: see EXPORTING
  CAT         browse a tape         MERGE       make a slideshow
  LIST        every key             PEEK        see what is in the steg

  They are all in the menus too.


DRAWING

  Choose a layer, PAPER or INK, and draw on it. The small dots ("ghost")
  show the other layer. RUN FLASH, or V, makes the two layers flash as they
  will on a Spectrum: they swap every 16 frames, or 0.32 seconds. The button
  says STOP while they do. The Ghost box beside it adds the dots there too.

  Each square has one BRIGHT setting, shared by both of its layers. That is
  how the hardware works, so painting one layer bright brightens the other.
  Black is the same either way, so painting black never changes BRIGHT.

  The three small screens on the right are clipboards. Select, copy and
  paste between them and the picture. They are not saved with the picture. The
  disk button on one goes red when it holds something you haven't saved, and
  zxattr warns you before it closes.

  Under each one is its name, the version of zxattr that saved it, and how much
  text is hidden in it. They go bright red if there is too much text. The edge
  round it is its border colour. The # button draws a grid over it.

  The arrows on its left copy it to the main picture, swap the two, or copy the
  main picture to it. That is the whole thing: colours, text, name, border, and
  which file it came from. The X empties it. All but the swap ask before they
  replace anything that hasn't been saved. Undo works on all four.

  Hold Shift to fill a Rectangle or a Circle. You can press it or let go of it
  at any time while you drag. A square box makes a circle, and any other shape
  makes an ellipse.

  The Eraser turns squares back to the border colour, on both layers, and
  removes their text. It does that even if the text is hidden. CLS does it to
  the whole picture. It asks first, and Undo brings it all back.

  Point at any button and the bottom line says what it does, in yellow. Leave
  the mouse on a tool for half a second, and a small box lists what Ctrl, Shift
  and the other keys do with it. The LIST button, or F1, lists every key and
  mouse command. So does KEYS.txt.


SELECTING, MOVING AND PASTING

  Use the Select tool on the picture. On a clipboard, dragging always selects.
  Hold Ctrl to add to a selection. Start on part of it to take that away. Esc
  removes it.

  Fill and the Eraser work inside a selection, if there is one. Click in it
  with Fill to colour all of it. The Eraser only rubs out squares in it, and a
  double-click erases all of it.

  Commands work on what you can see:

      Showing         Copy, cut, Del, arrows   Ctrl + arrows   Shift + arrows
      Paper           paper                    -               -
      Ink             ink and text             ink             text
      Flashing        everything               colours         text

  If the T button is off, the text is left alone. Ctrl + Shift + C or X takes
  both layers, whatever is showing.

  Cut, Del and moving leave the border colour behind, and no text. A clipboard
  uses its own border.

  The arrow keys lift the selection and move it. Return or a click puts it
  down, and Esc puts it back. Any other command puts it down first. Ink and
  text can go different ways before you put them down.

  Ctrl + V pastes on the screen under the mouse. One layer goes to the layer
  that is showing there, so you can turn paper into ink. If both are showing,
  it goes back to the one it came from. Text always goes to the ink.

  Click or Return replaces everything underneath. With Shift, squares in the
  border colour of the picture they came from are left out, and so are squares
  with no text. So if that border is the drawing's background, Shift + click
  pastes the drawing without a box round it.

  Pasting never changes a picture's border, name or version.

  A line, rectangle or circle is selected as soon as you have drawn it, so you
  can move it or copy it straight away. Drawing another one selects that
  instead.

  Ctrl+D copies the colours you selected to the other layer, and shows it. The
  copy is still selected, so the arrow keys will move it.

  W swaps ink and paper. PgUp moves the paper you selected up to the ink, and
  PgDn moves ink down to the paper. Text stays on the ink.


TEXT

  Press T and click a square. A Text window opens. Type, or pick from it: every
  character, the 2x2 block graphics, and all the keywords. Right-click removes
  a character. To turn a letter inside out, select it and press W. The bottom
  line of the Text window says which CHR$ the mouse is on.

  Hold Alt to print over what is in a square instead of replacing it, as OVER 1
  does: dots that are on in both go off. Alt + ' over an e makes an accent, and
  Alt + a full block turns a letter inside out. Alt + click does it with
  anything in the Text window. You can print over a square as often as you
  like, and the same character twice cancels out. Ctrl + Z takes off the last
  one. Del clears the whole square, and Backspace the one before.

  Letters use the colours their square already has, ink on paper, so they
  flash with it. On a square where ink and paper are the same they can't be
  seen. They are shown in grey there while you draw, but not on a Spectrum.
  A small grey dot is a space that comes with a keyword. A space that you type
  just leaves the square empty. The dots are worked out again after each
  change, so they are always where the Spectrum will print a space.

  The text takes no extra space in the file. It hides in the picture, in
  squares that are all one colour: see THE RULE below. So the more solid
  squares there are, the more you can write.

  The line at the bottom right of the border shows how full it is, in bytes:

      Used 36  Available 87 | 93  Slack 7

  The second number in the box is the most text there is room for. The first
  is how much still leaves room for the picture's name and version: see THE
  NAME. It goes red when either of them won't fit. Slack is how many solid
  squares are left over, too few to make another byte.

  The line at the bottom left is the other way round. It counts the squares you
  have plotted, which is every one that isn't solid:

      Plotted 196  Available 550 | 595

  The second number is the most you can plot and still keep all of the text.
  The first is the most you can plot without losing the name or the version,
  if they still fit. They go red in the same way.

  Used goes red when it reaches the last number. You can go on typing, but it
  flashes, and the top line says that some text will be lost. If you save it
  like that, the end of the text is cut off the file, but not off the screen.

  If the last number is less than 0, that is how many more solid squares the
  picture needs before it can be saved at all.

  A keyword costs one byte however long it is. Moving to another part of the
  screen costs up to three. zxattr works out the shortest way to PRINT it all.
  OVER costs two for the whole picture, then up to four for each character that
  goes over another, or about one each in a long row. Versions before 0.7.11
  can't read the text in a picture that uses it.

  Text belongs to the ink layer, so cutting or copying ink takes it along.
  Every screen has a T button to hide it. Text that is hidden is left alone.


THE NAME

  A picture can carry its own name, of up to 15 characters. Type it in the box
  at the top left of the border. It is also the file name that Save and Export
  suggest.

  It is hidden after the text, along with the version of zxattr that saved it.
  Neither takes any room from the text. If there is no room for the name, its
  box goes red, and [+ver] goes red if there is none for the version. They do
  not make tapes any longer, or show on a Spectrum.

  Opening a picture puts its own name in the box, or its file name if it has
  none.


PEEK

  This shows what goes in the steg, and how many bits each part takes:

      [1,0]:2, [3]:3, [4]:8, "{AT 2,5}A":32, [4]:4, "ROSE":28, [0.7.06]:13
      == 90/757 bits

  That is the flag, the border, the length of the text, the text, the length of
  the name, the name, and the version. The last number is how many solid
  squares the picture has. STEG.txt explains all of it.

  The box below has the same again. Strings and the length of the text are in
  hex, and everything else is in binary:

      {1 0} {011} [04] 16 02 05 41 {0100} 52 4F 53 45 [00 0111 000'0110]

  Numbers are red and dark magenta in turn, control codes cyan, keywords bright
  magenta, and other characters green and yellow in turn.

  Click on part of it in either box, or move there with the arrow keys, and the
  other shows where it is. You can select and copy from both.

  With the Text tool it works on the picture as well. PEEK marks everything
  that prints on the caret's square: the character or keyword, the control
  codes that put it there, and anything printed over it with OVER. And when you
  click in PEEK, the caret goes to the square that it prints on. If there are
  several, they are all outlined, and the caret is on the first.

  A selection on the picture works in the same way: PEEK marks everything that
  prints on any of its squares. With the Select tool, choosing something in
  PEEK selects the squares that it prints on. Ctrl+A in PEEK selects all of
  the text.


FILES

  name.bin        The picture: 768 attribute bytes, nothing else. The border
                  and any text are hidden in the FLASH bits of its solid
                  squares: see THE RULE below.
                  FLASH is switched on for every square when loading.

  name.b3.bin     The same from before 0.6.02, when the border was part of the
                  name. They still open, and save as name.bin.

  name.gif        An animated GIF of the picture flashing, with its border and
                  its text.

  name.demo.tap   A tape for a 48K Spectrum, with keys: view either layer,
                  save, change the border, list the program. About a minute to
                  load, with a loading screen to watch for most of it.
                  INPUT.txt lists the keys. Loading is switched off: L and J
                  only go boop.

  name.fast.tap   The same picture, text and all, as quickly as possible.
                  About 16 seconds, with no loading screen and no keys.

  name.demo.tzx   The same two tapes in the TZX format. These have shorter
  name.fast.tzx   pilot tones and gaps, which a .tap cannot describe. The
                  demo loads in about 55 seconds and the fast one in about
                  10. Some emulators only load .tap files instantly, and will
                  play these at tape speed.

  BREAK resets the Spectrum while a tape is loading, and so does a tape
  error. That is deliberate: it is light copy protection, as is MERGE
  crashing. K on the demo tape still lists the program, for anyone curious.

  They need the UK Sinclair 48K ROM. LOADER.txt explains how they work.

  INPUT.txt       Written beside every demo tape, unless there is one already.
                  The tape's own name says READ INPUT.txt.


EXPORTING

  SCREEN$ makes any of those files. Tick what you want. Each tape format
  is made for each kind of code, so .tap, .tzx, Demo and Fast make four tapes.
  The list shows the names. Double-click one to change it.

  The preview on the right is the same as the one in MERGE.

  Under Fast load, choose the loader:

    auto          The next two, whichever suits the picture. It says which.
    attr          Version 0.5's loader, the quickest. It doesn't print text.
    steg          This one prints the text, and takes a second longer.

  The picture on the tape is the same either way, with its text, name and
  version, so zxattr can still read them. Choosing attr turns the text off in
  the preview, and the others turn it on.

  Under .tzx:

    pilot         Seconds of tone before each block. The ROM normally uses 5
                  or 2, but 1.33 was the shortest that worked. 1.6 leaves a
                  little to spare. A demo always starts with 5.
    NextPi0 pad   Adds 20,000 silent bytes to a .tzx under 16 KB. Small ones
                  often failed on a Spectrum Next KS3 with a Pi, whose .pisend
                  is version 2.63. LOADER.txt has the details.

  If the Create button is red, the picture has too much text, and some will be
  lost. A .gif always shows all of it.

  SAVE does the .bin on its own, and goes back to the same file each time.
  Shift-click it, or right-click, to choose another. It asks for a file too if
  you have changed the picture's name since you opened or saved it. Exporting a
  .bin counts as saving.


THE RULE: FIVE SOLID SQUARES

  A picture needs at least five squares whose ink and paper are the same
  colour. That is where the border goes: two squares to say that there is
  something hidden, and three for the colour. If there are fewer, zxattr says
  how many more it needs, and won't save it or put it on a tape. You can still
  export a .gif.

  Any text goes in the rest of them, eight squares to a byte. The name and
  version go after that, if they fit.

  A new picture is all solid black, so most have plenty. LOADER.txt explains
  how it works.


SLIDESHOWS

  MERGE puts several pictures on one tape. Add .bin files, drag the
  rows into order, and click a row to see it. Create writes slideshow.tap and
  slideshow.tzx, or whatever name you choose. The first two rows start as
  reelfull and chris, the demo pictures. Remove them or drag them elsewhere if
  you like.

  It is the demo tape with more pictures on the end, and L works. The first one
  loads by itself, then a flashing bar says INPUT L TO LOAD NEXT. Any key
  removes the bar. Press L, or J, for each of the others. Each adds about 7
  seconds and keeps its own border. On the .tzx there is a longer gap after
  each picture, to give you time to press L.

  If the tape starts again, as it may in an emulator, L goes round and round:
  the loading screen, then each picture in turn.


THE DEMO PICTURES, BY CLAUDE

  Reelmouth is a cassette who eats his own tape. Both pictures are drawn for
  FLASH: every part that moves does so by swapping ink and paper.

      demo/reelmouth/munching.bin      chewing. The loading screen on every
                                       demo tape, which adds a bar with
                                       READ INPUT.txt on it
      demo/reelmouth/reelfull.bin      after dinner

  Chris is a printer, and his friend. CHR$ to the Spectrum. He eats, she
  talks. She tells you the keys, so she is worth having on a tape. All 77 bytes
  of her text are hidden in her, and there is not one to spare.

      demo/chris/chris.bin

  To see them as intended, choose MERGE, press Create and load the
  tape. He eats while the program loads, and then reelfull loads over him
  from the top down. Press L for Chris.


OPENING A TAPE

  Open, and the folder button on a clipboard, also read .tap and .tzx files:

    - tapes exported by this program, with their border colour. The loading
      screen is ignored
    - pictures saved on a Spectrum by a demo or slideshow, with or without a
      header
    - a standard SCREEN$, keeping only its attributes
    - slideshows: this opens the first picture. Use Browse tape for others

  If a tape holds several pictures, the best match is used: a CODE file
  saved from the right address, then a block with no header, then anything
  else of the right length. Programs and arrays are ignored.


THE TAPE BROWSER

  If a tape has no obvious picture, a window opens so you can look for one.
  CAT opens it for any tape, which is also how to choose
  between several pictures.

  The Name column shows a program's name as the ROM prints it, with control
  codes in braces and a dot for each space that comes with a keyword:

      {AT 0,9}READ.INPUT.{<}.txt       (it uses a raised dot)

  Our own pictures have no name on the tape. It shows what is hidden in them:

      ROSE, b3, 12/93+0   its name, border 3, 12 bytes of text out of 93, and
                          no solid squares left over
      b2                  border 2, from version 0.5 or an old fast tape
      no steg             nothing

  Pick a block from the table, then move the slider. It sets where in the
  block the picture starts, and the preview shows what is there. The box
  beside it is the same position in hex.

  Tick "Render full SCREEN$" to look for a whole screen, pixels and all. The
  position is then the start of its 6912 bytes. Ticking or unticking keeps
  the same attributes in view.

  The T button shows any hidden text on the picture, and any hidden border
  round it, wherever the slider is.

  Load takes what you see: the 768 attributes, and the text and border if T is
  on. The pixels of a whole screen are only there to help you find it.

  Many games compress or scramble their pictures. Those will only look like
  noise.

  A .tzx can also hold recordings of a tape signal, or custom encodings. The
  table lists them, but this program cannot read what is in them.


SAVING ON THE SPECTRUM

  Demos and slideshows save pictures two ways: with a standard tape header
  (Symbol Shift + S), or headerless (S). Slideshows can load both, with L.
  Files with a header can also be loaded from BASIC with LOAD "" CODE.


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


WHAT IS IN THIS FOLDER

  src                     the program
  CMakeLists.txt          what Qt Creator opens
  resources.qrc           a list of the files that are built into the program:
                          the .bas files, INPUT.txt, KEYS.txt and res
  res                     the font, and the pictures on the tapes
  loader.boot.bas         a demo's first program, as text
  loader.demo.bas         the demo program, as text
  loader.slideshow.bas    the same with loading, for a slideshow
  loader.fast.bas         a fast tape's BASIC, without the text routine
  loader.fast.steg.bas    the same with the text routine
  README.txt              this file
  HISTORY.txt             what has changed
  KEYS.txt                keys and mouse commands
  INPUT.txt               the keys on a tape, on one page 32 columns wide
  LOADER.txt              how the tapes work, step by step
  STEG.txt                what is hidden in a picture, bit by bit
  library.asm             the demo program's machine code, with comments. Every
                          routine can be lifted out and used somewhere else
  TRICKS.txt              all the tricks they use, in one list
  BEEPS.txt               how the BBC start-up beeps were measured and copied
  KEYWORDS.txt            Spectrum keywords and control codes, for names
  demo                    example pictures. Reelmouth and Chris are by Claude

  The font in zxattr is the Spectrum's own, from its ROM, which is
  (C) Amstrad, now part of Sky.
