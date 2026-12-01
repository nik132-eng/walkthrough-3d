"""Procedural, tileable textures generated in code (no downloads). Run: python blender/textures.py
Writes PNGs to blender/out/tex/. Colour textures are final colour; *_g textures are
light greyscale detail meant to be multiplied by a tint colour."""
import pathlib

import bpy
import numpy as np

OUT = pathlib.Path(__file__).resolve().parent / "out" / "tex"
N = 512
rng = np.random.default_rng(7)


def noise(n=N, beta=2.0, aniso=(1.0, 1.0), seed=None):
    """Periodic fractal noise in 0..1 made by filtering white noise in the frequency domain."""
    r = np.random.default_rng(seed) if seed is not None else rng
    f = np.fft.fft2(r.standard_normal((n, n)))
    ky = np.fft.fftfreq(n)[:, None] * aniso[1]
    kx = np.fft.fftfreq(n)[None, :] * aniso[0]
    k = np.sqrt(kx * kx + ky * ky)
    k[0, 0] = 1
    out = np.real(np.fft.ifft2(f / k ** (beta / 2)))
    out -= out.min()
    return out / out.max()


def col(h):
    h = h.lstrip('#')
    return np.array([int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)])


def save(name, rgb):
    rgb = np.clip(rgb, 0, 1)
    if rgb.ndim == 2:
        rgb = np.repeat(rgb[..., None], 3, axis=2)
    h, w, _ = rgb.shape
    rgba = np.concatenate([rgb, np.ones((h, w, 1))], axis=2)[::-1].astype(np.float32)
    img = bpy.data.images.new(name, w, h, alpha=False)
    img.colorspace_settings.name = 'sRGB'
    # pixels are scene-linear floats: convert sRGB-authored values to linear
    lin = np.where(rgba <= 0.04045, rgba / 12.92, ((rgba + 0.055) / 1.055) ** 2.4)
    lin[..., 3] = 1
    img.pixels.foreach_set(lin.ravel())
    OUT.mkdir(parents=True, exist_ok=True)
    img.filepath_raw = str(OUT / f"{name}.png")
    img.file_format = 'PNG'
    img.save()
    bpy.data.images.remove(img)


