"""Assemble the app demo from real screenshots (assets/shots) and the recorded narration.

Each scene is a list of steps: a screenshot, when it appears (a narration word), where the
camera settles (a rectangle in the app's own 1280x720 CSS pixels) and what gets outlined.
Nothing on the screenshots is redrawn; overlays only frame and label what the app showed.
"""
import json, pathlib, re, subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
K = 1.5                                   # CSS px of the captured app -> px of the 1920x1080 frame
LEAD, GAP, SCENE_GAP, TAIL = 0.4, 0.3, 0.55, 2.2
OVERRIDE = {'p1': [.5, .75, .99, 1.59, 2.22, 2.26, 2.53, 2.76, 2.88, 3.13, 3.39, 3.68, 4.0, 4.27, 4.52, 5.16, 5.96, 6.88, 7.14, 7.70]}
COL = [288, 0, 680, 720]                  # the app's main content column

def S(shot, at=None, cam=None, hl=(), hl_at=None):
    return {'shot': shot, 'at': at, 'cam': cam, 'hl': list(hl), 'hl_at': hl_at}

SCENES = [
 dict(id='a', lines=['a1'], label='Purification assistant · test setup', steps=[S('01-form-empty', cam=[230, 0, 1050, 590])]),
 dict(id='b', lines=['b1'], label='Step 1 · Describe the sample', steps=[S('02-sample-delivery', cam=[288, 290, 680, 290], hl=[[638, 339, 299, 42], [638, 422, 299, 42], [316, 506, 299, 42], [638, 506, 299, 42]], hl_at=[('b1', 4), ('b1', 10), ('b1', 13), ('b1', 17)])]),
 dict(id='c', lines=['c1'], label='Step 2 · Identify the compound', steps=[S('03-image-attached', cam=[288, 0, 680, 420], hl=[[316, 312, 620, 96], [316, 10, 299, 42]], hl_at=[('c1', 11), ('c1', 17)])]),
 dict(id='d', lines=['d1'], label='Image reading · attempt 1 · Gemini', steps=[S('04-ocr-1-gemini-top', cam=[288, 70, 680, 320]), S('05-ocr-1-gemini-checks', at=('d1', 6), cam=[288, 340, 690, 200], hl=[[316, 465, 620, 51]], hl_at=[('d1', 11)])]),
 dict(id='e', lines=['e1'], label='Image reading · attempt 2 · Gemini', steps=[S('06-ocr-2-gemini-top', cam=[288, 70, 680, 320]), S('07-ocr-2-gemini-checks', at=('e1', 3), cam=[288, 340, 690, 200], hl=[[316, 465, 620, 51]], hl_at=[('e1', 5)])]),
 dict(id='f', lines=['f1'], label='Image reading · attempt 3 · DeepSeek', steps=[S('08-switch-model', cam=[288, 300, 680, 320], hl=[[316, 339, 620, 43]], hl_at=[('f1', 2)]), S('10-ocr-3-deepseek-checks', at=('f1', 7), cam=[288, 330, 690, 220], hl=[[316, 405, 620, 120]], hl_at=[('f1', 12)])]),
 dict(id='g', lines=['g1'], badge='Human check 1 of 4 · the structure', steps=[S('09-ocr-3-deepseek-top', cam=[288, 70, 680, 320]), S('10-ocr-3-deepseek-checks', at=('g1', 7), cam=[288, 0, 690, 310], hl=[[316, 14, 620, 274]], hl_at=[('g1', 7)]), S('09-ocr-3-deepseek-top', at=('g1', 12), cam=[288, 70, 680, 320], hl=[[316, 97, 620, 268]], hl_at=[('g1', 17)])]),
 dict(id='h', lines=['h1'], label='Back to another route · CAS number and name', steps=[S('11-fallback-cas-name', cam=[288, 290, 680, 230], hl=[[638, 339, 299, 42], [316, 339, 299, 42]], hl_at=[('h1', 10), ('h1', 14)]), S('13-review-ok-checks', at=('h1', 16), cam=[288, 320, 690, 290]), S('12-review-ok-top', at=('h1', 19), cam=[288, 70, 680, 320])]),
 dict(id='i', lines=['i1'], label='Step 3 · Predicted properties', steps=[S('14-properties-top', cam=[288, 360, 690, 300]), S('15-properties-ion', at=('i1', 12), cam=[288, 120, 690, 220], hl=[[316, 177, 620, 91]], hl_at=[('i1', 13)])]),
 dict(id='j', lines=['j1'], badge='Human check 2 of 4 · the predicted properties', steps=[S('16-properties-accept-before', cam=[288, 270, 690, 190], hl=[[310, 340, 632, 38]], hl_at=[('j1', 6)]), S('17-properties-accepted', at=('j1', 10), cam=[260, 270, 1000, 190], hl=[[288, 336, 950, 47]], hl_at=[('j1', 10)])]),
 dict(id='k', lines=['k1'], label='Step 4 · The rules choose the first condition', steps=[S('18-m2-condition', cam=[288, 0, 690, 350])]),
 dict(id='l', lines=['l1'], badge='Human check 3 of 4 · sample prepared and loaded', steps=[S('20-run1-method', cam=[288, 0, 690, 240]), S('21-run1-confirm-before', at=('l1', 4), cam=[288, 320, 690, 200]), S('22-run1-confirm-after', at=('l1', 9), cam=[288, 320, 690, 200], hl=[[310, 344, 632, 68]], hl_at=[('l1', 9)])]),
 dict(id='m', lines=['m1'], label='Run 1 · simulated instrument result', steps=[S('23-run1-result-table', cam=[300, 140, 650, 190], hl=[[316, 236, 620, 38], [316, 276, 620, 38]], hl_at=[('m1', 2), ('m1', 13)])]),
 dict(id='n', lines=['n1'], label='The result steers the next run', steps=[S('24-run1-decision', cam=[288, 270, 690, 250], hl=[[316, 299, 620, 122]], hl_at=[('n1', 1)]), S('25-run2-focused', at=('n1', 7), cam=[288, 0, 690, 250])]),
 dict(id='o', lines=['o1'], label='Run 2 · focused gradient · simulated result', steps=[S('29-run2-result-table', cam=[300, 0, 650, 300]), S('30-run2-pass', at=('o1', 8), cam=[288, 280, 690, 170], hl=[[316, 332, 620, 56]], hl_at=[('o1', 8)])]),
 dict(id='p', lines=['p1'], badge='Human check 4 of 4 · the scale-up', steps=[S('32-m4-empty', cam=[288, 270, 690, 270]), S('33-m4-dwell', at=('p1', 9), cam=[288, 290, 690, 180], hl=[[316, 339, 620, 42]], hl_at=[('p1', 10)])]),
 dict(id='q', lines=['q1'], label='Step 5 · The preparative method', steps=[S('34-m4-plan', cam=[288, 0, 690, 340]), S('36-m4-accept-after', at=('q1', 19), cam=[288, 330, 690, 190], hl=[[310, 388, 632, 86]], hl_at=[('q1', 20)])]),
 dict(id='r', lines=['r1'], label='Step 6 · First preparative injection · simulated', steps=[S('38-m5-initialized', cam=[288, 0, 690, 380])]),
 dict(id='s', lines=['s1'], card='dev'),
 dict(id='t', lines=['t1'], card='checks'),
]

