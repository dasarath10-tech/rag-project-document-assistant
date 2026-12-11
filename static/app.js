const fileInput = document.querySelector("#file-input");
const indexFilesButton = document.querySelector("#index-files");
const libraryNotice = document.querySelector("#library-notice");
const documentList = document.querySelector("#document-list");
const clearLibraryButton = document.querySelector("#clear-library");
const conversation = document.querySelector("#conversation");
const chatForm = document.querySelector("#chat-form");
const questionInput = document.querySelector("#question");
const sendButton = document.querySelector("#send-button");
const exportButton = document.querySelector("#export-chat");
const suggestions = document.querySelector("#suggestions");
const accountName = encodeURIComponent(window.localRagUsername || "anonymous");
const historyKey = `local-rag-conversations:${accountName}`;
const activeKey = `local-rag-active-conversation:${accountName}`;

function createConversation(title = "New conversation") {
  return {
    id: `chat-${Date.now()}-${Math.random().toString(16).slice(2)}`,
    title,
    messages: [],
    updatedAt: Date.now(),
  };
}

let conversations = [];
let activeConversationId = null;

try {
  const saved = JSON.parse(localStorage.getItem(historyKey) || "[]");
  if (Array.isArray(saved)) conversations = saved;
} catch {
  localStorage.removeItem(historyKey);
}

if (!conversations.length) {
  conversations = [createConversation()];
}

const savedActiveId = localStorage.getItem(activeKey);
activeConversationId = conversations.some((chat) => chat.id === savedActiveId)
  ? savedActiveId
  : conversations[0].id;

let currentConversation = () =>
  conversations.find((chat) => chat.id === activeConversationId) || conversations[0];
let messages = currentConversation().messages;

function showNotice(message, isError = false) {
  libraryNotice.textContent = message;
  libraryNotice.classList.toggle("is-error", isError);
}

async function requestJson(url, options = {}) {
  const response = await fetch(url, options);
  let data;
  try {
    data = await response.json();
  } catch {
    throw new Error(`The server returned an invalid response (${response.status}).`);
  }
  if (!response.ok) throw new Error(data.error || `Request failed (${response.status}).`);
  return data;
}

function addSourceList(container, sources) {
  if (!sources.length) return;
  const list = document.createElement("div");
  list.className = "source-list";
  for (const source of sources) {
    const details = document.createElement("details");
    details.className = "source-card";
    const summary = document.createElement("summary");
    summary.textContent = source.source;
    const score = document.createElement("span");
    score.className = "source-score";
    score.textContent = `relevance ${Number(source.score).toFixed(3)}`;
    summary.append(score);
    const text = document.createElement("p");
    text.textContent = source.text;
    details.append(summary, text);
    list.append(details);
  }
  container.append(list);
}

function renderMessage(message) {
  const article = document.createElement("article");
  article.className = `message ${message.role}`;
  const avatar = document.createElement("span");
  avatar.className = "message-avatar";
  avatar.setAttribute("aria-hidden", "true");
  avatar.textContent = message.role === "assistant" ? "✳" : "Y";
  const body = document.createElement("div");
  body.className = "message-body";
  const role = document.createElement("p");
  role.className = "message-role";
  role.textContent = message.role === "assistant" ? "Local assistant" : "You";
  const text = document.createElement("p");
  text.className = "message-text";
  text.textContent =
    typeof message.content === "string" && message.content.trim()
      ? message.content
      : "I couldn't generate a complete answer from the indexed documents.";
  body.append(role, text);
  addSourceList(body, message.sources || []);
  if (message.role === "assistant") {
    const downloadButton = document.createElement("button");
    downloadButton.className = "download-answer";
    downloadButton.type = "button";
    downloadButton.textContent = "Download answer";
    downloadButton.addEventListener("click", () => downloadAnswer(message));
    body.append(downloadButton);
  }
  article.append(avatar, body);
  conversation.append(article);
}

