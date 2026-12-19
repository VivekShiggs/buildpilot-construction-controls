import {
  addDaysISO,
  canPlanWrite,
  diffDays,
  esc,
  floatCell,
  icon,
  isWorkingDay,
  mediumDate,
  money,
  monthRange,
  number,
  openActivityModal,
  openRelationshipModal,
  parseISO,
  pbadge,
  pct,
  planApi,
  planEmpty,
  plabel,
  shortDate,
  toast,
  toastError,
  weekdayShort,
  workingDaysInclusive,
  warningsBanner,
} from "./shared.js";

const ROW_H = 34;
const HEADER_H = 54;
const TABLE_W = 540;
const BAR_H = 17;
const BUFFER = 8;
const ZOOMS = {
  day: { px: 26, label: "Day" },
  week: { px: 9, label: "Week" },
  month: { px: 4, label: "Month" },
};

function chartRange(activities, baselineMap, settings) {
  const dates = [];
  const push = (value) => {
    if (!value) return;
    const iso = String(value).slice(0, 10);
    if (parseISO(iso)) dates.push(iso);
  };
  for (const act of activities) {
    push(act.early_start);
    push(act.early_finish);
  }
  for (const base of baselineMap.values()) {
    push(base.start_date);
    push(base.finish_date);
  }
  push(settings?.data_date);
  push(settings?.schedule_start);
  let start = dates.length ? dates.reduce((a, b) => (a < b ? a : b)) : new Date().toISOString().slice(0, 10);
  let end = dates.length ? dates.reduce((a, b) => (a > b ? a : b)) : start;
  start = addDaysISO(start, -5);
  end = addDaysISO(end, 12);
  if (diffDays(start, end) < 28) end = addDaysISO(start, 28);
  return { start, end, days: diffDays(start, end) + 1 };
}

function monthSegments(startISO, endISO, px) {
  const out = [];
  let cursor = startISO;
  let guard = 0;
  while (diffDays(cursor, endISO) >= 0 && guard < 400) {
    guard += 1;
    const date = parseISO(cursor);
    const next = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1));
    let nextISO = `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}-01`;
    if (diffDays(nextISO, endISO) < 0) nextISO = addDaysISO(endISO, 1);
    const span = Math.max(1, diffDays(cursor, nextISO));
    out.push({
      left: diffDays(startISO, cursor) * px,
      width: span * px,
      label: monthRange(cursor),
    });
    cursor = nextISO;
  }
  return out;
}

function tickSegments(startISO, endISO, zoom, px) {
  const span = diffDays(startISO, endISO);
  const ticks = [];
  if (zoom === "day" && span <= 240) {
    for (let i = 0; i <= span; i += 1) {
      const iso = addDaysISO(startISO, i);
      const date = parseISO(iso);
      ticks.push({
        left: i * px,
        width: px,
        label: String(date.getUTCDate()),
        sub: weekdayShort(iso),
        iso,
        cls: "day",
      });
    }
  } else if (zoom === "day") {
    for (let i = 0; i <= span; i += 7) {
      const iso = addDaysISO(startISO, i);
      ticks.push({ left: i * px, width: 7 * px, label: shortDate(iso), sub: "", iso, cls: "week" });
    }
  } else if (zoom === "week") {
    for (let i = 0; i <= span; i += 7) {
      const iso = addDaysISO(startISO, i);
      ticks.push({ left: i * px, width: 7 * px, label: shortDate(iso), sub: "", iso, cls: "week" });
    }
  } else {
    let cursor = startISO;
    let guard = 0;
    while (diffDays(cursor, endISO) >= 0 && guard < 400) {
      guard += 1;
      const date = parseISO(cursor);
      const next = new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth() + 1, 1));
      let nextISO = `${next.getUTCFullYear()}-${String(next.getUTCMonth() + 1).padStart(2, "0")}-01`;
      if (diffDays(nextISO, endISO) < 0) nextISO = addDaysISO(endISO, 1);
      const days = Math.max(1, diffDays(cursor, nextISO));
      ticks.push({
        left: diffDays(startISO, cursor) * px,
        width: days * px,
        label: monthRange(cursor),
        sub: "",
        iso: cursor,
        cls: "month",
      });
      cursor = nextISO;
    }
  }
  return ticks;
}

