// CSRF (2.4): send this session's token with every background request that changes something.
(function () {
  const orig = window.fetch;
  const tok = () => (document.cookie.match(/(?:^|;\s*)fit_csrf=([^;]+)/) || [])[1] || "";
  window.fetch = function (input, init) {
    init = init || {};
    const method = (init.method || (input && input.method) || "GET").toUpperCase();
    const url = typeof input === "string" ? input : (input && input.url) || "";
    const sameOrigin = !/^https?:/i.test(url) || url.startsWith(location.origin);
    if (sameOrigin && !["GET", "HEAD", "OPTIONS"].includes(method)) {
      const h = new Headers(init.headers || {});
      if (!h.has("X-CSRF-Token")) h.set("X-CSRF-Token", tok());
      init = Object.assign({}, init, { headers: h });
    }
    return orig.call(this, input, init);
  };
})();

/* FIT – Firearms Inventory Tracker: small helpers, no framework. */
(function () {
  "use strict";
  const $ = (sel, el = document) => el.querySelector(sel);
  const $$ = (sel, el = document) => Array.from(el.querySelectorAll(sel));

  /* ------------------------------------------------------------------
   * "+ Add new…" option in drop-downs
   * ------------------------------------------------------------------ */
  const dlg = $("#quickadd");
  let qaSelect = null;

  function openQuickAdd(select) {
    qaSelect = select;
    $("#qa-title").textContent = "Add " + select.dataset.label;
    $("#qa-name").value = "";
    $("#qa-error").textContent = "";
    const extraRow = $("#qa-extra-row");
    extraRow.hidden = !select.dataset.extraName;
    $("#qa-extra").value = "";
    if (select.dataset.extraName) $("#qa-extra-label").textContent = select.dataset.extraLabel;
    const flagsRow = $("#qa-flags-row");                       // 4.8: accessory categories
    if (flagsRow) {
      flagsRow.hidden = select.dataset.quickadd !== "accessory-categories";
      $("#qa-is_sight").checked = false; $("#qa-is_light").checked = false;
    }
    const note = $("#qa-mfr-note");
    note.hidden = !select.dataset.parent;
    if (select.dataset.parent) {
      const p = $(select.dataset.parent);
      const txt = p && p.value && p.value !== "__new__" ? p.options[p.selectedIndex].text : "";
      note.textContent = txt ? "Manufacturer: " + txt : "Pick the manufacturer first.";
    }
    dlg.showModal();
    $("#qa-name").focus();
  }

  function cancelQuickAdd() {
    if (qaSelect) qaSelect.value = qaSelect.dataset.prev || "";
    qaSelect = null;
    dlg.close();
  }

  async function saveQuickAdd(ev) {
    ev.preventDefault();
    const slug = qaSelect.dataset.quickadd;
    const fd = new FormData();
    fd.append("name", $("#qa-name").value);
    if (qaSelect.dataset.extraName) fd.append("extra", $("#qa-extra").value);
    if (qaSelect.dataset.parent) fd.append("parent_id", ($(qaSelect.dataset.parent) || {}).value || "");
    if (slug === "accessory-categories" && $("#qa-flags-row")) {
      fd.append("flags", "1");
      if ($("#qa-is_sight").checked) fd.append("is_sight", "on");
      if ($("#qa-is_light").checked) fd.append("is_light", "on");
    }
    const r = await fetch("/lists/" + slug + "/quick-add", { method: "POST", body: fd });
    const data = await r.json().catch(() => ({ error: "Could not save." }));
    if (!r.ok) { $("#qa-error").textContent = data.error || "Could not save."; return; }
    let opt = $$("option", qaSelect).find(o => o.value === String(data.id));
    if (!opt) {
      opt = new Option(data.name, data.id);
      if (slug === "sellers") opt.dataset.city = data.extra || "";
      if (data.parent_id) opt.dataset.mfr = data.parent_id;
      if (qaSelect.hasAttribute("data-twocol")) {
        opt.dataset.short = data.name;
        opt.dataset.long = data.name + (data.extra ? "   —   " + data.extra : "");
      }
      // keep alphabetical order, "+ Add new…" stays last
      const before = $$("option", qaSelect).find(o => o.value && o.value !== "__new__" &&
        o.text.localeCompare(data.name, undefined, { sensitivity: "base" }) > 0);
      qaSelect.insertBefore(opt, before || $("option[value='__new__']", qaSelect));
    }
    qaSelect.value = String(data.id);
    qaSelect.dataset.prev = qaSelect.value;
    const sel = qaSelect;
    qaSelect = null;
    dlg.close();
    sel.dispatchEvent(new Event("change", { bubbles: true }));
  }

  if (dlg) {
    $("#qa-form").addEventListener("submit", saveQuickAdd);
    $("#qa-cancel").addEventListener("click", cancelQuickAdd);
    dlg.addEventListener("cancel", (e) => { e.preventDefault(); cancelQuickAdd(); });
  }
  $$("select[data-quickadd]").forEach(sel => {
    sel.dataset.prev = sel.value;
    sel.addEventListener("change", () => {
      if (sel.value === "__new__") openQuickAdd(sel);
      else sel.dataset.prev = sel.value;
    });
  });

  /* ------------------------------------------------------------------
   * Seller -> City/State, optic manufacturer -> model filter, total cost
   * ------------------------------------------------------------------ */
  const seller = $("#seller_id");
  if (seller) {
    seller.addEventListener("change", () => {
      const o = seller.options[seller.selectedIndex];
      if (o && o.dataset.city !== undefined && seller.value !== "__new__") {
        $("#city_state").value = o.dataset.city || "";
      }
    });
  }

  /* Manufacturer -> model filtering (sight/scope and light/laser). */
  $$("select[data-parent]").forEach(child => {
    const parent = $(child.dataset.parent);
    if (!parent) return;
    const filter = (reset) => {
      const m = parent.value;
      $$("option", child).forEach(o => {
        if (!o.value || o.value === "__new__") return;
        const show = !!m && o.dataset.mfr === m;
        o.hidden = !show; o.disabled = !show;
      });
      const cur = child.options[child.selectedIndex];
      if (reset && cur && cur.value && cur.value !== "__new__" && cur.dataset.mfr !== m) {
        child.value = ""; child.dataset.prev = "";
      }
    };
    const cur = child.options[child.selectedIndex];
    if (cur && cur.dataset.mfr && !parent.value) parent.value = cur.dataset.mfr;
    filter(false);
    parent.addEventListener("change", () => filter(true));
  });

  /* Two-column drop-down (thread size): shows "size — calibers" while open,
     just the size when closed. */
  $$("select[data-twocol]").forEach(sel => {
    const setText = (long) => $$("option", sel).forEach(o => {
      if (o.dataset.short) o.text = long ? o.dataset.long : o.dataset.short;
    });
    sel.addEventListener("mousedown", () => setText(true));
    sel.addEventListener("keydown", (e) => {
      if (e.key === "F4" || e.key === " " || e.key === "Enter" || (e.altKey && e.key === "ArrowDown")) setText(true);
      if (e.key === "Escape" || e.key === "Tab") setText(false);
    });
    ["change", "blur"].forEach(t => sel.addEventListener(t, () => setText(false)));
  });

  /* Thread size only applies to a threaded barrel: anything but "Yes" clears and locks it. */
  const threaded = $("#threaded_barrel"), tsize = $("#thread_size_id");
  if (threaded && tsize) {
    const sync = () => {
      const off = threaded.value !== "yes";
      if (off) { tsize.value = ""; tsize.dataset.prev = ""; }
      tsize.disabled = off;
      tsize.title = off ? "Set Threaded Barrel to Yes to choose a thread size" : "";
    };
    threaded.addEventListener("change", sync);
    sync();
  }

  const price = $("#price_paid"), ocost = $("#optic_cost"), lcost = $("#light_cost"), total = $("#total_cost");
  function num(v) { const n = parseFloat(String(v || "").replace(/[$,\s]/g, "")); return isNaN(n) ? 0 : n; }
  function updateTotal() {
    if (!total) return;
    const work = $$('input[name="work_cost"]').reduce((a, el) => a + num(el.value), 0);
    const t = num(price && price.value) + num(ocost && ocost.value) + num(lcost && lcost.value)
      + work + num(total.dataset.extra);
    total.textContent = t ? t.toLocaleString("en-US", { style: "currency", currency: "USD" }) : "—";
  }
  [price, ocost, lcost].forEach(el => el && el.addEventListener("input", updateTotal));
  document.addEventListener("input", e => { if (e.target.name === "work_cost") updateTotal(); });
  updateTotal();

  /* Work performed rows on the firearm form */
  const workRows = $("#work-rows");
  if (workRows) {
    $("#work-add").addEventListener("click", () => {
      const last = workRows.lastElementChild;
      const row = last.cloneNode(true);
      row.querySelectorAll("input").forEach(i => { i.value = ""; });
      workRows.appendChild(row);
      row.querySelector('input[name="work_company"]').focus();
    });
    workRows.addEventListener("click", e => {
      const btn = e.target.closest("[data-work-remove]");
      if (!btn) return;
      const row = btn.closest("tr");
      if (workRows.children.length > 1) row.remove();
      else row.querySelectorAll("input").forEach(i => { i.value = ""; });
      updateTotal();
    });
  }

  /* ------------------------------------------------------------------
   * Drop zones for file inputs
   * ------------------------------------------------------------------ */
  $$(".dropzone").forEach(zone => {
    const input = $("input[type=file]", zone);
    const out = $(".dz-files", zone);
    const show = () => {
      if (!out) return;
      const n = input.files.length;
      out.textContent = n ? n + " file" + (n > 1 ? "s" : "") + " selected" : "";
    };
    input.addEventListener("change", show);
    ["dragenter", "dragover"].forEach(t => zone.addEventListener(t, e => {
      e.preventDefault(); zone.classList.add("over"); }));
    ["dragleave", "drop"].forEach(t => zone.addEventListener(t, e => {
      e.preventDefault(); zone.classList.remove("over"); }));
    zone.addEventListener("drop", e => {
      if (e.dataTransfer && e.dataTransfer.files.length) { input.files = e.dataTransfer.files; show(); }
    });
  });

  /* ------------------------------------------------------------------
   * Photo viewer
   * ------------------------------------------------------------------ */
  const viewer = $("#viewer");
  if (viewer) {
    const imgs = $$(".gallery img[data-full]");
    let idx = 0;
    const showAt = (i) => {
      idx = (i + imgs.length) % imgs.length;
      $("img", viewer).src = imgs[idx].dataset.full;
      $("#viewer-cap").textContent = imgs[idx].dataset.caption || imgs[idx].alt || "";
      $("#viewer-orig").href = imgs[idx].dataset.original;
    };
    imgs.forEach((im, i) => im.addEventListener("click", () => { showAt(i); viewer.showModal(); }));
    $("#viewer-prev").addEventListener("click", () => showAt(idx - 1));
    $("#viewer-next").addEventListener("click", () => showAt(idx + 1));
    $("#viewer-close").addEventListener("click", () => viewer.close());
    viewer.addEventListener("click", e => { if (e.target === viewer) viewer.close(); });
    document.addEventListener("keydown", e => {
      if (!viewer.open) return;
      if (e.key === "ArrowLeft") showAt(idx - 1);
      if (e.key === "ArrowRight") showAt(idx + 1);
    });
  }

  /* ------------------------------------------------------------------
   * Reports: Print / Save as PDF / Save to folder
   * ------------------------------------------------------------------ */
  function status(btn, msg) {
    const box = btn.closest(".report, .exports");
    const p = box && $(".progress", box);
    if (p) p.textContent = msg || "";
  }

  function resolveUrl(btn, attr) {
    let url = btn.dataset[attr];
    const pick = btn.dataset.pick && $(btn.dataset.pick);
    if (pick) {
      if (!pick.value) { alert("Pick a firearm first."); return null; }
      url = url.replace("{id}", encodeURIComponent(pick.value));
    }
    return url;
  }

  function pickedName(btn) {
    let name = btn.dataset.filename || "FIT.pdf";
    const pick = btn.dataset.pick && $(btn.dataset.pick);
    if (pick && pick.value) name = pick.options[pick.selectedIndex].dataset.filename || name;
    return name;
  }

  /* Print: load the report as a web page in a hidden frame, then open the
   * browser's print dialog (pick any printer, or "Save as PDF"). This does not
   * depend on how the browser handles PDF files. */
  function printPage(btn) {
    // Mac app: the window can't print, so open the PDF in Preview to print from there.
    if (window.pywebview && window.pywebview.api && window.pywebview.api.print_pdf &&
        document.body.dataset.edition === "mac" && btn.dataset.pdf) {
      const pdfUrl = resolveUrl(btn, "pdf");
      if (!pdfUrl) return;
      status(btn, "Opening in Preview – choose File → Print (⌘P) there…");
      window.pywebview.api.print_pdf(pdfUrl, pickedName(btn))
        .then(() => setTimeout(() => status(btn, ""), 6000))
        .catch(e => { status(btn, ""); alert("Could not open the PDF: " + e); });
      return;
    }
    const url = resolveUrl(btn, "url");
    if (!url) return;
    // Android app: its web view has no print dialog of its own, so the app prints the page.
    if (desktop() && desktop().print_url) {
      status(btn, "Opening Android printing (choose a printer or Save as PDF)…");
      desktop().print_url(url, pickedName(btn))
        .then(() => setTimeout(() => status(btn, ""), 4000))
        .catch(e => { status(btn, ""); alert("Could not print: " + e); });
      return;
    }
    status(btn, "Preparing for printing…");
    let frame = $("#print-frame");
    if (frame) frame.remove();
    frame = document.createElement("iframe");
    frame.id = "print-frame";
    frame.setAttribute("aria-hidden", "true");
    frame.style.cssText = "position:fixed;left:-10000px;top:0;width:8.5in;height:11in;border:0";
    frame.onload = () => {
      const win = frame.contentWindow;
      const imgs = Array.from(win.document.images);
      Promise.all(imgs.map(im => im.complete ? 0 : new Promise(r => { im.onload = im.onerror = r; })))
        .then(() => {
          status(btn, "");
          win.focus();
          win.print();
        });
    };
    frame.src = url;
    document.body.appendChild(frame);
  }

  const FILE_TYPES = {
    pdf: { description: "PDF document", accept: { "application/pdf": [".pdf"] } },
    zip: { description: "ZIP file", accept: { "application/zip": [".zip"] } },
    xlsx: { description: "Excel workbook",
            accept: { "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": [".xlsx"] } },
    csv: { description: "CSV file", accept: { "text/csv": [".csv"] } },
  };
  function fileType(name) {
    return FILE_TYPES[name.split(".").pop().toLowerCase()] || FILE_TYPES.pdf;
  }

  /* Desktop app (Windows / Mac): use the real Save and Folder dialogs. */
  const desktop = () => window.pywebview && window.pywebview.api;

  async function savePdf(btn) {
    if (desktop() && desktop().save_url) {
      const url = resolveUrl(btn, "url");
      if (!url) return;
      try {
        status(btn, "Choose where to save…");
        const path = await desktop().save_url(url, pickedName(btn));
        status(btn, path ? "Saved " + path : "");
      } catch (e) { status(btn, ""); alert("Could not save: " + e); }
      return;
    }
    const url = resolveUrl(btn, "url");
    if (!url) return;
    const name = pickedName(btn);
    try {
      if (window.showSaveFilePicker) {
        const handle = await window.showSaveFilePicker({ suggestedName: name, types: [fileType(name)] });
        status(btn, "Creating " + fileType(name).description + "…");
        const r = await fetch(url + (url.includes("?") ? "&" : "?") + "dl=1");
        if (!r.ok) throw new Error("Server error " + r.status);
        const w = await handle.createWritable();
        await w.write(await r.blob());
        await w.close();
        status(btn, "Saved " + handle.name);
      } else {
        status(btn, "Creating " + fileType(name).description + "…");
        const r = await fetch(url + (url.includes("?") ? "&" : "?") + "dl=1");
        if (!r.ok) throw new Error("Server error " + r.status);
        const a = document.createElement("a");
        a.href = URL.createObjectURL(await r.blob());
        a.download = name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 10000);
        status(btn, "Downloaded " + name);
      }
    } catch (e) {
      if (e.name !== "AbortError") { status(btn, ""); alert("Could not save: " + e.message); }
      else status(btn, "");
    }
  }

  async function saveFolder(btn) {
    if (desktop() && desktop().save_folder) {
      try {
        status(btn, "Choose a folder…");
        const r = await desktop().save_folder(btn.dataset.list);
        status(btn, r ? "Saved " + r.count + " PDF file" + (r.count === 1 ? "" : "s") + " to " + r.folder : "");
      } catch (e) { status(btn, ""); alert("Could not save all files: " + e); }
      return;
    }
    if (!window.showDirectoryPicker) {
      status(btn, "Your browser can't save into a folder – downloading a ZIP instead…");
      window.location.href = btn.dataset.zip;
      return;
    }
    let dir;
    try { dir = await window.showDirectoryPicker({ mode: "readwrite", id: "fit-datasheets" }); }
    catch (e) { return; }
    try {
      status(btn, "Getting the list…");
      const list = await (await fetch(btn.dataset.list)).json();
      let n = 0;
      for (const item of list) {
        status(btn, "Saving " + (n + 1) + " of " + list.length + ": " + item.filename);
        const r = await fetch(item.url);
        if (!r.ok) throw new Error(item.filename + ": server error " + r.status);
        const fh = await dir.getFileHandle(item.filename, { create: true });
        const w = await fh.createWritable();
        await w.write(await r.blob());
        await w.close();
        n++;
      }
      status(btn, "Saved " + n + " PDF file" + (n === 1 ? "" : "s") + " to “" + dir.name + "”.");
    } catch (e) {
      status(btn, ""); alert("Could not save all files: " + e.message);
    }
  }

  /* Busy cursor (3.0): an hourglass while a slow action runs – Back up now, Restore, Import, Open file,
     Replace, Reset (forms marked data-busy) and Export to file. The button is disabled so it can't be
     pressed twice and says "Working…". A form keeps it until the next page has loaded. */
  function setBusy(on, btn) {
    document.documentElement.classList.toggle("fit-busy", on);
    if (!btn) return;
    if (on) {
      btn.dataset.label = btn.dataset.label || btn.textContent;
      btn.textContent = "Working…";
      btn.setAttribute("aria-busy", "true");
    } else {
      if (btn.dataset.label) btn.textContent = btn.dataset.label;
      btn.removeAttribute("aria-busy");
    }
  }
  window.fitSetBusy = setBusy;
  document.addEventListener("submit", (e) => {   // runs after the form's own checks (confirm boxes)
    const form = e.target;
    if (!form.matches || !form.matches("form[data-busy]") || e.defaultPrevented) return;
    const btn = e.submitter || form.querySelector("button[type=submit], button:not([type])");
    setBusy(true, btn);
    if (btn) setTimeout(() => { btn.disabled = true; }, 0);   // after the form's data (incl. this button) is taken
  });
  window.addEventListener("pageshow", () => {   // coming back to a page (Back button): not busy
    document.documentElement.classList.remove("fit-busy");
    $$("[aria-busy=true]").forEach(b => { setBusy(false, b); b.disabled = false; });
  });

  /* Transfer export: POST the password, save the returned .fit file. */
  async function exportTransfer(btn) {
    const pw = $("#xp-pass").value, pw2 = $("#xp-confirm").value;
    if (pw.length < 8) { alert("Use a password of at least 8 characters."); return; }
    if (pw !== pw2) { alert("The passwords do not match."); return; }
    const name = btn.dataset.filename;
    if (desktop() && desktop().export_transfer) {
      btn.disabled = true;
      setBusy(true, btn);
      try {
        status(btn, "Choose where to save… then creating the file (this can take a minute)");
        const r = await desktop().export_transfer(pw, name);
        status(btn, r ? "Saved " + r.path + " (" + (r.size / 1048576).toFixed(1) + " MB)." : "");
        if (r) { $("#xp-pass").value = ""; $("#xp-confirm").value = ""; }
      } catch (e) { status(btn, ""); alert("Export failed: " + e); }
      finally { setBusy(false, btn); btn.disabled = false; }
      return;
    }
    let handle = null;
    try {
      if (window.showSaveFilePicker) {
        handle = await window.showSaveFilePicker({ suggestedName: name,
          types: [{ description: "FIT transfer file", accept: { "application/octet-stream": [".fit"] } }] });
      }
    } catch (e) { return; }  // cancelled
    status(btn, "Creating the transfer file… (this can take a minute with many photos)");
    btn.disabled = true;
    setBusy(true, btn);
    try {
      const fd = new FormData();
      fd.append("password", pw); fd.append("confirm", pw2);
      const r = await fetch(btn.dataset.url, { method: "POST", body: fd });
      if (!r.ok) {
        const j = await r.json().catch(() => ({}));
        throw new Error(j.error || ("Server error " + r.status));
      }
      const blob = await r.blob();
      if (handle) {
        const w = await handle.createWritable(); await w.write(blob); await w.close();
        status(btn, "Saved " + handle.name + " (" + (blob.size / 1048576).toFixed(1) + " MB).");
      } else {
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob); a.download = name;
        document.body.appendChild(a); a.click(); a.remove();
        setTimeout(() => URL.revokeObjectURL(a.href), 10000);
        status(btn, "Downloaded " + name + ".");
      }
      $("#xp-pass").value = ""; $("#xp-confirm").value = "";
    } catch (e) {
      status(btn, ""); alert("Export failed: " + e.message);
    } finally { setBusy(false, btn); btn.disabled = false; }
  }

  $$("[data-action]").forEach(btn => btn.addEventListener("click", (e) => {
    e.preventDefault();
    ({ print: printPage, save: savePdf, folder: saveFolder, export: exportTransfer })[btn.dataset.action](btn);
  }));

  /* Links to GitHub (update download, release page): the app opens them in the web browser */
  document.addEventListener("click", (e) => {
    const a = e.target.closest && e.target.closest("a[data-external]");
    if (!a || !desktop() || !desktop().open_url) return;
    e.preventDefault();
    desktop().open_url(a.href);
  });

  /* Desktop: choose the backup folder with the native folder dialog */
  const chooseBtn = $("#choose-backup-dir");
  if (chooseBtn) chooseBtn.addEventListener("click", async (e) => {
    e.preventDefault();
    if (!desktop()) return;
    const folder = await desktop().choose_folder();
    if (folder) { $("#backup-dir-input").value = folder; $("#backup-dir-form").submit(); }
  });
  const openBtn = $("#open-backup-dir");
  if (openBtn) openBtn.addEventListener("click", (e) => {
    e.preventDefault();
    if (desktop()) desktop().open_folder(openBtn.dataset.path);
  });
  window.addEventListener("pywebviewready", () => {
    $$(".desktop-only").forEach(el => el.hidden = false);
    // tells the app (and its window test) that the bridge works under the page's security policy
    if (desktop() && desktop().bridge_ready) desktop().bridge_ready(location.pathname);
  });

  /* Drop-downs that save their row as soon as you pick (accessory categories) */
  $$("select[data-autosubmit]").forEach(sel => sel.addEventListener("change", () => {
    if (sel.value === "__new__") return;          // the "+ Add new…" pop-up fires change again
    const f = sel.form;
    if (f) { f.requestSubmit ? f.requestSubmit() : f.submit(); }
  }));

  /* Firearms list: choosing "Sort by" replaces any heading sort you clicked earlier. */
  const sortSel = $('form[action="/firearms"] select[name="sort"]');
  if (sortSel) sortSel.addEventListener("change", () => { try { localStorage.removeItem("fit-sort-firearms"); } catch (e) { /* ignore */ } });

  /* Sortable tables: click a heading to sort, again to reverse. Remembered per table. */
  $$("table[data-sortable]").forEach(table => {
    const key = "fit-sort-" + table.dataset.sortable;
    const tbody = table.tBodies[0];
    const heads = $$("thead th", table);
    const cellValue = (td) => {
      if (!td) return "";
      if (td.dataset.sortValue !== undefined) return td.dataset.sortValue;
      const input = $("input[type=text], input:not([type])", td);
      if (input) return input.value;
      const sel = $("select", td);
      if (sel && sel.selectedIndex >= 0) return sel.options[sel.selectedIndex].text;
      return td.textContent;
    };
    const sortBy = (col, dir) => {
      const th = heads[col];
      if (!th || !th.hasAttribute("data-sort")) return;
      const numeric = th.dataset.sort === "num";
      const rows = $$("tr", tbody).filter(r => !r.classList.contains("nosort"));
      const val = (r) => {
        let v = cellValue(r.cells[col]).trim();
        if (numeric) { const n = parseFloat(v.replace(/[$,\s]/g, "")); return isNaN(n) ? null : n; }
        return v === "" || v === "—" ? null : v.toLowerCase();
      };
      rows.sort((a, b) => {
        const x = val(a), y = val(b);
        if (x === null && y === null) return 0;
        if (x === null) return 1;            // blanks always last
        if (y === null) return -1;
        const c = numeric ? x - y : x.localeCompare(y, undefined, { numeric: true });
        return dir === "desc" ? -c : c;
      });
      rows.forEach(r => tbody.appendChild(r));
      heads.forEach(h => h.removeAttribute("aria-sort"));
      th.setAttribute("aria-sort", dir === "desc" ? "descending" : "ascending");
      try { localStorage.setItem(key, JSON.stringify({ col, dir })); } catch (e) { /* ignore */ }
    };
    heads.forEach((th, i) => {
      if (!th.hasAttribute("data-sort")) return;
      th.classList.add("sortable");
      th.tabIndex = 0;
      const go = () => sortBy(i, th.getAttribute("aria-sort") === "ascending" ? "desc" : "asc");
      th.addEventListener("click", go);
      th.addEventListener("keydown", e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); go(); } });
    });
    try {
      const saved = JSON.parse(localStorage.getItem(key) || "null");
      if (saved) sortBy(saved.col, saved.dir);
    } catch (e) { /* ignore */ }
  });

  /* confirm prompts */
  $$("form[data-confirm]").forEach(f => f.addEventListener("submit", e => {
    if (!confirm(f.dataset.confirm)) e.preventDefault();
  }));

  /* jump list */
  $$("select[data-jump]").forEach(sel => sel.addEventListener("change", () => {
    if (/^\d+$/.test(sel.value)) window.location.href = "/firearms/" + encodeURIComponent(sel.value);
  }));

  /* accessory page jump list (4.1) */
  $$("select[data-jump-acc]").forEach(sel => sel.addEventListener("change", () => {
    if (/^\d+$/.test(sel.value)) window.location.href = "/accessories/" + encodeURIComponent(sel.value);
  }));

  /* Phone-sized screens: the Menu button opens and closes the menu (3.3). */
  document.addEventListener("click", e => {
    const btn = e.target.closest('[data-action="menu"]');
    if (!btn) return;
    const header = btn.closest("header.top");
    const open = header.classList.toggle("menu-open");
    btn.setAttribute("aria-expanded", open ? "true" : "false");
  });

  /* Light / dark mode button (header). Saved in the database so it sticks. */
  document.addEventListener("click", e => {
    const btn = e.target.closest('[data-action="theme"]');
    if (!btn) return;
    const root = document.documentElement;
    const next = root.dataset.theme === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    btn.title = next === "dark" ? "Switch to light mode" : "Switch to dark mode";
    const body = new FormData(); body.append("theme", next);
    fetch("/prefs/theme", { method: "POST", body, credentials: "same-origin" }).catch(() => {});
  });

  /* Help page: table of contents + search (matches words in any order, highlights them). */
  const helpQ = document.getElementById("help-q");
  if (helpQ) {
    const topics = Array.from(document.querySelectorAll(".help-topic"));
    const toc = document.getElementById("help-toc-list");
    const count = document.getElementById("help-count");
    const none = document.getElementById("help-none");
    const tocItems = topics.map(t => {
      const li = document.createElement("li");
      const a = document.createElement("a");
      a.href = "#" + t.id; a.textContent = t.dataset.title || t.querySelector("h2").textContent;
      li.appendChild(a); toc.appendChild(li); return li;
    });
    // remember each topic's original HTML so highlights can be removed cleanly
    topics.forEach(t => { t._orig = t.innerHTML; t._text = (t.textContent + " " + (t.dataset.keywords || "")).toLowerCase(); });

    function highlight(node, words) {
      const walker = document.createTreeWalker(node, NodeFilter.SHOW_TEXT);
      const texts = []; while (walker.nextNode()) texts.push(walker.currentNode);
      const re = new RegExp("(" + words.map(w => w.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")).join("|") + ")", "gi");
      texts.forEach(tn => {
        if (!re.test(tn.nodeValue)) return; re.lastIndex = 0;
        const span = document.createElement("span");
        span.innerHTML = tn.nodeValue.replace(/[&<>]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;"}[c]))
                                     .replace(re, '<mark class="help-hit">$1</mark>');
        tn.replaceWith(...span.childNodes);
      });
    }

    let timer;
    function run() {
      const words = helpQ.value.toLowerCase().split(/\s+/).filter(w => w.length > 1);
      let shown = 0;
      topics.forEach((t, i) => {
        t.innerHTML = t._orig;
        const hit = !words.length || words.every(w => t._text.includes(w));
        t.hidden = !hit; tocItems[i].classList.toggle("dim", !hit);
        if (hit) { shown++; if (words.length) highlight(t, words); }
      });
      none.hidden = shown > 0;
      count.textContent = words.length ? (shown ? `${shown} topic${shown === 1 ? "" : "s"} found` : "") : "";
    }
    helpQ.addEventListener("input", () => { clearTimeout(timer); timer = setTimeout(run, 120); });
    helpQ.addEventListener("keydown", e => {
      if (e.key === "Escape") { helpQ.value = ""; run(); }
      if (e.key === "Enter") {
        const words = helpQ.value.toLowerCase().split(/\s+/).filter(w => w.length > 1);
        const shown = topics.filter(t => !t.hidden);
        const best = shown.find(t => words.some(w => (t.dataset.title || "").toLowerCase().includes(w))) || shown[0];
        if (best) best.scrollIntoView({behavior: "smooth"});
      }
    });
    const qp = new URLSearchParams(location.search).get("q");
    if (qp) { helpQ.value = qp; run(); }
  }

  /* Accessories: a serial number means one item – lock the quantity at 1 (unless "separate items"). */
  $$("input[data-serial-for]").forEach(serial => {
    const form = serial.form, qty = $(serial.dataset.serialFor);
    const sep = form && form.querySelector('input[name="separate"]');
    const note = form && form.querySelector("[data-serial-note]");
    if (!qty) return;
    const update = () => {
      const lock = serial.value.trim() !== "" && !(sep && sep.checked);
      if (lock) qty.value = "1";
      qty.readOnly = lock;
      qty.classList.toggle("locked", lock);
      if (note) note.hidden = !(serial.value.trim() !== "" && !(sep && sep.checked));
    };
    serial.addEventListener("input", update);
    if (sep) sep.addEventListener("change", update);
    update();
  });

  /* Location "Same as the firearm": show which location that is for the chosen firearm. */
  $$("select[data-same-as-firearm]").forEach(loc => {
    const fa = loc.form && loc.form.querySelector('select[name="firearm_id"]');
    if (!fa) return;
    const blank = loc.options[0];
    const update = () => {
      const o = fa.options[fa.selectedIndex];
      blank.text = o && o.value ? `Same as the firearm (${o.dataset.loc || "none"})` : "— (no location)";
    };
    fa.addEventListener("change", update);
    update();
  });

  /* Photos: turn left / right without reloading the page */
  $$("form[data-rotate]").forEach(form => form.addEventListener("submit", async e => {
    e.preventDefault();
    const fig = form.closest("figure"), btns = $$("button", fig);
    btns.forEach(b => b.disabled = true);
    try {
      const r = await fetch(form.action, { method: "POST", body: new FormData(form), headers: { "X-Requested-With": "fetch" } });
      if (!r.ok) throw new Error(r.status);
      const j = await r.json();
      const img = $("img[data-full]", fig);
      img.src = j.thumb; img.dataset.full = j.full; img.dataset.original = j.original;
      fig.dataset.thumb = j.thumb;
      $$(`.ds-slot[data-photo="${fig.dataset.photoId}"] img`).forEach(i => i.src = j.thumb);
    } catch (err) { form.submit(); }
    finally { btns.forEach(b => b.disabled = false); }
  }));

  /* Datasheet photos: drag photos into slots 1–3 (or between slots); saved straight away */
  const slotsBox = $(".ds-slots");
  if (slotsBox) {
    const fid = slotsBox.dataset.firearm, statusEl = $(".ds-status", slotsBox);
    const slots = $$(".ds-slot", slotsBox);
    const thumbOf = id => { const f = $(`figure[data-photo-id="${id}"]`); return f ? f.dataset.thumb : ""; };
    const paint = () => {
      slots.forEach(sl => {
        const id = sl.dataset.photo, n = sl.dataset.slot;
        sl.querySelectorAll("img, .ds-empty").forEach(x => x.remove());
        const clear = $(".ds-clear", sl);
        if (id) {
          const img = document.createElement("img");
          img.src = thumbOf(id); img.alt = "Datasheet photo " + n; img.draggable = true;
          sl.insertBefore(img, clear);
        } else {
          const e = document.createElement("span"); e.className = "ds-empty"; e.textContent = "Drop a photo here";
          sl.insertBefore(e, clear);
        }
        clear.hidden = !id;
      });
      $$("figure[data-photo-id]").forEach(fig => {
        const sl = slots.find(x => x.dataset.photo === fig.dataset.photoId);
        const badge = $(".slotbadge", fig), sel = $("select[data-slot-select]", fig);
        if (badge) { badge.hidden = !sl; badge.textContent = sl ? "Datasheet " + sl.dataset.slot : ""; }
        if (sel) sel.value = sl ? sl.dataset.slot : "";
      });
    };
    const save = async () => {
      const body = new FormData();
      slots.forEach(sl => body.append("slot" + sl.dataset.slot, sl.dataset.photo || ""));
      statusEl.textContent = "Saving…";
      try {
        const url = slotsBox.dataset.saveUrl || `/firearms/${fid}/datasheet-photos`;   // 4.1: accessories too
        const r = await fetch(url, { method: "POST", body, headers: { "X-Requested-With": "fetch" } });
        if (!r.ok) throw new Error(r.status);
        statusEl.textContent = "Saved ✓";
        setTimeout(() => { statusEl.textContent = ""; }, 2500);
      } catch (err) { statusEl.textContent = "Could not save – reload the page and try again."; }
    };
    let dragging = null;                                  // {id, fromSlot}
    $$("figure[data-photo-id]").forEach(fig => fig.addEventListener("dragstart", e => {
      dragging = { id: fig.dataset.photoId, fromSlot: null };
      e.dataTransfer.setData("text/plain", fig.dataset.photoId);
      e.dataTransfer.effectAllowed = "move";
    }));
    slots.forEach(sl => {
      sl.addEventListener("dragstart", e => {
        if (!sl.dataset.photo) return;
        dragging = { id: sl.dataset.photo, fromSlot: sl };
        e.dataTransfer.setData("text/plain", sl.dataset.photo);
      });
      sl.addEventListener("dragover", e => { if (dragging) { e.preventDefault(); sl.classList.add("over"); } });
      sl.addEventListener("dragleave", () => sl.classList.remove("over"));
      sl.addEventListener("drop", e => {
        e.preventDefault(); sl.classList.remove("over");
        if (!dragging) return;
        const { id, fromSlot } = dragging; dragging = null;
        const before = sl.dataset.photo;
        if (fromSlot) {                                   // slot to slot: swap
          fromSlot.dataset.photo = before || "";
        } else {                                          // from the photos: move it here
          slots.forEach(x => { if (x !== sl && x.dataset.photo === id) x.dataset.photo = ""; });
        }
        sl.dataset.photo = id;
        paint(); save();
      });
      $(".ds-clear", sl).addEventListener("click", () => { sl.dataset.photo = ""; paint(); save(); });
    });
    document.addEventListener("dragend", () => { dragging = null; slots.forEach(x => x.classList.remove("over")); });
  }

  /* Accessories and Ammo: search as you type (short pause, then the list updates; the cursor stays in the box) */
  $$("#acc-q, input[data-live-search]").forEach(accQ => {
    let t;
    if (accQ.value) { const n = accQ.value.length; accQ.focus(); accQ.setSelectionRange(n, n); }
    accQ.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => accQ.form.submit(), 450); });
    accQ.addEventListener("keydown", e => {
      if (e.key === "Escape" && accQ.value) { accQ.value = ""; accQ.form.submit(); }
    });
  });
})();


