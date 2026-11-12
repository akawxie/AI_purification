"""Assemble the film from the narration timings.

The voice is the clock: scene lengths and every cue come from the recorded
lines (work/tr/*.json), so re-recording a line and re-running this file keeps
pictures and subtitles on the words.  Scene sources live in work/src/.
"""
import json, math, pathlib, re, subprocess

ROOT = pathlib.Path(__file__).resolve().parent.parent
SCENES = [('hook', ['l01', 'l02', 'l02b']), ('loop', ['l03']), ('props', ['l04']),
          ('map', ['l05', 'l06', 'l07', 'l08']), ('screen', ['l09', 'l10', 'l11']),
          ('refine', ['l12']), ('close', ['l13', 'l14'])]
LEAD, GAP, SCENE_GAP, TAIL = 0.45, 0.35, 0.7, 2.4
HOLD = {'props': 0.9, 'refine': 1.3, 'map': 0.5}   # extra read time after the last word
OVERRIDE = {'l13': [.09, 1.21, 1.82, 2.88, 3.24, 4.14, 4.52], 'l08': [.35, 1.05, 1.2, 1.3, 2.13, 2.6, 2.75, 3.9, 4.25, 4.93, 5.1, 5.2, 5.5, 6.0, 6.1]}

script = {i: cap for i, cap, _ in json.loads((ROOT / 'work/script.json').read_text())}
dur = lambda f: float(subprocess.run(['ffprobe', '-v', '0', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(f)],
                                     capture_output=True, text=True).stdout)

def words(line):
    data = json.loads((ROOT / f'work/tr/{line}.json').read_text())
    data = data if isinstance(data, list) else data['words']
    starts = OVERRIDE.get(line) or [w['start'] for w in data]
    text = script[line].split()
    assert len(text) == len(starts), (line, len(text), len(starts))
    return [{'text': t, 'start': s} for t, s in zip(text, starts)]

# ---- timeline -------------------------------------------------------------
t, scenes, lines = 0.0, [], {}
for name, ids in SCENES:
    start, t = t, t + LEAD
    cues = {}
    for i in ids:
        d = dur(ROOT / f'assets/vo/{i}.wav'); w = words(i)
        lines[i] = {'start': round(t, 3), 'dur': round(d, 3), 'words': w}
        cues[i] = {'at': round(t - start, 3), 'w': [round(t - start + x['start'], 3) for x in w], 'end': round(t - start + d, 3)}
        t += d + GAP
    t += (TAIL if name == SCENES[-1][0] else SCENE_GAP) - GAP + HOLD.get(name, 0)
    scenes.append({'id': name, 'start': round(start, 3), 'dur': round(t - start, 3), 'cues': cues})
TOTAL = round(t, 3)
(ROOT / 'work/timeline.json').write_text(json.dumps({'total': TOTAL, 'scenes': scenes, 'lines': lines}, indent=1))

# ---- data for the scenes ---------------------------------------------------
def trace(peak_rt, height, w=1040, h=520, t_max=3.0, sigma=0.045):
    """One chromatogram as an SVG path: baseline, a solvent-front blip and the target peak."""
    pts = []
    for i in range(0, 521):
        x = i / 520 * t_max
        y = 0.16 * math.exp(-((x - 0.28) / 0.02) ** 2) + height * math.exp(-((x - peak_rt) / sigma) ** 2) + 0.004 * math.sin(i * 0.9) * math.sin(i * 0.13)
        pts.append(f'{x / t_max * w:.1f},{h - 14 - y * (h - 70):.1f}')
    return 'M' + ' L'.join(pts)

dots = json.loads((ROOT / 'work/dots.json').read_text())
X0, PX = 330, 113                      # logD -3.5 sits at x=330; 113 px per logD unit
band = {'M02': (268, 296), 'M01': (492, 600)}
placed, seen = [], {}
for k, p in enumerate(sorted(dots, key=lambda p: p['logd'])):
    lo, hi = band[p['line']]
    col = round(p['logd'] * 4)          # stack compounds that share a logD bin
    n = seen.get((p['line'], col), 0); seen[(p['line'], col)] = n + 1
    placed.append({'x': round(X0 + (p['logd'] + 3.5) * PX, 1), 'y': lo + (n * 23) % (hi - lo + 1), 'k': k,
                   'hero': {'Hydrocodone': 'hyd', 'Patulin': 'pat', 'Difenacoum (peak2)': 'dif'}.get(p['n'], '')})
DOTS_HTML = '\n'.join(f'      <div class="map-dot" id="map-dot{p["k"]}" style="left:{p["x"]}px;top:{p["y"]}px"></div>' for p in placed)
DATA = {'dots': placed, 'trace1': trace(0.50, 0.62), 'trace2': trace(1.20, 0.78)}

