"""Brain MRI x tractography live wallpaper renderer.

Mixes a 7T-style grayscale MRI slice (MNI ICBM152 2009c template) with
direction-coloured whole-brain tractography (HCP-842 / 80-bundle atlas,
CC BY 4.0, Garyfallidis et al. 2017, Yeh et al. 2018).

Rendered headless on the GPU with moderngl, piped to ffmpeg.
The animation is a seamless loop: every time-varying term is periodic in T.
"""
import argparse
import math
import os
import subprocess
import sys
import time

import moderngl
import nibabel as nib
import numpy as np
from nibabel.streamlines import load as load_trk
from scipy import ndimage

# ---------------------------------------------------------------- data prep

def catmull_rom_upsample(pts, lengths, u):
    """Upsample concatenated streamlines (pts, lengths) by factor u."""
    lengths = lengths.astype(np.int64)
    starts = np.concatenate([[0], np.cumsum(lengths)[:-1]])
    nseg = lengths - 1
    # global index of each segment start + local index j
    seg_k = np.repeat(np.arange(len(lengths)), nseg)
    seg_j = np.arange(nseg.sum()) - np.repeat(np.cumsum(nseg) - nseg, nseg)
    g = starts[seg_k] + seg_j
    L = lengths[seg_k]
    i0 = np.where(seg_j > 0, g - 1, g)
    i1 = g
    i2 = g + 1
    i3 = np.where(seg_j + 2 <= L - 1, g + 2, g + 1)
    p0, p1, p2, p3 = pts[i0], pts[i1], pts[i2], pts[i3]
    out_len = nseg * u + 1
    out_start = np.concatenate([[0], np.cumsum(out_len)[:-1]])
    out = np.empty((out_len.sum(), 3), np.float32)
    base = out_start[seg_k] + seg_j * u
    for s in range(u):
        t = s / u
        t2, t3 = t * t, t * t * t
        q = 0.5 * ((2 * p1) + (-p0 + p2) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t2
                   + (-p0 + 3 * p1 - 3 * p2 + p3) * t3)
        out[base + s] = q
    out[out_start + out_len - 1] = pts[starts + lengths - 1]
    return out, out_len


def prepare(atlas_trk, n_fibers, upsample, seed, cache):
    if os.path.exists(cache):
        z = np.load(cache)
        return {k: z[k] for k in z.files}

    t0 = time.time()
    trk = load_trk(atlas_trk)
    sl = trk.streamlines
    all_pts = np.asarray(sl._data, np.float32)
    all_len = np.asarray(sl._lengths, np.int64)
    all_off = np.asarray(sl._offsets, np.int64)
    print(f"loaded {len(all_len)} streamlines in {time.time()-t0:.1f}s", flush=True)

    # --- direction-encoded track density volume on the 09c 1 mm grid
    origin = np.array([-96.0, -132.0, -78.0])
    shape = np.array([193, 229, 193])
    nvox = int(np.prod(shape))
    acc = np.zeros((4, nvox), np.float64)
    seg_mask = np.ones(len(all_pts) - 1, bool)
    seg_mask[(all_off + all_len - 1)[:-1]] = False  # no cross-streamline segments
    seg_idx = np.nonzero(seg_mask)[0]
    for c0 in range(0, len(seg_idx), 2_000_000):
        si = seg_idx[c0:c0 + 2_000_000]
        a = all_pts[si].astype(np.float64)
        b = all_pts[si + 1].astype(np.float64)
        d = b - a
        tang = np.abs(d / np.maximum(np.linalg.norm(d, axis=1, keepdims=True), 1e-6))
        for f in (0.125, 0.375, 0.625, 0.875):
            p = a + d * f
            v = np.rint(p - origin).astype(np.int64)
            ok = np.all((v >= 0) & (v < shape), axis=1)
            flat = np.ravel_multi_index(v[ok].T, shape)
            for ch in range(3):
                acc[ch] += np.bincount(flat, tang[ok, ch], minlength=nvox)
            acc[3] += np.bincount(flat, minlength=nvox)
    acc = acc.reshape(4, *shape)
    acc = np.stack([ndimage.gaussian_filter(acc[c], 0.7) for c in range(4)])
    cnt = acc[3]
    dec = acc[:3] / np.maximum(cnt, 1e-6)
    dens = cnt / np.percentile(cnt[cnt > 0.05], 99.0)
    dens = np.clip(dens, 0, 1) ** 0.6
    dec_vol = np.concatenate([dec, dens[None]], 0).transpose(1, 2, 3, 0).astype(np.float32)
    print(f"DEC volume done {time.time()-t0:.1f}s", flush=True)

    # --- subset of streamlines for line rendering (random order => prefix = random subset)
    rng = np.random.default_rng(seed)
    keep = all_len >= 8  # >= ~21 mm
    cand = np.nonzero(keep)[0]
    pick = rng.permutation(cand)[:n_fibers]
    pts = np.concatenate([all_pts[all_off[i]:all_off[i] + all_len[i]] for i in pick])
    lens = all_len[pick]
    up, ulen = catmull_rom_upsample(pts, lens, upsample)
    ustart = np.concatenate([[0], np.cumsum(ulen)[:-1]])
    is_start = np.zeros(len(up), bool); is_start[ustart] = True
    is_end = np.zeros(len(up), bool); is_end[ustart + ulen - 1] = True
    # tangents
    nxt = np.where(is_end, np.arange(len(up)), np.arange(len(up)) + 1)
    prv = np.where(is_start, np.arange(len(up)), np.arange(len(up)) - 1)
    tg = up[np.minimum(nxt, len(up) - 1)] - up[np.maximum(prv, 0)]
    tg = np.abs(tg / np.maximum(np.linalg.norm(tg, axis=1, keepdims=True), 1e-6))
    # arc length (with random per-streamline phase offset)
    seg = np.zeros(len(up), np.float64)
    seg[1:] = np.linalg.norm(np.diff(up, axis=0), axis=1)
    seg[is_start] = 0
    cs = np.cumsum(seg)
    arc = cs - np.repeat(cs[ustart], ulen) + np.repeat(rng.uniform(0, 400, len(ulen)), ulen)
    var = np.repeat(rng.uniform(0, 1, len(ulen)), ulen)
    col = np.concatenate([tg, var[:, None]], 1)
    col = np.clip(np.rint(col * 255), 0, 255).astype(np.uint8)
    # line index pairs
    a = np.nonzero(~is_end)[0].astype(np.uint32)
    idx = np.stack([a, a + 1], 1).ravel()
    # segments-per-streamline prefix (to draw a random subset for the ghost pass)
    seg_cum = np.cumsum(ulen - 1)

    t1img = nib.load(os.path.join(os.path.dirname(cache), "..", "data", "mni_template",
                                  "mni_icbm152_t1_tal_nlin_asym_09c.nii"))
    mimg = nib.load(os.path.join(os.path.dirname(cache), "..", "data", "mni_template",
                                 "mni_icbm152_t1_tal_nlin_asym_09c_mask.nii"))
    t1 = t1img.get_fdata().astype(np.float32)
    mk = mimg.get_fdata().astype(np.float32)
    t1 = t1 / np.percentile(t1[mk > 0.5], 99.5)
    out = dict(pos=up.astype(np.float32), col=col, arc=arc.astype(np.float32),
               idx=idx, seg_cum=seg_cum, t1=t1, mask=mk, dec=dec_vol)
    np.savez(cache, **out)
    print(f"prep done {time.time()-t0:.1f}s: {len(up)/1e6:.1f}M vertices, "
          f"{len(idx)//2/1e6:.1f}M segments", flush=True)
    return out

