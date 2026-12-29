import bridge as b, asyncio, json
from unittest.mock import AsyncMock
T=b.types
p=T.InputPeerChat(14);q=T.InputPeerChat(15)
a=T.DialogFilter(2,T.TextWithEntities('AI Read',[]),[],[p,q,T.InputPeerUser(777000,0),T.InputPeerUser(33,0)],[q]);z=T.DialogFilter(3,T.TextWithEntities('AI Post',[]),[],[q],[])
r,w=b.scope([a,z],1);assert list(r)==['-14'] and list(w)==['-15'];assert b.scope([a,a],1)==[{},{}];assert b.scope([],1)==[{},{}]
async def test():
 b.client=AsyncMock();b.access=AsyncMock(return_value=[r,w]);b.label=AsyncMock(return_value='TEST');b.token='mock';b.audit=lambda x:None
 for name,k in [('tg_read','-15'),('tg_propose','-14')]:
  try:await b.run(name,{'chat_id':k,'text':'test'})
  except PermissionError:pass
  else:raise AssertionError()
 await b.run('tg_propose',{'chat_id':'-15','text':'test'});b.client.send_message.assert_not_called();await b.confirm('send wrong');b.access.return_value=[r,{}];await b.confirm('send '+b.pending['pin']);b.client.send_message.assert_not_called()
 async with await asyncio.start_server(b.http,'127.0.0.1',0) as server:
  b.PORT=server.sockets[0].getsockname()[1]
  for key,method,status in [('bad','tools/list',401),('mock','initialize',200),('mock','tools/list',200)]:
   rd,wr=await asyncio.open_connection('127.0.0.1',b.PORT);body=json.dumps(dict(id=1,jsonrpc='2.0',method=method));wr.write(f'POST /mcp HTTP/1.1\r\nHost: 127.0.0.1:{b.PORT}\r\nAuthorization: Bearer {key}\r\nContent-Length: {len(body)}\r\n\r\n{body}'.encode());res=await rd.read();assert int(res.split()[1])==status,res;wr.close()
 print('PASS: scopes, exclusions, wrong PIN, revocation, HTTP auth, initialize, tools/list')
asyncio.run(test())
