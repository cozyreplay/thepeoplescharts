/* Small enhancements. Every page also works as plain HTML forms. */
"use strict";

const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const typing = (el) => el.matches("input:not([type=checkbox]), textarea, select");

document.addEventListener("submit", (event) => {
  const question = event.target.dataset.confirm;
  if (question && !confirm(question)) event.preventDefault();
});

// Instant table filtering.
$$("[data-filter]").forEach((input) => {
  input.addEventListener("input", () => {
    const needle = input.value.trim().toLowerCase();
    $$(`${input.dataset.filter} tbody tr`).forEach((row) => {
      row.hidden = !row.textContent.toLowerCase().includes(needle);
    });
  });
});

// Ctrl+Enter saves a list.
$$("[data-submit-key]").forEach((area) => {
  area.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) area.form.requestSubmit();
  });
});

$$("input.drop").forEach((input) => {
  input.addEventListener("dragenter", () => input.classList.add("over"));
  ["dragleave", "drop"].forEach((name) => input.addEventListener(name, () => input.classList.remove("over")));
});

// "Merge selected" needs two ticks.
$$("[data-needs-two]").forEach((button) => {
  const form = button.form;
  const update = () => { button.disabled = $$("input[name=item]:checked", form).length < 2; };
  form.addEventListener("change", update);
  update();
});

// Duplicate review: swap which name is kept, and keyboard shortcuts.
const pairs = $$(".pair");
let active = 0;

function highlight(index) {
  if (!pairs.length) return;
  active = Math.max(0, Math.min(index, pairs.length - 1));
  pairs.forEach((pair, i) => pair.classList.toggle("active", i === active));
  pairs[active].scrollIntoView({ block: "nearest" });
}

pairs.forEach((pair, index) => {
  pair.addEventListener("focusin", () => highlight(index));
  $("[data-swap]", pair).addEventListener("click", () => {
    const keep = $("[name=keep]", pair);
    const other = $("[name=other]", pair);
    [keep.value, other.value] = [other.value, keep.value];
    const [first, second] = $$(".side", pair);
    const nodes = (side) => [...side.children].slice(1);
    const moving = nodes(first);
    first.append(...nodes(second));
    second.append(...moving);
  });
});
highlight(0);

document.addEventListener("keydown", (event) => {
  if (event.ctrlKey || event.metaKey || event.altKey || typing(event.target) || $("dialog[open]")) return;
  const key = event.key.toLowerCase();
  if (key === "/") {
    const search = $("input[type=search]");
    if (search) { event.preventDefault(); search.focus(); }
    return;
  }
  if (!pairs.length || event.repeat) return;
  const pair = pairs[active];
  if (key === "j") highlight(active + 1);
  if (key === "k") highlight(active - 1);
  if (key === "m") $("button[value=merge]", pair).click();
  if (key === "d") $("button[value=different]", pair).click();
  if (key === "s") $("[data-swap]", pair).click();
});

// Fetch pictures one at a time, pausing to respect the service's limits.
const pictureButton = $("#find-pictures");
if (pictureButton) {
  let running = false;
  pictureButton.addEventListener("click", async () => {
    running = !running;
    if (!running) return;
    const token = $("meta[name=csrf]").content;
    while (running) {
      pictureButton.textContent = "Stop";
      let data;
      try {
        const response = await fetch(pictureButton.dataset.url, { method: "POST", headers: { "X-CSRF-Token": token } });
        data = await response.json();
      } catch {
        data = { error: "Could not reach the server." };
      }
      if (data.error) {
        pictureButton.textContent = data.error;
        running = false;
        return;
      }
      if (data.url) {
        $$(`img[data-item="${data.id}"]`).forEach((img) => { img.src = data.url; img.hidden = false; });
      }
      if (!data.remaining) {
        pictureButton.textContent = "Pictures done";
        pictureButton.disabled = true;
        return;
      }
      pictureButton.textContent = `Stop (${data.remaining} left)`;
      await new Promise((resolve) => setTimeout(resolve, Number(pictureButton.dataset.pause) * 1000));
    }
    pictureButton.textContent = "Find pictures";
  });
}

// Export the top of the chart as a PNG.
function loadImage(url) {
  return new Promise((resolve) => {
    if (!url) return resolve(null);
    const img = new Image();
    const done = (value) => { clearTimeout(timer); resolve(value); };
    const timer = setTimeout(() => done(null), 5000);
    img.crossOrigin = "anonymous"; // a picture that refuses this is left out, so saving still works
    img.onload = () => done(img);
    img.onerror = () => done(null);
    img.src = url;
  });
}

