// List the nodes of a packed house.glb (M5 "check first": are furniture pieces separate nodes?).
// usage: node tools/list_glb_nodes.mjs [viewer/public/house/house.glb] [--all]
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO } from '@gltf-transform/core';
import { KHRDracoMeshCompression } from '@gltf-transform/extensions';
import draco3d from 'draco3dgltf';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const args = process.argv.slice(2);
const file = args.find((a) => !a.startsWith('--')) || path.join(ROOT, 'viewer/public/house/house.glb');
const io = new NodeIO().registerExtensions([KHRDracoMeshCompression]).registerDependencies({
  'draco3d.decoder': await draco3d.createDecoderModule(),
});
const doc = await io.read(file);
const nodes = doc.getRoot().listNodes();
console.log(`${path.relative(ROOT, file)}: ${nodes.length} nodes, ${doc.getRoot().listMeshes().length} meshes`);
for (const n of nodes) {
  const m = n.getMesh();
  const prims = m ? m.listPrimitives().length : 0;
  const verts = m ? m.listPrimitives().reduce((s, p) => s + (p.getAttribute('POSITION')?.getCount() || 0), 0) : 0;
  const extras = JSON.stringify(n.getExtras() || {});
  if (args.includes('--all') || nodes.length <= 80) console.log(`  ${n.getName() || '(unnamed)'}  prims=${prims} verts=${verts}${extras !== '{}' ? ' extras=' + extras : ''}`);
}
