import json,collections,glob
for f in sorted(glob.glob("map/*.json")):
 items=json.load(open(f))['modules']
 m=next(x for x in items.values() if int(x.get('attributes',{}).get('top','0'),2))
 c=collections.Counter(i['type'] for i in m['cells'].values())
 print(f, "LUT",sum(v for k,v in c.items() if k.startswith('LUT')),"FF",sum(v for k,v in c.items() if k.startswith('FD')),dict(c))
