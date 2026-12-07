/*
 * Live SMS segment counter for SmsTextarea widgets.
 *
 * No dependencies. Recomputes GSM-7 / UCS-2 segment counts on every input
 * event, using the same tables as django_rtl_admin.sms on the server.
 * The server renders the initial count, so the widget is readable without JS.
 */
(function () {
  'use strict';

  var BASIC = '@£$¥èéùìòÇ\nØø\rÅåΔ_ΦΓΛΩΠΨΣΘΞÆæßÉ !"#¤%&\'()*+,-./0123456789:;<=>?¡' +
    'ABCDEFGHIJKLMNOPQRSTUVWXYZÄÖÑÜ§¿abcdefghijklmnopqrstuvwxyzäöñüà';
  var EXTENSION = '^{}\\[~]|€\f';

  function smsInfo(text) {
    var gsmLength = 0;
    var ucs2Length = 0;
    var isGsm = true;
    var offending = [];
    var seen = {};
    var chars = Array.from(text || '');
    for (var i = 0; i < chars.length; i++) {
      var ch = chars[i];
      if (BASIC.indexOf(ch) !== -1) {
        gsmLength += 1;
      } else if (EXTENSION.indexOf(ch) !== -1) {
        gsmLength += 2;
      } else {
        isGsm = false;
        if (!seen[ch]) {
          seen[ch] = true;
          offending.push(ch);
        }
      }
      ucs2Length += ch.codePointAt(0) > 0xffff ? 2 : 1;
    }
    function plan(length, single, segment) {
      if (length <= 0) { return [0, single, single]; }
      if (length <= single) { return [1, single, single - length]; }
      var segments = Math.ceil(length / segment);
      return [segments, segment, segments * segment - length];
    }
    if (isGsm) {
      var g = plan(gsmLength, 160, 153);
      return { encoding: 'gsm7', label: 'GSM-7', length: gsmLength, segments: g[0], remaining: g[2] };
    }
    var u = plan(ucs2Length, 70, 67);
    return { encoding: 'ucs2', label: 'UCS-2', length: ucs2Length, segments: u[0], remaining: u[2] };
  }

  function update(counter, textarea) {
    var info = smsInfo(textarea.value);
    var template = counter.getAttribute('data-sms-template') ||
      '%(encoding)s · %(segments)s segment(s) · %(remaining)s remaining';
    counter.textContent = template
      .split('%(encoding)s').join(info.label)
      .split('%(segments)s').join(String(info.segments))
      .split('%(remaining)s').join(String(info.remaining));
    counter.setAttribute('data-encoding', info.encoding);
    counter.setAttribute('data-segments', String(info.segments));
    counter.setAttribute('data-remaining', String(info.remaining));
    counter.setAttribute('data-length', String(info.length));
  }

  function counterFor(textarea) {
    if (textarea.id) {
      var byId = document.querySelector('[data-sms-counter][data-sms-for="' + textarea.id + '"]');
      if (byId) { return byId; }
    }
    var next = textarea.nextElementSibling;
    if (next && next.hasAttribute('data-sms-counter')) { return next; }
    return null;
  }

  function init(scope) {
    var counters = (scope || document).querySelectorAll('[data-sms-counter]');
    for (var i = 0; i < counters.length; i++) {
      var counter = counters[i];
      var id = counter.getAttribute('data-sms-for');
      var textarea = id ? document.getElementById(id) : null;
      if (!textarea && counter.previousElementSibling && counter.previousElementSibling.tagName === 'TEXTAREA') {
        textarea = counter.previousElementSibling;
      }
      if (textarea) { update(counter, textarea); }
    }
  }

  document.addEventListener('input', function (event) {
    var target = event.target;
    if (!target || target.tagName !== 'TEXTAREA') { return; }
    var counter = counterFor(target);
    if (counter) { update(counter, target); }
  });

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () { init(document); });
  } else {
    init(document);
  }
})();
