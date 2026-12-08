/* Same-origin APIs own validation, spatial queries, selection and persistence.
   Leaflet consumes returned WGS84 GeoJSON; imported text is never HTML. */
'use strict';
(() => {
  const $ = id => document.getElementById(id);
  const labels = {street_art: 'Street art', public_art: 'Public art', heritage: 'Heritage', park: 'Parks'};
  const state = {start: null, adventure: null, csrf: null, busy: false, savedNext: null, walking: null, walkingVisible: false, geometryKey: null, walkingLoading: false, walkingDetail: null};
  let map, startMarker, radiusLayer, adventureLayer, spatialLayer, walkingLayer, straightLayer, isochroneLayer;
  let isochroneVisible = true;
  let live;
  let rewards = null;
  let rewardTimer;
  const walkingCache = new Map();
  const stopMarkers = new Map();
  const mobileLayout = window.matchMedia('(max-width: 700px), (max-width: 1000px) and (max-height: 500px) and (pointer: coarse)');
  let planningStep = 1;
  let locatingStart = false, startLocationRequest = 0;
  let editingQuest = false, lastQuickStop = null, pendingQuestFocus = null;
  let activity = 'explore';
  let journeyView = 'follow', mobileView = mobileLayout.matches ? 'details' : 'split';
  let searchTimer, searchVersion = 0, searchMatches = [], searchIndex = -1;
  // Published reference coordinates, checked 2 Nov 2026; not entrance claims.
  // Wikidata P625: Q258464, Q1432605, Q920229 (CC0). See DATA_SOURCES.md.
  const popularStarts = [
    {name: 'Trinity College Dublin', lat: 53.3444444444, lng: -6.2577777778},
    {name: 'St Stephen’s Green', lat: 53.3380555556, lng: -6.2591666667},
    {name: 'Temple Bar', lat: 53.3455875, lng: -6.2627777778}
  ];
  function arrangeQuest() {
    // Mobile has exclusive screens; the desktop split must not leak into a tab.
    if (mobileLayout.matches && mobileView === 'split') mobileView = 'details';
    const active = Boolean(state.adventure);
    const exploring = activity === 'explore';
    document.body.dataset.view = activity;
    document.body.dataset.mobileView = mobileView;
    document.body.dataset.journeyView = journeyView;
    document.body.classList.toggle('quest-active', active);
    document.body.classList.toggle('quest-editing', active && editingQuest);
    $('builder').hidden = !exploring || (active && !editingQuest);
    $('adventure-section').hidden = !exploring || !active || editingQuest;
    for (const [view, id] of Object.entries({saved: 'saved-section', discoveries: 'rewards-panel', spatial: 'spatial-tools'})) {
      $(id).hidden = activity !== view;
    }
    document.querySelectorAll('[data-activity]').forEach(link => {
      if (link.dataset.activity === activity) link.setAttribute('aria-current', 'page');
      else link.removeAttribute('aria-current');
    });
    for (const id of ['return-quest', 'edit-explanation']) $(id).hidden = !active;
    $('apply-regenerate').hidden = !active || planningStep !== 3;
    $('map-edit').hidden = !active;
    $('map-route-summary').hidden = !active || !exploring || editingQuest;
    $('quest-guidance').hidden = !exploring || editingQuest || !active || journeyView !== 'follow';
    $('journey-details').hidden = journeyView !== 'itinerary';
    $('journey-details').open = journeyView === 'itinerary';
    $('follow-view').setAttribute('aria-pressed', String(journeyView === 'follow'));
    $('itinerary-view').setAttribute('aria-pressed', String(journeyView === 'itinerary'));
    for (const id of ['journey-link', 'mobile-follow']) $(id).hidden = !active;
    $('mobile-map').setAttribute('aria-pressed', String(mobileView === 'map'));
    $('mobile-follow').setAttribute('aria-pressed', String(exploring && active && !editingQuest && journeyView === 'follow' && mobileView === 'details'));
    $('journey-link').setAttribute('aria-pressed', String(exploring && active && !editingQuest && journeyView === 'itinerary' && mobileView === 'details'));
    $('mobile-plan').setAttribute('aria-pressed', String(exploring && (!active || editingQuest) && mobileView === 'details'));
    syncIsochrone(); syncStartHint();
    requestAnimationFrame(() => {
      if ($('map').getClientRects().length) map.invalidateSize({pan: mobileLayout.matches, animate: false});
    });
  }
  // Navigation changes presentation only; the map, quest and route cache survive.
  function showActivity(view, focus = true) {
    const changed = activity !== view;
    activity = view;
    mobileView = view === 'explore' ? 'split' : 'details';
    if (view !== 'explore') { live?.stop(); cancelStartLocation(); }
    arrangeQuest();
    const panel = $({explore: state.adventure && !editingQuest ? 'adventure-section' : 'builder',
      saved: 'saved-section', discoveries: 'rewards-panel', spatial: 'spatial-tools'}[view]);
    if (changed) {
      panel.scrollTop = 0; $('quest-content').scrollTop = 0;
      const scroller = panel.querySelector('.panel-scroll');
      if (scroller) scroller.scrollTop = 0;
    }
    if (focus) {
      panel.focus({preventScroll: true});
    }
  }
  function editQuest(resetStep = true) {
    live?.stop();
    if (resetStep) showPlanningStep(1, false);
    editingQuest = true; showActivity('explore', false);
    mobileView = 'details'; arrangeQuest();
    document.querySelector('.builder-scroll').scrollTop = 0;
    $('builder').focus({preventScroll: true});
  }
  function backToPlanning() {
    if (state.busy) return;
    cancelStartLocation();
    // Detach the workspace only: no API mutation and no deletion of saved quests.
    state.adventure = null; state.geometryKey = null; state.start = null;
    live?.render(null); // Stop the watcher and remove its position/accuracy layers.
    clearWalking(); adventureLayer.clearLayers(); stopMarkers.clear(); straightLayer = null;
    clearSpatial(); clearRewardFeedback(); map.closePopup();
    if (isochroneLayer) map.removeLayer(isochroneLayer);
    isochroneLayer = null; isochroneVisible = true;
    lastQuickStop = pendingQuestFocus = null;
    $('adventure-form').reset(); $('place-search-form').reset(); closeSuggestions();
    $('search-status').textContent = '';
    $('locate-status').textContent = 'Permission is requested only when you choose Locate me. This does not start live tracking.';
    $('start-label').textContent = 'No location selected'; $('clear-start').hidden = true;
    $('stop-list').replaceChildren();
    for (const id of ['adventure-heading', 'quest-stop-count', 'quest-xp', 'progress-label',
      'distance-summary', 'sequence-notice', 'next-label', 'next-name', 'next-description', 'completion-detail',
      'walking-metrics', 'walking-warning', 'walking-notice', 'walking-snapping',
      'adventure-warnings', 'time-breakdown', 'map-route-metrics', 'map-route-status', 'map-route-warning']) $(id).textContent = '';
    for (const id of ['next-discovery', 'quick-visit', 'quick-undo', 'completion', 'adventure-warnings', 'time-breakdown']) $(id).hidden = true;
    $('adventure-progress').value = 0; $('route-details').open = false;
    editingQuest = false; activity = 'explore'; journeyView = 'follow';
    mobileView = mobileLayout.matches ? 'details' : 'split';
    showPlanningStep(1, false);
    syncPlanningMode(); arrangeQuest(); drawWalking(); updateStartControls();
    map.setView([53.3498, -6.2603], 13);
    document.querySelector('.builder-scroll').scrollTop = 0;
    $('builder').focus({preventScroll: true});
    tell('Plan a new exploration. Your previous quest is still in My Quests.');
  }
  function showMap() {
    const center = map.getCenter(), zoom = map.getZoom();
    if (['saved', 'discoveries'].includes(activity)) activity = 'explore';
    mobileView = 'map'; arrangeQuest();
    map.invalidateSize({pan: false});
    // A view set while hidden used a zero-sized container; restore its centre.
    map.setView(center, zoom, {animate: false});
    $('map').focus({preventScroll: true});
  }
  function showJourney(view) {
    journeyView = view; editingQuest = false; activity = 'explore';
    mobileView = mobileLayout.matches || view === 'itinerary' ? 'details' : 'split';
    $('quest-content').scrollTop = 0;
    arrangeQuest();
  }

  function node(tag, text, className) {
    const element = document.createElement(tag);
    if (text !== undefined) element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function button(text, action, className = 'text-button') {
    const element = node('button', text, className);
    element.type = 'button';
    element.addEventListener('click', action);
    return element;
  }
  function tell(message, error = false) {
    $('feedback').textContent = message;
    $('feedback').classList.toggle('error', error);
    if (error) $('feedback').focus();
  }
  function clearRewardFeedback() {
    clearTimeout(rewardTimer);
    $('reward-feedback').textContent = '';
  }
  function showRewards(data) {
    if (!data) return;
    rewards = data;
    $('total-xp').textContent = `${data.total_xp} XP`;
    $('nav-xp').textContent = `${data.total_xp} XP`;
    $('quest-xp').textContent = `${data.total_xp} total XP · ${data.unique_gps_locations} unique GPS discoveries`;
    $('rewards-status').textContent = `${data.unique_gps_locations} unique GPS discoveries · ${data.achievements.filter(item => item.unlocked).length} / ${data.achievements.length} achievements unlocked`;
    const list = $('achievement-list'); list.replaceChildren();
    for (const item of data.achievements) {
      const card = node('li', undefined, `achievement-card ${item.unlocked ? 'unlocked' : ''}`);
      card.dataset.achievement = item.code;
      card.append(node('h3', `${item.unlocked ? '✓ ' : ''}${item.title}`), node('p', item.description));
      const progress = node('progress'); progress.max = item.target; progress.value = item.progress;
      progress.setAttribute('aria-label', `${item.title}: ${item.progress} of ${item.target}`);
      card.append(progress, node('span', item.unlocked ? 'Unlocked' : `${item.progress} / ${item.target}`));
      if (item.xp_reward) card.append(node('small', `One-time bonus: ${item.xp_reward} XP`));
      list.append(card);
    }
    if ('xp_awarded' in data) {
      const unlocked = data.achievements.filter(item => data.new_achievements.includes(item.code)).map(item => item.title);
      clearRewardFeedback();
      $('reward-feedback').textContent = [data.xp_awarded ? `+${data.xp_awarded} XP earned.` : 'Already in your discoveries — no extra XP.',
        unlocked.length ? `Achievement unlocked: ${unlocked.join(', ')}.` : ''].filter(Boolean).join(' ');
      rewardTimer = setTimeout(clearRewardFeedback, 8000);
    }
  }
  async function refreshRewards() {
    try { showRewards(await api('/api/rewards/')); }
    catch { $('rewards-status').textContent = 'Rewards could not load. Your quest and manual progress remain available; try Refresh rewards.'; }
  }
  function flattenErrors(value) {
    if (Array.isArray(value)) return value.map(flattenErrors).join(' ');
    if (value && typeof value === 'object') return Object.entries(value).map(([key, detail]) => `${key === 'detail' || key === 'non_field_errors' ? '' : key + ': '}${flattenErrors(detail)}`).join(' ');
    return String(value);
  }
  async function api(url, method = 'GET', body) {
    const headers = {'Accept': 'application/json'};
    if (body !== undefined) headers['Content-Type'] = 'application/json';
    if (method !== 'GET') headers['X-CSRFToken'] = state.csrf;
    let response;
    try {
      response = await fetch(url, {method, headers, credentials: 'same-origin', cache: 'no-store', body: body === undefined ? undefined : JSON.stringify(body)});
    } catch { throw new Error('Unable to reach DublinQuest. Check your connection and try again.'); }
    if (response.status === 204) return null;
    const data = await response.json().catch(() => null);
    if (!response.ok) {
      if (response.status === 403) throw new Error('Your security token may have expired. Reload this page before trying again.');
      throw new Error(data ? flattenErrors(data) : `The server returned ${response.status}. Please try again.`);
    }
    return data;
  }
  // Serialize UI requests so old responses cannot overwrite a later selection.
  async function run(message, action) {
    if (state.busy) return;
    if (locatingStart) cancelStartLocation();
    state.busy = true;
    document.body.classList.add('busy');
    document.querySelector('main').setAttribute('aria-busy', 'true');
    // Stopping GPS must remain possible while a network mutation is pending.
    const controls = [...document.querySelectorAll('main button, main input, main select')]
      .filter(control => control.id !== 'live-toggle');
    const disabled = controls.map(control => control.disabled);
    controls.forEach(control => { control.disabled = true; });
    live?.update();
    tell(message);
    try { await action(); }
    catch (error) { tell(error.message, true); }
    finally {
      controls.forEach((control, index) => { control.disabled = disabled[index]; });
      document.body.classList.remove('busy');
      document.querySelector('main').removeAttribute('aria-busy');
      state.busy = false;
      live?.update();
      updateStartControls();
      drawWalking();
      if (pendingQuestFocus) { pendingQuestFocus.focus({preventScroll: true}); pendingQuestFocus = null; }
    }
  }
  // Steps share the original form/state: moving back never resets the choices.
  function showPlanningStep(step, focus = true) {
    if (planningStep !== step) cancelStartLocation();
    planningStep = step;
    $('builder').dataset.step = step;
    for (let number = 1; number <= 3; number++) {
      $(`planning-step-${number}`).hidden = number !== step;
      const item = $('planning-steps').children[number - 1];
      item.classList.toggle('completed', number < step);
      if (number === step) item.setAttribute('aria-current', 'step');
      else item.removeAttribute('aria-current');
    }
    $('planning-back').hidden = step === 1;
    $('planning-next').hidden = step === 3;
    $('generate').hidden = step !== 3;
    $('apply-regenerate').hidden = step !== 3 || !state.adventure;
    if (step === 3) {
      const time = $('planning-mode').value === 'time';
      const summary = {
        Start: state.start?.name || 'No location selected',
        Discoveries: categories().map(category => labels[category]).join(', '),
        'Explore by': time ? `${$('time-budget').value} minutes` : `${metres(Number($('radius').value))} radius`,
        Stops: `Up to ${$('stop-count').value}`
      };
      $('planning-summary').replaceChildren();
      for (const [label, value] of Object.entries(summary)) $('planning-summary').append(node('dt', label), node('dd', value));
    }
    document.querySelector('.builder-scroll').scrollTop = 0;
    updateStartControls();
    if (focus) $(['start-step-heading', 'discoveries-step-heading', 'build-step-heading'][step - 1]).focus({preventScroll: true});
  }
  function validatePlanning() {
    if (!state.start) {
      showPlanningStep(1); tell('Choose a starting point using the map or place search.', true); return false;
    }
    if (!categories().length) {
      showPlanningStep(2); tell('Choose at least one category.', true); return false;
    }
    if (!$('stop-count').checkValidity()) {
      showPlanningStep(2); $('stop-count').reportValidity(); return false;
    }
    return true;
  }
  function nextPlanningStep() {
    if (state.busy) return;
    if (planningStep === 1 && state.start) { closeSuggestions(); showPlanningStep(2); }
    else if (planningStep === 2 && validatePlanning()) showPlanningStep(3);
  }
  function updateStartControls() {
    $('locate-start').disabled = locatingStart || state.busy;
    syncStartHint();
    $('planning-next').disabled = state.busy || !state.csrf || !state.start;
    $('planning-back').disabled = state.busy;
    for (const id of ['generate', 'nearby', 'intersections']) $(id).disabled = !state.start || !state.csrf || state.busy;
  }
  function syncPlanningMode() {
    const time = $('planning-mode').value === 'time';
    $('time-options').hidden = !time;
    $('radius-option').hidden = time;
    drawStart();
    syncIsochrone();
  }
  function syncIsochrone() {
    if (!map) return;
    if (isochroneLayer) map.removeLayer(isochroneLayer);
    const planning = state.adventure?.planning;
    const visible = planning?.mode === 'time' && activity === 'explore' && !editingQuest;
    $('isochrone-toggle').hidden = !visible;
    $('isochrone-toggle').textContent = isochroneVisible ? 'Hide reachable area' : 'Show reachable area';
    $('isochrone-toggle').setAttribute('aria-pressed', String(isochroneVisible));
    if (visible && isochroneVisible) {
      isochroneLayer = L.geoJSON(planning.isochrone, {interactive: false, style: {color: '#39795b', weight: 1, fillOpacity: .10}}).addTo(map);
      isochroneLayer.bringToBack();
    }
  }
  function categories() { return [...document.querySelectorAll('[name="category"]:checked')].map(input => input.value); }
  function criteria() {
    if (!state.start) throw new Error('Choose a starting point using the map or place search.');
    const selected = categories();
    if (!selected.length) throw new Error('Choose at least one category.');
    return {planning_mode: $('planning-mode').value, ...($('planning-mode').value === 'time' ? {time_budget_minutes: Number($('time-budget').value)} : {}), lat: state.start.lat, lng: state.start.lng, categories: selected, radius_m: Number($('radius').value), stop_count: Number($('stop-count').value), title: $('adventure-title').value.trim() || 'Dublin adventure'};
  }
  const metres = value => value >= 1000 ? `${(value / 1000).toFixed(2)} km` : `${Math.round(value)} m`;
  function icon(text, category = '', visited = false, next = false) {
    // Only fixed labels/marker appearance, category codes and server-generated integers enter HTML.
    return L.divIcon({className: `quest-pin ${category} ${visited ? 'visited-pin' : next ? 'next-pin' : ''}`, html: `<span>${text}${visited ? ' ✓' : next ? ' ↗' : ''}</span>`, iconSize: [34, 34], iconAnchor: [17, 17]});
  }
  function popup(feature, title) {
    const content = node('div');
    content.append(node('strong', title || feature.properties.name), node('span', labels[feature.properties.category] || 'Park boundary'));
    if (feature.properties.category === 'park') content.append(node('p', 'Representative point, not a verified entrance.'));
    return content;
  }
  // draw marker
  function drawStart() {
    if (startMarker) map.removeLayer(startMarker);
    if (radiusLayer) map.removeLayer(radiusLayer);
    startMarker = radiusLayer = null;
    if (!state.start) return;
    const point = [state.start.lat, state.start.lng];
    startMarker = L.marker(point, {icon: icon('S', 'start-pin'), title: 'Starting location', alt: 'Starting location', keyboard: true}).addTo(map).bindPopup(node('strong', state.start.name));
    if ($('planning-mode').value === 'time' && activity === 'explore') return;
    // Draw the search-radius circle around the starting point.
    radiusLayer = L.circle(point, {radius: Number($('radius').value), color: '#58774b', weight: 1.5, dashArray: '5 6', fillOpacity: .045}).addTo(map);
  }
  function clearSpatial() {
    spatialLayer.clearLayers();
    $('spatial-section').hidden = true;
    $('spatial-list').replaceChildren();
    syncStartHint();
  }
  // One-shot selection uses the same browser API as live mode, but no watcher.
  // getCurrentPosition cannot be cancelled: a token rejects superseded callbacks.
  function cancelStartLocation() {
    startLocationRequest++;
    if (locatingStart) $('locate-status').textContent = 'Location request cancelled. Choose a start using any method.';
    locatingStart = false;
    $('locate-start').removeAttribute('aria-busy');
    $('locate-start').disabled = state.busy;
  }
  // locate me request
  function locateStart() {
    if (locatingStart || state.busy) return;
    if (!window.isSecureContext || !navigator.geolocation) {
      $('locate-status').textContent = 'Location is unavailable. Use HTTPS and a supported browser, or choose the map, search or a shortcut.';
      return;
    }
    const request = ++startLocationRequest;
    locatingStart = true; $('locate-start').setAttribute('aria-busy', 'true'); updateStartControls();
    $('locate-status').textContent = 'Waiting for permission and your reported location…';
    const failed = error => {
      if (request !== startLocationRequest) return;
      cancelStartLocation();
      $('locate-status').textContent = error?.code === 1
        ? 'Location permission denied. Enable it in browser settings, or choose the map, search or a shortcut.'
        : error?.code === 3 ? 'Location request timed out. Try again, or choose the map, search or a shortcut.'
        : 'Your location could not be obtained. Try again, or choose the map, search or a shortcut.';
    };
    try {
      navigator.geolocation.getCurrentPosition(fix => {
        if (request !== startLocationRequest) return;
        const {latitude: lat, longitude: lng, accuracy} = fix.coords;
        if (![lat, lng, accuracy].every(Number.isFinite) || Math.abs(lat) > 90 || Math.abs(lng) > 180 || accuracy < 0) {
          failed(); return;
        }
        chooseStart(lat, lng, `Current location · estimated accuracy ±${Math.ceil(accuracy)} m`);
        $('locate-status').textContent = `Starting point selected. Reported accuracy ±${Math.ceil(accuracy)} m; you can change it using the map or search.`;
      }, failed, {enableHighAccuracy: true, timeout: 10000, maximumAge: 0});
    } catch { failed(); }
  }
  function syncStartHint() {
    const results = Boolean(adventureLayer?.getLayers().length || spatialLayer?.getLayers().length);
    $('fit-map').hidden = !state.start && !results;
    $('fit-map').textContent = results ? 'Fit results' : 'Show start';
    const viewing = state.adventure && !editingQuest && activity === 'explore';
    const hint = viewing ? 'Your quest · route & stops' : state.start
      ? 'Start selected · click map to change' : 'Start: click map, Locate me or search';
    $('map-start-help').textContent = hint;
    document.querySelector('.map-note').textContent = hint;
    $('map').setAttribute('aria-label', `Interactive Dublin map. ${hint}.`);
  }
  function chooseStart(lat, lng, name, pan = true) {
    cancelStartLocation();
    $('locate-status').textContent = 'You can use Locate me to replace this starting point.';
    state.start = {lat, lng, name};
    $('start-label').textContent = `${name} · ${lat.toFixed(5)}, ${lng.toFixed(5)}`;
    $('clear-start').hidden = false;
    clearSpatial();
    drawStart();
    updateStartControls();
    if (pan) map.setView([lat, lng], 15);
    tell(state.adventure ? 'Builder start updated. Generate a new adventure or regenerate the current one to apply it.' : 'Starting point selected. Choose your interests and generate an adventure.');
  }
  function fitResults() {
    syncStartHint();
    // A view change may have made the map visible before ResizeObserver's frame.
    map.invalidateSize({pan: false});
    const bounds = L.featureGroup([adventureLayer, spatialLayer, walkingLayer]).getBounds();
    if (startMarker) bounds.extend(startMarker.getLatLng());
    if (bounds.isValid()) map.fitBounds(bounds, {padding: [24, 24], maxZoom: 16});
    else map.setView([53.3498, -6.2603], 13);
  }
  function sourceDetails(feature) {
    const details = node('details');
    details.append(node('summary', 'Data source & attribution'));
    const source = feature.properties.source;
    if (source) {
      details.append(node('p', `${source.title} — ${source.publisher}. ${source.attribution} Licence: ${source.licence_name}.`, 'source-note'));
      // Only permit absolute HTTP(S) source URLs; never javascript: URLs.
      try {
        const url = new URL(source.resource_url);
        if (['https:', 'http:'].includes(url.protocol)) {
          const link = node('a', 'View original dataset');
          link.href = url.href; link.target = '_blank'; link.rel = 'noopener noreferrer';
          details.append(link);
        }
      } catch { /* Attribution text remains available for a malformed source URL. */ }
    } else details.append(node('p', 'Created by DublinQuest staff; not attributed to an imported dataset.', 'source-note'));
    return details;
  }
  function focusStop(stop) {
    const marker = stopMarkers.get(stop.id);
    if (!marker) return;
    if (mobileLayout.matches) showMap();
    map.setView(marker.getLatLng(), 17);
    marker.openPopup();
    for (const item of stopMarkers.values()) item.getElement()?.classList.remove('focused-pin');
    marker.getElement()?.classList.add('focused-pin');
  }
  function renderAdventure(adventure, fit = true, focus = false, openWalking = false) {
    const journeyScroll = $('quest-content').scrollTop;
    const geometryKey = JSON.stringify([adventure.id, adventure.path, adventure.stops.map(stop => [stop.id, stop.place.geometry])]);
    const changed = state.geometryKey !== geometryKey;
    if (changed) {
      clearWalking();
      for (const [key, entry] of walkingCache) {
        if (entry.id === adventure.id && key !== geometryKey) walkingCache.delete(key);
      }
    }
    state.geometryKey = geometryKey;
    state.adventure = adventure;
    if (changed) isochroneVisible = true;
    $('planning-mode').value = adventure.planning_mode || 'distance';
    if (adventure.planning?.time_budget_s) $('time-budget').value = adventure.planning.time_budget_s / 60;
    syncPlanningMode();
    clearRewardFeedback();
    if (rewards) $('quest-xp').textContent = `${rewards.total_xp} total XP · ${rewards.unique_gps_locations} unique GPS discoveries`;
    live?.render(adventure, changed);
    adventureLayer.clearLayers();
    stopMarkers.clear();
    clearSpatial();
    const [lng, lat] = adventure.start.coordinates;
    chooseStart(lat, lng, 'Saved adventure start', false);
    $('adventure-title').value = adventure.title;
    $('radius').value = String(adventure.radius_m);
    // API supports any integer radius; preserve values from non-UI clients.
    if (!$('radius').value) {
      const option = node('option', metres(adventure.radius_m));
      option.value = adventure.radius_m; $('radius').append(option); $('radius').value = option.value;
    }
    $('stop-count').value = adventure.requested_stops;
    document.querySelectorAll('[name="category"]').forEach(input => { input.checked = adventure.categories.includes(input.value); });
    drawStart();
    straightLayer = L.geoJSON(adventure.path, {style: {color: '#204a3b', weight: 3, dashArray: '7 7', opacity: .8}}).addTo(adventureLayer);
    // Use the actual server buffer, rather than treating a browser circle as a spatial query.
    if (radiusLayer) map.removeLayer(radiusLayer);
    radiusLayer = adventure.search_area ? L.geoJSON(adventure.search_area, {style: {color: '#58774b', weight: 1.5, dashArray: '5 6', fillOpacity: .045}}).addTo(map) : null;
    $('adventure-heading').textContent = adventure.title;
    $('sequence-notice').textContent = adventure.sequence_notice;
    const timing = adventure.planning;
    $('time-breakdown').hidden = timing?.mode !== 'time';
    if (timing?.mode === 'time') {
      $('time-breakdown').textContent = `${timing.time_budget_s / 60}-minute budget · ${(timing.walking_s / 60).toFixed(1)} walking + ${(timing.visiting_s / 60).toFixed(1)} visiting + ${(timing.buffer_s / 60).toFixed(1)} buffer = ${(timing.total_s / 60).toFixed(1)} min estimated total · ${(timing.unused_s / 60).toFixed(1)} min unused (${timing.utilisation_percent}% used).`;
    }
    if (timing?.stale) $('time-breakdown').textContent = 'Saved time estimate is no longer valid because an attraction moved. Regenerate to validate a new route.';
    $('distance-summary').textContent = `${metres(adventure.total_distance_m)} of straight-line connections`;
    $('adventure-warnings').textContent = adventure.warnings.join(' ');
    $('adventure-warnings').hidden = !adventure.warnings.length;
    $('quest-stop-count').textContent = `${adventure.stops.length} stops`;
    $('progress-label').textContent = `${adventure.progress.visited} of ${adventure.progress.total} marked visited · ${adventure.progress.percent}%`;
    $('adventure-progress').value = adventure.progress.percent;
    $('completion').hidden = !adventure.progress.complete;
    const gpsVisits = adventure.stops.filter(stop => stop.visited && stop.gps_checked_in).length;
    $('completion-detail').textContent = `${adventure.stops.length} of ${adventure.stops.length} stops visited · ${gpsVisits} GPS-assisted check-ins. Saved for this browser session.`;
    $('journey-link').hidden = false;
    // "Next" is the first unchecked stop in the sequence, never GPS position.
    const nextStop = adventure.stops.find(stop => !stop.visited);
    $('next-discovery').hidden = !nextStop;
    $('quick-visit').hidden = !nextStop;
    if (nextStop) {
      $('next-name').textContent = nextStop.place.properties.name;
      $('next-label').textContent = `UP NEXT · STOP ${String(nextStop.position).padStart(2, '0')}`;
      $('next-description').textContent = `${labels[nextStop.place.properties.category]} · Next unvisited stop`;
      $('next-map').onclick = () => focusStop(nextStop);
      $('next-map').setAttribute('aria-label', `Show ${nextStop.place.properties.name} on map`);
      $('quick-visit').onclick = () => {
        lastQuickStop = nextStop.id;
        document.querySelector(`[data-stop-id="${nextStop.id}"] input`).click();
      };
    }
    const undoStop = adventure.stops.find(stop => stop.id === lastQuickStop && stop.visited);
    $('quick-undo').hidden = !undoStop;
    $('quick-undo').onclick = () => { if (undoStop) document.querySelector(`[data-stop-id="${undoStop.id}"] input`).click(); };
    const list = $('stop-list'); list.replaceChildren();
    for (const stop of adventure.stops) {
      const feature = stop.place, properties = feature.properties;
      const [stopLng, stopLat] = feature.geometry.coordinates;
      const isNext = nextStop && stop.id === nextStop.id;
      const statusLabel = stop.visited ? (stop.gps_checked_in ? 'GPS-assisted check-in' : 'Marked visited') : isNext ? 'Next stop' : 'Upcoming';
      const contentPopup = popup(feature, `${stop.position}. ${properties.name}`);
      contentPopup.append(node('p', `${statusLabel}${stop.visited ? ' · visits do not prove physical attendance.' : ''}`));
      const visitButton = button(stop.visited ? 'Mark unvisited' : 'Mark visited', () => updateStop(adventure, stop, !stop.visited, null, true), 'btn btn-outline-dark popup-visit');
      contentPopup.append(visitButton);
      // marker for stop/point
      const marker = L.marker([stopLat, stopLng], {
        icon: icon(stop.position, properties.category, stop.visited, isNext),
        title: `${stop.position}. ${properties.name} · ${statusLabel}`,
        alt: `Stop ${stop.position}: ${properties.name} · ${statusLabel}`
      }).addTo(adventureLayer).bindPopup(contentPopup);
      stopMarkers.set(stop.id, marker);
      const card = node('li', undefined, `stop-card ${stop.visited ? 'visited' : isNext ? 'next-stop' : 'upcoming'}`);
      if (isNext) card.setAttribute('aria-current', 'step');
      card.dataset.stopId = stop.id;
      card.tabIndex = 0;
      card.addEventListener('click', event => { if (!event.target.closest('a,button,input,label,summary')) focusStop(stop); });
      card.addEventListener('keydown', event => {
        if (event.target === card && ['Enter', ' '].includes(event.key)) { event.preventDefault(); focusStop(stop); }
      });
      card.append(node('span', String(stop.position), 'stop-number'));
      const content = node('div');
      const cardHeading = node('div', undefined, 'stop-card-heading');
      const status = node('span', undefined, 'stop-state');
      const statusIcon = node('span', stop.visited ? '✓' : isNext ? '↗' : '○');
      statusIcon.setAttribute('aria-hidden', 'true');
      status.append(statusIcon, node('span', stop.visited ? 'Visited' : isNext ? 'Next stop' : 'Upcoming'));
      cardHeading.append(node('span', labels[properties.category], `category-badge ${properties.category}`), status);
      content.append(cardHeading, node('h3', properties.name));
      if (stop.visited) content.append(node('p', stop.gps_checked_in
        ? 'GPS-assisted check-in · reported position'
        : 'Manual / earlier visit · no current GPS check-in', 'visit-method'));
      content.append(node('p', `${metres(stop.distance_from_previous_m)} from ${stop.position === 1 ? 'start' : 'previous stop'} · straight line`, 'stop-distance'));
      const detail = node('details', undefined, 'stop-details');
      detail.append(node('summary', 'About this stop'), node('p', properties.description || 'No description supplied by the source dataset.'));
      if (properties.artist) detail.append(node('p', `Artist: ${properties.artist}`));
      if (properties.category === 'park') detail.append(node('p', 'Representative point within the park; not a verified entrance.'));
      if (adventure.planning?.mode === 'time') detail.append(node('p', `${adventure.planning.visit_seconds[String(feature.id)] / 60} min estimated short visit`));
      detail.append(node('p', `${metres(stop.distance_from_start_m)} from start · straight line`), sourceDetails(feature));
      const controls = node('div', undefined, 'stop-controls');
      const label = node('label', undefined, 'visit-toggle');
      const checkbox = node('input'); checkbox.type = 'checkbox'; checkbox.checked = stop.visited;
      checkbox.setAttribute('aria-label', `Mark ${properties.name} as visited`);
      checkbox.addEventListener('change', () => updateStop(adventure, stop, checkbox.checked, checkbox));
      label.append(checkbox, node('span', stop.visited ? 'Marked visited' : 'Mark visited'));
      controls.append(label, button('Show on map', () => focusStop(stop)));
      content.append(controls, detail); card.append(content); list.append(card);
    }
    if (changed || focus || openWalking) {
      editingQuest = false; activity = 'explore'; journeyView = 'follow';
      mobileView = mobileLayout.matches ? 'map' : 'split';
      if (mobileLayout.matches) showPlanningStep(1, false);
    }
    arrangeQuest();
    $('welcome').hidden = true;
    drawWalking();
    if (fit) fitResults();
    if (focus) {
      $('quest-content').scrollTop = 0;
      $(mobileLayout.matches ? 'map' : 'adventure-heading').focus({preventScroll: true});
    } else {
      $('quest-content').scrollTop = journeyScroll;
      // Saving a visit must not scroll the page or move the visible map.
    }
    if (changed || openWalking) void loadWalking(adventure.id, geometryKey);
  }
  // One mutation path for journey checkboxes and map popup controls.
  function updateStop(adventure, stop, visited, checkbox = null, fromPopup = false) {
    if (state.busy) { if (checkbox) checkbox.checked = stop.visited; return; }
    run('Saving your progress…', async () => {
      let updated;
      try { updated = await api(`/api/adventures/${adventure.id}/stops/${stop.id}/`, 'PATCH', {visited}); }
      catch (error) { if (checkbox) checkbox.checked = stop.visited; throw error; }
      renderAdventure(updated, false);
      if (fromPopup) {
        const marker = stopMarkers.get(stop.id);
        marker.openPopup();
        pendingQuestFocus = marker.getPopup().getElement().querySelector('.popup-visit');
      } else if (journeyView === 'follow') {
        pendingQuestFocus = $('next-discovery').hidden ? $('completion').querySelector('a') : $('quick-visit');
      } else {
        pendingQuestFocus = document.querySelector(`[data-stop-id="${stop.id}"] input`);
      }
      tell(updated.progress.complete ? 'Adventure complete! All stops are marked visited.' : 'Progress saved.');
      await refreshSaved();
    });
  }
  function clearWalking() {
    state.walking = null; state.walkingVisible = false; state.walkingLoading = false; state.walkingDetail = null;
    if (walkingLayer) walkingLayer.clearLayers();
    $('walking-summary').hidden = true;
    $('walking-route').textContent = 'Show walking route';
  }

  // show the actual walking route
  async function loadWalking(id, key) {
    state.walkingLoading = true;
    drawWalking();
    // Cache both in-flight and completed results; progress updates never refetch.
    // Failures are cached too, avoiding repeated calls on every saved-card click.
    if (!walkingCache.has(key)) {
      const savedRoute = state.adventure?.planning?.route;
      const promise = (savedRoute ? Promise.resolve(savedRoute) : api(`/api/adventures/${id}/walking-route/`, 'POST', {}))
        .catch(error => ({status: 'unavailable', detail: `${error.message} Showing the straight-line exploration sequence.`}));
      walkingCache.set(key, {id, promise});
    }
    const route = await walkingCache.get(key).promise;
    if (state.geometryKey !== key || !state.adventure) return; // Ignore a late result after switching/deleting.
    state.walkingLoading = false;
    state.walking = route.status === 'available' ? route : null;
    state.walkingVisible = Boolean(state.walking);
    state.walkingDetail = state.walking ? null : route.detail;
    drawWalking();
  }
  function drawWalking() {
    if (!walkingLayer) return;
    walkingLayer.clearLayers();
    $('route-legend').replaceChildren();
    const route = state.walking;
    const visible = Boolean(route && state.walkingVisible);
    $('walking-summary').hidden = !visible;
    $('walking-route').hidden = !route;
    $('walking-route').disabled = state.busy || state.walkingLoading;
    $('walking-route').textContent = visible ? 'View straight-line sequence' : 'View walking route';
    $('walking-spinner').hidden = !state.walkingLoading;
    $('walking-status').textContent = state.walkingLoading
      ? 'Calculating walking route… Your stops are ready; you can continue using the adventure.'
      : state.walkingDetail || (visible ? 'Walking route ready. Coloured legs follow mapped pedestrian ways.' : route ? 'Showing the original straight-line sequence.' : '');
    if (!state.adventure) return;
    if (straightLayer) {
      if (visible) adventureLayer.removeLayer(straightLayer);
      else if (!adventureLayer.hasLayer(straightLayer)) adventureLayer.addLayer(straightLayer);
    }
    $('sequence-notice').textContent = visible ? 'Estimated pedestrian route. Card distances remain straight-line measurements; access and entrances are not verified.' : state.adventure.sequence_notice;
    $('distance-summary').textContent = visible
      ? `${metres(route.distance_m)} · ${(route.duration_s / 60).toFixed(1)} min estimated walking`
      : `${metres(state.adventure.total_distance_m)} of straight-line connections`;
    $('route-type').textContent = visible ? 'Walking estimate' : state.walkingLoading ? 'Calculating walking route' : 'Straight-line sequence';
    $('map-route-metrics').textContent = $('distance-summary').textContent;
    $('map-route-status').textContent = state.walkingLoading || state.walkingDetail ? $('walking-status').textContent : visible ? (state.adventure?.planning?.mode === 'time' ? 'Short-visit assumptions; actual time and access may vary.' : 'Times exclude visits; access and entrances are not verified.') : 'Straight-line sequence, not walking directions.';
    $('map-route-warning').textContent = route ? route.warnings.join(' ') : '';
    if (!visible) return;
    const points = route.route.coordinates, indices = route.way_points;
    const stops = state.adventure.stops;
    // Use provider vertex indices, never straight-line interpolation or new requests.
    const segmented = Array.isArray(indices) && indices.length === stops.length + 1
      && indices.every((value, i) => Number.isInteger(value) && value >= 0 && value < points.length && (!i || value >= indices[i - 1]))
      && indices[0] === 0 && indices[indices.length - 1] === points.length - 1;
    if (segmented) {
      const palette = ['#12634f', '#a04718', '#52549a', '#136b82', '#934c75', '#66601a', '#2f688e', '#8c433b', '#456d37', '#775397'];
      const next = stops.find(stop => !stop.visited);
      stops.forEach((stop, i) => {
        const isNext = next && next.id === stop.id;
        const status = stop.visited ? 'visited' : isNext ? 'next' : 'upcoming';
        const color = stop.visited ? '#737b78' : palette[i % palette.length];
        const label = `${i ? i : 'Start'} → ${stop.position} · ${status}${stop.visited ? ' ✓' : isNext ? ' ↗' : ''}`;
        const coordinates = points.slice(indices[i], indices[i + 1] + 1).map(([lng, lat]) => [lat, lng]);
        if (coordinates.length > 1) {
          L.polyline(coordinates, {color: '#fff', weight: isNext ? 10 : 8, opacity: .95, interactive: false}).addTo(walkingLayer);
          L.polyline(coordinates, {color, weight: isNext ? 7 : 5, opacity: 1,
            className: `route-leg route-leg-${i + 1} ${status}-leg`}).bindTooltip(label).addTo(walkingLayer);
        }
        const item = node('span', label + (coordinates.length === 1 ? ' · same mapped waypoint' : ''), 'route-legend-item');
        const swatch = node('i'); swatch.style.backgroundColor = color; swatch.setAttribute('aria-hidden', 'true');
        item.prepend(swatch); $('route-legend').append(item);
      });
    } else {
      // Older cached responses remain usable without another provider request.
      L.geoJSON(route.route, {style: {color: '#12634f', weight: 5}}).addTo(walkingLayer);
      $('route-legend').append(node('span', 'Walking route · individual leg information unavailable.'));
    }
    $('walking-metrics').textContent = `${metres(route.distance_m)} estimated walking distance · ${(route.duration_s / 60).toFixed(1)} minutes walking`;
    $('walking-notice').textContent = route.notice;
    const maxSnap = Math.max(...route.waypoints.map(point => point.displacement_m));
    $('walking-snapping').textContent = `Coloured legs: mapped pedestrian route. Grey means the destination is marked visited, not that the leg was walked. Maximum waypoint adjustment: ${maxSnap.toFixed(1)} m. Attraction markers have not moved; adjusted positions are not verified entrances.`;
    $('walking-warning').textContent = route.warnings.join(' ');
  }
  async function refreshSaved(append = false) {
    const data = await api(append ? state.savedNext : '/api/adventures/');
    const list = $('saved-list');
    if (!append) list.replaceChildren();
    if (!data.count) list.append(node('p', 'Your next discovery starts above. Generate an adventure to save it here.', 'hint'));
    for (const adventure of data.results) {
      const card = node('article', undefined, 'saved-card');
      card.append(node('h3', adventure.title), node('p', `${adventure.progress.visited}/${adventure.progress.total} visited · ${adventure.planning?.mode === 'time' ? `${adventure.planning.time_budget_s / 60} min budget` : `${metres(adventure.radius_m)} radius`}`), button('Open adventure', () => run('Opening saved adventure…', async () => {
        const saved = await api(`/api/adventures/${adventure.id}/`);
        renderAdventure(saved, true, true, true); tell('Saved adventure opened.');
      }), 'btn btn-outline-dark'));
      list.append(card);
    }
    state.savedNext = data.next; $('more-saved').hidden = !data.next;
  }
  function closeSuggestions() {
    clearTimeout(searchTimer); searchVersion++;
    searchMatches = []; searchIndex = -1;
    $('search-results').replaceChildren();
    $('place-search').setAttribute('aria-expanded', 'false');
    $('place-search').removeAttribute('aria-activedescendant');
  }
  function selectSuggestion(feature) {
    const [lng, lat] = feature.geometry.coordinates;
    closeSuggestions();
    chooseStart(lat, lng, feature.properties.name);
    $('search-status').textContent = 'Starting place selected.';
    $('planning-next').focus();
  }
  function highlightSuggestion(index) {
    searchIndex = index;
    [...$('search-results').children].forEach((choice, i) => {
      choice.setAttribute('aria-selected', String(i === index));
      choice.classList.toggle('suggestion-active', i === index);
    });
    const choice = $('search-results').children[index];
    if (choice) { $('place-search').setAttribute('aria-activedescendant', choice.id); choice.scrollIntoView({block: 'nearest'}); }
  }
  async function searchPlaces(event) {
    if (event) event.preventDefault();
    clearTimeout(searchTimer);
    const search = $('place-search').value.trim();
    const version = ++searchVersion;
    searchMatches = []; searchIndex = -1; $('search-results').replaceChildren();
    $('place-search').removeAttribute('aria-activedescendant');
    $('place-search').setAttribute('aria-expanded', 'false');
    if (search.length < 2) { $('search-status').textContent = 'Type at least two characters for imported place suggestions.'; return; }
    $('search-status').textContent = 'Searching imported places…';
    try {
      const data = await api(`/api/places/?search=${encodeURIComponent(search)}&page_size=20`);
      if (version !== searchVersion) return;
      searchMatches = data.features;
      for (const [index, feature] of searchMatches.entries()) {
        const choice = button(feature.properties.name, () => selectSuggestion(feature), 'search-choice');
        choice.id = `place-suggestion-${index}`;
        choice.tabIndex = -1; choice.setAttribute('role', 'option'); choice.setAttribute('aria-selected', 'false');
        choice.append(node('small', `${labels[feature.properties.category]}${feature.properties.category === 'park' ? ' · not a verified entrance' : ''}`));
        $('search-results').append(choice);
      }
      $('place-search').setAttribute('aria-expanded', String(searchMatches.length > 0));
      $('search-status').textContent = data.count ? `${data.count} imported matches. Use ↑/↓ and Enter to select.${data.count > 20 ? ' First 20 shown; refine your search.' : ''}` : 'No imported matches. Try a popular starting point or click the map.';
      tell(data.count ? 'Choose an imported place suggestion or a popular starting point.' : 'No matching places. Try a popular starting point or click the map.');
    } catch (error) { if (version === searchVersion) $('search-status').textContent = error.message; }
  }
  async function allFeatures(url) {
    const features = []; let first;
    while (url) {
      const page = await api(url);
      first = first || page; features.push(...page.features); url = page.next;
    }
    return {...first, features};
  }
  function showSpatial(data, heading, summary, parks = false) {
    clearSpatial();
    $('spatial-heading').textContent = heading;
    $('spatial-summary').textContent = summary;
    for (const feature of data.features) {
      const layer = L.geoJSON(feature, parks ? {style: {color: '#287644', weight: 2, fillOpacity: .16}} : {
        pointToLayer: (_feature, latlng) => L.circleMarker(latlng, {radius: 7, color: '#fff', weight: 2, fillColor: '#823d77', fillOpacity: 1})
      }).addTo(spatialLayer);
      layer.bindPopup(popup(feature));
      const card = node('article', undefined, 'spatial-card');
      card.append(node('h3', feature.properties.name));
      if (parks) card.append(button('Find places inside this park', () => insidePark(feature), 'btn btn-outline-dark'));
      else {
        card.append(node('p', `${labels[feature.properties.category]}${feature.properties.distance_m !== null ? ' · ' + metres(feature.properties.distance_m) + ' from start' : ''}`));
        card.append(button('Use as starting point', () => {
          const [lng, lat] = feature.geometry.coordinates; chooseStart(lat, lng, feature.properties.name); editQuest();
        }));
      }
      card.append(sourceDetails(feature)); $('spatial-list').append(card);
    }
    if (data.search_area) {
      if (radiusLayer) map.removeLayer(radiusLayer);
      radiusLayer = L.geoJSON(data.search_area, {style: {color: '#58774b', weight: 1.5, fillOpacity: .04}}).addTo(map);
    }
    $('spatial-section').hidden = false;
    if (mobileLayout.matches) { mobileView = 'map'; arrangeQuest(); }
    if (!data.features.length) $('spatial-list').append(node('p', 'No matching locations found. Try a different radius, category or park.'));
    fitResults(); $('spatial-heading').focus(); tell(summary);
  }
  function queryString() {
    const values = criteria();
    return new URLSearchParams({lat: values.lat, lng: values.lng, radius_m: values.radius_m});
  }
  function insidePark(feature) {
    run('Finding places inside the park boundary…', async () => {
      const selected = categories().filter(value => value !== 'park');
      if (!selected.length) throw new Error('Select at least one non-park category to find places inside a park.');
      const data = await allFeatures(`/api/parks/${feature.id}/places/?categories=${selected.join(',')}&page_size=100`);
      showSpatial(data, `Inside ${feature.properties.name}`, `${data.count} places covered by this park boundary (including its edge).`);
      L.geoJSON(feature, {style: {color: '#287644', fillOpacity: .1}}).addTo(spatialLayer);
      fitResults();
    });
  }
  function setup() {
    map = L.map('map', {scrollWheelZoom: false}).setView([53.3498, -6.2603], 13);
    const tiles = L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', {maxZoom: 19, attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a>'}).addTo(map);
    let tileWarning = false;
    tiles.on('tileerror', () => {
      if (!tileWarning) { tileWarning = true; tell('Some map tiles could not load. Check your internet connection. Place search and adventure controls remain available.', true); }
    });
    adventureLayer = L.featureGroup().addTo(map); spatialLayer = L.featureGroup().addTo(map); walkingLayer = L.featureGroup().addTo(map);
    live = window.DublinQuestLive.create({map, api, run, renderAdventure, refreshSaved, showRewards, tell, showMap, isBusy: () => state.busy});
    $('about-open').addEventListener('click', () => {
      $('about-data').querySelector('details').open = true;
      $('about-dialog').showModal();
    });
    $('live-toggle').addEventListener('click', () => {
      if (mobileLayout.matches && $('live-toggle').textContent === 'Stop tracking') {
        mobileView = 'details'; arrangeQuest();
      }
    });
    $('dismiss-reward').addEventListener('click', clearRewardFeedback);
    document.querySelectorAll('[data-activity]').forEach(link => link.addEventListener('click', event => {
      event.preventDefault(); showActivity(link.dataset.activity);
    }));
    $('journey-link').addEventListener('click', event => {
      event.preventDefault(); showJourney('itinerary');
    });
    $('mobile-map').addEventListener('click', showMap);
    $('mobile-plan').addEventListener('click', () => editQuest(false));
    for (const id of ['mobile-follow', 'follow-view']) $(id).addEventListener('click', () => {
      showJourney('follow');
      if (id === 'mobile-follow') { mobileView = 'details'; arrangeQuest(); }
    });
    $('itinerary-view').addEventListener('click', () => showJourney('itinerary'));
    $('tools-edit').addEventListener('click', editQuest);
    $('refresh-rewards').addEventListener('click', () => run('Loading rewards…', refreshRewards));
    L.control.scale({imperial: false}).addTo(map);
    map.on('popupopen', event => {
      if (mobileLayout.matches && mobileView !== 'map') {
        showMap(); event.popup.update();
      }
    });
    map.on('click', event => {
      if (!state.busy) {
        editQuest(); chooseStart(event.latlng.lat, event.latlng.lng, 'Map selection', false);
      }
    });
    $('place-search-form').addEventListener('submit', event => {
      event.preventDefault();
      if (searchIndex >= 0) selectSuggestion(searchMatches[searchIndex]);
      else void searchPlaces();
    });
    $('place-search').addEventListener('input', () => {
      closeSuggestions();
      searchTimer = setTimeout(() => void searchPlaces(), 300);
    });
    $('place-search').addEventListener('keydown', event => {
      if (event.key === 'Escape' || event.key === 'Tab') { closeSuggestions(); return; }
      if (['ArrowDown', 'ArrowUp'].includes(event.key) && searchMatches.length) {
        event.preventDefault();
        highlightSuggestion(searchIndex < 0 ? (event.key === 'ArrowDown' ? 0 : searchMatches.length - 1) : (searchIndex + (event.key === 'ArrowDown' ? 1 : -1) + searchMatches.length) % searchMatches.length);
      }
    });
    document.addEventListener('pointerdown', event => { if (!event.target.closest('#place-search-form,#search-results')) closeSuggestions(); });
    for (const point of popularStarts) $('popular-starts').append(button(point.name, () => { closeSuggestions(); chooseStart(point.lat, point.lng, `${point.name} · popular start`); }, 'search-choice'));
    $('locate-start').addEventListener('click', locateStart);
    $('choose-start-map').addEventListener('click', () => { cancelStartLocation(); showMap(); });
    $('planning-next').addEventListener('click', nextPlanningStep);
    $('planning-back').addEventListener('click', () => showPlanningStep(planningStep - 1));
    // Native validation must reveal a field before the browser tries to focus it.
    $('adventure-form').addEventListener('invalid', event => {
      showPlanningStep(event.target.closest('section').id === 'planning-step-2' ? 2 : 3, false);
    }, true);
    $('back-to-planning').addEventListener('click', backToPlanning);
    $('edit-quest').addEventListener('click', editQuest);
    $('map-edit').addEventListener('click', editQuest);
    document.querySelectorAll('[data-edit-quest]').forEach(link => link.addEventListener('click', event => { event.preventDefault(); editQuest(); }));
    $('return-quest').addEventListener('click', () => renderAdventure(state.adventure, true, true));
    $('apply-regenerate').addEventListener('click', () => $('regenerate').click());
    $('quest-data').addEventListener('click', () => showActivity('spatial'));
    mobileLayout.addEventListener('change', () => {
      mobileView = mobileLayout.matches ? (state.adventure && !editingQuest ? 'map' : 'details') : 'split';
      arrangeQuest();
    });
    // Standalone mode, orientation changes and mobile browser chrome can resize
    // the map without a new quest. Recalculate tiles without changing its centre.
    const resizeMap = () => requestAnimationFrame(() => {
      // Invalidating a display:none map loses its last non-zero size/centre.
      if ($('map').getClientRects().length) map.invalidateSize({pan: mobileLayout.matches, animate: false});
    });
    if ('ResizeObserver' in window) new ResizeObserver(resizeMap).observe($('map'));
    window.addEventListener('pageshow', resizeMap);
    document.addEventListener('visibilitychange', () => { if (!document.hidden) resizeMap(); });
    $('journey-details').open = false;
    $('clear-start').addEventListener('click', () => {
      cancelStartLocation();
      state.start = null; $('start-label').textContent = 'No location selected'; $('clear-start').hidden = true; drawStart(); clearSpatial(); updateStartControls(); tell('Choose a new starting point. Saved adventures are unchanged.');
    });
    $('planning-mode').addEventListener('change', syncPlanningMode);
    $('isochrone-toggle').addEventListener('click', () => { isochroneVisible = !isochroneVisible; syncIsochrone(); });
    $('radius').addEventListener('change', () => { drawStart(); clearSpatial(); tell('Radius updated for your next search or generation.'); });
    $('fit-map').addEventListener('click', fitResults);
    $('clear-spatial').addEventListener('click', clearSpatial);
    $('adventure-form').addEventListener('submit', event => {
      event.preventDefault();
      if (planningStep !== 3) { nextPlanningStep(); return; }
      if (!validatePlanning()) return;
      // Capture values before the loading state temporarily disables inputs.
      let values; try { values = criteria(); } catch (error) { tell(error.message, true); return; }
      run('Finding your next Dublin discoveries…', async () => {
        const adventure = await api('/api/adventures/', 'POST', values);
        renderAdventure(adventure, true, true);
        tell(adventure.warnings.length ? adventure.warnings.join(' ') : 'Your adventure is ready and saved. Let curiosity lead the way.');
        await refreshSaved();
      });
    });
    $('refresh-saved').addEventListener('click', () => run('Loading saved adventures…', async () => { await refreshSaved(); tell('Saved adventures refreshed.'); }));
    $('more-saved').addEventListener('click', () => run('Loading more adventures…', async () => { await refreshSaved(true); tell('More adventures loaded.'); }));
    $('walking-route').addEventListener('click', () => {
      if (!state.walking || state.busy) return;
      state.walkingVisible = !state.walkingVisible;
      drawWalking();
    });
    $('regenerate').addEventListener('click', () => {
      if (!state.adventure) return;
      if (!validatePlanning()) return;
      if (!window.confirm('Replace the stops using the current builder settings? This resets all visited progress.')) return;
      let values; try { values = criteria(); } catch (error) { tell(error.message, true); return; }
      run('Regenerating your adventure…', async () => {
        const adventure = await api(`/api/adventures/${state.adventure.id}/regenerate/`, 'POST', {...values, confirm_reset: true});
        renderAdventure(adventure, true, true); tell(adventure.warnings.join(' ') || 'Adventure regenerated. Visited progress has been reset.'); await refreshSaved();
      });
    });
    $('rename').addEventListener('click', () => {
      const title = window.prompt('Adventure name', state.adventure.title);
      if (title === null) return;
      run('Saving adventure name…', async () => {
        renderAdventure(await api(`/api/adventures/${state.adventure.id}/`, 'PATCH', {title: title.trim()}), false);
        tell('Adventure renamed.'); await refreshSaved();
      });
    });
    $('delete-adventure').addEventListener('click', () => {
      if (!window.confirm('Delete this saved adventure? This cannot be undone.')) return;
      run('Deleting adventure…', async () => {
        await api(`/api/adventures/${state.adventure.id}/`, 'DELETE');
        for (const [key, entry] of walkingCache) { if (entry.id === state.adventure.id) walkingCache.delete(key); }
        state.adventure = null; clearWalking(); state.geometryKey = null; adventureLayer.clearLayers(); stopMarkers.clear(); $('adventure-section').hidden = true; $('welcome').hidden = false; $('journey-link').hidden = true; arrangeQuest();
        live.render(null);
        tell('Adventure deleted. Your imported places and parks are unchanged.'); await refreshSaved(); showActivity('saved');
      });
    });
    $('nearby').addEventListener('click', () => run('Searching nearby places…', async () => {
      const params = queryString(); params.set('categories', categories().join(',')); params.set('page_size', 100);
      const data = await allFeatures(`/api/places/nearby/?${params}`);
      showSpatial(data, 'Nearby places', `${data.count} places within ${metres(Number($('radius').value))} of your selected start.`);
    }));
    $('intersections').addEventListener('click', () => run('Finding intersecting park boundaries…', async () => {
      const params = queryString(); params.set('page_size', 100);
      const data = await allFeatures(`/api/parks/intersecting/?${params}`);
      showSpatial(data, 'Parks overlapping your radius', `${data.count} park boundaries intersect the search area. Categories do not apply to this park-boundary query.`, true);
    }));
    $('park-search-form').addEventListener('submit', event => {
      event.preventDefault(); const search = $('park-search').value.trim();
      if (!search) { tell('Enter a park name.', true); return; }
      run('Finding parks…', async () => {
        const data = await api(`/api/parks/?search=${encodeURIComponent(search)}&page_size=20`);
        const results = $('park-results'); results.replaceChildren();
        for (const feature of data.features) results.append(button(`Inside ${feature.properties.name}`, () => insidePark(feature), 'search-choice'));
        tell(data.count ? `Choose a park to find places within its boundary.${data.count > 20 ? ' Showing the first 20; refine your search.' : ''}` : 'No matching parks. Try a shorter name.');
      });
    });
    arrangeQuest();
    run('Preparing your guest session…', async () => {
      state.csrf = (await api('/api/session/')).csrfToken;
      await refreshRewards();
      await refreshSaved(); tell('Choose a starting point on the map or search for a place.');
    });
  }
  try { setup(); }
  catch { tell('The map could not start. Reload the page; if this continues, check that the application static files are available.', true); }
})();
