"""Freeze six unselected CDDL 1.0/1.1 normalized candidates from selected premises."""
import hashlib
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
packet=json.loads((ROOT/'research/adaptive-engines/cddl-family-candidate-packet-20261211.json').read_text(encoding='utf-8'))
manifest=json.loads((ROOT/'research/adaptive-engines/cddl-family-fixed-source-manifest-20261211.json').read_text(encoding='utf-8'))['sources']
vocab_sha=hashlib.sha256((ROOT/'licensing/attributes/v1.json').read_bytes()).hexdigest()
assert vocab_sha=='974f95937be13e95249e06466c84da976aa9f65fb550cc75cc7576f1b043b9bc'
wanted={'liability_limit':'restriction','warranty_disclaimer':'condition','termination_for_breach':'condition'}
picked=[r for g in packet['groups'] for r in g['candidates'] if r['attribute'] in wanted]
assert len(picked)==6
method_path=ROOT/'sces/artifacts/attribute-mapping-v1/cddl-family-three-attributes-rule.json'
rules=[]
for r in picked:
 premise=r['selected_premise']
 p=ROOT/'sces/records/claim'/f"{premise['id']}--{premise['revision']}.json"
 raw=json.loads(p.read_text(encoding='utf-8'))
 assert raw['scope']==r['scope']
 edition=raw['scope']['edition']
 src=manifest['cddl10' if edition=='cddl-1-0' else 'cddl11']
 assert raw['scope']['revision']=='sha256:'+src['expected_sha256']
 rules.append({'edition':edition,'attribute':r['attribute'],'state':'conditional','premise':premise,
               'premise_sha256':hashlib.sha256(p.read_bytes()).hexdigest(),
               'activity':raw['scope']['activity'],'material':raw['scope']['material'],
               'source_sha256':src['expected_sha256'],
               'source_citations':[s['citation'] for s in r.get('source_inventory',[])],
               'mapping_limit':'Keep all parties, covered material, triggers, exclusions and applicable-law caveats in the selected premise. No claim about enforceability or a particular work.'})
method={'version':1,'status':'candidate-rule-pending-independent-review','vocabulary_version':'1.1.0','vocabulary_sha256':vocab_sha,
        'rules':sorted(rules,key=lambda x:(x['edition'],x['attribute'])),
        'limits':['The two CDDL editions remain separate.','Only an exact selected premise with the recorded scope is eligible.','The output conditional state does not imply another permission, obligation, or legal enforceability.']}
method_path.write_text(json.dumps(method,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
method_sha=hashlib.sha256(method_path.read_bytes()).hexdigest()
out=[]
for r in picked:
 raw_ref=r['selected_premise']
 raw_path=ROOT/'sces/records/claim'/f"{raw_ref['id']}--{raw_ref['revision']}.json"
 raw=json.loads(raw_path.read_text(encoding='utf-8'))
 scope={**raw['scope'],'licensing-attribute':r['attribute']}
 edition=scope['edition']
 attr=r['attribute']
 ident=f"{edition}-{attr.replace('_','-')}-normalized-attribute"
 condition=f"The exact {edition.upper()} edition governs the covered material and the activity falls within the cited section."
 conditions=[condition,*raw['conditions']]
 statement=f"{raw['statement']} For the shared {attr} question, this is a conditional finding limited to the exact selected premise scope and its stated exceptions."
 value={'schema':'software-commons/license-attribute-v1','state':'conditional',
        'applicability':{'activity':scope['activity'],'material':scope['material']},
        'conditions':conditions}
 claim={'kind':'claim','id':ident,'revision':1,'subject':raw['subject'],'category':'derived','modality':'descriptive','polarity':'affirmative',
        'predicate':wanted[attr],'scope':scope,'statement':statement,
        'value':json.dumps(value,separators=(',',':'),sort_keys=True),'conditions':conditions,
        'limitations':list(dict.fromkeys([*raw['limitations'],
              'This does not determine enforceability in any jurisdiction or whether a particular work is governed by this edition.',
              'No finding for another CDDL edition, activity, or material is implied.'])),
        'risks':['normative-semantics'],'corroboration_required':False,
        'derivation':'Version 1 of the shared CDDL family rule maps the exact selected term premise and separate publisher edition to a conditional shared-question state.',
        'method':{'path':str(method_path.relative_to(ROOT)).replace('\\','/'),'sha256':method_sha},
        'revalidation':{'due':'2027-05-25T00:00:00Z','triggers':['The selected premise or exact Oracle source changes.','The question vocabulary, mapping rule or consumer semantics changes.']}}
 cpath=ROOT/'sces/records/claim'/f'{ident}--1.json'
 cpath.write_text(json.dumps(claim,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
 premise_dep={'kind':'dependency','id':f'{ident}-premise','revision':1,'claim':{'kind':'claim','id':ident,'revision':1},'basis':raw_ref,'relation':'premise'}
 dpath=ROOT/'sces/records/dependency'/f"{premise_dep['id']}--1.json"
 dpath.write_text(json.dumps(premise_dep,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
 source_ref={'kind':'source','id':f'{edition}-oracle-governing-text','revision':1}
 context_dep={'kind':'dependency','id':f'{ident}-publisher','revision':1,'claim':{'kind':'claim','id':ident,'revision':1},'basis':source_ref,'relation':'context',
              'citation':{'locator':f"Exact Oracle {edition} publisher text supporting {raw_ref['id']} and its recorded scope; source SHA-256 {src['expected_sha256'] if False else manifest['cddl10' if edition=='cddl-1-0' else 'cddl11']['expected_sha256']}",'modality':'descriptive'}}
 spath=ROOT/'sces/records/dependency'/f"{context_dep['id']}--1.json"
 spath.write_text(json.dumps(context_dep,indent=2,ensure_ascii=False)+'\n',encoding='utf-8')
 out.append({'id':ident,'sha256':hashlib.sha256(cpath.read_bytes()).hexdigest(),'premise':raw_ref,'source':source_ref})
print(json.dumps({'method_sha256':method_sha,'claims':out},indent=2))