def prepare_mesh(root, cache, thr=0.5, smooth=0.9):
    """Glass-brain surface: isosurface at the grey-matter/CSF boundary of the
    MNI template, ventricles filled so only the outer folded cortex remains.
    A larger smooth (mm) rounds off the folds."""
    if os.path.exists(cache):
        z = np.load(cache)
        return z["verts"], z["normals"], z["faces"]
    from skimage import measure
    t0 = time.time()
    d = os.path.join(root, "data", "mni_template")
    t1 = nib.load(os.path.join(d, "mni_icbm152_t1_tal_nlin_asym_09c.nii")).get_fdata().astype(np.float32)
    mk = nib.load(os.path.join(d, "mni_icbm152_t1_tal_nlin_asym_09c_mask.nii")).get_fdata().astype(np.float32)
    t1 = t1 / np.percentile(t1[mk > 0.5], 99.5)
    brain = ndimage.gaussian_filter(mk, 1.0) > 0.5
    tissue = (ndimage.gaussian_filter(t1, 0.6) > thr) & brain
    tissue = ndimage.binary_fill_holes(tissue)
    lab, n = ndimage.label(tissue)
    sizes = ndimage.sum(np.ones_like(lab), lab, range(1, n + 1))
    tissue = lab == (1 + int(np.argmax(sizes)))
    vol = ndimage.gaussian_filter(tissue.astype(np.float32), smooth)
    verts, faces, normals, _ = measure.marching_cubes(vol, 0.5, step_size=1)
    verts = (verts + np.array([-96.0, -132.0, -78.0])).astype(np.float32)
    np.savez(cache, verts=verts, normals=normals.astype(np.float32), faces=faces.astype(np.uint32))
    print(f"mesh: {len(verts)} verts, {len(faces)} tris in {time.time()-t0:.1f}s", flush=True)
    return verts, normals.astype(np.float32), faces.astype(np.uint32)

def build_firing(data, P):
    """Lay out neuron firing over one loop.

    Bursts happen at random times. Each has a centre at a random fiber end (where fibers
    meet the cortex); a share of the drawn fibers with an end near it fire, and their
    signal races from that end along the fiber. Each fiber holds up to two firings.
    Returns the per-vertex attribute (d_a, t_a, d_b, t_b) -- distance from the firing end
    and loop phase of the firing, t = -1 for none -- and the bursts (centres, times).
    """
    pos = data["pos"]
    nseg = np.diff(np.concatenate([[0], data["seg_cum"]]))
    ulen = (nseg + 1).astype(np.int64)
    start = np.concatenate([[0], np.cumsum(ulen)[:-1]])
    end = start + ulen - 1
    fire = np.zeros((len(pos), 4), np.float32)
    fire[:, 1] = fire[:, 3] = -1.0
    nb = int(round(P["fire_rate"] * P["loop_sec"]))
    if nb == 0 or P["fire_amp"] <= 0 and P["spark_amp"] <= 0:
        return fire, (np.zeros((0, 3), np.float32), np.zeros(0))
    seg = np.zeros(len(pos))
    seg[1:] = np.linalg.norm(np.diff(pos.astype(np.float64), axis=0), axis=1)
    seg[start] = 0.0
    cs = np.cumsum(seg)
    s_loc = cs - np.repeat(cs[start], ulen)          # distance from each fiber's first point
    L = s_loc[end]
    var = data["col"][start, 3] / 255.0
    drawn = np.nonzero(var < (P["keep_ghost"] if not P["slice_on"] else P["keep_slab"]))[0]
    rng = np.random.default_rng(P["fire_seed"])
    # evenly spread burst times (jittered) so there are no long gaps or pile-ups
    tb = (np.arange(nb) + rng.uniform(0.1, 0.9, nb)) / nb
    pS, pE = pos[start[drawn]], pos[end[drawn]]
    ends = np.concatenate([pS, pE])
    cen = ends[rng.integers(0, len(ends), nb)].astype(np.float32)
    nf = len(ulen)
    t_slot = np.full((nf, 2), -1.0)
    rev = np.zeros((nf, 2), bool)
    b_slot = np.full((nf, 2), -1)
    for k in range(nb):
        dS = np.linalg.norm(pS - cen[k], axis=1)
        dE = np.linalg.norm(pE - cen[k], axis=1)
        hit = (np.minimum(dS, dE) < P["fire_radius"]) & (rng.random(len(drawn)) < P["fire_join"])
        f = drawn[hit]
        t0 = (tb[k] + rng.uniform(0, P["fire_jitter"], len(f)) / P["loop_sec"]) % 1.0
        r = (dE < dS)[hit]
        for slot in (0, 1):
            free = t_slot[f, slot] < 0
            t_slot[f[free], slot] = t0[free]
            rev[f[free], slot] = r[free]
            b_slot[f[free], slot] = k
            f, t0, r = f[~free], t0[~free], r[~free]
    if P["pfc_on"] and P["pfc_drop"]:
        # the prefrontal cortex has its own firing: drop the bursts that start there,
        # leaving every other burst exactly as it was
        drop = pfc_mask(cen, P) > 0.5
        t_slot[np.isin(b_slot, np.nonzero(drop)[0])] = -1.0
        cen, tb = cen[~drop], tb[~drop]
        print(f"firing: {int(drop.sum())} bursts start in the prefrontal cortex, replaced", flush=True)
    Lv = np.repeat(L, ulen)
    for slot in (0, 1):
        rv = np.repeat(rev[:, slot], ulen)
        fire[:, 2 * slot] = np.where(rv, Lv - s_loc, s_loc)
        fire[:, 2 * slot + 1] = np.repeat(t_slot[:, slot], ulen)
    n1 = int((t_slot[:, 0] >= 0).sum())
    print(f"firing: {nb} bursts, {n1} fibers fire ({n1 / max(len(drawn), 1):.0%} of drawn), "
          f"{int((t_slot[:, 1] >= 0).sum())} twice", flush=True)
    return fire, (cen, tb)