// "Go back" links (no inline javascript: links – Content-Security-Policy).
// (Selects with data-autosubmit are handled above.)
document.addEventListener("click", e => {
  const a = e.target.closest && e.target.closest("[data-history-back]");
  if (a) { e.preventDefault(); history.back(); }
});

// Admin → Backups: show the "Days" box only for "Every … days".
(function () {
  const every = document.getElementById("backup-every"), days = document.getElementById("backup-days-field");
  if (every && days) every.addEventListener("change", () => { days.hidden = every.value !== "days"; });
})();

// Desktop apps: Quit on the menu bar closes FIT, the same as closing its window.
document.addEventListener("click", e => {
  const q = e.target.closest && e.target.closest('[data-action="quit"]');
  if (q && window.pywebview && window.pywebview.api && window.pywebview.api.quit) {
    e.preventDefault();
    window.pywebview.api.quit();
  }
});

// Bulk edit (2.4): tick rows, then "Edit selected (n)".
(function () {
  const btn = document.querySelector("[data-bulk-count]");
  if (!btn) return;
  const boxes = () => Array.from(document.querySelectorAll("input[data-select]"));
  const update = () => {
    const n = boxes().filter(b => b.checked && b.closest("tr") && !b.closest("tr").hidden).length;
    btn.disabled = !n;
    btn.textContent = n ? `Edit selected (${n})` : "Edit selected";
  };
  document.addEventListener("change", e => {
    const all = e.target.closest && e.target.closest("[data-select-all]");
    if (all) boxes().forEach(b => { if (!b.closest("tr").hidden) b.checked = all.checked; });
    if (all || (e.target.matches && e.target.matches("input[data-select]"))) update();
  });
  update();
})();
// Bulk edit page: "Set to…" shows the condition box.
(function () {
  const mode = document.getElementById("cg-mode"), val = document.getElementById("cg-value");
  if (mode && val) mode.addEventListener("change", () => { val.hidden = mode.value !== "set"; if (!val.hidden) val.focus(); });
})();

