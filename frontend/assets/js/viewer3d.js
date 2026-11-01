import { apiGet, apiPut } from "./api.js";
import { esc, number } from "./format.js";
import { icon } from "./icons.js";
import { confirmDialog, formModal, toast } from "./ui.js";

/* -------------------------------------------------------------------------- */
/* Lightweight interactive massing viewer                                     */
/* -------------------------------------------------------------------------- */
const DEFAULTS = {
  yaw: -0.62,
  pitch: 0.42,
  zoom: 1,
  maxZoom: 2.6,
  minZoom: 0.35,
};

function hexToRgb(hex) {
  const clean = String(hex || "#c8b89a").replace("#", "");
  const value = clean.length === 3
    ? clean.split("").map((char) => char + char).join("")
    : clean.padEnd(6, "0").slice(0, 6);
  const int = parseInt(value, 16);
  if (Number.isNaN(int)) return { r: 200, g: 184, b: 154 };
  return { r: (int >> 16) & 255, g: (int >> 8) & 255, b: int & 255 };
}

function shade(hex, factor) {
  const { r, g, b } = hexToRgb(hex);
  const adjust = (channel) => Math.max(0, Math.min(255, Math.round(channel * factor)));
  return `rgb(${adjust(r)}, ${adjust(g)}, ${adjust(b)})`;
}

function floorLabel(index) {
  return `L${index + 1}`;
}

