"""Handle Vivado's escaped identifier \\(null)[0].a without dropping the pin or changing the simulator input."""
import re
from fast304 import *
from annotations import graph
old=graph.PORT
graph.PORT=re.compile(r'\.([^(\s]+)\s*\(((?:[^()]|\(null\))*)\)')
def checked_ref(out,info):
    reference(out,info)
    model=Path(info['model_dir'])/'post_time.v'
    raw=model.read_text()
    new_matches=[v for k,v in graph.PORT.findall(raw) if '(null)' in v]
    assert new_matches and all('\\(null)' in s for s in new_matches)
    assert [z for z in graph.PORT.findall(raw) if '(null)' not in z[1]]==old.findall(raw)
    (out/'parsed_extra.json').write_text(json.dumps(new_matches,indent=1))
    (out/'reader.sha256').write_text(xrun.digest(Path(__file__))+'  '+str(Path(__file__).resolve())+'\n')
if __name__=='__main__':
    g.read_config=config;g.reference=checked_ref;g.timed=timed;g.expected_bus=split_bus
    print(datetime.datetime.now(),sys.argv,flush=True)
    try:g.main()
    finally:print(datetime.datetime.now(),flush=True)