script = {i: cap for i, cap, _ in json.loads((ROOT / 'work/script.json').read_text())}
dur = lambda f: float(subprocess.run(['ffprobe', '-v', '0', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)], capture_output=True, text=True).stdout)

def words(line):
    data = json.loads((ROOT / f'work/tr/{line}.json').read_text()); data = data if isinstance(data, list) else data['words']
    starts = OVERRIDE.get(line) or [w['start'] for w in data]; text = script[line].split()
    assert len(text) == len(starts), (line, len(text), len(starts))
    return [{'text': t, 'start': s} for t, s in zip(text, starts)]

t, lines = 0.0, {}
for sc in SCENES:
    sc['start'] = round(t, 3); t += LEAD; sc['cues'] = {}
    for i in sc['lines']:
        d = dur(ROOT / f'assets/vo/{i}.wav'); w = words(i)
        lines[i] = {'start': round(t, 3), 'dur': round(d, 3), 'words': w}
        sc['cues'][i] = {'at': round(t - sc['start'], 3), 'w': [round(t - sc['start'] + x['start'], 3) for x in w], 'end': round(t - sc['start'] + d, 3)}
        t += d + GAP
    t += (TAIL if sc is SCENES[-1] else SCENE_GAP) - GAP
    sc['dur'] = round(t - sc['start'], 3)
