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
    const { width, height } = plate.getBoundingClientRect();
    const invoke = window.__TAURI__?.core?.invoke ?? window.__TAURI__?.invoke;
    if (invoke && height) {
      void invoke("fit_overlay", { widthCss: Math.ceil(width), heightCss: Math.ceil(height) });
    }
  }

  function show(text, source) {
    line.textContent = text;
    line.classList.toggle("is-provisional", source === "translated");
    plate.classList.toggle("is-empty", !text);
    // Reaffirm the plate's Z order on each line. Some fullscreen players put
    // themselves ahead of other topmost windows after playback starts.
    if (text) requestAnimationFrame(fitWindow);
  }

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
