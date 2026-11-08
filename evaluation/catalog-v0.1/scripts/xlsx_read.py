from zipfile import ZipFile
from xml.etree import ElementTree as E
import re
NS={'s':'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
def rows(path,sheet=1):
 with ZipFile(path) as z:
  ss=[]
  if 'xl/sharedStrings.xml' in z.namelist(): ss=[''.join(e.itertext()) for e in E.fromstring(z.read('xl/sharedStrings.xml')).findall('s:si',NS)]
  out=[]
  for r in E.fromstring(z.read(f'xl/worksheets/sheet{sheet}.xml')).findall('.//s:row',NS):
   vals={}
   for c in r.findall('s:c',NS):
    col=0
    for ch in re.match('[A-Z]+',c.attrib['r'])[0]: col=col*26+ord(ch)-64
    v=c.find('s:v',NS); value=v.text if v is not None else ''
    if c.attrib.get('t')=='s': value=ss[int(value)]
    elif c.attrib.get('t')=='inlineStr': value=''.join(c.find('s:is',NS).itertext())
    vals[col-1]=value
   out.append([vals.get(i,'') for i in range(max(vals,default=-1)+1)])
  return out
if __name__=='__main__':
 import sys
 for r in rows(sys.argv[1])[:6]:print(r)
