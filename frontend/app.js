const form = document.getElementById("review-form");
const diagramText = document.getElementById("diagram-text");
const contextInput = document.getElementById("context");
const imageInput = document.getElementById("diagram-image");
const uploadLabel = document.getElementById("upload-label");
const imagePreview = document.getElementById("image-preview");
const imageError = document.getElementById("image-error");
const reviewType = document.getElementById("review-type");
const reviewDepth = document.getElementById("review-depth");
const imageReading = document.getElementById("image-reading");
const imageText = document.getElementById("image-text");
const imageTextHelp = document.getElementById("image-text-help");
const imageModelNote = document.getElementById("image-model-note");
const imageModelText = document.getElementById("image-model-text");
const readAgainBtn = document.getElementById("read-again-btn");
const provider = document.getElementById("provider");
const providerField = document.getElementById("provider-field");
const freshField = document.getElementById("fresh-field");
const fresh = document.getElementById("fresh");
const aiModelHelp = document.getElementById("ai-model-help");
const submitBtn = document.getElementById("submit-btn");
const clearBtn = document.getElementById("clear-btn");
const statusEl = document.getElementById("status");
const results = document.getElementById("results");
const resultsBody = document.getElementById("results-body");
const uploadZone = document.querySelector(".upload");

const IMAGE_TYPES = ["image/png", "image/jpeg", "image/webp", "image/gif"];
const SVG_LONG_SIDE = 2400; // Pixels: keeps small labels readable.
// Plain-language summary of the severity rules in app/prompts/*_review.py.
const SEVERITY_MEANINGS = {
  CRITICAL: "Serious harm in normal use, or from one likely failure or attack: data is open to anyone, lost, or corrupted, or cost has no limit. Missing sign-in is always Critical. Fix it first.",
  HIGH: "One likely failure, mistake, or stolen password could stop a main flow or expose sensitive data. For cost, a main expense clearly does not fit the workload.",
  MEDIUM: "Only part of the system is affected, or something else has to go wrong first. Also used when an arrow in the diagram looks wrong. For cost, a clear saving.",
  LOW: "A minor weakness or small saving, or a detail that may only be missing from the diagram.",
};
const SEVERITIES = Object.keys(SEVERITY_MEANINGS);
const SCORE_LIMITS = { CRITICAL: 50, HIGH: 75 };
const CHECK_RESULTS = {
  issue_found: "Issue found",
  no_issue: "No issue found",
  mentioned: "Mentioned",
  not_assessed: "Not assessed",
};
const CHECK_MEANINGS = {
  issue_found: "There is a problem here. See Findings below.",
  no_issue: "The diagram or context shows this is handled.",
  mentioned: "Your input brings this up, but without AI the app cannot tell whether it is done well.",
  not_assessed: "The review could not judge this. It is neither a problem nor a pass, and does not lower the score. Usually the diagram and context do not say enough, so add the missing details and review again. It can also mean that the check does not apply, or that it needs AI and AI was off or failed.",
};
const EMPTY_RESULTS =
  '<p class="panel empty">Your review will appear here: what was understood, what was checked, and what was found.</p>';

let selectedImage = null;
let imageWasRead = false;
let imageModel = null; // The AI model that read the image, if any.
let reviewOptions = null;

function setStatus(message) {
  statusEl.textContent = message;
}

function fileToBase64(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      const result = String(reader.result || "");
      const comma = result.indexOf(",");
      resolve(comma >= 0 ? result.slice(comma + 1) : result);
    };
    reader.onerror = () => reject(new Error("Failed to read image file."));
    reader.readAsDataURL(file);
  });
}

function isSvg(file) {
  return file.type === "image/svg+xml" || /\.svg$/i.test(file.name);
}

function loadImage(url) {
  return new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = () => reject(new Error("This image could not be opened."));
    image.src = url;
  });
}

// AI models and OCR read pixels, so draw the SVG and send a PNG instead. Inside
// an <img>, an SVG cannot run scripts or load outside files.
async function svgToPngBase64(file) {
  const url = `data:image/svg+xml;base64,${await fileToBase64(file)}`;
  const image = await loadImage(url);
  const root = new DOMParser().parseFromString(await file.text(), "image/svg+xml")
    .documentElement;
  const viewBox = root.viewBox?.baseVal;
  const width = viewBox?.width || image.naturalWidth || 1600;
  const height = viewBox?.height || image.naturalHeight || 1200;
  const scale = SVG_LONG_SIDE / Math.max(width, height);

  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(width * scale));
  canvas.height = Math.max(1, Math.round(height * scale));
  const context = canvas.getContext("2d");
  context.fillStyle = "#ffffff";
  context.fillRect(0, 0, canvas.width, canvas.height);
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/png").split(",")[1];
}

