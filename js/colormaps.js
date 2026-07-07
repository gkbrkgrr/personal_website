/**
 * Scientific colormaps for weather data visualization.
 * Each colormap is a function: value (0-1) -> [r, g, b] (0-255)
 */
var Colormaps = (function () {
  'use strict';

  function lerp(a, b, t) { return a + (b - a) * t; }

  function makeColormap(colors) {
    return function (t) {
      t = Math.max(0, Math.min(1, t));
      var n = colors.length - 1;
      var idx = t * n;
      var lo = Math.floor(idx);
      var hi = Math.min(lo + 1, n);
      var frac = idx - lo;
      return [
        Math.round(lerp(colors[lo][0], colors[hi][0], frac)),
        Math.round(lerp(colors[lo][1], colors[hi][1], frac)),
        Math.round(lerp(colors[lo][2], colors[hi][2], frac))
      ];
    };
  }

  function makeColormapRGBA(colors) {
    var base = makeColormap(colors);
    return function (t) {
      var rgb = base(t);
      return [rgb[0], rgb[1], rgb[2], 255];
    };
  }

  // ---- Built-in colormaps ----

  var viridis = makeColormap([
    [68,1,84],[69,7,92],[70,13,100],[70,19,108],[69,25,116],[67,31,123],
    [64,37,129],[60,43,134],[55,49,138],[50,55,141],[44,60,143],[39,66,144],
    [33,71,144],[28,76,143],[23,81,141],[18,86,138],[15,91,135],[13,95,131],
    [13,100,126],[14,104,122],[16,109,117],[18,113,112],[22,118,106],
    [27,122,100],[33,126,94],[39,131,87],[47,135,80],[55,139,72],[63,143,64],
    [72,147,55],[82,151,45],[92,154,34],[103,158,20],[114,161,1],[125,164,0],
    [137,167,0],[149,170,0],[161,173,0],[174,175,0],[186,177,0],[198,180,0],
    [210,182,0],[223,183,0],[235,185,0],[248,186,7],[253,189,51],[253,194,78]
  ]);

  var plasma = makeColormap([
    [13,8,135],[18,6,140],[23,5,145],[27,3,150],[31,2,154],[35,1,158],
    [38,0,161],[42,0,165],[46,0,168],[49,0,171],[53,0,173],[56,0,176],
    [60,0,178],[63,0,180],[66,0,181],[70,0,183],[73,0,184],[76,1,185],
    [79,2,185],[81,4,186],[84,6,186],[86,8,186],[89,10,186],[91,13,186],
    [93,16,185],[95,18,185],[97,21,184],[98,24,184],[100,27,183],[101,30,183],
    [103,33,182],[104,36,182],[105,39,182],[106,42,182],[107,45,182],
    [108,48,181],[109,51,182],[110,54,182],[111,57,183],[111,60,184],
    [112,63,184],[113,66,186],[114,69,187],[115,72,188],[116,75,190],
    [117,78,192],[118,81,193],[119,84,195],[120,87,197],[121,91,199],
    [122,94,201],[124,97,203],[125,100,205],[127,103,207],[129,106,209],
    [131,109,211],[133,112,213],[136,115,215],[139,118,216],[141,121,218],
    [144,124,219],[147,128,220],[150,131,221],[154,134,222],[157,137,223],
    [160,140,223],[164,143,223],[167,146,222],[171,149,221],[175,152,220],
    [178,155,218],[182,158,216],[186,161,214],[189,164,211],[193,167,208],
    [196,170,205],[200,173,201],[203,176,197],[207,179,193],[210,183,189],
    [213,186,184],[216,189,179],[220,192,174],[223,195,169],[226,199,163],
    [229,202,158],[231,205,152],[234,208,146],[236,212,140],[239,215,133],
    [241,219,127],[243,222,120],[245,226,113],[247,229,106],[248,233,99],
    [250,236,91],[251,240,83],[252,243,74],[252,247,64],[253,251,52],
    [253,254,36],[250,254,28],[240,249,37],[230,244,45],[221,239,51]
  ]);

  var inferno = makeColormap([
    [0,0,4],[2,2,11],[4,4,19],[6,6,28],[9,7,37],[11,8,46],[15,9,55],
    [19,9,62],[23,10,69],[28,11,75],[33,13,80],[37,14,84],[42,17,88],
    [48,18,90],[53,21,92],[58,24,93],[63,26,93],[68,29,93],[73,32,93],
    [79,34,92],[84,36,91],[89,39,89],[95,41,88],[100,43,86],[106,46,84],
    [112,48,82],[118,50,80],[123,53,78],[129,55,75],[135,57,73],[141,60,71],
    [147,62,68],[152,65,66],[158,67,63],[164,69,61],[170,72,58],[176,74,56],
    [181,77,53],[187,79,51],[193,82,48],[198,85,45],[204,87,43],[210,90,40],
    [215,92,38],[221,95,35],[226,98,33],[231,100,30],[237,103,28],[242,106,25],
    [247,109,23],[251,112,21],[255,116,18],[255,120,17],[255,125,17],[255,130,18],
    [255,135,20],[255,140,22],[255,146,25],[255,151,28],[255,156,31],[255,162,35],
    [255,167,39],[255,173,43],[255,178,47],[255,184,52],[255,189,57],[255,195,62],
    [255,200,68],[255,206,73],[255,211,79],[255,217,85],[255,222,91],[255,228,97],
    [255,233,103],[255,239,110],[255,244,116],[255,248,123],[255,252,131],
    [254,253,138],[248,250,145],[235,243,150],[222,236,152],[210,229,152]
  ]);

  // Blue-White-Red diverging (for MSLP, anomalies)
  var coolwarm = makeColormap([
    [59,76,192],[68,90,204],[78,104,214],[88,117,221],[98,130,226],[108,143,230],
    [119,156,232],[129,168,233],[140,179,233],[151,189,231],[162,199,228],
    [173,208,224],[184,216,219],[194,223,214],[204,229,208],[214,234,203],
    [222,238,198],[230,241,194],[236,243,191],[241,244,188],[245,244,186],
    [248,244,185],[250,243,185],[252,241,185],[253,238,185],[253,235,185],
    [253,231,186],[252,226,186],[250,222,185],[248,217,184],[246,212,182],
    [242,206,179],[239,201,176],[235,195,172],[230,190,167],[226,184,161],
    [221,178,155],[216,172,148],[210,166,141],[204,160,134],[198,154,127],
    [191,148,119],[184,142,112],[177,136,104],[170,131,97],[162,125,90],
    [154,119,83],[146,114,76],[138,108,70],[130,103,64]
  ]);

  // Precipitation (white -> light blue -> blue -> dark blue -> ...)
  var precip = makeColormap([
    [255,255,255],[230,240,250],[200,225,245],[170,210,240],[140,195,235],
    [100,175,225],[60,150,215],[30,120,205],[0,90,195],[0,70,180],
    [0,50,160],[10,40,140],[20,30,120],[50,30,130],[80,40,140],
    [110,50,150],[140,60,160],[170,75,170],[200,90,180],[220,120,190],
    [240,150,200],[245,180,210],[250,200,220]
  ]);

  // Temperature (Celsius-like: blue -> cyan -> green -> yellow -> orange -> red)
  var thermal = makeColormap([
    [0,0,128],[0,20,160],[0,40,200],[0,70,230],[0,100,240],[0,130,240],
    [0,160,230],[30,180,210],[60,200,180],[90,210,140],[120,220,100],
    [160,225,60],[200,230,30],[230,220,20],[245,200,10],[250,170,0],
    [250,140,0],[245,110,10],[240,80,20],[230,50,40],[220,20,50],
    [200,10,60],[180,0,70]
  ]);

  // ---- Helper: build RGBA LUT ----
  function buildLUT(cm, n) {
    n = n || 256;
    var lut = new Uint8Array(n * 4);
    for (var i = 0; i < n; i++) {
      var t = i / (n - 1);
      var c = cm(t);
      var off = i * 4;
      lut[off] = c[0];
      lut[off + 1] = c[1];
      lut[off + 2] = c[2];
      lut[off + 3] = 255;
    }
    return lut;
  }

  // ---- Helper: map value to color using LUT ----
  function colorFromLUT(lut, n, value, vmin, vmax) {
    if (value === undefined || value === null || isNaN(value)) return [0, 0, 0, 0];
    if (value < vmin) value = vmin;
    if (value > vmax) value = vmax;
    var t = (vmax === vmin) ? 0 : (value - vmin) / (vmax - vmin);
    var idx = Math.round(t * (n - 1)) * 4;
    return [lut[idx], lut[idx + 1], lut[idx + 2], lut[idx + 3]];
  }

  function arange(start, stop, step) {
    var arr = [];
    for (var v = start; v < stop; v += step) arr.push(v);
    return arr;
  }

  // ---- Exported colormap presets for variables ----
  var presets = {
    cape:   {cm: thermal, label: 'CAPE', vmin: 0, vmax: 7000, unit: 'J/kg',
              ticks: [0,100,200,300,400,500,600,700,800,900,1000,1100,1200,1300,1400,1500,1600,1700,1800,1900,2000,2100,2200,2300,2400,2500,2600,2700,2800,2900,3000,3200,3400,3600,3800,4000,4200,4400,4600,4800,5000,5200,5400,5600,5800,6000,6200,6400,6600,6800,7000]},
    t2m:    { cm: thermal,  label: '2m Temperature',         vmin: -45, vmax: 50, unit: '\u00B0C',
              ticks: [-45,-40,-35,-30,-25,-20,-15,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50] },
    d2m:    { cm: plasma,   label: '2m Dew Point',           vmin: -32, vmax: 32, unit: '°C',
              ticks: [-32, -28, -24, -20, -18, -16, -14, -12, -10, -8, -6, -4, -2, 0, 2, 4, 6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30] },
    rh700:  { cm: viridis,  label: '700mb Rel. Humidity',    vmin: 15,  vmax: 90,  unit: '%',
              ticks: [15, 30, 45, 60, 75, 90], clipOutOfRange: true },
    prmsl:  { cm: coolwarm, label: 'Mean SLP',               vmin: 870,  vmax: 1090,  unit: 'hPa',
               ticks: [870,880,890,900,910,920,930,940,950,960,970,980,990,1000,1010,1020,1030,1040,1050,1060,1070,1080]},
    hgt850: { cm: viridis,  label: '850mb Geopot. Height',   vmin: 47,  vmax: 303,  unit: 'gpdam' ,
              ticks: arange(47, 303, 3), labelTicks: arange(47, 312, 12)},
    hgt700: { cm: viridis,  label: '700mb Geopot. Height',   vmin: 132,  vmax: 387,  unit: 'gpdam' ,
              ticks: arange(132, 390, 3), labelTicks: arange(132, 402, 12)},
    hgt500: { cm: viridis,  label: '500mb Geopot. Height',   vmin: 464,  vmax: 600,  unit: 'gpdam',
               ticks: [462,468,474,480,486,492,498,504,510,516,522,528,534,540,546,552,558,564,570,576,582,588,594,600]},
    hgt300: { cm: viridis,  label: '300mb Geopot. Height',   vmin: 600,  vmax: 1110, unit: 'gpdam' ,
              ticks: arange(600, 1114, 6), labelTicks: arange(600, 1130, 18)},
    hgt200: { cm: viridis,  label: '200mb Geopot. Height',   vmin: 850, vmax: 1360, unit: 'gpdam' ,
              ticks: arange(850, 1365, 6), labelTicks: arange(850, 1390, 18)},
    thickness: {cm: viridis, label: '500-1000mb Thicnkess', vmin: 480, vmax: 600, unit: 'gpdam',
               ticks: [480,484,488,492,496,500,504,508,512,516,520,524,528,532,536,540,544,548,552,556,560,564,568,572,576,580,584,588,592,596]},
    tmp850: { cm: thermal,  label: '850mb Temperature',      vmin: -36, vmax: 34, unit: '°C',
              ticks: [-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34] },
    tmp700: { cm: thermal, label: '700mb Temperature', vmin: -42, vmax: 20, unit: '°C',
              ticks: [-42,-40,-38,-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20]},
    tmp500: {cm: thermal, label: '500mb Temperature', vmin: -56, vmax: 2, unit: '°C',
              ticks: [-56,-54,-52,-50,-48,-46,-44,-42,-40,-38,-36,-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2]},
    tmp300: {cm: thermal, label: '300mb Temperature', vmin: -63, vmax: -27, unit: '°C',
              ticks: [-63,-62,-61,-60,-59,-58,-57,-56,-55,-54,-53,-52,-51,-50,-49,-48,-47,-46,-45,-44,-43,-42,-41,-40,-39,-38,-37,-36,-35,-34,-33,-32,-31,-30,-29,-28,-27]},
    tmp200: {cm: thermal, label: '200mb Temperature', vmin: -72, vmax: -37, unit: '°C',
              ticks: [-72,-71,-70,-69,-68,-67,-66,-65,-64,-63,-62,-61,-60,-59,-58,-57,-56,-55,-54,-53,-52,-51,-50,-49,-48,-47,-46,-45,-44,-43,-42,-41,-40,-39,-38,-37]},
    tp:     { cm: precip,   label: 'Hourly Accum. Precipitation',   vmin: 0,   vmax: 610,  unit: 'mm',
              ticks: [0.0, 0.25, 1.27, 2.54, 3.81, 5.08, 7.62, 10.16, 12.7, 19.05, 25.4, 31.75, 38.1, 44.45, 50.8, 63.5, 76.2, 88.9, 101.6, 114.3, 127.0, 139.7, 152.4, 177.8, 203.2, 228.6, 254.0, 304.8, 355.6, 406.4, 508.0, 609.6]},
    rvort500: {cm: viridis, label: '500mb Rel. Vorticity', vmin: -34, vmax: 45, unit: '10-5/s',
               ticks: [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    rvort700: {cm: viridis, label: '700mb Rel. Vorticity', vmin: -34, vmax: 45, unit: '10-5/s',
               ticks: [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    rvort850: {cm: viridis, label: '850mb Rel. Vorticity', vmin: -34, vmax: 45, unit: '10-5/s',
               ticks: [-34,-32,-30,-28,-26,-24,-22,-20,-18,-16,-14,-12,-10,-8,-6,-4,-2,0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,35,40,45]},
    wind10m: {cm: viridis, label: '10m Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind850: {cm: viridis, label: '850mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind700: {cm: viridis, label: '700mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind500: {cm: viridis, label: '500mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind300: {cm: viridis, label: '300mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind250: {cm: viridis, label: '250mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
    wind200: {cm: viridis, label: '200mb Wind Speed', vmin: 0, vmax: 60, unit: 'm/s',
               ticks: [0,2,4,6,8,10,12,14,16,18,20,22,24,26,28,30,32,34,36,38,40,42,44,46,48,50,52,54,56,58,60]},
  };

  // ---- Pre-built LUTs ----
  var luts = {};
  var lutSize = 256;

  function ensureLUT(varName) {
    if (!luts[varName]) {
      var preset = presets[varName];
      if (preset) {
        luts[varName] = buildLUT(preset.cm, lutSize);
      }
    }
    return luts[varName];
  }

  function getColor(varName, value, vmin, vmax) {
    var lut = ensureLUT(varName);
    if (!lut) return [127, 127, 127, 255];
    if (vmin === undefined) vmin = presets[varName] ? presets[varName].vmin : 0;
    if (vmax === undefined) vmax = presets[varName] ? presets[varName].vmax : 1;
    return colorFromLUT(lut, lutSize, value, vmin, vmax);
  }

  function getPreset(varName) {
    return presets[varName] || null;
  }

  function loadCustom(url, varName) {
    return fetch(url, {cache: 'no-cache'}).then(function (r) {
      if (!r.ok) throw new Error('HTTP ' + r.status + ' for ' + url);
      return r.text();
    }).then(function (text) {
      var lines = text.split('\n').map(function (l) { return l.trim(); });
      var colors = [];
      var isFloat = false;

      for (var i = 0; i < lines.length; i++) {
        var line = lines[i];
        if (!line || line.startsWith('#')) continue;
        if (line.toLowerCase().startsWith('ncolors')) continue;

        var parts = line.split(/\s+/);
        if (parts.length < 3) continue;

        var r = parseFloat(parts[0]);
        var g = parseFloat(parts[1]);
        var b = parseFloat(parts[2]);

        // Auto-detect: if all values <= 1 and any has a decimal, it's float format
        if (r <= 1 && g <= 1 && b <= 1 && (r % 1 !== 0 || g % 1 !== 0 || b % 1 !== 0)) {
          isFloat = true;
        }

        colors.push([
          isFloat ? Math.round(r * 255) : Math.round(r),
          isFloat ? Math.round(g * 255) : Math.round(g),
          isFloat ? Math.round(b * 255) : Math.round(b),
        ]);
      }
      if (colors.length === 0) throw new Error('No colors parsed from ' + url);
      colors.reverse();
      if (!presets[varName]) {
        presets[varName] = { cm: null, label: varName, vmin: 0, vmax: 1, unit: '' };
      }

      var ticks = presets[varName].ticks;
      if (ticks && ticks.length === colors.length) {
        // Discrete banded colormap: one color per tick
        presets[varName].discrete = true;
        presets[varName].colors = colors;
        var n = ticks.length;
        var tk = ticks;
        var vMin = presets[varName].vmin;
        var vMax = presets[varName].vmax;

        presets[varName].cm = (function () {
          var nc = n, cols = colors, tt = tk, mn = vMin, mx = vMax;
          return function (t) {
            var val = t * (mx - mn) + mn;
            for (var i = 0; i < nc - 1; i++) {
              if (val >= tt[i] && val < tt[i + 1]) return cols[i];
            }
            return cols[nc - 1];
          };
        })();

        var lut = new Uint8Array(lutSize * 4);
        for (var li = 0; li < lutSize; li++) {
          var t = li / (lutSize - 1);
          var val = t * (vMax - vMin) + vMin;
          var band = n - 1;
          for (var ti = 0; ti < n - 1; ti++) {
            if (val >= ticks[ti] && val < ticks[ti + 1]) {
              band = ti;
              break;
            }
          }
          var off = li * 4;
          lut[off] = colors[band][0];
          lut[off + 1] = colors[band][1];
          lut[off + 2] = colors[band][2];
          lut[off + 3] = 255;
        }
        luts[varName] = lut;
      } else {
        presets[varName].cm = makeColormap(colors);
        luts[varName] = buildLUT(presets[varName].cm, lutSize);
      }
    });
  }

  return {
    viridis: viridis,
    plasma: plasma,
    inferno: inferno,
    coolwarm: coolwarm,
    precip: precip,
    thermal: thermal,
    presets: presets,
    buildLUT: buildLUT,
    colorFromLUT: colorFromLUT,
    getColor: getColor,
    getPreset: getPreset,
    loadCustom: loadCustom,
  };
})();
