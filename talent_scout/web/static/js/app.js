(function () {
  // Prevent double submits and show a subtle loading state.
  document.addEventListener('submit', function (e) {
    var form = e.target;
    if (!form || !form.matches('[data-submit-form]')) return;
    if (form.dataset.submitting === 'true') {
      e.preventDefault();
      return;
    }
    var submitter = e.submitter;
    if (submitter && submitter.dataset.confirm) {
      if (!window.confirm(submitter.dataset.confirm)) {
        e.preventDefault();
        return;
      }
    }
    // Preserve the clicked button's name/value before disabling buttons.
    if (submitter && submitter.name) {
      var hidden = form.querySelector('input[type="hidden"][data-submit-action]');
      if (!hidden) {
        hidden = document.createElement('input');
        hidden.type = 'hidden';
        hidden.setAttribute('data-submit-action', 'true');
        form.appendChild(hidden);
      }
      hidden.name = submitter.name;
      hidden.value = submitter.value;
    }
    form.dataset.submitting = 'true';
    var buttons = form.querySelectorAll('[data-submit-button]');
    buttons.forEach(function (btn) {
      btn.disabled = true;
      btn.classList.add('is-loading');
    });
  });

  // Evidence drawer
  var dataEl = document.getElementById('evidence-data');
  if (!dataEl) return;
  var data;
  try { data = JSON.parse(dataEl.textContent || '{}'); } catch (err) { return; }

  var drawer = document.getElementById('evidence-drawer');
  var body = document.getElementById('drawer-body');
  var title = document.getElementById('drawer-title');
  var subtitle = document.getElementById('drawer-subtitle');
  if (!drawer || !body || !title || !subtitle) return;

  function esc(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

  function safeUrl(url) {
    if (!url) return '';
    try {
      var u = new URL(url, window.location.origin);
      if (u.protocol === 'http:' || u.protocol === 'https:') return u.href;
    } catch (e) {}
    return '';
  }

  function render(ids, heading, sub) {
    title.textContent = heading || 'Supporting postings';
    subtitle.textContent = sub || '';
    if (!ids || !ids.length) {
      body.innerHTML = '<p class="empty-text">No evidence postings were linked.</p>';
      return;
    }
    var html = '';
    ids.forEach(function (id) {
      var p = (data.postings || {})[id];
      if (!p) {
        html += '<div class="evidence-missing">Posting <span class="mono">' + esc(id) + '</span> (record not found)</div>';
        return;
      }
      var meta = [];
      if (p.employer) meta.push(esc(p.employer));
      if (p.location) meta.push(esc(p.location));
      if (p.published_date) meta.push(esc(p.published_date));
      if (p.source) meta.push('Source: ' + esc(p.source));
      var link = safeUrl(p.url);
      html += '<div class="evidence-card">' +
        '<div class="evidence-title">' + esc(p.title || 'Untitled posting') + '</div>' +
        '<div class="evidence-meta">' + (meta.join(' · ') || 'No additional details') + '</div>' +
        (link ? '<a class="evidence-link" href="' + esc(link) + '" target="_blank" rel="noopener noreferrer">Open posting</a>' : '<span class="muted">No public link</span>') +
        '<div class="muted" style="margin-top:8px;font-size:12px;">Posting ID: <span class="mono">' + esc(p.posting_id) + '</span></div>' +
      '</div>';
    });
    body.innerHTML = html;
  }

  function openDrawer(key) {
    var payload = null;
    if (key === 'outlook') payload = data.outlook;
    else if (key.indexOf('insight-') === 0) payload = (data.insights || [])[parseInt(key.split('-')[1], 10)];
    else if (key.indexOf('skill-') === 0) payload = (data.skills || [])[parseInt(key.split('-')[1], 10)];
    if (!payload) return;
    render(payload.ids || [], payload.title, payload.subtitle);
    drawer.classList.add('is-open');
    drawer.setAttribute('aria-hidden', 'false');
  }

  function closeDrawer() {
    drawer.classList.remove('is-open');
    drawer.setAttribute('aria-hidden', 'true');
  }

  document.addEventListener('click', function (e) {
    var openBtn = e.target.closest('[data-evidence-open]');
    if (openBtn) { openDrawer(openBtn.getAttribute('data-evidence-open')); return; }
    if (e.target.closest('[data-evidence-close]')) { closeDrawer(); }
  });

  document.addEventListener('keydown', function (e) {
    if (e.key === 'Escape') closeDrawer();
  });
})();
