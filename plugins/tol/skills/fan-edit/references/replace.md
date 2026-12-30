# Replacing clothes, objects or characters

The model (Wan 2.1 VACE 14B) sees the shot with the masked area painted gray, a text, and one reference picture. With
`fabric`, it also starts from plain cloth in that color, lit like the film, instead of from noise.
Only the masked area goes back into the film, with its brightness and grain matched to the picture around it. Nothing
else is corrected, on purpose: see "Flat cloth" in `lessons.md`.

1. **Agree on the wish in words:** setting, colors, what must be covered, what may show. Write it down.
2. **Pick 3 to 5 scenes that differ:** a close-up, a wide shot, another light, another pose, one with fast movement.
3. **Mask them** with `track.py mask`, and look at each sheet before you render. See "Masks" below.
4. **Design.** Make several looks with text only, on one simple scene: standing, calm, body well visible. Let the
   operator choose before you do other scenes. Check each picture against its text, because the model may ignore a part
   of it, such as the neckline. Do not offer a look that breaks the wish from step 1.
5. **Write the garment down once.** Look at the picture the operator approved and name every part of it in the look's
   `prompt`: cloth, **folds**, color, neckline, back, belt (width, material, color, place), skirt length. The same words
   go into every shot. Only `scene` changes.
6. **Make the reference.** Cut the chosen design out onto white with `track.py cutout`. For close-ups, also save a
   version with only the upper half. Fix flaws in the reference, because every shot copies them.
7. **Compare.** `gen --looks a b c` puts the film on top, then one row per look, with one column per scene. A garment
   must be the same in the whole row before you go on.
8. **Test in motion.** `gen` a close-up, a wide shot and the hardest type, 2 to 3 seconds each. Put them next to the
   approved picture, and let the operator grade them. Do this again after every change to the recipe.
9. **Give every shot the same cloth.** Set `fabric` in the look, and per shot where the light differs. Compare all shots
   with one approved shot for darkness.
10. **Do the rest.** In a scene with several camera cuts, start with the hardest one, because it decides whether the
   scene works. For a shot that fails, try in this order: a better mask, better words, another seed, a reference for
   that angle, a shorter range. Render only the shot that has the fault. After three tries, ask the operator: card, blur, cut, or accept it.

## Masks

- **Repaint as little as possible:** only the old costume, the skin that must be covered, and the room the new garment
  needs. A design with covered shoulders needs a mask over the shoulders, and a long skirt needs room around the legs.
- **`keep`** is for parts next to the garment: head, neck, hair, arms, hands. When arms or shoulders are inside the mask,
  the model makes up a new pose, and the body no longer fits the head.
- **`front`** is for thin parts that lie on the garment: chain, braid, rope, a hand on the waist. Cutting them out of the
  mask leaves skin inside and beside them. Check that the tracked shape has gaps where the chain has gaps.
- **The mask's edge becomes the garment's edge.** Draw it like a tailor: up to the collar all around, closed at the
  back, a smooth armhole, one smooth line from chest to waist to skirt. Do not follow tassels, straps or loose cloth of
  the old costume.
- **Leftovers:** look for skin, metal and old cloth just outside the mask, most of all in fast frames.
- **Fast movement:** `join = 0`, and a mask for each short range. Split a range at every camera cut.
- **Two people** in one shot need two masks and two edits.
- **Coverage must not jump** between two frames. Compare the outline of the garment in neighbouring frames.

## Small faults in a good render

Fix these in the pictures in `gen/<edit>/out/`, with a small script per shot. Another render often repairs one place and
breaks another. `render` notices the change.

- A thin line of skin at an edge, a slit, a pale spot: fill it with the cloth next to it, with its grain and blur.
- A belt with the wrong number of bands or the wrong height: warp the good part of it.
- A part of the film that got lost, such as a braid or a hand: put the film's own pixels back, or add a `front` part.
- One smooth front among gathered ones: fit the front of an approved shot onto this one, and let it follow the body.
- Copy the edit's `out` folder first. A new render moves the present one to `gen/<edit>/old/`, touch-ups included.

## Removing a person

1. Find a film frame with the same camera view and without the person: `picture = <frame>`. When there is none, make a
   replace edit of one frame with a large mask and a text for the empty background, and use its name as `picture`.
2. Mask the person with room around them. Whatever passes in front needs a `front` part, or `keep` when it stands beside.
3. This works for a camera that stands still. For a moving one, the picture must follow the camera, and this tool
   cannot do that yet.

**Limits.** At most 81 frames per edit. Split a longer shot into several edits, and check the join, because the
content can change there and the second part can start brighter. Replacing a whole speaking character was never tried with this tool, and it also needs new
sound, which this tool does not make.

🤖 Generated with stochastic optimism by clankers 🤖
