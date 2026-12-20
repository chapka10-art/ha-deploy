import test from 'node:test'
import assert from 'node:assert/strict'
import {service} from '../ha_deploy/drive.js'

test('Ingress transport restricts origin and redirects',async()=>{
  const send=async(url,opts)=>{
    assert.equal(url,'./service/createCopy')
    assert.equal(opts.headers['X-Folder'],undefined)
    assert.equal(opts.headers['X-HA-Deploy'],'1')
    assert.equal(opts.mode,'same-origin')
    assert.equal(opts.redirect,'error')
    assert.equal(await opts.body.text(),'data')
    return Response.json({name:'test.json'})
  }
  assert.equal((await service('createCopy',{blob:new Blob(['data'])},send)).name,'test.json')
})
test('binary read and redacted errors',async()=>{
  const file=await service('read',{role:'packages',name:'test.yaml'},async()=>new Response('payload'))
  assert.equal(await file.text(),'payload')
  await assert.rejects(service('list',{},async()=>new Response('private',{status:502})),
    error=>!error.message.includes('private'))
})

test('no raw upload or publication to packages',async()=>{
  for(const action of ['write','publish'])
    await assert.rejects(service(action,{role:'packages'},()=>assert.fail()),/запрещена/)
})
