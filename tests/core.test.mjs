import test from 'node:test'
import assert from 'node:assert/strict'
import {compare,inspect,backup,restore,LIMIT} from '../ha_deploy/core.js'
const f = new File(['abc'],'a.yaml')
const json = x => new Blob([JSON.stringify(x)])
test('line positions and text restrictions', async()=>{
  assert.equal((await compare(f,f)).count,0)
  assert.equal((await compare(f,new File(['abc\nx'],'x.txt'))).count,1)
  await assert.rejects(compare(f,new File([],'a.exe')))
})
test('known digest and manifest mismatch',async()=>{
  const {hashes}=await inspect([f])
  assert.equal(hashes[f.name],'ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad')
  assert.equal((await inspect([f],json({}))).ok,false)
  await assert.rejects(backup([f],json({...hashes,'b.js':hashes[f.name]})))
  for(const x of [null,[] ,{'a.yaml':'bad'}]) await assert.rejects(inspect([f],json(x)))
})
test('unsafe packages rejected',async()=>{
  for(const files of [[],Array(101).fill(f),[f,f],[new File([],'../a.yaml')],[{name:f.name,size:LIMIT+1}]])
    await assert.rejects(inspect(files))
})
test('binary backup round trip and tampering',async()=>{
  const copy=await backup([f,new File([new Uint8Array(30001).fill(255)],'b.png')])
  const result=await restore(copy)
  assert.equal(await result.files[0].text(),'abc')
  assert.equal(result.files[1].size,30001)
  const obj=JSON.parse(await copy.text())
  obj.entries[0].data='ZA=='
  await assert.rejects(restore(json(obj)))
})

test('manual pages preserve long Unicode lines and differences past 100',async()=>{
  const text='☀🌐'.repeat(12000)+'\n'+'changed\n'.repeat(210)+'tail'
  const other=new File([text],'large.txt')
  const first=await compare(f,other)
  let result=''
  for(let n=0;n<first.pages;n++){
    const {detail}=await compare(f,other,n)
    assert.ok(detail.length<=16384)
    result+=detail
  }
  assert.ok(result.includes(text.split('\n')[0]))
  assert.ok(result.endsWith('+ tail\n'))
  await assert.rejects(compare(f,other,first.pages))
})
