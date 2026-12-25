(() => {
  const plate = document.getElementById("plate");
  const line = document.getElementById("line");
  const token = window.__MEOWCAL__?.token || "";
  const { setPreference } = window.MeowcalI18n;
  setPreference(window.__MEOWCAL__?.uiLanguage);

  function withToken(path) {
    return token ? `${path}?token=${encodeURIComponent(token)}` : path;
  }

  function applyStyle(style) {
    if (!style) return;
    const root = document.documentElement.style;
    if (style.fontSize) root.setProperty("--plate-font-size", `${style.fontSize}px`);
    if (style.fontFamily) root.setProperty("--plate-font", `"${style.fontFamily}"`);
    if (style.textColor) root.setProperty("--plate-color", style.textColor);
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

  function hold(value) {
    held = value;
    if (!held && clearAfterwards) show("", null);
  }

  function show(text, source) {
    clearAfterwards = held && !text;
    if (clearAfterwards) return;
    line.textContent = text;
    line.classList.toggle("is-provisional", source === "translated");
    plate.classList.toggle("is-empty", !text);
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
      else if (message.type === "style") applyStyle(message.style);
      else if (message.type === "state") {
        setPreference(message.state?.config?.ui?.language);
        if (message.state?.status !== "running") show("", null);
        else if (firstState)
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
