"""Identity, context and evidence limits for supplied graphic annotations only."""
from quality import need,save,check
import unicodedata
def norm(v):return ' '.join(unicodedata.normalize('NFKC',v).casefold().split())

def inspect_plan(ir,out):
    if ir['mode']!='mechanism':return []
    entities={e['id']:e for e in ir['entities']}
    instances={i['id']:i for i in ir['instances']}
    aliases={};labels={};authorities={};ev={e['id']:e for e in ir['evidence']}
    for k,e in entities.items():
        for name in [e['label']]+(e.get('aliases') or []):
            aliases.setdefault(norm(name),set()).add(k)
        if e.get('authority_id'):
            key=(e.get('species'),e['kind'],e['authority_id'])
            need(key not in authorities,'duplicate authority identity, use separate instances')
            authorities[key]=k
    for i in instances.values():
        e=entities[i['entity_id']]
        name=norm(i.get('label') or e['label'])
        labels.setdefault((name,i.get('compartment_id')),set()).add(e['id'])
    conflicts=[dict(label=k[0],compartment=k[1],entities=sorted(v)) for k,v in labels.items() if len(v)>1]
    collisions={k:sorted(v) for k,v in aliases.items() if len(v)>1}
    save(out/'identity.json',dict(shared_aliases=collisions,ambiguous_display=conflicts,instance_to_entity={k:i['entity_id'] for k,i in instances.items()}))
    need(not conflicts,'ambiguous display identity: use distinct instance labels '+str(conflicts))
    pairs={};records=[]
    def canonical(k):
        i=instances[k]
        return (i['entity_id'],i.get('compartment_id'),i.get('localization','inside'))
    for r in ir.get('relations',[]):
        a,b=r['source'],r['target']
        if r['direction']=='target_to_source':a,b=b,a
        context=r.get('condition') or ''
        refs=[ev[k] for k in r['evidence_ids']]
        declared=[v.get('support_level') for v in refs if v.get('support_level')]
        if declared:
            levels={'unknown':0,'hypothesized':1,'inferred':1,'reported':2,'observed':3}
            need(all(k in levels for k in declared),'unknown evidence status')
            need(levels[r['evidence_status']]<=min(map(levels.get,declared)),'evidence status promoted '+r['id'])
        key=(canonical(a),canonical(b),norm(context))
        if r['kind'] in ('activate','inhibit'):
            pairs.setdefault(key,[]).append(r)
        records.append(dict(id=r['id'],from_instance=a,to_instance=b,kind=r['kind'],condition=context,support=declared,status=r['evidence_status'],source_refs=r['evidence_ids'],note=r.get('conflict_note')))
    matrix={}
    for row in records:
        key=(row['from_instance'],row['to_instance'])
        bucket=matrix.setdefault(key,[])
        bucket.append(row)
    save(out/'condition_matrix.json',[dict(source=a,target=b,contexts=rows) for (a,b),rows in matrix.items()])
    for rows in matrix.values():
        if len({norm(r['condition']) for r in rows})<2:continue
        for row in rows:
            # Exact duplicate citations can be deliberate. Check a narrower anchor only when supplied.
            rel=next(e for e in ir['relations'] if e['id']==row['id'])
            anchor=rel.get('condition_anchor')
            if anchor:
                need(any(norm(anchor) in norm(ev[k]['quote']) for k in row['source_refs']) and norm(row['condition']) in norm(anchor),'condition is assigned to a different statement '+row['id'])
    save(out/'context.json',records)
    for group in pairs.values():
        if len({r['kind'] for r in group})>1:
            for r in group:
                need(str(r.get('conflict_note') or '').strip() and str(r.get('qualifier') or '').strip(),
                    'opposing signs in same context require explicit qualification on each edge '+r['id'])
    return [check('identity and evidence consistency',True)]

def inspect_svg(ir,nodes,out):
    from pathwaylib.grammar import qualifier_label
    if ir['mode']!='mechanism':return []
    from pathwaylib.lanes import overlap_check
    overlaps=list(overlap_check(nodes,ir.get('relations',[])))
    checks=[check('parallel edges visually distinguishable',not overlaps,overlaps)]
    for r in ir.get('relations',[]):
        node=nodes[r['id']]
        label=nodes.get(r['id']+'-qualifier')
        text=''.join(label.itertext()) if label is not None else ''
        wanted=[r.get('condition'),r.get('qualifier')]
        mixed={'reported','observed'}.issubset({edge['evidence_status'] for edge in ir['relations']})
        if mixed or r['evidence_status'] in ('hypothesized','inferred','unknown'):wanted.append(qualifier_label(ir,r['evidence_status']))
        checks.append(check('condition attribute '+r['id'],node.get('data-condition','')==(r.get('condition') or '')))
        checks.append(check('visible context and status '+r['id'],node.get('data-evidence-status')==r['evidence_status'] and all(t in text for t in wanted if t),text))
    return checks
