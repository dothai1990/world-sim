/* Quả địa cầu 3D (three.js, chạy offline). Hợp đồng dữ liệu: docs/GLOBE.md.
   Bán kính 1, camera quay quanh tâm, vẽ khi cần (không có vòng lặp chạy mãi). */
import * as THREE from './vendor/three/three.module.js';

export const W = 720, H = 360, CELL = 0.5;
const D2R = Math.PI / 180;
const KM = 6371;
export const ALT_MIN = 30 / KM;       // khoảng 30 km trên mặt đất
export const ALT_MAX = 4.2;
const FOV = 40;
const UP = 4;                          // texture gấp 4 lần lưới dữ liệu để bờ biển mượt
const FINE_ON = 1.0, FINE_FULL = 0.5, FINE_LABEL = 0.45, PROV_ON = 0.9;
const MORPH_MS = 1000;                 // thời gian trải quả cầu thành bản đồ phẳng (và ngược lại)
const FLAT_LAT = 85;                   // vĩ độ tâm nhìn tối đa
const WORLD_ALT = 3;                   // độ cao "thấy cả quả cầu"
const K_LO = 0.15, K_ALT = 0.3;        // độ nổi của các lớp phủ co lại khi zoom gần: hệ số = clamp(alt/K_ALT, K_LO, 1)

const clamp = (v, a, b) => Math.min(b, Math.max(a, v));
const lerp = (a, b, t) => a + (b - a) * t;
const ease = (t) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);

export function ll2v(lat, lon, r = 1, out = new THREE.Vector3()) {
  const la = lat * D2R, lo = lon * D2R, c = Math.cos(la);
  return out.set(r * c * Math.cos(lo), r * Math.sin(la), -r * c * Math.sin(lo));
}
function v2ll(v) { return { lat: Math.asin(clamp(v.y, -1, 1)) / D2R, lon: Math.atan2(-v.z, v.x) / D2R }; }
const plainName = (x) => String(x || '').normalize('NFD').replace(/[̀-ͯ]/g, '').replace(/[đĐ]/g, 'd').toLowerCase().trim();
const normLon = (x) => ((x + 540) % 360) - 180;
const w180 = (x) => x - 360 * Math.floor((x + 180) / 360);

/* Mọi thứ trên mặt cầu (nền, lớp nhấn, ô chi tiết, đường biên, kinh vĩ) dùng chung một hàm vị trí mp(d, lat, r) trong vertex shader.
   d = kinh độ trừ uLon0 (độ), lat = vĩ độ (độ), r = bán kính danh nghĩa. uT = 0 là mặt cầu, uT = 1 là mặt phẳng tiếp xúc với
   quả cầu ở điểm (uPq, uLon0 + uDq): ngang = (d − uDq) radian dọc uE, dọc = (lat − uPq) radian dọc uN, r đẩy dọc uQ. Giữa 0 và 1 là mix. */
const GLSL_PRE = [
  'uniform float uT; uniform float uLon0; uniform float uDq; uniform float uPq; uniform float uK; uniform vec3 uQ; uniform vec3 uE; uniform vec3 uN;',
  'float w180(float x){ return x - 360.0*floor((x+180.0)/360.0); }',
  'vec3 sph(float d, float lat, float r){ float lo=(uLon0+d)*0.017453292519943295, la=lat*0.017453292519943295, c=cos(la); return r*vec3(c*cos(lo), sin(la), -c*sin(lo)); }',
  'vec3 mp(float d, float lat, float r){ float rr=1.0+(r-1.0)*uK; vec3 F=uQ*rr+uE*((d-uDq)*0.017453292519943295)+uN*((lat-uPq)*0.017453292519943295); return mix(sph(d,lat,rr),F,uT); }',
  'vec3 nrm(float d, float lat){ return normalize(mix(sph(d,lat,1.0),uQ,uT)); }',
].join(String.fromCharCode(10)) + String.fromCharCode(10);

function hexRgb(x) { return [1, 3, 5].map((i) => parseInt(x.slice(i, i + 2), 16)); }
function rampLut(stops) {
  const cols = stops.map(hexRgb), lut = new Uint32Array(256);
  for (let b = 1; b < 256; b++) {
    const t = (b - 1) / 254 * (cols.length - 1), k = Math.min(cols.length - 2, Math.floor(t)), f = t - k;
    const c = cols[k].map((v, j) => Math.round(lerp(v, cols[k + 1][j], f)));
    lut[b] = (255 << 24) | (c[2] << 16) | (c[1] << 8) | c[0];
  }
  return lut;
}
const RAMPS = {
  pop_density: ['#fff1c1', '#fdd27a', '#f59e47', '#dd5a2b', '#a8231f', '#5a0f1c'],
  cropland_frac: ['#f1f6d6', '#cfe58a', '#8fc95a', '#4ea64a', '#217a3b', '#0b4a2a'],
  precip_mm: ['#f6efd9', '#c9e4d0', '#86c9d1', '#4a9fd0', '#2a6cb8', '#1b3f8c'],
};
const RAMP_DEFAULT = ['#e8f0fb', '#9dc8f7', '#338ced', '#1757ac', '#0e3d7e'];
export function rampColors(v) { return RAMPS[v] || RAMP_DEFAULT; }

const SEA = (255 << 24) | (0xde << 16) | (0xc1 << 8) | 0x9f;      // #9fc1de
const LAND = (255 << 24) | (0xd2 << 16) | (0xe0 << 8) | 0xe4;     // #e4e0d2
const LAND_DIM = (255 << 24) | (0xdc << 16) | (0xe8 << 8) | 0xec;

export class Globe {
  constructor(el, opts = {}) {
    this.el = el;
    el.__globe = this;                     // chỗ bám cho kiểm thử trong trình duyệt (globe_shots.py)
    this.base = (opts.base || 'globe/').replace(/\/?$/, '/');
    this.cb = {};
    this.meta = null; this.names = null;
    this.country = null; this.admin1 = null; this.ethnic = null;
    this.layerCache = new Map();
    this.layer = null;                       // {var, year, data}
    this.highlight = null;
    this.region = null;
    this.labels = [];
    this.cam = { lat: 14, lon: 108, alt: 2.4 };
    this.target = { alt: 2.4 };
    this.fly = null; this.inertia = null; this.drag = null;
    this.pointers = new Map();
    this._raf = 0; this._last = 0;
    this.hoverCell = -1; this.fineShown = null;
    this._ethCache = new Map();
    // chế độ quả cầu / bản đồ phẳng: t = 0 quả cầu, 1 phẳng; morph = đang chuyển; zA = điểm neo khi zoom ở chế độ phẳng
    this.flat = false; this.t = 0; this.morph = null; this.zA = null;
    this.reps = [];
    this.U = {
      uT: { value: 0 }, uLon0: { value: 0 }, uDq: { value: 0 }, uPq: { value: 0 }, uK: { value: 1 },
      uQ: { value: new THREE.Vector3(1, 0, 0) }, uE: { value: new THREE.Vector3(0, 0, -1) }, uN: { value: new THREE.Vector3(0, 1, 0) },
    };
    this.frame = { lat: 0, lon: 0 };

    const r = new THREE.WebGLRenderer({ antialias: true, powerPreference: 'high-performance' });
    this.renderer = r;
    r.setClearColor(0x0b1626, 1);
    r.domElement.className = 'globe-canvas';
    r.domElement.style.touchAction = 'none';
    el.appendChild(r.domElement);
    this.labelsEl = document.createElement('div');
    this.labelsEl.className = 'globe-labels';
    el.appendChild(this.labelsEl);

    this.scene = new THREE.Scene();
    this.camera = new THREE.PerspectiveCamera(FOV, 1, 0.01, 10);
    this._buildGlobe();
    this._buildGraticule();
    this._bind();
    this._resize();
    this._update();
    this.request();
  }

