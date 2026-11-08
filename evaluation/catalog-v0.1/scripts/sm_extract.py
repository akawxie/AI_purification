"""Extract Table 2/3 numerical cells; do not replace aqueous with mixed-solvent pKa."""
import re,json
from pathlib import Path
R=Path(__file__).resolve().parents[1];s=(R/'raw/sm-paper.txt').read_text();records=[]
for page in [32,33,34]:
 text=s.split(f'PAGE {page}\n')[1].split('\nPAGE ')[0]
 for line in text.splitlines():
  cells=re.split(r'\s{2,}',line.strip())
  if len(cells)!=10 or not re.match(r'^\d',cells[1]) or '±' not in cells[3]:continue
  name=cells[0];pka=float(cells[3].split('±')[0]);water=re.match(r'([0-9.]+)([a-z]?)',cells[7]);w=float(water[1]);foot=water[2]
  records.append({'id':str(len(records)+1),'name':name,'type':'base' if page==34 else 'acid','page':page,'table':3 if page==34 else 2,'mixed_pka':pka,'mixed_sd':float(cells[3].split('±')[1]),'aqueous_pka':w,'aqueous_footnote':foot,'aqueous_reference_estimated':foot==('c' if page==34 else 'd'),'mixed_minus_aqueous':round(pka-w,3),'threshold_cross_5':(w<5)!=(pka<5),'threshold_cross_6':(w<6)!=(pka<6),'evidence':'mixed value fitted from measured retention; aqueous value cited literature/estimate per footnote','independent_second_person_review':False})
(R/'fixtures/sm-monoprotic.json').write_text(json.dumps(records,indent=2));print(len(records))
