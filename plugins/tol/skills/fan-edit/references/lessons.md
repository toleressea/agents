# Lessons

From the first film edited this way (4K HEVC, 69 ranges, 37 sound tracks), from one night of replacing a costume in all
69 ranges with separate scripts, and from the tool's tests.

**Finding shots**
- The shot detector missed a flash of 3 frames. The red-border sheets from `plan` show such mistakes.
- Subjects also show up in reflections, behind windows and in the far background.
- Twelve ranges of one scene were rendered all night, and then the operator chose to cut the whole scene. Ask first.

**Blur and cards**
- Blurring only a body in place leaves a skin-colored shape that looks nude. The masked blur therefore fills the area
  from its surroundings.
- Burned-in subtitles need solid white in their center to be recognized, or bright cloth leaks in.
- Black screens with short text worked better than expected. Offer them early. Do not put them over failed shots without
  asking: a night of work looked like a black film, and the operator wanted to see the clothes.

**Color and splicing**
- When a scene is removed: end before a wipe or dissolve starts, or a ghost of the next scene shows. Building the
  film's own kind of wipe again made the join work.
- Sound at a join changes hard, in the middle of the transition, because it is not encoded again. Music or a loud
  effect across the join can be heard as a jump. Move the cut to a quiet moment.
- ffmpeg 8 converts colors silently when only the output has color tags. Tag the raw input too.
- A check on small gray pictures passed a film with slightly wrong colors. Compare full color frames.
- A file can play well from the start and still break after a jump. Every keyframe needs the decoder settings.
- ffmpeg moved some frames after a join, because Matroska does not store decoding times and ffmpeg guessed them. A test
  with another arrangement of edits found it, after four others had passed. Trust `verify`, not the look of the film.
- ffmpeg copied the first sound track's title to all tracks when tags were mapped by hand.

**The operator's PC**
- Killed ffmpeg processes stay in an AMD driver list on Windows (`HKCU\Software\AMD\HKIDs`). After 1,544 of them,
  Snipping Tool needed 38 seconds to open. After a big run, check that the list is still short.
- Parallel tests during a render made the PC lag. Run one heavy job at a time.

**Generated content**
- Text alone gives a different garment in every scene. One fixed reference picture fixes most of it.
- A full-length reference gave wrong clothes in close-ups. A reference with only the upper half worked.
- "Fitted" made clothes cling. "Loose, thick, opaque" helped.
- Repainting the arms, shoulders and neck gave wrong poses and a body that did not fit the head. Keeping them from the
  film was the largest improvement of all.
- Compare with the original frame every time. The operator saw wrong arms at once when the original was next to them.
- Small holes in the mask leave bright spots, and pieces of the old costume outside the mask stay visible. Check both.
- Close-ups looked better than wide shots. Fast turns, crossed legs, raised knees and bright stage light were the hardest.
- The text is a wish, not a rule. "High closed neckline" once gave an open one, and "no pleats" still gave some pleats.
- Brown cloth came out violet in window light. The tint came from the model, not from putting the picture back. The tool
  does not correct the tint, so look for it on the sheets.
- Brown cloth in a bright stripe of light can look like bare skin. Choose a darker or clearly different color.
- To remove a person, "paint the empty background" put a second copy of another character in their place. One clean
  background picture behind the people in front worked in all five shots, and the operator kept them.

**Cloth that looks real**
- The operator sent back 54 of 69 ranges. 26 of those notes said matte, computer-made, or without folds.
- The first cause was color work after the render: one brown for all, softened light, the film's light on top.
- The second cause was the reference. It was a flat drawing. With a photo-like cutout of the dress from the best render,
  the same model in the same 6 steps gave real cloth, and the operator kept every one of the 12 shots in the next round.
  A slow mode with 30 steps was not needed.
- Words that worked: "sewn from heavy matte wool crepe, real woven cloth with a fine weave, soft shadows in the folds, a
  real costume worn by a real person, photographed on film". Name the folds too: "many soft narrow folds start at the
  collar and fan out downward".
- A start picture of plain cloth (`fabric`) held the outline in some shots, but often gave flat cloth. Use it only where
  the shape must stay, such as a back view, with `start` 0.85 to 0.9. Around 0.6 the cloth was blurry or plain noise.
- Folds pasted from an approved shot were rejected in nine shots at once: "CGI overlaid on top". Fewer folds that move
  with the body look better than many that do not.
- Five belt lines drawn to fit any width looked forced. One belt design, rendered alone and enlarged, was accepted
  everywhere. It then needed 15% less brightness, which is only color work.
- When something looks wrong, look at the raw frames in `gen/<edit>/out` first, and correct as little as possible.
- A patch at a collar gap covered the frames that were named, and the flicker stayed in others. The cause was a mask that
  ended below the collar.
- Words become pictures. "Fur hide with hanging paws" for a throne gave a sleeping dog. Describe materials, not animals. "No skin" and
  "no slit" gave skin and slits, and several renders were lost before the text named only cloth.
- Dress color that drifts inside a shot: measure something in the film beside the dress over time, and correct the dress
  by the same change.

**Reviews**
- Reviewers that did not make the pictures found real faults that the maker had missed nearly every time.
- They still passed 18 ranges that the operator sent back, and failed 5 that the operator kept. They judged each shot
  against a list, from still frames, and the list did not ask for folds or the approved belt.
- A shot passed on its first, middle and last frames, and failed when somebody looked at the rest. `review` therefore
  shows every frame. Flicker needs the moving clip.
- "I see nothing wrong" was the wrong answer to two notes. Once a strip of skin showed for a few frames, and it was
  explained away as another actor's hand. Look at the exact frame and its neighbours before you answer a note.
- New versions of shots that the operator had already accepted were often worse. Keep the accepted one, and offer the new
  one next to it. `version` holds a shot at the accepted render.
- One script overwrote good renders while it updated another part of the same shot. Results are now kept as versions.
- After every shot was approved one by one, seven reviewers with one topic each looked at all shots together. They found
  21 faults worth fixing in approved shots, among them a flat shape without folds, an extra arm and a pink dress.
- After the check of all shots together, the operator watched every shot once more in film order and sent 10 of 57 back,
  for shoes, one collar and folds that differed from the neighbours. Plan this last pass before the long encode.
- The two hardest shots were solved by rounds of three new reviewers, who were not told what had been changed. After each
  round the maker fixed what they named, and the next round had new reviewers.
- Four of those rounds missed a bare leg, because their pictures started at frame 18 of the shot. They also passed a leg
  that was too short, and only the operator saw it. Give reviewers every frame, with the film beside the result.
- Reviewers see stills, and were 60 to 80% sure at the end. Playback stays the operator's job. A goal such as "nobody can
  tell" never ends by itself: agree on how many rounds must pass, and stop when the operator says "good enough".
- A measurement found what 13 reviewers of still pictures could not: in 8 pieces the dress jumped a little in one frame,
  where two render parts met. Compare the change from frame to frame inside the mask with its neighbours and with the
  film. The fix: move the difference along the film's own motion and spread it over 7 frames on each side.
- Of 15 late retouches that a new reviewer rated better, the operator kept 12 and went back to the old version for 3.
- A person was painted out in four shots and forgotten in a fifth between them. It was noticed only in the finished film,
  because every review looked at one costume or one shot. Check who and what is in the room from shot to shot.
- Color masks for small retouches spilled onto skin and background. Outlines set by hand per frame worked.
- More tries did not help when the same complaint came back. Change the method, on a shot that already works.
- Look at three finished test clips with the operator before a night run. This is the cheapest step of all.

🤖 Generated with stochastic optimism by clankers 🤖