function downloadAnswer(message) {
  const sourceLines = (message.sources || []).map((source) => {
    const pageNumbers = [...source.text.matchAll(/\[Page (\d+)\]/g)]
      .map((match) => match[1]);
    const pages = [...new Set(pageNumbers)];
    return `- ${source.source}${pages.length ? `, page${pages.length > 1 ? "s" : ""} ${pages.join(", ")}` : ""}`;
  });
  const content = [
    message.content,
    sourceLines.length ? `\n\nSources:\n${sourceLines.join("\n")}` : "",
  ].join("");
  const exportFile = new Blob([content], { type: "text/markdown" });
  const url = URL.createObjectURL(exportFile);
  const link = document.createElement("a");
  link.href = url;
  link.download = `document-answer-${new Date().toISOString().replaceAll(":", "-")}.md`;
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function saveMessages() {
  currentConversation().messages = messages;
  currentConversation().updatedAt = Date.now();
  localStorage.setItem(historyKey, JSON.stringify(conversations));
  localStorage.setItem(activeKey, activeConversationId);
  renderConversationList();
}

function conversationTitle(chat) {
  const firstUser = chat.messages.find((message) => message.role === "user");
  if (!firstUser) return chat.title || "New conversation";
  const title = firstUser.content.trim().replace(/\s+/g, " ");
  return title.length > 42 ? `${title.slice(0, 42)}…` : title;
}

function renderConversationList() {
  const list = document.querySelector("#conversation-list");
  list.replaceChildren();
  const ordered = [...conversations].sort((a, b) => b.updatedAt - a.updatedAt);

  for (const chat of ordered) {
    const item = document.createElement("div");
    item.className = `conversation-list-item${chat.id === activeConversationId ? " active" : ""}`;

    const select = document.createElement("button");
    select.className = "conversation-select";
    select.type = "button";
    select.textContent = conversationTitle(chat);
    select.addEventListener("click", () => switchConversation(chat.id));

    const remove = document.createElement("button");
    remove.className = "conversation-delete";
    remove.type = "button";
    remove.textContent = "×";
    remove.setAttribute("aria-label", `Delete ${conversationTitle(chat)}`);
    remove.addEventListener("click", () => deleteConversation(chat.id));

    item.append(select, remove);
    list.append(item);
  }
}

function switchConversation(id) {
  activeConversationId = id;
  messages = currentConversation().messages;
  localStorage.setItem(activeKey, id);
  renderConversationList();
  renderConversation();
  questionInput.focus();
}

function createNewConversation() {
  const chat = createConversation();
  conversations.push(chat);
  activeConversationId = chat.id;
  messages = chat.messages;
  localStorage.setItem(activeKey, activeConversationId);
  saveMessages();
  renderConversation();
  questionInput.focus();
}

function deleteConversation(id) {
  if (conversations.length === 1) {
    conversations = [createConversation()];
  } else {
    conversations = conversations.filter((chat) => chat.id !== id);
  }
  if (!conversations.some((chat) => chat.id === activeConversationId)) {
    activeConversationId = conversations[0].id;
  }
  messages = currentConversation().messages;
  saveMessages();
  renderConversation();
}

function renderConversation() {
  conversation.replaceChildren();
  if (!messages.length) {
    const empty = document.createElement("p");
    empty.className = "empty-chat";
    empty.textContent = "Your conversation will appear here. Ask a question to get started.";
    conversation.append(empty);
  } else {
    messages.forEach(renderMessage);
  }
  exportButton.disabled = messages.length === 0;
  suggestions.hidden = messages.length > 0;
  conversation.scrollTop = conversation.scrollHeight;
}

async function refreshState() {
  const state = await requestJson("/api/state");
  document.querySelector("#document-count").textContent = state.document_count;
  document.querySelector("#stat-documents").textContent = state.document_count;
  document.querySelector("#stat-passages").textContent = state.passage_count;
  documentList.replaceChildren();

  for (const documentInfo of state.documents) {
    const card = document.createElement("article");
    card.className = "document-card";
    const top = document.createElement("div");
    top.className = "document-card-top";
    const name = document.createElement("span");
    name.className = "document-name";
    name.title = documentInfo.source;
    name.textContent = documentInfo.source;
    const removeButton = document.createElement("button");
    removeButton.className = "remove-document";
    removeButton.type = "button";
    removeButton.textContent = "Remove";
    removeButton.setAttribute("aria-label", `Remove ${documentInfo.source}`);
    removeButton.addEventListener("click", async () => {
      try {
        await requestJson(`/api/documents/${encodeURIComponent(documentInfo.source)}`, { method: "DELETE" });
        showNotice(`Removed ${documentInfo.source}.`);
        await refreshState();
      } catch (error) {
        showNotice(error.message, true);
      }
    });
    const meta = document.createElement("p");
    meta.className = "document-meta";
    meta.textContent = `${documentInfo.passage_count} indexed passages`;
    const preview = document.createElement("details");
    preview.className = "source-card document-preview";
    const previewHeading = document.createElement("summary");
    previewHeading.textContent = "Preview text";
    const previewText = document.createElement("p");
    previewText.textContent = documentInfo.preview;
    preview.append(previewHeading, previewText);
    top.append(name, removeButton);
    card.append(top, meta, preview);
    documentList.append(card);
  }

  clearLibraryButton.hidden = state.document_count === 0;
}

function setBusy(isBusy) {
  sendButton.disabled = isBusy;
  questionInput.disabled = isBusy;
  sendButton.querySelector("span").textContent = isBusy ? "…" : "↑";
}

async function sendQuestion(prompt) {
  const cleanPrompt = prompt.trim();
  if (!cleanPrompt) return;

  messages.push({ role: "user", content: cleanPrompt, sources: [] });
  saveMessages();
  renderConversation();
  suggestions.hidden = true;
  questionInput.value = "";
  questionInput.style.height = "auto";
  setBusy(true);

  const waiting = document.createElement("article");
  waiting.className = "message assistant";
  waiting.id = "assistant-waiting";
  const waitingAvatar = document.createElement("span");
  waitingAvatar.className = "message-avatar";
  waitingAvatar.textContent = "✳";
  const waitingText = document.createElement("span");
  waitingText.className = "typing";
  waitingText.textContent = "Searching your documents…";
  waiting.append(waitingAvatar, waitingText);
  conversation.append(waiting);
  conversation.scrollTop = conversation.scrollHeight;

  try {
    const data = await requestJson("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ prompt: cleanPrompt }),
    });
    messages.push({ role: "assistant", content: data.answer, sources: data.sources || [] });
  } catch (error) {
    messages.push({ role: "assistant", content: error.message, sources: [] });
  } finally {
    waiting.remove();
    saveMessages();
    renderConversation();
    setBusy(false);
    questionInput.focus();
  }
}

