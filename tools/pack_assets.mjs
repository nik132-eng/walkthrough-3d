// Pack Blender output into viewer/public/house:
//   house.glb        Draco-compressed geometry (two UV sets, no embedded images)
//   tex/*.ktx2       colour textures, ETC1S + mipmaps
//   lm/*_{mode}.ktx2 lightmaps, UASTC (no mipmaps); lm/*_{mode}_lo.webp 256 px previews
//   plan.json, materials.json, lightmaps.json, assets.json
// usage: node tools/pack_assets.mjs [--skip-glb] [--skip-tex]
// A SaaS build job (worker/run.py) packs its own folders: env PACK_SRC (Blender output), PACK_DST (bundle folder),
// PACK_PLAN (its plan.json); textures still come from blender/out/tex (PACK_TEX to override); the decoders are not copied.
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { NodeIO, PropertyType } from '@gltf-transform/core';
import { KHRDracoMeshCompression } from '@gltf-transform/extensions';
import { dedup, draco, prune, weld } from '@gltf-transform/functions';
import draco3d from 'draco3dgltf';
import sharp from 'sharp';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const JOB = !!process.env.PACK_DST;
const SRC = process.env.PACK_SRC || path.join(ROOT, 'blender/out');
const DST = process.env.PACK_DST || path.join(ROOT, 'viewer/public/house');
const TEXSRC = process.env.PACK_TEX || path.join(ROOT, 'blender/out/tex');
const PLANSRC = process.env.PACK_PLAN || path.join(ROOT, 'data/plan.json');
const PUB = path.join(ROOT, 'viewer/public');
const BASISU = path.join(ROOT, 'tools/node_modules/.bin/basisu');
const TMP = JOB ? path.join(SRC, 'tmp-pack') : path.join(ROOT, 'renders/tmp/pack');
const args = new Set(process.argv.slice(2));
for (const d of [DST, path.join(DST, 'tex'), path.join(DST, 'lm'), TMP]) fs.mkdirSync(d, { recursive: true });

function basis(png, outDir, extra) {
  execFileSync(BASISU, ['-ktx2', ...extra, '-output_path', outDir, png], { stdio: 'pipe' });
}
const kb = (f) => `${Math.round(fs.statSync(f).size / 1024)} KB`;

if (!args.has('--skip-glb')) {
  const io = new NodeIO().registerExtensions([KHRDracoMeshCompression]).registerDependencies({
    'draco3d.decoder': await draco3d.createDecoderModule(),
    'draco3d.encoder': await draco3d.createEncoderModule(),
  });
  const doc = await io.read(path.join(SRC, 'house_raw.glb'));
  // materials must not be merged: the glb carries only colour and roughness, so textured materials with equal values look identical to dedup
  await doc.transform(dedup({ propertyTypes: [PropertyType.ACCESSOR, PropertyType.MESH, PropertyType.TEXTURE] }), weld(), prune({ keepAttributes: true, keepLeaves: true }), draco({ quantizePosition: 14, quantizeNormal: 10, quantizeTexcoord: 14 }));
  await io.write(path.join(DST, 'house.glb'), doc);
  console.log('house.glb', kb(path.join(DST, 'house.glb')));
}

if (!args.has('--skip-tex')) {
  for (const f of fs.readdirSync(TEXSRC).filter((f) => f.endsWith('.png'))) {
    basis(path.join(TEXSRC, f), path.join(DST, 'tex'), ['-mipmap', '-q', '220']);
  }
  console.log('textures', fs.readdirSync(path.join(DST, 'tex')).length);
}

const info = JSON.parse(fs.readFileSync(path.join(SRC, 'lightmaps.json'), 'utf8'));
for (const mode of Object.keys(info)) {
  for (const g of Object.keys(info[mode].maps)) {
    const png = path.join(SRC, 'lm', `${g}_${mode}.png`);
    basis(png, path.join(DST, 'lm'), ['-uastc', '-uastc_level', '2', '-uastc_rdo_l', '1.0']);
    await sharp(png).resize(256, 256, { kernel: 'cubic' }).webp({ quality: 72 }).toFile(path.join(DST, 'lm', `${g}_${mode}_lo.webp`));
    console.log(`lm ${g}_${mode}`, kb(path.join(DST, 'lm', `${g}_${mode}.ktx2`)), kb(path.join(DST, 'lm', `${g}_${mode}_lo.webp`)));
  }
}

fs.copyFileSync(PLANSRC, path.join(DST, 'plan.json'));
fs.copyFileSync(path.join(SRC, 'materials.json'), path.join(DST, 'materials.json'));
fs.copyFileSync(path.join(SRC, 'lightmaps.json'), path.join(DST, 'lightmaps.json'));
fs.writeFileSync(path.join(DST, 'assets.json'), JSON.stringify({ glb: 'house.glb', tex: 'ktx2', lm: 'ktx2', lmLo: 'webp' }));

if (JOB) {
  let n = 0;
  const walkJ = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => (e.isDirectory() ? walkJ(path.join(d, e.name)) : (n += fs.statSync(path.join(d, e.name)).size)));
  walkJ(DST);
  console.log(`bundle total ${(n / 1048576).toFixed(2)} MB`);
  process.exit(0);
}
// decoders the viewer needs at runtime
const three = path.join(ROOT, 'viewer/node_modules/three/examples/jsm/libs');
for (const [dir, files] of [['draco', ['gltf/draco_decoder.js', 'gltf/draco_decoder.wasm', 'gltf/draco_wasm_wrapper.js']],
  ['basis', ['basis_transcoder.js', 'basis_transcoder.wasm']]]) {
  fs.mkdirSync(path.join(PUB, dir), { recursive: true });
  for (const f of files) fs.copyFileSync(path.join(three, dir, f), path.join(PUB, dir, path.basename(f)));
}

let total = 0;
const walk = (d) => fs.readdirSync(d, { withFileTypes: true }).forEach((e) => (e.isDirectory() ? walk(path.join(d, e.name)) : (total += fs.statSync(path.join(d, e.name)).size)));
walk(PUB);
console.log(`viewer/public total ${(total / 1048576).toFixed(2)} MB`);
