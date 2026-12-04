CUSTOM 2D CARTOON CHARACTER DROP-IN GUIDE
=========================================
Leave these folders empty to keep using the built-in Pip & Milo / Aarav & Diya rigs.

To use your own custom transparent PNG character for the left ("kid") or right ("friend") role:
1. Drop a transparent PNG at:
     assets/characters/kid/base.png     (and/or assets/characters/friend/base.png)
2. Optional blinking eyes overlay (same pixel dimensions as base.png):
     assets/characters/kid/blink.png
3. Optional 9 Rhubarb mouth shape overlays (same pixel dimensions as base.png):
     mouth_X.png, mouth_A.png, mouth_B.png, mouth_C.png, mouth_D.png,
     mouth_E.png, mouth_F.png, mouth_G.png, mouth_H.png
4. Or, if you upload a mouthless base.png and want the studio's vector mouths drawn automatically,
   create assets/characters/kid/config.json:
     {"use_vector_mouth": true, "mouth_x": 240, "mouth_y": 260, "mouth_scale": 0.9}