function showImagePreview({ base64, mediaType, name }) {
  const preview = document.createElement("img");
  preview.src = `data:${mediaType};base64,${base64}`;
  preview.alt = "Selected architecture diagram";
  imagePreview.replaceChildren(preview);
  imagePreview.classList.remove("hidden");
  uploadLabel.textContent = name;
}

function showImageError(message) {
  imageError.textContent = message;
  imageError.classList.toggle("hidden", !message);
}

function updateSubmitLabel() {
  submitBtn.textContent =
    selectedImage && !imageWasRead ? "Read image" : "Run review";
}

function showImageReading({ image_text: text, model, reused_from: reusedFrom }) {
  imageWasRead = true;
  imageModel = model;
  showImageModelNote();
  imageText.value = text;
  imageTextHelp.textContent = model
    ? `Read by ${model}. AI often gets arrows wrong, so compare each connection with your image and fix any mistakes. The review uses this text, not the image.`
    : "Read by local OCR, which finds words but not arrows. Add the connections, one per line, such as Client -> API Gateway. The review uses this text, not the image.";
  if (reusedFrom) {
    imageTextHelp.textContent += ` This image was already read on ${new Date(reusedFrom).toLocaleString()}, so that result is shown again.`;
  }
  imageReading.classList.remove("hidden");
  updateSubmitLabel();
  imageText.focus({ preventScroll: true });
  imageReading.scrollIntoView({ block: "center" });
}

function clearImage() {
  selectedImage = null;
  imageWasRead = false;
  imageModel = null;
  showImageModelNote();
  imageText.value = "";
  imageReading.classList.add("hidden");
  updateSubmitLabel();
  imageInput.value = "";
  imagePreview.classList.add("hidden");
  imagePreview.replaceChildren();
  uploadLabel.textContent = "Choose an image or drop it here";
  showImageError("");
}

async function handleImageFile(file) {
  if (!file) {
    clearImage();
    return;
  }
  clearImage();
  const svg = isSvg(file);
  if (!svg && !IMAGE_TYPES.includes(file.type)) {
    showImageError(`${file.name} is not a supported image type.`);
    return;
  }

  submitBtn.disabled = true;
  try {
    const image = {
      base64: svg ? await svgToPngBase64(file) : await fileToBase64(file),
      mediaType: svg ? "image/png" : file.type,
      name: file.name,
    };
    selectedImage = image;
    showImagePreview(image);
    updateSubmitLabel();
  } catch (error) {
    showImageError(`${file.name} could not be opened. Try exporting it as PNG.`);
  } finally {
    submitBtn.disabled = false;
  }
}

imageInput.addEventListener("change", async (event) => {
  const file = event.target.files?.[0];
  await handleImageFile(file);
});

["dragenter", "dragover"].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.add("dragover");
  });
});

["dragleave", "drop"].forEach((eventName) => {
  uploadZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    uploadZone.classList.remove("dragover");
  });
});

uploadZone.addEventListener("drop", async (event) => {
  const file = event.dataTransfer?.files?.[0];
  await handleImageFile(file);
});

clearBtn.addEventListener("click", () => {
  form.reset();
  showModel();
  clearImage();
  resultsBody.innerHTML = EMPTY_RESULTS;
  setStatus("");
});

