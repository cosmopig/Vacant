#!/usr/bin/env python3
"""Pilot-only run2c sample-size estimate; descriptive, no inferential claim."""
from __future__ import annotations
import argparse, json, math, os, pathlib, sys
from datetime import datetime, timezone
REPO=pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0,str(REPO))
from ops.redo.analysis.c0_fetch_tokens import load_claims, report_full_correct, RUN2C_MATERIALS  # noqa:E402
HOST_ROOTS={'1003':'repairpilot2c_q9_1003','1004':'repairpilot2c_q9_1004'}

def mean(xs): return sum(xs)/len(xs) if xs else None
def sd(xs):
 m=mean(xs); return math.sqrt(sum((x-m)**2 for x in xs)/(len(xs)-1)) if len(xs)>1 else 0.0

def compute(private_root:pathlib.Path):
 claims_by_set=load_claims(private_root/RUN2C_MATERIALS)
 byset={}
 for host,dirname in sorted(HOST_ROOTS.items()):
  for rep_dir in sorted((private_root/dirname/'cells').glob('set_*/r*')):
   sid=rep_dir.parent.name; row=byset.setdefault(sid,{'host':host,'arms':{a:{'full_correct':0,'cells':0} for a in ['L','S','R']}})
   for arm,dirname2 in [('L','L'),('S','TB'),('R','R')]:
    fc=report_full_correct(rep_dir/dirname2/'report.md',claims_by_set[sid])
    row['arms'][arm]['full_correct']+=int(fc['full_correct']); row['arms'][arm]['cells']+=1
 rows=[]
 for sid,row in sorted(byset.items()):
  L=row['arms']['L']['full_correct']; S=row['arms']['S']['full_correct']; R=row['arms']['R']['full_correct']
  rows.append({'set':sid,'host':row['host'],'L_minus_S':L-S,'L_minus_R':L-R,'full_correct_counts':{a:row['arms'][a]['full_correct'] for a in ['L','S','R']},'reps_per_set':row['arms']['L']['cells']})
 def stat(key):
  xs=[r[key] for r in rows]; s=sd(xs); m=mean(xs)
  return {'differences_by_set':xs,'mean_difference':m,'sample_sd':s,'n_sets':len(xs),
          'halfwidth_at_60_sets':1.96*s/math.sqrt(60),
          'required_sets_halfwidth_le_0_10':math.ceil((1.96*s/0.10)**2) if s else 0,
          'required_sets_halfwidth_le_0_15':math.ceil((1.96*s/0.15)**2) if s else 0}
 return {'schema':'vacant.redo.run2c_sample_size/1','generated_utc':datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z'),
  'pilot_only':True,'unit':'set (two initial drafts r1/r2 pooled as full-correct counts per arm)','descriptive_only':True,
  'limitations':['8 sets only','the two hosts used disjoint sets','engine/runtime conditions differed during run2c','normal approximation using pilot variance; no inferential claim'],
  'formula':'For each set d = full_correct_count(L over r1,r2) - full_correct_count(comparator over r1,r2). s = sample SD of the 8 set differences. Projected half-width at n sets = 1.96*s/sqrt(n); required n = ceil((1.96*s/target_halfwidth)^2).',
  'rows':rows,'L_minus_S':stat('L_minus_S'),'L_minus_R':stat('L_minus_R')}

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--private-root',default=os.environ.get('D2_PRIVATE')); ap.add_argument('--out',default=str(REPO/'ops/redo/audit/repair_pilot_run2c_20261129/sample_size.json'))
 a=ap.parse_args(); out=compute(pathlib.Path(a.private_root).expanduser()); p=pathlib.Path(a.out); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(out,ensure_ascii=False,indent=1,sort_keys=True)+'\n')
 print(json.dumps({'L_minus_S':out['L_minus_S'],'L_minus_R':out['L_minus_R']},ensure_ascii=False,indent=1,sort_keys=True))
if __name__=='__main__': main()
