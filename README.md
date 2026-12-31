# zxAttr
```
Slop Agent  : Claude
Sloptroller : BlueChip

Just run: zxattr.py
  v05 is about speed
  v06 includes steganography features
``` 

<img src="v05_speed/demo/miner/miner.gif" width="180">&nbsp;&nbsp;<img src="v05_speed/demo/clipart/ROSE.gif" width="180">&nbsp;&nbsp;<a href="v05_speed/demo/reelmouth/README.txt"><img src="v05_speed/demo/reelmouth/munching.gif" width="180"></a>&nbsp;&nbsp;<a href="v06_steg/demo/chris/README.txt"><img src="v06_steg/demo/chris/chris.gif" width="180"></a><!-- &nbsp;&nbsp;<img src="v05_speed/demo/noay/noay.gif" width="180"> -->

<img src="screenshot.png" width="800" alt="zxattr screenshot">

```
This was an evening of fun over xmas

The idea was to get a loading screen in as fast as possible.<br/>
...I hit ~10 seconds for a full screen

Matthew Smith did better, but 
* he didn't use the whole screen
* he missed a couple of tricks, so it can be beaten!
  
The python tool is a GUI based ATTIB(ute) paint package<br/>
It was an evening with an LLM - don't get too excited

It will output TAP or TZX files (as you prefer)
* TAP is for "normal" loaders
* TGZ allows you do do other Tape oriented tricks
	
One speed trick is to make the initial leader shorter<br/>
...which you cannot do with a TAP

I ended up with 2 versions:

v0.5 (Speed)
============
How fast can I make this
	
v0.6 (Steg(anography))
======================
Can I hide text in the attributes [Spoiler Alert: Yes]
	
The downside being that you need to extract the text
after the attrbiutes are loaded - and that takes longer.
...Extracting the text only takes a few ms
...But loading the extractor is "expensive"
```

PS. Claude is 100% responsible for "reelmouth" and "chris" ...Their backstories that had me in stitches [qv. README's in their directories]