function escapeHtml(value) {
  return String(value)
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function capitalize(value) {
  const text = String(value);
  return text.charAt(0).toUpperCase() + text.slice(1).toLowerCase();
}

function specialistName(specialist) {
  return specialist === "cost" ? "Cost risks" : capitalize(specialist);
}

function renderTally(findings) {
  const badges = SEVERITIES.map((severity) => {
    const count = findings.filter((finding) => finding.severity === severity).length;
    return count
      ? `<span class="badge ${severity}">${count} ${severity.toLowerCase()}</span>`
      : "";
  }).join("");
  return badges ? `<div class="tally">${badges}</div>` : "";
}

function renderGuide(title, entries, note = "") {
  const rows = entries.map(
    ([name, label, meaning]) => `
        <div>
          <dt><span class="badge ${name}">${escapeHtml(label)}</span></dt>
          <dd>${escapeHtml(meaning)}</dd>
        </div>`
  );
  return `
    <details class="guide" open>
      <summary>${title}</summary>
      <dl>${rows.join("")}</dl>
      ${note ? `<p>${note}</p>` : ""}
    </details>`;
}

function renderSeverityGuide() {
  return renderGuide(
    "What the severity levels mean",
    SEVERITIES.map((name) => [name, capitalize(name), SEVERITY_MEANINGS[name]]),
    "Each reviewer starts at 100 and loses points for every finding: 10 for Critical, 7.5 for High, 5 for Medium, and 2.5 for Low. The overall score is their average. Any Critical finding limits the score to 50, and any High finding limits it to 75."
  );
}

function renderCheckGuide(checks) {
  const shown = Object.keys(CHECK_MEANINGS).filter((name) =>
    checks.some((check) => check.result === name)
  );
  return renderGuide(
    "What these results mean",
    shown.map((name) => [name, CHECK_RESULTS[name], CHECK_MEANINGS[name]])
  );
}

function renderChecks(checks) {
  if (!checks.length) return "";

  const groups = new Map();
  for (const check of checks) {
    if (!groups.has(check.specialist)) groups.set(check.specialist, []);
    groups.get(check.specialist).push(check);
  }
  const sections = [...groups].map(
    ([specialist, items]) => `
      <div class="check-group">
        <h4>${escapeHtml(specialistName(specialist))}</h4>
        <ul>
          ${items
            .map(
              (check) => `
            <li>
              <div>
                <strong>${escapeHtml(check.area)}</strong>
                <p>${escapeHtml(check.looked_for)}</p>
              </div>
              <span class="badge ${escapeHtml(check.result)}">${escapeHtml(
                CHECK_RESULTS[check.result] || check.result
              )}</span>
            </li>`
            )
            .join("")}
        </ul>
      </div>`
  );

  return `
    <div class="section">
      <h3>What it looked for</h3>
      ${renderCheckGuide(checks)}
      <div class="check-groups">${sections.join("")}</div>
    </div>`;
}

function renderOverview(overview) {
  if (!overview) return "";
  return `
    <div class="explain">
      <div>
        <h3>What it understood</h3>
        <p>${escapeHtml(overview.understanding)}</p>
      </div>
      <div>
        <h3>How it reviewed</h3>
        <ol class="steps">
          ${overview.approach.map((step) => `<li>${escapeHtml(step)}</li>`).join("")}
        </ol>
      </div>
    </div>
    ${renderChecks(overview.checks)}
    <div class="conclusion">
      <h3>What it concluded</h3>
      <p>${escapeHtml(overview.conclusion)}</p>
    </div>`;
}

function renderStandards(ids, standards) {
  const cited = standards.filter((standard) => (ids || []).includes(standard.id));
  if (!cited.length) return "";
  const items = cited.map((standard) => {
    const sources = standard.sources
      .map(
        (source) =>
          `<a href="${escapeHtml(source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(
            source.framework
          )}: ${escapeHtml(source.ref)}</a>`
      )
      .join("");
    return `<li><span>${escapeHtml(standard.id)} ${escapeHtml(standard.title)}</span>${sources}</li>`;
  });
  return `<ul class="standards" aria-label="Standards">${items.join("")}</ul>`;
}

function renderFindings(findings, standards) {
  if (!findings.length) return "";
  return `
    <div class="findings-heading">
      <h2>Findings</h2>
      <button type="button" class="ghost" id="download-findings">Download CSV</button>
    </div>
    <div class="next-steps">
      <p>Check each finding yourself:</p>
      <ul>
        <li><strong>False alarm?</strong> Download the CSV and mark it in your own report. If the diagram left something out, add it to the context and review again.</li>
        <li><strong>Real problem?</strong> Fix the architecture, update the diagram, and review again.</li>
      </ul>
    </div>
    ${renderSeverityGuide()}
    <div class="findings">
      ${findings
        .map(
          (finding) => `
        <article class="panel finding">
          <div class="finding-top">
            <span class="badge ${escapeHtml(finding.severity)}">${escapeHtml(
              capitalize(finding.severity)
            )} severity</span>
            <span>${escapeHtml(finding.category === "Cost" ? "Cost risk" : finding.category)}</span>
          </div>
          <h3>${escapeHtml(finding.issue)}</h3>
          <dl>
            <div><dt>Impact</dt><dd>${escapeHtml(finding.impact)}</dd></div>
            <div><dt>Recommendation</dt><dd>${escapeHtml(finding.recommendation)}</dd></div>
          </dl>
          ${renderStandards(finding.standards, standards)}
        </article>`
        )
        .join("")}
    </div>`;
}

function renderModel(overview) {
  if (!overview) return "";
  const label = {
    llm: "Reviewed by",
    rules: "No AI model was used. Reviewed with keyword rules.",
    none: escapeHtml(overview.conclusion),
  }[overview.review_method];
  const model = overview.model ? ` <code>${escapeHtml(overview.model)}</code>` : "";
  const skipped = (overview.not_assessed || []).map(specialistName).join(", ");
  const gap = skipped && overview.review_method !== "none" ? ` Not assessed: ${escapeHtml(skipped)}.` : "";
  const stop = gap && overview.review_method === "llm" ? "." : "";
  return `<p class="model">${label}${model}${stop}${gap}</p>`;
}

function renderReuse(overview) {
  if (!overview?.reused_answers) return "";
  const when = new Date(overview.reused_from).toLocaleString();
  const all = overview.reused_answers === overview.ai_answers;
  const text = all
    ? `<strong>Repeated result.</strong> This input was already reviewed on ${escapeHtml(when)}, so no new AI calls were made.`
    : `<strong>Partly repeated.</strong> ${escapeHtml(overview.reused_answers)} of ${escapeHtml(overview.ai_answers)} AI answers were reused, the oldest from ${escapeHtml(when)}.`;
  return `<p class="reuse">${text} To ask AI again, tick “Fresh review only” and run the review.</p>`;
}

function renderScoreLimit(score, findings) {
  const worst = SEVERITIES.find((severity) =>
    findings.some((finding) => finding.severity === severity)
  );
  if (!(worst in SCORE_LIMITS) || score !== SCORE_LIMITS[worst]) return "";
  return `<p class="model">Limited to ${SCORE_LIMITS[worst]} because of a ${capitalize(worst)} finding.</p>`;
}

function renderReview(data) {
  // Full reviews return overall_score; single-specialist reviews return score.
  const score = data.overall_score ?? data.score;
  const findings = data.findings || [];
  const assessed = score !== null && score !== undefined;
  const title = !assessed
    ? "No score for this review"
    : findings.length
    ? `${findings.length} ${findings.length === 1 ? "finding" : "findings"} to look at`
    : "No findings";

  return `
    <div class="panel report">
      <div class="verdict">
        ${
          assessed
            ? `<p class="score">${escapeHtml(score)}<small> / 100</small></p>`
            : '<p class="score unscored">Not assessed</p>'
        }
        <div>
          <h2>${title}</h2>
          ${renderTally(findings)}
          ${renderScoreLimit(score, findings)}
          ${renderModel(data.overview)}
        </div>
      </div>
      ${renderReuse(data.overview)}
      ${renderOverview(data.overview)}
    </div>
    ${renderFindings(findings, data.overview?.standards || [])}
    <p class="disclaimer">
      This is a first-pass review. Have a person check anything security-critical.
    </p>`;
}

function renderError(payload) {
  if (payload?.detail?.validation) {
    const reasons = (payload.detail.validation.reasons || [])
      .map((reason) => `<li>${escapeHtml(reason)}</li>`)
      .join("");
    return `
      <div class="panel error">
        <strong>${escapeHtml(payload.detail.message || "Validation failed")}</strong>
        <p>Validation score: ${escapeHtml(payload.detail.validation.score)}</p>
        <ul>${reasons}</ul>
      </div>
    `;
  }

  const message =
    typeof payload?.detail === "string"
      ? payload.detail
      : payload?.detail
        ? JSON.stringify(payload.detail)
        : payload?.message || "Request failed.";

  return `<div class="panel error">${escapeHtml(message)}</div>`;
}

function selectedModel() {
  const chosen = reviewOptions?.providers.find((item) => item.id === provider.value);
  return chosen?.models[reviewDepth.value];
}

// An image is read once, so a later change of provider or depth does not reread it.
function showImageModelNote() {
  const model = selectedModel();
  const differs = Boolean(imageModel && model && model !== imageModel);
  imageModelNote.classList.toggle("hidden", !differs);
  imageModelText.textContent = differs
    ? `${imageModel} read this image, but ${model} will do the review. To have ${model} read the image too, read it again. This replaces the text below, including your corrections.`
    : "";
}

function showModel() {
  if (!reviewOptions) return;
  showImageModelNote();
  const chosen = selectedModel();
  const model = chosen
    ? `Uses ${chosen}, which also reads your image.`
    : "AI review is off, so simple rules are used.";
  aiModelHelp.textContent = model;
}

// The server lists only providers that have an API key, and none when AI is off.
async function loadOptions() {
  try {
    const response = await fetch("/api/v1/reviews/options");
    if (!response.ok) return;
    reviewOptions = await response.json();
    provider.replaceChildren(
      ...reviewOptions.providers.map((item) => new Option(item.name, item.id))
    );
    for (const field of [providerField, freshField]) {
      field.classList.toggle("hidden", !reviewOptions.providers.length);
    }
    showModel();
  } catch (error) {
    // Without a choice, the server uses its default provider.
  }
}

provider.addEventListener("change", showModel);
reviewDepth.addEventListener("change", showModel);
readAgainBtn.addEventListener("click", () => {
  if (!submitBtn.disabled) readImage();
});

async function readImage() {
  const image = selectedImage;
  submitBtn.disabled = true;
  setStatus("Reading your image...");
  try {
    const response = await fetch("/api/v1/reviews/read-image", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        diagram_image_base64: image.base64,
        review_depth: reviewDepth.value,
        provider: provider.value || undefined,
        fresh: fresh.checked,
      }),
    });
    const data = await response.json();
    if (image !== selectedImage) return; // Changed or cleared while reading.
    if (!response.ok) {
      setStatus("This image could not be read.");
      resultsBody.innerHTML = renderError(data);
      return;
    }
    showImageReading(data);
    setStatus("Check the text, then run the review.");
  } catch (error) {
    setStatus("The image could not be read.");
    resultsBody.innerHTML = `<div class="panel error">${escapeHtml(error.message)}</div>`;
  } finally {
    submitBtn.disabled = false;
  }
}

