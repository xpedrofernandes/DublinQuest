/* Progressive enhancement only: no API, session or quest data is stored here. */
'use strict';
(() => {
  const install = document.getElementById('pwa-install');
  const help = document.getElementById('pwa-install-help');
  const updateNotice = document.getElementById('pwa-update-notice');
  const updateButton = document.getElementById('pwa-update');
  const updateStatus = document.getElementById('pwa-update-status');
  const standalone = window.matchMedia('(display-mode: standalone)');
  let installPrompt = null, waitingWorker = null, reloadAccepted = false;

  function showHelp(visible) {
    help.hidden = !visible;
    install.setAttribute('aria-expanded', String(visible));
  }
  function installedDisplay() {
    install.hidden = standalone.matches || navigator.standalone === true;
    if (install.hidden) showHelp(false);
  }
  installedDisplay();
  standalone.addEventListener('change', installedDisplay);
  window.addEventListener('appinstalled', () => {
    installPrompt = null; install.hidden = true; showHelp(false);
  });
  // Browsers without this event retain the short platform-specific instructions.
  window.addEventListener('beforeinstallprompt', event => {
    event.preventDefault(); installPrompt = event;
  });
  install.addEventListener('click', async () => {
    if (!installPrompt) { showHelp(help.hidden); return; }
    const prompt = installPrompt; installPrompt = null;
    try { await prompt.prompt(); await prompt.userChoice; }
    catch { showHelp(true); }
  });
  document.getElementById('pwa-close-help').addEventListener('click', () => {
    showHelp(false); install.focus();
  });

  const showConnection = () => { document.getElementById('pwa-connection').hidden = navigator.onLine; };
  window.addEventListener('online', showConnection);
  window.addEventListener('offline', showConnection);
  showConnection();

  const defaultUpdateMessage = updateStatus.textContent;
  function clearUpdate() {
    waitingWorker = null;
    updateNotice.hidden = true;
    updateButton.disabled = false;
    updateStatus.textContent = defaultUpdateMessage;
  }
  function offerUpdate(registration) {
    const worker = registration.waiting;
    if (!worker || worker.state !== 'installed') { clearUpdate(); return; }
    if (waitingWorker !== worker) {
      // Another app window may activate or replace this waiting worker.
      worker.addEventListener('statechange', () => offerUpdate(registration));
    }
    waitingWorker = worker;
    updateNotice.hidden = false;
  }
  updateButton.addEventListener('click', () => {
    if (!waitingWorker || waitingWorker.state !== 'installed') { clearUpdate(); return; }
    if (document.querySelector('main').hasAttribute('aria-busy')) {
      updateStatus.textContent = 'Finish the current action, then choose Update app again.';
      return;
    }
    if (!window.confirm('Reload DublinQuest to update? Saved progress remains on the server. Unsaved form choices will be lost.')) return;
    reloadAccepted = true; updateButton.disabled = true;
    waitingWorker.postMessage({type: 'SKIP_WAITING'});
  });

  if (!('serviceWorker' in navigator) || !window.isSecureContext) return;
  navigator.serviceWorker.addEventListener('controllerchange', () => {
    if (reloadAccepted) window.location.reload();
    else clearUpdate(); // Keep this window's unsaved choices; remove the stale notice.
  });
  // Use a stable root URL and bypass the HTTP cache when checking worker updates.
  navigator.serviceWorker.register('/service-worker.js', {scope: '/', updateViaCache: 'none'})
    .then(registration => {
      offerUpdate(registration);
      registration.addEventListener('updatefound', () => {
        const worker = registration.installing;
        worker?.addEventListener('statechange', () => {
          if (worker.state === 'installed' && navigator.serviceWorker.controller) offerUpdate(registration);
        });
      });
      document.addEventListener('visibilitychange', () => {
        if (!document.hidden && navigator.onLine) registration.update().catch(() => {});
      });
    })
    .catch(() => {
      // Registration is optional enhancement: do not interrupt the working map/API.
      console.warn('DublinQuest offline support is unavailable; online exploration still works.');
    });
})();
