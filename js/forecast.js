var Forecast = (function () {
  'use strict';

  var ICONS = {
    clear: '\u2600\ufe0f',
    mostly_clear: '\ud83c\udf24',
    partly_cloudy: '\u26c5',
    cloudy: '\u2601\ufe0f',
    drizzle: '\ud83c\udf26',
    light_rain: '\ud83c\udf27',
    rain: '\ud83c\udf27',
    heavy_rain: '\ud83c\udf27',
    downpour: '\ud83c\udf27',
    thunderstorm: '\u26c8',
    snow: '\u2744',
    fog: '\ud83c\udf2b',
  };

  var WIND_ARROWS = {
    N: '\u2193', NNE: '\u2199', NE: '\u2199', ENE: '\u2199',
    E: '\u2190', ESE: '\u2196', SE: '\u2196', SSE: '\u2196',
    S: '\u2191', SSW: '\u2197', SW: '\u2197', WSW: '\u2197',
    W: '\u2192', WNW: '\u2198', NW: '\u2198', NNW: '\u2198',
  };

  function getWindArrow(dir) {
    return WIND_ARROWS[dir] || '\u2193';
  }

  var state = {
    lat: null,
    lon: null,
    name: '',
    model: 'consensus',
    suggestions: [],
    suggestionIdx: -1,
    debounceTimer: null,
    abortController: null,
  };

  /* ── Nominatim geocoder ── */

  function searchNominatim(query, callback) {
    if (state.abortController) {
      state.abortController.abort();
    }
    state.abortController = new AbortController();

    var url = 'https://nominatim.openstreetmap.org/search'
      + '?format=json&limit=5&accept-language=en'
      + '&q=' + encodeURIComponent(query);

    fetch(url, { signal: state.abortController.signal })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (data) {
        callback(null, data);
      })
      .catch(function (err) {
        if (err.name !== 'AbortError') {
          callback(err, null);
        }
      });
  }

  function buildSuggestionHTML(item) {
    var name = item.display_name || '';
    return '<div class="fc-search__suggestion">' + escapeHTML(name) + '</div>';
  }

  function escapeHTML(str) {
    var div = document.createElement('div');
    div.textContent = str;
    return div.innerHTML;
  }

  /* ── Fetch forecast ── */

  function fetchForecast() {
    if (state.lat === null || state.lon === null) return;

    var daysEl = document.getElementById('fc-days');
    daysEl.innerHTML = '<div class="fc-status">Loading forecast\u2026</div>';

    var url = '/api/forecast?lat=' + state.lat.toFixed(6)
      + '&lon=' + state.lon.toFixed(6)
      + '&model=' + encodeURIComponent(state.model)
      + '&name=' + encodeURIComponent(state.name);

    fetch(url)
      .then(function (r) {
        if (!r.ok) return r.json().then(function (e) { throw new Error(e.detail || 'HTTP ' + r.status); });
        return r.json();
      })
      .then(function (data) {
        renderForecast(data);
        updateURL();
      })
      .catch(function (err) {
        daysEl.innerHTML = '<div class="fc-error">' + escapeHTML(err.message) + '</div>';
      });
  }

  /* ── Render forecast ── */

  function renderForecast(data) {
    var daysEl = document.getElementById('fc-days');
    var fc = data.forecast || {};
    var days = fc.days || [];

    if (days.length === 0) {
      daysEl.innerHTML = '<div class="fc-status">No forecast data available for this location.</div>';
      return;
    }

    var html = '';
    for (var di = 0; di < days.length; di++) {
      var day = days[di];
      var dateStr = formatDate(day.date);
      html += '<div class="fc-day">';
      html += '<div class="fc-day__header">' + dateStr + '</div>';
      html += '<div class="fc-day__timeline"><div class="fc-day__cards">';

      for (var hi = 0; hi < day.hours.length; hi++) {
        var h = day.hours[hi];
        html += renderCard(h);
      }

      html += '</div></div></div>';
    }

    html += '<div class="fc-attribution">Location data \u00a9 <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap contributors</a></div>';

    daysEl.innerHTML = html;
  }

  function formatDate(dateStr) {
    var parts = dateStr.split('-');
    if (parts.length !== 3) return dateStr;
    var d = new Date(Date.UTC(+parts[0], +parts[1] - 1, +parts[2]));
    return d.toLocaleDateString('en-US', { weekday: 'long', year: 'numeric', month: 'long', day: 'numeric', timeZone: 'UTC' });
  }

  function renderCard(h) {
    var iconEmoji = ICONS[h.icon] || ICONS.clear;
    var temp = h.apparent_temperature != null ? h.apparent_temperature.toFixed(0) + '\u00b0' : '\u2014';
    var wind = h.wind_speed != null ? h.wind_speed.toFixed(0) + ' m/s' : '';

    var spreadHtml = '';
    if (h.temperature_spread != null) {
      spreadHtml = '<span class="fc-card__temp-spread">\u00b1' + h.temperature_spread.toFixed(1) + '\u00b0</span>';
    }

    var windArrow = h.wind_direction ? getWindArrow(h.wind_direction) : '';
    var windHtml = '';
    if (wind) {
      windHtml = '<div class="fc-card__wind">'
        + '<span class="fc-card__wind-arrow">' + windArrow + '</span>'
        + escapeHTML(wind)
        + '</div>';
    }

    var humHtml = h.humidity != null ? '<div class="fc-card__humidity">' + Math.round(h.humidity) + '%</div>' : '';

    var precipHtml = '';
    if (h.precipitation != null && h.precipitation >= 0.01) {
      precipHtml = '<div class="fc-card__precip">' + h.precipitation.toFixed(1) + ' mm/h</div>';
      if (h.precipitation_range && h.precipitation_range[0] != null && h.precipitation_range[1] != null) {
        precipHtml += '<div class="fc-card__precip-range">'
          + h.precipitation_range[0].toFixed(1) + '\u2013' + h.precipitation_range[1].toFixed(1) + ' mm/h'
          + '</div>';
      }
    } else if (h.precipitation != null) {
      precipHtml = '<div class="fc-card__precip" style="color:#94a3b8">0 mm/h</div>';
    }

    return '<div class="fc-card">'
      + '<div class="fc-card__time">' + escapeHTML(h.time) + '</div>'
      + '<div class="fc-card__icon">' + iconEmoji + '</div>'
      + '<div class="fc-card__temp">' + escapeHTML(temp) + '</div>'
      + spreadHtml
      + windHtml
      + humHtml
      + precipHtml
      + '</div>';
  }

  /* ── URL state ── */

  function updateURL() {
    var params = new URLSearchParams();
    if (state.lat != null) params.set('lat', state.lat.toFixed(6));
    if (state.lon != null) params.set('lon', state.lon.toFixed(6));
    if (state.model) params.set('model', state.model);
    if (state.name) params.set('name', state.name);
    var url = window.location.pathname + '?' + params.toString();
    window.history.replaceState(null, '', url);
  }

  function loadFromURL() {
    var params = new URLSearchParams(window.location.search);
    var lat = parseFloat(params.get('lat'));
    var lon = parseFloat(params.get('lon'));
    var model = params.get('model') || 'consensus';
    var name = params.get('name') || '';

    if (!isNaN(lat) && !isNaN(lon)) {
      state.lat = lat;
      state.lon = lon;
      state.name = name;
      setModel(model);
      var input = document.getElementById('fc-search-input');
      if (input) {
        input.value = name;
      }
      if (name) {
        var clearBtn = document.getElementById('fc-search-clear');
        if (clearBtn) clearBtn.style.display = 'flex';
      }
      fetchForecast();
    } else {
      state.lat = 41.104557;
      state.lon = 29.026344;
      state.name = 'Istanbul Technical University, Quatar Street, Re\u015Fitpa\u015Fa Mahallesi, Sar\u0131yer, Istanbul, Marmara Region, 34467, Turkey';
      setModel('consensus');
      var input = document.getElementById('fc-search-input');
      if (input) {
        input.value = state.name;
      }
      var clearBtn = document.getElementById('fc-search-clear');
      if (clearBtn) clearBtn.style.display = 'flex';
      fetchForecast();
    }
  }

  /* ── Model switching ── */

  function setModel(model) {
    state.model = model;
    var tabs = document.querySelectorAll('.fc-tab');
    for (var i = 0; i < tabs.length; i++) {
      var isActive = tabs[i].dataset.model === model;
      tabs[i].classList.toggle('fc-tab--active', isActive);
    }
  }

  /* ── Initialization ── */

  function init() {
    var searchInput = document.getElementById('fc-search-input');
    var suggestionsEl = document.getElementById('fc-search-suggestions');
    var clearBtn = document.getElementById('fc-search-clear');

    /* ── Autocomplete ── */

    searchInput.addEventListener('input', function () {
      clearTimeout(state.debounceTimer);
      state.suggestionIdx = -1;

      var query = searchInput.value.trim();
      if (query.length < 2) {
        suggestionsEl.style.display = 'none';
        suggestionsEl.innerHTML = '';
        clearBtn.style.display = 'none';
        return;
      }

      clearBtn.style.display = 'flex';

      state.debounceTimer = setTimeout(function () {
        searchNominatim(query, function (err, results) {
          if (err) {
            suggestionsEl.innerHTML = '<div class="fc-search__suggestion fc-search__suggestion--error">Search failed. Try again.</div>';
            suggestionsEl.style.display = 'block';
            return;
          }
          state.suggestions = results;
          state.suggestionIdx = -1;

          if (results.length === 0) {
            suggestionsEl.innerHTML = '<div class="fc-search__suggestion" style="color:#94a3b8;cursor:default">No locations found</div>';
          } else {
            var html = '';
            for (var i = 0; i < results.length; i++) {
              html += buildSuggestionHTML(results[i]);
            }
            suggestionsEl.innerHTML = html;
          }
          suggestionsEl.style.display = 'block';
        });
      }, 300);
    });

    searchInput.addEventListener('keydown', function (e) {
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        state.suggestionIdx = Math.min(state.suggestionIdx + 1, state.suggestions.length - 1);
        highlightSuggestion();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        state.suggestionIdx = Math.max(state.suggestionIdx - 1, -1);
        highlightSuggestion();
      } else if (e.key === 'Enter') {
        e.preventDefault();
        if (state.suggestionIdx >= 0 && state.suggestions[state.suggestionIdx]) {
          selectLocation(state.suggestions[state.suggestionIdx]);
        }
      } else if (e.key === 'Escape') {
        suggestionsEl.style.display = 'none';
      }
    });

    suggestionsEl.addEventListener('click', function (e) {
      var item = e.target.closest('.fc-search__suggestion');
      if (!item) return;
      var idx = Array.prototype.indexOf.call(suggestionsEl.children, item);
      if (idx >= 0 && state.suggestions[idx]) {
        selectLocation(state.suggestions[idx]);
      }
    });

    clearBtn.addEventListener('click', function () {
      searchInput.value = '';
      suggestionsEl.style.display = 'none';
      suggestionsEl.innerHTML = '';
      clearBtn.style.display = 'none';
      searchInput.focus();
    });

    document.addEventListener('click', function (e) {
      if (!searchInput.contains(e.target) && !suggestionsEl.contains(e.target)) {
        suggestionsEl.style.display = 'none';
      }
    });

    /* ── Model tabs ── */

    var tabs = document.querySelectorAll('.fc-tab');
    for (var i = 0; i < tabs.length; i++) {
      tabs[i].addEventListener('click', function () {
        var model = this.dataset.model;
        if (model !== state.model) {
          setModel(model);
          if (state.lat !== null && state.lon !== null) {
            fetchForecast();
          }
        }
      });
    }

    /* ── Restore state from URL ── */
    loadFromURL();
  }

  function highlightSuggestion() {
    var items = document.querySelectorAll('#fc-search-suggestions .fc-search__suggestion');
    for (var i = 0; i < items.length; i++) {
      items[i].classList.toggle('fc-search__suggestion--active', i === state.suggestionIdx);
    }
  }

  function selectLocation(item) {
    state.lat = parseFloat(item.lat);
    state.lon = parseFloat(item.lon);
    state.name = item.display_name || '';
    state.suggestions = [];
    state.suggestionIdx = -1;

    var input = document.getElementById('fc-search-input');
    input.value = state.name;
    document.getElementById('fc-search-suggestions').style.display = 'none';
    document.getElementById('fc-search-suggestions').innerHTML = '';
    document.getElementById('fc-search-clear').style.display = 'flex';

    fetchForecast();
  }

  return { init: init };
})();

document.addEventListener('DOMContentLoaded', function () {
  Forecast.init();
});