TOTAL = round(t, 3)

def camera(rect, tight=1.0):
    """Scale and offset that bring `rect` (app CSS px) to the upper-middle of the frame, clear of the subtitles."""
    x, y, w, h = [v * K for v in rect]
    z = min(1920 / (w * 1.1), 880 / (h * 1.12), 2.4) * tight; z = max(z, 1.0)
    tx = min(0, max(1920 - 1920 * z, 960 - (x + w / 2) * z)); ty = min(0, max(1080 - 1080 * z, 480 - (y + h / 2) * z))
    return round(z, 4), round(tx, 1), round(ty, 1)

head = (ROOT / 'work/src/_head.js').read_text().rstrip()
STYLE = '''
    #root { position: absolute; inset: 0; font-family: Inter, sans-serif; color: #1B1B1F; background: #FFFFFF; overflow: hidden; }
    .stage { position: absolute; inset: 0; }
    .layer { position: absolute; inset: 0; overflow: hidden; opacity: 0; background: #FFFFFF; }
    .cam { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; }
    .cam img { position: absolute; left: 0; top: 0; width: 1920px; height: 1080px; }
    .hl { position: absolute; border: 5px solid #7523FF; border-radius: 10px; background: rgba(117, 35, 255, 0.08); opacity: 0; }
    .label { position: absolute; left: 48px; top: 40px; padding: 12px 26px; border-radius: 12px; background: #FFFFFF; border: 3px solid #1B1B1F; font-size: 32px; font-weight: 700; letter-spacing: -0.01em; }
    .badge { position: absolute; left: 48px; top: 40px; padding: 14px 28px; border-radius: 12px; background: #7523FF; color: #FFFFFF; font-size: 34px; font-weight: 700; letter-spacing: -0.01em; }
    .frame { position: absolute; inset: 0; border: 12px solid #7523FF; pointer-events: none; }
'''

