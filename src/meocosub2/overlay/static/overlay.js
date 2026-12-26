(() => {
  const plate = document.getElementById("plate");
  const line = document.getElementById("line");
  const token = window.__MEOWCAL__?.token || "";
  const { setPreference, t } = window.MeowcalI18n;
  setPreference(window.__MEOWCAL__?.uiLanguage);

  function withToken(path) {
    return token ? `${path}?token=${encodeURIComponent(token)}` : path;
  }

  /** Whether the text needs a light edge rather than a dark one to stand out. */
  function isDark(element) {
    const [red, green, blue] = getComputedStyle(element)
      .color.match(/[\d.]+/g)
      .map(Number);
    return red + green + blue < 382;
  }

  function applyStyle(style) {
    if (!style) return;
    const root = document.documentElement.style;
    if (style.fontSize) root.setProperty("--plate-font-size", `${style.fontSize}px`);
    if (style.fontFamily) root.setProperty("--plate-font", `"${style.fontFamily}"`);
    if (style.textColor) {
      root.setProperty("--plate-color", style.textColor);
      root.setProperty("--plate-shadow", isDark(plate) ? "0 0 8px rgba(255, 255, 255, 0.6)" : "");
    }
    if (style.bgColor) root.setProperty("--plate-bg", style.bgColor);
    if (style.radiusPx != null) root.setProperty("--plate-radius", `${style.radiusPx}px`);
    if (style.paddingPx != null) root.setProperty("--plate-padding", `${style.paddingPx}px`);
    if (style.animationMs != null) root.setProperty("--plate-fade", `${style.animationMs}ms`);
  }

  // The shell sizes the window for two lines at the default font. Only the page
  // knows what this line, at this font size, actually came to.
  function fitWindow() {
    const invoke = window.__TAURI__?.core?.invoke ?? window.__TAURI__?.invoke;
    if (!invoke) return;
    if (plate.classList.contains("is-empty")) {
      void invoke("fit_overlay");
      return;
    }
    const { width, height } = plate.getBoundingClientRect();
    if (height) {
      void invoke("fit_overlay", { widthCss: Math.ceil(width), heightCss: Math.ceil(height) });
    }
  }

  // While the viewer drags the plate, the line on it stays: a plate that
  // vanished in their hand could not be put anywhere.
  let held = false;
  let clearAfterwards = false;
  let current = "";
  let currentSource = null;
  // While the viewer chooses a style, an empty plate shows it on a sample.
  let sample = false;

  // A cue can hold only an invisible character, or only punctuation, which the
  // video already shows. Neither fills a plate. Hangul fillers count as letters
  // and the Braille blank as a symbol, so they are ruled out by name.
  const READABLE = /(?![\p{Default_Ignorable_Code_Point}\u2800])[\p{L}\p{N}\p{S}]/u;

  function hold(value) {
    held = value;
    if (!held && clearAfterwards) show("", null);
  }

  function show(said, source) {
    const text = READABLE.test(said) ? said : "";
    clearAfterwards = held && !text;
    if (clearAfterwards) return;
    [current, currentSource] = [text, source];
    const shown = text || (sample ? t("plate.sample") : "");
    line.textContent = shown;
    line.classList.toggle("is-provisional", source === "translated");
    plate.classList.toggle("is-empty", !shown);
    // Reaffirm the plate's Z order on each line. Some fullscreen players put
    // themselves ahead of other topmost windows after playback starts.
    requestAnimationFrame(fitWindow);
  }

  void window.__TAURI__?.event?.listen("plate-held", (event) => hold(event.payload));
  // A region of another width leaves another width for the line that is showing.
  window.addEventListener("resize", () => {
    if (!plate.classList.contains("is-empty")) fitWindow();
  });

  function connect() {
    const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
    const socket = new WebSocket(`${proto}//${window.location.host}${withToken("/ws/app")}`);
    let firstState = true;
    socket.onmessage = (event) => {
      let message;
      try {
        message = JSON.parse(event.data);
      } catch {
        return;
      }
      if (message.type === "subtitle") show(message.text || "", message.source);
      else if (message.type === "style") {
        applyStyle(message.style);
        sample = message.sample ?? sample;
        // A held line that has ended still goes when the viewer lets go of it.
        const ended = clearAfterwards;
        show(current, currentSource);
        clearAfterwards ||= ended;
      } else if (message.type === "state") {
        setPreference(message.state?.config?.ui?.language);
        if (message.state?.status !== "running") {
          sample = false;
          show("", null);
        } else if (firstState)
          show(message.state.last_subtitle || "", message.state.last_subtitle_source);
        firstState = false;
      }
    };
    // The overlay outlives a backend restart, so a dropped socket reconnects
    // rather than leaving a stale line frozen on the video.
    socket.onclose = () => window.setTimeout(connect, 1000);
  }

  connect();
})();