// The menu stays at the top (2.4.1): keep jumps to "#section" just below it, however tall it is
// (it wraps onto more lines in a narrow window).
(function () {
  const bar = document.querySelector("header.top");
  if (!bar) return;
  const fit = () => { document.documentElement.style.scrollPaddingTop = (bar.offsetHeight + 8) + "px"; };
  fit();
  window.addEventListener("resize", fit);
  if (location.hash) {                       // a page opened at a section: place it again
    const el = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (el) setTimeout(() => el.scrollIntoView(), 0);
  }
})();

/* Admin → Updates → Install now (4.0): show the download's progress until FIT closes to install */
(function () {
  const box = document.getElementById("update-progress");
  if (!box) return;
  const msg = document.getElementById("update-msg"), bar = document.getElementById("update-bar"),
        bytes = document.getElementById("update-bytes"), err = document.getElementById("update-error"),
        back = document.getElementById("update-back");
  const mb = n => (n / 1048576).toFixed(1) + " MB";
  let misses = 0;
  async function tick() {
    try {
      const r = await fetch(box.dataset.url, { cache: "no-store" });
      const s = await r.json();
      misses = 0;
      msg.textContent = s.message || "";
      msg.style.fontWeight = "bold";
      if (s.total) { bar.max = s.total; bar.value = s.done; bytes.textContent = mb(s.done) + " of " + mb(s.total); }
      if (s.status === "checking" || s.status === "installing" || s.status === "done") { bar.max = 1; bar.value = 1; }
      if (s.status === "error") { err.textContent = s.message; err.hidden = false; back.hidden = false; return; }
      if (s.status === "done") { back.hidden = false; return; }
    } catch (e) {
      if (++misses > 3) { msg.textContent = "FIT has closed to install the update – it opens again by itself."; return; }
    }
    setTimeout(tick, 700);
  }
  tick();
})();
