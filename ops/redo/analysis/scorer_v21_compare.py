#!/usr/bin/env python3
"""Side-by-side run2c scorer v2/v2.1 descriptive comparison (no values in output)."""
from __future__ import annotations
import argparse,json,os,pathlib,sys
from datetime import datetime,timezone
REPO=pathlib.Path(__file__).resolve().parents[3]
sys.path.insert(0,str(REPO)); sys.path.insert(0,str(REPO/'ops/d2'))
import expT_feedback as FB  # noqa:E402
from ops.redo.repair_materials.scorer_v2 import compare_answer_v2  # noqa:E402
from ops.redo.analysis.c0_fetch_tokens import load_claims,RUN2C_MATERIALS,HOST_ROOTS  # noqa:E402
ARMS={'c0':'c0','A':'A','S':'TB','L':'L','R':'R','F':'F'}

def cls(answer,cand,version):
 if cand is None or not str(cand).strip(): return 'B'
 ans=answer.get('answer') or {}
 v=compare_answer_v2({'kind':ans.get('kind'),'components':ans.get('components') or {}},str(cand),scorer_version=version)['verdict']
 if v=='correct': return 'C'
 if v in {'wrong','wrong_incomplete'}: return 'W'
 return 'P'

def line_data(rep_dir,claims,version):
 out={}
 for arm,dn in ARMS.items():
  parsed=FB.parse_report_lines((rep_dir/dn/'report.md').read_text(errors='replace'),claims)
  out[arm]={}
  for c in claims:
   cid=str(c['id']); out[arm][cid]={'class':cls(c,parsed[cid].get('value'),version),'value':parsed[cid].get('value')}
 return out

def empty_transition():
 return {x:0 for x in ['B_to_C','W_to_C','C_to_W_or_D','B_to_W','W_to_W_changed','W_to_W_same','C_to_C','B_to_B','other']}

def compute(private_root:pathlib.Path):
 claims_by_set=load_claims(private_root/RUN2C_MATERIALS)
 result={}
 for version in ['v2','v2.1']:
  full={a:0 for a in ARMS}; wrong_lines=0; flagged_wrong=0; flagged_lines=0
  trans={'L':empty_transition(),'R':empty_transition()}
  cells=[]; excluded=[]
  for host,dirname in sorted(HOST_ROOTS.items()):
   for rd in sorted((private_root/dirname/'cells').glob('set_*/r*')):
    sid=rd.parent.name; claims=claims_by_set[sid]; data=line_data(rd,claims,version)
    allblank=all(data['c0'][str(c['id'])]['class']=='B' for c in claims)
    if allblank:
     excluded.append({'cell':sid+'/'+rd.name,'reason':'c0_all_blank'}); continue
    flags=json.loads((rd/'c0/flags.json').read_text()) if (rd/'c0/flags.json').is_file() else {}
    fbc=flags.get('flags_by_claim') or {}
    cell={'cell':sid+'/'+rd.name,'host':host,'full_correct':{},'wrong_lines':0,'flagged_wrong':0,'transitions':{}}
    for arm in ARMS:
     ok=all(data[arm][str(c['id'])]['class']=='C' for c in claims)
     full[arm]+=int(ok); cell['full_correct'][arm]=ok
    for arm in ['L','R']:
     tr=empty_transition()
     for c in claims:
      cid=str(c['id']); a=data['c0'][cid]['class']; b=data[arm][cid]['class']
      key='other'
      if a=='B' and b=='C': key='B_to_C'
      elif a=='W' and b=='C': key='W_to_C'
      elif a=='C' and b!='C': key='C_to_W_or_D'
      elif a=='B' and b in {'W','P'}: key='B_to_W'
      elif a=='W' and b=='W': key='W_to_W_changed' if data['c0'][cid]['value']!=data[arm][cid]['value'] else 'W_to_W_same'
      elif a=='C' and b=='C': key='C_to_C'
      elif a=='B' and b=='B': key='B_to_B'
      tr[key]+=1; trans[arm][key]+=1
     cell['transitions'][arm]=tr
    for c in claims:
     cid=str(c['id']); initial=data['c0'][cid]['class']; flagged=bool((fbc.get(cid) or {}).get('flagged'))
     flagged_lines+=int(flagged)
     if initial=='W':
      wrong_lines+=1; cell['wrong_lines']+=1
      if flagged: flagged_wrong+=1; cell['flagged_wrong']+=1
    cells.append(cell)
  result[version]={'included_cells':len(cells),'excluded_cells':excluded,'full_correct_by_arm':{a:{'num':full[a],'den':len(cells)} for a in ARMS},
   'wrong_lines':wrong_lines,'judge_flagged_lines':flagged_lines,'judge_flagged_wrong_lines':flagged_wrong,
   'judge_wrong_recall':None if not wrong_lines else round(flagged_wrong/wrong_lines,4),'repair_transition_counts':trans,'cells':cells}
 return {'schema':'vacant.redo.scorer_v21_compare/1','generated_utc':datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace('+00:00','Z'),
  'descriptive_only':True,'inclusion_rule':'exclude a cell only when its shared c0 initial draft is all blank; this yields the /15 denominator requested by the task',
  'wrong_line_definition':'wrong + wrong_incomplete; parse_error and blank are reported separately through transitions, not in the main wrong-line denominator','versions':result,
  'delta_v21_minus_v2':{a:result['v2.1']['full_correct_by_arm'][a]['num']-result['v2']['full_correct_by_arm'][a]['num'] for a in ARMS}}

def main():
 ap=argparse.ArgumentParser(); ap.add_argument('--private-root',default=os.environ.get('D2_PRIVATE')); ap.add_argument('--out',default=str(REPO/'ops/redo/audit/repair_pilot_run2c_20261129/scorer_v21_compare.json'))
 a=ap.parse_args(); out=compute(pathlib.Path(a.private_root).expanduser()); p=pathlib.Path(a.out); p.parent.mkdir(parents=True,exist_ok=True); p.write_text(json.dumps(out,ensure_ascii=False,indent=1,sort_keys=True)+'\n')
 print(json.dumps({v:{'full':out['versions'][v]['full_correct_by_arm'],'wrong':out['versions'][v]['wrong_lines'],'flaghit':out['versions'][v]['judge_flagged_wrong_lines']} for v in ['v2','v2.1']},ensure_ascii=False,indent=1,sort_keys=True))
if __name__=='__main__': main()
