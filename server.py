"""Run one async worker. State changes after JSON parsing contain no await points."""
import os
import time
from datetime import datetime, timezone
from uuid import uuid4

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError

from bot import compose, plan, permitted, SCOPES
from conversation_handlers import respond

app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
started = time.monotonic()
store = {scope: {} for scope in ('category','merchant','customer','trigger')}
versions, conversations, replies = {}, {}, {}
sent, blocked = set(), set()


def stamp():
    return datetime.now(timezone.utc).isoformat().replace('+00:00','Z')


def parse(s):
    return datetime.fromisoformat(s.replace('Z','+00:00')).astimezone(timezone.utc)


def error(reason, status=400, **extra):
    return JSONResponse(dict(accepted=False, reason=reason, **extra), status_code=status)


@app.exception_handler(RequestValidationError)
async def malformed(request, exc):
    return error('invalid_request')


@app.get('/v1/healthz')
async def health():
    return dict(status='ok', uptime_seconds=int(time.monotonic()-started),
                contexts_loaded={k:len(v) for k,v in store.items()})


@app.get('/v1/metadata')
async def metadata():
    return dict(team_name=os.getenv('TEAM_NAME','Relay'), team_members=os.getenv('TEAM_MEMBERS','Relay').split(','),
                contact_email=os.getenv('CONTACT_EMAIL',''), version='1.0.0',
                submitted_at=os.getenv('SUBMITTED_AT','2026-12-14T00:00:00Z'),
                model='deterministic Python rules', approach='Scoped retrieval, trigger routing and consent-aware conversation state')


@app.post('/v1/context')
async def context(d:dict, request:Request):
    if len(await request.body()) > 512000:
        return error('too_large',413)
    scope, cid, v, payload = (d.get(k) for k in ('scope','context_id','version','payload'))
    if not isinstance(scope,str) or scope not in store:
        return error('invalid_scope',details='Expected category, merchant, customer or trigger')
    if not isinstance(cid,str) or not cid or type(v)!=int or v<1 or not isinstance(payload,dict):
        return error('invalid_context')
    key = scope,cid
    if v <= versions.get(key,0):
        return error('stale_version',409,current_version=versions[key])
    versions[key] = v
    store[scope][cid] = payload
    return dict(accepted=True, ack_id=f'ack_{cid}_v{v}', stored_at=stamp())


def prepare(tid, now):
    t = dict(store['trigger'][tid], id=tid)
    mid, cid, kind = t['merchant_id'], t.get('customer_id'), t['kind']
    target = mid,cid
    if target in blocked or (t.get('expires_at') and parse(t['expires_at']) <= now):
        return
    m = store['merchant'][mid]
    cat = store['category'][m['category_slug']]
    c = store['customer'][cid] if cid else None
    if (t['scope']=='customer') != bool(cid) or (not cid and kind in SCOPES and kind!='supply_alert'):
        return
    if cid and (c['merchant_id']!=mid or not permitted(c,kind) or parse(c['consent']['opted_in_at'])>now):
        return
    p = t.get('payload') or {}
    if kind == 'chronic_refill_due' and m['category_slug'] != 'pharmacies':
        return
    if p.get('category') and p['category']!=m['category_slug']:
        return
    if cid:
        p = dict(p)
        for field in ('available_slots','next_session_options'):
            p[field] = [s for s in p.get(field,[]) if not s.get('iso') or parse(s['iso'])>now]
        t['payload'] = p
    args = cat,m,t,c
    message = compose(*args)
    key = target,message['suppression_key']
    if key in sent:
        return
    conv = uuid4().hex
    slots = [s['label'] for s in (p.get('available_slots') or p.get('next_session_options') or []) if s.get('label')][:3]
    conversations[conv] = dict(target=target,customer=bool(cid),kind=kind,slots=slots,
                               detail=plan(*args)[2],price=p.get('renewal_amount'),research=kind.startswith('research'))
    sent.add(key)
    return dict(**message, conversation_id=conv, merchant_id=mid,customer_id=cid,trigger_id=tid,
                template_name=('merchant_' if cid else 'vera_')+kind+'_v1',template_params=[message['body']])


@app.post('/v1/tick')
async def tick(d:dict):
    try:
        now = parse(d['now'])
        ids = d.get('available_triggers',list(store['trigger']))
        if not isinstance(ids,list) or not all(isinstance(i,str) for i in ids):
            return error('invalid_triggers')
    except (ValueError,AttributeError,KeyError):
        return error('invalid_time')
    actions = []
    def priority(i):
        u = store['trigger'].get(i,{}).get('urgency')
        return u if isinstance(u,(int,float)) else 0
    for tid in sorted(ids,key=priority,reverse=True):
        try:
            action = prepare(tid,now)
        except (KeyError,TypeError,ValueError,AttributeError,IndexError):
            continue  # Missing or inconsistent context can be replaced on a later push.
        if action:
            actions.append(action)
        if len(actions)==20:
            break
    return dict(actions=actions)


@app.post('/v1/reply')
async def reply(d:dict):
    conv,mid,cid,msg = (d.get(k) for k in ('conversation_id','merchant_id','customer_id','message'))
    if not all(isinstance(x,str) and x for x in (conv,mid,msg)) or (cid is not None and not isinstance(cid,str)):
        return error('invalid_reply')
    target = mid,cid
    state = conversations.get(conv,dict(target=target))
    end = dict(action='end',rationale='Closed or unmatched conversation.')
    if state['target']!=target or target in blocked:
        return end
    if cid and not permitted(store['customer'].get(cid,{}),state.get('kind')):
        return end
    key = target,conv,str(d.get('turn_number')),msg
    if key in replies:
        return replies[key]
    if state.get('closed'):
        if respond({},msg)['rationale'].startswith('Opt-out'):
            blocked.add(target)
        return end
    result = respond(state,msg)
    if state.get('blocked'):
        blocked.add(target)
    state['closed'] = result['action']=='end'
    conversations[conv] = state
    replies[key] = result
    return result


@app.post('/v1/teardown')
async def teardown():
    for collection in (*store.values(),versions,conversations,replies,sent,blocked):
        collection.clear()
    return {'ok':True}