def footage(sc):
    sid, layers, js = sc['id'], [], []
    cue = lambda c: sc['cues'][c[0]]['w'][c[1]]
    times = [0 if st['at'] is None else round(cue(st['at']) - 0.15, 3) for st in sc['steps']] + [sc['dur']]
    for k, st in enumerate(sc['steps']):
        z, tx, ty = camera(st['cam']) if st['cam'] else (1, 0, 0)
        z0, tx0, ty0 = camera(st['cam'], 0.84) if st['cam'] else (1, 0, 0)
        boxes = ''.join(f'<div class="hl" id="{sid}-h{k}-{j}" style="left:{r[0]*K-9}px;top:{r[1]*K-9}px;width:{r[2]*K+18}px;height:{r[3]*K+18}px"></div>' for j, r in enumerate(st['hl']))
        layers.append(f'      <div class="layer" id="{sid}-l{k}"><div class="cam" id="{sid}-c{k}"><img src="assets/shots/{st["shot"]}.png" alt="">{boxes}</div></div>')
        t0, t1 = times[k], times[k + 1]
        if k == 0: js.append(f'    tl.set("#{sid}-l0", {{ opacity: 1 }}, 0);')
        else: js.append(f'    tl.fromTo("#{sid}-l{k}", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.3, ease: "power2.out" }}, {t0});')
        js.append(f'    tl.fromTo("#{sid}-c{k}", {{ scale: {z0}, x: {tx0}, y: {ty0}, transformOrigin: "0 0" }}, {{ scale: {z}, x: {tx}, y: {ty}, duration: 1.3, ease: "power3.out" }}, {t0});')
        hold = max(t1 - t0 - 1.3, 0.2)                     # a slow push keeps a held screenshot alive
        js.append(f'    tl.to("#{sid}-c{k}", {{ scale: {round(z * 1.025, 4)}, x: {round(tx - 0.0125 * 1920 * z, 1)}, y: {round(ty - 0.0125 * 1080 * z, 1)}, duration: {round(hold, 3)}, ease: "none" }}, {round(t0 + 1.3, 3)});')
        for j, _ in enumerate(st['hl']):
            at = cue(st['hl_at'][j]) if st['hl_at'] else t0 + 0.6
            js.append(f'    tl.fromTo("#{sid}-h{k}-{j}", {{ opacity: 0, scale: 1.08 }}, {{ opacity: 1, scale: 1, duration: 0.35, ease: "back.out(1.6)" }}, {round(max(at, t0 + 0.2), 3)});')
    tag = f'<div class="frame" id="{sid}-frame"></div><div class="badge" id="{sid}-tag">{sc["badge"]}</div>' if sc.get('badge') else f'<div class="label" id="{sid}-tag">{sc["label"]}</div>'
    js.append(f'    tl.fromTo("#{sid}-tag", {{ opacity: 0, x: -24 }}, {{ opacity: 1, x: 0, duration: 0.4, ease: "power4.out" }}, 0.25);')
    return f'''<template>
  <style>{STYLE}  </style>
  <div id="root" data-composition-id="{sid}" data-width="1920" data-height="1080">
    <div class="stage" id="{sid}-stage">
{chr(10).join(layers)}
      {tag}
    </div>
  </div>
  <script>
    const DUR = {sc['dur']};
    const tl = gsap.timeline({{ paused: true }});
    {'' if sc is SCENES[0] else f'tl.fromTo("#{sid}-stage", {{ opacity: 0 }}, {{ opacity: 1, duration: 0.2, ease: "power2.out" }}, 0);'}
{chr(10).join(js)}
    tl.to("#{sid}-stage", {{ opacity: 0, duration: 0.18, ease: "power2.in" }}, DUR - 0.2);
    window.__timelines["{sid}"] = tl;
  </script>
</template>
'''

for sc in SCENES:
    if sc.get('card'):
        src = (ROOT / f"work/src/{sc['card']}.html").read_text().replace('/*HEAD*/', head)
        src = src.replace('__CUES__', json.dumps(sc['cues'])).replace('__DUR__', str(sc['dur'])).replace('__DATA__', '{}').replace('__ID__', sc['id'])
    else:
        src = footage(sc)
    (ROOT / f"compositions/{sc['id']}.html").write_text(src)

# ---- captions: dark text on a white pill, because they sit over screenshots ----
groups = []
for i, line in lines.items():
    cur = []
    for k, w in enumerate(line['words']):
        cur.append(w); nxt = line['words'][k + 1] if k + 1 < len(line['words']) else None
        if not nxt or re.search(r'[.?!:]$', w['text']) or len(cur) >= 6 or (len(cur) >= 3 and w['text'].endswith(',')):
            groups.append({'text': ' '.join(x['text'] for x in cur), 'start': round(max(line['start'] + cur[0]['start'] - 0.06, 0.15), 3), 'end': round(line['start'] + (nxt['start'] if nxt else line['dur'] - 0.15), 3)}); cur = []
