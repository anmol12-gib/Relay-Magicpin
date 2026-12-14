"""Run an isolated HTTP integration test on a random local port."""
import json
import socket
import threading
import time
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import uvicorn
from generate import root, read, compose
from judge_simulator import JudgeSimulator, BotClient, LLMScorer

sock = socket.socket()
sock.bind(('127.0.0.1',0))
base = 'http://127.0.0.1:'+str(sock.getsockname()[1])
server = uvicorn.Server(uvicorn.Config('server:app',log_level='error'))
threading.Thread(target=server.run,kwargs={'sockets':[sock]},daemon=True).start()
for _ in range(100):
    if server.started:
        break
    time.sleep(.05)


def call(route, data=None, status=200):
    req = Request(base+'/v1/'+route, None if data is None else json.dumps(data).encode(),
                  {'Content-Type':'application/json'})
    try:
        response = urlopen(req,timeout=5)
    except HTTPError as e:
        response = e
    assert response.code == status, (route,response.code,response.read())
    return json.load(response)


def push(scope,key,obj,v=1,status=200):
    return call('context',dict(scope=scope,context_id=key,payload=obj,version=v),status)


def tick(ids,now='2026-04-26T10:30:00Z'):
    return call('tick',dict(now=now,available_triggers=ids))['actions']


assert call('metadata')['model']
assert call('context',{},400)['accepted'] is False
ids = []
for scope in ['category','merchant','customer','trigger']:
    folder = 'categories' if scope=='category' else scope+'s'
    for path in sorted((root/folder).glob('*.json')):
        obj = read(folder,path.stem)
        assert push(scope,path.stem,obj)['accepted']
        if scope=='trigger':
            ids.append(path.stem)
            m = read('merchants',obj['merchant_id'])
            args = (read('categories',m['category_slug']),m,obj,
                    read('customers',obj['customer_id']) if obj.get('customer_id') else None)
            assert compose(*args)==compose(*args) and compose(*args)['body']
counts = call('healthz')['contexts_loaded']
assert list(counts.values())==[5,50,200,100]
print('Loaded',counts,'and checked 100 deterministic compositions')
t = read('triggers',ids[0])
assert push('trigger',ids[0],t,1,409)['current_version']==1
assert push('trigger',ids[0],t,2)['accepted']
assert push('trigger',ids[0],t,1,409)['current_version']==2
assert not tick(ids[:1],'2027-01-01T00:00:00Z')
a, = tick(ids[:1])
assert 'JIDA' in a['body'] and not tick(ids[:1])
r = dict(conversation_id=a['conversation_id'],merchant_id=a['merchant_id'],turn_number=2,message='yes, abstract and draft')
assert '38%' in call('reply',r)['body'] and 'draft' in call('reply',r)['body']
assert call('reply',dict(r,message='later',turn_number=3))['action']=='wait'
assert call('reply',dict(r,message='STOP',turn_number=4))['action']=='end'
assert not tick([ids[1]])
customer_id = read('triggers',ids[2])['customer_id']
c = read('customers',customer_id)
push('customer',customer_id,dict(c,consent={}),2)
assert not tick([ids[2]])
push('customer',customer_id,c,3)
b, = tick([ids[2]])
assert b['send_as']=='merchant_on_behalf' and '6pm' in b['body']
assert '6pm' in call('reply',dict(r,customer_id=customer_id,conversation_id=b['conversation_id'],message='1'))['body']
for i in range(23):
    push('trigger',str(i),dict(t,merchant_id=read('triggers',ids[3])['merchant_id'],suppression_key=str(i)))
batch = list(map(str,range(23)))
assert len(tick(batch))==20 and len(tick(batch))==3
print('Passed version, expiry, dedup, replies, opt-out, consent, slots and 20-action cap')
call('teardown',{})
assert not any(call('healthz')['contexts_loaded'].values())
judge = JudgeSimulator(None)
judge.client = BotClient(base)
assert judge.dataset.load()
assert judge._warmup() and judge._auto_reply() and judge._intent() and judge._hostile()
print('Offline fallback only:',LLMScorer(None,judge.dataset)._fallback_score(a))
call('teardown',{})
server.should_exit=True