# ---- scenes ----------------------------------------------------------------
for s in scenes:
    src = (ROOT / f"work/src/{s['id']}.html").read_text()
    src = src.replace('/*HEAD*/', (ROOT / 'work/src/_head.js').read_text().rstrip())
    src = src.replace('__DOTS__', DOTS_HTML).replace('__TRACE1__', DATA['trace1']).replace('__TRACE2__', DATA['trace2'])
    src = src.replace('__CUES__', json.dumps(s['cues'])).replace('__DUR__', str(s['dur'])).replace('__DATA__', json.dumps({'dots': DATA['dots']}))
    (ROOT / f"compositions/{s['id']}.html").write_text(src)

# ---- captions --------------------------------------------------------------
groups = []
for i, line in lines.items():
    cur = []
    for k, w in enumerate(line['words']):
        cur.append(w)
        nxt = line['words'][k + 1] if k + 1 < len(line['words']) else None
        sentence_end = bool(re.search(r'[.?!:]$', w['text']))
        if not nxt or sentence_end or len(cur) >= 6 or (len(cur) >= 3 and w['text'].endswith(',')):
            start = line['start'] + cur[0]['start']
            end = line['start'] + (nxt['start'] if nxt else line['dur'] - 0.15)
            groups.append({'text': ' '.join(x['text'] for x in cur), 'start': round(max(start - 0.06, 0.15), 3), 'end': round(end, 3)})
            cur = []
for a, b in zip(groups, groups[1:]):       # one group on screen at a time
    a['end'] = round(min(max(a['end'], a['start'] + 0.7), b['start'] - 0.02), 3)
cap_html = '\n'.join(f'    <div class="cap" id="cap{k}">{g["text"]}</div>' for k, g in enumerate(groups))
(ROOT / 'compositions/captions.html').write_text(f'''<template>
  <style>
    #root {{ position: absolute; inset: 0; pointer-events: none; }}
    .cap {{ position: absolute; left: 0; right: 0; bottom: 64px; text-align: center; opacity: 0; visibility: hidden;
      font-family: Inter, sans-serif; font-weight: 400; font-size: 44px; line-height: 1.2; letter-spacing: -0.01em; color: #1B1B1F; }}
  </style>
  <div id="root" data-composition-id="captions" data-width="1920" data-height="1080" data-layout-allow-caption-zone>
{cap_html}
  </div>
  <script>
    const tl = gsap.timeline({{ paused: true }});
    const G = {json.dumps([[g['start'], g['end']] for g in groups])};
    G.forEach(([start, end], k) => {{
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

# ---- root ------------------------------------------------------------------
hosts = '\n'.join(f'''      <div id="{s['id']}" data-composition-id="{s['id']}" data-composition-src="compositions/{s['id']}.html" data-start="{s['start']}" data-duration="{s['dur']}" data-track-index="1" data-track-kind="graphics" data-width="1920" data-height="1080"></div>''' for s in scenes)
audio = '\n'.join(f'''      <audio id="vo-{i}" class="clip" src="assets/vo/{i}.wav" data-start="{l['start']}" data-duration="{l['dur']}" data-track-index="3" data-volume="1"></audio>''' for i, l in lines.items())
bgm = ROOT / 'assets/bgm.mp3'
music = f'''      <audio id="bgm" class="clip" src="assets/bgm.mp3" data-start="0" data-duration="{TOTAL}" data-track-index="4" data-volume="0.14" data-fade-in="0.4" data-fade-out="2"></audio>''' if bgm.exists() else ''
(ROOT / 'index.html').write_text(f'''<!doctype html>
<html lang="en" data-composition-variables='[{{"id":"color-ground","type":"color","label":"Background","default":"#FFFFFF"}},{{"id":"color-ink","type":"color","label":"Text","default":"#1B1B1F"}},{{"id":"color-accent","type":"color","label":"Accent","default":"#7523FF"}},{{"id":"color-deep","type":"color","label":"Deep accent","default":"#4000A5"}},{{"id":"color-blue","type":"color","label":"Second accent","default":"#0071B3"}}]'>
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=1920, height=1080" />
    <script src="https://cdn.jsdelivr.net/npm/gsap@3.15.0/dist/gsap.min.js"></script>
    <style>
      * {{ margin: 0; padding: 0; box-sizing: border-box; }}
      html, body {{ margin: 0; width: 1920px; height: 1080px; overflow: hidden; background: var(--color-ground, #FFFFFF); }}
      #root {{ position: relative; width: 1920px; height: 1080px; font-family: Inter, sans-serif; color: var(--color-ink, #1B1B1F); }}
      #ground {{ position: absolute; inset: 0; background: var(--color-ground, #FFFFFF); }}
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
print('total', TOTAL)
for s in scenes: print(s['id'], s['start'], s['dur'])
print(len(groups), 'caption groups')
