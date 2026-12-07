/* Optional foreground geolocation. Reported fixes never enter persistent storage. */
'use strict';
window.DublinQuestLive = {
  create({map, api, run, renderAdventure, refreshSaved, showRewards, isBusy, tell, showMap}) {
    const $ = id => document.getElementById(id);
    const panel = $('live-adventure');
    const radius = Number(panel.dataset.radius), maxAccuracy = Number(panel.dataset.maxAccuracy);
    let adventure = null, watch = null, generation = 0, position = null;
    let marker = null, accuracyCircle = null, expiryTimer = null;
    const fresh = () => position && Date.now() - position.timestamp <= 30000;
    const next = () => adventure?.stops.find(stop => !stop.visited);

    function update() {
      const stop = next();
      panel.classList.toggle('tracking', watch !== null);
      panel.classList.toggle('complete', Boolean(adventure) && !stop);
      $('quest-action-bar').classList.toggle('tracking', watch !== null);
      $('quest-action-bar').classList.toggle('complete', Boolean(adventure) && !stop);
      $('live-toggle').textContent = watch === null ? 'Start tracking' : 'Stop tracking';
      $('live-toggle').disabled = isBusy() && watch === null;
      $('live-recenter').disabled = !fresh() || isBusy();
      $('live-progress').textContent = adventure ? `${adventure.progress.visited} / ${adventure.progress.total} visited` : '';
      $('live-destination').textContent = stop ? `Next: ${stop.place.properties.name}` : 'All stops marked visited.';
      $('live-distance').textContent = '';
      $('live-check-in').disabled = true;
      if (adventure && !stop) {
        $('live-status').textContent = 'All stops visited. Your progress is saved; tracking can be stopped.';
        return;
      }
      if (!fresh()) {
        if (position) $('live-status').textContent = 'Location is stale. Wait for a new fix or restart tracking; manual visits still work.';
        return;
      }
      if (!stop) return;
      const [lng, lat] = stop.place.geometry.coordinates;
      // Leaflet's geodesic distance is a UI hint only. PostGIS independently checks
      // projected metres and uncertainty; borderline browser estimates can differ.
      const distance = map.distance([position.lat, position.lng], [lat, lng]);
      $('live-distance').textContent = `${Math.round(distance)} m away · straight line · reported accuracy ±${Math.ceil(position.accuracy)} m`;
      const eligible = position.accuracy <= maxAccuracy && distance + position.accuracy <= radius;
      $('live-check-in').disabled = !eligible || isBusy() || !navigator.onLine;
      $('live-status').textContent = position.accuracy > maxAccuracy
        ? `GPS accuracy is too poor for check-in. Wait for ±${maxAccuracy} m or better, or mark visited manually.`
        : eligible ? 'You can request a GPS-assisted check-in. Your reported position will be checked.'
        : `Move closer for GPS check-in (within ${radius} m including accuracy), or mark visited manually.`;
    }

    function stopTracking(message = 'Tracking off. Start GPS for distance and check-in, or mark visited manually.') {
      generation += 1; // Ignore callbacks queued by a cleared watcher.
      if (watch !== null) navigator.geolocation.clearWatch(watch);
      watch = null; position = null;
      clearInterval(expiryTimer); expiryTimer = null;
      if (marker) map.removeLayer(marker);
      if (accuracyCircle) map.removeLayer(accuracyCircle);
      marker = accuracyCircle = null;
      $('live-status').textContent = message;
      update();
    }

    function startTracking() {
      if (watch !== null || !adventure) return;
      if (!window.isSecureContext || !navigator.geolocation) {
        $('live-status').textContent = 'Location is unavailable. Use HTTPS and a supported browser, or mark stops visited manually.';
        return;
      }
      const current = ++generation;
      $('live-status').textContent = 'Waiting for location permission and a fresh GPS fix…';
      try {
        watch = navigator.geolocation.watchPosition(fix => {
          if (current !== generation) return;
          const {latitude: lat, longitude: lng, accuracy} = fix.coords;
          if (![lat, lng, accuracy, fix.timestamp].every(Number.isFinite) ||
              Math.abs(lat) > 90 || Math.abs(lng) > 180 || accuracy < 0) {
            position = null; update();
            $('live-status').textContent = 'The browser returned an invalid location. Manual visits remain available.';
            return;
          }
          position = {lat, lng, accuracy, timestamp: fix.timestamp};
          if (!fresh()) { update(); return; }
          const point = [lat, lng];
          if (!marker) {
            marker = L.circleMarker(point, {radius: 9, color: '#ffffff', weight: 3,
              fillColor: '#126b9a', fillOpacity: 1, bubblingMouseEvents: false}).addTo(map)
              .bindPopup('Your reported location — not an attraction');
            accuracyCircle = L.circle(point, {radius: accuracy, color: '#126b9a',
              weight: 1, fillOpacity: .07, interactive: false}).addTo(map);
          } else {
            marker.setLatLng(point); accuracyCircle.setLatLng(point).setRadius(accuracy);
          }
          update(); // Never pan/fit the map or request a new walking route here.
        }, error => {
          if (current !== generation) return;
          if (error.code === 1) {
            stopTracking('Location permission denied. Allow it in browser settings to retry, or mark visited manually.');
          } else {
            position = null;
            if (marker) { map.removeLayer(marker); marker = null; }
            if (accuracyCircle) { map.removeLayer(accuracyCircle); accuracyCircle = null; }
            update();
            $('live-status').textContent = error.code === 3
              ? 'Location timed out. Waiting for another fix; you can stop tracking or mark visited manually.'
              : 'Location is unavailable. Waiting for another fix; manual visits still work.';
          }
        }, {enableHighAccuracy: true, timeout: 10000, maximumAge: 0});
        expiryTimer = setInterval(update, 5000);
        update();
      } catch {
        stopTracking('Location could not start. Check browser permissions or mark visited manually.');
      }
    }

    $('live-toggle').addEventListener('click', () => watch === null ? startTracking() : stopTracking());
    $('live-recenter').addEventListener('click', () => {
      if (fresh()) { showMap(); map.setView([position.lat, position.lng], 17); }
    });
    $('live-check-in').addEventListener('click', () => {
      update();
      const stop = next();
      if (!stop || $('live-check-in').disabled) return;
      if (!window.confirm(`Confirm GPS-assisted arrival at ${stop.place.properties.name}? This validates reported coordinates, not physical attendance.`)) return;
      const id = adventure.id, fix = {...position};
      run('Checking your reported position…', async () => {
        const result = await api(`/api/adventures/${id}/stops/${stop.id}/check-in/`, 'POST', {
          lat: fix.lat, lng: fix.lng, accuracy_m: fix.accuracy,
        });
        renderAdventure(result.adventure, false);
        showRewards(result.rewards);
        tell(result.check_in.detail);
        await refreshSaved();
      });
    });
    // Foreground only: stop on hide/page exit, editing, switching or regeneration.
    window.addEventListener('pagehide', () => stopTracking());
    document.addEventListener('visibilitychange', () => { if (document.hidden) stopTracking('Tracking paused while the app was hidden. Start again when ready.'); });
    window.addEventListener('online', update);
    window.addEventListener('offline', update);
    return {
      render(value, changed = false) {
        if (changed || !value) stopTracking();
        adventure = value; panel.hidden = !value;
        update();
      },
      stop: stopTracking,
      update,
    };
  },
};