export async function mountViewer(host, projectId, { editable = false, onSaved } = {}) {
  const payload = await apiGet(`/projects/${projectId}/model`);
  const state = {
    model: payload.model || { name: "Building", notes: "", floors: [] },
    isDefault: Boolean(payload.is_default),
    dirty: false,
    yaw: DEFAULTS.yaw,
    pitch: DEFAULTS.pitch,
    zoom: DEFAULTS.zoom,
    auto: false,
    frame: 0,
    dragging: false,
    lastX: 0,
    lastY: 0,
  };

  host.innerHTML = `<div class="viewer-layout">
    <div class="viewer-stage" data-viewer-stage>
      <canvas data-viewer-canvas aria-label="Interactive 3D building model"></canvas>
      <div class="viewer-overlay">
        <div class="viewer-badge">
          <strong>${esc(state.model.name || "Concept massing")}</strong>
          <span data-viewer-dirty>${state.isDefault ? " · generated concept" : " · saved model"}</span>
        </div>
        <div>
          <div class="viewer-controls">
            <button type="button" data-viewer-action="rotate" title="Toggle auto-rotate">${icon("rotate")} Orbit</button>
            <button type="button" data-viewer-action="zoomIn" title="Zoom in">${icon("zoomIn")}</button>
            <button type="button" data-viewer-action="zoomOut" title="Zoom out">${icon("zoomOut")}</button>
            <button type="button" data-viewer-action="reset" title="Reset view">${icon("refresh")}</button>
          </div>
          <div class="viewer-hint">Drag to orbit · scroll to zoom</div>
        </div>
      </div>
    </div>
    <aside class="viewer-panel" data-viewer-panel></aside>
  </div>`;

  const stage = host.querySelector("[data-viewer-stage]");
  const canvas = host.querySelector("[data-viewer-canvas]");
  const panel = host.querySelector("[data-viewer-panel]");
  const ctx = canvas.getContext("2d");
  const abort = new AbortController();
  const signal = abort.signal;
  let dpr = window.devicePixelRatio || 1;

  function liveFloors() {
    return (state.model.floors || []).map((floor, index) => ({
      ...floor,
      index,
      elevation: Number(floor.elevation || 0),
      width: Math.max(0.5, Number(floor.width || 1)),
      depth: Math.max(0.5, Number(floor.depth || 1)),
      height: Math.max(0.2, Number(floor.height || 1)),
      color: floor.color || "#c8b89a",
    }));
  }

  function metrics() {
    const floors = liveFloors();
    const totalHeight = floors.reduce(
      (max, floor) => Math.max(max, floor.elevation + floor.height),
      0
    );
    const footprintWidth = Math.max(1, ...floors.map((floor) => floor.width));
    const footprintDepth = Math.max(1, ...floors.map((floor) => floor.depth));
    const area = floors.reduce((sum, floor) => sum + floor.width * floor.depth, 0);
    return { floors, totalHeight, footprintWidth, footprintDepth, area };
  }

  function resize() {
    dpr = window.devicePixelRatio || 1;
    const width = Math.max(320, stage.clientWidth);
    const height = Math.max(360, stage.clientHeight);
    canvas.width = Math.round(width * dpr);
    canvas.height = Math.round(height * dpr);
    draw();
  }

  function projector(width, height) {
    const info = metrics();
    const maxDim = Math.max(info.footprintWidth, info.footprintDepth, info.totalHeight, 8);
    const centerY = info.totalHeight / 2;
    const distance = maxDim * 4.2;
    const scale = (Math.min(width, height) / (maxDim * 1.55)) * state.zoom;
    const cosYaw = Math.cos(state.yaw);
    const sinYaw = Math.sin(state.yaw);
    const cosPitch = Math.cos(state.pitch);
    const sinPitch = Math.sin(state.pitch);

    return (x, y, z) => {
      const py = y - centerY;
      const rx = x * cosYaw - z * sinYaw;
      const rz = x * sinYaw + z * cosYaw;
      const ry = py * cosPitch - rz * sinPitch;
      const depth = py * sinPitch + rz * cosPitch;
      const perspective = 1 / (1 + depth / distance);
      return {
        x: width / 2 + rx * scale * perspective,
        y: height / 2 - ry * scale * perspective,
        depth,
      };
    };
  }

  function drawGround(project, width, height, info, maxDim) {
    const extent = maxDim * 1.5;
    const step = extent / 7;
    ctx.save();
    ctx.lineWidth = 1;
    ctx.strokeStyle = "rgba(126, 170, 202, 0.16)";
    for (let i = -7; i <= 7; i += 1) {
      const offset = i * step;
      const a = project(offset, 0, -extent);
      const b = project(offset, 0, extent);
      const c = project(-extent, 0, offset);
      const d = project(extent, 0, offset);
      ctx.beginPath();
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      ctx.stroke();
      ctx.beginPath();
      ctx.moveTo(c.x, c.y);
      ctx.lineTo(d.x, d.y);
      ctx.stroke();
    }

    // Soft footprint shadow.
    const hw = info.footprintWidth / 2;
    const hd = info.footprintDepth / 2;
    const corners = [
      project(-hw, 0, -hd),
      project(hw, 0, -hd),
      project(hw, 0, hd),
      project(-hw, 0, hd),
    ];
    ctx.beginPath();
    corners.forEach((point, index) => {
      if (index === 0) ctx.moveTo(point.x, point.y);
      else ctx.lineTo(point.x, point.y);
    });
    ctx.closePath();
    ctx.fillStyle = "rgba(0, 0, 0, 0.28)";
    ctx.fill();
    ctx.restore();
  }

  function draw() {
    const width = canvas.clientWidth || stage.clientWidth;
    const height = canvas.clientHeight || stage.clientHeight;
    if (!width || !height) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, width, height);

    const info = metrics();
    const maxDim = Math.max(info.footprintWidth, info.footprintDepth, info.totalHeight, 8);
    const project = projector(width, height);

    drawGround(project, width, height, info, maxDim);

    const faces = [];
    info.floors.forEach((floor) => {
      const hw = floor.width / 2;
      const hd = floor.depth / 2;
      const y0 = floor.elevation;
      const y1 = floor.elevation + floor.height;
      const vertices = [
        [-hw, y0, -hd],
        [hw, y0, -hd],
        [hw, y0, hd],
        [-hw, y0, hd],
        [-hw, y1, -hd],
        [hw, y1, -hd],
        [hw, y1, hd],
        [-hw, y1, hd],
      ].map(([x, y, z]) => project(x, y, z));

      const definitions = [
        { indices: [4, 5, 6, 7], factor: 1.14 },
        { indices: [0, 1, 5, 4], factor: 0.82 },
        { indices: [1, 2, 6, 5], factor: 0.63 },
        { indices: [2, 3, 7, 6], factor: 0.52 },
        { indices: [3, 0, 4, 7], factor: 0.72 },
      ];

      definitions.forEach((definition) => {
        const points = definition.indices.map((index) => vertices[index]);
        const depth = points.reduce((sum, point) => sum + point.depth, 0) / points.length;
        faces.push({
          points,
          depth,
          fill: shade(floor.color, definition.factor),
          floorIndex: floor.index,
        });
      });
    });

    faces.sort((a, b) => b.depth - a.depth);
    faces.forEach((face) => {
      ctx.beginPath();
      face.points.forEach((point, index) => {
        if (index === 0) ctx.moveTo(point.x, point.y);
        else ctx.lineTo(point.x, point.y);
      });
      ctx.closePath();
      ctx.fillStyle = face.fill;
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = "rgba(8, 23, 37, 0.55)";
      ctx.stroke();
    });

    // Vertical height ticks for a sense of scale.
    const rulerX = -info.footprintWidth / 2 - maxDim * 0.12;
    const rulerZ = -info.footprintDepth / 2;
    if (info.totalHeight > 0) {
      const base = project(rulerX, 0, rulerZ);
      const top = project(rulerX, info.totalHeight, rulerZ);
      ctx.save();
      ctx.strokeStyle = "rgba(245, 165, 36, 0.5)";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(base.x, base.y);
      ctx.lineTo(top.x, top.y);
      ctx.stroke();
      ctx.setLineDash([]);
      ctx.fillStyle = "rgba(255, 255, 255, 0.62)";
      ctx.font = "10px ui-sans-serif, system-ui, sans-serif";
      ctx.fillText(`${info.totalHeight.toFixed(1)} m`, top.x + 6, top.y + 3);
      ctx.restore();
    }
  }

  function renderPanel() {
    const info = metrics();
    const cur = state.model;
    const floorRows = info.floors
      .map(
        (floor) => `<div class="floor-row">
          <span class="floor-swatch" style="background:${esc(floor.color)}"></span>
          <span class="grow">
            <span class="strong">${esc(floor.name || floorLabel(floor.index))}</span>
            <span class="muted small"> · ${number(floor.width, 1)} × ${number(floor.depth, 1)} m</span>
          </span>
          <span class="dim">+${number(floor.elevation, 1)} m</span>
          ${
            editable
              ? `<button class="btn btn-sm btn-ghost" data-floor-edit="${floor.index}" aria-label="Edit ${esc(floor.name)}">${icon("edit")}</button>
                 <button class="btn btn-sm btn-ghost" data-floor-remove="${floor.index}" aria-label="Remove ${esc(floor.name)}">${icon("trash")}</button>`
              : ""
          }
        </div>`
      )
      .join("");

    panel.innerHTML = `
      <section class="card">
        <div class="card-head">
          <div><h2>Massing summary</h2><div class="sub">Concept geometry, not a BIM model</div></div>
          <div class="actions"><span class="badge badge-${state.isDefault ? "planning" : "approved"}">${state.isDefault ? "Generated" : "Saved"}</span></div>
        </div>
        <div class="card-body">
          <div class="viewer-stat-grid">
            <div class="viewer-stat"><div class="label">Floors</div><div class="value">${info.floors.length}</div></div>
            <div class="viewer-stat"><div class="label">Height</div><div class="value">${number(info.totalHeight, 1)} m</div></div>
            <div class="viewer-stat"><div class="label">Footprint</div><div class="value">${number(info.footprintWidth, 1)} × ${number(info.footprintDepth, 1)}</div></div>
            <div class="viewer-stat"><div class="label">Gross area</div><div class="value">${number(info.area, 0)} m²</div></div>
          </div>
          ${
            cur.notes
              ? `<div class="info-banner" style="margin-top:14px;margin-bottom:0">${icon("info")}<span>${esc(cur.notes)}</span></div>`
              : ""
          }
        </div>
      </section>

      <section class="card">
        <div class="card-head">
          <div><h2>Floors</h2><div class="sub">${editable ? "Edit the massing to match the design" : "Read-only model"}</div></div>
          ${editable ? `<div class="actions"><button class="btn btn-sm btn-secondary" data-viewer-action="add-floor">${icon("plus")} Add</button></div>` : ""}
        </div>
        <div class="card-body">
          ${floorRows ? `<div class="floor-list">${floorRows}</div>` : `<div class="empty small">No floors modelled yet.</div>`}
        </div>
      </section>

      ${
        editable
          ? `<section class="card">
              <div class="card-body" style="display:grid;gap:9px">
                <button class="btn btn-primary" data-viewer-action="save">${icon("check")} Save model</button>
                <button class="btn btn-secondary" data-viewer-action="edit-notes">${icon("edit")} Model settings</button>
                <div class="small muted" style="text-align:center" data-viewer-state>
                  ${state.dirty ? "Unsaved changes" : "All changes saved"}
                </div>
              </div>
            </section>`
          : `<section class="card"><div class="card-body"><div class="small muted">Your role can review the model but not edit it. Ask a project manager for model edit access.</div></div></section>`
      }`;
  }

  function markDirty() {
    state.dirty = true;
    state.isDefault = false;
    const target = host.querySelector("[data-viewer-dirty]");
    if (target) target.textContent = " · unsaved changes";
    const stateLabel = host.querySelector("[data-viewer-state]");
    if (stateLabel) stateLabel.textContent = "Unsaved changes";
    renderPanel();
    draw();
  }

  function addFloor() {
    const info = metrics();
    const top = info.floors.reduce(
      (max, floor) => Math.max(max, floor.elevation + floor.height),
      0
    );
    const last = info.floors[info.floors.length - 1];
    formModal({
      title: "Add floor",
      subtitle: "Floors stack from the elevation you set.",
      fields: [
        { name: "name", label: "Floor name", required: true, default: `Level ${info.floors.length}` },
        { name: "elevation", label: "Elevation (m)", type: "number", step: "0.1", default: Number(top.toFixed(2)) },
        { name: "width", label: "Width (m)", type: "number", min: 0.5, step: "0.1", default: last?.width || 20 },
        { name: "depth", label: "Depth (m)", type: "number", min: 0.5, step: "0.1", default: last?.depth || 14 },
        { name: "height", label: "Floor height (m)", type: "number", min: 0.5, step: "0.1", default: last?.height || 3.2 },
        { name: "color", label: "Colour", type: "color", default: "#c8b89a" },
      ],
      submitLabel: "Add floor",
      onSubmit: async (values) => {
        state.model.floors = [
          ...(state.model.floors || []),
          {
            name: values.name,
            elevation: Number(values.elevation || 0),
            width: Number(values.width || 20),
            depth: Number(values.depth || 14),
            height: Number(values.height || 3.2),
            color: values.color || "#c8b89a",
          },
        ];
        markDirty();
      },
    });
  }

  function editFloor(index) {
    const floor = liveFloors().find((row) => row.index === index);
    if (!floor) return;
    formModal({
      title: "Edit floor",
      subtitle: floor.name,
      fields: [
        { name: "name", label: "Floor name", required: true },
        { name: "elevation", label: "Elevation (m)", type: "number", step: "0.1" },
        { name: "width", label: "Width (m)", type: "number", min: 0.5, step: "0.1" },
        { name: "depth", label: "Depth (m)", type: "number", min: 0.5, step: "0.1" },
        { name: "height", label: "Floor height (m)", type: "number", min: 0.5, step: "0.1" },
        { name: "color", label: "Colour", type: "color" },
      ],
      values: {
        name: floor.name,
        elevation: floor.elevation,
        width: floor.width,
        depth: floor.depth,
        height: floor.height,
        color: /^#[0-9a-f]{6}$/i.test(floor.color) ? floor.color : "#c8b89a",
      },
      submitLabel: "Save floor",
      onSubmit: async (values) => {
        state.model.floors[index] = {
          name: values.name,
          elevation: Number(values.elevation || 0),
          width: Number(values.width || 20),
          depth: Number(values.depth || 14),
          height: Number(values.height || 3.2),
          color: values.color || "#c8b89a",
        };
        markDirty();
      },
    });
  }

  async function removeFloor(index) {
    const confirmed = await confirmDialog({
      title: "Remove this floor?",
      message: "The floor will be removed from the massing model. Save the model to keep the change.",
      confirmLabel: "Remove floor",
      danger: true,
    });
    if (!confirmed) return;
    state.model.floors.splice(index, 1);
    markDirty();
  }

  function editSettings() {
    formModal({
      title: "Model settings",
      fields: [
        { name: "name", label: "Model name", required: true, span: 2 },
        { name: "notes", label: "Notes", type: "textarea", span: 2, rows: 3 },
      ],
      values: { name: state.model.name || "Building", notes: state.model.notes || "" },
      submitLabel: "Update model",
      onSubmit: async (values) => {
        state.model.name = values.name;
        state.model.notes = values.notes || "";
        markDirty();
      },
    });
  }

  async function saveModel() {
    const floors = liveFloors().map((floor) => ({
      name: floor.name || floorLabel(floor.index),
      elevation: floor.elevation,
      width: floor.width,
      depth: floor.depth,
      height: floor.height,
      color: /^#[0-9a-f]{6}$/i.test(floor.color) ? floor.color : "#c8b89a",
    }));
    if (!floors.length) {
      toast("Add at least one floor before saving", "error");
      return;
    }
    const result = await apiPut(`/projects/${projectId}/model`, {
      name: state.model.name || "Building",
      notes: state.model.notes || "",
      floors,
    });
    state.model = result.model;
    state.isDefault = false;
    state.dirty = false;
    toast("3D massing model saved");
    renderPanel();
    draw();
    onSaved?.(result.model);
  }

  function setZoom(next) {
    state.zoom = Math.max(DEFAULTS.minZoom, Math.min(DEFAULTS.maxZoom, next));
    draw();
  }

  function tick() {
    if (!state.auto) return;
    state.yaw += 0.005;
    draw();
    state.frame = requestAnimationFrame(tick);
  }

  function toggleAuto() {
    state.auto = !state.auto;
    if (state.auto) {
      state.frame = requestAnimationFrame(tick);
    } else {
      cancelAnimationFrame(state.frame);
    }
  }

  function resetView() {
    state.yaw = DEFAULTS.yaw;
    state.pitch = DEFAULTS.pitch;
    state.zoom = DEFAULTS.zoom;
    state.auto = false;
    cancelAnimationFrame(state.frame);
    draw();
  }

  host.addEventListener(
    "click",
    (event) => {
      const actionButton = event.target.closest("[data-viewer-action]");
      if (actionButton) {
        const action = actionButton.dataset.viewerAction;
        if (action === "rotate") toggleAuto();
        if (action === "zoomIn") setZoom(state.zoom * 1.18);
        if (action === "zoomOut") setZoom(state.zoom / 1.18);
        if (action === "reset") resetView();
        if (action === "add-floor") addFloor();
        if (action === "edit-notes") editSettings();
        if (action === "save") {
          saveModel().catch((error) => toast(error.message, "error"));
        }
        return;
      }
      const editButton = event.target.closest("[data-floor-edit]");
      if (editButton) {
        editFloor(Number(editButton.dataset.floorEdit));
        return;
      }
      const removeButton = event.target.closest("[data-floor-remove]");
      if (removeButton) {
        removeFloor(Number(removeButton.dataset.floorRemove)).catch((error) =>
          toast(error.message, "error")
        );
      }
    },
    { signal }
  );

  canvas.addEventListener(
    "pointerdown",
    (event) => {
      state.dragging = true;
      state.lastX = event.clientX;
      state.lastY = event.clientY;
      canvas.setPointerCapture?.(event.pointerId);
    },
    { signal }
  );
  canvas.addEventListener(
    "pointermove",
    (event) => {
      if (!state.dragging) return;
      const dx = event.clientX - state.lastX;
      const dy = event.clientY - state.lastY;
      state.lastX = event.clientX;
      state.lastY = event.clientY;
      state.yaw += dx * 0.008;
      state.pitch = Math.max(-0.15, Math.min(1.15, state.pitch + dy * 0.006));
      draw();
    },
    { signal }
  );
  const stopDrag = () => {
    state.dragging = false;
  };
  canvas.addEventListener("pointerup", stopDrag, { signal });
  canvas.addEventListener("pointercancel", stopDrag, { signal });
  canvas.addEventListener("pointerleave", stopDrag, { signal });
  canvas.addEventListener(
    "wheel",
    (event) => {
      event.preventDefault();
      setZoom(state.zoom * (event.deltaY < 0 ? 1.08 : 0.93));
    },
    { passive: false, signal }
  );

  const observer = new ResizeObserver(() => resize());
  observer.observe(stage);

  renderPanel();
  requestAnimationFrame(() => {
    resize();
    draw();
  });

  return {
    destroy() {
      cancelAnimationFrame(state.frame);
      observer.disconnect();
      abort.abort();
    },
    get model() {
      return state.model;
    },
  };
}