fileInput.addEventListener("change", () => {
  indexFilesButton.disabled = fileInput.files.length === 0;
  indexFilesButton.textContent = fileInput.files.length
    ? `Index ${fileInput.files.length} selected ${fileInput.files.length === 1 ? "file" : "files"}`
    : "Index selected files";
});

indexFilesButton.addEventListener("click", async () => {
  if (!fileInput.files.length) return;
  indexFilesButton.disabled = true;
  showNotice("Reading and indexing your files…");
  try {
    const formData = new FormData();
    for (const file of fileInput.files) formData.append("files", file);
    const result = await requestJson("/api/index", { method: "POST", body: formData });
    showNotice(result.message);
    fileInput.value = "";
    indexFilesButton.textContent = "Index selected files";
    await refreshState();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    indexFilesButton.disabled = fileInput.files.length === 0;
  }
});

clearLibraryButton.addEventListener("click", async () => {
  if (!window.confirm("Remove all indexed passages from your temporary knowledge base?")) return;
  try {
    const result = await requestJson("/api/documents", { method: "DELETE" });
    showNotice(result.message);
    await refreshState();
  } catch (error) {
    showNotice(error.message, true);
  }
});

chatForm.addEventListener("submit", (event) => {
  event.preventDefault();
  sendQuestion(questionInput.value);
});

questionInput.addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey) {
    event.preventDefault();
    chatForm.requestSubmit();
  }
});

questionInput.addEventListener("input", () => {
  questionInput.style.height = "auto";
  questionInput.style.height = `${Math.min(questionInput.scrollHeight, 110)}px`;
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => sendQuestion(button.dataset.prompt));
});

document.querySelector("#clear-chat").addEventListener("click", () => {
  messages = [];
  saveMessages();
  renderConversation();
});

document.querySelector("#new-chat").addEventListener("click", createNewConversation);

exportButton.addEventListener("click", () => {
  const exportFile = new Blob([JSON.stringify(messages, null, 2)], { type: "application/json" });
  const url = URL.createObjectURL(exportFile);
  const link = document.createElement("a");
  link.href = url;
  link.download = "local-rag-conversation.json";
  link.click();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
});

renderConversation();
renderConversationList();
refreshState().catch((error) => showNotice(error.message, true));
