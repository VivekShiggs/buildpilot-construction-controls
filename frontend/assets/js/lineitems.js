import { esc, money } from "./format.js";
import { icon } from "./icons.js";

export function lineItemRow(item = {}, priceLabel = "Rate") {
  return `<div class="line-item" data-line-row>
    <input class="input" name="line_description" placeholder="Description" value="${esc(item.description || "")}" aria-label="Description" required />
    <input class="input" name="line_quantity" type="number" min="0.001" step="0.001" value="${esc(item.quantity ?? 1)}" aria-label="Quantity" required />
    <input class="input" name="line_unit" value="${esc(item.unit || "item")}" aria-label="Unit" />
    <input class="input" name="line_price" type="number" min="0" step="0.01" value="${esc(item.price ?? 0)}" aria-label="${esc(priceLabel)}" />
    <button type="button" class="remove-line" data-remove-line aria-label="Remove line">${icon("trash")}</button>
  </div>`;
}

export function lineItemsMarkup(items, priceLabel = "Rate", currency = "USD") {
  const rows = (items && items.length ? items : [{}]).map((item) => lineItemRow(item, priceLabel)).join("");
  return `<div class="line-items" data-line-items>
    <div class="line-item header">
      <span>Description</span><span>Qty</span><span>Unit</span><span>${esc(priceLabel)}</span><span></span>
    </div>
    ${rows}
  </div>
  <div class="row" style="margin-top:8px">
    <button type="button" class="btn btn-sm btn-secondary" data-add-line>${icon("plus")} Add line</button>
    <div class="line-item-total" style="margin-left:auto;border:0;padding:0;margin-top:0"><span>Total</span><strong data-line-total>${esc(money(0, currency))}</strong></div>
  </div>`;
}

function recalc(container, currency = "USD") {
  const rows = [...container.querySelectorAll("[data-line-row]")];
  const total = rows.reduce((sum, row) => {
    const qty = Number(row.querySelector('[name="line_quantity"]')?.value || 0);
    const price = Number(row.querySelector('[name="line_price"]')?.value || 0);
    return sum + qty * price;
  }, 0);
  const target = container.querySelector("[data-line-total]");
  if (target) {
    target.textContent = total.toLocaleString("en-US", {
      style: "currency",
      currency,
      minimumFractionDigits: 2,
      maximumFractionDigits: 2,
    });
  }
}

export function bindLineItems(scope, priceLabel = "Rate", currency = "USD") {
  const container = scope.querySelector("[data-line-items]");
  if (!container) return;
  scope.querySelector("[data-add-line]")?.addEventListener("click", () => {
    container.insertAdjacentHTML("beforeend", lineItemRow({}, priceLabel));
    recalc(scope, currency);
  });
  container.addEventListener("click", (event) => {
    const button = event.target.closest("[data-remove-line]");
    if (!button) return;
    const rows = container.querySelectorAll("[data-line-row]");
    if (rows.length <= 1) return;
    button.closest("[data-line-row]").remove();
    recalc(scope, currency);
  });
  container.addEventListener("input", () => recalc(scope, currency));
  recalc(scope, currency);
}

export function readLineItems(form) {
  return [...form.querySelectorAll("[data-line-row]")]
    .map((row) => ({
      description: row.querySelector('[name="line_description"]')?.value.trim() || "",
      unit: row.querySelector('[name="line_unit"]')?.value.trim() || "item",
      quantity: Number(row.querySelector('[name="line_quantity"]')?.value || 0),
      price: Number(row.querySelector('[name="line_price"]')?.value || 0),
    }))
    .filter((row) => row.description && row.quantity > 0);
}