  on(name, fn) { this.cb[name] = fn; return this; }

  // ---------------------------------------------------------------- dựng cảnh
  /* Lưới kinh vĩ: position = (kinh độ tương đối, vĩ độ, 0), uv; chiều đỉnh y hệt SphereGeometry nên mặt trước quay ra ngoài. */
  _gridGeo(x0, x1, yN, yS, nx, ny) {
    const pos = new Float32Array((nx + 1) * (ny + 1) * 3), uv = new Float32Array((nx + 1) * (ny + 1) * 2), idx = [];
    for (let iy = 0, k = 0; iy <= ny; iy++) for (let ix = 0; ix <= nx; ix++, k++) {
      pos[k * 3] = x0 + (x1 - x0) * ix / nx; pos[k * 3 + 1] = yN + (yS - yN) * iy / ny;
      uv[k * 2] = ix / nx; uv[k * 2 + 1] = 1 - iy / ny;
    }
    const g = (iy, ix) => iy * (nx + 1) + ix;
    for (let iy = 0; iy < ny; iy++) for (let ix = 0; ix < nx; ix++) {
      const a = g(iy, ix + 1), b = g(iy, ix), c = g(iy + 1, ix), d = g(iy + 1, ix + 1);
      idx.push(a, b, d, b, c, d);
    }
    const geo = new THREE.BufferGeometry();
    geo.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    geo.setAttribute('uv', new THREE.BufferAttribute(uv, 2));
    geo.setIndex(idx);
    return geo;
  }
  /* Vật liệu cho mặt phủ (nền, lớp nhấn, ô chi tiết). patch = lưới nhỏ có neo kinh độ uAnc; còn lại là lưới cả thế giới. */
  _surfMat(o) {
    const vs = GLSL_PRE + 'uniform float uR; ' + (o.patch ? 'uniform float uAnc; ' : '') + 'varying vec2 vUv; varying vec3 vN; varying vec3 vV; void main(){ '
      + 'float d=' + (o.patch ? 'w180(uAnc-uLon0)+position.x' : 'position.x') + '; float lat=position.y; '
      + 'vUv=' + (o.patch ? 'uv' : 'vec2((uLon0+d+180.0)/360.0,(lat+90.0)/180.0)') + '; '
      + 'vec4 mv=modelViewMatrix*vec4(mp(d,lat,uR),1.0); vN=normalize(normalMatrix*nrm(d,lat)); vV=-mv.xyz; gl_Position=projectionMatrix*mv; }';
    const fs = 'uniform sampler2D map; uniform float uOp; uniform float uShade; uniform float uT; varying vec2 vUv; varying vec3 vN; varying vec3 vV; '
      + 'void main(){ vec4 c=texture2D(map,vUv); float nv=max(dot(normalize(vN),normalize(vV)),0.0); float s=mix(1.0,mix(0.58+0.42*pow(nv,0.4),1.0,uT),uShade); gl_FragColor=vec4(c.rgb*s,c.a*uOp);\n#include <colorspace_fragment>\n}';
    const uniforms = { ...this.U, map: { value: o.map }, uR: { value: o.r }, uOp: { value: 1 }, uShade: { value: o.shade ? 1 : 0 } };
    if (o.patch) uniforms.uAnc = { value: 0 };
    return new THREE.ShaderMaterial({ uniforms, vertexShader: vs, fragmentShader: fs, transparent: !!o.transparent, depthWrite: !o.transparent,
      polygonOffset: true, polygonOffsetFactor: o.po, polygonOffsetUnits: o.po });
  }
  /* Đường: mỗi đoạn có điểm đầu (neo) và điểm cuối; điểm cuối tính tương đối điểm đầu để đoạn không bị kéo ngang bản đồ khi vắt qua kinh tuyến cắt. */
  _lineMat(color, opacity, r) {
    return new THREE.ShaderMaterial({
      uniforms: { ...this.U, uR: { value: r }, uOp: { value: opacity }, uColor: { value: new THREE.Color(color) } },
      vertexShader: GLSL_PRE + 'uniform float uR; attribute vec2 aO; void main(){ float d=aO.y<0.5 ? w180(position.x-uLon0) : w180(aO.x-uLon0)+w180(position.x-aO.x); gl_Position=projectionMatrix*modelViewMatrix*vec4(mp(d,position.y,uR),1.0); }',
      fragmentShader: 'uniform vec3 uColor; uniform float uOp; void main(){ gl_FragColor=vec4(uColor,uOp);\n#include <colorspace_fragment>\n}',
      transparent: true, depthWrite: false,
    });
  }
  _segGeo(arr) {            // arr = [lonA, latA, lonB, latB, ...]
    const n = arr.length / 4, pos = new Float32Array(n * 6), ao = new Float32Array(n * 4);
    for (let k = 0; k < n; k++) {
      const [x1, y1, x2, y2] = [arr[k * 4], arr[k * 4 + 1], arr[k * 4 + 2], arr[k * 4 + 3]];
      pos.set([x1, y1, 0, x2, y2, 0], k * 6);
      ao.set([x1, 0, x1, 1], k * 4);
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3));
    g.setAttribute('aO', new THREE.BufferAttribute(ao, 2));
    return g;
  }
  /* Mỗi vật vẽ trên bản đồ phẳng có thêm hai bản sao lệch ±360° để kéo ngang liên tục (chỉ hiện khi đã trải phẳng xong). */
  _track(o) {
    o.frustumCulled = false;
    const l = o.clone(), r = o.clone();
    l.visible = r.visible = false;
    this.scene.add(l, r);
    o.userData.cp = [l, r];
    this.reps.push(o);
    this._placeCopies();
  }
  _untrack(o) {
    (o.userData.cp || []).forEach((c) => this.scene.remove(c));
    this.reps = this.reps.filter((x) => x !== o);
  }
  _placeCopies() {
    const e = this.U.uE.value;
    for (const o of this.reps) { o.userData.cp[0].position.copy(e).multiplyScalar(-2 * Math.PI); o.userData.cp[1].position.copy(e).multiplyScalar(2 * Math.PI); }
  }

  _buildGlobe() {
    const cv = this.baseCanvas = document.createElement('canvas');
    cv.width = W * UP; cv.height = H * UP;
    this.baseCtx = cv.getContext('2d', { willReadFrequently: true });
    this.baseImg = this.baseCtx.createImageData(cv.width, cv.height);
    this.base32 = new Uint32Array(this.baseImg.data.buffer);
    this.smask = null;
    this.tex = new THREE.CanvasTexture(cv);
    this.tex.colorSpace = THREE.SRGBColorSpace;
    this.tex.anisotropy = Math.min(8, this.renderer.capabilities.getMaxAnisotropy());
    this.tex.wrapS = THREE.RepeatWrapping;
    this.globe = new THREE.Mesh(this._gridGeo(-180, 180, 90, -90, 256, 128), this._surfMat({ map: this.tex, r: 1, shade: true, po: 1 }));
    this.scene.add(this.globe);
    this._track(this.globe);
    this._paintBase();

    // lớp nhấn (tô các ô được chọn)
    const hc = this.hlCanvas = document.createElement('canvas');
    hc.width = W * UP; hc.height = H * UP;
    this.hlTex = new THREE.CanvasTexture(hc);
    this.hlTex.colorSpace = THREE.SRGBColorSpace;
    this.hlTex.wrapS = THREE.RepeatWrapping;
    this.hlTex.magFilter = THREE.NearestFilter;    // ô được tô giữ cạnh vuông khi zoom gần
    this.hlMesh = new THREE.Mesh(this.globe.geometry,   // cùng lưới tam giác với quả cầu, chỉ nâng nhẹ (uR), để không bị chìm
      this._surfMat({ map: this.hlTex, r: 1.0006, transparent: true, po: -1 }));
    this.hlMesh.visible = false;
    this.scene.add(this.hlMesh);
    this._track(this.hlMesh);

    // quầng sáng
    this.atmoMat = new THREE.ShaderMaterial({
      uniforms: { fade: { value: 1 } },
      vertexShader: 'varying vec3 vN; void main(){ vN=normalize(normalMatrix*normal); gl_Position=projectionMatrix*modelViewMatrix*vec4(position,1.0); }',
      fragmentShader: 'uniform float fade; varying vec3 vN; void main(){ float i=pow(max(0.72-dot(vN,vec3(0.0,0.0,1.0)),0.0),3.0); gl_FragColor=vec4(0.36,0.62,1.0,1.0)*i*fade; }',
      side: THREE.BackSide, blending: THREE.AdditiveBlending, transparent: true, depthWrite: false,
    });
    this.atmo = new THREE.Mesh(new THREE.SphereGeometry(1.045, 64, 32), this.atmoMat);
    this.scene.add(this.atmo);

    // ô đang trỏ (đỉnh tính bằng JS theo chế độ hiện tại, xem _w)
    this.hoverLine = new THREE.LineLoop(new THREE.BufferGeometry().setFromPoints([0, 1, 2, 3].map(() => new THREE.Vector3())),
      new THREE.LineBasicMaterial({ color: 0x111111, transparent: true, opacity: 0.85 }));
    this.hoverLine.visible = false;
    this.hoverLine.frustumCulled = false;
    this.scene.add(this.hoverLine);
  }

  _buildGraticule() {
    const a = [];
    for (let lon = -180; lon < 180; lon += 30) for (let lat = -88; lat < 88; lat += 2) a.push(lon, lat, lon, lat + 2);
    for (let lat = -60; lat <= 60; lat += 30) for (let lon = -180; lon < 180; lon += 2) a.push(lon, lat, lon + 2, lat);
    this.grat = new THREE.LineSegments(this._segGeo(a), this._lineMat(0xffffff, 0.2, 1.0004));
    this.scene.add(this.grat);
    this._track(this.grat);
  }

  /* Đường biên: mỗi cặp điểm liền nhau thành một đoạn; đoạn dài hơn 1,2° chia nhỏ (theo kinh vĩ) để bám mặt cầu. */
  _lines(json, r, color, opacity) {
    const a = [];
    for (const line of (json && json.lines) || []) {
      for (let k = 0; k + 3 < line.length; k += 2) {
        const lo1 = line[k], la1 = line[k + 1], dlo = w180(line[k + 2] - lo1), dla = line[k + 3] - la1;
        const n = Math.max(1, Math.ceil(Math.max(Math.abs(dlo), Math.abs(dla)) / 1.2));
        for (let j = 0; j < n; j++) a.push(lo1 + dlo * j / n, la1 + dla * j / n, lo1 + dlo * (j + 1) / n, la1 + dla * (j + 1) / n);
      }
    }
    const m = new THREE.LineSegments(this._segGeo(a), this._lineMat(color, opacity, r));
    this.scene.add(m);
    this._track(m);
    return m;
  }

  // ---------------------------------------------------------------- dữ liệu
  async load() {
    const jget = async (p) => { const r = await fetch(this.base + p); if (!r.ok) throw new Error(p); return r.json(); };
    const bget = async (p, T, n) => {
      const r = await fetch(this.base + p); if (!r.ok) throw new Error(p);
      const t = new T(await r.arrayBuffer());
      if (t.length !== n) throw new Error(p);
      return t;
    };
    const ok = async (f) => { try { return await f(); } catch (e) { return null; } };
    const [meta, names, country, admin1, ethnic, b0, b1] = await Promise.all([
      ok(() => jget('meta.json')), ok(() => jget('names.json')),
      ok(() => bget('country.u16', Uint16Array, W * H)), ok(() => bget('admin1.u16', Uint16Array, W * H)),
      ok(() => bget('ethnic.u16', Uint16Array, W * H * 3)),
      ok(() => jget('borders0.json')), ok(() => jget('borders1.json')),
    ]);
    this.meta = meta; this.names = names; this.country = country; this.admin1 = admin1; this.ethnic = ethnic;
    if (b0) this.b0 = this._lines(b0, 1.0008, 0x23303d, 0.7);
    if (b1) this.b1 = this._lines(b1, 1.0006, 0x3b4856, 0.5);
    this._buildMask();
    this._paintBase();
    this.request();
    return { meta: !!meta, names: !!names, land: !!(country || admin1), borders: !!b0 };
  }

  _buildMask() {
    if (!this.country && !this.admin1) { this.smask = null; this.landCell = null; return; }
    const land = new Float32Array(W * H);
    for (let i = 0; i < W * H; i++) land[i] = ((this.country && this.country[i]) || (this.admin1 && this.admin1[i])) ? 1 : 0;
    this.landCell = land;
    const w = W * UP, h = H * UP, m = new Uint8Array(w * h);
    for (let y = 0; y < h; y++) {
      const fy = (y + 0.5) / UP - 0.5, y0 = Math.floor(fy), ty = fy - y0;
      const ya = clamp(y0, 0, H - 1), yb = clamp(y0 + 1, 0, H - 1);
      for (let x = 0; x < w; x++) {
        const fx = (x + 0.5) / UP - 0.5, x0 = Math.floor(fx), tx = fx - x0;
        const xa = (x0 + W) % W, xb = (x0 + 1 + W) % W;
        const v = lerp(lerp(land[ya * W + xa], land[ya * W + xb], tx), lerp(land[yb * W + xa], land[yb * W + xb], tx), ty);
        m[y * w + x] = v > 0.5 ? 1 : 0;
      }
    }
    this.smask = m;
  }

  _paintBase() {
    const w = W * UP, h = H * UP, out = this.base32, sm = this.smask, L = this.layer;
    const lut = L ? L.lut : null, d = L ? L.data : null;
    const landC = L ? LAND_DIM : LAND;
    const lc = this.landCell;
    for (let y = 0; y < h; y++) {
      const r0 = (y / UP) | 0, row = r0 * W, dy = (y % UP) < UP / 2 ? -1 : 1, rn = clamp(r0 + dy, 0, H - 1) * W;
      for (let x = 0; x < w; x++) {
        const p = y * w + x, c0 = (x / UP) | 0, i = row + c0;
        let v = d ? d[i] : 0;
        if (sm && sm[p]) {
          // điểm ảnh thuộc đất nhưng ô gần nhất không có số liệu (góc bờ biển): lấy ô kề
          if (d && !v) { const cn = (c0 + ((x % UP) < UP / 2 ? W - 1 : 1)) % W; v = d[rn + c0] || d[row + cn] || d[rn + cn]; }
          out[p] = v ? lut[v] : landC;
        } else if (v && lc && lc[i]) out[p] = SEA;       // bờ biển được làm mượt: ô đất không tràn ra biển
        else out[p] = v ? lut[v] : SEA;                  // đảo nhỏ không có trong bản đồ nước: vẫn tô
      }
    }
    this.baseCtx.putImageData(this.baseImg, 0, 0);
    this.tex.needsUpdate = true;
  }

  layerInfo(v) { return this.meta && this.meta.layers && this.meta.layers[v] ? this.meta.layers[v] : null; }
  decode(v, byte) {
    const m = this.layerInfo(v);
    if (!m || !byte) return null;
    const x = m.min + (byte - 1) / 254 * (m.max - m.min);
    return m.scale === 'log' ? Math.pow(10, x) : x;
  }

  async setLayer(v, year) {
    if (!v) { this.layer = null; this._paintBase(); this.request(); return; }
    const key = v + '_' + year;
    let data = this.layerCache.get(key);
    if (!data) {
      const info = this.layerInfo(v), file = info && info.file ? info.file.replace('{year}', year) : `layers/${key}.u8`;
      const r = await fetch(this.base + file);
      if (!r.ok) throw new Error('layer');
      data = new Uint8Array(await r.arrayBuffer());
      if (data.length !== W * H) throw new Error('layer');
      this.layerCache.set(key, data);
    }
    this.layer = { var: v, year, data, lut: rampLut(rampColors(v)) };
    this._paintBase(); this.request();
  }
  layerValueAt(i) {
    if (!this.layer || i < 0) return null;
    return this.decode(this.layer.var, this.layer.data[i]);
  }

  // ---------------------------------------------------------------- tra cứu
  cellAt(lat, lon) {
    const row = Math.floor((90 - lat) / CELL);
    if (row < 0 || row >= H) return -1;
    const col = ((Math.floor((lon + 180) / CELL) % W) + W) % W;
    return row * W + col;
  }
  cellBox(i) {
    const row = Math.floor(i / W), col = i % W;
    return { n: 90 - row * CELL, s: 90 - (row + 1) * CELL, w: -180 + col * CELL, e: -180 + (col + 1) * CELL };
  }
  _ethnicOf(i) {
    if (!this.ethnic || !this.names || !this.names.ethnic) return [];
    const out = [];
    for (let k = 0; k < 3; k++) {
      const e = this.ethnic[i * 3 + k];
      if (e && this.names.ethnic[e - 1]) out.push(this.names.ethnic[e - 1].name);
    }
    return out;
  }
  /* Thông tin cơ bản của một ô: tên tỉnh/bang, nước, dân tộc. Trên biển trả về null. */
  lookup(lat, lon) {
    const i = this.cellAt(lat, lon);
    return i < 0 ? null : this.lookupCell(i);
  }
  lookupCell(i) {
    const N = this.names;
    const c = this.country ? this.country[i] : 0, a = this.admin1 ? this.admin1[i] : 0;
    if (!N || (!c && !a)) return null;
    const ad = a && N.admin1 ? N.admin1[a - 1] : null;
    let co = c && N.countries ? N.countries[c - 1] : null;
    if (!co && ad && N.countries && ad.country !== undefined && ad.country !== null) co = N.countries[ad.country] || null;
    return { i, c, a, admin1: ad ? ad.name : null, country: co ? co.name : null, ethnic: this._ethnicOf(i) };
  }
  /* Ô đất gần điểm nhất (tìm vòng quanh vài ô). */
  nearestLand(lat, lon, rings = 4) {
    const i0 = this.cellAt(lat, lon);
    if (i0 < 0) return null;
    const row0 = Math.floor(i0 / W), col0 = i0 % W;
    for (let r = 0; r <= rings; r++) {
      for (let dy = -r; dy <= r; dy++) for (let dx = -r; dx <= r; dx++) {
        if (Math.max(Math.abs(dx), Math.abs(dy)) !== r) continue;
        const row = row0 + dy; if (row < 0 || row >= H) continue;
        const i = row * W + ((col0 + dx + W) % W);
        const info = this.lookupCell(i);
        if (info) return info;
      }
    }
    return null;
  }
  /* Các nhóm dân tộc chiếm nhiều ô nhất trong cả nước hoặc cả tỉnh/bang. */
  ethnicAggregate(kind, idx) {
    const key = kind + idx;
    if (this._ethCache.has(key)) return this._ethCache.get(key);
    let out = [];
    if (this.ethnic && this.names && this.names.ethnic && (kind === 'country' ? this.country : this.admin1)) {
      const arr = kind === 'country' ? this.country : this.admin1, cnt = new Map();
      for (let i = 0; i < W * H; i++) {
        if (arr[i] !== idx) continue;
        for (let k = 0; k < 3; k++) { const e = this.ethnic[i * 3 + k]; if (e) cnt.set(e, (cnt.get(e) || 0) + (3 - k)); }
      }
      out = [...cnt.entries()].sort((x, y) => y[1] - x[1]).slice(0, 3).map(([e]) => this.names.ethnic[e - 1] && this.names.ethnic[e - 1].name).filter(Boolean);
    }
    this._ethCache.set(key, out);
    return out;
  }
  /* Giá trị trong raster (chỉ số + 1) của nước có tên này, hoặc 0. */
  findCountry(name) {
    const L = this.names && this.names.countries, k = plainName(name);
    if (!L || !k) return 0;
    const i = L.findIndex((c) => plainName(c.name) === k || plainName(c.name_en) === k);
    return i + 1;
  }
  /* Giá trị trong raster của tỉnh/bang cùng tên, chọn cái có tâm gần toạ độ nhất, hoặc 0. */
  findAdmin1(name, lat, lon) {
    const L = this.names && this.names.admin1, k = plainName(name);
    if (!L || !k) return 0;
    let best = 0, bd = 1e9;
    L.forEach((a, i) => {
      if (plainName(a.name) !== k && plainName(a.name_en) !== k) return;
      const d = a.centroid && lat !== undefined && lat !== null ? Math.hypot(a.centroid[0] - lon, a.centroid[1] - lat) : 0;
      if (d < bd) { bd = d; best = i + 1; }
    });
    return best;
  }
  get hasData() { return !!(this.country || this.admin1); }

  // ---------------------------------------------------------------- tô các ô được chọn
  setHighlight(indices) {
    this.highlight = indices && indices.length ? indices : null;
    if (!this.highlight) { this.hlMesh.visible = false; this.request(); return; }
    const c = this.hlCanvas.getContext('2d');
    c.clearRect(0, 0, this.hlCanvas.width, this.hlCanvas.height);
    c.fillStyle = 'rgba(8,16,30,0.5)';
    c.fillRect(0, 0, this.hlCanvas.width, this.hlCanvas.height);
    const P = UP;
    for (const i of this.highlight) c.clearRect((i % W) * P, Math.floor(i / W) * P, P, P);
    c.fillStyle = 'rgba(255,122,0,0.78)';
    for (const i of this.highlight) c.fillRect((i % W) * P, Math.floor(i / W) * P, P, P);
    this.hlTex.needsUpdate = true;
    this.hlMesh.visible = true;
    this.request();
  }
  bboxOfCells(indices) {
    if (!indices.length) return null;
    let s = 91, n = -91, w = 999, e = -999, w2 = 999, e2 = -999;
    for (const i of indices) {
      const b = this.cellBox(i);
      s = Math.min(s, b.s); n = Math.max(n, b.n); w = Math.min(w, b.w); e = Math.max(e, b.e);
      const sh = b.e <= 0 ? 360 : 0;                 // kinh độ 0..360: ô phía tây +360
      w2 = Math.min(w2, b.w + sh); e2 = Math.max(e2, b.e + sh);
    }
    // vùng bị cắt ở kinh tuyến ±180°: dùng kinh độ 0..360 nếu hẹp hơn, khi đó w > e
    if (e - w > 180 && e2 - w2 < e - w) { w = w2 > 180 ? w2 - 360 : w2; e = e2 > 180 ? e2 - 360 : e2; }
    return [w, s, e, n];
  }

  // ---------------------------------------------------------------- ô chi tiết của vùng (Tây Nguyên)
  setRegion(data) {
    this._clearRegion();
    if (!data || !data.cells.lat.length) return;
    const { cells, provinces } = data, g = data.grid || 0.1;
    let s = 99, w = 999, n = -99, e = -999;
    cells.lat.forEach((la, i) => { s = Math.min(s, la); n = Math.max(n, la + g); w = Math.min(w, cells.lon[i]); e = Math.max(e, cells.lon[i] + g); });
    const nx = Math.round((e - w) / g), ny = Math.round((n - s) / g), P = 6;
    const idx = new Int32Array(nx * ny).fill(-1);
    cells.lat.forEach((la, i) => { idx[Math.round((la - s) / g) * nx + Math.round((cells.lon[i] - w) / g)] = i; });
    const cv = document.createElement('canvas');
    cv.width = nx * P; cv.height = ny * P;
    const tex = new THREE.CanvasTexture(cv);
    tex.colorSpace = THREE.SRGBColorSpace; tex.anisotropy = 4;
    tex.magFilter = THREE.NearestFilter;
    const mat = this._surfMat({ map: tex, r: 1.0002, transparent: true, po: -2, patch: true });
    mat.uniforms.uAnc.value = w;
    const geo = this._gridGeo(0, e - w, n, s, Math.max(2, Math.ceil((e - w) / 0.25)), Math.max(2, Math.ceil((n - s) / 0.25)));
    const mesh = new THREE.Mesh(geo, mat);
    this.scene.add(mesh); this._track(mesh);
    // đường biên giữa các tỉnh và quanh vùng
    const key = (la, lo) => Math.round((la - s) / g) * 100000 + Math.round((lo - w) / g);
    const at = new Map();
    cells.lat.forEach((la, i) => at.set(key(la, cells.lon[i]), cells.prov[i]));
    const pos = [], push = (la1, lo1, la2, lo2) => pos.push(lo1, la1, lo2, la2);
    cells.lat.forEach((la, i) => {
      const lo = cells.lon[i], p = cells.prov[i];
      const q = (dla, dlo) => at.get(key(la + dla, lo + dlo));
      if (q(0, g) !== p) push(la, lo + g, la + g, lo + g);
      if (q(g, 0) !== p) push(la + g, lo, la + g, lo + g);
      if (q(0, -g) !== p) push(la, lo, la + g, lo);
      if (q(-g, 0) !== p) push(la, lo, la, lo + g);
    });
    const lines = new THREE.LineSegments(this._segGeo(pos), this._lineMat(0x191919, 0.6, 1.0007));
    this.scene.add(lines); this._track(lines);
    // nhãn tỉnh
    const acc = provinces.map(() => ({ la: 0, lo: 0, n: 0 }));
    cells.lat.forEach((la, i) => { const a = acc[cells.prov[i]]; a.la += la + g / 2; a.lo += cells.lon[i] + g / 2; a.n++; });
    this.labels = provinces.map((p, i) => {
      const el = document.createElement('span');
      el.textContent = p.name;
      this.labelsEl.appendChild(el);
      return { el, lat: acc[i].la / Math.max(1, acc[i].n), lon: acc[i].lo / Math.max(1, acc[i].n), v: new THREE.Vector3() };
    });
    this.region = { cells, provinces, g, s, w, n, e, nx, ny, P, idx, cv, tex, mat, mesh, lines, grid: false, ctx: cv.getContext('2d') };
    this.request();
  }
  _clearRegion() {
    const R = this.region;
    if (R) { this._untrack(R.mesh); this._untrack(R.lines); this.scene.remove(R.mesh, R.lines); R.mesh.geometry.dispose(); R.mat.dispose(); R.tex.dispose(); R.lines.geometry.dispose(); R.lines.material.dispose(); }
    this.labels.forEach((l) => l.el.remove());
    this.labels = []; this.region = null;
  }
  paintRegion(fn) {
    const R = this.region; if (!R) return;
    const { ctx, cells, g, s, w, ny, P } = R;
    ctx.clearRect(0, 0, R.cv.width, R.cv.height);
    cells.lat.forEach((la, i) => {
      const c = fn(i), x = Math.round((cells.lon[i] - w) / g), y = Math.round((la - s) / g);
      ctx.globalAlpha = c.opacity === undefined ? 0.85 : c.opacity;
      ctx.fillStyle = c.fill || '#cccccc';
      ctx.fillRect(x * P, (ny - 1 - y) * P, P, P);
    });
    ctx.globalAlpha = 1;
    if (R.grid) {
      ctx.strokeStyle = 'rgba(255,255,255,0.7)'; ctx.lineWidth = 1;
      cells.lat.forEach((la, i) => ctx.strokeRect(Math.round((cells.lon[i] - w) / g) * P + 0.5, (ny - 1 - Math.round((la - s) / g)) * P + 0.5, P - 1, P - 1));
    }
    R.tex.needsUpdate = true;
    this.request();
  }
  setRegionGrid(on) { if (this.region) this.region.grid = !!on; }
  /* chỉ số ô chi tiết ở toạ độ này, hoặc -1 */
  regionCellAt(lat, lon) {
    const R = this.region; if (!R) return -1;
    const x = Math.floor((lon - R.w) / R.g), y = Math.floor((lat - R.s) / R.g);
    return x < 0 || y < 0 || x >= R.nx || y >= R.ny ? -1 : R.idx[y * R.nx + x];
  }
  regionBBox(ids) {
    const R = this.region; if (!R) return null;
    const list = ids && ids.length ? ids : R.cells.lat.map((_, i) => i);
    let s = 99, w = 999, n = -99, e = -999;
    list.forEach((i) => { s = Math.min(s, R.cells.lat[i]); n = Math.max(n, R.cells.lat[i] + R.g); w = Math.min(w, R.cells.lon[i]); e = Math.max(e, R.cells.lon[i] + R.g); });
    return [w, s, e, n];
  }
  get fineVisible() { return !!this.region && this.cam.alt < FINE_ON; }

  // ---------------------------------------------------------------- camera
  _f() { return (this.h / 2) / Math.tan(FOV * D2R / 2); }
  _k() { return clamp(this.cam.alt / K_ALT, K_LO, 1); }
  /* Độ cao để thấy trọn bản đồ phẳng (cả chiều ngang lẫn chiều dọc), thêm 3% lề. */
  flatFit() {
    const hv = Math.tan(FOV * D2R / 2), asp = this.w / this.h;
    return 1.03 * Math.max(Math.PI / (hv * asp), Math.PI / (2 * hv));
  }
  worldAlt() { return this.flat ? this.flatFit() : WORLD_ALT; }
  _altMax() {
    const f = this.flatFit();
    return this.t >= 1 ? f : this.t <= 0 ? ALT_MAX : Math.exp(lerp(Math.log(ALT_MAX), Math.log(f), this.t));
  }
  /* Vĩ độ tâm lớn nhất: ở bản đồ phẳng mép khung không vượt quá cực. */
  _latLim(alt = this.cam.alt) {
    if (this.t < 1) return FLAT_LAT;
    return Math.max(0, Math.min(FLAT_LAT, 90 - alt * Math.tan(FOV * D2R / 2) / D2R));
  }
  _update() {
    const c = this.cam, cam = this.camera, U = this.U, d = 1 + c.alt;
    if (this.t <= 0) {
      ll2v(c.lat, c.lon, d, cam.position);
      cam.up.set(0, 1, 0);
      cam.lookAt(0, 0, 0);
    } else {
      // camera nhìn thẳng góc vào mặt phẳng tiếp xúc, cách điểm dưới nó đúng `alt`
      const q = U.uQ.value, e = U.uE.value, n = U.uN.value;
      let xr = 0, yr = 0;
      if (this.t >= 1) { xr = (w180(c.lon - U.uLon0.value) - U.uDq.value) * D2R; yr = (c.lat - U.uPq.value) * D2R; }
      const p = this._pt || (this._pt = new THREE.Vector3());
      p.copy(q).addScaledVector(e, xr).addScaledVector(n, yr);
      cam.position.copy(p).addScaledVector(q, c.alt);
      cam.up.copy(n);
      cam.lookAt(p);
    }
    cam.near = Math.max(8e-5, c.alt * 0.05);
    cam.far = d + 1.2;
    cam.updateProjectionMatrix();
  }
  altForBBox(bb) {
    let [bw, bs, be, bn] = bb;
    if (be < bw) be += 360;
    const halfV = Math.tan(FOV * D2R / 2), halfH = halfV * (this.w / this.h);
    if (this.flat) {
      const a = 1.25 * Math.max((bn - bs) * D2R / 2 / halfV, (be - bw) * D2R / 2 / halfH);
      return clamp(a * 1.04, ALT_MIN * 2, this.flatFit());
    }
    const la = (bs + bn) / 2;
    const spanLat = (bn - bs) * D2R, spanLon = (be - bw) * D2R * Math.max(0.2, Math.cos(la * D2R));
    const a = 1.25 * Math.max(spanLat / 2 / halfV, spanLon / 2 / halfH);
    return clamp(a * (1 + Math.max(spanLat, spanLon) * 0.5), ALT_MIN * 2, 3);
  }
  flyTo(o) {
    if (this.morph) this._finishMorph();
    let { lat, lon, alt } = o;
    if (o.bbox) {
      let [bw, bs, be, bn] = o.bbox; if (be < bw) be += 360;
      lat = (bs + bn) / 2; lon = normLon((bw + be) / 2); alt = this.altForBBox(o.bbox);
    }
    if (alt === 'world') alt = this.worldAlt();
    if (alt === undefined) alt = this.cam.alt;
    alt = clamp(alt, ALT_MIN, this._altMax());
    const lim = this._latLim(alt);
    lat = clamp(lat === undefined ? this.cam.lat : lat, -lim, lim);
    lon = lon === undefined ? this.cam.lon : lon;
    this.inertia = null; this.zA = null;
    if (o.instant) {
      this.cam.lat = lat; this.cam.lon = normLon(lon); this.cam.alt = alt; this.target.alt = alt; this.fly = null;
      this._update(); this.request(); return;
    }
    const from = { ...this.cam }, to = { lat, lon: from.lon + (((lon - from.lon + 540) % 360) - 180), alt };
    const a = ll2v(from.lat, from.lon), b = ll2v(to.lat, to.lon);
    const dist = Math.acos(clamp(a.dot(b), -1, 1));
    this.fly = { t0: performance.now(), dur: o.duration || (dist < 0.02 ? 700 : 1100), from, to, bump: Math.log(1 + Math.min(2.2, dist * 1.4)) };
    this.target.alt = alt;
    this.request();
  }
  zoomBy(f) { if (this.morph) return; this.target.alt = clamp(this.target.alt * f, ALT_MIN, this._altMax()); this.fly = null; this.zA = null; this.request(); }

  // ---------------------------------------------------------------- quả cầu <-> bản đồ phẳng
  /* Mặt phẳng tiếp xúc quả cầu tại (lat, lon): Q = điểm tiếp xúc, E = hướng đông, N = hướng bắc. */
  _setFrame(lat, lon) {
    const U = this.U, la = lat * D2R, lo = lon * D2R;
    this.frame = { lat, lon };
    ll2v(lat, lon, 1, U.uQ.value);
    U.uE.value.set(-Math.sin(lo), 0, -Math.cos(lo));
    U.uN.value.set(-Math.sin(la) * Math.cos(lo), Math.cos(la), Math.sin(la) * Math.sin(lo));
    U.uPq.value = lat; U.uDq.value = w180(lon - U.uLon0.value);
    this._placeCopies();
  }
  /* Độ cao tương ứng giữa hai chế độ: gần mặt đất giữ nguyên (cùng tỉ lệ ở tâm), từ 1,2 đến WORLD_ALT thì nới dần tới "thấy cả thế giới". */
  _toFlat(a) {
    if (a <= 1.2) return a;
    return Math.exp(lerp(Math.log(1.2), Math.log(this.flatFit()), clamp((Math.log(a) - Math.log(1.2)) / (Math.log(WORLD_ALT) - Math.log(1.2)), 0, 1)));
  }
  _toGlobe(a) {
    if (a <= 1.2) return a;
    return Math.exp(lerp(Math.log(1.2), Math.log(WORLD_ALT), clamp((Math.log(a) - Math.log(1.2)) / (Math.log(this.flatFit()) - Math.log(1.2)), 0, 1)));
  }
  /* Đổi chế độ. Trải quả cầu quanh kinh tuyến đang nhìn (giữ nguyên nơi đang ở giữa màn hình), khoảng MORPH_MS. */
  setMode(mode, o = {}) {
    const flat = mode === 'flat';
    if (flat === this.flat) return;
    const c = this.cam, m0 = this.morph;
    this.fly = null; this.inertia = null; this.drag = null; this.pinch = null; this.zA = null;
    let alt1;
    if (m0) alt1 = m0.alt0;                                   // đổi ý giữa chừng: quay về điểm xuất phát
    else if (flat) { this.U.uLon0.value = c.lon; this._setFrame(c.lat, c.lon); alt1 = this._toFlat(c.alt); }
    else { c.lat = clamp(c.lat, -FLAT_LAT, FLAT_LAT); this.U.uLon0.value = c.lon; this._setFrame(c.lat, c.lon); alt1 = this._toGlobe(c.alt); }
    this.flat = flat;
    this._hoverOut();
    this.morph = { t0: performance.now(), dur: o.instant ? 0 : MORPH_MS, from: this.t, to: flat ? 1 : 0, alt0: c.alt, alt1 };
    if (o.instant) this._finishMorph();
    this.request();
  }
  /* Dùng khi kiểm thử: giữ cảnh chuyển ở tiến độ u (0..1) rồi chạy tiếp bằng resumeMorph(). */
  freezeMorph(u) { if (this.morph) { this.morph.hold = u; this.request(); } }
  resumeMorph() {
    const m = this.morph; if (!m || m.hold === undefined) return;
    m.t0 = performance.now() - m.hold * m.dur; delete m.hold; this.request();
  }
  _finishMorph() {
    const m = this.morph; if (!m) return;
    this.t = m.to; this.morph = null;
    this.cam.alt = this.target.alt = clamp(m.alt1, ALT_MIN, this._altMax());
    if (this.t >= 1) this.cam.lat = clamp(this.cam.lat, -this._latLim(), this._latLim());
    this.U.uT.value = this.t;
    this._hk = '';
    this._update();
  }
  /* Vị trí trong cảnh của điểm (lat, lon) ở bán kính danh nghĩa r, đúng theo chế độ hiện tại (giống mp() trong shader).
     Ở bản đồ phẳng chọn bản sao gần camera nhất. */
  _w(lat, lon, r = 1, out = new THREE.Vector3()) {
    const U = this.U, t = this.t, rr = 1 + (r - 1) * this._k();
    ll2v(lat, lon, rr, out);
    if (t <= 0) return out;
    let d = w180(lon - U.uLon0.value);
    if (t >= 1) d += 360 * Math.round((w180(this.cam.lon - U.uLon0.value) - d) / 360);
    const F = this._pt2 || (this._pt2 = new THREE.Vector3());
    F.copy(U.uQ.value).multiplyScalar(rr).addScaledVector(U.uE.value, (d - U.uDq.value) * D2R).addScaledVector(U.uN.value, (lat - U.uPq.value) * D2R);
    return out.lerp(F, t);
  }
  /* Neo zoom: giữ điểm dưới con trỏ (nx, ny là toạ độ chuẩn hoá -1..1) đứng yên trên màn hình khi độ cao đổi. */
  _anchorAt(nx, ny) {
    const c = this.cam, hv = Math.tan(FOV * D2R / 2), hh = hv * this.w / this.h;
    this.zA = { nx, ny, hv, hh, lon: c.lon + nx * hh * c.alt / D2R, lat: c.lat + ny * hv * c.alt / D2R };
  }
  _applyAnchor() {
    const a = this.zA, c = this.cam; if (!a || this.t < 1) return;
    const lim = this._latLim(c.alt);
    c.lon = normLon(a.lon - a.nx * a.hh * c.alt / D2R);
    c.lat = clamp(a.lat - a.ny * a.hv * c.alt / D2R, -lim, lim);
  }

  // ---------------------------------------------------------------- sự kiện chuột và cảm ứng
  _bind() {
    const cv = this.renderer.domElement;
    this._ro = new ResizeObserver(() => { this._resize(); this.request(); });
    this._ro.observe(this.el);
    const ndc = (e) => { const r = cv.getBoundingClientRect(); return [((e.clientX - r.left) / this.w) * 2 - 1, -(((e.clientY - r.top) / this.h) * 2 - 1)]; };
    cv.addEventListener('pointerdown', (e) => {
      if (this.morph) return;
      cv.setPointerCapture(e.pointerId);
      this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      this.fly = null; this.inertia = null; this.zA = null;
      if (this.pointers.size === 1) {
        this.drag = { x0: e.clientX, y0: e.clientY, t0: performance.now(), moved: 0, lx: e.clientX, ly: e.clientY, lt: performance.now(), vlon: 0, vlat: 0 };
        cv.style.cursor = 'grabbing';
        this._hoverOut();
      } else if (this.pointers.size === 2) {
        const [p, q] = [...this.pointers.values()];
        this.pinch = { d: Math.hypot(p.x - q.x, p.y - q.y), alt: this.cam.alt };
        if (this.t >= 1) this._anchorAt(...ndc({ clientX: (p.x + q.x) / 2, clientY: (p.y + q.y) / 2 }));
        this.drag = null;
      }
    });
    cv.addEventListener('pointermove', (e) => {
      if (this.morph) return;
      const rect = cv.getBoundingClientRect();
      if (this.pointers.has(e.pointerId)) this.pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
      if (this.pinch && this.pointers.size === 2) {
        const [p, q] = [...this.pointers.values()];
        const d = Math.hypot(p.x - q.x, p.y - q.y);
        this.cam.alt = this.target.alt = clamp(this.pinch.alt * this.pinch.d / Math.max(10, d), ALT_MIN, this._altMax());
        if (this.zA) this._applyAnchor();
        this.request(); return;
      }
      if (this.drag) {
        const dr = this.drag, now = performance.now();
        const dx = e.clientX - dr.lx, dy = e.clientY - dr.ly, dt = Math.max(1, now - dr.lt);
        dr.moved = Math.max(dr.moved, Math.hypot(e.clientX - dr.x0, e.clientY - dr.y0));
        const k = this.cam.alt / this._f(), lim = this._latLim();
        // quả cầu: kinh độ co theo cos(vĩ độ); bản đồ phẳng: mỗi điểm ảnh ứng một độ dài như nhau theo cả hai chiều
        const dlon = -dx * k / (this.t >= 1 ? 1 : Math.max(0.2, Math.cos(this.cam.lat * D2R))) / D2R, dlat = dy * k / D2R;
        this.cam.lon = normLon(this.cam.lon + dlon);
        this.cam.lat = clamp(this.cam.lat + dlat, -lim, lim);
        dr.vlon = lerp(dr.vlon, dlon / dt, 0.4); dr.vlat = lerp(dr.vlat, dlat / dt, 0.4);
        dr.lx = e.clientX; dr.ly = e.clientY; dr.lt = now;
        this.request();
      } else if (e.pointerType === 'mouse' || e.pointerType === 'pen') {
        this._mouse = { x: e.clientX - rect.left, y: e.clientY - rect.top };
        this._hover(this._mouse.x, this._mouse.y);
      }
    });
    const up = (e) => {
      this.pointers.delete(e.pointerId);
      cv.style.cursor = 'grab';
      if (this.pinch) { if (this.pointers.size < 2) { this.pinch = null; this.zA = null; } return; }
      const dr = this.drag; this.drag = null;
      if (!dr) return;
      const now = performance.now();
      if (e.type === 'pointerup' && dr.moved < 5 && now - dr.t0 < 600) {
        const rect = cv.getBoundingClientRect();
        const hit = this._pick(e.clientX - rect.left, e.clientY - rect.top);
        if (this.cb.click) this.cb.click(hit ? { ...hit, x: e.clientX - rect.left, y: e.clientY - rect.top } : null);
      } else if (now - dr.lt < 80 && Math.hypot(dr.vlon, dr.vlat) > 0.002) {
        this.inertia = { vlon: dr.vlon, vlat: dr.vlat };
        this.request();
      }
    };
    cv.addEventListener('pointerup', up);
    cv.addEventListener('pointercancel', up);
    cv.addEventListener('pointerleave', () => { this._mouse = null; if (!this.drag) this._hoverOut(); });
    cv.addEventListener('wheel', (e) => {
      e.preventDefault();
      if (this.morph) return;
      const dy = e.deltaMode === 1 ? e.deltaY * 33 : e.deltaY;
      this.target.alt = clamp(this.target.alt * Math.exp(dy * (e.ctrlKey ? 0.01 : 0.0014)), ALT_MIN, this._altMax());
      this.fly = null; this.inertia = null;
      if (this.t >= 1) this._anchorAt(...ndc(e)); else this.zA = null;
      this.request();
    }, { passive: false });
    cv.style.cursor = 'grab';
  }

  /* Điểm (lat, lon) dưới điểm ảnh (x, y), hoặc null (nền trời, ngoài bản đồ, đang chuyển). */
  _ray(x, y) {
    if (this.morph) return null;
    const v = new THREE.Vector3((x / this.w) * 2 - 1, -(y / this.h) * 2 + 1, 0.5).unproject(this.camera);
    const o = this.camera.position, d = v.sub(o).normalize();
    if (this.t >= 1) {
      const U = this.U, q = U.uQ.value, den = d.dot(q);
      if (den > -1e-9) return null;
      const tt = (1 - o.dot(q)) / den;
      if (tt <= 0) return null;
      const p = o.clone().addScaledVector(d, tt).sub(q);
      const lat = U.uPq.value + p.dot(U.uN.value) / D2R;
      if (lat > 90 || lat < -90) return null;
      return { lat, lon: normLon(U.uLon0.value + U.uDq.value + p.dot(U.uE.value) / D2R) };
    }
    const b = o.dot(d), c = o.lengthSq() - 1, disc = b * b - c;
    if (disc < 0) return null;
    const t = -b - Math.sqrt(disc);
    return t > 0 ? v2ll(o.clone().addScaledVector(d, t)) : null;
  }
  _pick(x, y) {
    const ll = this._ray(x, y);
    if (!ll) return null;
    const { lat, lon } = ll;
    const i = this.cellAt(lat, lon);
    return { lat, lon, i, fine: this.fineVisible ? this.regionCellAt(lat, lon) : -1 };
  }
  _hover(x, y) {
    if (this.morph) return;
    const hit = this._pick(x, y);
    const key = hit ? hit.i + ':' + hit.fine : '';
    if (key === this._hk) { if (hit && this.cb.hover) this.cb.hover({ ...hit, x, y, same: true }); return; }
    this._hk = key;
    if (!hit) { this._hoverOut(); return; }
    this.hoverCell = hit.i;
    this._hoverLine(hit.i);
    if (this.cb.hover) this.cb.hover({ ...hit, x, y });
  }
  _hoverOut() {
    this._hk = ''; this.hoverCell = -1;
    if (this.hoverLine.visible) { this.hoverLine.visible = false; this.request(); }
    if (this.cb.hover) this.cb.hover(null);
  }
  _hoverLine(i) {
    const show = this.cam.alt < 0.6 && i >= 0 && !this.morph;
    if (show) {
      const b = this.cellBox(i);
      const a = this.hoverLine.geometry.attributes.position, v = this._pt3 || (this._pt3 = new THREE.Vector3());
      [[b.s, b.w], [b.s, b.e], [b.n, b.e], [b.n, b.w]].forEach(([la, lo], k) => { this._w(la, lo, 1.0011, v); a.setXYZ(k, v.x, v.y, v.z); });
      a.needsUpdate = true;
    }
    this.hoverLine.visible = show;
    this.request();
  }

  // ---------------------------------------------------------------- vòng vẽ theo yêu cầu
  _resize() {
    const w = Math.max(1, this.el.clientWidth), h = Math.max(1, this.el.clientHeight);
    this.w = w; this.h = h;
    this.renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    this.renderer.setSize(w, h, false);
    this.renderer.domElement.style.width = '100%'; this.renderer.domElement.style.height = '100%';
    this.camera.aspect = w / h;
    this._update();
  }
  request() { if (!this._raf && !this._dead) this._raf = requestAnimationFrame((t) => this._frame(t)); }
  _frame(t) {
    this._raf = 0;
    const dt = this._last ? Math.min(64, t - this._last) : 16;
    this._last = t;
    let busy = false;
    const c = this.cam;
    if (this.morph) {
      const m = this.morph, u = m.hold !== undefined ? m.hold : clamp((performance.now() - m.t0) / m.dur, 0, 1), e = ease(u);
      if (u >= 1) this._finishMorph();
      else {
        this.t = lerp(m.from, m.to, e);
        c.alt = Math.exp(lerp(Math.log(m.alt0), Math.log(m.alt1), e)); this.target.alt = c.alt;
        busy = m.hold === undefined;
      }
    } else if (this.fly) {
      const f = this.fly, u = clamp((performance.now() - f.t0) / f.dur, 0, 1), e = ease(u);
      c.lat = lerp(f.from.lat, f.to.lat, e);
      c.lon = normLon(lerp(f.from.lon, f.to.lon, e));
      c.alt = clamp(Math.exp(lerp(Math.log(f.from.alt), Math.log(f.to.alt), e) + f.bump * Math.sin(Math.PI * u)), ALT_MIN, this._altMax());
      if (u >= 1) { c.alt = f.to.alt; this.fly = null; } else busy = true;
    } else {
      if (this.inertia) {
        const v = this.inertia, lim = this._latLim();
        c.lon = normLon(c.lon + v.vlon * dt);
        c.lat = clamp(c.lat + v.vlat * dt, -lim, lim);
        const decay = Math.exp(-dt / 320);
        v.vlon *= decay; v.vlat *= decay;
        const k = this._f() / c.alt * D2R;
        if (Math.hypot(v.vlon, v.vlat) * k < 0.01) this.inertia = null; else busy = true;
      }
      const lr = Math.log(this.target.alt / c.alt);
      if (Math.abs(lr) > 0.0008) { c.alt = clamp(c.alt * Math.exp(lr * (1 - Math.exp(-dt / 70))), ALT_MIN, this._altMax()); busy = true; }
      else { c.alt = this.target.alt; if (this.zA) { this._applyAnchor(); this.zA = null; } }
      if (busy && this.zA) this._applyAnchor();
    }
    if (!this.morph && this.t >= 1) { const lim = this._latLim(); c.lat = clamp(c.lat, -lim, lim); }
    this.U.uT.value = this.t;
    this.U.uK.value = this._k();
    this._update();
    if (busy && this.hoverCell >= 0 && this.hoverLine.visible) this._hoverLine(this.hoverCell);   // độ nổi của ô đổi theo độ cao
    if (busy && this._mouse && !this.drag) this._hover(this._mouse.x, this._mouse.y);   // tooltip theo kịp khi bản đồ đang chuyển động
    this._decorate();
    this.renderer.render(this.scene, this.camera);
    this._placeLabels();
    if (this.cb.view) this.cb.view({ lat: c.lat, lon: c.lon, alt: c.alt, fine: this.fineVisible, flat: this.flat });
    if (busy) this.request(); else this._last = 0;
  }
  _decorate() {
    const a = this.cam.alt, g = 1 - this.t;
    const s = (x0, x1, v) => clamp((v - x0) / (x1 - x0), 0, 1);
    const op = (m, v) => { m.uniforms.uOp.value = v; };
    this.atmoMat.uniforms.fade.value = s(0.04, 0.4, a) * g * g;
    this.atmo.visible = a > 0.05 && this.t < 0.7;
    op(this.grat.material, 0.22 * s(0.3, 1.2, a));
    if (this.b1) { this.b1.visible = a < PROV_ON; op(this.b1.material, 0.55 * (1 - s(0.6, PROV_ON, a))); }
    if (this.b0) op(this.b0.material, a < 0.5 ? 0.85 : 0.7);
    if (this.region) {
      this.region.mesh.visible = this.region.lines.visible = a < FINE_ON;
      op(this.region.mat, 1 - s(FINE_FULL, FINE_ON, a));
      op(this.region.lines.material, 0.6 * (1 - s(FINE_FULL, FINE_ON, a)));
    }
    if (this.hoverLine.visible && a >= 0.6) this.hoverLine.visible = false;
    const cp = this.t >= 1 && !this.morph;
    for (const o of this.reps) for (const x of o.userData.cp) x.visible = cp && o.visible;
  }
  _placeLabels() {
    if (!this.labels.length) return;
    const on = this.cam.alt < FINE_LABEL, cp = this.camera.position, v = this._pt4 || (this._pt4 = new THREE.Vector3());
    for (const l of this.labels) {
      if (!on) { l.el.style.display = 'none'; continue; }
      if (this.t < 0.5 && ll2v(l.lat, l.lon, 1.001, v).dot(cp) < 1) { l.el.style.display = 'none'; continue; }   // nằm sau quả cầu
      this._w(l.lat, l.lon, 1.001, l.v);
      const p = l.v.clone().project(this.camera);
      l.el.style.display = 'block';
      l.el.style.transform = `translate(${(p.x * 0.5 + 0.5) * this.w}px, ${(-p.y * 0.5 + 0.5) * this.h}px) translate(-50%, -50%)`;
    }
  }

  dispose() {
    this._dead = true;
    cancelAnimationFrame(this._raf);
    this._ro.disconnect();
    this.scene.traverse((o) => { if (o.geometry) o.geometry.dispose(); if (o.material) o.material.dispose(); });
    this.tex.dispose(); this.hlTex.dispose();
    this.renderer.dispose();
    this.renderer.forceContextLoss();
    this.renderer.domElement.remove(); this.labelsEl.remove();
  }
}
