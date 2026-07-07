/**
 * Wind barb rendering on HTML5 Canvas.
 *
 * Standard meteorological wind barbs:
 *   - Staff points in the direction wind is GOING (TOWARD)
 *   - Barbs on the left side when looking downstream
 *   - Pennant (triangle) = 50 knots
 *   - Full barb (long line) = 10 knots
 *   - Half barb (short line) = 5 knots
 *
 * Input wind components (u, v) in m/s, converted to knots internally.
 */
var WindBarbs = (function () {
  'use strict';

  var MS_TO_KNOTS = 1.94384;
  var BARB_ANGLE = 55 * Math.PI / 180; // angle of barb from staff
  var BARB_LENGTH = 11;    // full barb length in pixels
  var HALF_BARB_LENGTH = 6;
  var PENNANT_LENGTH = 11;
  var PENNANT_BASE = 5;
  var STAFF_LENGTH = 22;   // total staff length
  var MIN_SPEED_KTS = 2.5; // don't draw barbs below this

  function speedKts(u, v) {
    return Math.sqrt(u * u + v * v) * MS_TO_KNOTS;
  }

  function directionDeg(u, v) {
    // Meteorological direction: wind FROM (opposite of vector direction)
    var angle = Math.atan2(-u, -v) * 180 / Math.PI;
    if (angle < 0) angle += 360;
    return angle;
  }

  function drawBarb(ctx, x, y, u, v, opts) {
    opts = opts || {};
    var staffLen = opts.staffLength || STAFF_LENGTH;
    var scale = opts.scale || 1;
    var color = opts.color || '#1a1a2e';
    var lineWidth = opts.lineWidth || 1.2;

    var speedMs = Math.sqrt(u * u + v * v);
    var speed = speedMs * MS_TO_KNOTS;
    if (speed < MIN_SPEED_KTS * scale) return;

    // Wind direction (TOWARD) in screen coordinates
    // u = eastward (positive x), v = northward (negative y in screen)
    var dx = speedMs > 0 ? u / speedMs : 0;
    var dy = speedMs > 0 ? -v / speedMs : 0;

    var ex = x + dx * staffLen;
    var ey = y + dy * staffLen;

    ctx.save();
    ctx.strokeStyle = color;
    ctx.fillStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.lineCap = 'round';
    ctx.lineJoin = 'round';

    // Draw staff
    ctx.beginPath();
    ctx.moveTo(x, y);
    ctx.lineTo(ex, ey);
    ctx.stroke();

    if (speed < MIN_SPEED_KTS * scale) {
      ctx.restore();
      return;
    }

    var barbLen = BARB_LENGTH * scale;
    var halfLen = HALF_BARB_LENGTH * scale;
    var pennantLen = PENNANT_LENGTH * scale;
    var pennantBase = PENNANT_BASE * scale;

    // Perpendicular: left of staff when looking downstream
    var px = dy;
    var py = -dx;

    var remaining = speed;
    var pos = staffLen;
    var spacing = 3 * scale; // spacing between barbs

    // 50 kt pennants
    while (remaining >= 50) {
      pos -= spacing;
      if (pos < spacing) break;
      var bx = x + dx * pos;
      var by = y + dy * pos;
      var tipX = bx - dx * pennantLen + px * pennantLen;
      var tipY = by - dy * pennantLen + py * pennantLen;
      ctx.beginPath();
      ctx.moveTo(bx + px * pennantBase, by + py * pennantBase);
      ctx.lineTo(bx - px * pennantBase, by - py * pennantBase);
      ctx.lineTo(tipX, tipY);
      ctx.closePath();
      ctx.fill();
      remaining -= 50;
    }

    // 10 kt barbs
    while (remaining >= 10) {
      pos -= spacing;
      if (pos < 4) break;
      var bx2 = x + dx * pos;
      var by2 = y + dy * pos;
      ctx.beginPath();
      ctx.moveTo(bx2, by2);
      ctx.lineTo(
        bx2 - dx * barbLen + px * barbLen,
        by2 - dy * barbLen + py * barbLen
      );
      ctx.stroke();
      remaining -= 10;
    }

    // 5 kt half barb
    if (remaining >= 5 && pos >= 4) {
      pos -= spacing;
      if (pos >= 4) {
        var bx3 = x + dx * pos;
        var by3 = y + dy * pos;
        ctx.beginPath();
        ctx.moveTo(bx3, by3);
        ctx.lineTo(
          bx3 - dx * halfLen + px * halfLen,
          by3 - dy * halfLen + py * halfLen
        );
        ctx.stroke();
      }
    }

    ctx.restore();
  }

  function drawBarbs(ctx, gridU, gridV, nlat, nlon, latFn, lonFn, map, opts) {
    opts = opts || {};
    var density = opts.density || 1; // draw every Nth point
    var color = opts.color || '#1a1a2e';
    var scale = opts.scale || 1;
    var minSpeedMps = opts.minSpeed || 0.5;

    var n = 0;
    for (var i = 0; i < nlat; i += density) {
      for (var j = 0; j < nlon; j += density) {
        if (typeof gridU === 'function') {
          var _u = gridU(i, j);
          var _v = gridV(i, j);
        } else {
          var _u = gridU[i * nlon + j] || gridU[i][j] || 0;
          var _v = gridV[i * nlon + j] || gridV[i][j] || 0;
        }

        if (Math.abs(_u) < minSpeedMps && Math.abs(_v) < minSpeedMps) continue;

        var lat = typeof latFn === 'function' ? latFn(i) : (latFn[i] || 0);
        var lon = typeof lonFn === 'function' ? lonFn(j) : (lonFn[j] || 0);

        var pt = map.latLngToContainerPoint([lat, lon]);
        if (pt.x < -50 || pt.x > map.getSize().x + 50 ||
            pt.y < -50 || pt.y > map.getSize().y + 50) continue;

        drawBarb(ctx, pt.x, pt.y, _u, _v, {
          color: color,
          scale: scale,
          lineWidth: 1.2,
          staffLength: 28,
        });
        n++;
      }
    }
    return n;
  }

  return {
    speedKts: speedKts,
    directionDeg: directionDeg,
    drawBarb: drawBarb,
    drawBarbs: drawBarbs,
  };
})();
