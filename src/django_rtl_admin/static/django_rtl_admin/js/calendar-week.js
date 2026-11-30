/*
 * Locale-aware first-day-of-week and weekend shading for the Django admin
 * date widget calendar.
 *
 * Loaded via django_rtl_admin/calendar_week.html without modifying contrib
 * admin/js/calendar.js.  Patches CalendarNamespace.firstDayOfWeek and wraps
 * CalendarNamespace.draw so weekend date cells carry .rtl-admin-weekend.
 */
(() => {
  "use strict";

  const currentScript = document.currentScript;

  function parseWeekday(raw) {
    if (raw === null || raw === undefined) {
      return null;
    }
    const trimmed = String(raw).trim();
    if (trimmed === "" || !/^\d+$/.test(trimmed)) {
      return null;
    }
    const value = Number(trimmed);
    return Number.isInteger(value) && value >= 0 && value <= 6 ? value : null;
  }

  function parseWeekendSet(raw) {
    const weekendSet = new Set();
    if (!raw) {
      return weekendSet;
    }
    const cleaned = String(raw).trim().replace(/^\[/, "").replace(/\]$/, "");
    if (!cleaned) {
      return weekendSet;
    }
    const parts = cleaned.split(",");
    for (let i = 0; i < parts.length; i++) {
      const day = parseWeekday(parts[i]);
      if (day !== null) {
        weekendSet.add(day);
      }
    }
    return weekendSet;
  }

  function readConfig() {
    const scriptEl =
      document.getElementById("rtl-admin-calendar-week") ||
      currentScript ||
      document.querySelector('script[src*="calendar-week.js"]');
    if (!scriptEl) {
      return { firstDayOfWeek: null, weekendSet: new Set() };
    }
    return {
      firstDayOfWeek: parseWeekday(scriptEl.getAttribute("data-first-day-of-week")),
      weekendSet: parseWeekendSet(scriptEl.getAttribute("data-weekend-days")),
    };
  }

  function applyCalendarWeek() {
    const ns = window.CalendarNamespace;
    if (!ns || typeof ns.draw !== "function") {
      return false;
    }

    const config = readConfig();
    ns._rtlAdminWeekConfig = config;
    if (config.firstDayOfWeek !== null) {
      ns.firstDayOfWeek = config.firstDayOfWeek;
    }

    if (!ns._rtlAdminOriginalDraw) {
      ns._rtlAdminOriginalDraw = ns.draw;
      ns.draw = function (month, year, divId, callback, selected) {
        const result = ns._rtlAdminOriginalDraw.call(
          this,
          month,
          year,
          divId,
          callback,
          selected,
        );
        const calDiv = document.getElementById(divId);
        if (!calDiv) {
          return result;
        }
        const activeConfig = ns._rtlAdminWeekConfig || config;
        const rawFirst = Number(ns.firstDayOfWeek);
        const firstDay = Number.isInteger(rawFirst) ? ((rawFirst % 7) + 7) % 7 : 0;
        const rows = calDiv.querySelectorAll("table tr");
        for (let r = 1; r < rows.length; r++) {
          const cells = rows[r].children;
          for (let col = 0; col < cells.length; col++) {
            const cell = cells[col];
            if (cell.tagName === "TD" && !cell.classList.contains("nonday")) {
              const weekday = (col + firstDay) % 7;
              cell.classList.toggle(
                "rtl-admin-weekend",
                activeConfig.weekendSet.has(weekday),
              );
            }
          }
        }
        return result;
      };
    }

    if (
      window.DateTimeShortcuts &&
      Array.isArray(window.DateTimeShortcuts.calendars)
    ) {
      for (let i = 0; i < window.DateTimeShortcuts.calendars.length; i++) {
        const cal = window.DateTimeShortcuts.calendars[i];
        if (cal && typeof cal.drawCurrent === "function") {
          cal.drawCurrent();
        }
      }
    }
    return true;
  }

  if (!applyCalendarWeek()) {
    if (document.readyState === "loading") {
      document.addEventListener("DOMContentLoaded", () => {
        if (!applyCalendarWeek()) {
          window.addEventListener("load", applyCalendarWeek);
        }
      });
    } else {
      window.addEventListener("load", applyCalendarWeek);
    }
  }
})();
