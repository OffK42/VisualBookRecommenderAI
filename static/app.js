const form = document.querySelector("#upload-form");
const input = document.querySelector("#image-input");
const dropzone = document.querySelector("#dropzone");
const preview = document.querySelector("#preview");
const previewImage = document.querySelector("#preview-image");
const previewName = document.querySelector("#preview-name");
const submitButton = document.querySelector("#submit-button");
const status = document.querySelector("#status");
const errorBox = document.querySelector("#error");
const results = document.querySelector("#results");
const photoDescription = document.querySelector("#photo-description");
const resultMessage = document.querySelector("#result-message");
const detected = document.querySelector("#detected");
const recommendations = document.querySelector("#recommendations");

const MAX_BYTES = 4 * 1024 * 1024;
const ALLOWED_TYPES = new Set(["image/jpeg", "image/png", "image/webp"]);

let selectedFile = null;
let previewUrl = null;

input.addEventListener("change", () => {
  const file = input.files && input.files[0];
  if (file) {
    selectFile(file);
  }
});

dropzone.addEventListener("dragover", (event) => {
  event.preventDefault();
  dropzone.classList.add("dragover");
});

dropzone.addEventListener("dragleave", () => {
  dropzone.classList.remove("dragover");
});

dropzone.addEventListener("drop", (event) => {
  event.preventDefault();
  dropzone.classList.remove("dragover");
  const file = event.dataTransfer && event.dataTransfer.files[0];
  if (file) {
    selectFile(file);
  }
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!selectedFile) {
    showError("Choose an image first.");
    return;
  }
  const problem = fileProblem(selectedFile);
  if (problem) {
    showError(problem);
    return;
  }

  clearError();
  results.hidden = true;
  status.hidden = false;
  submitButton.disabled = true;

  const body = new FormData();
  body.append("image", selectedFile);

  try {
    const response = await fetch("/api/recommend", { method: "POST", body });
    const payload = await response.json().catch(() => ({}));
    if (!response.ok) {
      throw new Error(errorDetail(payload) || "The request failed.");
    }
    renderResults(payload);
  } catch (error) {
    showError(error.message || "The request failed.");
  } finally {
    status.hidden = true;
    submitButton.disabled = !selectedFile;
  }
});

function selectFile(file) {
  const problem = fileProblem(file);
  selectedFile = problem ? null : file;
  submitButton.disabled = Boolean(problem) || !selectedFile;
  if (previewUrl) {
    URL.revokeObjectURL(previewUrl);
    previewUrl = null;
  }
  if (problem) {
    preview.hidden = true;
    showError(problem);
    return;
  }
  previewUrl = URL.createObjectURL(file);
  previewImage.src = previewUrl;
  previewName.textContent = file.name;
  preview.hidden = false;
  clearError();
  results.hidden = true;
}

function fileProblem(file) {
  if (!ALLOWED_TYPES.has(file.type)) {
    return "Upload a JPEG, PNG, or WebP image.";
  }
  if (file.size > MAX_BYTES) {
    return "Image must be 4 MB or smaller.";
  }
  if (file.size === 0) {
    return "The uploaded file is empty.";
  }
  return "";
}

function renderResults(payload) {
  photoDescription.textContent = payload.photo_description || "";
  photoDescription.hidden = !payload.photo_description;
  resultMessage.textContent = payload.message || "";
  resultMessage.hidden = !payload.message;

  fillCards(detected, payload.detected_books || [], false);
  fillCards(recommendations, payload.recommendations || [], true);
  results.hidden = false;
}

function fillCards(container, books, includeReason) {
  container.replaceChildren();
  if (!books.length) {
    const note = document.createElement("p");
    note.className = "empty-note";
    note.textContent = includeReason
      ? "No verified recommendations to show."
      : "No books were detected.";
    container.appendChild(note);
    return;
  }
  for (const book of books) {
    container.appendChild(bookCard(book, includeReason));
  }
}

function bookCard(book, includeReason) {
  const card = document.createElement("article");
  card.className = "card";

  const cover = document.createElement("div");
  cover.className = "cover";
  if (isSafeUrl(book.cover_url)) {
    const image = document.createElement("img");
    image.alt = book.title ? `Cover of ${book.title}` : "Book cover";
    image.src = book.cover_url;
    cover.appendChild(image);
  } else {
    cover.textContent = "No cover";
  }

  const body = document.createElement("div");
  body.className = "card-body";

  const title = document.createElement("h3");
  title.textContent = book.title || "Title not readable";
  body.appendChild(title);

  const author = document.createElement("p");
  author.className = "author";
  author.textContent = book.author || "Author not listed";
  body.appendChild(author);

  if (includeReason) {
    const reason = document.createElement("p");
    reason.className = "reason";
    reason.textContent = book.reason || "";
    body.appendChild(reason);
    if (book.based_on) {
      const basedOn = document.createElement("p");
      basedOn.className = "meta";
      basedOn.textContent = `Based on ${book.based_on}`;
      body.appendChild(basedOn);
    }
  } else if (book.visible_text) {
    const visible = document.createElement("p");
    visible.className = "meta";
    visible.textContent = book.visible_text;
    body.appendChild(visible);
  }

  if (isSafeUrl(book.open_library_url)) {
    const link = document.createElement("a");
    link.href = book.open_library_url;
    link.target = "_blank";
    link.rel = "noopener noreferrer";
    link.textContent = "View on Open Library";
    body.appendChild(link);
  }

  card.append(cover, body);
  return card;
}

function isSafeUrl(value) {
  if (typeof value !== "string") {
    return false;
  }
  try {
    const url = new URL(value);
    return url.protocol === "https:" && (
      url.hostname === "openlibrary.org" || url.hostname === "covers.openlibrary.org"
    );
  } catch (_error) {
    return false;
  }
}

function errorDetail(payload) {
  if (!payload || payload.detail == null) {
    return "";
  }
  if (typeof payload.detail === "string") {
    return payload.detail;
  }
  if (Array.isArray(payload.detail)) {
    return payload.detail.map((item) => item.msg || "Invalid request.").join(" ");
  }
  return "";
}

function showError(message) {
  errorBox.textContent = message;
  errorBox.hidden = false;
}

function clearError() {
  errorBox.textContent = "";
  errorBox.hidden = true;
}