for a, b in zip(groups, groups[1:]): a['end'] = round(min(max(a['end'], a['start'] + 0.7), b['start'] - 0.02), 3)
caps = '\n'.join(f'    <div class="cap" id="cap{k}"><span>{g["text"]}</span></div>' for k, g in enumerate(groups))
(ROOT / 'compositions/captions.html').write_text(f'''<template>
  <style>
    #root {{ position: absolute; inset: 0; pointer-events: none; }}
    .cap {{ position: absolute; left: 0; right: 0; bottom: 54px; text-align: center; opacity: 0; visibility: hidden; font-family: Inter, sans-serif; font-size: 44px; line-height: 1.2; letter-spacing: -0.01em; color: #1B1B1F; }}
    .cap span {{ display: inline-block; padding: 10px 30px 12px; border-radius: 14px; background: #FFFFFF; box-shadow: 0 4px 18px rgba(27, 27, 31, 0.22); }}
  </style>
  <div id="root" data-composition-id="captions" data-width="1920" data-height="1080" data-layout-allow-caption-zone>
{caps}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    {json.dumps([[g['start'], g['end']] for g in groups])}.forEach(([start, end], k) => {{
      const el = "#cap" + k;
      tl.set(el, {{ visibility: "visible" }}, start);
      tl.fromTo(el, {{ opacity: 0 }}, {{ opacity: 1, duration: 0.1, ease: "power2.out" }}, start);
      tl.to(el, {{ opacity: 0, duration: 0.1, ease: "power2.in" }}, end - 0.1);
      tl.set(el, {{ opacity: 0, visibility: "hidden" }}, end);
    }});
    window.__timelines["captions"] = tl;
  </script>
</template>
''')
srt = lambda x: '%02d:%02d:%02d,%03d' % (x // 3600, x % 3600 // 60, x % 60, round(x % 1 * 1000) % 1000)
(ROOT / 'subtitles.srt').write_text(''.join(f"{k + 1}\n{srt(g['start'])} --> {srt(g['end'])}\n{g['text']}\n\n" for k, g in enumerate(groups)))

hosts = '\n'.join(f'''      <div id="{s['id']}" data-composition-id="{s['id']}" data-composition-src="compositions/{s['id']}.html" data-start="{s['start']}" data-duration="{s['dur']}" data-track-index="1" data-track-kind="graphics" data-width="1920" data-height="1080"></div>''' for s in SCENES)
audio = '\n'.join(f'''      <audio id="vo-{i}" class="clip" src="assets/vo/{i}.wav" data-start="{l['start']}" data-duration="{l['dur']}" data-track-index="3" data-volume="1"></audio>''' for i, l in lines.items())
music = f'''      <audio id="bgm" class="clip" src="assets/bgm.mp3" data-start="0" data-duration="{TOTAL}" data-track-index="4" data-volume="0.12" data-fade-in="0.4" data-fade-out="2"></audio>''' if (ROOT / 'assets/bgm.mp3').exists() else ''
(ROOT / 'index.html').write_text(f'''<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ margin: 0; width: 1920px; height: 1080px; overflow: hidden; background: #FFFFFF; }}
      #root {{ position: relative; width: 1920px; height: 1080px; font-family: Inter, sans-serif; color: #1B1B1F; }}
      #ground {{ position: absolute; inset: 0; background: #FFFFFF; }}
    </style>
  </head>
  <body>
    <div id="root" data-composition-id="main" data-start="0" data-duration="{TOTAL}" data-width="1920" data-height="1080">
      <div id="ground"></div>
{hosts}
      <div id="captions" data-composition-id="captions" data-composition-src="compositions/captions.html" data-start="0" data-duration="{TOTAL}" data-track-index="2" data-track-kind="captions" data-width="1920" data-height="1080"></div>
{audio}
{music}
    </div>
    <script>
      window.__timelines = window.__timelines || {{}};
      window.__timelines["main"] = gsap.timeline({{ paused: true }});
    </script>
  </body>
</html>
''')
(ROOT / 'work/timeline.json').write_text(json.dumps({'total': TOTAL, 'scenes': [{k: s[k] for k in ('id', 'start', 'dur')} for s in SCENES]}, indent=1))
print('total', TOTAL, len(groups), 'caption groups')