export async function renderGantt(container, ctx) {
  const state = {
    zoom: "week",
    search: "",
    wbs: "",
    criticalOnly: false,
    showCritical: true,
    showBaseline: true,
    showLogic: true,
    showProgress: true,
    selected: null,
    scrollLeft: 0,
  };
  let data = ctx.gantt || {};
  let teardownFns = [];
  let dragCleanup = null;
  let raf = 0;
  let disposed = false;
  let lastRange = "";
  let searchTimer = null;

  const on = (target, type, handler, options) => {
    target.addEventListener(type, handler, options);
    teardownFns.push(() => target.removeEventListener(type, handler, options));
  };

  function teardown() {
    if (dragCleanup) {
      try {
        dragCleanup();
      } catch {
        /* ignore */
      }
      dragCleanup = null;
    }
    if (raf) {
      cancelAnimationFrame(raf);
      raf = 0;
    }
    teardownFns.forEach((fn) => fn());
    teardownFns = [];
    lastRange = "";
  }

  async function refresh() {
    await ctx.reload();
    data = ctx.gantt || {};
    build();
  }

  function build() {
    if (disposed) return;
    teardown();
    container.innerHTML = "";

    const activities = data.activities || [];
    const calendars = data.calendars || [];
    const defaultCal = calendars.find((cal) => cal.is_default) || calendars[0] || null;
    const calById = new Map(calendars.map((cal) => [cal.id, cal]));
    const baselineMap = new Map((data.baseline_activities || []).map((row) => [row.source_activity_id, row]));
    const settings = data.settings || ctx.settings || {};
    const currency = ctx.project?.currency || data.project?.currency || "USD";

    const calendarFor = (act) => calById.get(act.calendar_id || "") || defaultCal;

    function filteredActivities() {
      const term = state.search.trim().toLowerCase();
      return activities.filter((act) => {
        if (state.criticalOnly && !act.is_critical) return false;
        if (state.wbs && act.wbs_id !== state.wbs) return false;
        if (term) {
          const haystack = `${act.code} ${act.name} ${act.wbs_code || ""}`.toLowerCase();
          if (!haystack.includes(term)) return false;
        }
        return true;
      });
    }

    const headMarkup = `<div class="pl-view-head">
      <div>
        <h2 class="pl-view-title">${icon("gantt")} Gantt chart</h2>
        <p class="pl-view-sub">Interactive schedule: drag bars to constrain start, drag the right edge to change duration, drag the link handle to add logic.</p>
      </div>
      <div class="row wrap">
        <button type="button" class="btn btn-sm btn-secondary" data-gantt-refresh>${icon("refresh")} Refresh</button>
        ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-gantt-add>${icon("plus")} New activity</button>` : ""}
      </div>
    </div>`;

    const toolbarMarkup = `<div class="gantt-toolbar">
      <div class="search-box">${icon("search")}<input class="input" type="search" placeholder="Filter activities…" data-gantt-search value="${esc(state.search)}" /></div>
      <select class="select" data-gantt-wbs>
        <option value="">All WBS nodes</option>
        ${(ctx.wbsItems || [])
          .map(
            (node) =>
              `<option value="${esc(node.id)}" ${state.wbs === node.id ? "selected" : ""}>${esc(node.code)} — ${esc(node.name)}</option>`
          )
          .join("")}
      </select>
      <div class="gantt-zoom" role="group" aria-label="Timeline zoom">
        ${Object.entries(ZOOMS)
          .map(
            ([key, zoom]) =>
              `<button type="button" class="${state.zoom === key ? "active" : ""}" data-gantt-zoom="${key}">${zoom.label}</button>`
          )
          .join("")}
      </div>
      <div class="gantt-toggles">
        <label class="gantt-toggle"><input type="checkbox" data-gantt-toggle="showCritical" ${state.showCritical ? "checked" : ""}/> Critical</label>
        <label class="gantt-toggle"><input type="checkbox" data-gantt-toggle="showBaseline" ${state.showBaseline ? "checked" : ""}/> Baseline</label>
        <label class="gantt-toggle"><input type="checkbox" data-gantt-toggle="showLogic" ${state.showLogic ? "checked" : ""}/> Logic</label>
        <label class="gantt-toggle"><input type="checkbox" data-gantt-toggle="showProgress" ${state.showProgress ? "checked" : ""}/> Progress</label>
        <label class="gantt-toggle"><input type="checkbox" data-gantt-toggle="criticalOnly" ${state.criticalOnly ? "checked" : ""}/> Critical only</label>
      </div>
      <button type="button" class="btn btn-sm btn-secondary" data-gantt-today>${icon("calendar")} Data date</button>
    </div>`;

    const list = filteredActivities();
    if (!activities.length) {
      container.innerHTML = `${headMarkup}
        <section class="card"><div class="card-body">
          ${planEmpty(
            "No activities to chart",
            "Add activities and logic to build an interactive Gantt chart with a calculated critical path.",
            canPlanWrite() ? `<button type="button" class="btn btn-primary" data-gantt-add>${icon("plus")} New activity</button>` : "",
            "gantt"
          )}
        </div></section>`;
      bindHead();
      return;
    }
    if (!list.length) {
      container.innerHTML = `${headMarkup}${toolbarMarkup}
        <section class="card"><div class="card-body">
          ${planEmpty("No activities match", "Change the search or WBS filter to see activities.", "", "filter")}
        </div></section>`;
      bindHead();
      bindToolbar();
      return;
    }

    const range = chartRange(list, baselineMap, settings);
    const px = ZOOMS[state.zoom].px;
    const timelineWidth = Math.max(600, range.days * px);
    const rowsHeight = list.length * ROW_H;
    const totalHeight = HEADER_H + rowsHeight;
    const xOf = (iso) => diffDays(range.start, String(iso).slice(0, 10)) * px;
    const byId = new Map(list.map((act) => [act.id, act]));
    const indexOf = new Map(list.map((act, idx) => [act.id, idx]));
    const rels = (data.relationships || []).filter(
      (rel) => byId.has(rel.predecessor_id) && byId.has(rel.successor_id)
    );

    const months = monthSegments(range.start, range.end, px);
    const ticks = tickSegments(range.start, range.end, state.zoom, px);

    const gridParts = [];
    if (state.zoom === "day" && range.days <= 800) {
      for (let i = 0; i < range.days; i += 1) {
        const iso = addDaysISO(range.start, i);
        if (!isWorkingDay(iso, defaultCal)) {
          gridParts.push(`<rect x="${i * px}" y="0" width="${px}" height="${rowsHeight}" fill="#f2f6f9"/>`);
        }
      }
    }
    for (const tick of ticks) {
      gridParts.push(
        `<line x1="${tick.left}" y1="0" x2="${tick.left}" y2="${rowsHeight}" stroke="#e9eff4" stroke-width="1"/>`
      );
    }
    const dataDateX = settings.data_date ? xOf(settings.data_date) + px / 2 : null;
    if (dataDateX !== null && dataDateX >= 0 && dataDateX <= timelineWidth) {
      gridParts.push(
        `<line x1="${dataDateX}" y1="0" x2="${dataDateX}" y2="${rowsHeight}" stroke="#f5a524" stroke-width="1.6" stroke-dasharray="4 3"/>`
      );
    }
    const gridSvg = `<svg width="${timelineWidth}" height="${rowsHeight}" viewBox="0 0 ${timelineWidth} ${rowsHeight}" class="gantt-grid-svg" aria-hidden="true">${gridParts.join("")}</svg>`;

    container.innerHTML = `${headMarkup}
      ${warningsBanner(data.warnings || [], "Schedule warnings")}
      ${toolbarMarkup}
      <div class="gantt-stage" data-gantt-stage>
        <div class="gantt-scroll" data-gantt-scroll>
          <div class="gantt-canvas" style="width:${TABLE_W + timelineWidth}px;height:${totalHeight}px">
            <div class="gantt-left" style="width:${TABLE_W}px;height:${totalHeight}px">
              <div class="gantt-lhead">
                <div class="gantt-lcell id">ID</div>
                <div class="gantt-lcell name">Activity</div>
                <div class="gantt-lcell num">Dur</div>
                <div class="gantt-lcell num">Start</div>
                <div class="gantt-lcell num">Finish</div>
                <div class="gantt-lcell num">TF</div>
              </div>
              <div class="gantt-lrows gantt-rowlines" data-gantt-lrows style="height:${rowsHeight}px"></div>
            </div>
            <div class="gantt-right" style="left:${TABLE_W}px;width:${timelineWidth}px;height:${totalHeight}px">
              <div class="gantt-rhead">
                <div class="gantt-months">
                  ${months
                    .map(
                      (month) =>
                        `<span class="gantt-month" style="left:${month.left}px;width:${month.width}px">${esc(month.label)}</span>`
                    )
                    .join("")}
                </div>
                <div class="gantt-ticks">
                  ${ticks
                    .map(
                      (tick) =>
                        `<span class="gantt-tick ${tick.cls}" style="left:${tick.left}px;width:${tick.width}px">${tick.sub ? `<i>${esc(tick.sub)}</i>` : ""}<b>${esc(tick.label)}</b></span>`
                    )
                    .join("")}
                </div>
                ${
                  dataDateX !== null && dataDateX >= 0 && dataDateX <= timelineWidth
                    ? `<span class="gantt-date-flag" style="left:${dataDateX}px">Data date</span>`
                    : ""
                }
              </div>
              <div class="gantt-grid gantt-rowlines" style="height:${rowsHeight}px">${gridSvg}</div>
              <div class="gantt-bars gantt-rowlines" data-gantt-bars style="height:${rowsHeight}px"></div>
              <svg class="gantt-links" data-gantt-links width="${timelineWidth}" height="${rowsHeight}" viewBox="0 0 ${timelineWidth} ${rowsHeight}" aria-hidden="true">
                <defs>
                  <marker id="gantt-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth">
                    <path d="M0,0 L6,3 L0,6 z" fill="#8fa2b3"/>
                  </marker>
                  <marker id="gantt-arrow-driving" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth">
                    <path d="M0,0 L6,3 L0,6 z" fill="#c53d3d"/>
                  </marker>
                </defs>
              </svg>
            </div>
          </div>
        </div>
        <aside class="gantt-side hidden" data-gantt-side></aside>
        <div class="gantt-drag-hint" data-gantt-hint hidden></div>
        <svg class="gantt-dragline" data-gantt-dragline hidden aria-hidden="true"></svg>
      </div>
      <div class="gantt-foot">
        <div class="gantt-legend">
          <span><i class="swatch normal"></i> Task</span>
          <span><i class="swatch critical"></i> Critical</span>
          <span><i class="swatch near"></i> Near-critical</span>
          <span><i class="swatch completed"></i> Completed</span>
          <span><i class="swatch milestone"></i> Milestone</span>
          <span><i class="swatch baseline"></i> Baseline</span>
        </div>
        <div class="small muted">${esc(number(list.length))} activities · ${esc(number(rels.length))} logic links · ${esc(number(rowsHeight / ROW_H))} rows · drag a bar to move, right edge to resize</div>
      </div>`;

    const scrollEl = container.querySelector("[data-gantt-scroll]");
    const lrows = container.querySelector("[data-gantt-lrows]");
    const barsLayer = container.querySelector("[data-gantt-bars]");
    const linksSvg = container.querySelector("[data-gantt-links]");
    const side = container.querySelector("[data-gantt-side]");
    const stage = container.querySelector("[data-gantt-stage]");
    const hint = container.querySelector("[data-gantt-hint]");
    const dragline = container.querySelector("[data-gantt-dragline]");

    function barGeometry(act, idx) {
      if (!act.early_start) return null;
      const startISO = act.early_start;
      const finishISO = act.early_finish || act.early_start;
      const milestone = act.activity_type === "milestone";
      const left = milestone ? xOf(startISO) + px / 2 - 8 : xOf(startISO);
      const width = milestone ? 16 : Math.max(px, (diffDays(startISO, finishISO) + 1) * px);
      return {
        left,
        width,
        right: left + width,
        y: idx * ROW_H + ROW_H / 2,
        milestone,
        startISO,
        finishISO,
      };
    }

    function barClass(act) {
      const classes = ["gantt-bar"];
      if (act.activity_type === "milestone") classes.push("milestone");
      if (act.status === "completed") classes.push("completed");
      else if (act.status === "in_progress") classes.push("running");
      if (state.showCritical && act.is_critical && act.status !== "completed") classes.push("critical");
      else if (state.showCritical && act.is_near_critical) classes.push("near");
      if (state.selected === act.id) classes.push("selected");
      return classes.join(" ");
    }

    function barMarkup(act, idx) {
      const geom = barGeometry(act, idx);
      if (!geom) return "";
      const percent = Math.max(0, Math.min(100, Number(act.percent_complete || 0)));
      const base = baselineMap.get(act.id);
      const baselineMarkup = (() => {
        if (!state.showBaseline || !base || !base.start_date) return "";
        const baseLeft = xOf(base.start_date);
        const baseRight = xOf(base.finish_date || base.start_date) + px;
        const width = Math.max(2, baseRight - baseLeft);
        return `<span class="gantt-baseline" style="left:${baseLeft}px;top:${idx * ROW_H + 26}px;width:${width}px" title="Baseline ${esc(shortDate(base.start_date))} – ${esc(shortDate(base.finish_date))}"></span>`;
      })();
      const label = `${act.code} · ${act.name}`;
      if (geom.milestone) {
        return `${baselineMarkup}<div class="${barClass(act)}" data-bar-act="${esc(act.id)}" style="left:${geom.left}px;top:${geom.y - 9}px;width:16px;height:18px" title="${esc(label)} · ${esc(shortDate(act.early_start))}">
          <span class="gantt-diamond"></span>
          <span class="gantt-connect" data-connect="${esc(act.id)}" title="Drag to link a successor">${icon("link")}</span>
        </div>`;
      }
      return `${baselineMarkup}<div class="${barClass(act)}" data-bar-act="${esc(act.id)}" style="left:${geom.left}px;top:${geom.y - BAR_H / 2}px;width:${geom.width}px;height:${BAR_H}px" title="${esc(label)} · ${esc(shortDate(act.early_start))} → ${esc(shortDate(act.early_finish))} · ${esc(number(act.duration_days))}d · float ${esc(act.total_float ?? 0)}d">
        <span class="gantt-bar-fill"></span>
        ${
          state.showProgress && percent > 0
            ? `<span class="gantt-progress" style="width:${percent}%"></span>`
            : ""
        }
        <span class="gantt-bar-label">${esc(act.code)} · ${esc(act.name)}</span>
        <span class="gantt-resize" data-resize="${esc(act.id)}" title="Drag to change duration"></span>
        <span class="gantt-connect" data-connect="${esc(act.id)}" title="Drag to link a successor">${icon("link")}</span>
      </div>`;
    }

    function rowMarkup(act, idx) {
      const float = Number(act.total_float ?? 0);
      return `<div class="gantt-row ${state.selected === act.id ? "selected" : ""}" data-row-act="${esc(act.id)}" style="top:${idx * ROW_H}px;height:${ROW_H}px" title="${esc(act.name)}">
        <div class="gantt-lcell id"><span class="mono">${esc(act.code)}</span>${act.is_critical ? `<i class="gantt-critical-dot" title="Critical"></i>` : ""}</div>
        <div class="gantt-lcell name"><span class="gantt-row-name">${esc(act.name)}</span><span class="gantt-row-wbs">${esc(act.wbs_code || "")}</span></div>
        <div class="gantt-lcell num">${esc(number(act.duration_days))}</div>
        <div class="gantt-lcell num">${esc(shortDate(act.early_start))}</div>
        <div class="gantt-lcell num">${esc(shortDate(act.early_finish))}</div>
        <div class="gantt-lcell num ${float < 0 ? "negative" : ""}">${esc(number(float))}</div>
      </div>`;
    }

    function linkPaths(startIdx, endIdx) {
      if (!state.showLogic || !rels.length) return "";
      const parts = [];
      for (const rel of rels) {
        const predIdx = indexOf.get(rel.predecessor_id);
        const succIdx = indexOf.get(rel.successor_id);
        if (predIdx === undefined || succIdx === undefined) continue;
        if (predIdx < startIdx || predIdx > endIdx || succIdx < startIdx || succIdx > endIdx) continue;
        const pred = byId.get(rel.predecessor_id);
        const succ = byId.get(rel.successor_id);
        const predGeom = barGeometry(pred, predIdx);
        const succGeom = barGeometry(succ, succIdx);
        if (!predGeom || !succGeom) continue;
        let fromX = predGeom.right + 2;
        let toX = succGeom.left - 6;
        if (rel.rel_type === "SS") {
          fromX = predGeom.left;
          toX = succGeom.left - 6;
        } else if (rel.rel_type === "FF") {
          fromX = predGeom.right + 2;
          toX = succGeom.right + 6;
        } else if (rel.rel_type === "SF") {
          fromX = predGeom.left;
          toX = succGeom.right + 6;
        }
        const y1 = predGeom.y;
        const y2 = succGeom.y;
        const outX = fromX + 8;
        const inX = toX - 8;
        let d;
        if (inX > outX + 4) {
          d = `M ${fromX} ${y1} H ${outX} V ${y2} H ${toX}`;
        } else {
          const midY = y1 + (y2 - y1) / 2;
          d = `M ${fromX} ${y1} H ${fromX + 6} V ${midY} H ${toX - 6} V ${y2} H ${toX}`;
        }
        parts.push(
          `<path d="${d}" class="gantt-link ${rel.is_driving ? "driving" : ""}" marker-end="url(#${rel.is_driving ? "gantt-arrow-driving" : "gantt-arrow"})"/>`
        );
      }
      return parts.join("");
    }

    function renderVisible(force = false) {
      if (!scrollEl || !lrows || !barsLayer) return;
      const scrollTop = scrollEl.scrollTop;
      const start = Math.max(0, Math.floor(scrollTop / ROW_H) - BUFFER);
      const end = Math.min(
        list.length,
        Math.ceil((scrollTop + Math.max(scrollEl.clientHeight, 480) - HEADER_H) / ROW_H) + BUFFER
      );
      const key = `${start}:${end}:${state.selected}:${state.showCritical}:${state.showBaseline}:${state.showProgress}:${state.showLogic}`;
      if (!force && key === lastRange) return;
      lastRange = key;
      let leftHtml = "";
      let barHtml = "";
      for (let idx = start; idx < end; idx += 1) {
        const act = list[idx];
        if (!act) continue;
        leftHtml += rowMarkup(act, idx);
        barHtml += `<div class="gantt-bar-row ${state.selected === act.id ? "selected" : ""}" style="top:${idx * ROW_H}px;height:${ROW_H}px"></div>`;
        barHtml += barMarkup(act, idx);
      }
      lrows.innerHTML = leftHtml;
      barsLayer.innerHTML = barHtml;
      linksSvg.innerHTML = `<defs>
        <marker id="gantt-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L6,3 L0,6 z" fill="#8fa2b3"/></marker>
        <marker id="gantt-arrow-driving" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto" markerUnits="strokeWidth"><path d="M0,0 L6,3 L0,6 z" fill="#c53d3d"/></marker>
      </defs>${linkPaths(start, end)}`;
    }

    function showSide(act) {
      if (!side) return;
      const relsFor = (data.relationships || []).filter(
        (rel) => rel.predecessor_id === act.id || rel.successor_id === act.id
      );
      const preds = relsFor.filter((rel) => rel.successor_id === act.id);
      const succs = relsFor.filter((rel) => rel.predecessor_id === act.id);
      const base = baselineMap.get(act.id);
      side.innerHTML = `<div class="gantt-side-head">
          <div>
            <div class="mono small">${esc(act.code)}</div>
            <strong>${esc(act.name)}</strong>
          </div>
          <button type="button" class="icon-btn" data-side-close aria-label="Close panel">${icon("close")}</button>
        </div>
        <div class="gantt-side-body">
          <div class="row wrap" style="gap:6px">${pbadge(act.status)}${act.is_critical ? `<span class="badge badge-critical">Critical</span>` : ""}${act.activity_type === "milestone" ? `<span class="badge badge-purple no-dot">Milestone</span>` : ""}</div>
          <dl class="detail-list">
            <div class="detail-row"><dt>Duration</dt><dd>${esc(number(act.duration_days))} working days</dd></div>
            <div class="detail-row"><dt>Early start</dt><dd>${esc(mediumDate(act.early_start))}</dd></div>
            <div class="detail-row"><dt>Early finish</dt><dd>${esc(mediumDate(act.early_finish))}</dd></div>
            <div class="detail-row"><dt>Late start</dt><dd>${esc(mediumDate(act.late_start))}</dd></div>
            <div class="detail-row"><dt>Late finish</dt><dd>${esc(mediumDate(act.late_finish))}</dd></div>
            <div class="detail-row"><dt>Total float</dt><dd>${floatCell(act.total_float)}</dd></div>
            <div class="detail-row"><dt>Free float</dt><dd>${floatCell(act.free_float)}</dd></div>
            <div class="detail-row"><dt>Progress</dt><dd>${esc(pct(act.percent_complete, 1))}</dd></div>
            <div class="detail-row"><dt>Budget</dt><dd>${esc(money(act.budgeted_cost, currency, true))}</dd></div>
            <div class="detail-row"><dt>Calendar</dt><dd>${esc(act.calendar_name || "Project default")}</dd></div>
            <div class="detail-row"><dt>WBS</dt><dd>${esc(act.wbs_code ? `${act.wbs_code} — ${act.wbs_name}` : "Unassigned")}</dd></div>
            ${base ? `<div class="detail-row"><dt>Baseline</dt><dd>${esc(shortDate(base.start_date))} → ${esc(shortDate(base.finish_date))}</dd></div>` : ""}
          </dl>
          ${
            (act.code_values || []).length
              ? `<div class="pl-code-tags">${act.code_values
                  .map((cv) => `<span class="pl-code-tag" style="--tag:${esc(cv.color || "#2c6bed")}">${esc(cv.value)}</span>`)
                  .join("")}</div>`
              : ""
          }
          <div class="gantt-side-list">
            <div class="gantt-side-list-head">Predecessors <span>${preds.length}</span></div>
            ${
              preds.length
                ? preds
                    .map(
                      (rel) =>
                        `<div class="gantt-side-link"><span class="mono">${esc(rel.predecessor_code)}</span><span>${esc(rel.rel_type)}${Number(rel.lag_days) ? ` ${Number(rel.lag_days) > 0 ? "+" : ""}${esc(rel.lag_days)}d` : ""}</span></div>`
                    )
                    .join("")
                : `<div class="small muted">Open start</div>`
            }
          </div>
          <div class="gantt-side-list">
            <div class="gantt-side-list-head">Successors <span>${succs.length}</span></div>
            ${
              succs.length
                ? succs
                    .map(
                      (rel) =>
                        `<div class="gantt-side-link"><span class="mono">${esc(rel.successor_code)}</span><span>${esc(rel.rel_type)}${Number(rel.lag_days) ? ` ${Number(rel.lag_days) > 0 ? "+" : ""}${esc(rel.lag_days)}d` : ""}</span></div>`
                    )
                    .join("")
                : `<div class="small muted">Open end</div>`
            }
          </div>
        </div>
        <div class="gantt-side-actions">
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-primary" data-side-edit>${icon("edit")} Edit</button>` : ""}
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-secondary" data-side-pred>${icon("link")} Predecessor</button>` : ""}
          ${canPlanWrite() ? `<button type="button" class="btn btn-sm btn-secondary" data-side-succ>${icon("link")} Successor</button>` : ""}
        </div>`;
      side.classList.remove("hidden");
      side.querySelector("[data-side-close]")?.addEventListener("click", () => {
        state.selected = null;
        side.classList.add("hidden");
        renderVisible(true);
      });
      side.querySelector("[data-side-edit]")?.addEventListener("click", () =>
        openActivityModal(ctx, act, { onDone: refresh })
      );
      side.querySelector("[data-side-pred]")?.addEventListener("click", () =>
        openRelationshipModal(ctx, null, { successorId: act.id, onDone: refresh })
      );
      side.querySelector("[data-side-succ]")?.addEventListener("click", () =>
        openRelationshipModal(ctx, null, { predecessorId: act.id, onDone: refresh })
      );
    }

    function select(actId) {
      state.selected = actId;
      const act = byId.get(actId);
      if (!act) return;
      showSide(act);
      renderVisible(true);
    }

    /* ------------------------------------------------------------------ */
    /* Drag, resize and link drawing                                      */
    /* ------------------------------------------------------------------ */
    function startMoveDrag(event, act, bar) {
      if (!canPlanWrite()) {
        select(act.id);
        return;
      }
      if (act.status === "completed") {
        select(act.id);
        toast("Completed activities are driven by progress updates, not schedule drags.", "error");
        return;
      }
      if (!act.early_start) return;
      event.preventDefault();
      const startClientX = event.clientX;
      const originalStart = act.early_start;
      let days = 0;
      let moved = false;
      const move = (evt) => {
        const dx = evt.clientX - startClientX;
        if (Math.abs(dx) > 3) moved = true;
        days = Math.round(dx / px);
        bar.style.transform = `translateX(${days * px}px)`;
        if (moved && hint) {
          hint.hidden = false;
          hint.textContent = `Start ${mediumDate(addDaysISO(originalStart, days))} · ${days >= 0 ? "+" : ""}${days} day${Math.abs(days) === 1 ? "" : "s"}`;
        }
      };
      const finish = async () => {
        cleanup();
        bar.style.transform = "";
        if (hint) hint.hidden = true;
        if (!moved) {
          select(act.id);
          return;
        }
        if (!days) return;
        const newStart = addDaysISO(originalStart, days);
        try {
          await planApi.updateActivity(act.id, { constraint_type: "SNET", constraint_date: newStart });
          toast(`Start moved to ${mediumDate(newStart)} · schedule recalculated`);
          await refresh();
        } catch (error) {
          toastError(error);
        }
      };
      const cleanup = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", finish);
        window.removeEventListener("pointercancel", finish);
        bar.classList.remove("dragging");
        document.body.classList.remove("gantt-dragging");
        dragCleanup = null;
      };
      dragCleanup = cleanup;
      bar.classList.add("dragging");
      document.body.classList.add("gantt-dragging");
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", finish);
      window.addEventListener("pointercancel", finish);
    }

    function startResizeDrag(event, act, bar) {
      event.preventDefault();
      const startClientX = event.clientX;
      const originalFinish = act.early_finish || act.early_start;
      const originalStart = act.early_start;
      const cal = calendarFor(act);
      let days = 0;
      let moved = false;
      let newDuration = act.duration_days;
      const move = (evt) => {
        const dx = evt.clientX - startClientX;
        if (Math.abs(dx) > 2) moved = true;
        days = Math.round(dx / px);
        let newFinish = addDaysISO(originalFinish, days);
        if (diffDays(originalStart, newFinish) < 0) newFinish = originalStart;
        newDuration = Math.max(1, workingDaysInclusive(originalStart, newFinish, cal));
        bar.style.width = `${Math.max(px, (diffDays(originalStart, newFinish) + 1) * px)}px`;
        if (hint) {
          hint.hidden = false;
          hint.textContent = `Duration ${newDuration} working day${newDuration === 1 ? "" : "s"} · finish ${mediumDate(newFinish)}`;
        }
      };
      const finish = async () => {
        cleanup();
        if (hint) hint.hidden = true;
        if (!moved) {
          select(act.id);
          return;
        }
        if (newDuration === act.duration_days) {
          renderVisible(true);
          return;
        }
        try {
          await planApi.updateActivity(act.id, { duration_days: newDuration });
          toast(`Duration changed to ${newDuration} working day${newDuration === 1 ? "" : "s"} · schedule recalculated`);
          await refresh();
        } catch (error) {
          renderVisible(true);
          toastError(error);
        }
      };
      const cleanup = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", finish);
        window.removeEventListener("pointercancel", finish);
        bar.classList.remove("resizing");
        document.body.classList.remove("gantt-dragging");
        dragCleanup = null;
      };
      dragCleanup = cleanup;
      bar.classList.add("resizing");
      document.body.classList.add("gantt-dragging");
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", finish);
      window.addEventListener("pointercancel", finish);
    }

    function startLinkDrag(event, act, bar) {
      event.preventDefault();
      const stageRect = stage.getBoundingClientRect();
      const barRect = bar.getBoundingClientRect();
      const from = {
        x: barRect.right - stageRect.left - 2,
        y: barRect.top + barRect.height / 2 - stageRect.top,
      };
      let target = null;
      let targetBar = null;
      dragline.hidden = false;
      dragline.setAttribute("width", String(stage.clientWidth));
      dragline.setAttribute("height", String(stage.clientHeight));
      const draw = (to) => {
        dragline.innerHTML = `<path d="M ${from.x} ${from.y} C ${from.x + 40} ${from.y} ${to.x - 40} ${to.y} ${to.x} ${to.y}" />`;
      };
      const move = (evt) => {
        const to = { x: evt.clientX - stageRect.left, y: evt.clientY - stageRect.top };
        draw(to);
        const hit = document.elementFromPoint(evt.clientX, evt.clientY)?.closest?.("[data-bar-act]");
        const hitId = hit?.dataset.barAct;
        if (targetBar && targetBar !== hit) targetBar.classList.remove("link-target");
        targetBar = hitId && hitId !== act.id ? hit : null;
        target = targetBar ? hitId : null;
        if (targetBar) targetBar.classList.add("link-target");
      };
      const finish = async () => {
        cleanup();
        if (!target) return;
        try {
          await planApi.createRelationship(ctx.pid, {
            predecessor_id: act.id,
            successor_id: target,
            rel_type: "FS",
            lag_days: 0,
          });
          const succ = byId.get(target);
          toast(`Linked ${act.code} → ${succ?.code || "successor"} and recalculated`);
          await refresh();
        } catch (error) {
          toastError(error);
        }
      };
      const cleanup = () => {
        window.removeEventListener("pointermove", move);
        window.removeEventListener("pointerup", finish);
        window.removeEventListener("pointercancel", finish);
        if (targetBar) targetBar.classList.remove("link-target");
        dragline.hidden = true;
        dragline.innerHTML = "";
        dragCleanup = null;
      };
      dragCleanup = cleanup;
      draw({ x: from.x + 40, y: from.y });
      window.addEventListener("pointermove", move);
      window.addEventListener("pointerup", finish);
      window.addEventListener("pointercancel", finish);
    }

    /* ------------------------------------------------------------------ */
    /* Events                                                             */
    /* ------------------------------------------------------------------ */
    function bindHead() {
      container.querySelector("[data-gantt-add]")?.addEventListener("click", () =>
        openActivityModal(ctx, null, { onDone: refresh })
      );
      container.querySelector("[data-gantt-refresh]")?.addEventListener("click", () => refresh());
    }

    function bindToolbar() {
      container.querySelectorAll("[data-gantt-zoom]").forEach((button) =>
        button.addEventListener("click", () => {
          state.zoom = button.dataset.ganttZoom;
          state.scrollLeft = scrollEl?.scrollLeft || 0;
          build();
          requestAnimationFrame(() => {
            const nextScroll = container.querySelector("[data-gantt-scroll]");
            if (nextScroll) nextScroll.scrollLeft = state.scrollLeft;
            const dataScroll = container.querySelector("[data-gantt-scroll]");
            if (dataScroll && settings.data_date) {
              const px2 = ZOOMS[state.zoom].px;
              const targetX = diffDays(range.start, settings.data_date) * px2;
              dataScroll.scrollLeft = Math.max(0, targetX - 160);
            }
          });
        })
      );
      container.querySelectorAll("[data-gantt-toggle]").forEach((box) =>
        box.addEventListener("change", () => {
          state[box.dataset.ganttToggle] = box.checked;
          state.scrollLeft = scrollEl?.scrollLeft || 0;
          build();
          requestAnimationFrame(() => {
            const nextScroll = container.querySelector("[data-gantt-scroll]");
            if (nextScroll) nextScroll.scrollLeft = state.scrollLeft;
          });
        })
      );
      container.querySelector("[data-gantt-search]")?.addEventListener("input", (event) => {
        clearTimeout(searchTimer);
        searchTimer = setTimeout(() => {
          state.search = event.target.value;
          state.scrollLeft = scrollEl?.scrollLeft || 0;
          build();
          requestAnimationFrame(() => {
            const nextScroll = container.querySelector("[data-gantt-scroll]");
            if (nextScroll) nextScroll.scrollLeft = state.scrollLeft;
            const input = container.querySelector("[data-gantt-search]");
            if (input) {
              input.focus();
              input.setSelectionRange(input.value.length, input.value.length);
            }
          });
        }, 260);
      });
      container.querySelector("[data-gantt-wbs]")?.addEventListener("change", (event) => {
        state.wbs = event.target.value;
        state.scrollLeft = scrollEl?.scrollLeft || 0;
        build();
      });
      container.querySelector("[data-gantt-today]")?.addEventListener("click", () => {
        const scroll = container.querySelector("[data-gantt-scroll]");
        if (!scroll || !settings.data_date) return;
        const targetX = xOf(settings.data_date);
        scroll.scrollTo({ left: Math.max(0, targetX - 160), behavior: "smooth" });
      });
    }

    bindHead();
    bindToolbar();

    on(scrollEl, "scroll", () => {
      state.scrollLeft = scrollEl.scrollLeft;
      if (!raf) {
        raf = requestAnimationFrame(() => {
          raf = 0;
          renderVisible();
        });
      }
    }, { passive: true });
    const resizeObserver = new ResizeObserver(() => renderVisible());
    resizeObserver.observe(scrollEl);
    teardownFns.push(() => resizeObserver.disconnect());

    on(lrows, "click", (event) => {
      const row = event.target.closest("[data-row-act]");
      if (row) select(row.dataset.rowAct);
    });
    on(lrows, "dblclick", (event) => {
      const row = event.target.closest("[data-row-act]");
      const act = row ? byId.get(row.dataset.rowAct) : null;
      if (act) openActivityModal(ctx, act, { onDone: refresh });
    });
    on(barsLayer, "pointerdown", (event) => {
      const bar = event.target.closest("[data-bar-act]");
      if (!bar) return;
      const act = byId.get(bar.dataset.barAct);
      if (!act) return;
      if (event.target.closest("[data-connect]")) {
        if (canPlanWrite()) startLinkDrag(event, act, bar);
        return;
      }
      if (event.target.closest("[data-resize]")) {
        if (canPlanWrite() && act.activity_type !== "milestone" && act.status !== "completed") {
          startResizeDrag(event, act, bar);
        }
        return;
      }
      startMoveDrag(event, act, bar);
    });
    on(barsLayer, "dblclick", (event) => {
      const bar = event.target.closest("[data-bar-act]");
      const act = bar ? byId.get(bar.dataset.barAct) : null;
      if (act) openActivityModal(ctx, act, { onDone: refresh });
    });

    if (state.selected && byId.has(state.selected)) {
      showSide(byId.get(state.selected));
    } else {
      state.selected = null;
      side.classList.add("hidden");
    }

    requestAnimationFrame(() => {
      if (!scrollEl) return;
      scrollEl.scrollLeft = state.scrollLeft || 0;
      renderVisible(true);
    });
    renderVisible(true);
  }

  build();

  return () => {
    disposed = true;
    clearTimeout(searchTimer);
    teardown();
  };
}
