import { execFileSync } from 'node:child_process'
import { mkdirSync, rmSync } from 'node:fs'
import { resolve } from 'node:path'
import { fileURLToPath as __f2p } from 'node:url'
import { dirname as __dn } from 'node:path'
const HERE = __dn(__f2p(import.meta.url))

// Extract the judge blind pack and build a corrupt PNG into a throwaway folder.
// File names are only used to pick upload inputs; the app never sees anything but bytes.
export default async function globalSetup() {
  const root = resolve(HERE, '..', '..')
  const out = resolve(HERE, '..', 'test-results', 'fixtures')
  rmSync(out, { recursive: true, force: true })
  rmSync(resolve(HERE, '..', 'test-results', 'sessions.json'), { force: true })
  mkdirSync(out, { recursive: true })
  execFileSync('/usr/bin/python3', ['-I', '-c', `
import sys, zipfile, pathlib
src, out = pathlib.Path(sys.argv[1]), pathlib.Path(sys.argv[2])
with zipfile.ZipFile(src / 'blind-20.zip') as z:
    for n in z.namelist():
        if n.lower().endswith('.png'):
            (out / pathlib.Path(n).name).write_bytes(z.read(n))
data = (src / 'authorized.png').read_bytes()
(out / 'broken.png').write_bytes(data[: len(data) // 3])
(out / 'not-an-image.png').write_bytes(b'hello, this is text pretending to be png')
(out / 'evidence.pdf').write_bytes(b'%PDF-1.4\\n1 0 obj<<>>endobj\\ntrailer<<>>\\n%%EOF\\n')
`, resolve(root, 'docs', 'fixtures'), out])
}
