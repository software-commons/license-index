"""Freeze six scoped CDDL follow-on normalized candidates from selected claims."""
import hashlib,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
def sha(x): return hashlib.sha256(x).hexdigest()
def put(path,obj):
    path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(obj,ensure_ascii=False,indent=2)+"\n").encode()
    if path.exists(): assert path.read_bytes()==data,path
    else: path.write_bytes(data)
    return sha(data)
packet=json.loads((ROOT/"research/adaptive-engines/cddl-family-candidate-packet-20261211.json").read_bytes())
manifest=json.loads((ROOT/"research/adaptive-engines/cddl-family-fixed-source-manifest-20261211.json").read_bytes())["sources"]
vocab_sha=sha((ROOT/"licensing/attributes/v1.json").read_bytes())
assert vocab_sha=="974f95937be13e95249e06466c84da976aa9f65fb550cc75cc7576f1b043b9bc"
wanted={"redistribute_binary":"permission","preserve_copyright_notice":"notice-obligation","patent_grant":"patent-grant"}
picked=[r for g in packet["groups"] for r in g["candidates"]
        if r["attribute"] in wanted and (r["attribute"]!="patent_grant" or "contributor-patent" in r["selected_premise"]["id"])]
assert len(picked)==6
rules=[]
for r in picked:
    premise=r["selected_premise"]
    path=ROOT/"sces/records/claim"/f"{premise['id']}--{premise['revision']}.json"
    raw=json.loads(path.read_bytes())
    assert raw["scope"]==r["scope"]
    edition=raw["scope"]["edition"]
    source=manifest["cddl10" if edition=="cddl-1-0" else "cddl11"]
    assert raw["scope"]["revision"]=="sha256:"+source["expected_sha256"]
    rules.append({"edition":edition,"attribute":r["attribute"],"state":"conditional",
                  "premise":premise,"premise_sha256":sha(path.read_bytes()),
                  "activity":raw["scope"]["activity"],"material":raw["scope"]["material"],
                  "source_sha256":source["expected_sha256"],
                  "source_citations":[s["citation"] for s in r["source_inventory"]],
                  "mapping_limit":"The conditional answer remains limited to the selected premise's parties, covered material, triggers, exclusions, and activity; no broader permission or duty is inferred."})
method={"version":1,"status":"candidate-rule-pending-independent-review",
        "vocabulary_version":"1.1.0","vocabulary_sha256":vocab_sha,
        "rules":sorted(rules,key=lambda x:(x["edition"],x["attribute"])),
        "limits":["CDDL editions remain separate.","Only exact selected premises and publisher source pins are eligible.",
                  "The contributor patent grant does not substitute for the distinct Initial Developer patent grant.",
                  "The existing copyright notice premise concerns covered modifications and notices, not all copies.",
                  "The executable premise concerns executable form under different terms, not an unrestricted binary grant.",
                  "The separate mark_changes pairing is withheld because contributor identification does not necessarily identify changes."]}
method_path=ROOT/"sces/artifacts/attribute-mapping-v1/cddl-family-followon-three-attributes-rule.json"
method_sha=put(method_path,method)
out=[]
for r in picked:
    premise=r["selected_premise"]
    raw_path=ROOT/"sces/records/claim"/f"{premise['id']}--{premise['revision']}.json"
    raw=json.loads(raw_path.read_bytes())
    scope={**raw["scope"],"licensing-attribute":r["attribute"]}
    edition=scope["edition"]
    attr=r["attribute"]
    ident=f"{edition}-{attr.replace('_','-')}-normalized-attribute"
    source=manifest["cddl10" if edition=="cddl-1-0" else "cddl11"]
    conditions=list(dict.fromkeys([f"The exact {edition.upper()} edition governs the covered material and the activity falls within the cited section.",*raw["conditions"]]))
    value={"schema":"software-commons/license-attribute-v1","state":"conditional",
           "applicability":{"activity":scope["activity"],"material":scope["material"]},
           "conditions":conditions}
    claim={"kind":"claim","id":ident,"revision":1,"subject":raw["subject"],
           "category":"derived","modality":"descriptive","polarity":"affirmative",
           "predicate":wanted[attr],"scope":scope,
           "statement":raw["statement"]+f" For the shared {attr} question, this conditional finding is limited to that exact activity, scope, and its exceptions.",
           "value":json.dumps(value,sort_keys=True,separators=(",",":")),
           "conditions":conditions,
           "limitations":list(dict.fromkeys([*raw["limitations"],
               "This does not determine whether a particular work is governed by this edition or whether any provision is enforceable.",
               "No finding for another CDDL edition, activity, or material is implied."])),
           "risks":["normative-semantics"],"corroboration_required":False,
           "derivation":"Version 1 of the shared CDDL follow-on rule maps one exact selected term premise and the separate publisher edition to a conditional shared-question state.",
           "method":{"path":str(method_path.relative_to(ROOT)).replace("\\","/"),"sha256":method_sha},
           "revalidation":{"due":"2027-05-25T00:00:00Z",
                           "triggers":["The selected premise or exact Oracle source changes.","The question vocabulary, mapping rule or consumer semantics changes."]}}
    cpath=ROOT/"sces/records/claim"/f"{ident}--1.json"
    claim_sha=put(cpath,claim)
    source_ref={"kind":"source","id":f"{edition}-oracle-governing-text","revision":1}
    claim_ref={"kind":"claim","id":ident,"revision":1}
    dep1={"kind":"dependency","id":f"{ident}-premise","revision":1,
          "claim":claim_ref,"basis":premise,"relation":"premise"}
    dep2={"kind":"dependency","id":f"{ident}-publisher","revision":1,
          "claim":claim_ref,"basis":source_ref,"relation":"context",
          "citation":{"locator":f"Exact Oracle {edition} publisher text supporting {premise['id']} and its recorded scope; source SHA-256 {source['expected_sha256']}",
                      "modality":"descriptive"}}
    put(ROOT/"sces/records/dependency"/f"{ident}-premise--1.json",dep1)
    put(ROOT/"sces/records/dependency"/f"{ident}-publisher--1.json",dep2)
    out.append({"id":ident,"sha256":claim_sha,"premise":premise,"source":source_ref})
print(json.dumps({"method_sha256":method_sha,"claims":out},indent=2))
