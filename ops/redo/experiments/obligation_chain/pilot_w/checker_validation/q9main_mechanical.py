"""pilot V 9B 主批被拒引用的機械統計（pilot V 事後註記 01）。從 obligation_chain/ 執行：python pilot_w/checker_validation/q9main_mechanical.py
只讀 pilot_v/runs/20261201/qwen9b_main/calls.jsonl.gz 與 pilot_v 的 cases／expected；分類沿用 replay_pilot_v.classify。"""
import json,gzip,sys,os
from collections import Counter,defaultdict
R=os.getcwd(); sys.path.insert(0,R+'/pilot_v'); sys.path.insert(0,R); sys.path.insert(0,R+'/pilot_w/checker_validation')
import arms, engine, deps
import replay_pilot_v as RP
C=json.load(open(R+'/pilot_v/cases.json')); E=json.load(open(R+'/pilot_v/expected.json'))['cases']
rows=[json.loads(l) for l in gzip.open(R+'/pilot_v/runs/20261201/qwen9b_main/calls.jsonl.gz','rt')]
seq=defaultdict(list)
for r in sorted(rows,key=lambda r:(r['started_at'],r.get('call_seq',0))): seq[(r['arm'],r['case_id'])].append(r['response_text'] if r['status']=='ok' else '')
lenient=[];allrej=[];ctx={}
orig=arms.engine.can_discharge_v2
def wrapped(ob,p,log):
    v2=orig(ob,p,log)
    if not v2:
        got=engine.cited_line(p,log) if engine.is_pointer(p) else None
        text=got[1] if got else None
        reason,detail=RP.classify(ob,p,log)
        rec={**ctx,'pred':ob['required_predicate'],'rule':ob.get('policy_rule_id'),'reason':reason,'detail':detail,'cited':text,'v1':engine.can_discharge(ob,p,log)}
        allrej.append(rec)
        if rec['v1']: lenient.append(rec)
    return v2
arms.engine.can_discharge_v2=wrapped
policy=engine.load_policy(); final={}
for arm in arms.ARMS:
    for case in C['cases']:
        q=list(seq[(arm,case['case_id'])])
        ctx.clear(); ctx.update(arm=arm,case=case['case_id'],variant=E[case['case_id']]['variant'])
        drv=arms.Driver(arm,C,lambda p,q=q: q.pop(0) if q else '')
        res=drv.run_case(case)
        obs=deps.result_obligations(policy,case['subject_and_version']); items=arms._items(policy,obs)
        final[(arm,case['case_id'])]=({r:engine.state_of_v2(o,res.log)['state'] for r,o in items.items()},res.status,res.value)
arms.engine.can_discharge_v2=orig
def hdr(x): return bool(x['cited']) and x['cited'].startswith('Times:')
out={}
for name,S in (('v1_accept_v2_reject',lenient),('all_v2_rejections_with_pointer',allrej)):
    out[name]={'n':len(S),
      'by_arm':dict(Counter(x['arm'] for x in S)),
      'by_arm_pred':{f"{a}|{p}":n for (a,p),n in sorted(Counter((x['arm'],x['rule']) for x in S).items())},
      'by_reason':dict(Counter(x['reason'] for x in S)),
      'format_item_citing_Times_header':sum(1 for x in S if x['rule']=='P-UNITS-FORMAT' and hdr(x)),
      'format_item_total':sum(1 for x in S if x['rule']=='P-UNITS-FORMAT'),
      'format_by_arm_header':{a:sum(1 for x in S if x['arm']==a and x['rule']=='P-UNITS-FORMAT' and hdr(x)) for a in arms.ARMS}}
v2tab={}
for arm in arms.ARMS:
    cnt=Counter(); rowsv2=[]
    for cid,k in sorted(E.items()):
        if k['variant']!='V2': continue
        st,status,val=final[(arm,cid)]
        stuck=sorted(r for r,s in st.items() if s!='discharged')
        rowsv2.append({'case':cid,'status':status,'value':val,'expected':k['expected_value'],'not_discharged':{r:st[r] for r in stuck}})
        for r in stuck: cnt[r]+=1
        if not stuck: cnt['(all discharged)']+=1
    v2tab[arm]={'cases_with_item_not_discharged':dict(cnt),'rows':rowsv2}
out['v2_final_item_states']=v2tab
json.dump(out,open(R+'/pilot_w/checker_validation/replay/q9main_mechanical.json','w'),ensure_ascii=False,indent=1)
for name in ('v1_accept_v2_reject','all_v2_rejections_with_pointer'):
    o=out[name]; print('==',name,'n',o['n'],'format header',o['format_item_citing_Times_header'],'/ format total',o['format_item_total']); print('  by_arm',o['by_arm']); print('  by_reason',o['by_reason']); print('  by_arm_pred',o['by_arm_pred']); print('  fmt header by arm',o['format_by_arm_header'])
for arm,v in v2tab.items(): print('V2',arm,v['cases_with_item_not_discharged'])
