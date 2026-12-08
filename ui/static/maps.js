/* Bản đồ ô lưới trên Leaflet. Ô, tỉnh và lớp chênh lệch vẽ được khi không có nền bản đồ. */
'use strict';

class CellMap {
  constructor(el, opts = {}) {
    this.el = el;
    this.map = L.map(el, { preferCanvas: true, zoomControl: true, minZoom: 5, maxZoom: 12, zoomSnap: 0.25, attributionControl: true });
    this.map.setView([13.2, 108], 7);
    this.tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, opacity: 0.55, attribution: '© OpenStreetMap' });
    this.tilesOn = opts.tiles === true;
    if (this.tilesOn) this.tiles.addTo(this.map);
    this.rects = [];
    this.cellLayer = L.layerGroup().addTo(this.map);
    this.edgeLayer = L.layerGroup().addTo(this.map);
    this.labelLayer = L.layerGroup().addTo(this.map);
    this.grid = false;
    this.tipFn = () => '';
    this.data = null;
  }

  setTiles(on) {
    this.tilesOn = on;
    if (on) this.tiles.addTo(this.map); else this.map.removeLayer(this.tiles);
  }

  setGrid(on) {
    this.grid = on;
    this.rects.forEach((r) => r.setStyle(on ? { stroke: true, weight: 0.6, color: '#ffffff', opacity: 0.7 } : { stroke: false }));
  }

  /* cells: {lat[], lon[], prov[]}; provinces: [{id,name}] */
  setCells(cells, provinces, g = 0.1) {
    this.data = { cells, provinces, g };
    this.cellLayer.clearLayers();
    this.edgeLayer.clearLayers();
    this.labelLayer.clearLayers();
    this.rects = cells.lat.map((la, i) => {
      const lo = cells.lon[i];
      const r = L.rectangle([[la, lo], [la + g, lo + g]], { stroke: false, fillColor: '#cccccc', fillOpacity: 0.8, interactive: true });
      r.bindTooltip(() => this.tipFn(i), { sticky: true, direction: 'top', className: 'cell-tip', opacity: 1 });
      r.addTo(this.cellLayer);
      return r;
    });
    this.setGrid(this.grid);
    this._edges(cells, g);
    this._labels(cells, provinces);
  }

  _edges(cells, g) {
    const key = (la, lo) => Math.round(la / g) + ',' + Math.round(lo / g);
    const at = new Map();
    cells.lat.forEach((la, i) => at.set(key(la, cells.lon[i]), cells.prov[i]));
    const segs = [];
    cells.lat.forEach((la, i) => {
      const lo = cells.lon[i], p = cells.prov[i];
      const nb = [
        [key(la, lo + g), [[la, lo + g], [la + g, lo + g]]],   // cạnh đông
        [key(la + g, lo), [[la + g, lo], [la + g, lo + g]]],   // cạnh bắc
        [key(la, lo - g), [[la, lo], [la + g, lo]]],           // cạnh tây
        [key(la - g, lo), [[la, lo], [la, lo + g]]],           // cạnh nam
      ];
      for (const [k, s] of nb) {
        const q = at.get(k);
        if (q === undefined || q !== p) segs.push(s);
      }
    });
    L.polyline(segs, { color: '#191919', weight: 1.4, opacity: 0.55, interactive: false }).addTo(this.edgeLayer);
  }

  _labels(cells, provinces) {
    const acc = provinces.map(() => ({ la: 0, lo: 0, n: 0 }));
    cells.lat.forEach((la, i) => { const a = acc[cells.prov[i]]; a.la += la; a.lo += cells.lon[i]; a.n++; });
    provinces.forEach((p, i) => {
      const a = acc[i];
      if (!a.n) return;
      const sp = document.createElement('span');
      sp.textContent = p.name;
      L.marker([a.la / a.n + 0.05, a.lo / a.n + 0.05], {
        interactive: false, keyboard: false,
        icon: L.divIcon({ className: 'prov-label', html: sp, iconSize: [0, 0] }),
      }).addTo(this.labelLayer);
    });
  }

  showLabels(on) {
    if (on) this.labelLayer.addTo(this.map); else this.map.removeLayer(this.labelLayer);
  }

  /* fn(i) -> {fill, opacity} */
  paint(fn) {
    this.rects.forEach((r, i) => {
      const c = fn(i);
      r.setStyle({ fillColor: c.fill || '#cccccc', fillOpacity: c.opacity === undefined ? 0.82 : c.opacity });
    });
  }

  setTip(fn) { this.tipFn = fn; }

  fit(indices) {
    if (!this.data) return;
    const { cells, g } = this.data;
    const ids = indices && indices.length ? indices : cells.lat.map((_, i) => i);
    let s = 99, w = 999, n = -99, e = -999;
    ids.forEach((i) => { s = Math.min(s, cells.lat[i]); n = Math.max(n, cells.lat[i] + g); w = Math.min(w, cells.lon[i]); e = Math.max(e, cells.lon[i] + g); });
    this.map.invalidateSize();
    this.map.fitBounds([[s, w], [n, e]], { padding: [24, 24], maxZoom: 10 });
  }

  refresh() { this.map.invalidateSize(); }
}

function legendEl(items, title) {
  return h('div', { class: 'legend' }, title ? h('div', { class: 'lg-title' }, title) : null, items);
}