async function chartImage(title, edition) {
  const rows = $$("#chart-table tbody tr").slice(0, 20);
  const images = await Promise.all(rows.map((row) => {
    const img = $("img", row);
    return loadImage(img.hidden ? "" : img.src);
  }));
  const width = 800;
  const rowHeight = 64;
  const header = 120;
  const height = header + rows.length * rowHeight + 48;
  const canvas = document.createElement("canvas");
  canvas.width = width * 2;
  canvas.height = height * 2;
  const ctx = canvas.getContext("2d");
  ctx.scale(2, 2);
  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, width, height);

  const write = (text, x, y, font, color, max, align = "left") => {
    ctx.font = `${font} system-ui, sans-serif`;
    ctx.fillStyle = color;
    ctx.textAlign = align;
    let out = text;
    if (max && ctx.measureText(out).width > max) {
      const chars = [...out];
      while (chars.length && ctx.measureText(`${chars.join("")}…`).width > max) chars.pop();
      out = `${chars.join("")}…`;
    }
    ctx.fillText(out, x, y);
  };

  write(title, 32, 60, "bold 34px", "#18181b", width - 64);
  write(edition, 32, 92, "18px", "#71717a", width - 64);
  rows.forEach((row, i) => {
    const { rank, title: name, creator, move, movement } = row.dataset;
    const y = header + i * rowHeight;
    ctx.fillStyle = "#e4e4e7";
    ctx.fillRect(32, y, width - 64, 1);
    write(rank, 76, y + 40, "bold 24px", "#18181b", 0, "right");
    let x = 96;
    if (images[i]) {
      ctx.drawImage(images[i], x, y + 8, 48, 48);
      x += 64;
    }
    write(name, x, y + (creator ? 29 : 39), "600 20px", "#18181b", width - x - 120);
    if (creator) write(creator, x, y + 50, "15px", "#71717a", width - x - 120);
    const color = movement === "up" ? "#15803d" : movement === "down" ? "#dc2626" : "#71717a";
    write(move, width - 32, y + 38, "600 16px", color, 0, "right");
  });
  write("Made with The People’s Charts", 32, height - 18, "13px", "#a1a1aa");
  return new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
}

const imageButton = $("#save-image");
if (imageButton) {
  imageButton.addEventListener("click", async () => {
    const blob = await chartImage(imageButton.dataset.title, imageButton.dataset.edition);
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = "chart.png";
    link.click();
    setTimeout(() => URL.revokeObjectURL(link.href), 1000);
  });
}

// Updates: a popup when GitHub has a newer release, and the buttons in Settings.
const updateDialog = $("#update-dialog");
if (updateDialog) {
  const install = $("#update-install");
  const later = $("#update-later");
  const DAY = 24 * 60 * 60 * 1000;
  let shown = null;    // what the popup is about
  let working = false;

  const say = (title, text) => {
    $("#update-title").textContent = title;
    $("#update-text").textContent = text;
  };

  // Storage can be unavailable (private windows); then "Later" only lasts for this page.
  const snoozed = (version) => {
    try {
      const saved = JSON.parse(localStorage.getItem("update-later"));
      return saved.version === version && Date.now() < saved.until;
    } catch {
      return false;
    }
  };

  const show = (info) => {
    shown = info;
    say("Update available",
      `Version ${info.latest} is ready. You have ${info.current}.${info.blocked ? ` ${info.blocked}` : ""}`);
    $("#update-notes").textContent = info.notes;
    $("#update-notes").hidden = !info.notes;
    install.hidden = Boolean(info.blocked);
    install.disabled = false;
    install.textContent = "Install";
    later.disabled = false;
    later.textContent = "Later";
    if (!updateDialog.open) updateDialog.showModal();
  };

  const check = async (force) => {
    const response = await fetch(`/update/status${force ? "?force=1" : ""}`, { cache: "no-store" });
    return response.json();
  };

  const snooze = () => {
    if (!shown || shown.example || shown.done) return;
    try {
      localStorage.setItem("update-later", JSON.stringify({ version: shown.latest, until: Date.now() + DAY }));
    } catch { /* see snoozed() */ }
  };

  later.addEventListener("click", () => {
    snooze();
    updateDialog.close();
  });

  // The Escape key counts as "Later", except while files are being written.
  updateDialog.addEventListener("cancel", (event) => {
    if (working) event.preventDefault();
    else snooze();
  });

  install.addEventListener("click", async () => {
    if (shown.example) {
      say("This is an example", "A real update would download from GitHub and install now. Nothing was changed.");
      $("#update-notes").hidden = true;
      install.hidden = true;
      later.textContent = "Close";
      return;
    }
    working = true;
    install.disabled = later.disabled = true;
    install.textContent = "Installing…";
    let data;
    try {
      const response = await fetch("/update/install", {
        method: "POST",
        headers: { "X-CSRF-Token": $("meta[name=csrf]").content },
      });
      data = await response.json();
    } catch {
      data = { error: "The update could not be installed. Check that the app is still running and try again." };
    }
    working = false;
    later.disabled = false;
    later.textContent = "Close";
    $("#update-notes").hidden = true;
    if (data.error) {
      say("Update failed", data.error);
      install.disabled = false;
      install.textContent = "Try again";
    } else {
      shown.done = true;
      install.hidden = true;
      say("Update installed", `Close the app window (or press Ctrl+C) and start it again to use ${data.installed}.`);
    }
  });

  $("#update-check")?.addEventListener("click", async (event) => {
    const result = $("#update-result");
    event.target.disabled = true;
    result.textContent = "Checking…";
    try {
      const info = await check(true);
      if (info.error) result.textContent = info.error;
      else if (info.installed && !info.available) result.textContent = `Restart the app to use ${info.installed}.`;
      else if (info.available) {
        result.textContent = `Version ${info.latest} is available.`;
        show(info);
      } else result.textContent = "You are up to date.";
    } catch {
      result.textContent = "Could not reach the app. Is it still running?";
    }
    event.target.disabled = false;
  });

  $("#update-example")?.addEventListener("click", () => show({
    example: true,
    current: "1.1.0",
    latest: "9.9.9",
    notes: "This is what an update looks like.\n• Release notes from GitHub appear here",
  }));

  check(false)
    .then((info) => { if (info.available && !snoozed(info.latest)) show(info); })
    .catch(() => {}); // never bother anyone about a failed background check
}
