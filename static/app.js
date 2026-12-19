const $ = (id) => document.getElementById(id);

const shortenForm = $("shorten-form");
const statsForm = $("stats-form");
const resultCard = $("result");
const statsCard = $("stats-result");
const createError = $("create-error");
const statsError = $("stats-error");
const toast = $("toast");

function showError(element, message) {
  element.textContent = message;
  element.classList.remove("hidden");
}

function clearError(element) {
  element.textContent = "";
  element.classList.add("hidden");
}

function friendlyError(error, fallback) {
  if (error?.detail) {
    if (typeof error.detail === "string") return error.detail;
    if (Array.isArray(error.detail)) return error.detail.map((item) => item.msg).join("; ");
  }
  return fallback;
}

function showToast(message) {
  toast.textContent = message;
  toast.classList.add("show");
  window.setTimeout(() => toast.classList.remove("show"), 2200);
}

function escapeHtml(value) {
  return String(value).replace(/[&<>"']/g, (char) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  })[char]);
}

shortenForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(createError);
  resultCard.classList.add("hidden");

  const button = shortenForm.querySelector('button[type="submit"]');
  const originalLabel = button.innerHTML;
  button.disabled = true;
  button.innerHTML = "<span>Creating your link…</span><span>↗</span>";

  const form = new FormData(shortenForm);
  const payload = { url: String(form.get("url") || "").trim() };
  const alias = String(form.get("custom_code") || "").trim();
  const expiry = String(form.get("expires_at") || "").trim();
  if (alias) payload.custom_code = alias;
  if (expiry) payload.expires_at = new Date(expiry).toISOString();

  try {
    const response = await fetch("/api/shorten", {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify(payload)
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw data;

    const shortLink = $("short-link");
    shortLink.href = data.short_url;
    shortLink.textContent = data.short_url;
    $("result-code").textContent = "CODE · " + data.short_code;
    $("result-expiry").textContent = data.expires_at
      ? "EXPIRES · " + new Date(data.expires_at).toLocaleString()
      : "NO EXPIRY";
    resultCard.classList.remove("hidden");
    $("copy-btn").onclick = async () => {
      try {
        await navigator.clipboard.writeText(data.short_url);
        showToast("Short link copied");
      } catch {
        showToast("Copy unavailable — select the link to copy");
      }
    };
    shortenForm.reset();
  } catch (error) {
    showError(createError, friendlyError(error, "Could not create this link. Please try again."));
  } finally {
    button.disabled = false;
    button.innerHTML = originalLabel;
  }
});

statsForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  clearError(statsError);
  statsCard.classList.add("hidden");
  const code = $("stats-code").value.trim();

  try {
    const response = await fetch("/api/stats/" + encodeURIComponent(code));
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw data;

    statsCard.innerHTML = `
      <div class="stats-grid">
        <div class="stat-item"><span>SHORT CODE</span><strong>${escapeHtml(data.short_code)}</strong></div>
        <div class="stat-item"><span>TOTAL CLICKS</span><strong>${Number(data.clicks).toLocaleString()}</strong></div>
        <div class="stat-item"><span>LINK STATUS</span><strong>${data.is_expired ? "Expired" : "Active"}</strong></div>
      </div>
      <div class="stat-destination"><span>DESTINATION</span><a href="${escapeHtml(data.original_url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(data.original_url)}</a></div>
      <div class="result-meta" style="margin-top:12px"><span>CREATED · ${escapeHtml(new Date(data.created_at).toLocaleString())}</span><span>${data.expires_at ? "EXPIRES · " + escapeHtml(new Date(data.expires_at).toLocaleString()) : "NO EXPIRY"}</span></div>
      <div class="stats-actions"><button class="delete-btn" id="delete-link" type="button">Delete this link</button></div>
    `;
    statsCard.classList.remove("hidden");
    $("delete-link").addEventListener("click", async () => {
      if (!window.confirm("Delete this short link? This cannot be undone.")) return;
      const remove = await fetch("/api/urls/" + encodeURIComponent(data.short_code), { method: "DELETE" });
      if (remove.status === 204) {
        statsCard.classList.add("hidden");
        $("stats-code").value = "";
        showToast("Short link deleted");
      } else {
        const failure = await remove.json().catch(() => ({}));
        showError(statsError, friendlyError(failure, "Could not delete this link."));
      }
    });
  } catch (error) {
    showError(statsError, friendlyError(error, "Could not find that short link."));
  }
});
