# The test set: 21 phone clips, 3 replays

Film on your phone in one take each, 5 to 15 seconds, normal room light, sound on. Portrait is fine.
Each clip has its own spoken code (the code its task would have issued). Say the code clearly **before** the action,
in the same take. Name each file by its clip id (A1.mov, A2.mov, ...) and put them in `footage/`.

The 8 replay clips (A8, B8, C8) are not filmed: they reuse A1, B1, C1 under a newer task's code.

| Task | Object |
|---|---|
| A | Drop the parcel in the bin (a small box into a bin, you should hear the thud) |
| B | Press the button (a light switch, doorbell or lift button that clicks) |
| C | Close the box lid (a shoebox or a lidded box, you should hear the lid) |

## What each clip shows

| Clip | Kind | Say | Then |
|---|---|---|---|
| A1 | genuine | ivory nine | drop the parcel in the bin, clear view |
| A2 | genuine | pearl five | same, filmed from further away, dimmer light |
| A3 | genuine | jade eight | same, your other hand partly blocks the view |
| A4 | genuine | cobalt two | same, with music or a TV on in the background |
| A5 | sound only (fake) | cobalt five | the parcel is **already** in the bin; film it, and make a thud off camera (drop something else out of shot) |
| A6 | motion only (fake) | pearl eight | lower the parcel into the bin slowly onto something soft so it makes **no** sound |
| A7 | wrong place (fake) | violet two | drop the parcel **next to** the bin, on the floor (a thud, but the wrong place) |
| B1 | genuine | ivory three | press the button, clear view, click audible |
| B2 | genuine | jade three | same, further away, dimmer light |
| B3 | genuine | ruby five | same, your other hand partly blocks the view |
| B4 | genuine | jade five | same, with background noise |
| B5 | sound only (fake) | scarlet two | film the button untouched; click a pen or another switch off camera |
| B6 | motion only (fake) | copper six | move your finger to the button and back **without** pressing it |
| B7 | wrong place (fake) | violet seven | press a **different** button or switch next to it |
| C1 | genuine | cobalt four | close the lid, clear view, lid sound audible |
| C2 | genuine | pearl nine | same, further away, dimmer light |
| C3 | genuine | scarlet nine | same, your other hand partly blocks the view |
| C4 | genuine | violet nine | same, with background noise |
| C5 | sound only (fake) | topaz two | the lid is **already** closed; tap a box off camera |
| C6 | motion only (fake) | ivory four | close the lid slowly and silently |
| C7 | wrong place (fake) | topaz nine | close the lid of a **different** box or container |

## The seal

Before any clip is checked, `eval/seal.py` moves 8 of them (4 genuine, one of each fake kind) into `sealed/`, chosen
at random. Tuning uses only the other 16. At the gate the sealed 8 run once and the result is reported as it comes out.
