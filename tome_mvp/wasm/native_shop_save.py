"""Edit the hot save's shop and inventory references without loading the engine."""

import base64
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import re

from .native_partition_store import validate_manifest


FIELD = re.compile(r'^d\[(\d+|"(?:[^"\\]|\\.)*")\]=(.*)$',re.DOTALL)
REF = re.compile(r"load(?:Object|Table)\('([er]:[1-9]\d*)'\)")


def wire(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'))


def view_digest(view):
    def canonical(value):
        if isinstance(value,dict):
            keys = sorted(value, key=lambda key:key.encode('utf-16-be'))
            return '{'+','.join(wire(key)+':'+canonical(value[key]) for key in keys)+'}'
        if isinstance(value,list):
            return '['+','.join(map(canonical,value))+']'
        if isinstance(value,float):
            number = Decimal(str(value)).normalize()
            if not number:
                return '0'
            if -6 <= number.adjusted() < 21:
                return format(number,'f')
            return format(number,'e')
        return wire(value)
    return hashlib.sha256(canonical(view).encode()).hexdigest()


def checkout_receipt(change, request):
    snapshot = dict(request['snapshot'])
    for key in ('offers','bag'):
        items = []
        for item in snapshot[key]:
            item_id = change['rekey'].get(item['id'],item['id'])
            updated = {name:value for name,value in item.items() if name not in ('stack_id','stack_index')}
            updated['id'] = item_id
            if key=='bag' and item_id in change['stacks']:
                updated['stack_id'],updated['stack_index'] = change['stacks'][item_id]
            items.append(updated)
        snapshot[key] = items
    return {**snapshot,'operation':'shop_checkout','action_id':request['action_id'],
            'adopted':change['adopted'],'delta_cents':request['delta_cents']}


class HotSave:
    def __init__(self, manifest, blob):
        self.manifest = deepcopy(manifest)
        hot = self.manifest['hot_root']
        if hot['strong_refs'] or hashlib.sha256(blob).hexdigest() != hot['blob_digest']:
            raise ValueError('商店需要独立、完整的热存档。')
        self.body = json.loads(blob)
        if (self.body['format'],self.body['owner'],self.body['root_ref']) != (
                'tome-native-partition-v1','hot',hot['root_ref']):
            raise ValueError('热存档格式不受支持。')
        self.edited = {}

    def fields(self, ref):
        if ref not in self.edited:
            if (ref in self.body['anchors'] or ref in self.body['modes'] or
                    ref in self.body['orders'] or self.manifest['objects'][ref]['owner'] != 'hot'):
                raise ValueError('商店不能改写该类型的原生对象。')
            code = base64.b64decode(self.body['fragments'][ref], validate=True).decode()
            prefix = f"d={{}}\nsetLoaded('{ref}', d)\n"
            if not code.startswith(prefix) or not code.endswith('\n\nreturn d'):
                raise ValueError('原生对象格式已变化。')
            row = {}
            statement = ''
            for line in code[len(prefix):-len('\n\nreturn d')].split('\n'):
                if not line and not statement:
                    continue
                statement += line
                if (len(line)-len(line.rstrip('\\')))%2:
                    statement += '\n'
                    continue
                match = FIELD.fullmatch(statement)
                statement = ''
                if not match:
                    raise ValueError('原生对象字段格式不受支持。')
                key = json.loads(match[1])
                if key in row:
                    raise ValueError('原生对象字段重复。')
                row[key] = match[2]
            if statement:
                raise ValueError('原生对象字段未结束。')
            self.edited[ref] = row
        return self.edited[ref]

    def child(self, row, key):
        match = REF.fullmatch(row[key])
        if not match:
            raise ValueError('原生引用无效。')
        return self.fields(match[1])

    def new_table(self, fields):
        ref = 'r:'+str(self.manifest['next_ref'])
        self.manifest['next_ref'] += 1
        self.manifest['objects'][ref] = {'kind':'table','owner':'hot'}
        self.edited[ref] = fields
        return f"loadTable('{ref}')"

    def export(self):
        for ref,fields in self.edited.items():
            lines = [f"d={{}}\nsetLoaded('{ref}', d)"]
            lines.extend(f'd[{wire(key)}]={expression}' for key,expression in fields.items())
            code = '\n'.join((*lines,'','return d'))
            self.body['fragments'][ref] = base64.b64encode(code.encode()).decode()
        blob = wire(self.body).encode()
        digest = hashlib.sha256(blob).hexdigest()
        self.manifest['hot_root']['blob_digest'] = digest
        validate_manifest(self.manifest)
        return self.manifest,{digest:base64.b64encode(blob).decode()}


def _inventory(table):
    positions = sorted(key for key in table if type(key) is int)
    if positions != list(range(1,len(positions)+1)):
        raise ValueError('原生背包位置不连续。')
    return [table.pop(key) for key in positions]


def apply_shop_save(manifest, blob, native, view, scope, checkout):
    """Move existing objects and update the detached camp view and ledger receipt."""
    hot = HotSave(manifest,blob)
    root = hot.fields(hot.body['root_ref'])
    state = hot.child(hot.child(root,'application'),'state')
    world,campaign,location,year = (scope[key] for key in ('world','campaign','location','year'))
    if (state['_dm_area_outside'],state['_dm_items_world'],state['_dm_items_campaign']) != (
            'true',wire(world),wire(campaign)):
        raise ValueError('商店只能更新当前战役的营地存档。')
    shop = hot.child(hot.child(state,'_dm_shops'),location)
    if shop['year'] != str(year):
        raise ValueError('商品已换年刷新。')
    stock = hot.child(shop,'items')
    objects = hot.child(state,'_dm_item_objects')
    ids = hot.child(state,'_dm_item_ids')
    holders = hot.child(state,'_dm_item_holders')
    ground = hot.child(state,'_dm_ground_items')
    native, view = deepcopy(native),deepcopy(view)
    party = native['party']
    leader = party[0]['world_id']
    inv, members, units = {},{},{}
    for actor in party+native.get('reserves',[]):
        aid,uid = actor['world_id'],actor['uid']
        members[aid] = actor
        bag = hot.child(hot.child(hot.fields(f'e:{uid}'),'inven'),1)
        if bag['short_name'] != '"INVEN"':
            raise ValueError('原生背包入口不匹配。')
        inv[aid] = (bag,_inventory(bag))
        for item in actor['inventory']:
            if item['slot']=='INVEN' and not item.get('attached_to'):
                units[item['item_id']] = (aid,item)

    def stack_members(base):
        body = hot.fields(REF.fullmatch(base)[1])
        if 'stacked' not in body:
            return [base]
        table = hot.child(body,'stacked')
        return [base]+[table[index] for index in range(1,len(table)+1)]

    def detach(aid,selected):
        rows = inv[aid][1]
        retained = []
        for base in rows:
            group = stack_members(base)
            removed = selected.intersection(group)
            remaining = [item for item in group if item not in removed]
            if remaining:
                retained.append(remaining[0])
            if not removed:
                continue
            selected.difference_update(removed)
            body = hot.fields(REF.fullmatch(base)[1])
            if 'stacked' in body:
                table = hot.child(body,'stacked')
                reference = body.pop('stacked')
                _inventory(table)
                if len(remaining)>1:
                    table.update(enumerate(remaining[1:],1))
                    hot.fields(REF.fullmatch(remaining[0])[1])['stacked'] = reference
        if selected:
            raise ValueError('出售物品在原生背包中不存在。')
        rows[:] = retained

    adopted,changes,rekey = [],[],{}
    battle_names = {row['uid']:row['name'] for row in view['inventory']}
    old_sizes = {int(REF.fullmatch(base)[1][2:]):len(stack_members(base))
                 for _,rows in inv.values() for base in rows}
    single = {item['id']:item for item in checkout['snapshot']['bag']}
    removals = {}
    for item in checkout['sell']:
        sid = item['id']
        aid,row = units.pop(sid)
        uid = row['uid']
        expression = f"loadObject('e:{uid}')"
        if objects.get(sid)!=expression or sid in ground or sid in stock:
            raise ValueError('出售物品归属不匹配。')
        body = hot.fields(f'e:{uid}')
        if body.get('_dm_item_id')!=wire(sid) or 'tinker' in body:
            raise ValueError('出售物品标识或附件不匹配。')
        removals.setdefault(aid,set()).add(expression)
        stock[sid] = expression
        body['_dm_shop_location'] = wire(location)
        ground[sid] = hot.new_table({'item':expression,'location':wire(location)})
        holders[sid] = hot.new_table({'kind':'"world_location"','id':wire(location)})
        native['ground_items'][sid] = {'location':location,'location_only':True,'uid':uid}
        changes.append({'item_id':sid,'uid':uid,'from':{'kind':'actor','id':aid},
                        'to':{'kind':'world_location','id':location}})
    for aid,selected in removals.items():
        detach(aid,selected)
    for item in checkout['buy']:
        sid = item['id']
        expression = stock.pop(sid)
        uid = int(REF.fullmatch(expression)[1][2:])
        body = hot.fields(f'e:{uid}')
        if body['uid']!=str(uid) or 'stacked' in body:
            raise ValueError('库存物品标识不匹配。')
        bid = f'native:{campaign}:{uid}'
        if sid.startswith('offer:'):
            if sid!=f'offer:{uid}' or bid in ids or '_dm_item_id' in body:
                raise ValueError('新购装备标识冲突。')
            body.update(_dm_item_id=wire(bid),_dm_world_id=wire(world))
            ids[bid] = 'true'
            objects[bid] = expression
            rekey[sid] = bid
        else:
            if body.get('_dm_item_id')!=wire(sid):
                raise ValueError('回购物品标识不匹配。')
            bid = sid
            if (objects.get(bid)!=expression or body.get('_dm_shop_location')!=wire(location)
                    or hot.child(ground,bid)['item']!=expression):
                raise ValueError('回购物品归属不匹配。')
            body.pop('_dm_shop_location')
            ground.pop(bid)
            native['ground_items'].pop(bid)
            changes.append({'item_id':bid,'uid':uid,'from':{'kind':'world_location','id':location},
                            'to':{'kind':'actor','id':leader}})
        holders[bid] = hot.new_table({'kind':'"actor"','id':wire(leader)})
        inv[leader][1].append(expression)
        battle_names[uid] = item['native_view']
        row = {**item['native_inventory'],'item_id':bid,'uid':uid,'slot':'INVEN','stacked':False}
        units[bid] = (leader,row)
        if sid in rekey:
            adopted.append(dict(item_id=bid,uid=uid,actor_id=leader,slot='INVEN',pos=len(inv[leader][1]),
                                stacked=False,name=json.loads(body['name'])))
    by_uid = {row['uid']:row for _,row in units.values()}
    stacks = {}
    observed = {a['uid']:a for a in native['actors']}
    view['inventory'] = [row for row in view['inventory'] if row['slot']!='INVEN']
    for aid,(table,rows) in inv.items():
        if len(rows)>int(table['max']):
            raise ValueError('背包空间不足。')
        table.update(enumerate(rows,1))
        contents = []
        observed_items = []
        for pos,expr in enumerate(rows,1):
            ref = REF.fullmatch(expr)[1]
            base = hot.fields(ref)
            uids = [int(REF.fullmatch(member)[1][2:]) for member in stack_members(expr)]
            count = len(uids)
            base_row = by_uid[uids[0]]
            old_count = old_sizes.get(uids[0],1)
            base_id = base_row['item_id']
            for index,uid in enumerate(uids):
                row = by_uid.get(uid)
                if row is None:
                    raise ValueError('背包投影缺少物品。')
                row.update(pos=pos,stacked=count>1)
                if count>1:
                    stacks[row['item_id']] = (base_id,index)
                if count!=old_count or uids[0] not in old_sizes:
                    preview = single.get(row['item_id'],{}).get('native_inventory',{})
                    unit_name = preview.get('name',row['name'].removeprefix(f'{old_sizes.get(uid,1)} ')
                                            if old_sizes.get(uid,1)>1 else row['name'])
                    new_name = f'{count} {unit_name}' if index==0 and count>1 else unit_name
                    if row['name']!=new_name:
                        lines = row['description'].split('\n')
                        if row['name'] in lines:
                            lines[lines.index(row['name'])] = new_name
                            row['description'] = '\n'.join(lines)
                        row['name'] = new_name
                    if row.get('wear_slot')=='QUIVER':
                        row.pop('stack_count',None)
                        row.pop('stack_uid',None)
                        if count>1:
                            row.update(stack_count=count,stack_uid=uids[0])
                        if preview:
                            row['transmo_cents'] = preview.get('transmo_cents')
                contents.append(row)
            if count>1 and old_count!=count and base_row.get('wear_slot')=='QUIVER':
                quotes = [by_uid[uid].get('transmo_cents') for uid in uids]
                base_row['transmo_cents'] = sum(quotes) if all(q is not None for q in quotes) else None
            uid = uids[0]
            if view['control_actor_id']==members[aid]['uid']:
                if uid in battle_names and old_count==count:
                    name = battle_names[uid]
                else:
                    name = single.get(base_id,{}).get('native_view')
                    if name is None:
                        name = battle_names[uid].removeprefix(f'{old_count} ') if uid in battle_names else base_row['name']
                    if count>1:
                        name = f'{count} {name}'
                view['inventory'].append(dict(actor_id=aid,name=name,pos=pos,slot='INVEN',uid=uid))
            observed_items.append(dict(uid=uid,pos=pos,slot=1,cha=0,name=json.loads(base['name']),
                                       relic_id=base_row.get('relic_id')))
        actor = members[aid]
        actor['inventory'] = sorted([row for row in actor['inventory'] if row['slot']!='INVEN']+contents,
                                    key=lambda row:row['uid'])
        projection = observed.get(actor['uid'])
        if projection:
            prior_by_uid = {row['uid']:row for row in projection['items']}
            for row in observed_items:
                if row['uid'] in prior_by_uid:
                    row['cha'] = prior_by_uid[row['uid']]['cha']
            projection['items'] = observed_items+[row for row in projection['items'] if row['slot']!=1]
    view['inventory'].sort(key=lambda row:(row['actor_id'],row['slot'],row['pos'],row['uid']))
    new_manifest,blobs = hot.export()
    return dict(manifest=new_manifest,blobs=blobs,native=native,view=view,changes=changes,
                adopted=adopted,rekey=rekey,stacks=stacks)


def shop_hot_payload(payload):
    """Pass only the selected hot object index to the disposable shop VM."""
    manifest = payload['manifest']
    if manifest['hot_root']['strong_refs'] or set(payload['blobs']) != {'hot'}:
        raise ValueError('shop opening requires a closed hot partition')
    hot = {key:value for key,value in manifest['objects'].items() if value['owner']=='hot'}
    protected = {part['partition_id']:sorted(ref for ref in part['strong_refs'] if ref in hot)
                 for part in manifest['partitions']}
    partial = {**manifest,'objects':hot,'partitions':[]}
    digest = hashlib.sha256(validate_manifest(partial).encode()).hexdigest()
    archive = {**payload['archive'],'base':{**payload['archive']['base'],'manifest_sha256':digest}}
    return {**payload,'archive':archive,'manifest':partial,'shop_protected_refs':protected}


def merge_shop_hot(parent,candidate,protected):
    """Restore the immutable cold index, checking allocator and owner invariants."""
    hot = candidate['manifest']
    archive = candidate['archive']
    if (hot['partitions'] or hot['hot_root']['strong_refs'] or
            any(hot[key]!=parent[key] for key in ('format','build','world_id','campaign_id')) or
            any(hot[key]<parent[key] for key in ('next_ref','next_uid'))):
        raise ValueError('shop changed cold partition metadata')
    if archive['base']['manifest_sha256']!=hashlib.sha256(validate_manifest(hot).encode()).hexdigest():
        raise ValueError('shop hot manifest digest mismatch')
    retained = {ref for references in protected.values() for ref in references}
    if not retained<=hot['objects'].keys():
        raise ValueError('shop removed a cold partition reference')
    for ref,value in hot['objects'].items():
        previous=parent['objects'].get(ref)
        high=parent['next_uid' if ref.startswith('e:') else 'next_ref']
        if (value['owner']!='hot' or previous is not None and previous!=value or
                previous is None and int(ref[2:])<high):
            raise ValueError('shop changed a previous reference identity')
    combined={ref:value for ref,value in parent['objects'].items() if value['owner']!='hot'}
    combined.update(hot['objects'])
    manifest={**hot,'objects':combined,'partitions':parent['partitions']}
    archive['base']['manifest_sha256']=hashlib.sha256(validate_manifest(manifest).encode()).hexdigest()
    candidate['manifest']=manifest
