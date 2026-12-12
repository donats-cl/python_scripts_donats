/* GenshinTracker overlay UI. Protocol:
 *   GT.init({worldSize, flipY, tilesUrl})
 *   GT.setPoints([{id,x,y,kind,status,name}])
 *   GT.update({player, focus, stats, toast})
 *   GT.setStatus(id, status) / GT.setMode(m) / GT.setClickThrough(b)
 *   bridge.mark(id, status) -> python
 */
(function () {
  const COLORS = {
    chest: '#b9c4d4',
    exquisite: '#7fd0ff',
    precious: '#c79bff',
    luxurious: '#ffc85c',
    other: '#9aa4b2',
  };

  let W = 8192;
  let flipY = true;
  let map = null;
  let cluster = null;
  let playerMarker = null;
  let bridge = null;
  let points = new Map();      // id -> {data, layer}
  let activeKinds = new Set(['chest', 'exquisite', 'precious', 'luxurious']);
  let hideOpened = true;
  let lastFocus = null;

  const el = (id) => document.getElementById(id);
  const ll = (x, y) => [flipY ? W - y : y, x];

  function toast(msg) {
    const t = el('toast');
    t.textContent = msg;
    t.classList.add('show');
    clearTimeout(t._h);
    t._h = setTimeout(() => t.classList.remove('show'), 2200);
  }

  function visible(p) {
    if (!activeKinds.has(p.kind)) return false;
    if (hideOpened && p.status) return false;
    return true;
  }

  function styleOf(p) {
    const done = !!p.status;
    return {
      radius: done ? 4 : 6,
      color: done ? '#4a5568' : 'rgba(0,0,0,0.65)',
      weight: 1.5,
      fillColor: done ? '#4a5568' : (COLORS[p.kind] || COLORS.other),
      fillOpacity: done ? 0.45 : 0.95,
      dashArray: done ? '2,3' : null,
    };
  }

  function makeLayer(p) {
    const m = L.circleMarker(ll(p.x, p.y), styleOf(p));
    m.on('click', (ev) => {
      L.DomEvent.stop(ev);
      const next = p.status ? '' : 'opened';
      p.status = next;
      m.setStyle(styleOf(p));
      if (hideOpened) refreshVisibility();
      if (bridge) bridge.mark(p.id, next);
      toast(next ? 'Отмечен: ' + (p.name || p.id) : 'Снята отметка: ' + (p.name || p.id));
    });
    m.bindTooltip(`${p.name || p.id} · ${p.kind}`, { direction: 'top', offset: [0, -6] });
    return m;
  }

  function refreshVisibility() {
    for (const [, rec] of points) {
      const want = visible(rec.data);
      const has = cluster.hasLayer(rec.layer);
      if (want && !has) cluster.addLayer(rec.layer);
      if (!want && has) cluster.removeLayer(rec.layer);
    }
  }

  const GT = {
    init(opts) {
      W = opts.worldSize || 8192;
      flipY = opts.flipY !== false;
      const bounds = L.latLngBounds([[0, 0], [W, W]]);
      map = L.map('map', {
        crs: L.CRS.Simple,
        minZoom: -4,
        maxZoom: 6,
        zoomControl: true,
        attributionControl: false,
        maxBounds: bounds.pad(0.15),
        zoomSnap: 0.25,
        preferCanvas: true,
      });
      map.fitBounds(bounds);

      if (opts.tilesUrl) {
        L.tileLayer(opts.tilesUrl, {
          tileSize: 256,
          noWrap: true,
          bounds: bounds,
          minZoom: 0,
          maxZoom: 5,
          opacity: 0.9,
        }).addTo(map);
      }

      cluster = L.markerClusterGroup({
        chunkedLoading: true,
        maxClusterRadius: 44,
        disableClusteringAtZoom: 3,
      }).addTo(map);

      document.querySelectorAll('#filters .chip[data-kind]').forEach((btn) => {
        btn.addEventListener('click', () => {
          const kind = btn.dataset.kind;
          if (activeKinds.has(kind)) { activeKinds.delete(kind); btn.classList.remove('on'); }
          else { activeKinds.add(kind); btn.classList.add('on'); }
          refreshVisibility();
        });
      });
      const ho = el('hide-opened');
      ho.addEventListener('click', () => {
        hideOpened = !hideOpened;
        ho.classList.toggle('on', hideOpened);
        refreshVisibility();
      });

      if (window.QWebChannel && window.qt && qt.webChannelTransport) {
        new QWebChannel(qt.webChannelTransport, (ch) => {
          bridge = ch.objects.bridge;
          bridge.ready();
        });
      } else {
        console.log('QWebChannel unavailable: standalone preview mode');
      }
    },

    setPoints(list) {
      points.clear();
      cluster.clearLayers();
      list.forEach((p) => {
        const data = { id: p.id, x: p.x, y: p.y, kind: p.kind, status: p.status || '', name: p.name || '' };
        const layer = makeLayer(data);
        points.set(data.id, { data, layer });
        if (visible(data)) cluster.addLayer(layer);
      });
    },

    setStatus(id, status) {
      const rec = points.get(id);
      if (!rec) return;
      rec.data.status = status || '';
      rec.layer.setStyle(styleOf(rec.data));
      if (hideOpened) refreshVisibility();
    },

    update(st) {
      if (st.stats) {
        const s = st.stats;
        el('stat').textContent = `${s.done || 0} / ${s.total || 0}`;
      }
      if (st.player) {
        const pos = ll(st.player.x, st.player.y);
        if (!playerMarker) {
          playerMarker = L.marker(pos, {
            icon: L.divIcon({ className: '', html: '<div class="player"></div>', iconSize: [14, 14] }),
            interactive: false,
            zIndexOffset: 1000,
          }).addTo(map);
        } else {
          playerMarker.setLatLng(pos);
        }
        el('gps').textContent = st.player.score ? `${st.player.score.toFixed(2)}` : 'ok';
        if (st.focus) {
          const far = !lastFocus || Math.abs(st.focus.x - lastFocus.x) > 2 || Math.abs(st.focus.y - lastFocus.y) > 2;
          if (far) {
            lastFocus = st.focus;
            map.panTo(ll(st.focus.x, st.focus.y), { animate: true, duration: 0.4 });
          }
        }
      } else {
        el('gps').textContent = '—';
      }
      if (st.toast) toast(st.toast);
      if (st.mode) GT.setMode(st.mode);
    },

    setMode(mode) {
      document.body.classList.toggle('hud', mode === 'hud');
      if (mode === 'hud') {
        document.querySelectorAll('#filters, #hud').forEach((n) => (n.style.display = 'none'));
      } else {
        document.querySelectorAll('#filters, #hud').forEach((n) => (n.style.display = ''));
      }
      setTimeout(() => map && map.invalidateSize(), 60);
    },

    setClickThrough(on) {
      document.body.classList.toggle('clickthrough', !!on);
    },

    center(x, y) {
      if (map) map.setView(ll(x, y), 1);
    },
  };

  window.GT = GT;
})();
