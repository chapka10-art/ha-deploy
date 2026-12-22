import test from 'node:test'
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'

const read = name => readFileSync(new URL('../ha_deploy/'+name,import.meta.url),'utf8')
test('release metadata and minimal add-on options',()=>{
  const yaml=read('config.yaml')
  assert.match(yaml,/^slug: ha_deploy$/m)
  assert.match(yaml,/^version: '0\.4\.0'$/m)
  assert.deepEqual([...yaml.matchAll(/^(\w+):/gm)].map(m=>m[1]).sort(),
    ['name','version','slug','description','arch','startup','boot','ingress','ingress_port','panel_icon','panel_admin','url'].sort())
  const docker=read('Dockerfile')
  assert.match(read('server.py'),/os\.setgid\(65534\)\s+os\.setuid\(65534\)/)
  assert.match(read('server.py'),/172\.30\.32\.2/)
  assert.match(docker,/FROM rclone\/rclone:1\.76\.1 AS rclone/)
  assert.match(docker,/^COPY index.html app.js dashboard.js panels.js core.js drive.js server.py storage.py oauth.py packages.py reviews.py operations.py jobs.py \/app\/$/m)
  assert.match(read('index.html'),/connect-src 'self';/)
  for(const name of ['app.js','dashboard.js','panels.js','core.js','drive.js'])
    assert.doesNotMatch(read(name),/\/config\/|\/dev\/|supervisor|\/api\/|innerHTML|eval\(/i)
})
