"""Make docs/index.html: the same page with saved results, so it runs anywhere without a server.

    python build_demo.py
"""
import json
from pathlib import Path
import cv2
from app import read_schedule_image
from reader.rules import LIMITS, MINUTES, SPEC

HERE = Path(__file__).parent; page = (HERE / "static/index.html").read_text(); (HERE / "docs").mkdir(exist_ok=True)
for img in sorted((HERE / "samples").glob("*.jpg")):
    (HERE / "docs" / f"{img.stem}.json").write_text(json.dumps(read_schedule_image(cv2.imread(str(img)))))

RULES = """const SPEC=%s,MIN=%s,LIM=%s;
function oddRefs(refs){const shape=refs.map(r=>r?[r.replace(/[^A-Z]/g,''),r.replace(/\\D/g,'').length]:null),odd=new Set();
 for(const L of new Set(shape.filter(Boolean).map(s=>s[0]))){const mine=[...shape.keys()].filter(i=>shape[i]&&shape[i][0]==L);let n=mine.map(i=>shape[i][1]);
  if(mine.some(i=>/^\\D+0\\d$/.test(refs[i]))){mine.filter(i=>/^\\D+\\d$/.test(refs[i])).forEach(i=>odd.add(i));n=n.filter(x=>x>1)}
  const usual=[...new Set(n)].sort((a,b)=>n.filter(x=>x==b).length-n.filter(x=>x==a).length)[0];
  if(n.length>=4&&n.filter(x=>x==usual).length>=.6*n.length)mine.filter(i=>shape[i][1]!=usual).forEach(i=>odd.add(i))}return odd}
function check(rows){const out=[],add=(row,field,rule,message)=>out.push({row,field,rule,message}),odd=oddRefs(rows.map(r=>r.ref)),seen={};
 rows.forEach((r,i)=>{if(r.ref){if(r.ref in seen)add(i,'ref','duplicate',`${r.ref} also appears on row ${seen[r.ref]+1}`);else seen[r.ref]=i;if(odd.has(i))add(i,'ref','odd_ref',`${r.ref} does not match the pattern of the other references`)}
  const need=SPEC[(r.location||'').toLowerCase()],has=r.rating;if(need&&has in MIN){if(MIN[has]<MIN[need])add(i,'rating','below_spec',`${has} given, but the specification asks for ${need} at ${r.location}`);else if(need.endsWith('S')&&!has.endsWith('S'))add(i,'rating','below_spec',`${need} includes smoke control; ${has} does not state it`)}
  for(const f in LIM)if(/^\\d+(\\.\\d)?$/.test(r[f]||'')&&(+r[f]<LIM[f][0]||+r[f]>LIM[f][1]))add(i,f,'size',`${r[f]} mm is outside the usual ${LIM[f][0]} to ${LIM[f][1]} mm`)});return out}
""" % (json.dumps(SPEC), json.dumps(MINUTES), json.dumps(LIMITS))
start, end = page.index("const send="), page.index("async function go(")
page = page[:start] + RULES + """const api={sample:async n=>(await fetch(n.replace('.jpg','.json'))).json(),check:async rows=>({rows,problems:check(rows)})};
""" + page[end:]
page = page.replace('<label class="pick main">Choose a photo<input type="file" id="file" accept="image/*"></label>', "")
page = page.replace("$('file').onchange=", "if(0)$('file').onchange=").replace("Reading every cell. This takes a few seconds.", "Loading.")
page = page.replace('<div id="msg"', '<p class="mut">These are saved results from four samples. To read your own schedule, <a href="https://github.com/asnamuzafar/door-schedule-reader">run it on your computer</a>.</p>\n<div id="msg"')
(HERE / "docs/index.html").write_text(page)