def smooth(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def pfc_mask(p, P):
    """How much a point (MNI mm) lies in the prefrontal cortex: the frontal lobe in front
    of the premotor areas (y > ~pfc_y0), down to the orbital surface but not the temporal
    poles. Same formula as the fiber vertex shader."""
    p = np.asarray(p, np.float64)
    return (smooth(P["pfc_y0"] - P["pfc_w"], P["pfc_y0"] + P["pfc_w"], p[..., 1])
            * smooth(P["pfc_zcut"] - 4.0, P["pfc_zcut"] + 4.0, p[..., 2]))


PFC_MAX_CLUSTERS = 64


def build_pfc(data, P):
    """Denser fibers and sustained, fast firing in the prefrontal cortex.

    Extra fibers: fibers lying mostly in the prefrontal cortex are drawn up to pfc_keep
    (instead of keep_ghost); outside it they fade, so the rest of the brain is unchanged.
    Firing: the prefrontal fiber ends are grouped into small clusters. Each cluster fires
    over and over, a whole number of times per loop, and in each volley a random share of
    its fibers send a short, fast signal from their prefrontal end.
    Returns the per-vertex attribute (keep, d, cluster, fiber id) -- d = -1 for no firing --
    the per-cluster uniform (phase, volleys per loop, 0, 0), and (centres, phases, volleys).
    """
    pos = data["pos"]
    out = np.zeros((len(pos), 4), np.float32)
    out[:, 1] = -1.0
    clu = np.zeros((PFC_MAX_CLUSTERS, 4), np.float32)
    clu[:, 1] = 1.0
    if not P["pfc_on"]:
        return out, clu, None
    nseg = np.diff(np.concatenate([[0], data["seg_cum"]]))
    ulen = (nseg + 1).astype(np.int64)
    start = np.concatenate([[0], np.cumsum(ulen)[:-1]])
    end = start + ulen - 1
    nf = len(ulen)
    seg = np.zeros(len(pos))
    seg[1:] = np.linalg.norm(np.diff(pos.astype(np.float64), axis=0), axis=1)
    seg[start] = 0.0
    cs = np.cumsum(seg)
    s_loc = cs - np.repeat(cs[start], ulen)
    L = s_loc[end]
    fid = np.repeat(np.arange(nf), ulen)
    frac = np.bincount(fid, pfc_mask(pos, P) > 0.5, minlength=nf) / ulen
    var = data["col"][start, 3] / 255.0
    kp = np.where(frac >= P["pfc_min_frac"], P["pfc_keep"], 0.0)
    drawn = var < np.maximum(P["keep_ghost"], kp)
    extra = drawn & (var >= P["keep_ghost"])
    okS, okE = pfc_mask(pos[start], P) > 0.5, pfc_mask(pos[end], P) > 0.5
    rng = np.random.default_rng(P["pfc_seed"])
    useE = np.where(okS & okE, rng.random(nf) < 0.5, okE)
    ff = np.nonzero(drawn & (okS | okE))[0]
    pend = np.where(useE[ff, None], pos[end[ff]], pos[start[ff]]).astype(np.float64)
    # small k-means (k-means++ start) over the firing ends
    K = int(min(P["pfc_clusters"], PFC_MAX_CLUSTERS, len(ff)))
    cen = [pend[rng.integers(len(pend))]]
    for _ in range(K - 1):
        d2 = np.min([((pend - c) ** 2).sum(1) for c in cen], axis=0)
        cen.append(pend[rng.choice(len(pend), p=d2 / d2.sum())])
    cen = np.array(cen)
    for _ in range(25):
        lab = np.argmin(((pend[:, None, :] - cen[None]) ** 2).sum(2), axis=1)
        cen = np.array([pend[lab == k].mean(0) if np.any(lab == k) else cen[k] for k in range(K)])
    lab = np.argmin(((pend[:, None, :] - cen[None]) ** 2).sum(2), axis=1)
    n = np.maximum(1.0, np.round(P["loop_sec"] / rng.uniform(*P["pfc_period"], K)))
    ph = rng.uniform(0.0, 1.0, K)
    clu[:K, 0], clu[:K, 1] = ph, n
    cl_f = np.zeros(nf, np.int64); cl_f[ff] = lab
    on = np.zeros(nf, bool); on[ff] = True
    d = np.where(np.repeat(useE, ulen), np.repeat(L, ulen) - s_loc, s_loc)
    out[:, 0] = np.repeat(kp, ulen)
    out[:, 1] = np.where(np.repeat(on, ulen), d, -1.0)
    out[:, 2] = np.repeat(cl_f, ulen)
    out[:, 3] = fid
    print(f"prefrontal: {int(extra.sum())} extra fibers (+{extra.sum() / max(((var < P['keep_ghost']) & (frac >= P['pfc_min_frac'])).sum(), 1):.0%}), "
          f"{len(ff)} fibers fire in {K} clusters, "
          f"{(n / P['loop_sec']).sum():.0f} volleys/s", flush=True)
    return out, clu, (cen.astype(np.float32), ph, n)


# ---------------------------------------------------------------- shaders

FIBER_VS = """
#version 410
uniform mat4 mvp;
uniform float pfc_y0, pfc_w, pfc_zcut;
in vec3 in_pos; in vec4 in_col; in float in_arc; in vec4 in_fire; in vec4 in_pfc;
out vec3 v_col; out float v_z; out float v_arc; out float v_var; out vec4 v_fire;
out vec4 v_pfc; out float v_m;
void main(){
  gl_Position = mvp * vec4(in_pos, 1.0);
  v_col = in_col.rgb; v_var = in_col.a; v_z = in_pos.z; v_arc = in_arc; v_fire = in_fire;
  v_pfc = in_pfc;
  // prefrontal cortex weight (same formula as pfc_mask in Python)
  v_m = smoothstep(pfc_y0 - pfc_w, pfc_y0 + pfc_w, in_pos.y)
      * smoothstep(pfc_zcut - 4.0, pfc_zcut + 4.0, in_pos.z);
}
"""

FIBER_FS = """
#version 410
uniform float side, slice_z;
uniform float ghost, slab_amp, slab_lambda, hi_amp, hi_sigma;
uniform float pulse_amp, pulse_wl, pulse_phase, pulse_sharp;
uniform float sat_pow, gain, keep_ghost, keep_slab;
uniform vec3 tint;
uniform float gold, gold_gain; uniform vec3 gold_lo, gold_hi;
uniform float t_loop, loop_sec, fire_speed, fire_tail, fire_life, fire_amp;
uniform float spark_amp, spark_len, spark_decay, fire_white; uniform vec3 fire_col;
uniform float pfc_speed, pfc_tail, pfc_life, pfc_amp, pfc_spark_amp, pfc_spark_len, pfc_spark_decay;
uniform float pfc_join, pfc_jitter; uniform vec4 pfc_clu[64];
in vec3 v_col; in float v_z; in float v_arc; in float v_var; in vec4 v_fire;
in vec4 v_pfc; in float v_m;
out vec4 frag;
uint hsh(uint x){
  x ^= x >> 16u; x *= 0x7feb352du; x ^= x >> 15u; x *= 0x846ca68bu; x ^= x >> 16u;
  return x;
}
float h01(uint x){ return float(hsh(x) >> 8u) / 16777216.0; }
// Prefrontal firing: the fiber's cluster fires n volleys per loop; in each volley this fiber
// joins at random and sends a short, fast signal from its prefrontal end (d = distance).
float pfc_fire(){
  if (v_pfc.y < 0.0) return 0.0;
  vec4 cl = pfc_clu[int(v_pfc.z + 0.5)];
  float n = cl.y;
  float per = loop_sec / n;                            // seconds between volleys
  float u = t_loop * n + cl.x;
  float k0 = floor(u);
  uint fs = uint(v_pfc.w + 0.5);
  float F = 0.0;
  for (int j = 0; j < 2; j++) {                        // this volley and the one before
    float k = k0 - float(j);
    uint kc = uint(mod(k, n) + 0.5);                   // volley number within the loop
    uint s = hsh(fs * 0x9e3779b1u + kc * 0x85ebca6bu);
    if (h01(s) > pfc_join) continue;
    float dt = (u - k) * per - h01(s ^ 0x68e31da4u) * pfc_jitter;
    if (dt < 0.0) continue;
    float x = pfc_speed * dt - v_pfc.y;
    float comet = (x >= 0.0) ? exp(-x / pfc_tail) : exp(x / 1.0);
    comet *= exp(-dt / pfc_life);
    float spark = exp(-v_pfc.y / pfc_spark_len) * exp(-dt / pfc_spark_decay);
    F += pfc_amp * comet + pfc_spark_amp * spark;
  }
  return F * v_m;
}
// One firing: a bright signal that starts at the fiber end inside the firing region
// (d = distance along the fiber from that end) at loop phase t0 and races along it.
float fire1(float d, float t0){
  if (t0 < 0.0) return 0.0;
  float dt = fract(t_loop - t0) * loop_sec;           // seconds since it fired (periodic)
  float x = fire_speed * dt - d;                       // distance behind the signal's head
  float comet = (x >= 0.0) ? exp(-x / fire_tail) : exp(x / 1.2);
  comet *= exp(-dt / fire_life);
  float spark = exp(-d / spark_len) * exp(-dt / spark_decay);
  return fire_amp * comet + spark_amp * spark;
}
void main(){
  float dz = v_z - slice_z;
  if (dz * side < 0.0) discard;
  float a = abs(dz);
  // extra prefrontal fibers (keep_ghost <= var < v_pfc.x) fade out at the region's edge
  float g = (v_var < keep_ghost) ? ghost : ((v_var < v_pfc.x) ? ghost * v_m : 0.0);
  float sl = (v_var < keep_slab) ? 1.0 : 0.0;
  float I = g + sl * (slab_amp * exp(-a / slab_lambda)
          + hi_amp * exp(-(a * a) / (hi_sigma * hi_sigma)));
  if (I <= 0.0) discard;
  float p = 0.5 + 0.5 * sin(6.2831853 * (v_arc / pulse_wl - pulse_phase));
  p = pow(max(p, 1e-5), pulse_sharp);
  float vv = fract(v_var * 7.31);
  I *= (1.0 + pulse_amp * p) * (0.55 + 0.9 * vv);
  vec3 c = v_col / max(max(v_col.r, v_col.g), max(v_col.b, 1e-3));
  c = pow(max(c, vec3(1e-5)), vec3(sat_pow)) * tint;
  // gold palette: direction picks the shade (vertical = pale gold, horizontal = deep gold)
  vec3 dir = v_col / max(length(v_col), 1e-3);
  float f = clamp(dir.z * 0.75 + 0.25 * vv, 0.0, 1.0);
  c = mix(c, mix(gold_lo, gold_hi, f) * gold_gain, gold);
  float F = fire1(v_fire.x, v_fire.y) + fire1(v_fire.z, v_fire.w);
  F += pfc_fire();
  vec3 fc = mix(c, fire_col, fire_white);               // firing turns the fiber whiter
  frag = vec4((c * I + fc * F) * gain, 1.0);
}
"""

SLICE_VS = """
#version 410
uniform mat4 mvp; uniform float slice_z;
in vec2 in_xy; out vec3 w;
void main(){ w = vec3(in_xy, slice_z); gl_Position = mvp * vec4(w, 1.0); }
"""

SLICE_FS = """
#version 410
uniform sampler3D t1, mk, dec;
uniform vec3 vol_origin, vol_size;
uniform float opacity, gamma, lo, hi, dec_mix, dec_gain, dec_sat, anat_gain, rim_e;
uniform vec3 anat_tint, rim_col; uniform float rim_amp;
uniform vec3 ring_col; uniform float ring_amp, ring_r, ring_w; uniform vec2 ring_c;
uniform float gold; uniform vec3 gold_lo, gold_hi;
in vec3 w; out vec4 frag;
vec3 tc(vec3 p){ return (p - vol_origin + 0.5) / vol_size; }
void main(){
  vec3 c = tc(w);
  float g = texture(t1, c).r;
  float m = texture(mk, c).r;
  vec4 d = texture(dec, c);
  float gg = clamp((g - lo) / (hi - lo), 0.0, 1.0);
  gg = pow(max(gg, 1e-5), gamma);
  vec3 anat = gg * anat_tint * anat_gain;
  vec3 dc = d.rgb / max(max(d.r, d.g), max(d.b, 1e-3));
  dc = pow(max(dc, vec3(1e-5)), vec3(dec_sat));
  vec3 dn = d.rgb / max(length(d.rgb), 1e-3);
  dc = mix(dc, mix(gold_lo, gold_hi, clamp(dn.z, 0.0, 1.0)), gold);
  float wm = smoothstep(0.08, 0.55, d.a);
  vec3 col = mix(anat, dc * (0.35 + 0.65 * gg) * dec_gain, wm * dec_mix);
  float alpha = smoothstep(0.25, 0.75, m) * opacity;
  // rim glow along the brain outline in this plane
  float e = rim_e;
  float gx = texture(mk, tc(w + vec3(e,0,0))).r - texture(mk, tc(w - vec3(e,0,0))).r;
  float gy = texture(mk, tc(w + vec3(0,e,0))).r - texture(mk, tc(w - vec3(0,e,0))).r;
  float rim = clamp(length(vec2(gx, gy)) * 1.2, 0.0, 1.0);
  vec3 add = rim_col * rim * rim_amp;
  // faint scanner ring in the slice plane
  float r = length(w.xy - ring_c);
  float rr = (r - ring_r) / ring_w;
  add += ring_col * ring_amp * exp(-rr * rr);
  frag = vec4(col * alpha + add, alpha);
}
"""

GLASS_VS = """
#version 410
uniform mat4 mvp;
in vec3 in_pos; in vec3 in_nrm;
out vec3 w; out vec3 n;
void main(){ w = in_pos; n = in_nrm; gl_Position = mvp * vec4(in_pos, 1.0); }
"""

GLASS_FS = """
#version 410
uniform vec3 eye, tint, scan_col;
uniform float side, slice_z, base, fres_amp, fres_pow;
uniform float scan_amp, scan_sigma, halo_amp, halo_sigma;
uniform vec4 bursts[8]; uniform vec3 burst_col; uniform float burst_amp, burst_sigma;
uniform vec4 pbursts[16]; uniform float pburst_amp, pburst_sigma;
in vec3 w; in vec3 n; out vec4 frag;
void main(){
  float dz = w.z - slice_z;
  if (dz * side < 0.0) discard;
  vec3 V = normalize(eye - w);
  float c = abs(dot(normalize(n), V));
  float fres = pow(max(1.0 - c, 1e-4), fres_pow);
  vec3 col = tint * (base + fres_amp * fres);
  float a = abs(dz);
  float scan = scan_amp * exp(-(a * a) / (scan_sigma * scan_sigma)) + halo_amp * exp(-a / halo_sigma);
  col += scan_col * scan * (0.4 + 0.6 * fres);
  float gb = 0.0;
  for (int i = 0; i < 8; i++) {
    vec3 dd = w - bursts[i].xyz;
    gb += bursts[i].w * exp(-dot(dd, dd) / (burst_sigma * burst_sigma));
  }
  col += burst_col * burst_amp * gb * (0.35 + 0.65 * fres);
  float gq = 0.0;                                       // prefrontal volleys
  for (int i = 0; i < 16; i++) {
    vec3 dd = w - pbursts[i].xyz;
    gq += pbursts[i].w * exp(-dot(dd, dd) / (pburst_sigma * pburst_sigma));
  }
  col += burst_col * pburst_amp * gq * (0.35 + 0.65 * fres);
  frag = vec4(col, 1.0);
}
"""

# Outline: the brain surface drawn into its own buffer (depth-tested, front surface only).
# r = fold contours, g = coverage (1 inside the silhouette), b = firing glow on the surface.
OUTLINE_FS = """
#version 410
uniform vec3 eye; uniform float cont_lo, cont_hi;
uniform vec4 bursts[8]; uniform float burst_sigma;
uniform vec4 pbursts[16]; uniform float pburst_sigma, pburst_w;
in vec3 w; in vec3 n; out vec4 frag;
void main(){
  vec3 V = normalize(eye - w);
  float e = 1.0 - abs(dot(normalize(n), V));
  float aa = fwidth(e);
  float cont = smoothstep(cont_lo - aa, cont_hi + aa, e);
  float gb = 0.0;
  for (int i = 0; i < 8; i++) {
    vec3 dd = w - bursts[i].xyz;
    gb += bursts[i].w * exp(-dot(dd, dd) / (burst_sigma * burst_sigma));
  }
  for (int i = 0; i < 16; i++) {
    vec3 dd = w - pbursts[i].xyz;
    gb += pburst_w * pbursts[i].w * exp(-dot(dd, dd) / (pburst_sigma * pburst_sigma));
  }
  frag = vec4(cont, 1.0, gb, 1.0);
}
"""

FS_VS = """
#version 410
in vec2 in_pos; out vec2 uv;
void main(){ uv = in_pos * 0.5 + 0.5; gl_Position = vec4(in_pos, 0.0, 1.0); }
"""

DOWN_FS = """
#version 410
uniform sampler2D src; uniform vec2 texel; uniform float threshold; uniform int first;
in vec2 uv; out vec4 frag;
void main(){
  vec3 a = texture(src, uv + texel * vec2(-1.0, -1.0)).rgb;
  vec3 b = texture(src, uv + texel * vec2( 1.0, -1.0)).rgb;
  vec3 c = texture(src, uv + texel * vec2(-1.0,  1.0)).rgb;
  vec3 d = texture(src, uv + texel * vec2( 1.0,  1.0)).rgb;
  vec3 e = texture(src, uv).rgb;
  vec3 col = (a + b + c + d) * 0.125 + e * 0.5;
  if (first == 1) {
    float l = max(col.r, max(col.g, col.b));
    col *= max(l - threshold, 0.0) / max(l, 1e-4);
  }
  frag = vec4(col, 1.0);
}
"""

UP_FS = """
#version 410
uniform sampler2D src; uniform vec2 texel; uniform float weight;
in vec2 uv; out vec4 frag;
void main(){
  vec3 s = vec3(0.0);
  s += texture(src, uv + texel * vec2(-1,-1)).rgb;
  s += texture(src, uv + texel * vec2( 0,-1)).rgb * 2.0;
  s += texture(src, uv + texel * vec2( 1,-1)).rgb;
  s += texture(src, uv + texel * vec2(-1, 0)).rgb * 2.0;
  s += texture(src, uv).rgb * 4.0;
  s += texture(src, uv + texel * vec2( 1, 0)).rgb * 2.0;
  s += texture(src, uv + texel * vec2(-1, 1)).rgb;
  s += texture(src, uv + texel * vec2( 0, 1)).rgb * 2.0;
  s += texture(src, uv + texel * vec2( 1, 1)).rgb;
  frag = vec4(s / 16.0 * weight, 1.0);
}
"""

# separable gaussian of the outline buffer's coverage (g) and glow (b) -> (r, g)
OLBLUR_FS = """
#version 410
uniform sampler2D src; uniform vec2 step_px; uniform float sigma; uniform int taps; uniform int first;
in vec2 uv; out vec4 frag;
void main(){
  vec2 s = vec2(0.0); float ws = 0.0;
  for (int i = -taps; i <= taps; i++) {
    float wg = exp(-0.5 * float(i * i) / (sigma * sigma));
    vec4 t = texture(src, uv + step_px * float(i));
    s += wg * ((first == 1) ? t.gb : t.rg);
    ws += wg;
  }
  frag = vec4(s / ws, 0.0, 1.0);
}
"""

# adds the outline into the HDR scene: a thin line where the blurred coverage crosses 0.5
OLCOMP_FS = """
#version 410
uniform sampler2D ol, olb;
uniform vec3 line_col, cont_col; uniform float line_amp, line_p, cont_amp, fill_amp, glow_amp, fire_boost;
in vec2 uv; out vec4 frag;
void main(){
  vec4 o = texture(ol, uv);
  vec2 b = texture(olb, uv).rg;                  // blurred coverage, blurred firing glow
  // 1 on the edge (coverage 0.5), falling smoothly to exactly 0 inside and outside
  float line = pow(clamp(4.0 * b.r * (1.0 - b.r), 0.0, 1.0), line_p);
  vec3 col = line_col * (line_amp * line * (1.0 + fire_boost * b.g)
                         + fill_amp * o.g + glow_amp * o.b)
            + cont_col * cont_amp * o.r * (1.0 + fire_boost * o.b);
  frag = vec4(col, 1.0);
}
"""

COMP_FS = """
#version 410
uniform sampler2D hdr, bloom;
uniform vec2 res; uniform float exposure, bloom_strength, vignette, hue_keep;
uniform vec3 bg_center, bg_edge;
in vec2 uv; out vec4 frag;
vec3 aces(vec3 x){
  const float a = 2.51, b = 0.03, c = 2.43, d = 0.59, e = 0.14;
  return clamp((x * (a * x + b)) / (x * (c * x + d) + e), 0.0, 1.0);
}
void main(){
  vec2 q = vec2(uv.x, 1.0 - uv.y);           // flip so readback is top-down
  vec3 h = texture(hdr, q).rgb;
  vec3 b = texture(bloom, q).rgb;
  vec2 p = (q - 0.5) * vec2(res.x / res.y, 1.0);
  float r = length(p);
  vec3 bg = mix(bg_center, bg_edge, smoothstep(0.0, 1.0, r));
  vec3 col = (h + b * bloom_strength) * exposure;
  float L = max(max(col.r, col.g), max(col.b, 1e-5));
  vec3 hp = col * (aces(vec3(L)).r / L);      // hue-preserving: keeps dense fibers colourful
  col = mix(aces(col), hp, hue_keep) + bg;
  col *= 1.0 - vignette * smoothstep(0.45, 1.15, r);
  col = pow(clamp(col, vec3(1e-6), vec3(1.0)), vec3(1.0 / 2.2));
  float n = fract(sin(dot(gl_FragCoord.xy, vec2(12.9898, 78.233))) * 43758.5453);
  col += (n - 0.5) / 255.0 * step(2.0 / 255.0, max(col.r, max(col.g, col.b)));
  frag = vec4(col, 1.0);
}
"""

# ---------------------------------------------------------------- camera

def perspective(fovy_deg, aspect, near, far):
    f = 1.0 / math.tan(math.radians(fovy_deg) / 2)
    m = np.zeros((4, 4))
    m[0, 0] = f / aspect; m[1, 1] = f
    m[2, 2] = (far + near) / (near - far); m[2, 3] = 2 * far * near / (near - far)
    m[3, 2] = -1
    return m


def look_at(eye, target, up):
    f = target - eye; f /= np.linalg.norm(f)
    s = np.cross(f, up); s /= np.linalg.norm(s)
    u = np.cross(s, f)
    m = np.eye(4)
    m[0, :3] = s; m[1, :3] = u; m[2, :3] = -f
    m[:3, 3] = -m[:3, :3] @ eye
    return m

# ---------------------------------------------------------------- renderer

class Renderer:
    def __init__(self, data, W, H, samples, P, mesh=None, ol_mesh=None):
        self.W, self.H, self.P = W, H, P
        ctx = self.ctx = moderngl.create_standalone_context(require=410)
        self.fiber_prog = ctx.program(vertex_shader=FIBER_VS, fragment_shader=FIBER_FS)
        self.slice_prog = ctx.program(vertex_shader=SLICE_VS, fragment_shader=SLICE_FS)
        self.glass_prog = ctx.program(vertex_shader=GLASS_VS, fragment_shader=GLASS_FS)
        self.glass_vao = None
        if mesh is not None:
            mv, mn, mf = mesh
            self.glass_vao = ctx.vertex_array(
                self.glass_prog,
                [(ctx.buffer(mv.astype("f4").tobytes()), "3f", "in_pos"),
                 (ctx.buffer(mn.astype("f4").tobytes()), "3f", "in_nrm")],
                index_buffer=ctx.buffer(mf.astype(np.uint32).tobytes()), index_element_size=4)
        self.down_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=DOWN_FS)
        self.up_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=UP_FS)
        self.comp_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=COMP_FS)

        vbo_pos = ctx.buffer(data["pos"].tobytes())
        vbo_col = ctx.buffer(data["col"].tobytes())
        vbo_arc = ctx.buffer(data["arc"].tobytes())
        ibo = ctx.buffer(data["idx"].astype(np.uint32).tobytes())
        self.n_idx = len(data["idx"])
        self.seg_cum = data["seg_cum"]
        fire, self.bursts = build_firing(data, P)
        vbo_fire = ctx.buffer(fire.tobytes())
        pfc, self.pfc_clu, self.pfc = build_pfc(data, P)
        vbo_pfc = ctx.buffer(pfc.tobytes())
        self.fiber_vao = ctx.vertex_array(
            self.fiber_prog,
            [(vbo_pos, "3f", "in_pos"), (vbo_col, "4f1", "in_col"), (vbo_arc, "f", "in_arc"),
             (vbo_fire, "4f", "in_fire"), (vbo_pfc, "4f", "in_pfc")],
            index_buffer=ibo, index_element_size=4)

        quad = np.array([-140, -160, 140, -160, -140, 130, 140, 130], np.float32)
        self.slice_vao = ctx.vertex_array(self.slice_prog, [(ctx.buffer(quad.tobytes()), "2f", "in_xy")])
        tri = np.array([-1, -1, 3, -1, -1, 3], np.float32)
        tri_buf = ctx.buffer(tri.tobytes())
        fs_progs = [self.down_prog, self.up_prog, self.comp_prog]
        self.ol_vao = None
        if ol_mesh is not None:
            self.ol_prog = ctx.program(vertex_shader=GLASS_VS, fragment_shader=OUTLINE_FS)
            mv, mn, mf = ol_mesh
            self.ol_vao = ctx.vertex_array(
                self.ol_prog,
                [(ctx.buffer(mv.astype("f4").tobytes()), "3f", "in_pos"),
                 (ctx.buffer(mn.astype("f4").tobytes()), "3f", "in_nrm")],
                index_buffer=ctx.buffer(mf.astype(np.uint32).tobytes()), index_element_size=4)
            self.olblur_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=OLBLUR_FS)
            self.olcomp_prog = ctx.program(vertex_shader=FS_VS, fragment_shader=OLCOMP_FS)
            fs_progs += [self.olblur_prog, self.olcomp_prog]
            ols = max(1, min(samples, 4))
            self.ol_fbo = ctx.framebuffer(
                color_attachments=[ctx.renderbuffer((W, H), 4, samples=ols, dtype="f2")],
                depth_attachment=ctx.depth_renderbuffer((W, H), samples=ols))
            def tex2():
                t = ctx.texture((W, H), 4, dtype="f2")
                t.filter = (moderngl.LINEAR, moderngl.LINEAR)
                t.repeat_x = t.repeat_y = False
                return t, ctx.framebuffer(color_attachments=[t])
            self.ol_tex, self.ol_tfbo = tex2()
            self.olb = [tex2(), tex2()]
        self.fs = {p: ctx.vertex_array(p, [(tri_buf, "2f", "in_pos")]) for p in fs_progs}

        def tex3d(vol, comps):
            v = np.ascontiguousarray(vol.transpose(2, 1, 0, *range(3, vol.ndim)), dtype=np.float32)
            t = ctx.texture3d(vol.shape[:3], comps, v.tobytes(), dtype="f4")
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            t.repeat_x = t.repeat_y = t.repeat_z = False
            return t
        self.t1_tex = tex3d(data["t1"], 1)
        self.mk_tex = tex3d(ndimage.gaussian_filter(data["mask"].astype(np.float32), 1.0), 1)
        self.dec_tex = tex3d(data["dec"], 4)

        self.msaa_fbo = ctx.framebuffer(color_attachments=[ctx.renderbuffer((W, H), 4, samples=samples, dtype="f2")])
        self.hdr_tex = ctx.texture((W, H), 4, dtype="f2")
        self.hdr_tex.filter = (moderngl.LINEAR, moderngl.LINEAR)
        self.hdr_fbo = ctx.framebuffer(color_attachments=[self.hdr_tex])
        self.levels = []
        w, h = W, H
        for _ in range(7):
            w, h = max(w // 2, 1), max(h // 2, 1)
            t = ctx.texture((w, h), 4, dtype="f2")
            t.filter = (moderngl.LINEAR, moderngl.LINEAR)
            t.repeat_x = t.repeat_y = False
            self.levels.append((t, ctx.framebuffer(color_attachments=[t])))
        self.out_tex = ctx.texture((W, H), 4)
        self.out_fbo = ctx.framebuffer(color_attachments=[self.out_tex])

    def set(self, prog, **kw):
        for k, v in kw.items():
            try:
                u = prog[k]
            except KeyError:
                continue  # uniform optimised away
            u.value = v

    def frame(self, t01):
        """Render the frame at loop phase t01 in [0,1) and return RGB bytes."""
        P, ctx = self.P, self.ctx
        tau = 2 * math.pi * t01
        az = math.radians(P["az0"]) + tau * P["az_turns"]
        el = math.radians(P["el"] + P["el_amp"] * math.sin(tau * 2))
        target = np.array(P["target"], float)
        eye = target + P["dist"] * np.array([math.cos(el) * math.sin(az),
                                             -math.cos(el) * math.cos(az),
                                             math.sin(el)])
        V = look_at(eye, target, np.array([0.0, 0.0, 1.0]))
        Pm = perspective(P["fov"], self.W / self.H, 50.0, 3000.0)
        M = Pm @ V
        # screen offset so the brain sits slightly right of icons, etc.
        Sh = np.eye(4); Sh[0, 3] = P["shift_x"]; Sh[1, 3] = P["shift_y"]
        mvp = (Sh @ M).T.astype("f4").tobytes()
        slice_on = P["slice_on"]
        # with no slice, put the cut far below the brain so every fiber and the whole glass draw
        sz = (P["slice_mid"] + P["slice_amp"] * math.sin(tau * P["slice_cycles"] + P["slice_phase"])
              if slice_on else -1.0e4)

        self.msaa_fbo.use()
        self.msaa_fbo.clear(0, 0, 0, 0)
        ctx.disable(moderngl.DEPTH_TEST | moderngl.CULL_FACE)
        ctx.enable(moderngl.BLEND)

        fp = self.fiber_prog
        fp["mvp"].write(mvp)
        self.set(fp, slice_z=sz, slab_lambda=P["slab_lambda"], hi_sigma=P["hi_sigma"],
                 pulse_wl=P["pulse_wl"], pulse_phase=t01 * P["pulse_cycles"],
                 pulse_sharp=P["pulse_sharp"], sat_pow=P["sat_pow"], tint=tuple(P["fiber_tint"]),
                 keep_ghost=P["keep_ghost"], keep_slab=P["keep_slab"],
                 gold=P["gold"], gold_gain=P["gold_gain"],
                 gold_lo=tuple(P["gold_lo"]), gold_hi=tuple(P["gold_hi"]),
                 t_loop=t01, loop_sec=P["loop_sec"], fire_speed=P["fire_speed"],
                 fire_tail=P["fire_tail"], fire_life=P["fire_life"], fire_amp=P["fire_amp"],
                 spark_amp=P["spark_amp"], spark_len=P["spark_len"], spark_decay=P["spark_decay"],
                 fire_white=P["fire_white"], fire_col=tuple(P["fire_col"]),
                 pfc_y0=P["pfc_y0"], pfc_w=P["pfc_w"], pfc_zcut=P["pfc_zcut"],
                 pfc_speed=P["pfc_speed"], pfc_tail=P["pfc_tail"], pfc_life=P["pfc_life"],
                 pfc_amp=P["pfc_amp"], pfc_spark_amp=P["pfc_spark_amp"],
                 pfc_spark_len=P["pfc_spark_len"], pfc_spark_decay=P["pfc_spark_decay"],
                 pfc_join=P["pfc_join"], pfc_jitter=P["pfc_jitter"])
        try:
            fp["pfc_clu"].write(self.pfc_clu.tobytes())
        except KeyError:
            pass

        def fibers(side, ghost, slab, hi, pulse, gain):
            self.set(fp, side=side, ghost=ghost, slab_amp=slab, hi_amp=hi, pulse_amp=pulse, gain=gain)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            self.fiber_vao.render(moderngl.LINES)

        # below the slice (seen through the semi-opaque slice)
        rs = self.H / 1080.0  # lines are 1px: keep total light constant across resolutions
        if slice_on:
            fibers(-1.0, P["ghost_below"], P["slab_below"], P["hi_amp"], P["pulse_amp"], P["gain"] * rs)

        gp = self.glass_prog
        gp["mvp"].write(mvp)
        self.set(gp, eye=tuple(float(x) for x in eye), slice_z=sz, tint=tuple(P["glass_tint"]),
                 scan_col=tuple(P["scan_col"]), base=P["glass_base"], fres_amp=P["glass_fres"],
                 fres_pow=P["glass_fres_pow"], scan_amp=P["scan_amp"], scan_sigma=P["scan_sigma"],
                 halo_amp=P["halo_amp"], halo_sigma=P["halo_sigma"],
                 burst_col=tuple(P["fire_col"]), burst_amp=P["glass_fire_amp"],
                 burst_sigma=P["glass_fire_sigma"],
                 pburst_amp=P["glass_pfc_amp"], pburst_sigma=P["glass_pfc_sigma"])
        # strongest firing regions right now light the glass around them
        b = np.zeros((8, 4), np.float32)
        if len(self.bursts) and P["glass_fire_amp"] > 0:
            cen, tb = self.bursts
            dt = ((t01 - tb) % 1.0) * P["loop_sec"]
            st = (1.0 - np.exp(-dt / 0.04)) * np.exp(-dt / P["glass_fire_decay"])
            top = np.argsort(st)[-8:]
            b[:len(top), :3] = cen[top]
            b[:len(top), 3] = st[top]
        gp["bursts"].write(b.tobytes())
        # prefrontal volleys light the glass faintly and often
        pb = np.zeros((16, 4), np.float32)
        if self.pfc is not None and P["glass_pfc_amp"] > 0:
            cen, ph, nv = self.pfc
            u = t01 * nv + ph
            dt = (u - np.floor(u)) * P["loop_sec"] / nv
            st = (1.0 - np.exp(-dt / 0.03)) * np.exp(-dt / P["glass_pfc_decay"])
            top = np.argsort(st)[-16:]
            pb[:len(top), :3] = cen[top]
            pb[:len(top), 3] = st[top]
        gp["pbursts"].write(pb.tobytes())

        def glass(side):
            if self.glass_vao is None or not P["glass_on"]:
                return
            self.set(gp, side=side)
            ctx.blend_func = moderngl.ONE, moderngl.ONE
            self.glass_vao.render(moderngl.TRIANGLES)

        if slice_on:
            glass(-1.0)
            self.draw_slice(mvp, sz)
        # above the slice (everything, when there is no slice)
        fibers(1.0, P["ghost_above"], P["slab_above"], P["hi_amp"], P["pulse_amp"], P["gain"] * rs)
        glass(1.0)
        if self.ol_vao is not None and P["outline_on"]:
            self.draw_outline(mvp, eye, b, pb)
        self.post()
        return self.out_fbo.read(components=3, alignment=1)

    def draw_outline(self, mvp, eye, b, pb):
        """A thin line along the brain's silhouette (plus optional fold lines and fill),
        brightening near firing. Added into the HDR scene so it gets the same bloom."""
        P, ctx, W, H = self.P, self.ctx, self.W, self.H
        op = self.ol_prog
        self.ol_fbo.use()
        self.ol_fbo.clear(0.0, 0.0, 0.0, 0.0, depth=1.0)
        ctx.disable(moderngl.BLEND)
        ctx.enable(moderngl.DEPTH_TEST)
        op["mvp"].write(mvp)
        self.set(op, eye=tuple(float(x) for x in eye), cont_lo=P["ol_cont_lo"], cont_hi=P["ol_cont_hi"],
                 burst_sigma=P["glass_fire_sigma"], pburst_sigma=P["glass_pfc_sigma"],
                 pburst_w=P["glass_pfc_amp"] / max(P["glass_fire_amp"], 1e-6))
        op["bursts"].write(b.tobytes())
        op["pbursts"].write(pb.tobytes())
        self.ol_vao.render(moderngl.TRIANGLES)
        ctx.disable(moderngl.DEPTH_TEST)
        ctx.copy_framebuffer(self.ol_tfbo, self.ol_fbo)
        sig = P["ol_sigma"] * H / 1080.0
        taps = int(math.ceil(3.0 * sig))
        bp = self.olblur_prog
        for i, (src, dst, step) in enumerate([(self.ol_tex, self.olb[0], (1.0 / W, 0.0)),
                                              (self.olb[0][0], self.olb[1], (0.0, 1.0 / H))]):
            dst[1].use()
            src.use(0)
            self.set(bp, src=0, step_px=step, sigma=sig, taps=taps, first=1 if i == 0 else 0)
            self.fs[bp].render(moderngl.TRIANGLES)
        self.msaa_fbo.use()
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE
        self.ol_tex.use(0)
        self.olb[1][0].use(1)
        cp = self.olcomp_prog
        self.set(cp, ol=0, olb=1, line_col=tuple(P["ol_col"]), cont_col=tuple(P["ol_cont_col"]), line_amp=P["ol_line_amp"],
                 line_p=P["ol_line_p"], cont_amp=P["ol_cont_amp"], fill_amp=P["ol_fill_amp"],
                 glow_amp=P["ol_glow_amp"], fire_boost=P["ol_fire_boost"])
        self.fs[cp].render(moderngl.TRIANGLES)

    def draw_slice(self, mvp, sz):
        P, ctx = self.P, self.ctx
        sp = self.slice_prog
        sp["mvp"].write(mvp)
        self.t1_tex.use(0); self.mk_tex.use(1); self.dec_tex.use(2)
        self.set(sp, t1=0, mk=1, dec=2, slice_z=sz,
                 vol_origin=(-96.0, -132.0, -78.0), vol_size=(193.0, 229.0, 193.0),
                 opacity=P["slice_opacity"], anat_gain=P["anat_gain"], rim_e=P["rim_e"], gamma=P["anat_gamma"], lo=P["anat_lo"], hi=P["anat_hi"],
                 dec_mix=P["dec_mix"], dec_gain=P["dec_gain"], dec_sat=P["dec_sat"],
                 anat_tint=tuple(P["anat_tint"]), rim_col=tuple(P["rim_col"]), rim_amp=P["rim_amp"],
                 ring_col=tuple(P["ring_col"]), ring_amp=P["ring_amp"], ring_r=P["ring_r"],
                 ring_w=P["ring_w"], ring_c=tuple(P["target"][:2]),
                 gold=P["gold"], gold_lo=tuple(P["gold_lo"]), gold_hi=tuple(P["gold_hi"]))
        ctx.blend_func = moderngl.ONE, moderngl.ONE_MINUS_SRC_ALPHA
        self.slice_vao.render(moderngl.TRIANGLE_STRIP)

    def post(self):
        P, ctx = self.P, self.ctx
        ctx.copy_framebuffer(self.hdr_fbo, self.msaa_fbo)

        # bloom: downsample chain then tent upsample
        ctx.disable(moderngl.BLEND)
        src = self.hdr_tex
        for i, (t, fbo) in enumerate(self.levels):
            fbo.use()
            src.use(0)
            self.set(self.down_prog, src=0, texel=(1.0 / src.width, 1.0 / src.height),
                     threshold=P["bloom_threshold"], first=1 if i == 0 else 0)
            self.fs[self.down_prog].render(moderngl.TRIANGLES)
            src = t
        ctx.enable(moderngl.BLEND)
        ctx.blend_func = moderngl.ONE, moderngl.ONE
        for i in range(len(self.levels) - 2, -1, -1):
            t, fbo = self.levels[i]
            fbo.use()
            lo = self.levels[i + 1][0]
            lo.use(0)
            self.set(self.up_prog, src=0, texel=(1.0 / lo.width, 1.0 / lo.height), weight=1.0)
            self.fs[self.up_prog].render(moderngl.TRIANGLES)
        ctx.disable(moderngl.BLEND)

        self.out_fbo.use()
        self.hdr_tex.use(0); self.levels[0][0].use(1)
        self.set(self.comp_prog, hdr=0, bloom=1, res=(float(self.W), float(self.H)),
                 exposure=P["exposure"], bloom_strength=P["bloom_strength"], vignette=P["vignette"],
                 hue_keep=P["hue_keep"],
                 bg_center=tuple(P["bg_center"]), bg_edge=tuple(P["bg_edge"]))
        self.fs[self.comp_prog].render(moderngl.TRIANGLES)


PARAMS = dict(
    # camera
    target=[0.0, -16.0, 6.0], dist=520.0, fov=24.0, el=52.0, el_amp=4.0, az0=0.0, az_turns=1.0,
    shift_x=0.0, shift_y=0.0,
    # slice sweep
    slice_mid=16.0, slice_amp=38.0, slice_cycles=2.0, slice_phase=0.0,
    # fibers
    keep_ghost=0.30, keep_slab=0.45,
    ghost_below=0.0045, ghost_above=0.0, slab_below=0.04, slab_above=0.055, slab_lambda=6.0,
    hi_amp=0.45, hi_sigma=1.5, pulse_amp=1.6, pulse_wl=70.0, pulse_cycles=6.0, pulse_sharp=10.0,
    sat_pow=1.6, gain=1.0, fiber_tint=[1.0, 1.0, 1.0],
    # slice look
    slice_opacity=0.86, anat_gamma=1.8, anat_lo=0.18, anat_hi=1.05, anat_gain=0.34,
    anat_tint=[0.52, 0.68, 1.0], dec_mix=0.85, dec_gain=1.1, dec_sat=2.4,
    rim_col=[0.30, 0.70, 1.0], rim_amp=0.15, rim_e=0.7,
    ring_col=[0.25, 0.55, 1.0], ring_amp=0.0, ring_r=100.0, ring_w=0.5,
    # translucent glass brain + scan band
    glass_on=True, glass_tint=[0.78, 0.84, 0.95], glass_base=0.0015, glass_fres=0.035, glass_fres_pow=2.5,
    scan_col=[0.85, 0.92, 1.0], scan_amp=0.22, scan_sigma=2.0, halo_amp=0.02, halo_sigma=10.0,
    # post
    bloom_threshold=0.65, bloom_strength=0.19, exposure=1.0, vignette=0.55, hue_keep=0.7,
    bg_center=[0.0, 0.0, 0.0], bg_edge=[0.0, 0.0, 0.0],
    # palette: 0 = direction colours (red/green/blue), 1 = gold
    gold=0.0, gold_gain=1.0, gold_lo=[1.0, 0.50, 0.10], gold_hi=[1.0, 0.80, 0.40],
    # the sweeping MRI slice (off = only the rotating fibers)
    slice_on=True,
    # neuron firing: bursts per second; each burst fires fibers with an end within fire_radius
    # mm of a random point. Signals race along them at fire_speed mm/s. fire_amp 0 = off.
    loop_sec=60.0, fire_seed=11, fire_rate=0.0, fire_radius=9.0, fire_join=0.6, fire_jitter=0.12,
    fire_speed=260.0, fire_tail=10.0, fire_life=0.55, fire_amp=0.0,
    spark_amp=0.0, spark_len=3.0, spark_decay=0.12,
    fire_white=0.6, fire_col=[1.0, 0.93, 0.78],
    glass_fire_amp=0.0, glass_fire_sigma=14.0, glass_fire_decay=0.35,
    # prefrontal cortex (off by default): region y > ~pfc_y0 mm (MNI), above z = pfc_zcut.
    # Fibers mostly inside it (pfc_min_frac of their length) are drawn up to pfc_keep.
    # Its firing: pfc_clusters small clusters, each firing a volley every pfc_period seconds
    # (random in that range); each fiber joins a volley with probability pfc_join.
    pfc_on=False, pfc_y0=22.0, pfc_w=6.0, pfc_zcut=-32.0, pfc_keep=0.5, pfc_min_frac=0.35,
    pfc_drop=True, pfc_seed=5, pfc_clusters=36, pfc_period=[0.5, 1.2], pfc_join=0.45,
    pfc_jitter=0.08, pfc_speed=420.0, pfc_tail=5.0, pfc_life=0.09, pfc_amp=0.55,
    pfc_spark_amp=0.9, pfc_spark_len=2.5, pfc_spark_decay=0.06,
    glass_pfc_amp=0.0, glass_pfc_sigma=9.0, glass_pfc_decay=0.15,
    # outline (instead of / with the glass shell): a thin line on the brain's silhouette.
    # outline_smooth (mm) rounds off the folds of the surface it outlines (0.9 = as the glass).
    # Line: ol_sigma px (at 1080p) blur of the silhouette, ol_line_p sharpens it.
    # ol_cont_amp adds fold lines on the front surface, ol_fill_amp a flat fill,
    # ol_glow_amp a glow on the surface near firing; ol_fire_boost brightens the lines there.
    outline_on=False, outline_smooth=0.9, ol_col=[1.0, 0.82, 0.50], ol_sigma=1.6, ol_line_p=3.0,
    ol_cont_col=[1.0, 0.82, 0.50],
    ol_line_amp=0.5, ol_cont_lo=0.8, ol_cont_hi=0.95, ol_cont_amp=0.0, ol_fill_amp=0.0,
    ol_glow_amp=0.0, ol_fire_boost=3.0,
)

# Named looks, applied on top of PARAMS with --preset (then --set overrides).
PRESETS = {
    "gold": dict(
        # metallic gold: little blue, so it reads as gold rather than cream
        gold=1.0, gold_gain=0.7, gold_hi=[1.0, 0.72, 0.16], gold_lo=[1.0, 0.46, 0.04],
        hue_keep=0.86,  # keep bright cores gold instead of bleaching to white
        anat_tint=[0.80, 0.76, 0.70],  # near-neutral slice so the gold stands out
        rim_col=[1.0, 0.60, 0.12], glass_tint=[0.92, 0.88, 0.82], scan_col=[1.0, 0.78, 0.40],
    ),
}
# v4: gold, no MRI slice, the whole tractography rotating with whitish-gold neuron firing
PRESETS["gold-firing"] = dict(
    PRESETS["gold"],
    slice_on=False,
    keep_ghost=0.5, ghost_above=0.008,  # the whole fiber model, evenly and softly lit
    pulse_amp=0.6,                      # gentler gold shimmer so the firing stands out
    # calm: about one burst at a time; fast signals that turn the fibers whitish gold
    fire_rate=1.4, fire_radius=13.0, fire_join=0.75, fire_tail=16.0, fire_life=0.8,
    fire_amp=0.55, spark_amp=0.9, fire_white=0.55,
    glass_fire_amp=0.08,
)
# v5: v4, with a denser prefrontal cortex that fires in fast, short, sustained volleys
PRESETS["gold-pfc"] = dict(
    PRESETS["gold-firing"],
    pfc_on=True, pfc_keep=0.85,
    glass_pfc_amp=0.04,
)
# v6: v5 without the gray glass shell: a crisp pale-gold edge plus faint fold lines,
# which brighten near firing. The inside stays black so the firing reads clearly.
PRESETS["gold-outline"] = dict(
    PRESETS["gold-pfc"],
    glass_on=False, outline_on=True,
    ol_cont_amp=0.2, ol_cont_lo=0.75, ol_cont_hi=0.92, ol_cont_col=[1.0, 0.62, 0.18],
)
# v7: v6 without the crisp edge line: only the faint gold fold lines, which still trace the shape
PRESETS["gold-faint"] = dict(PRESETS["gold-outline"], ol_line_amp=0.0)
# v8: v4's brain and calm firing everywhere (no prefrontal volleys), inside v7's faint fold-line shell
PRESETS["gold-slow"] = dict(
    PRESETS["gold-firing"],
    glass_on=False, outline_on=True, ol_line_amp=0.0,
    ol_cont_amp=0.2, ol_cont_lo=0.75, ol_cont_hi=0.92, ol_cont_col=[1.0, 0.62, 0.18],
)


def load_outline_mesh(root, P, mesh):
    if not P["outline_on"]:
        return None
    s = float(P["outline_smooth"])
    if abs(s - 0.9) < 1e-9:
        return mesh
    return prepare_mesh(root, os.path.join(root, "cache", f"glass_mesh_s{s:g}.npz"), smooth=s)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--width", type=int, default=3840)
    ap.add_argument("--height", type=int, default=2160)
    ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--seconds", type=float, default=60.0)
    ap.add_argument("--samples", type=int, default=8)
    ap.add_argument("--fibers", type=int, default=60000)
    ap.add_argument("--stills", type=str, default="")
    ap.add_argument("--out", type=str, required=True)
    ap.add_argument("--crf", type=int, default=17)
    ap.add_argument("--preset", choices=sorted(PRESETS), default=None, help="named look, e.g. gold")
    ap.add_argument("--set", action="append", default=[], help="param=jsonvalue overrides")
    ap.add_argument("--max-frames", type=int, default=0)
    a = ap.parse_args()

    import json
    P = dict(PARAMS)
    if a.preset:
        P.update(PRESETS[a.preset])
    for kv in a.set:
        k, v = kv.split("=", 1)
        P[k] = json.loads(v)
    P["loop_sec"] = a.seconds  # firing times are laid out over one loop

    cache = os.path.join(a.root, "cache", f"prep_{a.fibers}.npz")
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    data = prepare(os.path.join(a.root, "data", "bundle_atlas_hcp842", "Atlas_80_Bundles",
                                "whole_brain", "whole_brain_MNI.trk"),
                   a.fibers, 2, 7, cache)
    mesh = prepare_mesh(a.root, os.path.join(a.root, "cache", "glass_mesh.npz"))
    ol_mesh = load_outline_mesh(a.root, P, mesh)
    R = Renderer(data, a.width, a.height, a.samples, P, mesh, ol_mesh)

    if a.stills:
        from PIL import Image
        for s in a.stills.split(","):
            t0 = time.time()
            buf = R.frame(float(s))
            img = Image.frombytes("RGB", (a.width, a.height), buf)
            path = a.out.replace(".png", f"_{float(s):.3f}.png")
            img.save(path)
            print(f"still {s} -> {path} ({time.time()-t0:.2f}s)", flush=True)
        return

    import imageio_ffmpeg
    ff = imageio_ffmpeg.get_ffmpeg_exe()
    n = int(round(a.fps * a.seconds))
    if a.max_frames:
        n = min(n, a.max_frames)
    cmd = [ff, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{a.width}x{a.height}", "-r", str(a.fps), "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p,"
           "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv",
           "-c:v", "libx264", "-preset", "slow", "-crf", str(a.crf), "-tune", "film",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-tag:v", "avc1", "-movflags", "+faststart", a.out]
    proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    t0 = time.time()
    total = int(round(a.fps * a.seconds))
    for i in range(n):
        proc.stdin.write(R.frame(i / total))
        if i % 60 == 0 or i == n - 1:
            el = time.time() - t0
            print(f"frame {i+1}/{n}  {el:.0f}s elapsed  ~{el/(i+1)*(n-i-1):.0f}s left", flush=True)
    proc.stdin.close()
    proc.wait()
    print("done", a.out, f"{time.time()-t0:.0f}s", flush=True)


if __name__ == "__main__":
    main()
