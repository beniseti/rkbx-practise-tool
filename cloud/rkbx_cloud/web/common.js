"use strict";
const LANG = document.documentElement.lang === "en" ? "en" : "es";
const LOCALE = LANG === "en" ? "en-GB" : "es-ES";
const $ = (id) => document.getElementById(id);
const esc = (t) => String(t ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));

async function api(method, path, body) {
  const opt = {method, headers: {"X-Requested-With": "rkbx", "X-Lang": LANG}, credentials: "same-origin"};
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(path, opt);
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (!r.ok) { const e = new Error((data && data.error) || `Error ${r.status}`); e.status = r.status; e.data = data; throw e; }
  return data;
}

function say(el, text, kind) { el.textContent = text || ""; el.className = "msg" + (kind ? " " + kind : ""); }

function fmtDur(s) {
  if (!s && s !== 0) return "–";
  s = Math.round(s);
  const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60;
  return h ? `${h} h ${String(m).padStart(2, "0")} min` : `${m} min`;
}
function fmtDate(iso) {
  if (!iso) return "–";
  const d = new Date(iso);
  return isNaN(d) ? String(iso).slice(0, 16).replace("T", " ") : d.toLocaleString(LOCALE, {dateStyle: "medium", timeStyle: "short"});
}
function fmtEur(v) { return v ? v.toLocaleString(LOCALE, {style: "currency", currency: "EUR"}) : "0 €"; }
function fmtBytes(b) { return b > 1e9 ? (b / 1e9).toFixed(2) + " GB" : (b / 1e6).toFixed(0) + " MB"; }
