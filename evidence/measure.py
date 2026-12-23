import sys; sys.path[:0]=["src","."]
import tempfile, pathlib, tests.test_studio_browser as T
for lang in ("en","zh-CN"):
    s=T._prepared_server(pathlib.Path(tempfile.mkdtemp())); s.controller.config.ui_language=lang; st=s.controller._state; st.status="running"
    for warn in ("","x warning"):
        st.warning_message=warn
        with T._studio(s,500,44) as page:
            for m in ("matching","matched","unmatched","translating"):
                st.subtitle_match=m; page.goto(T.urljoin(page.url, f"/?token={T.TEST_TOKEN}&desktopLaunch=1"))
                if warn: page.locator(".live-controls-warn").click()
                e=page.locator(".live-controls-status"); T.expect(e).to_be_visible()
                print("ROOM",lang,bool(warn),m,e.evaluate("(el)=>[el.scrollWidth, el.clientWidth, el.firstChild.getBoundingClientRect().width]"),flush=True)
                page.screenshot(path=f"{sys.argv[1]}/{lang}-{bool(warn)}-{m}.png")
