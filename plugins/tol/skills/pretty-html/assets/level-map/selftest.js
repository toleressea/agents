// headless self-test, built into a copy of the page as a hook: inline_data.py level-map.html data.json test.html selftest.js
// needs a level with at least two items of one editable kind that has a box prefab, and prints PASS and FAIL lines into the pre block with id selftest
addEventListener('load', () => {
  const out = [], ok = (c, m) => out.push((c ? 'PASS ' : 'FAIL ') + m);
  try {
    localStorage.clear(); state = load();
    const kind = EDITABLE.find(k => k.prefabs && k.prefabs.box);
    const L = DATA.levels.find(l => l.items.filter(it => it.kind === kind.id).length >= 2);
    openEditor(L.name);
    const its = items(), a = its.find(it => it.kind === kind.id), b = its.filter(it => it.kind === kind.id)[1];
    const a0 = structuredClone(a.v);
    const toScreen = (x, y) => { const r = cv.getBoundingClientRect(), d = devicePixelRatio || 1; return [r.left + (x * view.s + view.ox) / d, r.top + (-y * view.s + view.oy) / d]; };
    const fire = (t, el, x, y) => el.dispatchEvent(new MouseEvent(t, { clientX: x, clientY: y, bubbles: true }));
    const dragFrom = (x, y, dx, dy) => { const [sx, sy] = toScreen(x, y); fire('mousedown', cv, sx, sy); fire('mousemove', window, sx + dx, sy + dy); fire('mouseup', window, sx + dx, sy + dy); };

    dragFrom(a.v.x, a.v.y, 50, 0);
    ok(a.v.x > a0.x + 1 && Math.abs(a.v.y - a0.y) < 0.2, `drag moves ${L.name} item 1 right: ${a0.x} -> ${a.v.x}`);
    sel = its.indexOf(a);
    const h = handles(a)[0], before = a.shape === 'circle' ? a.v.r : a.v.w;
    dragFrom(h.x, h.y, 30, 0);
    const after = a.shape === 'circle' ? a.v.r : a.v.w;
    ok(after > before + 1, `handle resizes ${a.shape}: ${before} -> ${after}`);

    addItem(kind.id, 'box');
    const n = its.at(-1), want = kind.defaults && kind.defaults.box;
    ok(n.shape === 'box' && !n.id && kind.fields.every(f => f.name in n.v), 'add box has every field');
    ok(!want || Object.keys(want).every(k => n.v[k] === want[k]), 'add box starts as its prefab: ' + JSON.stringify(want));
    const rot = handles(n).find(x => x.k === 'rot');
    // the rotate handle sits above the box, so dragging it to the box's right turns it 90 degrees clockwise
    const [cx, cy] = toScreen(n.v.x, n.v.y), [rx, ry] = toScreen(rot.x, rot.y);
    dragFrom(rot.x, rot.y, cx + (ry - cy) * -1 - rx, cy - ry);
    // mouse events can round to whole pixels, so the angle can be one degree off
    ok(Math.abs(n.v.rotation + 90) <= 1, 'rotate handle turns the box to ' + n.v.rotation);

    const capped = kind.fields.find(f => f.max != null && f.type !== 'bool');
    setField(capped.name, capped.max + 5);
    ok(n.v[capped.name] === capped.max, `${capped.name} clamped to max ${capped.max}`);
    setField(capped.name, (capped.min ?? 0) - 5);
    ok(n.v[capped.name] === (capped.min ?? 0), `${capped.name} clamped to min ${capped.min ?? 0}`);
    const pair = kind.fields.find(f => f.maxField), hi = kind.fields.find(f => f.name === pair.maxField);
    setField(pair.maxField, hi.min + 1); setField(pair.name, hi.min + 3);
    ok(n.v[pair.maxField] === n.v[pair.name], `${pair.name} above ${pair.maxField} pulls it up to ${n.v[pair.maxField]}`);
    setField(pair.maxField, hi.min);
    ok(n.v[pair.name] === hi.min, `${pair.maxField} below ${pair.name} pulls it down to ${n.v[pair.name]}`);
    const intField = kind.fields.find(f => f.type === 'int');
    setField(intField.name, (intField.min ?? 0) + 1.6);
    ok(n.v[intField.name] === (intField.min ?? 0) + 2, `int field ${intField.name} rounds 1.6 up`);

    addItem(kind.id, 'box'); deleteSelected();
    sel = its.indexOf(b); deleteSelected();
    ok(!its.includes(b), 'delete removes item 2');
    setNotes('test note');

    const ex = buildExport(), lv = ex.levels[L.name];
    ok(JSON.stringify(Object.keys(ex.levels)) === JSON.stringify([L.name]), 'only the edited level exported: ' + Object.keys(ex.levels));
    const moved = ['x', 'y', ...(a.shape === 'circle' ? ['r'] : ['w', 'h'])].filter(k => !same(a0[k], a.v[k]));
    ok(lv.update.length === 1 && lv.update[0].id === a.id && JSON.stringify(Object.keys(lv.update[0].changes)) === JSON.stringify(moved), 'update lists item 1 with ' + moved);
    ok(lv.update[0].changes.x.from === a0.x && lv.update[0].changes.x.to === a.v.x, 'update carries from and to');
    ok(lv.delete.length === 1 && lv.delete[0].id === b.id, 'delete lists item 2');
    ok(lv.add.length === 1 && lv.add[0].shape === 'box' && JSON.stringify(Object.keys(lv.add[0].values)) === JSON.stringify(['x', 'y', 'w', 'h', 'rotation', ...kind.fields.map(f => f.name)]), 'add lists one box, values in order');
    ok(lv.add[0].values.rotation === n.v.rotation && lv.add[0].values[capped.name] === n.v[capped.name], 'add carries the edited values');
    ok(lv.notes === 'test note' && lv.scene === L.scene, 'notes and scene exported');
    ok(JSON.parse(localStorage.getItem(KEY))[L.name].items.length === its.length, 'state saved to localStorage');
    window.confirm = () => true; resetLevel();
    ok(JSON.stringify(state[L.name]) === JSON.stringify(fresh(L)) && !Object.keys(buildExport().levels).length, 'reset level restores the scene, export empty');
  } catch (e) { ok(false, 'threw ' + e.stack); }
  localStorage.clear();
  document.body.insertAdjacentHTML('beforeend', '<pre id="selftest">' + out.join('\n') + '</pre>');
});
