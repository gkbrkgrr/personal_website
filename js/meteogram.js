var Meteogram = (function () {
  'use strict';

  var resizeObserver = null;

  function renderMeteogram(data, containerId) {
    var steps = data.steps || [];
    var t2m = data.t2m || [];
    var d2m = data.d2m || [];
    var rh2m = data.rh2m || [];
    var prmsl = data.prmsl || [];
    var windSpd = data.wind10m_speed || [];
    var windDir = data.wind10m_dir || [];
    var cycle = data.cycle || '';
    var model = data.model || '';
    var lat = data.lat;
    var lon = data.lon;

    if (steps.length === 0) {
      document.getElementById(containerId).innerHTML =
        '<div class="weather-panel__placeholder">No meteogram data</div>';
      return;
    }

    var cyYear = parseInt(cycle.slice(0, 4));
    var cyMonth = parseInt(cycle.slice(4, 6)) - 1;
    var cyDay = parseInt(cycle.slice(6, 8));
    var cyHour = parseInt(cycle.slice(8, 10));
    var baseDate = new Date(Date.UTC(cyYear, cyMonth, cyDay, cyHour));

    var tickVals = [];
    var tickTexts = [];
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] % 6 === 0) {
        var vd = new Date(baseDate.getTime() + steps[i] * 3600000);
        var label = String(vd.getUTCFullYear()) +
          String(vd.getUTCMonth() + 1).padStart(2, '0') +
          String(vd.getUTCDate()).padStart(2, '0') + ' ' +
          String(vd.getUTCHours()).padStart(2, '0') + 'Z';
        tickVals.push(steps[i]);
        tickTexts.push(label);
      }
    }

    var dateLabels = [];
    for (var i = 0; i < steps.length; i++) {
      var vd = new Date(baseDate.getTime() + steps[i] * 3600000);
      dateLabels.push(
        String(vd.getUTCFullYear()) + '-' +
        String(vd.getUTCMonth() + 1).padStart(2, '0') + '-' +
        String(vd.getUTCDate()).padStart(2, '0') + ' ' +
        String(vd.getUTCHours()).padStart(2, '0') + 'Z'
      );
    }

    var latStr = Math.abs(lat).toFixed(2) + '\u00b0' + (lat >= 0 ? 'N' : 'S');
    var lonStr = Math.abs(lon).toFixed(2) + '\u00b0' + (lon >= 0 ? 'E' : 'W');
    var modelUpper = model.toUpperCase();
    var initStr = cycle.slice(0, 4) + cycle.slice(4, 6) + cycle.slice(6, 8) + ' ' + cycle.slice(8, 10) + 'Z';

    var xRange = [steps[0] - 1, steps[steps.length - 1] + 1];

    var el = document.getElementById(containerId);
    if (!el) return;
    var cw = el.clientWidth || 500;
    var ch = el.clientHeight || 400;
    var tickFontSize = Math.max(9, Math.min(15, Math.round(cw * 0.022)));
    var labelFontSize = Math.max(9, Math.min(14, tickFontSize));
    var titleFontSize = Math.max(10, Math.min(16, tickFontSize + 1));
    var marginTop = Math.max(30, Math.min(80, Math.round(ch * 0.10)));
    var marginBottom = Math.max(35, Math.min(80, Math.round(ch * 0.10)));

    function makeXaxis(anchor, showLabels) {
      var ax = {
        domain: [0.05, 1.0],
        anchor: anchor,
        showgrid: true,
        gridcolor: '#e2e8f0',
        range: xRange,
        tickfont: { size: tickFontSize },
      };
      if (showLabels) {
        ax.tickvals = tickVals;
        ax.ticktext = tickTexts;
        ax.tickangle = -90;
      } else {
        ax.showticklabels = false;
      }
      return ax;
    }

    function makeYaxis(anchor) {
      return {
        domain: [0, 0], // placeholder, set below
        anchor: anchor,
        title: { text: '' },
        showgrid: true,
        gridcolor: '#e2e8f0',
        tickfont: { size: tickFontSize },
      };
    }

    var yDomains = [
      [0.81, 1.0],
      [0.54, 0.73],
      [0.27, 0.46],
      [0.0, 0.19],
    ];

    var y1 = makeYaxis('x');  y1.domain = yDomains[0];
    var y2 = makeYaxis('x2'); y2.domain = yDomains[1];
    var y3 = makeYaxis('x3'); y3.domain = yDomains[2];
    var y4 = makeYaxis('x4'); y4.domain = yDomains[3];

    var tempCD = steps.map(function(_, i) { return [dateLabels[i], d2m[i]]; });
    var tTrace = {
      x: steps, y: t2m, mode: 'lines',
      name: '2m Temp (\u00b0C)',
      line: { color: '#e53e3e', width: 1.5 },
      xaxis: 'x', yaxis: 'y',
      connectgaps: false,
      customdata: tempCD,
      hovertemplate: '%{customdata[0]}<br>Temp: %{y:.2f} \u00b0C<br>Dew Pt: %{customdata[1]:.2f} \u00b0C<extra></extra>',
    };

    var tdTrace = {
      x: steps, y: d2m, mode: 'lines',
      name: '2m Dew Pt (\u00b0C)',
      line: { color: '#38a169', width: 1.5 },
      xaxis: 'x', yaxis: 'y',
      connectgaps: false,
      hoverinfo: 'skip',
    };

    var rhTrace = {
      x: steps, y: rh2m, mode: 'lines',
      name: '2m RH (%)',
      line: { color: '#805ad5', width: 1.5 },
      xaxis: 'x2', yaxis: 'y2',
      connectgaps: false,
      fill: 'tozeroy',
      fillcolor: 'rgba(128,90,213,0.1)',
      customdata: dateLabels,
      hovertemplate: '%{customdata}<br>%{y:.2f} %<extra></extra>',
    };

    var wsTrace = {
      x: steps, y: windSpd, mode: 'lines',
      name: '10m Wind (m/s)',
      line: { color: '#3182ce', width: 1.5 },
      xaxis: 'x3', yaxis: 'y3',
      connectgaps: false,
      customdata: dateLabels,
      hovertemplate: '%{customdata}<br>%{y:.2f} m/s<extra></extra>',
    };

    var prmslTrace = {
      x: steps, y: prmsl, mode: 'lines',
      name: 'MSLP (hPa)',
      line: { color: '#2b6cb0', width: 1.5 },
      xaxis: 'x4', yaxis: 'y4',
      connectgaps: false,
      customdata: dateLabels,
      hovertemplate: '%{customdata}<br>%{y:.0f} hPa<extra></extra>',
    };

    var windArrows = [];
    var arrowColors = ['#3182ce', '#2b6cb0', '#2c5282', '#1a365d'];
    for (var i = 0; i < steps.length; i++) {
      if (steps[i] % 6 === 0 && windSpd[i] !== null && windSpd[i] !== undefined &&
          windDir[i] !== null && windDir[i] !== undefined && windSpd[i] > 0.2) {
        var dirRad = windDir[i] * Math.PI / 180;
        var arrowLen = Math.min(windSpd[i] * 3, 18);
        var colorIdx = Math.min(arrowColors.length - 1, Math.floor(windSpd[i] / 5));
        windArrows.push({
          x: steps[i],
          y: -8,
          xref: 'x3',
          yref: 'y3',
          ax: -Math.sin(dirRad) * arrowLen,
          ay: Math.cos(dirRad) * arrowLen,
          axref: 'pixel',
          ayref: 'pixel',
          showarrow: true,
          arrowhead: 2,
          arrowsize: 1,
          arrowwidth: 1.2,
          arrowcolor: arrowColors[colorIdx],
          text: '',
        });
      }
    }

    var layout = {
      title: { text: '' },
      showlegend: false,
      legend: {
        x: 0.02, y: 0.99,
        xanchor: 'left', yanchor: 'top',
        font: { size: Math.max(7, titleFontSize - 3) },
        bgcolor: 'rgba(255,255,255,0.75)',
        bordercolor: '#e2e8f0',
        borderwidth: 1,
      },
      margin: { l: 1, r: 1, t: marginTop, b: marginBottom },
      xaxis:  makeXaxis('y', false),
      yaxis:  y1,
      xaxis2: makeXaxis('y2', false),
      yaxis2: y2,
      xaxis3: makeXaxis('y3', false),
      yaxis3: y3,
      xaxis4: makeXaxis('y4', true),
      yaxis4: y4,
      annotations: [
        { x: 0.05, y: 1.04, xref: 'paper', yref: 'paper', text: modelUpper + ' Init: ' + initStr, showarrow: false, xanchor: 'left', yanchor: 'bottom', font: { size: titleFontSize, color: '#2d3748' } },
        { x: 0.88, y: 1.04, xref: 'paper', yref: 'paper', text: latStr + '  ' + lonStr, showarrow: false, xanchor: 'center', yanchor: 'bottom', font: { size: titleFontSize, color: '#4a5568' } },
        { x: 0.05, y: 1.0, xref: 'paper', yref: 'paper', text: '2m Temp & Dewp. (\u00b0C)', showarrow: false, xanchor: 'left', yanchor: 'bottom', font: { size: labelFontSize, color: '#2d3748' } },
        { x: 0.05, y: yDomains[1][1], xref: 'paper', yref: 'paper', text: '2m RH (%)', showarrow: false, xanchor: 'left', yanchor: 'bottom', font: { size: labelFontSize, color: '#2d3748' } },
        { x: 0.05, y: yDomains[2][1], xref: 'paper', yref: 'paper', text: '10m WS (m/s)', showarrow: false, xanchor: 'left', yanchor: 'bottom', font: { size: labelFontSize, color: '#2d3748' } },
        { x: 0.05, y: yDomains[3][1], xref: 'paper', yref: 'paper', text: 'MSLP (hPa)', showarrow: false, xanchor: 'left', yanchor: 'bottom', font: { size: labelFontSize, color: '#2d3748' } },
      ].concat(windArrows),
      paper_bgcolor: '#ffffff',
      plot_bgcolor: '#f7fafc',
    };

    var config = {
      responsive: false,
      displayModeBar: false,
      displaylogo: false,
    };

    Plotly.purge(containerId);
    el.innerHTML = '';
    Plotly.newPlot(containerId, [tTrace, tdTrace, rhTrace, wsTrace, prmslTrace], layout, config)
      .then(function () {
        Plotly.Plots.resize(el);
        if (!resizeObserver) {
          resizeObserver = new ResizeObserver(function(entries) {
            for (var i = 0; i < entries.length; i++) {
              var target = entries[i].target;
              if (target && target._fullLayout) {
                Plotly.Plots.resize(target);
              }
            }
          });
        }
        resizeObserver.observe(el);
      });
  }

  return {
    renderMeteogram: renderMeteogram,
  };
})();
