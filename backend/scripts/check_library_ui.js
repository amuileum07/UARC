(async () => {
  // Run via --check-ui with a separate data directory. Requires network on first use.
  const wait = async (label, check) => {
    const deadline = performance.now() + 75000;
    while (performance.now() < deadline) {
      const error = document.querySelector(".library-panel [role=alert]");
      if (error) throw Error(error.innerText);
      const value = check();
      if (value) return value;
      await new Promise((resolve) => setTimeout(resolve, 125));
    }
    throw Error("Timed out waiting for " + label);
  };
  const button = (text) => wait(text, () => [...document.querySelectorAll("button")]
    .find((b) => b.textContent.trim() === text && !b.disabled && b.getClientRects().length));
  const enter = (node, value) => {
    const key = node instanceof HTMLSelectElement ? HTMLSelectElement : HTMLInputElement;
    Object.getOwnPropertyDescriptor(key.prototype,"value").set.call(node, value);
    node.dispatchEvent(new Event(key === HTMLSelectElement ? "change" : "input", { bubbles: true }));
  };
  try {
    (await button("↗ 비행 설정")).click();
    const panel = await wait("library panel", () =>
      [...document.querySelectorAll("details.library-panel")].find(
        (item) => item.querySelector("summary")?.textContent.includes("가상 하드웨어"),
      ),
    );
    panel.querySelector("summary").click();
    await wait("inventory", () => panel.querySelector("fieldset .library-line"));
    if (!panel.innerText.includes("드라이버 4종 확인 완료")) {
      (await button("드라이버 4종 설치")).click();
    }
    await wait("locked drivers", () => panel.innerText.includes("드라이버 4종 확인 완료"));
    enter(panel.querySelector("input"), "MPU9250@0.4.8");
    (await button("검색")).click();
    await wait("registry result", () => panel.querySelector('.library-results button')?.textContent.includes("설치됨"));
    const select = panel.querySelector("select");
    enter(select,"github");
    const inputs = await wait("GitHub form",()=> {
      const fields=panel.querySelectorAll("input");
      return fields.length === 3 && fields;
    });
    enter(inputs[0],"adafruit/Adafruit_BusIO");
    enter(inputs[1],"1.17.4");
    (await button("GitHub에서 설치")).click();
    await wait("GitHub archive", () => panel.querySelector("[role=status]")?.textContent.includes("설치 확인"));
    enter(select,"zip");
    await button("ZIP 선택 및 설치");
    const store = await window.pywebview.api.library_inventory();
    if (!store.ready || !store.installed.some((r) => r.source === "github")) throw Error("Missing drivers");
    return {ok:true, locked:store.drivers.length, count:store.installed.length, sources:store.installed.map(r=>r.source),
            panel_width:panel.clientWidth, scroll_width:panel.scrollWidth};
  } catch (err) {
    return {ok:false,error:String(err),panel:document.querySelector(".library-panel")?.innerText};
  }
})()
