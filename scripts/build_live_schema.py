"""Build a new empty business namespace; never edit historical migrations."""
from pathlib import Path
import hashlib
ROOT=Path(__file__).resolve().parents[1]
VERSION='20261019173000'
TARGET=ROOT/'cloudbase/migrations'/f'{VERSION}_live_isolation.sql'

def build():
 sources=sorted(p for p in (ROOT/'cloudbase/migrations').glob('*.sql') if '20261015172000'<=p.name[:14]<='20261019040000')
 assert len(sources)==12
 output=['-- Independent empty live business tables within the existing paid environment.\n-- Historical fitness_* and unrelated billiards objects are not modified.\n']
 for source in sources:
  output.append('-- Source: '+source.name+' sha256='+hashlib.sha256(source.read_bytes()).hexdigest()+'\n')
  output.append(source.read_text().replace('fitness_','moveclub_live_')+'\n')
 output.append("-- Remove only the migration seed in the NEW, empty namespace.\nDELETE FROM public.moveclub_live_circles WHERE id='legacy-friends' AND NOT EXISTS(SELECT 1 FROM public.moveclub_live_users);\n")
 return '\n'.join(output)
if __name__=='__main__':
 content=build()
 if TARGET.exists() and TARGET.read_text()!=content:raise SystemExit('Generated migration differs; add a new migration instead of overwriting.')
 TARGET.write_text(content)
 print('Prepared empty live namespace migration:',TARGET.name)
