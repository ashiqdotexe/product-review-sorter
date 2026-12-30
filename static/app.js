(() => {
  const { aspects, threshold, low } = window.CONFIG;
  const $ = (id) => document.getElementById(id);
  const COLORS = { positive: "var(--pos)", neutral: "var(--neu)", negative: "var(--neg)" };
  let data = null;

  // ---- tabs ----
  let mode = "paste";
  document.querySelectorAll(".tab").forEach((t) =>
    t.addEventListener("click", () => {
      mode = t.dataset.tab;
      document.querySelectorAll(".tab").forEach((x) => x.classList.toggle("active", x === t));
      $("pane-paste").classList.toggle("hidden", mode !== "paste");
      $("pane-csv").classList.toggle("hidden", mode !== "csv");
    })
  );

  // ---- paste box ----
  function countReviews(text) {
    text = text.replace(/\r\n?/g, "\n").trim();
    if (!text) return 0;
    return (/\n\s*\n/.test(text) ? text.split(/\n\s*\n/) : text.split("\n")).filter((s) => s.trim()).length;
  }
  $("text").addEventListener("input", () => {
    const n = countReviews($("text").value);
    $("count").textContent = `${n} review${n === 1 ? "" : "s"}`;
  });
  $("clear-btn").addEventListener("click", () => {
    $("text").value = "";
    $("text").dispatchEvent(new Event("input"));
  });
  $("sample-btn").addEventListener("click", async () => {
    try {
      const r = await (await fetch("/api/sample")).json();
      $("text").value = r.reviews.join("\n");
      $("text").dispatchEvent(new Event("input"));
    } catch {
      showError("Could not load the sample reviews.");
    }
  });

  // ---- file picker / drop ----
  const setFileLabel = () => {
    const f = $("file").files[0];
    $("file-label").innerHTML = f
      ? `<b>${escapeHtml(f.name)}</b><br><small>${(f.size / 1024).toFixed(1)} KB</small>`
      : 'Choose a CSV file or drop it here<br><small>needs a "review" column</small>';
  };
  $("file").addEventListener("change", setFileLabel);
  ["dragover", "dragenter"].forEach((e) => $("drop").addEventListener(e, (ev) => { ev.preventDefault(); $("drop").classList.add("over"); }));
  ["dragleave", "drop"].forEach((e) => $("drop").addEventListener(e, () => $("drop").classList.remove("over")));
  $("drop").addEventListener("drop", (ev) => {
    ev.preventDefault();
    if (ev.dataTransfer.files.length) { $("file").files = ev.dataTransfer.files; setFileLabel(); }
  });

  // ---- submit ----
  function showError(msg) {
    $("error").textContent = msg;
    $("error").classList.toggle("hidden", !msg);
  }

  $("form").addEventListener("submit", async (ev) => {
    ev.preventDefault();
    showError("");
    const fd = new FormData();
    fd.append("engine", $("engine").value);
    if (mode === "csv") {
      if (!$("file").files[0]) return showError("Choose a CSV file first.");
      fd.append("file", $("file").files[0]);
    } else {
      if (!$("text").value.trim()) return showError("Paste at least one review first.");
      fd.append("text", $("text").value);
    }
    $("go").disabled = true;
    $("go").textContent = "Analyzing…";
    try {
      const res = await fetch("/api/analyze", { method: "POST", body: fd });
      const json = await res.json().catch(() => ({ error: `Server error (${res.status}).` }));
      if (!res.ok) throw new Error(json.error || "Analysis failed.");
      data = json;
      render();
    } catch (e) {
      showError(e.message);
    } finally {
      $("go").disabled = false;
      $("go").textContent = "Analyze";
    }
  });

  // ---- render ----
  function escapeHtml(s) {
    return String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  function bars(el, obj, colorFor) {
    const max = Math.max(1, ...Object.values(obj));
    el.innerHTML = Object.entries(obj)
      .map(([k, v]) => `<div class="bar"><span>${escapeHtml(k[0].toUpperCase() + k.slice(1))}</span>
        <div class="track"><div class="fill" style="width:${(v / max) * 100}%;background:${colorFor(k)}"></div></div>
        <span class="n">${v}</span></div>`)
      .join("");
  }

  function render() {
    const s = data.summary;
    $("results").classList.remove("hidden");
    $("mock-warn").classList.toggle("hidden", data.engine !== "mock");
    $("err-warn").classList.toggle("hidden", !s.errors);
    $("err-warn").textContent = `${s.errors} review(s) failed in Jev and were marked low-confidence. Check the "Conf." column.`;
    $("s-total").textContent = s.total;
    $("s-neg").textContent = s.sentiment.negative;
    const top = Object.entries(s.complaints).sort((a, b) => b[1] - a[1])[0];
    $("s-top").textContent = top && top[1] > 0 ? top[0][0].toUpperCase() + top[0].slice(1) : "None";
    $("s-low").textContent = s.needs_review;
    bars($("chart-sent"), s.sentiment, (k) => COLORS[k]);
    bars($("chart-comp"), s.complaints, () => "var(--accent)");
    renderTable();
    $("results").scrollIntoView({ behavior: "smooth", block: "start" });
  }

  function renderTable() {
    const sents = [...document.querySelectorAll("#sent-filters input:checked")].map((i) => i.value);
    const topic = $("topic").value;
    const onlyLow = $("only-low").checked;
    const view = data.rows.filter(
      (r) =>
        sents.includes(r.sentiment) &&
        (topic === "all" || r[`complaint_${topic}`] >= threshold) &&
        (!onlyLow || r.needs_review)
    );
    $("rows").innerHTML = view.length
      ? view.map((r) => `<tr>
          <td>${r.id}</td>
          <td class="rev">${escapeHtml(r.review)}${r.error ? `<br><small class="low">${escapeHtml(r.error)}</small>` : ""}</td>
          <td><span class="tag ${r.sentiment}">${r.sentiment}</span></td>
          <td class="${r.needs_review ? "low" : ""}">${r.sentiment_confidence.toFixed(2)}</td>
          ${aspects.map((a) => {
            const p = r[`complaint_${a}`];
            return `<td class="${p >= threshold ? "hit" : ""}">${p.toFixed(2)}</td>`;
          }).join("")}
        </tr>`).join("")
      : `<tr><td colspan="${4 + aspects.length}" class="hint">No reviews match these filters.</td></tr>`;
    $("shown").textContent = `Showing ${view.length} of ${data.rows.length} reviews`;
  }

  document.querySelectorAll("#sent-filters input, #topic, #only-low").forEach((el) =>
    el.addEventListener("change", () => data && renderTable())
  );

  // ---- CSV download (client side) ----
  $("download").addEventListener("click", () => {
    if (!data) return;
    const cols = ["id", "review", "sentiment", "sentiment_confidence", ...aspects.map((a) => `complaint_${a}`), "needs_review", "error"];
    const cell = (v) => {
      v = v == null ? "" : String(v);
      // guard against spreadsheet formula injection
      if (/^[=+\-@\t\r]/.test(v) && isNaN(Number(v))) v = "'" + v;
      return `"${v.replace(/"/g, '""')}"`;
    };
    const csv = [cols.join(","), ...data.rows.map((r) => cols.map((c) => cell(r[c])).join(","))].join("\r\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + csv], { type: "text/csv;charset=utf-8" }));
    a.download = "review_results.csv";
    a.click();
    URL.revokeObjectURL(a.href);
  });
})();
