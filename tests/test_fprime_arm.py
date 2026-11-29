from __future__ import annotations
import hashlib,pathlib,sys
REPO=pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0,str(REPO)); sys.path.insert(0,str(REPO/'ops/d2'))
import run_expT  # noqa:E402
import expT_feedback as FB  # noqa:E402

def sha(x:str)->str: return hashlib.sha256(x.encode()).hexdigest()

def test_existing_arm_templates_bit_identical():
 expected={
 'PROMPTS.write':'628bb8ad706bf52c5fca88a28ba6da21b2f33a5635ec59168a3431503cb1b1dc',
 'PROMPTS.write_idx':'98dd8ef9c12d563c1546b1cedb753634a9ef9a25ab8777b3f5b0925312bd2c00',
 'LOCAL_REPAIR_ITEM_TEMPLATE':'ae3d9ec26ecbdb16e9902a4c3c23154b559a0dba4169e3b12dc6a5358ff1b611',
 'LOCAL_REPAIR_SPEC_LINE_TEMPLATE':'d6d88eb7c406f36acab9ef89779d2a9beceb36d9e43d9c736db03f480e652afc',
 'LOCAL_REPAIR_SNIPPET_LINE_TEMPLATE':'1bae16b8de698b0c7f03a093ba6de2436d5d09ed6fee593e63ecf68524d01705',
 'LOCAL_REPAIR_NO_SNIPPET_LINE':'cccec9dbf1b8c89118fefaa5f1dd4bd4bd88e48c923ed7cfc2b674b2e5daaa72',
 'LOCAL_REPAIR_FOOTER':'4e25d5fbcf7f5df3fbe10e07925761705096b87c4eeb2bb41f00864581f6b376',
 'FIRST_ROUND_EVIDENCE_HEADER':'b3b09b7c2595712d981a0f9cfcbd36e2c22b9d38f90521677d1d0242f28f4783',
 'FIRST_ROUND_ITEM_TEMPLATE':'427b9a7ad1ea6ae3a59e417c1abea37fb5629d8f44b387fdbd19fe5b66faaf82'}
 got={'PROMPTS.write':sha(run_expT.PROMPTS['write']),'PROMPTS.write_idx':sha(run_expT.PROMPTS['write_idx'])}
 for k in expected:
  if not k.startswith('PROMPTS.'): got[k]=sha(getattr(FB,k))
 assert got==expected

def test_fp_registered_and_prompt_is_ks1_clean():
 assert 'FP' in FB.ALL_EXPT_ARMS
 txt='base write prompt\n\n'+FB.FPRIME_PROCESS_PROMPT
 assert FB.assert_ks1_clean(txt)==txt
 assert 'snippets.md' in txt and 'c0' not in txt

def test_fprime_plan_shape():
 import json
 d=json.loads((REPO/'ops/d2/plans/repair_pilot_fprime_desc_qwen9b.json').read_text())
 assert d['arms']==['FP'] and d['reps']==2 and d['runner_memory_max']=='4G'
 assert d['providers'][0]['sets']==['set_A01','set_A02','set_A03','set_A04']
 assert d['providers'][1]['sets']==['set_A05','set_A06','set_A07','set_A08']
 assert 'does not authorize launch' in d['purpose']