form.addEventListener("submit", async (event) => {
  event.preventDefault();

  const text = diagramText.value.trim();
  if (!text && !selectedImage) {
    setStatus("Add diagram text and/or an image.");
    resultsBody.innerHTML =
      '<div class="panel error">Provide diagram text and/or upload an architecture image.</div>';
    return;
  }

  if (selectedImage && !imageWasRead) {
    await readImage();
    return;
  }
  if (selectedImage && !text && !imageText.value.trim()) {
    setStatus("Add the text from your image.");
    imageText.focus();
    return;
  }

  const endpoint = `/api/v1/reviews/${reviewType.value}`;
  const body = { review_depth: reviewDepth.value, fresh: fresh.checked };
  if (provider.value) body.provider = provider.value;

  if (text) body.diagram_text = text;
  if (contextInput.value.trim()) body.context = contextInput.value.trim();
  if (selectedImage && imageText.value.trim()) {
    body.image_text = imageText.value.trim();
  }

  submitBtn.disabled = true;
  setStatus("Reviewing your design...");
  resultsBody.innerHTML = '<p class="panel empty">Reviewing your design...</p>';

  try {
    const response = await fetch(endpoint, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });

    const data = await response.json();
    if (!response.ok) {
      setStatus("This input could not be reviewed.");
      resultsBody.innerHTML = renderError(data);
      return;
    }

    setStatus("Review complete.");
    resultsBody.innerHTML = renderReview(data);
    document
      .getElementById("download-findings")
      ?.addEventListener("click", () => downloadFindings(data.findings));
    results.focus({ preventScroll: true });
    results.scrollIntoView({ block: "start" });
  } catch (error) {
    setStatus("The review request failed.");
    resultsBody.innerHTML = `<div class="panel error">${escapeHtml(error.message)}</div>`;
  } finally {
    submitBtn.disabled = false;
  }
});

resultsBody.innerHTML = EMPTY_RESULTS;
loadOptions();