def grout(nx, ny, width=3, n=N):
    g = np.zeros((n, n))
    for i in range(nx):
        x = int(i * n / nx)
        g[:, max(0, x - width // 2):x + (width + 1) // 2] = 1
    for j in range(ny):
        y = int(j * n / ny)
        g[max(0, y - width // 2):y + (width + 1) // 2, :] = 1
    return g


def tile(name, base, vein, nx=1, ny=1, gw=3, cloud=0.05, grout_col=0.78):
    c = noise(beta=2.6, seed=hash(name) % 999)
    v = np.abs(noise(beta=3.2, seed=1 + hash(name) % 999) - 0.5)
    v = np.clip(1 - v * 14, 0, 1) ** 3
    rgb = col(base)[None, None] * (1 + (c[..., None] - 0.5) * cloud * 2)
    rgb = rgb * (1 - v[..., None] * 0.10) + col(vein)[None, None] * v[..., None] * 0.10
    g = grout(nx, ny, gw)[..., None]
    save(name, rgb * (1 - g) + rgb * grout_col * g)


def planks(name, base, rows=5):
    out = np.zeros((N, N, 3))
    grain = noise(beta=1.6, aniso=(0.12, 2.5), seed=3)
    fine = noise(beta=0.8, aniso=(0.05, 3.0), seed=4)
    b = col(base)
    h = N // rows
    for r in range(rows):
        shift = rng.integers(0, N)
        tone = 1 + rng.uniform(-0.09, 0.07)
        g = np.roll(grain[r * h:(r + 1) * h], shift, axis=1)
        f = np.roll(fine[r * h:(r + 1) * h], shift, axis=1)
        out[r * h:(r + 1) * h] = b[None, None] * tone * (0.86 + 0.2 * g[..., None] + 0.08 * f[..., None])
        out[r * h:r * h + 2] *= 0.82
        jx = (shift * 7) % N
        out[r * h:(r + 1) * h, jx:jx + 2] *= 0.82
    save(name, out)


def main():
    tile("tile_beige", "#D9CFBF", "#A89678", gw=3, cloud=0.05)
    tile("tile_grey", "#C4C6C5", "#8C9092", gw=3, cloud=0.06)
    tile("tile_wet", "#B9B2A4", "#9A9284", nx=2, ny=2, gw=4, cloud=0.08, grout_col=0.7)
    tile("tile_wall", "#EDEAE3", "#D8D4CB", nx=2, ny=1, gw=3, cloud=0.02, grout_col=0.86)
    tile("marble", "#EEEBE6", "#8F8E8C", gw=0, cloud=0.03)
    tile("paver", "#B7A691", "#8F7F6C", nx=2, ny=2, gw=5, cloud=0.12, grout_col=0.62)
    planks("wood_oak", "#CDB088")

    # greyscale wood grain for tinted furniture
    g = 0.80 + 0.22 * noise(beta=1.7, aniso=(0.10, 2.8), seed=11) + 0.06 * noise(beta=0.6, aniso=(0.04, 3), seed=12)
    save("grain_g", g)
    # greyscale fabric weave
    y, x = np.mgrid[0:N, 0:N]
    w = 0.90 + 0.05 * np.sin(x * 2 * np.pi * 64 / N) * np.sin(y * 2 * np.pi * 64 / N) + 0.07 * (noise(beta=1.2, seed=13) - 0.5)
    save("weave_g", w)
    # greyscale plaster
    save("plaster_g", 0.955 + 0.05 * (noise(beta=1.8, seed=14) - 0.5))
    # granite: dark speckle
    sp = noise(beta=0.6, seed=15)
    gr = col("#2E2D2F")[None, None] * (0.7 + 0.9 * sp[..., None]) + (sp[..., None] > 0.72) * 0.10
    save("granite", gr)
    # stone cladding: irregular courses of grey stone, as on the exterior render
    st = np.zeros((N, N, 3))
    rows = 8
    h = N // rows
    base = noise(beta=1.4, seed=16)
    for r in range(rows):
        x0 = 0
        while x0 < N:
            wd = int(rng.integers(50, 130))
            tone = rng.uniform(0.42, 0.66)
            st[r * h:(r + 1) * h, x0:x0 + wd] = tone * np.array([1.0, 0.98, 0.95])
            st[r * h:(r + 1) * h, x0:x0 + 3] = 0.2
            x0 += wd
        st[r * h:r * h + 3] = 0.2
    save("stone_clad", st * (0.85 + 0.3 * base[..., None]))
    # grass
    gn = noise(beta=1.0, seed=17)[..., None]
    save("grass", col("#7C9C3E")[None, None] * (0.75 + 0.5 * gn))
    # abstract art in the house palette
    art = np.ones((N, N, 3)) * col("#EFE7DA")
    pal = ["#B9603A", "#38373A", "#B8AA98", "#C49A63", "#6F7F6A"]
    for i in range(7):
        cx, cy, rad = rng.integers(60, N - 60), rng.integers(60, N - 60), rng.integers(50, 150)
        m = ((x - cx) ** 2 + (y - cy) ** 2 < rad ** 2) & ((y > cy) if i % 2 else (x > cx - rad // 3))
        art[m] = col(pal[i % len(pal)])
    art *= 0.95 + 0.08 * noise(beta=1.0, seed=18)[..., None]
    save("art", art)
    # rough rubble stone: tileable Voronoi cells, each its own grey-blue/brown tone, dark mortar where two cells meet
    seeds = np.random.default_rng(31).random((46, 2)) * N
    wrap = np.concatenate([seeds + (dx * N, dy * N) for dx in (-1, 0, 1) for dy in (-1, 0, 1)])
    d1 = np.full((N, N), 1e9, np.float32)
    d2 = np.full((N, N), 1e9, np.float32)
    who = np.zeros((N, N), np.int32)
    gy, gx = np.mgrid[0:N, 0:N].astype(np.float32)
    for k, (px, py) in enumerate(wrap):
        d = np.hypot(gx - px, gy - py)
        closer = d < d1
        d2 = np.where(closer, d1, np.minimum(d2, d))
        who = np.where(closer, k % len(seeds), who)
        d1 = np.where(closer, d, d1)
    tones = np.array([col(c) for c in ("#5C5A62", "#6E6B73", "#4E4C55", "#77717A", "#625C58", "#58606A")])
    cell = tones[np.random.default_rng(32).integers(0, len(tones), len(seeds))][who]
    shade = 0.8 + 0.4 * noise(beta=1.6, seed=33)[..., None] + 0.12 * (1 - np.clip(d1 / 40, 0, 1))[..., None]
    mortar = np.clip((d2 - d1) / 5.0, 0, 1)[..., None]
    save("rubble", (cell * shade) * (0.25 + 0.75 * mortar))


if __name__ == "__main__":
    main()
    print("textures written to", OUT)
