import test from 'node:test'
import assert from 'node:assert/strict'
import {drive} from '../ha_deploy/drive.js'
import {MAX_BACKUP} from '../ha_deploy/core.js'

test('Drive list, upload and download use fixed endpoint and isolated credentials',async()=>{
  const api=drive('test',async(url,opts)=>{
    assert.equal(new URL(url).origin,'https://www.googleapis.com')
    assert.equal(opts.headers.Authorization,'Bearer test')
    assert.equal(opts.credentials,'omit')
    assert.equal(opts.redirect,'error')
    if(opts.method==='POST'){
      assert.match(url,/uploadType=multipart/)
      const data=await opts.body.text()
      assert.match(data,/appProperties/)
      assert.match(data,/\r\n\r\npayload\r\n/)
      return Response.json({id:'id1'})
    }
    if(url.endsWith('/id1?alt=media')) return new Response('payload')
    assert.match(url,/ha_deploy/)
    return Response.json({files:[{id:'id1'}]})
  })
  assert.equal(await api.create('copy.json',new Blob(['payload'])),'id1')
  assert.equal(await (await api.read((await api.list())[0].id)).text(),'payload')
})
test('Drive rejects invalid IDs, excessive sizes and redacts errors',async()=>{
  assert.throws(()=>drive(''))
  const api=drive('test',async()=>new Response('private',{status:401}))
  await assert.rejects(api.read('../x'),/Выберите/)
  await assert.rejects(api.create('x',{size:MAX_BACKUP+1}),/размер/)
  await assert.rejects(api.list(),{message:'Google Drive HTTP 401'})
})
