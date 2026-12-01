import re
from html.parser import HTMLParser

class _P(HTMLParser):
    def __init__(self):
        super().__init__(); self.rows=[]; self.row=None; self.cell=None; self.skip=0
    def handle_starttag(self, tag, attrs):
        if tag=='tr': self.row=[]
        elif tag in ('td','th') and self.row is not None: self.cell=[]
        elif tag in ('sup','style','script'): self.skip+=1
    def handle_endtag(self, tag):
        if tag in ('sup','style','script') and self.skip: self.skip-=1
        elif tag in ('td','th') and self.cell is not None and self.row is not None:
            self.row.append(' '.join(''.join(self.cell).split())); self.cell=None
        elif tag=='tr' and self.row is not None:
            self.rows.append(self.row); self.row=None
    def handle_data(self, d):
        if self.cell is not None and not self.skip: self.cell.append(d)

def _norm(s):
    return ' '.join(s.replace('—','–').replace('-','–').split())

def extract_rows(page_html, row_labels):
    out={l:'找不到' for l in row_labels}
    try:
        p=_P(); p.feed(page_html)
        built={}
        for r in p.rows:
            if len(r)!=4: continue
            per,team,apps,gl=r
            if not re.match(r'^\d{4}',per) or not re.fullmatch(r'\d+',apps) or not re.fullmatch(r'\(\d+\)',gl): continue
            t=team.strip(); loan=False
            if t.startswith('→'): loan=True; t=t.lstrip('→').strip()
            if re.search(r'\(\s*loan\s*\)',t,re.I): loan=True; t=re.sub(r'\s*\(\s*loan\s*\)','',t,flags=re.I).strip()
            if loan: t=t+' (loan)'
            base=_norm(f"{per} {t} apps (goals)")
            n=built.get(base,[]); n.append(f"{int(apps)} ({int(gl[1:-1])})"); built[base]=n
        for l in row_labels:
            m=re.match(r'^(.*apps \(goals\))(?: \((\d+)\))?$',l)
            if not m: continue
            base=_norm(m.group(1)); idx=int(m.group(2) or 1)-1
            vals=built.get(base) or []
            if len(vals)>idx: out[l]=vals[idx]
    except Exception:
        pass
    return out
