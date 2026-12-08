/*
 * Chat widget: sends the guest's messages to /api/chat and shows the agent's replies.
 *
 * Stored in the browser (localStorage):
 *   hart.guestId            one id per browser, saved with every chat session
 *   hart.session.<agentId>  the open conversation, so it survives page reloads
 */
(() => {
  "use strict";

  const root = document.getElementById("chatbot");
  if (!root) return;

  const agent = {
    id: Number(root.dataset.agentId),
    name: root.dataset.agentName,
    hotel: root.dataset.hotelName,
  };
  const SESSION_KEY = `hart.session.${agent.id}`;
  // Shown under the greeting of a new chat; one click asks the question.
  const SUGGESTED_QUESTIONS = [
    "What room types do you have?",
    "What are the check-in and check-out times?",
    "What dining options do you have?",
  ];

  const launcher = root.querySelector(".chat-launcher");
  const panel = root.querySelector(".chat-panel");
  const messageList = root.querySelector(".chat-messages");
  const form = root.querySelector(".chat-form");
  const input = form.querySelector("textarea");
  const sendButton = form.querySelector(".chat-send");

  const guestId = getOrCreateGuestId();
  let sessionId = localStorage.getItem(SESSION_KEY);
  let historyLoaded = false;
  let busy = false;

  // ---------- Events ----------
  document.querySelectorAll("[data-chat-open]").forEach((el) => el.addEventListener("click", openChat));
  // Question buttons on the page: open the chat and ask that question.
  document.querySelectorAll("[data-chat-ask]").forEach((el) => {
    el.addEventListener("click", () => ask(el.dataset.chatAsk));
  });
  root.querySelector("[data-chat-close]").addEventListener("click", closeChat);
  root.querySelector("[data-chat-reset]").addEventListener("click", startNewChat);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    sendMessage();
  });
  input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey) {   // Enter sends, Shift+Enter = new line
      event.preventDefault();
      sendMessage();
    }
  });
  input.addEventListener("input", resizeInput);

  // ---------- Open / close ----------
  async function openChat() {
    panel.hidden = false;
    launcher.hidden = true;
    input.focus();
    if (!historyLoaded) {
      historyLoaded = true;
      await loadHistory();
    }
  }

  function closeChat() {
    panel.hidden = true;
    launcher.hidden = false;
  }

  function startNewChat() {
    sessionId = null;
    localStorage.removeItem(SESSION_KEY);
    messageList.replaceChildren();
    showGreeting();
    showSuggestions();
    input.focus();
  }

  async function ask(question) {
    await openChat();
    if (busy) return;   // still waiting for a reply: leave the guest's text box alone
    input.value = question;
    sendMessage();
  }

  // ---------- Server calls ----------
  async function loadHistory() {
    showGreeting();
    if (sessionId) await addSavedMessages();
    if (messageList.childElementCount === 1) showSuggestions();   // only the greeting so far
  }

  async function addSavedMessages() {
    try {
      const response = await fetch(`/api/sessions/${encodeURIComponent(sessionId)}/messages`);
      if (response.status === 404) return forgetSession();
      if (!response.ok) return;
      const data = await response.json();
      data.messages.forEach((m) => addMessage(m.role, m.content));
    } catch {
      // Offline or server down: the guest can still type; sendMessage shows the error.
    }
  }

  async function sendMessage() {
    const text = input.value.trim();
    if (!text || busy) return;

    setBusy(true);
    messageList.querySelector(".chat-suggestions")?.remove();
    addMessage("user", text);
    input.value = "";
    resizeInput();
    const typing = showTyping();

    try {
      const response = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ agent_id: agent.id, message: text, session_id: sessionId, guest_id: guestId }),
      });
      const data = await response.json().catch(() => ({}));
      if (!response.ok) throw new Error(data.error || "Something went wrong. Please try again.");

      sessionId = data.session_id;
      localStorage.setItem(SESSION_KEY, sessionId);
      addMessage("assistant", data.reply);
    } catch (error) {
      const offline = error instanceof TypeError;   // fetch() itself failed: no connection
      addMessage("error", offline ? "Can't reach the server. Check your connection and try again." : error.message);
    } finally {
      typing.remove();
      setBusy(false);
      input.focus();
    }
  }

  function forgetSession() {
    sessionId = null;
    localStorage.removeItem(SESSION_KEY);
  }

  // ---------- Rendering ----------
  function showGreeting() {
    addMessage("assistant", `Hi! I'm ${agent.name} from ${agent.hotel}. How can I help you today?`);
  }

  function addMessage(role, text) {
    const bubble = document.createElement("div");
    bubble.className = `chat-msg chat-msg--${role}`;
    if (role === "assistant") {
      bubble.innerHTML = formatReply(text);
    } else {
      bubble.textContent = text;
    }
    messageList.append(bubble);
    scrollToBottom();
    return bubble;
  }

  function showSuggestions() {
    const list = document.createElement("div");
    list.className = "chat-suggestions";
    SUGGESTED_QUESTIONS.forEach((question) => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "chat-suggestion";
      button.textContent = question;
      button.addEventListener("click", () => ask(question));
      list.append(button);
    });
    messageList.append(list);
    scrollToBottom();
  }

  function showTyping() {
    const bubble = addMessage("assistant", "");
    bubble.classList.add("chat-typing");
    bubble.setAttribute("aria-label", `${agent.name} is typing`);
    bubble.innerHTML = "<span></span><span></span><span></span>";
    scrollToBottom();
    return bubble;
  }

  /**
   * Escape all HTML, then add back only: **bold** as <strong>, and emails and phone numbers as links.
   * The patterns match escaped text, so they can never let a tag through.
   */
  function formatReply(text) {
    const escaped = text.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
    return escaped
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      // Emails and phone numbers in one pass, so digits inside an email never become a phone link.
      .replace(/([\w.+-]+@[\w-]+(?:\.[\w-]+)+)|(\+?\d[\d -]{7,}\d)/g, (match, email) => {
        if (email) return `<a href="mailto:${email}">${email}</a>`;
        // A phone number has 10+ digits; "4500 - 6000" is a range of prices, not a number to call.
        const digits = match.replace(/\D/g, "");
        if (digits.length < 10 || match.includes(" - ")) return match;
        return `<a href="tel:${match.startsWith("+") ? "+" : ""}${digits}">${match}</a>`;
      });
  }

  function setBusy(value) {
    busy = value;
    sendButton.disabled = value;
  }

  /** Grow the text box with its content (up to the CSS max-height, then scroll). */
  function resizeInput() {
    input.style.height = "auto";
    const borders = input.offsetHeight - input.clientHeight;
    input.style.height = `${input.scrollHeight + borders}px`;
    input.style.overflowY = input.scrollHeight > input.clientHeight ? "auto" : "hidden";
  }

  function scrollToBottom() {
    messageList.scrollTop = messageList.scrollHeight;
  }

  // ---------- Guest id ----------
  function getOrCreateGuestId() {
    let id = localStorage.getItem("hart.guestId");
    if (!id) {
      id = `web-${randomId()}`;
      localStorage.setItem("hart.guestId", id);
    }
    return id;
  }

  function randomId() {
    if (crypto.randomUUID) return crypto.randomUUID();   // needs https or localhost
    return Array.from(crypto.getRandomValues(new Uint8Array(16)), (b) => b.toString(16).padStart(2, "0")).join("");
  }
})();
