/**
 * WeatherMaps — Interactive GFS weather map viewer.
 *
 * Tile-server architecture:
 *  - Shade overlay  → server-rendered PNG tiles (Leaflet tile layer)
 *  - Isoline contours → client-side marching squares from /api/data/...
 *  - Wind barbs       → client-side rendering from /api/data/...
 *  - Click-to-inspect → /api/inspect/... API calls
 */
(function () {
  'use strict';

  var API_BASE = '/api/';
  var MISSING = -9999.0;

  // ---- State ----
  var state = {
    model: '',
    shade: 't2m',
    isoline: 'none',
    wind: 'none',
    stepIdx: 0,
    steps: [],
    step: 0,
    clickedLatLng: null,
    clickDotDiv: null,
    clickPopupDiv: null,
  };

  // ---- Render cache ----
  var renderCache = {};

  // ---- DOM refs ----
  var selModel    = document.getElementById('sel-model');
  var selShade    = document.getElementById('sel-shade');
  var selIsoline  = document.getElementById('sel-isoline');
  var selWind     = document.getElementById('sel-wind');
  var selIsoWidth = document.getElementById('iso-width');
  var selIsoColor = document.getElementById('iso-color');
  var selWindColor = document.getElementById('wind-color');
  var selWindDensity = document.getElementById('wind-density');
  var selStep     = document.getElementById('sel-step');
  var stepLabel   = document.getElementById('step-label');
  var btnPrev     = document.getElementById('btn-step-prev');
  var btnNext     = document.getElementById('btn-step-next');
  var initLabel   = document.getElementById('init-label');
  var mapDiv      = document.getElementById('map');
  var loadingEl   = null;
  var colorbarEl  = null;
  var btnSkewT = null;

  // ---- Map ----
  var map = L.map('map', {
    center: [46, 18],
    zoom: 2,
    minZoom: 2,
    zoomControl: true,
    attributionControl: true,
    maxBounds: [[-85, -180], [85, 180]],
    maxBoundsViscosity: 1.0,
  });

  L.tileLayer('https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> &copy; <a href="https://carto.com/">CARTO</a>',
    maxZoom: 12,
    noWrap: true,
  }).addTo(map);

  // ---- Canvas layers (none; shade + isoline + wind are tile layers) ----
  var shadeTileLayer = null;
  var isoTileLayer = null;
  var windTileLayer = null;

  // ---- Loading indicator ----
  function createLoadingIndicator() {
    loadingEl = document.createElement('div');
    loadingEl.className = 'weather-loading';
    loadingEl.innerHTML = '<span class="weather-loading__spinner"></span> Loading...';
    mapDiv.appendChild(loadingEl);
  }

  function showLoading(show) {
    if (loadingEl) loadingEl.classList.toggle('active', show);
  }

  // ---- Colorbar ----
  function createColorbar() {
    colorbarEl = document.createElement('div');
    colorbarEl.className = 'weather-colorbar';
    mapDiv.appendChild(colorbarEl);
  }

  function updateColorbar(varName) {
    if (!colorbarEl) return;
    var preset = Colormaps.getPreset(varName);
    if (!preset) { colorbarEl.classList.remove('active'); return; }

    var vmin = preset.vmin, vmax = preset.vmax;
    var pageH = window.innerHeight;
    var barH = Math.min(400, Math.max(180, Math.floor((pageH - 110) * 0.45)));
    var mapPanelEl = document.getElementById('map-panel');
    if (mapPanelEl) {
      var maxBarH = mapPanelEl.getBoundingClientRect().height - 40;
      barH = Math.min(barH, maxBarH);
    }

    if (preset.discrete && preset.colors && preset.ticks && preset.ticks.length === preset.colors.length) {
      var n = preset.ticks.length;
      var ticks = preset.ticks;
      var colors = preset.colors;
      var labelTicks = preset.labelTicks;

      var mid = [-Infinity];
      for (var ti = 0; ti < n - 1; ti++) { mid.push((ticks[ti] + ticks[ti + 1]) / 2); }
      mid.push(Infinity);

      var bandsHtml = '';
      var ticksHtml = '';
      var uniformH = barH / n;

      for (var bi = 0; bi < n; bi++) {
        var coldIdx = n - 1 - bi;
        var colTop = colors[coldIdx];
        bandsHtml += '<div style="position:absolute;top:' + (bi * uniformH).toFixed(1) + 'px;height:' + uniformH.toFixed(1) +
          'px;left:0;right:0;background:rgb(' + colTop.join(',') + ');"></div>';
        if (!labelTicks || labelTicks.indexOf(ticks[coldIdx]) !== -1) {
          ticksHtml += '<span style="position:absolute;right:0;top:' + (bi * uniformH).toFixed(1) +
            'px;transform:translateY(-50%);line-height:1;font-size:0.7rem;color:var(--slate-700);' +
            'font-weight:500;">' + (varName === 'tp' ? ticks[coldIdx].toFixed(2) : Number.isInteger(ticks[coldIdx]) ? ticks[coldIdx].toString() : ticks[coldIdx].toFixed(2)) + '</span>';
        }
      }

      colorbarEl.innerHTML =
        '<div class="weather-colorbar__wrap">' +
          '<div class="weather-colorbar__labels weather-colorbar__labels-col" style="display:block;padding-left:0;position:relative;height:' + barH + 'px;">' +
            ticksHtml +
          '</div>' +
          '<div class="weather-colorbar__gradient" style="position:relative;height:' + barH + 'px;overflow:hidden;border:1px solid var(--slate-300);">' +
            bandsHtml +
          '</div>' +
        '</div>' +
        '<div style="text-align:right;font-size:0.65rem;color:var(--slate-500);">' + (preset.unit || '') + '</div>';
    } else {
      preset.cm = preset.cm || Colormaps.thermal;
      var lut2 = Colormaps.buildLUT(preset.cm, 256);
      var gradCanvas2 = document.createElement('canvas');
      gradCanvas2.width = 1;
      gradCanvas2.height = 256;
      var gctx2 = gradCanvas2.getContext('2d');
      var imgData2 = gctx2.createImageData(1, 256);
      for (var i2 = 0; i2 < 256; i2++) {
        var o2 = i2 * 4, so2 = (255 - i2) * 4;
        imgData2.data[o2] = lut2[so2];
        imgData2.data[o2 + 1] = lut2[so2 + 1];
        imgData2.data[o2 + 2] = lut2[so2 + 2];
        imgData2.data[o2 + 3] = 255;
      }
      gctx2.putImageData(imgData2, 0, 0);

      colorbarEl.innerHTML =
        '<div class="weather-colorbar__wrap">' +
          '<div class="weather-colorbar__labels" style="height:' + barH + 'px;">' +
            '<span>' + fmtVal(vmax) + '</span>' +
            '<span>' + fmtVal((vmin + vmax) / 2) + '</span>' +
            '<span>' + fmtVal(vmin) + '</span>' +
          '</div>' +
          '<div class="weather-colorbar__gradient" style="height:' + barH + 'px;background-image:url(' +
            gradCanvas2.toDataURL() + ');background-size:100% 100%;"></div>' +
        '</div>' +
        '<div style="text-align:right;font-size:0.65rem;color:var(--slate-500);">' + (preset.unit || '') + '</div>';
    }
    colorbarEl.classList.add('active');
  }

  function fmtVal(v) {
    if (Math.abs(v) >= 1e6) return (v / 1e6).toFixed(1) + 'M';
    if (Math.abs(v) >= 10000) return (v / 100).toFixed(0);
    if (Math.abs(v) >= 100) return v.toFixed(0);
    if (Math.abs(v) >= 10) return v.toFixed(1);
    return v.toFixed(2);
  }

  // ---- Data loading ----
  var CACHE = {};

  function fetchJSON(url) {
    return fetch(url).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + url);
      return r.json();
    });
  }

  function loadMeta(varName) {
    if (CACHE[varName] && CACHE[varName].meta) {
      if (CACHE[varName]._model !== state.model) {
        delete CACHE[varName];
      } else {
        return Promise.resolve(CACHE[varName]);
      }
    }
    if (CACHE[varName] && CACHE[varName]._loading) {
      return CACHE[varName]._loading;
    }

    var promise = fetchJSON('data/preprocessed/' + state.model + '/00/' + varName + '.json?v=' + Date.now()).then(function (meta) {
      if (!CACHE[varName]) CACHE[varName] = {};
      CACHE[varName]._model = state.model;
      CACHE[varName].meta = meta;
      CACHE[varName]._steps = CACHE[varName]._steps || {};
      CACHE[varName]._busy = CACHE[varName]._busy || {};
      delete CACHE[varName]._loading;
      return CACHE[varName];
    }).catch(function (err) {
      if (CACHE[varName]) delete CACHE[varName]._loading;
      throw err;
    });

    var entry = CACHE[varName] || {};
    entry._loading = promise;
    CACHE[varName] = entry;
    return promise;
  }

  function ensureStepData(varName, stepIdx) {
    var cached = CACHE[varName];
    if (!cached || !cached.meta) return Promise.reject(new Error('No metadata for ' + varName));

    if (cached._steps[stepIdx] !== undefined) {
      return Promise.resolve(cached._steps[stepIdx]);
    }
    if (cached._busy[stepIdx]) {
      return cached._busy[stepIdx];
    }

    var meta = cached.meta;
    var url = API_BASE + 'data/' + state.model + '/' + varName + '/' + stepIdx;

    var promise = fetch(url).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + url);
      return r.arrayBuffer();
    }).then(function (buf) {
      var nlat = meta.nlat, nlon = meta.nlon;

      if (meta.components) {
        var data32 = new Float32Array(buf);
        var result = {
          u: new Float32Array(data32.buffer, 0, nlat * nlon),
          v: new Float32Array(data32.buffer, nlat * nlon * 4, nlat * nlon),
          nlat: nlat, nlon: nlon,
        };
      } else {
        var result = new Float32Array(buf);
      }

      cached._steps[stepIdx] = result;
      delete cached._busy[stepIdx];

      var keys = Object.keys(cached._steps);
      while (keys.length > 5) {
        delete cached._steps[keys.shift()];
      }

      _preloadNearby(varName, stepIdx);
      return result;
    }).catch(function (err) {
      delete cached._busy[stepIdx];
      throw err;
    });

    cached._busy[stepIdx] = promise;
    return promise;
  }

  function _preloadNearby(varName, stepIdx) {
    var cached = CACHE[varName];
    if (!cached) return;
    var steps = cached.meta.steps;
    for (var d = -1; d <= 1; d += 2) {
      var next = stepIdx + d;
      if (next >= 0 && next < steps.length &&
          cached._steps[next] === undefined && !cached._busy[next]) {
        ensureStepData(varName, next).catch(function () {});
      }
    }
  }

  // ---- Meteogram panel open / close ----
  var meteogramPanel = document.getElementById('meteogram-panel');
  var panelDivider = document.getElementById('panel-divider');

  function openMeteogramPanel() {
    meteogramPanel.classList.add('open');
    panelDivider.classList.add('open');
    meteogramPanel.style.flex = '';
    meteogramPanel.style.width = '';
    map.invalidateSize();
  }

  function closeMeteogramPanel() {
    meteogramPanel.classList.remove('open');
    panelDivider.classList.remove('open');
    meteogramPanel.style.flex = '';
    meteogramPanel.style.width = '';
    setTimeout(function () { map.invalidateSize(); }, 400);
  }

  // ---- Click handler ----
  function handleMapClick(e) {
    var lat = e.latlng.lat;
    var lon = e.latlng.lng;
    state.clickedLatLng = [lat, lon];

    openMeteogramPanel();

    var pt = map.latLngToContainerPoint([lat, lon]);
    state.clickDotDiv.style.left = (pt.x - 6) + 'px';
    state.clickDotDiv.style.top = (pt.y - 6) + 'px';
    state.clickDotDiv.style.display = 'block';

    var latStr = Math.abs(lat).toFixed(2) + '\u00B0 ' + (lat >= 0 ? 'N' : 'S');
    var lonStr = Math.abs(lon).toFixed(2) + '\u00B0 ' + (lon >= 0 ? 'E' : 'W');
    state.clickPopupDiv.innerHTML = latStr + '&ensp;' + lonStr + '<br>—';
    state.clickPopupDiv.style.left = (pt.x + 8) + 'px';
    state.clickPopupDiv.style.top = (pt.y - 6) + 'px';
    state.clickPopupDiv.style.transform = 'translateY(-100%)';
    state.clickPopupDiv.style.display = 'block';

    if (state.shade !== 'none') {
      var preset = Colormaps.getPreset(state.shade);
      var inspectUrl = API_BASE + 'inspect/' + state.model + '/' + state.shade +
        '/' + state.step + '?lat=' + lat.toFixed(6) + '&lon=' + lon.toFixed(6);
      fetch(inspectUrl).then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      }).then(function (data) {
        var val = data.speed_ms !== undefined ? data.speed_ms : data.value;
        var valStr = (val !== null && val !== undefined) ? val.toFixed(2) + ' ' + preset.unit : '—';
        state.clickPopupDiv.innerHTML = latStr + '&ensp;' + lonStr +
          '<br>' + valStr;
      }).catch(function () {
        state.clickPopupDiv.innerHTML = latStr + '&ensp;' + lonStr + '<br>—';
      });
    }

    if (btnSkewT) btnSkewT.disabled = false;

    document.getElementById('meteogram-chart').innerHTML =
        '<div class="weather-panel__placeholder">Loading...</div>';

    var meteoUrl = API_BASE + 'meteogram/' + state.model +
      '?lat=' + lat.toFixed(6) + '&lon=' + lon.toFixed(6);

    fetch(meteoUrl).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status);
      return r.json();
    }).then(function (data) {
      Meteogram.renderMeteogram(data, 'meteogram-chart');
    }).catch(function (err) {
      console.error('Meteogram fetch error:', err);
      document.getElementById('meteogram-chart').innerHTML =
        '<div class="weather-panel__placeholder">Data unavailable</div>';
    });
  }

  // ---- Tile preloading ----
  function preloadTiles(urlFn, stepIdx, coords) {
    var offset = 3;
    var stepsLen = state.steps.length;
    for (var d = -offset; d <= offset; d++) {
      if (d === 0) continue;
      var adj = stepIdx + d;
      if (adj >= 0 && adj < stepsLen) {
        var img = new Image();
        img.src = urlFn(adj, coords);
      }
    }
  }

  // ---- Shade tile layer ----
  function updateShadeLayer() {
    if (state.shade === 'none') {
      if (shadeTileLayer) { map.removeLayer(shadeTileLayer); shadeTileLayer = null; }
      return;
    }

    if (shadeTileLayer && (shadeTileLayer._shadeVar !== state.shade ||
                           shadeTileLayer._shadeModel !== state.model)) {
      map.removeLayer(shadeTileLayer);
      shadeTileLayer = null;
    }

    if (!shadeTileLayer) {
      shadeTileLayer = L.tileLayer('', {
        maxZoom: 12,
        opacity: 0.7,
        tileSize: 256,
      });
      shadeTileLayer._shadeVar = state.shade;
      shadeTileLayer._shadeModel = state.model;

      shadeTileLayer._urlFn = function (step, coords) {
        return '/tiles/' + state.model + '/' + shadeTileLayer._shadeVar + '/' + step +
          '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png';
      };
      shadeTileLayer.on('tileload', function (e) {
        if (shadeTileLayer._step === state.stepIdx) {
          preloadTiles(shadeTileLayer._urlFn, state.stepIdx, e.coords);
        }
      });

      shadeTileLayer.addTo(map);
    }

    shadeTileLayer._step = state.stepIdx;
    var self = shadeTileLayer;
    shadeTileLayer.getTileUrl = function (coords) {
      return '/tiles/' + state.model + '/' + self._shadeVar + '/' + self._step +
        '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png';
    };
    shadeTileLayer.redraw();
  }

  // ---- Isoline tile layer ----
  function updateIsolineLayer() {
    if (state.isoline === 'none') {
      if (isoTileLayer) { map.removeLayer(isoTileLayer); isoTileLayer = null; }
      return;
    }

    if (isoTileLayer && (isoTileLayer._isoVar !== state.isoline ||
                         isoTileLayer._isoModel !== state.model)) {
      map.removeLayer(isoTileLayer);
      isoTileLayer = null;
    }

    if (!isoTileLayer) {
      isoTileLayer = L.tileLayer('', {
        maxZoom: 12,
        opacity: 1.0,
        tileSize: 256,
      });
      isoTileLayer._isoVar = state.isoline;
      isoTileLayer._isoModel = state.model;

      isoTileLayer._urlFn = function (step, coords) {
        return '/isoline/' + state.model + '/' + isoTileLayer._isoVar + '/' + step +
          '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png' +
          '?width=' + selIsoWidth.value + '&color=' + (selIsoColor.checked ? '1' : '0');
      };
      isoTileLayer.on('tileload', function (e) {
        if (isoTileLayer._step === state.stepIdx) {
          preloadTiles(isoTileLayer._urlFn, state.stepIdx, e.coords);
        }
      });

      isoTileLayer.addTo(map);
      isoTileLayer.bringToFront();
    }

    isoTileLayer._step = state.stepIdx;
    var self2 = isoTileLayer;
    isoTileLayer.getTileUrl = function (coords) {
      return '/isoline/' + state.model + '/' + self2._isoVar + '/' + self2._step +
        '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png' +
        '?width=' + selIsoWidth.value + '&color=' + (selIsoColor.checked ? '1' : '0');
    };
    isoTileLayer.redraw();
  }

  // ---- Wind barb tile layer ----
  function updateWindLayer() {
    if (state.wind === 'none') {
      if (windTileLayer) { map.removeLayer(windTileLayer); windTileLayer = null; }
      return;
    }

    if (windTileLayer && (windTileLayer._windVar !== state.wind ||
                          windTileLayer._windModel !== state.model)) {
      map.removeLayer(windTileLayer);
      windTileLayer = null;
    }

    if (!windTileLayer) {
      windTileLayer = L.tileLayer('', {
        maxZoom: 12,
        opacity: 1.0,
        tileSize: 256,
      });
      windTileLayer._windVar = state.wind;
      windTileLayer._windModel = state.model;

      windTileLayer._urlFn = function (step, coords) {
        return '/windbarbs/' + state.model + '/' + windTileLayer._windVar + '/' + step +
          '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png' +
          '?color=' + (selWindColor.checked ? '1' : '0') +
          '&density=' + selWindDensity.value;
      };
      windTileLayer.on('tileload', function (e) {
        if (windTileLayer._step === state.stepIdx) {
          preloadTiles(windTileLayer._urlFn, state.stepIdx, e.coords);
        }
      });

      windTileLayer.addTo(map);
      windTileLayer.bringToFront();
    }

    windTileLayer._step = state.stepIdx;
    var self3 = windTileLayer;
    windTileLayer.getTileUrl = function (coords) {
      return '/windbarbs/' + state.model + '/' + self3._windVar + '/' + self3._step +
        '/' + coords.z + '/' + coords.x + '/' + coords.y + '.png' +
        '?color=' + (selWindColor.checked ? '1' : '0') +
        '&density=' + selWindDensity.value;
    };
    windTileLayer.redraw();
  }

  function renderAll() {
  }

  // ---- Event handlers ----
  function onShadeChange() {
    state.shade = selShade.value;
    if (state.shade !== 'none') {
      showLoading(true);
      var promise = loadMeta(state.shade);
      if (state.shade === 'd2m') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/d2.rgb', 'd2m'); });
      } else if (state.shade === 'rh700') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/rh700.rgb', 'rh700'); });
      } else if (state.shade === 'tmp850') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/t850.rgb', 'tmp850'); });
      } else if (state.shade === 'tmp700') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/t700.rgb', 'tmp700'); });
      } else if (state.shade === 'tmp500') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/t500.rgb', 'tmp500'); });
      } else if (state.shade === 'tmp300') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/t300.rgb', 'tmp300'); });
      } else if (state.shade === 'tmp200') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/t200.rgb', 'tmp200'); });
      } else if (state.shade === 'rvort850') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/vorticity.rgb', 'rvort850'); });
      } else if (state.shade === 'rvort700') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/vorticity.rgb', 'rvort700'); });
      } else if (state.shade === 'rvort500') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/vorticity.rgb', 'rvort500'); });
      } else if (state.shade === 'wind10m') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind10m'); });
      } else if (state.shade === 'wind850') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind850'); });
      } else if (state.shade === 'wind700') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind700'); });
      } else if (state.shade === 'wind500') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind500'); });
      } else if (state.shade === 'wind300') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind300'); });
      } else if (state.shade === 'wind200') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ws.rgb', 'wind200'); });
      } else if (state.shade === 'thickness') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/thickness.rgb', 'thickness'); });
      } else if (state.shade === 'hgt850') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ncv_bright.rgb', 'hgt850'); });
      } else if (state.shade === 'hgt700') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ncv_bright.rgb', 'hgt700'); });
      } else if (state.shade === 'hgt500') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/hgt500.rgb', 'hgt500'); });
      } else if (state.shade === 'hgt300') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ncv_bright.rgb', 'hgt300'); });
      } else if (state.shade === 'hgt200') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/ncv_bright.rgb', 'hgt200'); });
      } else if (state.shade === 'tp') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/precip.rgb', 'tp'); });
      } else if (state.shade === 'prmsl') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/cmp_flux.rgb', 'prmsl'); });
      } else if (state.shade === 'cape') {
        promise = promise.then(function () { return Colormaps.loadCustom('data/cmaps/cape.rgb', 'cape'); });
      }
      promise.then(function () {
        updateColorbar(state.shade);
        updateShadeLayer();
        showLoading(false);
        refreshClick();
      }).catch(function () { showLoading(false); });
    } else {
      updateColorbar('none');
      updateShadeLayer();
      refreshClick();
    }
  }

  function onIsolineChange() {
    state.isoline = selIsoline.value;
    if (state.isoline !== 'none') {
      showLoading(true);
      loadMeta(state.isoline).then(function () {
        updateIsolineLayer();
        showLoading(false);
        refreshClick();
      }).catch(function () { showLoading(false); });
    } else {
      updateIsolineLayer();
      refreshClick();
    }
  }

  function onWindChange() {
    state.wind = selWind.value;
    updateWindLayer();
  }

  function onModelChange() {
    state.model = selModel.value;
    CACHE = {};
    renderCache = {};
    state.stepIdx = 0;
    state.steps = [];
    state.step = 0;

    showLoading(true);
    loadMeta(state.shade !== 'none' ? state.shade : 't2m').then(function (cached) {
      state.steps = cached.meta.steps;
      state.stepIdx = 0;
      state.step = state.steps[state.stepIdx];
      selStep.setAttribute('max', state.steps.length - 1);
      selStep.value = state.stepIdx;
      var cycle = getCycleStr();
      stepLabel.innerHTML = cycle ? formatValidTime(cycle, state.step) : '+' + state.step + 'h';
      if (cycle && initLabel) initLabel.innerHTML = cycle.slice(0, 4) + '-' + cycle.slice(4, 6) + '-' + cycle.slice(6, 8) + ' ' + cycle.slice(8, 10) + 'Z';

      return onShadeChange().then(function() {
        onIsolineChange();
        onWindChange();
      });
    }).catch(function (err) {
      console.error(err);
      showLoading(false);
    });
  }

  function formatValidTime(cycleStr, stepHours) {
    var y = cycleStr.slice(0, 4);
    var m = parseInt(cycleStr.slice(4, 6)) - 1;
    var d = parseInt(cycleStr.slice(6, 8));
    var h = parseInt(cycleStr.slice(8, 10)) + stepHours;
    var dt = new Date(Date.UTC(y, m, d, h));
    return dt.getUTCFullYear() + '-' +
      String(dt.getUTCMonth() + 1).padStart(2, '0') + '-' +
      String(dt.getUTCDate()).padStart(2, '0') + ' ' +
      String(dt.getUTCHours()).padStart(2, '0') + 'Z';
  }

  function getCycleStr() {
    for (var k in CACHE) {
      if (CACHE[k] && CACHE[k].meta && CACHE[k].meta.cycle) {
        return CACHE[k].meta.cycle;
      }
    }
    return null;
  }

  function onStepChange() {
    state.stepIdx = parseInt(selStep.value);
    state.step = state.steps[state.stepIdx] || 0;
    var cycle = getCycleStr();
    stepLabel.innerHTML = cycle ? formatValidTime(cycle, state.step) : '+' + state.step + 'h';
    if (cycle && initLabel) initLabel.innerHTML = cycle.slice(0, 4) + '-' + cycle.slice(4, 6) + '-' + cycle.slice(6, 8) + ' ' + cycle.slice(8, 10) + 'Z';
    updateShadeLayer();
    updateIsolineLayer();
    updateWindLayer();
    renderAll();
    refreshClick();
  }

  function onStepPrev() {
    if (state.stepIdx > 0) { selStep.value = state.stepIdx - 1; onStepChange(); }
  }

  function onStepNext() {
    if (state.stepIdx < selStep.max) { selStep.value = state.stepIdx + 1; onStepChange(); }
  }

  function onMapMove() {
    if (state.clickedLatLng && state.clickDotDiv.style.display !== 'none') {
      var pt = map.latLngToContainerPoint(state.clickedLatLng);
      state.clickDotDiv.style.left = (pt.x - 6) + 'px';
      state.clickDotDiv.style.top = (pt.y - 6) + 'px';
      state.clickPopupDiv.style.left = (pt.x + 8) + 'px';
      state.clickPopupDiv.style.top = (pt.y - 6) + 'px';
    }
  }

  function onMapResize() {
  }

  function refreshClick() {
    if (state.clickedLatLng && meteogramPanel.classList.contains('open')) {
      handleMapClick({ latlng: { lat: state.clickedLatLng[0], lng: state.clickedLatLng[1] } });
    }
  }

  // ---- Init ----
  function init() {
    btnSkewT = document.createElement('button');
    btnSkewT.id = 'btn-skewt';
    btnSkewT.className = 'btn-skewt';
    btnSkewT.textContent = 'Skew-T ↗';
    btnSkewT.disabled = true;
    btnSkewT.addEventListener('click', function () {
      if (!state.clickedLatLng) return;
      var lat = state.clickedLatLng[0];
      var lon = state.clickedLatLng[1];
      var w = 1330;
      var h = 900;
      var left = (screen.width - w) / 2;
      var top = (screen.height - h) / 2;
      var url = '/skewt?model=' + state.model + '&step=' + state.stepIdx +
        '&lat=' + lat.toFixed(6) + '&lon=' + lon.toFixed(6);
      window.open(url, 'skewt-window', 'width=' + w + ',height=' + h +
        ',left=' + left + ',top=' + top + ',resizable=yes,scrollbars=no');
    });

    createLoadingIndicator();
    createColorbar();

    mapDiv.appendChild(btnSkewT);

    var meteogramCloseBtn = document.getElementById('meteogram-close');
    if (meteogramCloseBtn) {
      meteogramCloseBtn.addEventListener('click', function () {
        closeMeteogramPanel();
      });
    }

    state.clickDotDiv = document.createElement('div');
    state.clickDotDiv.id = 'click-dot';
    state.clickDotDiv.style.cssText = 'position:absolute;width:12px;height:12px;border-radius:50%;' +
      'background:#ff0000;border:2px solid #990000;z-index:9999;pointer-events:none;display:none;';
    mapDiv.appendChild(state.clickDotDiv);

    state.clickPopupDiv = document.createElement('div');
    state.clickPopupDiv.id = 'click-popup';
    state.clickPopupDiv.style.cssText = 'position:absolute;padding:4px 10px;' +
      'background:rgba(255,255,255,0.85);' +
      'border:1px solid #ccc;border-radius:4px;box-shadow:0 1px 5px rgba(0,0,0,0.3);' +
      'z-index:10000;pointer-events:none;display:none;font-size:12px;' +
      'font-family:monospace;white-space:nowrap;color:#333;';
    mapDiv.appendChild(state.clickPopupDiv);

    var borderPane = map.createPane('borders');
    borderPane.style.zIndex = 455;

    Promise.all([
      fetch('data/geojson/countries.json').then(function (r) { return r.json(); }),
      fetch('data/geojson/states_provinces.json').then(function (r) { return r.json(); }),
      fetch('data/geojson/coastline.json').then(function (r) { return r.json(); }),
    ]).then(function (datasets) {
      var styles = [
        { fill: false, color: '#222', weight: 1.5, opacity: 0.75 },
        { fill: false, color: '#555', weight: 1.5, opacity: 0.8 },
        { fill: false, color: '#1a3a4a', weight: 1.5, opacity: 0.75 },
      ];
      datasets.forEach(function (data, i) {
        L.geoJSON(data, {
          pane: 'borders',
          style: styles[i],
          interactive: false,
        }).addTo(map);
      });
    }).catch(function (err) {
      console.error('Failed to load border layers:', err);
    });

    map.on('move', onMapMove);
    map.on('moveend', onMapMove);
    map.on('zoomend', onMapMove);
    map.on('resize', onMapResize);
    map.on('click', handleMapClick);

    document.addEventListener('keydown', function (e) {
      if (e.key !== 'Escape' || !state.clickedLatLng) return;
      state.clickedLatLng = null;
      state.clickDotDiv.style.display = 'none';
      state.clickPopupDiv.style.display = 'none';
      closeMeteogramPanel();
      if (btnSkewT) btnSkewT.disabled = true;
    });

    selModel.addEventListener('change', onModelChange);
    selShade.addEventListener('change', onShadeChange);
    selIsoline.addEventListener('change', onIsolineChange);
    selWind.addEventListener('change', onWindChange);
    selStep.addEventListener('input', onStepChange);
    btnPrev.addEventListener('click', onStepPrev);
    btnNext.addEventListener('click', onStepNext);

    selIsoWidth.addEventListener('input', function () {
      if (isoTileLayer) isoTileLayer.redraw();
    });
    selIsoColor.addEventListener('change', function () {
      if (isoTileLayer) isoTileLayer.redraw();
    });

    selWindColor.addEventListener('change', function () {
      if (windTileLayer) windTileLayer.redraw();
    });
    selWindDensity.addEventListener('input', function () {
      if (windTileLayer) windTileLayer.redraw();
    });

    var resizeTimer = null;
    window.addEventListener('resize', function () {
      onMapMove();
      clearTimeout(resizeTimer);
      resizeTimer = setTimeout(function () {
        updateColorbar(state.shade);
      }, 200);
    });

    // ---- Divider drag ----
    var divider = document.getElementById('panel-divider');
    var meteoPanel = document.getElementById('meteogram-panel');
    var meteogramChartEl = document.getElementById('meteogram-chart');

    if (divider && meteoPanel) {
      var dragState = { active: false, startX: 0, startWidth: 0 };
      var MIN_WIDTH = 250;
      var MAX_WIDTH_PCT = 0.6;

      divider.addEventListener('mousedown', function (e) {
        if (!meteoPanel.classList.contains('open')) return;
        e.preventDefault();
        dragState.active = true;
        dragState.startX = e.clientX;
        dragState.startWidth = meteoPanel.getBoundingClientRect().width;
        divider.classList.add('dragging');
        document.body.style.userSelect = 'none';
        document.body.style.cursor = 'col-resize';
      });

      document.addEventListener('mousemove', function (e) {
        if (!dragState.active) return;
        var dx = dragState.startX - e.clientX;
        var newWidth = dragState.startWidth + dx;
        var maxWidth = window.innerWidth * MAX_WIDTH_PCT;
        newWidth = Math.max(MIN_WIDTH, Math.min(maxWidth, newWidth));
        meteoPanel.style.flex = 'none';
        meteoPanel.style.width = newWidth + 'px';
      });

      document.addEventListener('mouseup', function () {
        if (!dragState.active) return;
        dragState.active = false;
        divider.classList.remove('dragging');
        document.body.style.userSelect = '';
        document.body.style.cursor = '';

        var containerWidth = meteoPanel.parentElement.getBoundingClientRect().width;
        var dividerW = divider.getBoundingClientRect().width;
        var meteoW = meteoPanel.getBoundingClientRect().width;
        var pct = (meteoW / (containerWidth - dividerW)) * 100;
        meteoPanel.style.flex = '0 0 ' + pct.toFixed(1) + '%';
        meteoPanel.style.width = '';

        map.invalidateSize();
        if (meteogramChartEl && meteogramChartEl._fullLayout) {
          Plotly.Plots.resize(meteogramChartEl);
        }
      });
    }

    showLoading(true);
    state.model = selModel.value;
    loadMeta('t2m').then(function (cached) {
      state.steps = cached.meta.steps;
      state.stepIdx = 0;
      state.step = state.steps[state.stepIdx];
      selStep.max = state.steps.length - 1;
      selStep.value = state.stepIdx;
      var cycle = getCycleStr();
      stepLabel.innerHTML = cycle ? formatValidTime(cycle, state.step) : '+' + state.step + 'h';
      if (cycle && initLabel) initLabel.innerHTML = cycle.slice(0, 4) + '-' + cycle.slice(4, 6) + '-' + cycle.slice(6, 8) + ' ' + cycle.slice(8, 10) + 'Z';
      return Colormaps.loadCustom('data/cmaps/t2.rgb', 't2m');
    }).then(function () {
      updateColorbar(state.shade);
      updateShadeLayer();
      showLoading(false);
    }).catch(function (err) {
      console.error(err);
      showLoading(false);
    });
  }

  window.weatherState = state;
  window.weatherCache = CACHE;

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
